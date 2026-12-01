import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule, ReactiveFormsModule, FormBuilder, FormGroup, Validators } from '@angular/forms';
import { EMPTY, catchError, distinctUntilChanged, filter, map, switchMap, takeUntil } from 'rxjs';
import { NotesService, Note } from '../../../services/notes.service';
import { AuthService } from '../../../services/auth.service';
import { ToastService } from '../../../services/toast.service';

@Component({
  selector: 'app-notes',
  standalone: true,
  imports: [CommonModule, FormsModule, ReactiveFormsModule],
  templateUrl: './notes.component.html',
  styleUrl: './notes.component.css',
})
export class NotesComponent implements OnInit {
  private readonly notesService = inject(NotesService);
  private readonly authService = inject(AuthService);
  private readonly fb = inject(FormBuilder);
  private readonly toastService = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);

  notes = signal<Note[]>([]);
  showDialog = signal(false);
  expandedNoteId = signal<number | null>(null);
  form!: FormGroup;
  isLoading = signal(false);
  loadError = signal<string | null>(null);

  ngOnInit(): void {
    this.form = this.fb.group({
      title: ['', [Validators.required, Validators.minLength(1)]],
      content: ['', [Validators.required, Validators.minLength(1)]],
      priority: [2, [Validators.required]],
      reminder_date: [null],
    });

    this.authService.state$.pipe(
      map(({ account }) => account),
      distinctUntilChanged((left, right) =>
        left?.id === right?.id && left?.family_id === right?.family_id && left?.profile_id === right?.profile_id),
      switchMap((account) => {
        this.notes.set([]);
        this.expandedNoteId.set(null);
        this.closeDialog();
        this.isLoading.set(false);
        this.loadError.set(null);
        if (!account?.profile_id) return EMPTY;
        this.isLoading.set(true);
        return this.notesService.getUserNotes(account.profile_id).pipe(
          catchError((error: unknown) => {
            console.error('Notizen konnten nicht geladen werden.');
            const message = error instanceof HttpErrorResponse && error.status === 503
              ? 'Eine Notiz konnte nicht entschlüsselt werden. Bitte prüfe den Verschlüsselungsschlüssel.'
              : 'Fehler beim Laden von Notizen';
            this.loadError.set(message);
            this.toastService.show(false, message);
            this.isLoading.set(false);
            return EMPTY;
          }),
        );
      }),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((notes) => {
      this.notes.set(notes.sort((a, b) => b.priority - a.priority));
      this.isLoading.set(false);
    });
  }

  openDialog(): void {
    this.form.reset({ priority: 2 });
    this.showDialog.set(true);
  }

  closeDialog(): void {
    this.showDialog.set(false);
    this.form.reset();
  }

  saveNote(): void {
    const account = this.authService.currentAccount;
    if (!this.form.valid || !account?.profile_id) {
      console.error('Form validation failed or no user logged in', {
        formValid: this.form.valid,
        userProfile: this.authService.currentAccount?.profile_id
      });
      this.toastService.show(false, 'Fehler beim Speichern');
      return;
    }

    const formValue = this.form.value;
    const payload = {
      title: formValue.title,
      content: formValue.content,
      priority: parseInt(formValue.priority, 10) as 1 | 2 | 3,
      reminder_date: formValue.reminder_date || null,
      user_id: account.profile_id,
    };

    this.notesService.createNote(payload).pipe(
      takeUntil(this.authService.state$.pipe(filter((state) =>
        state.account?.id !== account.id || state.account?.family_id !== account.family_id ||
        state.account?.profile_id !== account.profile_id))),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (newNote) => {
        this.notes.update((n) => [...n, newNote].sort((a, b) => b.priority - a.priority));
        this.closeDialog();
        this.toastService.show(true, 'Notiz gespeichert');
      },
      error: () => {
        console.error('Notiz konnte nicht gespeichert werden.');
        this.toastService.show(false, 'Fehler beim Speichern');
      },
    });
  }

  deleteNote(noteId: number): void {
    const account = this.authService.currentAccount;
    if (!account) return;
    this.notesService.deleteNote(noteId).pipe(
      takeUntil(this.authService.state$.pipe(filter((state) =>
        state.account?.id !== account.id || state.account?.family_id !== account.family_id ||
        state.account?.profile_id !== account.profile_id))),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => {
        this.notes.update((n) => n.filter((note) => note.id !== noteId));
        if (this.expandedNoteId() === noteId) {
          this.expandedNoteId.set(null);
        }
        this.toastService.show(true, 'Notiz gelöscht');
      },
      error: () => {
        console.error('Notiz konnte nicht gelöscht werden.');
        this.toastService.show(false, 'Fehler beim Löschen');
      },
    });
  }

  getPriorityClass(priority: number): string {
    return `priority-${priority}`;
  }

  toggleNote(noteId: number): void {
    this.expandedNoteId.update((expandedId) => expandedId === noteId ? null : noteId);
  }
}
