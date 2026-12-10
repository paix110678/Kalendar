import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ToastService } from '../../../../../../services/toast.service';
import { SchoolReport, SchoolReportRecognition, SchoolReportWritePayload, SchoolService } from '../../../../../../services/school.service';
import { MemberCertificatesComponent } from './member-certificates.component';

describe('MemberCertificatesComponent', () => {
  let fixture: ComponentFixture<MemberCertificatesComponent>;
  const legacyReport: SchoolReport = {
    id: 4,
    title: 'Altes Halbjahreszeugnis',
    school_year: 2025,
    semester: 1,
    school_class: '5a',
    recognized_text: '',
    subjects: [{ name: 'Deutsch', grade: '2', goal: 'Mehr lesen' }],
  };
  const listReports = vi.fn(() => of([legacyReport]));
  const createReport = vi.fn((_userId: number, report: SchoolReportWritePayload) => of({ id: 5, ...report }));
  const updateReport = vi.fn((_userId: number, reportId: number, report: SchoolReportWritePayload) =>
    of({ id: reportId, ...report }),
  );
  const recognize = vi.fn((_userId: number, _file: File) => of({
    title: 'Grundschule Am Park · 1. Halbjahr · 2025/2026',
    subjects: [{ name: 'Deutsch', grade: '2' }],
  }));
  const toastShow = vi.fn();
  const createObjectUrl = vi.fn(() => 'blob:zeugnis-preview');
  const revokeObjectUrl = vi.fn();

  beforeEach(async () => {
    createObjectUrl.mockClear();
    revokeObjectUrl.mockClear();
    const NativeURL = globalThis.URL;
    vi.stubGlobal('URL', class TestURL extends NativeURL {
      static override createObjectURL = createObjectUrl;
      static override revokeObjectURL = revokeObjectUrl;
    });
    listReports.mockReset();
    listReports.mockReturnValue(of([legacyReport]));
    createReport.mockReset();
    createReport.mockImplementation((_userId, report) => of({ id: 5, ...report }));
    updateReport.mockClear();
    recognize.mockReset();
    recognize.mockReturnValue(of({
      title: 'Grundschule Am Park · 1. Halbjahr · 2025/2026',
      subjects: [{ name: 'Deutsch', grade: '2' }],
    }));
    toastShow.mockClear();
    await TestBed.configureTestingModule({
      imports: [MemberCertificatesComponent],
      providers: [{
        provide: SchoolService,
        useValue: { listReports, createReport, updateReport, recognize, deleteReport: vi.fn(() => of(undefined)) },
      }, { provide: ToastService, useValue: { show: toastShow } }],
    }).compileComponents();
    fixture = TestBed.createComponent(MemberCertificatesComponent);
    fixture.componentRef.setInput('userId', 10);
    fixture.detectChanges();
  });

  afterEach(() => vi.unstubAllGlobals());

  it('saves a manually entered title and subject details', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis Alex 2026';
    component.editing.subjects = [{ name: ' Deutsch ', grade: '2', goal: '' }];
    component.saveReport();

    expect(createReport).toHaveBeenCalledWith(10, {
      title: 'Zeugnis Alex 2026',
      recognized_text: '',
      subjects: [{ name: 'Deutsch', grade: '2', goal: '' }],
    });
    expect(component.editing).toBeNull();
    expect(toastShow).toHaveBeenCalledWith(true, 'Zeugnis gespeichert.');
  });

  it('requires a title before saving', () => {
    const component = fixture.componentInstance;
    component.newReport();
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Bitte gib einen Titel an');
  });

  it('requires a subject and grade before saving a certificate', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis';
    component.editing.subjects = [{ name: 'Deutsch', grade: ' ', goal: '' }];
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Fach und für jedes Fach eine Zensur');
  });

  it('preserves existing goals when a legacy report is edited in settings', () => {
    const component = fixture.componentInstance;
    component.editReport(legacyReport);
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Überarbeitetes Zeugnis';
    component.saveReport();

    expect(updateReport).toHaveBeenCalledWith(10, 4, {
      title: 'Überarbeitetes Zeugnis',
      recognized_text: '',
      subjects: [{ name: 'Deutsch', grade: '2', goal: 'Mehr lesen' }],
    });
  });

  it('previews the selected photo and requires confirmation before recognition and saving', () => {
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    component.selectPhoto(event);
    fixture.detectChanges();

    expect(recognize).not.toHaveBeenCalled();
    expect(component.photoPreviewOpen).toBe(true);
    expect(createObjectUrl).toHaveBeenCalledWith(file);
    expect((fixture.nativeElement as HTMLElement).querySelector('.photo-preview-dialog img')?.getAttribute('src'))
      .toBe('blob:zeugnis-preview');

    component.confirmPhotoRecognition();

    expect(recognize).toHaveBeenCalledWith(10, file);
    expect(component.editing?.title).toBe('Grundschule Am Park · 1. Halbjahr · 2025/2026');
    expect(createReport).not.toHaveBeenCalled();
    expect(toastShow).not.toHaveBeenCalled();

    component.saveReport();
    expect(createReport).toHaveBeenCalledWith(10, {
      title: 'Grundschule Am Park · 1. Halbjahr · 2025/2026',
      recognized_text: '',
      subjects: [{ name: 'Deutsch', grade: '2', goal: '' }],
    });
    expect(toastShow).toHaveBeenCalledWith(true, 'Zeugnis gespeichert.');
  });

  it('discards the photo when the preview is cancelled', () => {
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    component.selectPhoto(event);
    component.dismissPhotoPreview();

    expect(component.selectedPhoto).toBeNull();
    expect(component.photoPreviewOpen).toBe(false);
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:zeugnis-preview');
    expect(recognize).not.toHaveBeenCalled();
  });

  it('shows recognition status, leaves the result for review, and saves only on a separate action', () => {
    const component = fixture.componentInstance;
    const recognition = new Subject<SchoolReportRecognition>();
    const persistence = new Subject<SchoolReport>();
    recognize.mockReturnValue(recognition);
    createReport.mockReturnValue(persistence);
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    component.selectPhoto(event);
    component.confirmPhotoRecognition();
    fixture.detectChanges();

    expect(component.processingStage).toBe('recognizing');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Foto wird übertragen und die Zeugnisdaten werden ausgewertet');
    expect(toastShow).not.toHaveBeenCalled();

    recognition.next({
      title: 'Grundschule · 2. Halbjahr · 2025/2026',
      subjects: [{ name: 'Mathematik', grade: '1' }],
    });
    recognition.complete();
    fixture.detectChanges();

    expect(component.processingStage).toBeNull();
    expect(component.editing?.title).toBe('Grundschule · 2. Halbjahr · 2025/2026');
    expect(component.editing?.subjects).toEqual([{ name: 'Mathematik', grade: '1', goal: '' }]);
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:zeugnis-preview');
    expect(component.recognitionMessage).toContain('Bitte prüfe die Angaben');
    expect(createReport).not.toHaveBeenCalled();
    expect(toastShow).not.toHaveBeenCalled();

    component.saveReport();
    fixture.detectChanges();

    expect(component.processingStage).toBe('saving');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Zeugnis wird gespeichert');
    expect(toastShow).not.toHaveBeenCalled();

    persistence.next({
      id: 5,
      title: 'Grundschule · 2. Halbjahr · 2025/2026',
      school_year: null,
      semester: null,
      school_class: null,
      recognized_text: '',
      subjects: [{ name: 'Mathematik', grade: '1', goal: '' }],
    });
    persistence.complete();

    expect(component.editing).toBeNull();
    expect(toastShow).toHaveBeenCalledOnce();
    expect(toastShow).toHaveBeenCalledWith(true, 'Zeugnis gespeichert.');
  });

  it('shows existing certificates by their saved title in a list', () => {
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Altes Halbjahreszeugnis');
    expect((fixture.nativeElement as HTMLElement).querySelectorAll('.report')).toHaveLength(1);
  });

  it('publishes save and cancel actions to the parent action footer', () => {
    const component = fixture.componentInstance;
    const published: Array<{ dirty: boolean; save(): void; cancel(): void }> = [];
    component.editorActionsChange.subscribe((actions) => published.push(actions));
    component.newReport();

    expect(published[published.length - 1].dirty).toBe(true);
    published[published.length - 1].cancel();
    expect(component.editing).toBeNull();
    expect(published[published.length - 1].dirty).toBe(false);
    expect((fixture.nativeElement as HTMLElement).querySelector('button.primary')).toBeNull();
    expect(Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'))
      .map((button) => button.textContent?.trim())).not.toContain('Abbrechen');
  });
});
