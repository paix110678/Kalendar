import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { HomeworkAttempt, HomeworkMode, HomeworkService, SavedExercise } from '../../../services/homework.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { compressHomeworkPhoto } from '../../../services/homework-image';

@Component({
  selector: 'app-homework',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './homework.component.html',
  styleUrl: './homework.component.css',
})
export class HomeworkComponent implements OnInit {
  private readonly homeworkService = inject(HomeworkService);
  private readonly calendarService = inject(CalendarService);
  private readonly authService = inject(AuthService);
  private readonly sessionBoundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);

  children: User[] = [];
  selectedUserId: number | null = null;
  subject = '';
  mode: HomeworkMode = 'explain';
  hint = '';
  workflow: 'practice' | 'photo' = 'practice';
  exercise = '';
  exerciseReady = false;
  savedExercises: SavedExercise[] = [];
  loadingExercises = false;
  evaluation: HomeworkAttempt | null = null;
  private exerciseId: number | null = null;
  private historyController: AbortController | null = null;
  private exerciseSubject = '';
  private exerciseHint = '';
  image: File | null = null;
  imageUrl: string | null = null;
  answer = '';
  status = '';
  error = '';
  busy = false;
  private operationId = 0;
  private abortController: AbortController | null = null;

  constructor() {
    this.sessionBoundary.changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.cancel();
      this.historyController?.abort();
      this.savedExercises = [];
      this.clearPrivateContent();
      this.selectedUserId = null;
    });
    this.destroyRef.onDestroy(() => {
      this.cancel();
      this.historyController?.abort();
      this.revokeImageUrl();
    });
  }

  ngOnInit(): void {
    this.calendarService.users$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((users) => {
      const account = this.authService.currentAccount;
      this.children = users.filter((user) =>
        (user.role === 'child_10' || user.role === 'child_14')
        && (account?.role === 'admin' || account?.role === 'adult'
          || ((account?.role === 'child' || account?.role === 'teen') && account.profile_id === user.id)),
      );
      if (!this.children.some((child) => child.id === this.selectedUserId)) {
        this.selectChild(this.children[0]?.id ?? null);
      }
    });
  }

  selectChild(userId: number | null): void {
    this.cancel();
    this.selectedUserId = userId;
    this.clearPrivateContent();
    this.savedExercises = [];
    this.historyController?.abort();
    if (userId !== null) void this.loadExercises(userId);
  }

  async readPhoto(event: Event): Promise<void> {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || !target.files?.length || this.busy) return;
    const source = target.files[0];
    target.value = '';
    this.clearPhoto();
    this.error = '';
    this.answer = '';
    this.evaluation = null;
    this.status = '';
    this.busy = true;
    const operationId = ++this.operationId;
    try {
      const image = await compressHomeworkPhoto(source);
      if (operationId !== this.operationId) return;
      this.setImage(image);
      this.status = 'Das Foto ist verkleinert und bereit.';
    } catch (error) {
      if (operationId === this.operationId) this.error = this.errorMessage(error, 'Das Foto konnte nicht verarbeitet werden.');
    } finally {
      if (operationId === this.operationId) this.busy = false;
    }
  }

  async solve(): Promise<void> {
    if (this.busy || !this.image || this.selectedUserId === null) return;
    if (this.workflow === 'practice' && (!this.exerciseReady || this.exerciseId === null)) return;
    if (this.workflow === 'practice' && this.exercise.length > 6000) {
      this.error = 'Die Übungsaufgabe ist zu lang zum Prüfen. Bitte erstelle eine neue.';
      return;
    }
    if (this.subject.trim().length > 100 || this.hint.trim().length > 1000) {
      this.error = 'Fach und Hinweis dürfen höchstens 100 beziehungsweise 1000 Zeichen enthalten.';
      return;
    }
    this.busy = true;
    this.error = '';
    this.answer = '';
    this.evaluation = null;
    this.status = 'Das Bild wird gesendet. Falls die KI gerade beschäftigt ist, warte bitte.';
    const operationId = ++this.operationId;
    const controller = new AbortController();
    this.abortController = controller;
    let completed = false;
    try {
      for await (const event of this.homeworkService.solve(
        this.selectedUserId,
        {
          image: this.image,
          subject: this.workflow === 'practice' ? this.exerciseSubject : this.subject.trim(),
          mode: this.workflow === 'practice' ? 'check' : this.mode,
          hint: this.workflow === 'practice' ? this.exerciseHint : this.hint.trim(),
          ...(this.workflow === 'practice' ? { exercise: String(this.exerciseId) } : {}),
        },
        controller.signal,
      )) {
        if (operationId !== this.operationId) return;
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'token') this.answer += event.text;
        if (event.type === 'done') {
          if (this.workflow === 'practice') {
            const result: unknown = JSON.parse(this.answer);
            if (!this.isEvaluation(result)) throw new Error('Die Bewertung ist ungültig.');
            this.evaluation = { ...result, id: Number(event.text), created_at: '' };
            this.answer = '';
            void this.loadExercises(this.selectedUserId);
          }
          completed = true;
          this.status = this.workflow === 'practice'
            ? 'Die Bewertung wurde gespeichert. Bitte prüfe sie sorgfältig.'
            : 'Die Antwort ist fertig. Bitte prüfe sie sorgfältig.';
        }
      }
    } catch (error) {
      if (!controller.signal.aborted && operationId === this.operationId) {
        this.error = this.errorMessage(error, 'Die Aufgabe konnte nicht bearbeitet werden.');
        this.status = '';
      }
    } finally {
      if (!completed) controller.abort();
      if (this.abortController === controller) this.abortController = null;
      if (operationId === this.operationId) this.busy = false;
    }
  }

  async createExercise(): Promise<void> {
    if (this.busy || this.selectedUserId === null) return;
    if (!this.subject.trim()) {
      this.error = 'Bitte gib ein Fach ein.';
      return;
    }
    this.exercise = '';
    this.exerciseReady = false;
    this.exerciseId = null;
    this.evaluation = null;
    this.clearPhoto();
    this.answer = '';
    this.error = '';
    this.busy = true;
    this.status = 'Die Anfrage wird gesendet. Falls die KI gerade beschäftigt ist, warte bitte.';
    const operationId = ++this.operationId;
    const controller = new AbortController();
    this.abortController = controller;
    const subject = this.subject.trim();
    const hint = this.hint.trim();
    try {
      for await (const event of this.homeworkService.createExercise(
        this.selectedUserId, subject, hint, controller.signal,
      )) {
        if (operationId !== this.operationId) return;
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'token') this.exercise += event.text;
        if (event.type === 'done') {
          const id = Number(event.text);
          if (!Number.isSafeInteger(id) || id < 1) throw new Error('Die Übungsaufgabe konnte nicht gespeichert werden.');
          this.exerciseId = id;
          this.exerciseSubject = subject;
          this.exerciseHint = hint;
          this.exerciseReady = true;
          this.status = 'Die Übungsaufgabe wurde gespeichert. Löse sie und fotografiere deine Lösung.';
          void this.loadExercises(this.selectedUserId);
        }
      }
    } catch (error) {
      if (!controller.signal.aborted && operationId === this.operationId) {
        this.error = this.errorMessage(error, 'Die Übungsaufgabe konnte nicht erstellt werden.');
        this.status = '';
      }
    } finally {
      if (!this.exerciseReady) controller.abort();
      if (this.abortController === controller) this.abortController = null;
      if (operationId === this.operationId) this.busy = false;
    }
  }

  changeWorkflow(workflow: 'practice' | 'photo'): void {
    this.cancel();
    this.clearPrivateContent();
    this.workflow = workflow;
  }

  repeatExercise(exercise: SavedExercise): void {
    this.cancel();
    this.clearPrivateContent();
    this.workflow = 'practice';
    this.exerciseId = exercise.id;
    this.exercise = exercise.exercise;
    this.exerciseSubject = exercise.subject;
    this.exerciseHint = exercise.hint;
    this.subject = exercise.subject;
    this.hint = exercise.hint;
    this.exerciseReady = true;
    this.status = 'Übungsaufgabe geladen. Wähle ein neues Lösungsbild aus.';
  }

  async loadExercises(userId: number): Promise<void> {
    this.historyController?.abort();
    const controller = new AbortController();
    this.historyController = controller;
    this.loadingExercises = true;
    try {
      const exercises = await this.homeworkService.listExercises(userId, controller.signal);
      if (!controller.signal.aborted && this.selectedUserId === userId) this.savedExercises = exercises;
    } catch (error) {
      if (!controller.signal.aborted) this.error = this.errorMessage(error, 'Gespeicherte Aufgaben konnten nicht geladen werden.');
    } finally {
      if (this.historyController === controller) {
        this.loadingExercises = false;
        this.historyController = null;
      }
    }
  }

  async deleteExercise(exercise: SavedExercise): Promise<void> {
    if (this.selectedUserId === null || this.busy) return;
    if (!window.confirm('Übungsaufgabe und alle Bewertungen wirklich löschen?')) return;
    const userId = this.selectedUserId;
    const controller = new AbortController();
    this.abortController = controller;
    this.busy = true;
    try {
      await this.homeworkService.deleteExercise(userId, exercise.id, controller.signal);
      if (controller.signal.aborted || this.selectedUserId !== userId) return;
      if (this.exerciseId === exercise.id) this.clearPrivateContent();
      this.status = 'Die Übungsaufgabe und ihre Bewertungen wurden gelöscht.';
      await this.loadExercises(userId);
    } catch (error) {
      if (!controller.signal.aborted) this.error = this.errorMessage(error, 'Die Übungsaufgabe konnte nicht gelöscht werden.');
    } finally {
      if (this.abortController === controller) {
        this.abortController = null;
        this.busy = false;
      }
    }
  }

  private isEvaluation(value: unknown): value is Pick<HomeworkAttempt, 'percent' | 'weaknesses' | 'tips' | 'explanation'> {
    if (typeof value !== 'object' || value === null) return false;
    const item = value as Record<string, unknown>;
    return (item['percent'] === null || (typeof item['percent'] === 'number' && Number.isInteger(item['percent']) && item['percent'] >= 0 && item['percent'] <= 100))
      && typeof item['weaknesses'] === 'string' && typeof item['tips'] === 'string' && typeof item['explanation'] === 'string';
  }

  cancel(): void {
    this.operationId++;
    this.abortController?.abort();
    this.abortController = null;
    this.busy = false;
    this.status = '';
  }

  async copyAnswer(): Promise<void> {
    try {
      await navigator.clipboard.writeText(this.answer);
      this.status = 'Die Antwort wurde kopiert.';
    } catch (error) {
      this.error = this.errorMessage(error, 'Die Antwort konnte nicht kopiert werden.');
    }
  }

  reset(): void {
    this.cancel();
    this.clearPrivateContent();
    this.subject = '';
    this.hint = '';
    this.mode = 'explain';
  }

  private setImage(image: File): void {
    this.revokeImageUrl();
    this.image = image;
    this.imageUrl = URL.createObjectURL(image);
  }

  private clearPrivateContent(): void {
    this.clearPhoto();
    this.exercise = '';
    this.exerciseReady = false;
    this.exerciseId = null;
    this.evaluation = null;
    this.exerciseSubject = '';
    this.exerciseHint = '';
    this.answer = '';
    this.status = '';
    this.error = '';
  }

  private clearPhoto(): void {
    this.revokeImageUrl();
    this.image = null;
  }

  private revokeImageUrl(): void {
    if (this.imageUrl) URL.revokeObjectURL(this.imageUrl);
    this.imageUrl = null;
  }

  private errorMessage(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse && typeof error.error?.detail === 'string') {
      return error.error.detail;
    }
    return error instanceof Error ? error.message : fallback;
  }
}
