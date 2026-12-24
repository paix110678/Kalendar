import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { ImageCropperComponent } from 'ngx-image-cropper';
import { of, Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ToastService } from '../../../../../../services/toast.service';
import {
  SchoolReport, SchoolReportRecognitionJob, SchoolReportRecognitionMethod, SchoolReportWritePayload, SchoolService,
} from '../../../../../../services/school.service';
import { MemberCertificatesComponent } from './member-certificates.component';

describe('MemberCertificatesComponent', () => {
  let fixture: ComponentFixture<MemberCertificatesComponent>;
  const recognitionPreferenceKey = 'kalendar:certificate-recognition-method:10';
  const otherRecognitionPreferenceKey = 'kalendar:certificate-recognition-method:11';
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
  const recognitionResult = {
    title: null,
    subjects: [{ name: 'Deutsch', grade: '2' }],
    raw_json: '{"Deutsch":"2"}',
    duration_ms: 12500,
    telemetry: {
      total_backend_duration_s: 12.5,
      image_prep_duration_s: 0.1,
      ollama_total_s: 11,
      ollama_model_load_s: 4,
      ollama_vision_prompt_eval_s: 5,
      prompt_eval_count: 80,
      ollama_text_gen_s: 2,
      eval_count: 20,
      tokens_per_second: 10,
      system_before: {
        cpu_percent: 20,
        cpu_temp_c: 72,
        ram_total_mb: 8192,
        ram_used_mb: 4096,
        ram_available_mb: 4096,
        swap_used_mb: 10,
      },
      system_after: {
        cpu_percent: 85,
        cpu_temp_c: 82,
        ram_total_mb: 8192,
        ram_used_mb: 6200,
        ram_available_mb: 1992,
        swap_used_mb: 250,
      },
      image_dimensions: { width_px: 600, height_px: 400, size_kb: 120 },
      model: 'qwen2.5vl:3b',
      options: { num_ctx: 4096, num_thread: 4, temperature: 0.1 },
    },
  };
  const recognize = vi.fn((
    _userId: number, _file: File, _method: SchoolReportRecognitionMethod,
  ) => of<SchoolReportRecognitionJob>({
    job_id: 'recognition-job', status: 'queued',
  }));
  const recognitionJob = vi.fn((_userId: number, _jobId: string) => of<SchoolReportRecognitionJob>({
    job_id: 'recognition-job', status: 'complete', result: recognitionResult,
  }));
  const toastShow = vi.fn();
  const createObjectUrl = vi.fn(() => 'blob:zeugnis-preview');
  const revokeObjectUrl = vi.fn();
  const createImageBitmapMock = vi.fn();
  const canvasContext = { fillRect: vi.fn(), drawImage: vi.fn(), filter: '' };

  beforeEach(async () => {
    localStorage.removeItem(recognitionPreferenceKey);
    localStorage.removeItem(otherRecognitionPreferenceKey);
    createImageBitmapMock.mockReset();
    createImageBitmapMock.mockResolvedValue({ width: 100, height: 100, close: vi.fn() });
    vi.stubGlobal('createImageBitmap', createImageBitmapMock);
    canvasContext.filter = '';
    canvasContext.drawImage.mockClear();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      canvasContext as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['compressed'], { type: 'image/jpeg' }));
    });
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
    recognize.mockReturnValue(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job', status: 'queued',
    }));
    recognitionJob.mockReset();
    recognitionJob.mockReturnValue(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job', status: 'complete', result: recognitionResult,
    }));
    toastShow.mockClear();
    await TestBed.configureTestingModule({
      imports: [MemberCertificatesComponent],
      providers: [{
        provide: SchoolService,
        useValue: {
          listReports, createReport, updateReport, recognize, recognitionJob,
          warmupCertificateModel: vi.fn(() => of({ status: 'warming' })),
          deleteReport: vi.fn(() => of(undefined)),
        },
      }, { provide: ToastService, useValue: { show: toastShow } }],
    }).compileComponents();
    fixture = TestBed.createComponent(MemberCertificatesComponent);
    fixture.componentRef.setInput('userId', 10);
    fixture.detectChanges();
  });

  afterEach(() => {
    localStorage.removeItem(recognitionPreferenceKey);
    localStorage.removeItem(otherRecognitionPreferenceKey);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('saves a manually entered title and subject details', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis Alex 2026';
    component.editing.subjects = [{ name: ' Deutsch ', grade: '2', goal: '' }];
    component.includedSubjects = [true];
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
    component.includedSubjects = [true];
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Fach und für jedes Fach eine Zensur');
  });

  it('does not save duplicate subjects even when their casing differs', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis';
    component.editing.subjects = [
      { name: 'Deutsch', grade: '2', goal: '' },
      { name: ' deutsch ', grade: '3', goal: '' },
    ];
    component.includedSubjects = [true, true];
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Jedes Fach darf nur einmal übernommen werden');
  });

  it('remembers the recognition method per member and defaults another member to OCR', () => {
    const component = fixture.componentInstance;
    component.newReport();
    fixture.detectChanges();
    const aiOption = (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLInputElement>('input[name="recognitionMethod"][value="ai"]');
    if (!aiOption) throw new Error('Expected AI recognition option');
    aiOption.dispatchEvent(new Event('change', { bubbles: true }));
    expect(localStorage.getItem(recognitionPreferenceKey)).toBe('ai');

    fixture.componentRef.setInput('userId', 11);
    fixture.detectChanges();
    expect(component.recognitionMethod).toBe('ocr');

    fixture.componentRef.setInput('userId', 10);
    fixture.detectChanges();
    expect(component.recognitionMethod).toBe('ai');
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

  it('passes the unscaled crop to recognition after preview confirmation', async () => {
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    fixture.detectChanges();

    const dialog = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.photo-cropper-dialog');
    expect(dialog?.getAttribute('aria-label')).toBe('Zeugnisbereich zuschneiden');
    expect(dialog?.querySelector('h6')).toBeNull();
    const cropper = fixture.debugElement.query(By.directive(ImageCropperComponent))
      .injector.get(ImageCropperComponent);
    expect(cropper.resizeToWidth).toBeUndefined();
    expect(cropper.format).toBe('png');
    component.setInitialCropperPosition({ width: 400, height: 600 });
    fixture.detectChanges();
    expect(cropper.cropper).toEqual({ x1: 40, y1: 60, x2: 360, y2: 540 });
    expect(component.cropperDialogWidth).toBe(426);
    expect(dialog?.style.width).toBe('426px');

    expect(recognize).not.toHaveBeenCalled();
    expect(component.cropperOpen).toBe(true);
    const cropBlob = new Blob(['cropped'], { type: 'image/png' });
    await component.onImageCropped({
      blob: cropBlob,
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.confirmPhotoCrop();
    const uploadedPhoto = component.selectedPhoto;
    expect(component.photoPreviewOpen).toBe(true);
    expect(component.selectedPhoto?.type).toBe('image/png');
    expect(component.selectedPhoto?.name).toBe('zeugnis.png');
    expect(component.photoPreviewUrl).toBe('blob:zeugnis-preview');
    expect(await component.selectedPhoto?.text()).toBe(await cropBlob.text());
    expect(createImageBitmapMock).not.toHaveBeenCalled();

    component.confirmPhotoRecognition();

    expect(component.recognitionMethod).toBe('ocr');
    expect(recognize).toHaveBeenCalledWith(10, uploadedPhoto, 'ocr');
    expect(recognitionJob).toHaveBeenCalledWith(10, 'recognition-job');
    expect(component.editing?.title).toBe('');
    await vi.waitFor(() => expect(component.editing?.subjects).toEqual([{ name: 'Deutsch', grade: '2', goal: '' }]));
    expect(component.includedSubjects).toEqual([true]);
    expect(component.recognizedPhotoUrl).toBe('blob:zeugnis-preview');
    expect(component.recognizedJson).toContain('"Deutsch": "2"');
    expect(component.recognitionDuration).toBe('12,5 Sekunden');
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der Erkennung');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('System- & KI-Diagnose');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Modell laden');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('qwen2.5vl:3b');
    expect(fixture.nativeElement.querySelectorAll('.telemetry-alert')).toHaveLength(2);
    recognitionResult.telemetry.system_before.cpu_temp_c = 72;
    expect(createReport).not.toHaveBeenCalled();
    expect(toastShow).not.toHaveBeenCalled();

    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis Alex 2026';
    component.saveReport();
    expect(createReport).toHaveBeenCalledWith(10, {
      title: 'Zeugnis Alex 2026',
      recognized_text: '',
      subjects: [{ name: 'Deutsch', grade: '2', goal: '' }],
    });
    expect(toastShow).toHaveBeenCalledWith(true, 'Zeugnis gespeichert.');
  });

  it('discards the photo when the preview is cancelled', async () => {
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    await component.onImageCropped({
      blob: new Blob(['cropped'], { type: 'image/jpeg' }),
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.dismissPhotoCrop();

    expect(component.selectedPhoto).toBeNull();
    expect(component.photoPreviewOpen).toBe(false);
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:zeugnis-preview');
    expect(recognize).not.toHaveBeenCalled();
  });

  it('shows recognition status, leaves the result for review, and saves only on a separate action', async () => {
    const component = fixture.componentInstance;
    const persistence = new Subject<SchoolReport>();
    const recognitionAcceptance = new Subject<SchoolReportRecognitionJob>();
    recognize.mockReturnValueOnce(recognitionAcceptance);
    recognitionJob.mockReturnValueOnce(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job',
      status: 'complete',
      result: {
        ...recognitionResult,
        subjects: [{ name: 'Mathematik', grade: '1' }],
        raw_json: '{"Mathematik":"1"}',
        telemetry: undefined,
      },
    }));
    createReport.mockReturnValue(persistence);
    component.newReport();
    fixture.detectChanges();
    const aiOption = (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLInputElement>('input[name="recognitionMethod"][value="ai"]');
    if (!aiOption) throw new Error('Expected AI recognition option');
    aiOption.dispatchEvent(new Event('change', { bubbles: true }));
    fixture.detectChanges();
    expect(component.recognitionMethod).toBe('ai');
    expect(localStorage.getItem(recognitionPreferenceKey)).toBe('ai');
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    fixture.detectChanges();
    const cropper = fixture.debugElement.query(By.directive(ImageCropperComponent))
      .injector.get(ImageCropperComponent);
    expect(cropper.resizeToWidth).toBe(600);
    expect(cropper.format).toBe('jpeg');
    const cropBlob = new Blob(['cropped'], { type: 'image/jpeg' });
    await component.onImageCropped({
      blob: cropBlob,
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    expect(createImageBitmapMock).toHaveBeenCalledOnce();
    expect(canvasContext.filter).toBe('grayscale(1)');
    expect(await component.croppedPhoto?.text()).toBe('compressed');
    component.confirmPhotoCrop();
    component.confirmPhotoRecognition();
    fixture.detectChanges();

    expect(component.processingStage).toBe('recognizing');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('für die KI-Erkennung übertragen');
    expect(toastShow).not.toHaveBeenCalled();

    expect(recognize).toHaveBeenCalledWith(10, expect.any(File), 'ai');
    recognitionAcceptance.next({ job_id: 'recognition-job', status: 'queued' });
    recognitionAcceptance.complete();
    await vi.waitFor(() => expect(component.processingStage).toBeNull());
    expect(component.processingStage).toBeNull();
    expect(component.editing?.title).toBe('');
    await vi.waitFor(() => expect(component.editing?.subjects).toEqual([{ name: 'Mathematik', grade: '1', goal: '' }]));
    expect(component.includedSubjects).toEqual([true]);
    expect(component.recognitionMessage).toContain('Prüfe jede Zensur');
    expect(createReport).not.toHaveBeenCalled();
    expect(toastShow).not.toHaveBeenCalled();

    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Halbjahreszeugnis';
    component.saveReport();
    fixture.detectChanges();

    expect(component.processingStage).toBe('saving');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Zeugnis wird gespeichert');
    expect(toastShow).not.toHaveBeenCalled();

    persistence.next({
      id: 5,
      title: 'Halbjahreszeugnis',
      school_year: null,
      semester: null,
      school_class: null,
      recognized_text: '',
      subjects: [{ name: 'Mathematik', grade: '1', goal: '' }],
    });
    persistence.complete();

    expect(component.editing).toBeNull();
    expect(revokeObjectUrl).toHaveBeenCalledWith('blob:zeugnis-preview');
    expect(toastShow).toHaveBeenCalledOnce();
    expect(toastShow).toHaveBeenCalledWith(true, 'Zeugnis gespeichert.');
  });

  it('shows ungraded subjects in the table and saves only checked rows', async () => {
    recognitionJob.mockReturnValueOnce(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job',
      status: 'complete',
      result: {
        ...recognitionResult,
        subjects: [
          { name: 'Sport', grade: '1' },
          { name: 'Biologie', grade: null },
          { name: ' sport ', grade: null },
        ],
        raw_json: '[{"fach":"Sport","note":"1"},{"fach":"Biologie","note":null}]',
        telemetry: undefined,
      },
    }));
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    await component.onImageCropped({
      blob: new Blob(['cropped'], { type: 'image/jpeg' }),
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.confirmPhotoCrop();
    component.confirmPhotoRecognition();
    fixture.detectChanges();

    expect(component.error).toBe('');
    await vi.waitFor(() => expect(component.editing?.subjects).toEqual([
      { name: 'Sport', grade: '1', goal: '' },
      { name: 'Biologie', grade: '', goal: '' },
    ]));
    await vi.waitFor(() => expect(component.recognizedJson).toContain('"Biologie"'));
    fixture.detectChanges();
    expect(component.includedSubjects).toEqual([true, false]);
    const table = fixture.nativeElement as HTMLElement;
    expect(table.querySelectorAll('.subjects-table tbody tr')).toHaveLength(2);
    const inclusionCheckboxes = Array.from(table.querySelectorAll<HTMLInputElement>(
      '.subjects-table input[type="checkbox"]',
    ));
    expect(inclusionCheckboxes.map((checkbox) => checkbox.checked)).toEqual([true, false]);
    inclusionCheckboxes[1].click();
    fixture.detectChanges();
    expect(component.includedSubjects).toEqual([true, true]);
    inclusionCheckboxes[1].click();
    fixture.detectChanges();
    expect(component.includedSubjects).toEqual([true, false]);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der Erkennung');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Biologie');

    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis';
    component.editing.subjects[1].grade = '3';
    component.saveReport();

    expect(createReport).toHaveBeenCalledWith(10, {
      title: 'Zeugnis',
      recognized_text: '',
      subjects: [{ name: 'Sport', grade: '1', goal: '' }],
    });
  });

  it('shows a recognition-job error and releases the processing state', async () => {
    recognitionJob.mockReturnValueOnce(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job',
      status: 'error',
      error: 'Die lokale Zeugnis-Erkennung ist ausgelastet.',
    }));
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    await component.onImageCropped({
      blob: new Blob(['cropped'], { type: 'image/jpeg' }),
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.confirmPhotoCrop();
    component.confirmPhotoRecognition();

    await vi.waitFor(() => expect(component.busy).toBe(false));
    expect(component.error).toBe('Die lokale Zeugnis-Erkennung ist ausgelastet.');
  });

  it('displays the raw JSON even when no title or subjects can be applied', async () => {
    recognitionJob.mockReturnValueOnce(of<SchoolReportRecognitionJob>({
      job_id: 'recognition-job',
      status: 'complete',
      result: {
        ...recognitionResult,
        subjects: [],
        raw_json: '{}',
        telemetry: undefined,
      },
    }));
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    await component.selectPhoto(event);
    await component.onImageCropped({
      blob: new Blob(['cropped'], { type: 'image/jpeg' }),
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.confirmPhotoCrop();
    component.confirmPhotoRecognition();
    fixture.detectChanges();

    await vi.waitFor(() => expect(component.recognizedJson).toContain('{}'));
    expect(component.error).toContain('Es konnten keine Fächer erkannt werden');
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der Erkennung');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('fehlende Angaben kannst du manuell ergänzen');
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
