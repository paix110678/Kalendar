import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export interface SportPerson { id: number; name: string; type: 'account' | 'profile'; }
export interface SportMetric { name: string; value: number; unit: string; }
export interface SportEntryPayload {
  date: string;
  source: string;
  recognized_text: string;
  metrics: SportMetric[];
}
export interface SportEntry extends SportEntryPayload { id: number; }
export interface SportGoalPayload { title: string; description: string; achieved: boolean; }
export interface SportGoal extends SportGoalPayload { id: number; }

@Injectable({ providedIn: 'root' })
export class SportService {
  private readonly http = inject(HttpClient);
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/sport`
    : '/api/sport';

  people(): Observable<SportPerson[]> { return this.http.get<SportPerson[]>(`${this.base}/people`); }
  private personUrl(person: SportPerson): string {
    return `${this.base}/${person.type === 'profile' ? 'profiles' : 'accounts'}/${person.id}`;
  }
  entries(person: SportPerson): Observable<SportEntry[]> {
    return this.http.get<SportEntry[]>(`${this.personUrl(person)}/entries`);
  }
  goals(person: SportPerson): Observable<SportGoal[]> {
    return this.http.get<SportGoal[]>(`${this.personUrl(person)}/goals`);
  }
  saveEntry(person: SportPerson, entry: SportEntryPayload, id: number | null): Observable<SportEntry> {
    const url = `${this.personUrl(person)}/entries`;
    return id === null ? this.http.post<SportEntry>(url, entry) : this.http.put<SportEntry>(`${url}/${id}`, entry);
  }
  deleteEntry(person: SportPerson, id: number): Observable<void> {
    return this.http.delete<void>(`${this.personUrl(person)}/entries/${id}`);
  }
  saveGoal(person: SportPerson, goal: SportGoalPayload, id: number | null): Observable<SportGoal> {
    const url = `${this.personUrl(person)}/goals`;
    return id === null ? this.http.post<SportGoal>(url, goal) : this.http.put<SportGoal>(`${url}/${id}`, goal);
  }
  deleteGoal(person: SportPerson, id: number): Observable<void> {
    return this.http.delete<void>(`${this.personUrl(person)}/goals/${id}`);
  }
  recognize(person: SportPerson, image: File): Observable<{ text: string }> {
    return this.http.post<{ text: string }>(`${this.personUrl(person)}/recognize`, image,
      { headers: { 'Content-Type': image.type || 'application/octet-stream' } });
  }
}
