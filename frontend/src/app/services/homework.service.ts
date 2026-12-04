import { Injectable, inject } from '@angular/core';
import { CrossTabSessionService } from './cross-tab-session.service';
import { SessionBoundaryService } from './session-boundary.service';
import { csrfTokenFromCookie } from './auth.interceptor';

export type HomeworkMode = 'explain' | 'solve' | 'summarize';

export interface HomeworkEvent {
  type: 'status' | 'token' | 'done';
  text: string;
}

type ParsedHomeworkEvent = HomeworkEvent | { type: 'error'; text: string };

interface HomeworkPayload {
  image: File;
  subject: string;
  mode: HomeworkMode;
  hint: string;
}

@Injectable({ providedIn: 'root' })
export class HomeworkService {
  private readonly sessionBoundary = inject(SessionBoundaryService);
  private readonly crossTabSession = inject(CrossTabSessionService);
  private readonly apiBase = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/homework`
    : '/api/homework';

  async *solve(
    userId: number,
    payload: HomeworkPayload,
    signal: AbortSignal,
  ): AsyncGenerator<HomeworkEvent> {
    if (this.crossTabSession.checkForChange() || !this.sessionBoundary.hasAccount) {
      throw new Error('Die Anmeldung wird geprüft. Bitte versuche es erneut.');
    }
    const accountId = this.sessionBoundary.accountId;
    const sessionVersion = this.sessionBoundary.version;
    if (accountId === null) throw new Error('Bitte melde dich erneut an.');

    const form = new FormData();
    form.append('image', payload.image, payload.image.name);
    form.append('subject', payload.subject);
    form.append('mode', payload.mode);
    form.append('hint', payload.hint);
    const csrfToken = csrfTokenFromCookie();
    const headers = new Headers({
      Accept: 'text/event-stream',
      'X-Expected-Account': String(accountId),
    });
    if (csrfToken) headers.set('X-CSRF-Token', csrfToken);

    const response = await fetch(`${this.apiBase}/profiles/${userId}/solve`, {
      method: 'POST',
      body: form,
      credentials: 'include',
      headers,
      signal,
    });
    this.assertSameSession(accountId, sessionVersion);
    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new Event('kalendar:session-expired'));
      const body = await response.json().catch(() => null) as { detail?: unknown; code?: unknown } | null;
      if (response.status === 409 && body?.code === 'session_changed') {
        window.dispatchEvent(new Event('kalendar:session-changed'));
      }
      throw new Error(typeof body?.detail === 'string'
        ? body.detail : 'Die Hausaufgabe konnte nicht gestartet werden.');
    }
    if (!response.body) throw new Error('Der Server hat keinen Antwortstream gesendet.');
    if (!response.headers.get('content-type')?.includes('text/event-stream')) {
      throw new Error('Der Server hat einen ungültigen Antwortstream gesendet.');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let completed = false;
    try {
      while (true) {
        this.assertSameSession(accountId, sessionVersion);
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        buffer = buffer.replace(/\r\n/g, '\n');
        let separator = buffer.indexOf('\n\n');
        while (separator !== -1) {
          const frame = buffer.slice(0, separator);
          buffer = buffer.slice(separator + 2);
          const event = this.parseFrame(frame);
          if (event) {
            if (event.type === 'error') throw new Error(event.text);
            if (event.type === 'done') {
              completed = true;
              yield { type: 'done', text: event.text };
              return;
            }
            if (event.type === 'status' || event.type === 'token') yield event;
          }
          separator = buffer.indexOf('\n\n');
        }
        if (done) break;
      }
    } finally {
      reader.releaseLock();
    }
    if (!completed) throw new Error('Die Antwort wurde unerwartet unterbrochen.');
  }

  private assertSameSession(accountId: number, version: number): void {
    if (this.sessionBoundary.accountId !== accountId || this.sessionBoundary.version !== version) {
      throw new Error('Die Anmeldung hat sich geändert. Bitte versuche es erneut.');
    }
  }

  private parseFrame(frame: string): ParsedHomeworkEvent | null {
    let type = 'message';
    const data: string[] = [];
    for (const line of frame.split('\n')) {
      if (line.startsWith('event:')) type = line.slice(6).trim();
      if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
    }
    if (data.length === 0) return null;
    try {
      const payload = JSON.parse(data.join('\n')) as { text?: unknown };
      if (typeof payload.text !== 'string') throw new Error('Ungültige Serverantwort.');
      if (type === 'status' || type === 'token' || type === 'done' || type === 'error') {
        return { type, text: payload.text };
      }
      return null;
    } catch (error) {
      if (error instanceof SyntaxError) throw new Error('Die Antwort des Servers war ungültig.');
      throw error;
    }
  }
}
