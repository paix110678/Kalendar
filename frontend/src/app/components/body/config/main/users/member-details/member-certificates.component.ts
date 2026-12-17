import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, HostListener, Input, OnChanges, OnDestroy, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ImageCropperComponent, ImageCroppedEvent } from 'ngx-image-cropper';
import { EMPTY, Observable, TimeoutError, expand, finalize, switchMap, tap, timeout, timer } from 'rxjs';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { ToastService } from '../../../../../../services/toast.service';
import {
  SchoolReport, SchoolReportPayload, SchoolReportRecognition, SchoolReportRecognitionJob, SchoolReportTelemetry,
  SchoolReportWritePayload, SchoolService,
} from '../../../../../../services/school.service';
import { csrfTokenFromCookie } from '../../../../../../services/auth.interceptor';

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
  error = '';
  editing: SchoolReportPayload | null = null;
  editingId: number | null = null;
  selectedPhoto: File | null = null;
  croppedPhoto: File | null = null;
  photoPreviewUrl: string | null = null;
  recognizedPhotoUrl: string | null = null;
  gradeSuggestions: (string | null)[] = [];
  ungradedSubjects: boolean[] = [];
  recognizedJson = '';
  recognitionDuration = '';
  recognitionTelemetry: SchoolReportTelemetry | null = null;
  cropperOpen = false;
  cropperImageFile: File | null = null;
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
    this.gradeSuggestions.push(null);
    this.ungradedSubjects.push(false);
  }

  removeSubject(index: number): void {
    this.editing?.subjects.splice(index, 1);
    this.gradeSuggestions.splice(index, 1);
    this.ungradedSubjects.splice(index, 1);
  }

  acceptGradeSuggestion(index: number): void {
    const suggestion = this.gradeSuggestions[index];
    if (!this.editing || !suggestion || !this.editing.subjects[index]) return;
    this.editing.subjects[index].grade = suggestion;
    this.gradeSuggestions[index] = null;
  }

  onGradeChange(index: number): void {
    this.gradeSuggestions[index] = null;
    this.ungradedSubjects[index] = false;
  }

  selectPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const file = input.files[0];
    input.value = '';
    this.triggerWarmup();
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
    this.cropperImageFile = file;
    this.cropperOpen = true;
  }

  async onImageCropped(event: ImageCroppedEvent): Promise<void> {
    if (!event.blob) {
      this.croppedPhoto = null;
      return;
    }
    const cropVersion = ++this.cropVersion;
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
      this.releasePhotoPreview();
      this.croppedPhoto = new File([grayscaleBlob], 'zeugnis.jpg', {
        type: 'image/jpeg',
        lastModified: Date.now(),
      });
      this.photoPreviewUrl = URL.createObjectURL(grayscaleBlob);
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
    this.photoPreviewOpen = true;
  }

  dismissPhotoCrop(): void {
    if (this.busy) return;
    this.cropVersion++;
    this.cropProcessing = false;
    this.cropperOpen = false;
    this.cropperImageFile = null;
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
      subjects: this.editing.subjects.map((subject) => ({
        ...subject, name: subject.name.trim(), grade: subject.grade.trim(),
      })),
    };
    if (report.subjects.length === 0 || report.subjects.some((subject) => !subject.name || !subject.grade.trim())) {
      this.error = 'Bitte gib mindestens ein Fach und für jedes Fach eine Zensur ein.';
      return null;
    }
    this.error = '';
    return report;
  }

  private recognizePhoto(photo: File): void {
    this.busy = true;
    this.processingStage = 'recognizing';
    this.error = '';
    this.recognitionMessage = 'Das Foto wird übertragen …';
    this.publishEditorActions();
    void this.recognizePhotoStream(photo);
  }

  private triggerWarmup(): void {
    if (this.warmupTriggered) return;
    this.warmupTriggered = true;
    this.schoolService.warmupCertificateModel().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      error: () => {},
    });
  }

  private async recognizePhotoStream(photo: File): Promise<void> {
    const version = this.loadVersion;
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 330_000);
    const rawGradeMap: Record<string, string> = {};
    try {
      const csrfToken = csrfTokenFromCookie();
      const response = await fetch(this.schoolService.certificateExtractStreamUrl(), {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': photo.type || 'application/octet-stream',
          ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
        },
        body: photo,
        signal: controller.signal,
      });
      if (!response.ok) {
        let detail = 'Das Zeugnisfoto konnte nicht ausgewertet werden.';
        const statusDetail = `HTTP ${response.status}`;
        try {
          const body = await response.json();
          if (typeof body?.detail === 'string') detail = body.detail;
        } catch {}
        throw new Error(`${detail} (${statusDetail})`);
      }
      if (!response.body) throw new Error('Der Live-Stream wurde nicht unterstützt.');

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      this.recognitionMessage = 'Das Qwen-Vision-Modell liest das Zeugnisfoto live aus …';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let newline = buffer.indexOf('\n');
        while (newline >= 0) {
          const line = buffer.slice(0, newline).trim();
          buffer = buffer.slice(newline + 1);
          if (line) this.processRecognitionStreamLine(line, rawGradeMap, version);
          newline = buffer.indexOf('\n');
        }
      }
      if (buffer.trim()) this.processRecognitionStreamLine(buffer.trim(), rawGradeMap, version);
    } catch (error: unknown) {
      if (version === this.loadVersion) {
        this.error = error instanceof DOMException && error.name === 'AbortError'
          ? 'Die Zeugnis-Auswertung hat länger als 5 Minuten gedauert und wurde abgebrochen. Bereits erkannte Fächer bleiben sichtbar; du kannst das Foto erneut auswerten.'
          : error instanceof Error
            ? error.message
            : 'Das Zeugnisfoto konnte nicht ausgewertet werden.';
      }
    } finally {
      window.clearTimeout(timeoutId);
      if (version === this.loadVersion) {
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }
    }
  }

  private processRecognitionStreamLine(line: string, rawGradeMap: Record<string, string>, version: number): void {
    if (version !== this.loadVersion || !this.editing) return;
    let event: {
      type: 'item' | 'done' | 'error' | 'raw';
      subject?: string;
      grade?: string;
      telemetry?: SchoolReportTelemetry;
      error?: string;
      text?: string;
    };
    try {
      event = JSON.parse(line);
    } catch {
      this.error = 'Die Live-Ausgabe des Zeugnis-Modells war ungültig.';
      return;
    }
    if (event.type === 'raw' && typeof event.text === 'string') {
      this.recognizedJson = event.text;
      return;
    }
    if (event.type === 'item' && event.subject && typeof event.grade === 'string') {
      rawGradeMap[event.subject] = event.grade;
      this.recognizedJson = JSON.stringify(rawGradeMap, null, 2);
      let index = this.editing.subjects.findIndex((subject) =>
        subject.name.trim().toLocaleLowerCase('de-DE') === event.subject?.trim().toLocaleLowerCase('de-DE'),
      );
      if (index < 0) {
        this.editing.subjects.push({ name: event.subject, grade: '', goal: '' });
        index = this.editing.subjects.length - 1;
        this.gradeSuggestions.push(null);
        this.ungradedSubjects.push(false);
      }
      this.editing.subjects[index].grade = event.grade;
      this.gradeSuggestions[index] = event.grade;
      this.ungradedSubjects[index] = false;
      this.recognitionMessage = 'Live-Erkennung läuft: Fächer werden sofort eingeblendet …';
      return;
    }
    if (event.type === 'error') {
      this.error = event.error || 'Das lokale Zeugnis-Modell konnte nicht auswerten.';
      return;
    }
    if (event.type === 'done') {
      this.recognitionTelemetry = event.telemetry ?? null;
      this.recognitionDuration = '';
      if (Object.keys(rawGradeMap).length === 0) {
        this.recognizedJson = '{}';
        this.error = 'keine Fächer mit sicher erkannten Zensuren wurden erkannt.';
        this.recognitionMessage = 'Erkennung abgeschlossen. Das JSON-Ergebnis wird angezeigt; fehlende Angaben kannst du manuell ergänzen.';
      } else {
        this.recognizedPhotoUrl = this.photoPreviewUrl;
        this.photoPreviewUrl = null;
        this.selectedPhoto = null;
        this.recognitionMessage = 'Live-Erkennung abgeschlossen. Prüfe jede Zensur am Zeugnisfoto.';
      }
    }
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
    const subjects = extraction.subjects.map((subject) => ({
      name: subject.name.trim(),
      grade: '',
      goal: '',
    }));
    if (subjects.length === 0 || subjects.some((subject) => !subject.name)) {
      this.error = 'Es konnten keine Fächer mit sicher erkannten Zensuren übernommen werden. Das JSON-Ergebnis bleibt zur Prüfung sichtbar.';
      return false;
    }
    if (!this.editing) return false;
    if (title) this.editing.title = title;
    this.editing.recognized_text = '';
    this.editing.subjects = subjects;
    this.gradeSuggestions = extraction.subjects.map((subject) => subject.grade?.trim() || null);
    this.ungradedSubjects = extraction.subjects.map((subject) => !subject.grade?.trim());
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
    this.cropperOpen = false;
    this.photoPreviewOpen = false;
    this.releasePhotoPreview();
  }

  private clearRecognitionReview(): void {
    this.gradeSuggestions = [];
    this.ungradedSubjects = [];
    this.recognizedJson = '';
    this.recognitionDuration = '';
    this.recognitionTelemetry = null;
    if (this.recognizedPhotoUrl) URL.revokeObjectURL(this.recognizedPhotoUrl);
    this.recognizedPhotoUrl = null;
  }

  private releasePhotoPreview(): void {
    if (!this.photoPreviewUrl) return;
    URL.revokeObjectURL(this.photoPreviewUrl);
    this.photoPreviewUrl = null;
  }
}
