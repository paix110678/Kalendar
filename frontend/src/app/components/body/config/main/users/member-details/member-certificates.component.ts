import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, Input, OnChanges, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { SchoolReport, SchoolReportPayload, SchoolReportWritePayload, SchoolService, SchoolSubject } from '../../../../../../services/school.service';

@Component({
  selector: 'app-member-certificates',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './member-certificates.component.html',
  styleUrl: './member-certificates.component.css',
})
export class MemberCertificatesComponent implements OnChanges {
  @Input({ required: true }) userId!: number;
  @Output() editorActionsChange = new EventEmitter<AdminEditorActions>();

  private readonly schoolService = inject(SchoolService);
  private readonly destroyRef = inject(DestroyRef);

  reports: SchoolReport[] = [];
  loading = false;
  busy = false;
  error = '';
  editing: SchoolReportPayload | null = null;
  editingId: number | null = null;
  private loadVersion = 0;

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['userId'] && this.userId !== undefined) this.loadReports();
  }

  newReport(): void {
    this.editingId = null;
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
    this.error = '';
    this.publishEditorActions();
  }

  addSubject(): void {
    this.editing?.subjects.push({ name: '', grade: '', goal: '' });
  }

  removeSubject(index: number): void {
    this.editing?.subjects.splice(index, 1);
  }

  get subjectSuggestions(): SchoolSubject[] {
    if (!this.editing) return [];
    const existing = new Set(this.editing.subjects.map((subject) => subject.name.toLocaleLowerCase('de-DE')));
    const suggestions: SchoolSubject[] = [];
    for (const line of this.editing.recognized_text.split(/\r?\n/)) {
      const match = line.trim().match(
        /^([\p{L}][\p{L} ./()-]{0,59}?)(?:\s*:\s*|\s+)(sehr gut|gut|befriedigend|ausreichend|mangelhaft|ungenügend|[1-6][+-]?)$/iu,
      );
      if (!match) continue;
      const name = match[1].trim();
      const key = name.toLocaleLowerCase('de-DE');
      if (existing.has(key)) continue;
      existing.add(key);
      suggestions.push({ name, grade: match[2], goal: '' });
    }
    return suggestions;
  }

  addSuggestions(): void {
    if (this.editing) this.editing.subjects.push(...this.subjectSuggestions);
  }

  updateTitleFromText(text: string): void {
    if (!this.editing) return;
    if (this.editing.title.trim()) return;
    this.editing.title = text.split(/\r?\n/).map((line) => line.trim()).find(Boolean)?.slice(0, 100) ?? '';
  }

  readPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length) return;
    const file = input.files[0];
    input.value = '';
    if (!['image/jpeg', 'image/png'].includes(file.type)) {
      this.error = 'Bitte wähle ein JPEG- oder PNG-Bild aus.';
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      this.error = 'Das Foto darf höchstens 8 MB groß sein.';
      return;
    }
    this.error = '';
    this.busy = true;
    const version = this.loadVersion;
    this.schoolService.recognize(this.userId, file).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => {
        this.busy = false;
        this.publishEditorActions();
      }),
    ).subscribe({
      next: ({ text }) => {
        if (version === this.loadVersion && this.editing) {
          this.editing.recognized_text = text;
          this.updateTitleFromText(text);
        }
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Foto konnte nicht eingelesen werden.');
      },
    });
    this.publishEditorActions();
  }

  saveReport(): void {
    if (!this.editing || this.busy) return;
    const title = this.editing.title.trim();
    if (!title) {
      this.error = 'Bitte gib einen Titel an oder lies zuerst ein Foto ein.';
      return;
    }
    const report: SchoolReportWritePayload = {
      title,
      recognized_text: this.editing.recognized_text,
      subjects: this.editing.subjects.map((subject) => ({
        ...subject, name: subject.name.trim(),
      })),
    };
    if (report.subjects.length === 0 || report.subjects.some((subject) => !subject.name || !subject.grade.trim())) {
      this.error = 'Bitte gib mindestens ein Fach und für jedes Fach eine Zensur ein.';
      return;
    }
    this.busy = true;
    this.error = '';
    this.publishEditorActions();
    const version = this.loadVersion;
    const request = this.editingId === null
      ? this.schoolService.createReport(this.userId, report)
      : this.schoolService.updateReport(this.userId, this.editingId, report);
    request.pipe(takeUntilDestroyed(this.destroyRef), finalize(() => {
      this.busy = false;
      this.publishEditorActions();
    })).subscribe({
      next: (saved) => {
        if (version !== this.loadVersion) return;
        this.reports = [saved, ...this.reports.filter((existing) => existing.id !== saved.id)];
        this.editing = null;
        this.editingId = null;
        this.publishEditorActions();
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Zeugnis konnte nicht gespeichert werden.');
      },
    });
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
}
