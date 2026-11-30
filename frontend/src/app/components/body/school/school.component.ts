import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SchoolReport, SchoolReportPayload, SchoolService, SchoolSubject } from '../../../services/school.service';

@Component({
  selector: 'app-school',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './school.component.html',
  styleUrl: './school.component.css',
})
export class SchoolComponent implements OnInit {
  private readonly schoolService = inject(SchoolService);
  private readonly calendarService = inject(CalendarService);
  private readonly authService = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);

  children: User[] = [];
  selectedUserId: number | null = null;
  reports: SchoolReport[] = [];
  loading = false;
  busy = false;
  error = '';
  editing: SchoolReportPayload | null = null;
  editingId: number | null = null;
  private loadVersion = 0;

  ngOnInit(): void {
    this.calendarService.users$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((users) => {
      const account = this.authService.currentAccount;
      this.children = users.filter((user) =>
        user.is_active && (user.role === 'child_10' || user.role === 'child_14')
        && (account?.role === 'admin' || account?.role === 'adult'
          || ((account?.role === 'child' || account?.role === 'teen') && account.profile_id === user.id)),
      );
      if (!this.children.some((child) => child.id === this.selectedUserId)) {
        this.selectChild(this.children[0]?.id ?? null);
      }
    });
  }

  selectChild(userId: number | null): void {
    this.selectedUserId = userId;
    this.editing = null;
    this.editingId = null;
    this.reports = [];
    this.error = '';
    const version = ++this.loadVersion;
    if (userId === null) {
      this.loading = false;
      return;
    }
    this.loading = true;
    this.schoolService.listReports(userId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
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

  newReport(): void {
    this.editingId = null;
    this.editing = { title: '', recognized_text: '', subjects: [] };
    this.error = '';
  }

  editReport(report: SchoolReport): void {
    this.editingId = report.id;
    this.editing = {
      title: report.title,
      recognized_text: report.recognized_text,
      subjects: report.subjects.map((subject) => ({ ...subject })),
    };
    this.error = '';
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

  readPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.selectedUserId === null) return;
    const file = input.files[0];
    input.value = '';
    if (file.size > 8 * 1024 * 1024) {
      this.error = 'Das Foto darf höchstens 8 MB groß sein.';
      return;
    }
    this.error = '';
    this.busy = true;
    const version = this.loadVersion;
    this.schoolService.recognize(this.selectedUserId, file).pipe(
      takeUntilDestroyed(this.destroyRef),
      finalize(() => this.busy = false),
    ).subscribe({
      next: ({ text }) => {
        if (version === this.loadVersion && this.editing) this.editing.recognized_text = text;
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Foto konnte nicht eingelesen werden.');
      },
    });
  }

  saveReport(): void {
    if (this.selectedUserId === null || !this.editing || this.busy) return;
    const report: SchoolReportPayload = {
      title: this.editing.title.trim(),
      recognized_text: this.editing.recognized_text,
      subjects: this.editing.subjects.map((subject) => ({
        ...subject, name: subject.name.trim(),
      })),
    };
    if (!report.title || report.subjects.some((subject) => !subject.name)) {
      this.error = 'Bitte gib einen Titel und für jedes Fach einen Namen ein.';
      return;
    }
    this.busy = true;
    this.error = '';
    const version = this.loadVersion;
    const request = this.editingId === null
      ? this.schoolService.createReport(this.selectedUserId, report)
      : this.schoolService.updateReport(this.selectedUserId, this.editingId, report);
    request.pipe(takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false)).subscribe({
      next: (saved) => {
        if (version !== this.loadVersion) return;
        this.reports = [saved, ...this.reports.filter((existing) => existing.id !== saved.id)];
        this.editing = null;
        this.editingId = null;
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Zeugnis konnte nicht gespeichert werden.');
      },
    });
  }

  deleteReport(report: SchoolReport): void {
    if (this.selectedUserId === null || this.busy || !window.confirm('Zeugnis und alle zugehörigen Ziele löschen?')) return;
    this.busy = true;
    this.error = '';
    const version = this.loadVersion;
    this.schoolService.deleteReport(this.selectedUserId, report.id).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: () => {
        if (version === this.loadVersion) this.reports = this.reports.filter((item) => item.id !== report.id);
      },
      error: (error: unknown) => {
        if (version === this.loadVersion) this.error = this.errorMessage(error, 'Das Zeugnis konnte nicht gelöscht werden.');
      },
    });
  }

  private errorMessage(error: unknown, fallback: string): string {
    console.error(fallback, error);
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string'
      ? error.error.detail : fallback;
  }
}
