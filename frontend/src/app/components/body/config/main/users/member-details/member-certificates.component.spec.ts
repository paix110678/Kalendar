import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ToastService } from '../../../../../../services/toast.service';
import {
  SchoolReport, SchoolReportRecognitionJob, SchoolReportWritePayload, SchoolService,
} from '../../../../../../services/school.service';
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
      image_dimensions: { width_px: 896, height_px: 896, size_kb: 120 },
      model: 'gemma3:4b-it-q4_K_M',
      options: { num_ctx: 512, num_thread: 4, temperature: 0.1 },
    },
  };
  const recognize = vi.fn((_userId: number, _file: File) => of<SchoolReportRecognitionJob>({
    job_id: 'recognition-job', status: 'queued',
  }));
  const recognitionJob = vi.fn((_userId: number, _jobId: string) => of<SchoolReportRecognitionJob>({
    job_id: 'recognition-job', status: 'complete', result: recognitionResult,
  }));
  const toastShow = vi.fn();
  const createObjectUrl = vi.fn(() => 'blob:zeugnis-preview');
  const revokeObjectUrl = vi.fn();
  const canvasContext = { fillRect: vi.fn(), drawImage: vi.fn(), filter: '' };

  beforeEach(async () => {
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 100, height: 100, close: vi.fn() }));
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
          deleteReport: vi.fn(() => of(undefined)),
        },
      }, { provide: ToastService, useValue: { show: toastShow } }],
    }).compileComponents();
    fixture = TestBed.createComponent(MemberCertificatesComponent);
    fixture.componentRef.setInput('userId', 10);
    fixture.detectChanges();
  });

  afterEach(() => {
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

  it('previews the compressed photo and requires confirmation before recognition and saving', async () => {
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

    expect(recognize).not.toHaveBeenCalled();
    expect(component.cropperOpen).toBe(true);
    await component.onImageCropped({
      blob: new Blob(['cropped'], { type: 'image/jpeg' }),
      objectUrl: 'blob:zeugnis-preview',
    } as never);
    component.confirmPhotoCrop();
    expect(component.photoPreviewOpen).toBe(true);
    expect(component.selectedPhoto?.type).toBe('image/jpeg');
    expect(component.selectedPhoto?.name).toBe('zeugnis.jpg');
    expect(component.photoPreviewUrl).toBe('blob:zeugnis-preview');
    expect(canvasContext.filter).toBe('grayscale(1)');
    expect(canvasContext.drawImage).toHaveBeenCalledOnce();
    expect(HTMLCanvasElement.prototype.toBlob).toHaveBeenCalledWith(
      expect.any(Function), 'image/jpeg', 0.75,
    );

    component.confirmPhotoRecognition();

    expect(recognize).toHaveBeenCalledWith(10, expect.any(File));
    expect(recognitionJob).toHaveBeenCalledWith(10, 'recognition-job');
    expect(component.editing?.title).toBe('');
    expect(component.editing?.subjects).toEqual([{ name: 'Deutsch', grade: '', goal: '' }]);
    expect(component.gradeSuggestions).toEqual(['2']);
    expect(component.recognizedPhotoUrl).toBe('blob:zeugnis-preview');
    expect(component.recognizedJson).toContain('"Deutsch": "2"');
    expect(component.recognitionDuration).toBe('12,5 Sekunden');
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der KI');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Durchlauf: 12,5 Sekunden');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('System- & KI-Diagnose');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Modell laden');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('gemma3:4b-it-q4_K_M');
    expect(fixture.nativeElement.querySelectorAll('.telemetry-alert')).toHaveLength(2);
    recognitionResult.telemetry.system_after.cpu_temp_c = 80;
    recognitionResult.telemetry.system_after.swap_used_mb = 200;
    recognitionResult.telemetry.system_before.cpu_temp_c = 81;
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelectorAll('.telemetry-alert')).toHaveLength(1);
    recognitionResult.telemetry.system_before.cpu_temp_c = 80;
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelectorAll('.telemetry-alert')).toHaveLength(0);
    recognitionResult.telemetry.system_after.cpu_temp_c = 82;
    recognitionResult.telemetry.system_after.swap_used_mb = 250;
    recognitionResult.telemetry.system_before.cpu_temp_c = 72;
    expect(createReport).not.toHaveBeenCalled();
    expect(toastShow).not.toHaveBeenCalled();

    component.saveReport();
    expect(createReport).not.toHaveBeenCalled();
    component.acceptGradeSuggestion(0);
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
    const recognition = new Subject<{ job_id: string; status: 'queued' }>();
    const persistence = new Subject<SchoolReport>();
    recognize.mockReturnValue(recognition);
    createReport.mockReturnValue(persistence);
    recognitionJob
      .mockReturnValueOnce(of({ job_id: 'recognition-job', status: 'queued' }))
      .mockReturnValueOnce(of({
        job_id: 'recognition-job',
        status: 'processing',
      }))
      .mockReturnValueOnce(of({
        job_id: 'recognition-job',
        status: 'complete',
        result: {
          title: null,
          subjects: [{ name: 'Mathematik', grade: '1' }],
          raw_json: '{"Mathematik":"1"}',
          duration_ms: 2500,
        },
      }));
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

    expect(component.processingStage).toBe('recognizing');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Das Foto wird übertragen');
    expect(toastShow).not.toHaveBeenCalled();

    vi.useFakeTimers();
    recognition.next({ job_id: 'recognition-job', status: 'queued' });
    recognition.complete();
    fixture.detectChanges();

    expect(component.recognitionMessage).toContain('wartet auf das lokale Vision-Modell');
    await vi.advanceTimersByTimeAsync(2000);
    expect(component.recognitionMessage).toContain('Vision-Modell liest');
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(2000);
    expect(component.processingStage).toBeNull();
    expect(component.editing?.title).toBe('');
    expect(component.editing?.subjects).toEqual([{ name: 'Mathematik', grade: '', goal: '' }]);
    expect(component.gradeSuggestions).toEqual(['1']);
    component.acceptGradeSuggestion(0);
    expect(component.recognitionMessage).toContain('Prüfe jede Zensur am Foto');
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

  it('displays only subjects with grades from the flat recognition result', async () => {
    recognitionJob.mockReturnValue(of({
      job_id: 'recognition-job',
      status: 'complete',
      result: {
          title: null,
          subjects: [{ name: 'Sport', grade: '1' }],
          raw_json: '{"Sport":"1"}',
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
    expect(component.editing?.subjects).toEqual([{ name: 'Sport', grade: '', goal: '' }]);
    expect(component.gradeSuggestions).toEqual(['1']);
    expect(component.ungradedSubjects).toEqual([false]);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der KI');
    expect(component.recognizedJson).toContain('"Sport": "1"');
    expect(createReport).not.toHaveBeenCalled();
  });

  it('displays the raw JSON even when no title or subjects can be applied', async () => {
    const rawJson = '{}';
    recognitionJob.mockReturnValue(of({
      job_id: 'recognition-job',
      status: 'complete',
      result: { title: null, subjects: [], raw_json: rawJson },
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

    expect(component.recognizedJson).toContain('{}');
    expect(component.error).toContain('keine Fächer mit sicher erkannten Zensuren');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('JSON-Ausgabe der KI');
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
