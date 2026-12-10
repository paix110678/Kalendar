import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, HostListener, Input, OnChanges, OnDestroy, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Observable, finalize } from 'rxjs';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { ToastService } from '../../../../../../services/toast.service';
import { SchoolReport, SchoolReportPayload, SchoolReportRecognition, SchoolReportWritePayload, SchoolService } from '../../../../../../services/school.service';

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
  photoPreviewOpen = false;
  private loadVersion = 0;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['userId'] && this.userId !== undefined) this.loadReports();
  }

  ngOnDestroy(): void {
    this.releasePhotoPreview();
  }

  @HostListener('document:keydown.escape')
  handlePreviewEscape(): void {
    if (this.photoPreviewOpen) this.dismissPhotoPreview();
  }

  newReport(): void {
    this.editingId = null;
    this.clearSelectedPhoto();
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
    this.recognitionMessage = '';
    this.error = '';
    this.publishEditorActions();
  }

  addSubject(): void {
    this.editing?.subjects.push({ name: '', grade: '', goal: '' });
  }

  removeSubject(index: number): void {
    this.editing?.subjects.splice(index, 1);
  }

  selectPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length) return;
    const file = input.files[0];
    input.value = '';
    this.clearSelectedPhoto();
    this.recognitionMessage = '';
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      this.error = 'Bitte wähle ein JPEG- oder PNG-Bild aus.';
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      this.error = 'Das Foto darf höchstens 8 MB groß sein.';
      return;
    }
    this.error = '';
    this.selectedPhoto = file;
    this.photoPreviewUrl = URL.createObjectURL(file);
    this.photoPreviewOpen = true;
  }

  clearPhoto(): void {
    this.clearSelectedPhoto();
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
    this.recognitionMessage = '';
    this.publishEditorActions();
    const version = this.loadVersion;
    this.schoolService.recognize(this.userId, photo).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        this.busy = false;
        this.processingStage = null;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: (extraction) => {
        if (version !== this.loadVersion || !this.editing) return;
        if (this.applyRecognition(extraction)) {
          this.clearSelectedPhoto();
          this.recognitionMessage = 'Erkennung abgeschlossen. Bitte prüfe die Angaben und speichere das Zeugnis anschließend.';
        }
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) {
          this.error = this.errorMessage(error, 'Das Zeugnisfoto konnte nicht ausgewertet werden.');
        }
      },
    });
  }

  private applyRecognition(extraction: SchoolReportRecognition): boolean {
    const title = extraction.title.trim();
    const subjects = extraction.subjects.map((subject) => ({
      name: subject.name.trim(),
      grade: subject.grade.trim(),
      goal: '',
    }));
    if (!title || subjects.length === 0 || subjects.some((subject) => !subject.name || !subject.grade)) {
      this.error = 'Schulname, Halbjahr, Jahr sowie Fächer und Zensuren konnten nicht zuverlässig erkannt werden.';
      return false;
    }
    if (!this.editing) return false;
    this.editing.title = title;
    this.editing.recognized_text = '';
    this.editing.subjects = subjects;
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
    this.selectedPhoto = null;
    this.photoPreviewOpen = false;
    this.releasePhotoPreview();
  }

  private releasePhotoPreview(): void {
    if (!this.photoPreviewUrl) return;
    URL.revokeObjectURL(this.photoPreviewUrl);
    this.photoPreviewUrl = null;
  }
}
