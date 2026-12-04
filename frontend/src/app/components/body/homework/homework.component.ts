import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { HomeworkMode, HomeworkService } from '../../../services/homework.service';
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
      this.clearPrivateContent();
      this.selectedUserId = null;
    });
    this.destroyRef.onDestroy(() => {
      this.cancel();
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
  }

  async readPhoto(event: Event): Promise<void> {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || !target.files?.length || this.busy) return;
    const source = target.files[0];
    target.value = '';
    this.error = '';
    this.answer = '';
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
    if (this.subject.trim().length > 100 || this.hint.trim().length > 1000) {
      this.error = 'Fach und Hinweis dürfen höchstens 100 beziehungsweise 1000 Zeichen enthalten.';
      return;
    }
    this.busy = true;
    this.error = '';
    this.answer = '';
    this.status = 'Die Anfrage wird vorbereitet.';
    const operationId = ++this.operationId;
    const controller = new AbortController();
    this.abortController = controller;
    let completed = false;
    try {
      for await (const event of this.homeworkService.solve(
        this.selectedUserId,
        {
          image: this.image,
          subject: this.subject.trim(),
          mode: this.mode,
          hint: this.hint.trim(),
        },
        controller.signal,
      )) {
        if (operationId !== this.operationId) return;
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'token') this.answer += event.text;
        if (event.type === 'done') {
          completed = true;
          this.status = 'Die Antwort ist fertig. Bitte prüfe sie sorgfältig.';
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
    this.revokeImageUrl();
    this.image = null;
    this.answer = '';
    this.status = '';
    this.error = '';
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
