import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { ImportEvent, PhotoImportJob, VocabularyService } from '../../../services/vocabulary.service';
import { BookImportComponent } from './book-import.component';

describe('BookImportComponent', () => {
  let fixture: ComponentFixture<BookImportComponent>;
  let changes: Subject<void>;
  let service: {
    startPhotoImport: ReturnType<typeof vi.fn>;
    photoImportJob: ReturnType<typeof vi.fn>;
    previewImport: ReturnType<typeof vi.fn>;
    previewDocumentImport: ReturnType<typeof vi.fn>;
    addWords: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    changes = new Subject<void>();
    service = {
      startPhotoImport: vi.fn(),
      photoImportJob: vi.fn(),
      previewImport: vi.fn(),
      previewDocumentImport: vi.fn(),
      addWords: vi.fn(),
    };
    await TestBed.configureTestingModule({
      imports: [BookImportComponent],
      providers: [
        { provide: VocabularyService, useValue: service },
        { provide: SessionBoundaryService, useValue: { changes$: changes } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(BookImportComponent);
    fixture.componentRef.setInput('profileId', 10);
    fixture.componentRef.setInput('lessonId', 2);
    fixture.componentRef.setInput('language', 'Englisch');
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.clearAllMocks();
  });

  it('starts photo recognition after showing a thumbnail and keeps it visible during review', async () => {
    const pending = new Subject<PhotoImportJob>();
    const order: string[] = [];
    service.startPhotoImport.mockImplementation(() => {
      order.push('recognition');
      return of({ job_id: 'photo-job', status: 'queued' });
    });
    service.photoImportJob.mockReturnValue(pending);
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 400, height: 200, close: vi.fn() }));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      fillStyle: '',
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['compressed'], { type: 'image/jpeg' }));
    });
    const createObjectURL = vi.fn(() => {
      order.push('thumbnail');
      return 'blob:preview';
    });
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL: vi.fn() });
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
      order.push('frame');
      callback(0);
      return 1;
    });
    const component = fixture.componentInstance;
    const file = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });

    await component.readPhoto({ target: input } as unknown as Event);

    expect(service.startPhotoImport).toHaveBeenCalledWith(10, 2, expect.any(File));
    expect(component.scanning).toBe(true);
    expect(component.imageUrl).toBe('blob:preview');
    expect(order.indexOf('thumbnail')).toBeLessThan(order.indexOf('recognition'));
    expect(order.filter((item) => item === 'frame')).toHaveLength(2);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.photo-preview img')).not.toBeNull();

    pending.next({ job_id: 'photo-job', status: 'queued' });
    expect(component.status).toContain('wartet');
    pending.next({ job_id: 'photo-job', status: 'processing' });
    expect(component.status).toContain('wertet das Foto aus');
    pending.next({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    });
    pending.complete();
    fixture.detectChanges();
    expect(component.rows).toHaveLength(1);
    expect(fixture.nativeElement.querySelector('.photo-preview img')).not.toBeNull();
  });

  it('requires review and saves only explicitly confirmed, edited proposals', () => {
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    service.startPhotoImport.mockReturnValue(of({ job_id: 'photo-job', status: 'queued' }));
    service.photoImportJob.mockReturnValue(of({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    }));
    component.scan();
    expect(component.image).not.toBeNull();
    expect(service.addWords).not.toHaveBeenCalled();
    expect(component.rows?.[0].foreign).toBe('cat');
    if (!component.rows) throw new Error('Vorschläge fehlen.');
    component.rows[0].translation = 'Kater';
    const saved = [{ id: 1, foreign: 'cat', translation: 'Kater', example: null, box_level: 1, due_date: '2026-12-08' }];
    service.addWords.mockReturnValue(of(saved));
    const output = vi.fn();
    component.imported.subscribe(output);
    component.save();
    expect(service.addWords).toHaveBeenCalledWith(10, 2, [{ foreign: 'cat', translation: 'Kater', example: null }]);
    expect(output).toHaveBeenCalledWith(saved);
    expect(component.image).toBeNull();
  });

  it('retains the proposals when saving conflicts', () => {
    const component = fixture.componentInstance;
    component.rows = [{ foreign: 'cat', translation: 'Katze', example: '' }];
    service.addWords.mockReturnValue(throwError(() => new HttpErrorResponse({ status: 409, error: { detail: 'Wortpaar bereits vorhanden.' } })));
    component.save();
    expect(component.error).toContain('bereits vorhanden');
    expect(component.rows).toHaveLength(1);
  });

  it('turns pasted text into editable proposals and saves only after confirmation', () => {
    service.previewDocumentImport.mockReturnValue(of(
      { type: 'status', text: 'Warte' },
      { type: 'result', items: [{ foreign: 'cat', translation: 'Katze', example: null }] },
      { type: 'done' },
    ));
    const component = fixture.componentInstance;
    component.sourceText = 'cat - Katze';
    component.scanText();
    expect(service.previewDocumentImport).toHaveBeenCalledWith(10, 2, expect.any(File));
    expect(component.rows?.[0]).toEqual({ foreign: 'cat', translation: 'Katze', example: '' });
    expect(service.addWords).not.toHaveBeenCalled();
  });

  it('does not present a proposal when polling the background job fails', () => {
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    service.startPhotoImport.mockReturnValue(of({ job_id: 'photo-job', status: 'queued' }));
    service.photoImportJob.mockReturnValue(throwError(() => new Error('Antwort unterbrochen')));
    component.scan();
    expect(component.rows).toBeNull();
    expect(component.error).toContain('unterbrochen');
  });

  it('discards late results after a lesson or session change', () => {
    const pending = new Subject<PhotoImportJob>();
    service.startPhotoImport.mockReturnValue(of({ job_id: 'photo-job', status: 'queued' }));
    service.photoImportJob.mockReturnValue(pending);
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    component.scan();
    fixture.componentRef.setInput('lessonId', 3);
    fixture.detectChanges();
    pending.next({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    });
    expect(component.rows).toBeNull();
    component.rows = [{ foreign: 'dog', translation: 'Hund', example: '' }];
    changes.next();
    expect(component.rows).toBeNull();
  });

  it('cancels the request and ignores any later scan result', () => {
    const pending = new Subject<PhotoImportJob>();
    service.startPhotoImport.mockReturnValue(of({ job_id: 'photo-job', status: 'queued' }));
    service.photoImportJob.mockReturnValue(pending);
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    component.scan();
    component.cancelScan();
    pending.next({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    });
    expect(component.rows).toBeNull();
    expect(component.image).toBeNull();
    expect(component.status).toContain('Abgebrochen');
  });
});
