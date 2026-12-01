import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject, of, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthAccount, AuthService, AuthState } from '../../../services/auth.service';
import { Note, NotesService } from '../../../services/notes.service';
import { ToastService } from '../../../services/toast.service';
import { NotesComponent } from './notes.component';

describe('NotesComponent', () => {
  const first: AuthAccount = {
    id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
    role: 'adult', email_verified: true, is_active: true,
  };
  const second: AuthAccount = { ...first, id: 2, family_id: 'b' };
  const note: Note = {
    id: 1, user_id: 1, title: 'Privat', content: 'Geheim',
    priority: 2, reminder_date: null, created_at: '', updated_at: '',
  };
  let state: BehaviorSubject<AuthState>;
  let getUserNotes: ReturnType<typeof vi.fn>;
  let createNote: ReturnType<typeof vi.fn>;
  let show: ReturnType<typeof vi.fn>;

  beforeEach(async () => {
    state = new BehaviorSubject<AuthState>({ status: 'ready', account: first, error: null });
    getUserNotes = vi.fn(() => of([]));
    createNote = vi.fn(() => of(note));
    show = vi.fn();
    await TestBed.configureTestingModule({
      imports: [NotesComponent],
      providers: [
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: NotesService, useValue: { getUserNotes, createNote, deleteNote: vi.fn() } },
        { provide: ToastService, useValue: { show } },
      ],
    }).compileComponents();
  });

  it('clears private notes and ignores pending loads and saves after an account switch', () => {
    const pendingLoad = new Subject<Note[]>();
    const pendingSave = new Subject<Note>();
    getUserNotes.mockReturnValueOnce(pendingLoad).mockReturnValueOnce(of([]));
    createNote.mockReturnValueOnce(pendingSave);
    const fixture = TestBed.createComponent(NotesComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.openDialog();
    component.form.patchValue({ title: 'Privat', content: 'Geheim' });
    component.saveNote();
    state.next({ status: 'ready', account: second, error: null });
    pendingLoad.next([note]);
    pendingSave.next(note);
    expect(component.notes()).toEqual([]);
    expect(component.showDialog()).toBe(false);
    expect(component.form.value.content).toBeNull();
    expect(show).not.toHaveBeenCalledWith(true, 'Notiz gespeichert');
  });

  it('shows decryption errors instead of an empty-notes message', () => {
    getUserNotes.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 503 })));
    const fixture = TestBed.createComponent(NotesComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('konnte nicht entschlüsselt werden');
    expect(fixture.nativeElement.textContent).not.toContain('Noch keine Notizen');
  });
});
