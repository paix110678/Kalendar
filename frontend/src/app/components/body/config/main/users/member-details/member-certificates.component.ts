import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, HostListener, Input, OnChanges, OnDestroy, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { EMPTY, Observable, TimeoutError, expand, finalize, switchMap, tap, timeout, timer } from 'rxjs';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { ToastService } from '../../../../../../services/toast.service';
import { compressHomeworkPhoto } from '../../../../../../services/homework-image';
import {
  SchoolReport, SchoolReportPayload, SchoolReportRecognition, SchoolReportRecognitionJob, SchoolReportWritePayload,
  SchoolService,
} from '../../../../../../services/school.service';

@Component({
  selector: 'app-member-certificates',
  standalone: true,
  imports: [CommonModule, FormsModule],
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
  photoPreviewUrl: string | null = null;
  recognizedPhotoUrl: string | null = null;
  gradeSuggestions: (string | null)[] = [];
  ungradedSubjects: boolean[] = [];
  recognizedJson = '';
  recognizedText = '';
  ocrComplete = false;
  aiFailed = false;
  recognitionJobId: string | null = null;
  photoPreviewOpen = false;
  photoPreparing = false;
  private loadVersion = 0;
  private photoVersion = 0;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['userId'] && this.userId !== undefined) this.loadReports();
  }

  ngOnDestroy(): void {
    this.photoVersion++;
    this.photoPreparing = false;
    this.releasePhotoPreview();
    this.clearRecognitionReview();
  }

  @HostListener('document:keydown.escape')
  handlePreviewEscape(): void {
    if (this.photoPreviewOpen) this.dismissPhotoPreview();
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

  async selectPhoto(event: Event): Promise<void> {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const file = input.files[0];
    input.value = '';
    this.clearSelectedPhoto();
    this.clearRecognitionReview();
    this.recognitionMessage = '';
    this.error = '';
    const version = this.photoVersion;
    this.photoPreparing = true;
    try {
      const photo = await compressHomeworkPhoto(file, 1800, 8 * 1024 * 1024, 0.9);
      if (version !== this.photoVersion) return;
      this.selectedPhoto = photo;
      this.photoPreviewUrl = URL.createObjectURL(photo);
      this.photoPreviewOpen = true;
    } catch (error) {
      if (version === this.photoVersion) {
        this.error = this.errorMessage(error, 'Das Zeugnisfoto konnte nicht vorbereitet werden.');
      }
    } finally {
      if (version === this.photoVersion) this.photoPreparing = false;
    }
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
    const version = this.loadVersion;
    this.schoolService.recognize(this.userId, photo).pipe(
      timeout({ first: 110_000 }),
      tap(({ job_id }) => {
        this.recognitionJobId = job_id;
        this.recognitionMessage = 'Foto angekommen. Die OCR wurde eingereiht …';
      }),
      switchMap(({ job_id }) => this.monitorRecognition(job_id)),
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: (job) => {
        if (version !== this.loadVersion || !this.editing) return;
        if (job.status === 'queued') {
          this.recognitionMessage = 'Foto angekommen. Die OCR wartet auf die lokale Texterkennung …';
          return;
        }
        if (job.status === 'processing') {
          this.recognitionMessage = 'Das Zeugnisfoto wird lokal eingelesen …';
          return;
        }
        if (job.status === 'ocr_complete') {
          if (!job.ocr_text) {
            this.error = 'Der OCR-Text ist leer. Bitte versuche es erneut.';
            return;
          }
          this.recognizedText = job.ocr_text;
          this.ocrComplete = true;
          this.recognitionMessage = 'OCR fertig. Prüfe den Text, bevor du die lokale KI startest.';
          return;
        }
        if (job.status === 'error') {
          this.error = job.error || 'Das Zeugnisfoto konnte nicht ausgewertet werden.';
          return;
        }
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) {
          this.error = error instanceof TimeoutError
            ? 'Der Server hat den Upload oder den Erkennungsstatus nicht rechtzeitig beantwortet. Bitte versuche es erneut.'
            : this.errorMessage(error, 'Das Zeugnisfoto konnte nicht ausgewertet werden.');
        }
      },
    });
  }

  startAiRecognition(): void {
    if (!this.recognitionJobId || !this.ocrComplete || this.busy) return;
    this.busy = true;
    this.processingStage = 'recognizing';
    this.aiFailed = false;
    this.error = '';
    this.recognitionMessage = 'Die lokale KI wertet den OCR-Text aus …';
    this.publishEditorActions();
    const version = this.loadVersion;
    const jobId = this.recognitionJobId;
    this.schoolService.analyzeRecognition(this.userId, jobId).pipe(
      timeout({ first: 110_000 }),
      switchMap(() => this.monitorRecognition(jobId)),
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: (job) => {
        if (version !== this.loadVersion || !this.editing) return;
        if (job.status === 'processing') {
          this.recognitionMessage = 'Die lokale KI wertet den OCR-Text aus …';
          return;
        }
        if (job.status === 'error') {
          this.aiFailed = true;
          this.error = job.error || 'Der OCR-Text konnte nicht durch die lokale KI ausgewertet werden.';
          this.recognitionMessage = 'Der OCR-Text bleibt sichtbar. Nach einer Prompt-Änderung kannst du die KI erneut starten.';
          return;
        }
        if (job.status !== 'complete' || !job.result) {
          this.error = 'Die Zeugnis-Erkennung hat kein Ergebnis zurückgegeben. Bitte versuche es erneut.';
          return;
        }
        if (this.applyRecognition(job.result)) {
          this.ocrComplete = false;
          this.recognitionJobId = null;
          this.recognizedPhotoUrl = this.photoPreviewUrl;
          this.photoPreviewUrl = null;
          this.selectedPhoto = null;
          this.recognitionMessage = 'Erkennung fertig. Prüfe jede Zensur am Foto; KI-Vorschläge werden nicht automatisch eingetragen.';
        }
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) {
          this.aiFailed = true;
          this.error = error instanceof TimeoutError
            ? 'Der Server hat den KI-Status nicht rechtzeitig beantwortet. Bitte versuche es erneut.'
            : this.errorMessage(error, 'Der OCR-Text konnte nicht durch die lokale KI ausgewertet werden.');
        }
      },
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
    const title = extraction.title.trim();
    const subjects = extraction.subjects.map((subject) => ({
      name: subject.name.trim(),
      grade: '',
      goal: '',
    }));
    if (!title || subjects.length === 0 || subjects.some((subject) => !subject.name)) {
      this.error = 'Schulname, Halbjahr, Jahr oder Fächer konnten nicht zuverlässig erkannt werden.';
      return false;
    }
    if (!this.editing) return false;
    this.editing.title = title;
    this.editing.recognized_text = '';
    this.editing.subjects = subjects;
    this.gradeSuggestions = extraction.subjects.map((subject) => subject.grade?.trim() || null);
    this.ungradedSubjects = extraction.subjects.map((subject) => !subject.grade?.trim());
    this.recognizedJson = JSON.stringify(JSON.parse(extraction.raw_json), null, 2);
    this.recognizedText = extraction.ocr_text;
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
    this.photoVersion++;
    this.photoPreparing = false;
    this.selectedPhoto = null;
    this.photoPreviewOpen = false;
    this.releasePhotoPreview();
  }

  private clearRecognitionReview(): void {
    this.gradeSuggestions = [];
    this.ungradedSubjects = [];
    this.recognizedJson = '';
    this.recognizedText = '';
    this.ocrComplete = false;
    this.aiFailed = false;
    this.recognitionJobId = null;
    if (this.recognizedPhotoUrl) URL.revokeObjectURL(this.recognizedPhotoUrl);
    this.recognizedPhotoUrl = null;
  }

  private releasePhotoPreview(): void {
    if (!this.photoPreviewUrl) return;
    URL.revokeObjectURL(this.photoPreviewUrl);
    this.photoPreviewUrl = null;
  }
}
