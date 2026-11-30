import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, tap } from 'rxjs';

export interface Note {
  id: number;
  title: string;
  content: string;
  priority: 1 | 2 | 3;
  reminder_date: string | null;
  user_id: number;
  created_at: string;
  updated_at: string;
}

export interface NotePayload {
  title: string;
  content: string;
  priority: 1 | 2 | 3;
  reminder_date: string | null;
  user_id: number;
}

@Injectable({
  providedIn: 'root',
})
export class NotesService {
  private readonly apiBase = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api`
    : '/api';

  constructor(private http: HttpClient) {}

  createNote(note: NotePayload): Observable<Note> {
    console.log('Creating note via API:', note);
    return this.http.post<Note>(`${this.apiBase}/notes/create`, note).pipe(
      tap(
        (response) => console.log('Note creation response:', response),
        (error) => console.error('Note creation error:', error)
      )
    );
  }

  getUserNotes(userId: number): Observable<Note[]> {
    console.log('Fetching notes for user:', userId);
    return this.http.get<Note[]>(`${this.apiBase}/notes/user/${userId}`).pipe(
      tap(
        (response) => console.log('Notes fetched:', response),
        (error) => console.error('Notes fetch error:', error)
      )
    );
  }

  deleteNote(noteId: number): Observable<{ status: string }> {
    return this.http.delete<{ status: string }>(`${this.apiBase}/notes/${noteId}`);
  }

  updateNote(noteId: number, note: NotePayload): Observable<Note> {
    return this.http.put<Note>(`${this.apiBase}/notes/${noteId}`, note);
  }
}
