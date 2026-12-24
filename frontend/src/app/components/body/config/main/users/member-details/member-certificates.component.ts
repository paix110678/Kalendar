import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, HostListener, Input, OnChanges, OnDestroy, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { CropperPosition, Dimensions, ImageCropperComponent, ImageCroppedEvent } from 'ngx-image-cropper';
import { EMPTY, Observable, TimeoutError, expand, finalize, switchMap, timeout, timer } from 'rxjs';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { ToastService } from '../../../../../../services/toast.service';
import {
  SchoolReport, SchoolReportPayload, SchoolReportRecognition, SchoolReportRecognitionJob, SchoolReportTelemetry,
  SchoolReportRecognitionMethod, SchoolReportWritePayload, SchoolService,
} from '../../../../../../services/school.service';

@Component({
  selector: 'app-member-certificates',
  standalone: true,
  imports: [CommonModule, FormsModule, ImageCropperComponent],
  templateUrl: './member-certificates.component.html',
  styleUrl: './member-certificates.component.css',
})
export class MemberCertificatesComponent implements OnChanges, OnDestroy {
  @Input({ required: true }) userId!: number;
  @Output() editorActionsChange = new EventEmitter<AdminEditorActions>();

  private readonly schoolService = inject(SchoolService);
  private readonly toastService = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);

  reports: SchoolReport[] = [];
  loading = false;
  busy = false;
  processingStage: 'recognizing' | 'saving' | null = null;
  recognitionMessage = '';
  recognitionMethod: SchoolReportRecognitionMethod = 'ocr';
  recognitionResultMethod: SchoolReportRecognitionMethod | null = null;
  error = '';
  editing: SchoolReportPayload | null = null;
  editingId: number | null = null;
  selectedPhoto: File | null = null;
  croppedPhoto: File | null = null;
  photoPreviewUrl: string | null = null;
  recognizedPhotoUrl: string | null = null;
  includedSubjects: boolean[] = [];
  recognizedJson = '';
  recognitionDuration = '';
  recognitionTelemetry: SchoolReportTelemetry | null = null;
  cropperOpen = false;
  cropperImageFile: File | null = null;
  cropperFormat: 'jpeg' | 'png' = 'png';
  cropperPosition: CropperPosition | undefined;
  cropperDialogWidth: number | null = null;
  photoPreviewOpen = false;
  private loadVersion = 0;
  private cropVersion = 0;
  private warmupTriggered = false;
  cropProcessing = false;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['userId'] && this.userId !== undefined) this.loadReports();
  }

  ngOnDestroy(): void {
    this.releasePhotoPreview();
    this.clearRecognitionReview();
  }

  @HostListener('document:keydown.escape')
  handlePreviewEscape(): void {
    if (this.cropperOpen) this.dismissPhotoCrop();
    else if (this.photoPreviewOpen) this.dismissPhotoPreview();
  }

  newReport(): void {
    this.editingId = null;
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.editing = {
      title: '',
      recognized_text: '',
      subjects: [],
    };
    this.error = '';
    this.publishEditorActions();
  }

  editReport(report: SchoolReport): void {
    this.editingId = report.id;
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.editing = {
      title: report.title,
      recognized_text: report.recognized_text,
      subjects: report.subjects.map((subject) => ({ ...subject })),
    };
    this.includedSubjects = report.subjects.map(() => true);
    this.error = '';
    this.publishEditorActions();
  }

  cancelEditing(): void {
    if (this.busy) return;
    this.editing = null;
    this.editingId = null;
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
    this.publishEditorActions();
  }

  addSubject(): void {
    this.editing?.subjects.push({ name: '', grade: '', goal: '' });
    this.includedSubjects.push(true);
  }

  removeSubject(index: number): void {
    this.editing?.subjects.splice(index, 1);
    this.includedSubjects.splice(index, 1);
  }

  selectPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const file = input.files[0];
    input.value = '';
    if (this.recognitionMethod === 'ai') this.triggerWarmup();
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
    this.cropperImageFile = file;
    this.cropperFormat = file.type === 'image/jpeg' ? 'jpeg' : 'png';
    this.cropperPosition = undefined;
    this.cropperDialogWidth = null;
    this.cropperOpen = true;
  }

  setInitialCropperPosition(dimensions: Dimensions): void {
    this.cropperDialogWidth = Math.min(dimensions.width + 26, window.innerWidth - 32, 920);
    this.cropperPosition = {
      x1: dimensions.width * 0.1,
      y1: dimensions.height * 0.1,
      x2: dimensions.width * 0.9,
      y2: dimensions.height * 0.9,
    };
  }

  onRecognitionMethodChange(event: Event): void {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || (target.value !== 'ai' && target.value !== 'ocr')) return;
    this.recognitionMethod = target.value;
    try {
      localStorage.setItem(this.recognitionMethodStorageKey(), this.recognitionMethod);
    } catch (error: unknown) {
      console.error('Erkennungsmethode konnte nicht gespeichert werden.', error);
      this.error = 'Die Erkennungsauswahl konnte in diesem Browser nicht gespeichert werden.';
    }
    if (this.recognitionMethod === 'ai') this.triggerWarmup();
  }

  async onImageCropped(event: ImageCroppedEvent): Promise<void> {
    const cropVersion = ++this.cropVersion;
    if (!event.blob) {
      this.croppedPhoto = null;
      this.releasePhotoPreview();
      this.cropProcessing = false;
      return;
    }
    if (this.recognitionMethod === 'ocr') {
      this.cropProcessing = false;
      this.setCroppedPhoto(event.blob, event.objectUrl);
      this.error = '';
      return;
    }

    this.cropProcessing = true;
    this.croppedPhoto = null;
    try {
      const bitmap = await createImageBitmap(event.blob);
      const canvas = document.createElement('canvas');
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      try {
        const context = canvas.getContext('2d');
        if (!context) throw new Error('Canvas-Kontext ist nicht verfügbar.');
        context.filter = 'grayscale(1)';
        context.drawImage(bitmap, 0, 0);
      } finally {
        bitmap.close();
      }
      const grayscaleBlob = await new Promise<Blob>((resolve, reject) => {
        canvas.toBlob((blob) => blob
          ? resolve(blob)
          : reject(new Error('Das zugeschnittene Bild konnte nicht komprimiert werden.')),
        'image/jpeg', 0.75);
      });
      if (cropVersion !== this.cropVersion || !this.cropperOpen) return;
      this.setCroppedPhoto(grayscaleBlob);
      this.error = '';
    } catch (error: unknown) {
      if (cropVersion === this.cropVersion) {
        console.error('Zeugnisbild konnte nicht vorbereitet werden.', error);
        this.error = 'Das zugeschnittene Zeugnisbild konnte nicht für den Upload vorbereitet werden.';
      }
    } finally {
      if (cropVersion === this.cropVersion) this.cropProcessing = false;
    }
  }

  confirmPhotoCrop(): void {
    if (!this.croppedPhoto || this.busy || this.cropProcessing) return;
    this.selectedPhoto = this.croppedPhoto;
    this.cropperOpen = false;
    this.cropperImageFile = null;
    this.cropperDialogWidth = null;
    this.photoPreviewOpen = true;
  }

  dismissPhotoCrop(): void {
    if (this.busy) return;
    this.cropVersion++;
    this.cropProcessing = false;
    this.cropperOpen = false;
    this.cropperImageFile = null;
    this.cropperDialogWidth = null;
    this.croppedPhoto = null;
    this.releasePhotoPreview();
  }

  onCropLoadFailed(): void {
    this.error = 'Das Zeugnisfoto konnte nicht geladen werden.';
    this.dismissPhotoCrop();
  }

  clearPhoto(): void {
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
  }

  dismissPhotoPreview(): void {
    if (this.busy) return;
    this.photoPreviewOpen = false;
    this.clearPhoto();
  }

  confirmPhotoRecognition(): void {
    if (!this.selectedPhoto || this.busy) return;
    this.photoPreviewOpen = false;
    this.recognizePhoto(this.selectedPhoto);
  }

  retryPhotoRecognition(): void {
    if (!this.selectedPhoto || this.busy) return;
    this.recognizePhoto(this.selectedPhoto);
  }

  saveReport(): void {
    if (!this.editing || this.busy) return;
    if (this.photoPreviewOpen || this.selectedPhoto) return;
    const report = this.prepareReport();
    if (!report) return;
    this.savePayload(report);
  }

  private prepareReport(): SchoolReportWritePayload | null {
    if (!this.editing) return null;
    const title = this.editing.title.trim();
    if (!title) {
      this.error = 'Bitte gib einen Titel an oder wähle ein Zeugnisfoto aus.';
      return null;
    }
    const report: SchoolReportWritePayload = {
      title,
      recognized_text: this.editing.recognized_text,
      subjects: this.editing.subjects
        .filter((_, index) => this.includedSubjects[index])
        .map((subject) => ({
          ...subject, name: subject.name.trim(), grade: subject.grade.trim(),
        })),
    };
    if (report.subjects.length === 0) {
      this.error = 'Bitte wähle mindestens ein Fach zum Übernehmen aus.';
      return null;
    }
    if (report.subjects.some((subject) => !subject.name || !subject.grade.trim())) {
      this.error = 'Bitte gib mindestens ein Fach und für jedes Fach eine Zensur ein.';
      return null;
    }
    const uniqueNames = new Set(report.subjects.map((subject) => subject.name.toLocaleLowerCase()));
    if (uniqueNames.size !== report.subjects.length) {
      this.error = 'Jedes Fach darf nur einmal übernommen werden.';
      return null;
    }
    this.error = '';
    return report;
  }

  private recognizePhoto(photo: File): void {
    const method = this.recognitionMethod;
    this.busy = true;
    this.processingStage = 'recognizing';
    this.error = '';
    this.recognitionMessage = method === 'ocr'
      ? 'Das Foto wird für die OCR übertragen …'
      : 'Das Foto wird für die KI-Erkennung übertragen …';
    this.publishEditorActions();
    const version = this.loadVersion;
    this.schoolService.recognize(this.userId, photo, method).pipe(
      switchMap(({ job_id }) => this.monitorRecognition(job_id)),
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        if (version !== this.loadVersion) return;
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: (job) => {
        if (version !== this.loadVersion) return;
        if (job.status === 'error') {
          this.error = job.error || 'Das Zeugnisfoto konnte nicht ausgewertet werden.';
          return;
        }
        if (job.status !== 'complete') {
          this.recognitionMessage = job.status === 'queued'
            ? 'Das Foto wurde übertragen und wartet auf die Erkennung …'
            : method === 'ocr'
              ? 'Die lokale OCR liest den Zeugnis-Ausschnitt aus …'
              : 'Das lokale Vision-Modell liest das Zeugnisfoto aus …';
          return;
        }
        if (!job.result) {
          this.error = 'Die Zeugnis-Erkennung hat kein Ergebnis zurückgegeben.';
          return;
        }
        this.recognitionResultMethod = method;
        if (this.applyRecognition(job.result)) {
          this.recognizedPhotoUrl = this.photoPreviewUrl;
          this.photoPreviewUrl = null;
          this.selectedPhoto = null;
          this.recognitionMessage = 'Erkennung abgeschlossen. Prüfe jede Zensur am Zeugnisfoto.';
        } else {
          this.recognitionMessage = 'Erkennung abgeschlossen. Das JSON-Ergebnis wird angezeigt; fehlende Angaben kannst du manuell ergänzen.';
        }
      },
      error: (error: unknown) => {
        if (version !== this.loadVersion) return;
        this.error = error instanceof TimeoutError
          ? 'Der Status der Zeugnis-Erkennung konnte nicht rechtzeitig abgefragt werden. Bitte versuche es erneut.'
          : this.errorMessage(error, 'Das Zeugnisfoto konnte nicht ausgewertet werden.');
      },
    });
  }

  private triggerWarmup(): void {
    if (this.warmupTriggered) return;
    this.warmupTriggered = true;
    this.schoolService.warmupCertificateModel().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      error: () => {},
    });
  }

  private monitorRecognition(jobId: string): Observable<SchoolReportRecognitionJob> {
    const poll = () => this.schoolService.recognitionJob(this.userId, jobId).pipe(timeout({ first: 15_000 }));
    return poll().pipe(expand((job) =>
      job.status === 'queued' || job.status === 'processing'
        ? timer(2000).pipe(switchMap(poll))
        : EMPTY,
    ));
  }

  private applyRecognition(extraction: SchoolReportRecognition): boolean {
    this.recognizedJson = JSON.stringify(JSON.parse(extraction.raw_json), null, 2);
    this.recognitionTelemetry = extraction.telemetry ?? null;
    this.recognitionDuration = typeof extraction.duration_ms === 'number' && Number.isFinite(extraction.duration_ms)
      ? `${(extraction.duration_ms / 1000).toLocaleString('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} Sekunden`
      : '';
    const title = extraction.title?.trim() ?? '';
    const uniqueSubjects = new Map<string, { name: string; grade: string; goal: string }>();
    for (const subject of extraction.subjects) {
      const name = subject.name.trim();
      if (!name) continue;
      const key = name.toLocaleLowerCase();
      const grade = subject.grade?.trim() ?? '';
      const existing = uniqueSubjects.get(key);
      if (!existing) uniqueSubjects.set(key, { name, grade, goal: '' });
      else if (!existing.grade && grade) existing.grade = grade;
    }
    const subjects = Array.from(uniqueSubjects.values());
    if (subjects.length === 0) {
      this.error = 'Es konnten keine Fächer erkannt werden. Das JSON-Ergebnis bleibt zur Prüfung sichtbar.';
      return false;
    }
    if (!this.editing) return false;
    if (title) this.editing.title = title;
    this.editing.recognized_text = '';
    this.editing.subjects = subjects;
    this.includedSubjects = subjects.map((subject) => Boolean(subject.grade));
    return true;
  }

  private savePayload(report: SchoolReportWritePayload): void {
    this.busy = true;
    this.processingStage = 'saving';
    this.publishEditorActions();
    const version = this.loadVersion;
    this.reportRequest(report).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: (saved) => this.completeSave(saved, version),
      error: (error: unknown) => {
        if (version === this.loadVersion) {
          this.error = this.errorMessage(error, 'Das Zeugnis konnte nicht gespeichert werden.');
        }
      },
    });
  }

  private reportRequest(report: SchoolReportWritePayload): Observable<SchoolReport> {
    return this.editingId === null
      ? this.schoolService.createReport(this.userId, report)
      : this.schoolService.updateReport(this.userId, this.editingId, report);
  }

  private completeSave(saved: SchoolReport, version: number): void {
    if (version !== this.loadVersion) return;
    this.reports = [saved, ...this.reports.filter((existing) => existing.id !== saved.id)];
    this.editing = null;
    this.editingId = null;
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
    this.toastService.show(true, 'Zeugnis gespeichert.');
    this.publishEditorActions();
  }

  deleteReport(report: SchoolReport): void {
    if (this.busy || !window.confirm('Zeugnis und alle zugehörigen Ziele löschen?')) return;
    this.busy = true;
    this.error = '';
    this.publishEditorActions();
    const version = this.loadVersion;
    this.schoolService.deleteReport(this.userId, report.id).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => {
        this.busy = false;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: () => {
        if (version === this.loadVersion) this.reports = this.reports.filter((item) => item.id !== report.id);
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Zeugnis konnte nicht gelöscht werden.');
      },
    });
  }

  private publishEditorActions(): void {
    this.editorActionsChange.emit({
      dirty: this.editing !== null,
      canDelete: false,
      busy: this.busy,
      save: () => this.saveReport(),
      cancel: () => this.cancelEditing(),
    });
  }

  private loadReports(): void {
    this.editing = null;
    this.editingId = null;
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.reports = [];
    this.error = '';
    this.loadRecognitionMethod();
    const version = ++this.loadVersion;
    this.loading = true;
    this.schoolService.listReports(this.userId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (reports) => {
        if (version !== this.loadVersion) return;
        this.reports = reports;
        this.loading = false;
      },
      error: (error: unknown) => {
        if (version !== this.loadVersion) return;
        this.error = this.errorMessage(error, 'Zeugnisse konnten nicht geladen werden.');
        this.loading = false;
      },
    });
  }

  private errorMessage(error: unknown, fallback: string): string {
    console.error(fallback, error);
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string'
      ? error.error.detail : fallback;
  }

  private clearSelectedPhoto(): void {
    this.cropVersion++;
    this.cropProcessing = false;
    this.selectedPhoto = null;
    this.croppedPhoto = null;
    this.cropperImageFile = null;
    this.cropperPosition = undefined;
    this.cropperOpen = false;
    this.photoPreviewOpen = false;
    this.releasePhotoPreview();
  }

  private setCroppedPhoto(blob: Blob, objectUrl?: string | null): void {
    const type = blob.type || 'image/png';
    const extension = type === 'image/jpeg' ? 'jpg' : 'png';
    this.releasePhotoPreview();
    this.croppedPhoto = new File([blob], `zeugnis.${extension}`, { type });
    this.photoPreviewUrl = objectUrl || URL.createObjectURL(blob);
  }

  private clearRecognitionReview(): void {
    this.includedSubjects = [];
    this.recognizedJson = '';
    this.recognitionDuration = '';
    this.recognitionTelemetry = null;
    this.recognitionResultMethod = null;
    if (this.recognizedPhotoUrl) URL.revokeObjectURL(this.recognizedPhotoUrl);
    this.recognizedPhotoUrl = null;
  }

  private loadRecognitionMethod(): void {
    try {
      this.recognitionMethod = localStorage.getItem(this.recognitionMethodStorageKey()) === 'ai' ? 'ai' : 'ocr';
    } catch (error: unknown) {
      console.error('Gespeicherte Erkennungsmethode konnte nicht geladen werden.', error);
      this.recognitionMethod = 'ocr';
      this.error = 'Die gespeicherte Erkennungsauswahl konnte nicht geladen werden. OCR wird verwendet.';
    }
  }

  private recognitionMethodStorageKey(): string {
    return `kalendar:certificate-recognition-method:${this.userId}`;
  }

  private releasePhotoPreview(): void {
    if (!this.photoPreviewUrl) return;
    URL.revokeObjectURL(this.photoPreviewUrl);
    this.photoPreviewUrl = null;
  }
}
