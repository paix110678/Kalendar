import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { ImportEvent, VocabularyService } from '../../../services/vocabulary.service';
import { BookImportComponent } from './book-import.component';

describe('BookImportComponent', () => {
  let fixture: ComponentFixture<BookImportComponent>;
  let changes: Subject<void>;
  let service: {
    previewImport: ReturnType<typeof vi.fn>;
    previewDocumentImport: ReturnType<typeof vi.fn>;
    addWords: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    changes = new Subject<void>();
    service = { previewImport: vi.fn(), previewDocumentImport: vi.fn(), addWords: vi.fn() };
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

  it('requires review and saves only explicitly confirmed, edited proposals', () => {
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    service.previewImport.mockReturnValue(of(
      { type: 'status', text: 'Warte' },
      { type: 'result', items: [{ foreign: 'cat', translation: 'Katze', example: null }] },
      { type: 'done' },
    ));
    component.scan();
    expect(component.image).toBeNull();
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

  it('does not present a proposal when the stream fails before completion', () => {
    const pending = new Subject<ImportEvent>();
    service.previewImport.mockReturnValue(pending);
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    component.scan();
    pending.next({ type: 'result', items: [{ foreign: 'cat', translation: 'Katze', example: null }] });
    pending.next({ type: 'done' });
    expect(component.rows).toBeNull();
    pending.error(new Error('Antwort unterbrochen'));
    expect(component.rows).toBeNull();
    expect(component.error).toContain('unterbrochen');
  });

  it('discards late results after a lesson or session change', () => {
    const pending = new Subject<ImportEvent>();
    service.previewImport.mockReturnValue(pending);
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    component.scan();
    fixture.componentRef.setInput('lessonId', 3);
    fixture.detectChanges();
    pending.next({ type: 'result', items: [{ foreign: 'cat', translation: 'Katze', example: null }] });
    pending.next({ type: 'done' });
    expect(component.rows).toBeNull();
    component.rows = [{ foreign: 'dog', translation: 'Hund', example: '' }];
    changes.next();
    expect(component.rows).toBeNull();
  });

  it('cancels the request and ignores any later scan result', () => {
    const pending = new Subject<ImportEvent>();
    service.previewImport.mockReturnValue(pending);
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'page.jpg', { type: 'image/jpeg' });
    component.scan();
    component.cancelScan();
    pending.next({ type: 'result', items: [{ foreign: 'cat', translation: 'Katze', example: null }] });
    pending.next({ type: 'done' });
    expect(component.rows).toBeNull();
    expect(component.image).toBeNull();
    expect(component.status).toContain('Abgebrochen');
  });
});
