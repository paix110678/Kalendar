import { Component, inject, OnInit, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule, FormBuilder, FormGroup, Validators } from '@angular/forms';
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

  notes = signal<Note[]>([]);
  showDialog = signal(false);
  expandedNoteId = signal<number | null>(null);
  form!: FormGroup;
  isLoading = signal(false);

  ngOnInit(): void {
    this.form = this.fb.group({
      title: ['', [Validators.required, Validators.minLength(1)]],
      content: ['', [Validators.required, Validators.minLength(1)]],
      priority: [2, [Validators.required]],
      reminder_date: [null],
    });

    this.authService.state$.subscribe((state) => {
      if (state.account?.profile_id) {
        this.loadNotes(state.account.profile_id);
      }
    });
  }

  loadNotes(userId: number): void {
    this.isLoading.set(true);
    this.notesService.getUserNotes(userId).subscribe({
      next: (notes) => {
        this.notes.set(notes.sort((a, b) => b.priority - a.priority));
        this.isLoading.set(false);
      },
      error: (err) => {
        console.error('Fehler beim Laden von Notizen:', err);
        this.toastService.show(false, 'Fehler beim Laden von Notizen');
        this.isLoading.set(false);
      },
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
    if (!this.form.valid || !this.authService.currentAccount?.profile_id) {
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
      user_id: this.authService.currentAccount.profile_id,
    };

    console.log('Saving note with payload:', payload);

    this.notesService.createNote(payload).subscribe({
      next: (newNote) => {
        console.log('Note saved successfully:', newNote);
        this.notes.update((n) => [...n, newNote].sort((a, b) => b.priority - a.priority));
        this.closeDialog();
        this.toastService.show(true, 'Notiz gespeichert');
      },
      error: (err) => {
        console.error('Error saving note:', err);
        if (err.error?.detail) {
          console.error('Backend error detail:', err.error.detail);
        }
        if (err.error?.body) {
          console.error('Request body:', err.error.body);
        }
        this.toastService.show(false, 'Fehler beim Speichern');
      },
    });
  }

  deleteNote(noteId: number): void {
    this.notesService.deleteNote(noteId).subscribe({
      next: () => {
        this.notes.update((n) => n.filter((note) => note.id !== noteId));
        if (this.expandedNoteId() === noteId) {
          this.expandedNoteId.set(null);
        }
        this.toastService.show(true, 'Notiz gelöscht');
      },
      error: (err) => {
        console.error('Fehler beim Löschen:', err);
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
