import { HttpClient, HttpEventType } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, switchMap } from 'rxjs';

export interface VocabularyLesson {
  id: number;
  language: string;
  class_name: string;
  title: string;
  created_at: string;
}

export interface VocabularyWord {
  id: number;
  foreign: string;
  translation: string;
  example: string | null;
  box_level: number;
  due_date: string | null;
}

export interface VocabularySettings {
  language: string;
  agent_id: number | null;
  agent_name: string;
}

export type WordInput = Pick<VocabularyWord, 'foreign' | 'translation' | 'example'>;
export interface PhotoImportJob {
  job_id: string;
  status: 'queued' | 'processing' | 'complete' | 'error';
  items?: WordInput[];
  error?: string;
}

export interface PhotoEvaluationJob {
  job_id: string;
  status: 'queued' | 'processing' | 'complete' | 'error';
  error?: string;
}

export type ImportEvent =
  | { type: 'status'; text: string }
  | { type: 'result'; items: WordInput[] }
  | { type: 'done' };

export type TrainingState = 'draft' | 'review' | 'completed' | 'cancelled';
export type TrainingResult = 'korrekt' | 'fast' | 'falsch' | 'nicht_beurteilbar';
export type VocabularyCategory = 'akzente' | 'doppelkonsonanten' | 'artikel' | 'endungen'
  | 'rechtschreibung' | 'wortbedeutung' | 'sonstiges';

export interface VocabularyProgress {
  focus: VocabularyCategory | null;
  level: number;
  teacher_name: string;
  items: { category: VocabularyCategory; score: number; state: 'learning' | 'active' | 'resolved' }[];
}

export interface TrainingFeedbackItem {
  position: number;
  recognized: string | null;
  status: TrainingResult;
  comment: string;
  categories: VocabularyCategory[];
  explanation: string;
  mnemonic: string;
}

export interface TrainingFeedback {
  items: TrainingFeedbackItem[];
  handwriting: { stars: number | null; tip: string };
  image_notice: 'keine_auffaelligkeit_erkennbar' | 'moeglicherweise_gedruckt' | 'moeglicherweise_bildschirm' | 'nicht_beurteilbar';
  focus_rule: string;
}

export interface TrainingItem {
  position: number;
  question: string;
  solution?: string;
  status?: TrainingResult;
  progress_updated?: boolean;
  categories?: VocabularyCategory[];
  correction?: { original_status: Exclude<TrainingResult, 'korrekt'>; corrected_at: string; account_id: number };
}

export interface TrainingAttempt {
  id: number;
  test_id: number;
  language: string;
  state: TrainingState;
  version: number;
  completed_date: string | null;
  items: TrainingItem[];
  teacher_name?: string;
  feedback?: TrainingFeedback | null;
  focus_category?: VocabularyCategory | null;
  focus_positions?: number[];
}

export interface TrainingSummary {
  id: number;
  language: string;
  attempt_id: number;
  state: TrainingState;
  version: number;
  completed_date: string | null;
  can_repeat: boolean;
}

@Injectable({ providedIn: 'root' })
export class VocabularyService {
  private readonly http = inject(HttpClient);
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/vocabulary`
    : '/api/vocabulary';

  lessons(profile: number) {
    return this.http.get<VocabularyLesson[]>(`${this.base}/profiles/${profile}/lessons`);
  }
  createLesson(profile: number, language: string, title: string, className = '') {
    return this.http.post<VocabularyLesson>(`${this.base}/profiles/${profile}/lessons`, {
      language, class_name: className, title,
    });
  }
  words(profile: number, lesson: number) {
    return this.http.get<VocabularyWord[]>(`${this.base}/profiles/${profile}/lessons/${lesson}/words`);
  }
  addWords(profile: number, lesson: number, items: WordInput[]) {
    return this.http.post<VocabularyWord[]>(`${this.base}/profiles/${profile}/lessons/${lesson}/words`, { items });
  }
  startPhotoImport(profile: number, lesson: number, image: File) {
    const form = new FormData();
    form.append('image', image, image.name);
    return this.http.post<PhotoImportJob>(
      `${this.base}/profiles/${profile}/lessons/${lesson}/imports/jobs`, form,
    );
  }
  photoImportJob(profile: number, lesson: number, jobId: string) {
    return this.http.get<PhotoImportJob>(
      `${this.base}/profiles/${profile}/lessons/${lesson}/imports/jobs/${encodeURIComponent(jobId)}`,
    );
  }
  previewImport(profile: number, lesson: number, image: File): Observable<ImportEvent> {
    const form = new FormData();
    form.append('image', image, image.name);
    return this.readImportEvents(this.streamEvents(
      `${this.base}/profiles/${profile}/lessons/${lesson}/imports/preview`, form,
    ));
  }
  previewDocumentImport(profile: number, lesson: number, file: File): Observable<ImportEvent> {
    const form = new FormData();
    form.append('file', file, file.name);
    return this.readImportEvents(this.streamEvents(
      `${this.base}/profiles/${profile}/lessons/${lesson}/imports/document-preview`, form,
    ));
  }
  suggestWords(profile: number, lesson: number, count: number, draftWords: WordInput[]): Observable<ImportEvent> {
    return this.readImportEvents(this.streamEvents(
      `${this.base}/profiles/${profile}/lessons/${lesson}/suggestions/preview`,
      { count, draft_words: draftWords },
    ));
  }
  private readImportEvents(stream: Observable<{ type: string; text: string }>): Observable<ImportEvent> {
    return new Observable<ImportEvent>((subscriber) => {
      let hasResult = false;
      const subscription = stream.subscribe({
        next: (event) => {
          try {
            if (event.type === 'status') subscriber.next({ type: 'status', text: event.text });
            if (event.type === 'result') {
              const result: unknown = JSON.parse(event.text);
              if (!result || typeof result !== 'object' || !('items' in result) || !Array.isArray(result.items)
                  || result.items.length > 40 || result.items.some((item: unknown) =>
                    !item || typeof item !== 'object' || !('foreign' in item) || typeof item.foreign !== 'string'
                    || !('translation' in item) || typeof item.translation !== 'string'
                    || !('example' in item) || (typeof item.example !== 'string' && item.example !== null))) {
                throw new Error('Die KI hat eine ungültige Wortliste geliefert.');
              }
              hasResult = true;
              subscriber.next({ type: 'result', items: result.items });
            }
            if (event.type === 'done') {
              if (!hasResult) throw new Error('Die KI hat keine Wortliste geliefert.');
              subscriber.next({ type: 'done' });
            }
          } catch (error) {
            subscriber.error(error instanceof SyntaxError
              ? new Error('Die Antwort des Servers ist ungültig.')
              : error instanceof Error ? error : new Error('Die Antwort konnte nicht gelesen werden.'));
          }
        },
        error: (error) => subscriber.error(error),
        complete: () => subscriber.complete(),
      });
      return () => subscription.unsubscribe();
    });
  }
  private streamEvents(url: string, body: FormData | object, headers: Record<string, string> = {}): Observable<{ type: string; text: string }> {
    return new Observable((subscriber) => {
      let received = 0;
      let buffer = '';
      let finished = false;
      const consume = (text: string) => {
        if (text.length > 64_000 || text.length < received) throw new Error('Die Antwort des Servers ist ungültig.');
        buffer += text.slice(received);
        received = text.length;
        let separator = buffer.search(/\r?\n\r?\n/);
        while (separator !== -1) {
          const frame = buffer.slice(0, separator);
          const end = buffer.slice(separator).match(/^\r?\n\r?\n/)?.[0].length ?? 0;
          buffer = buffer.slice(separator + end);
          const lines = frame.split(/\r?\n/);
          const type = lines.find((line) => line.startsWith('event:'))?.slice(6).trim();
          const data = lines.filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trimStart()).join('\n');
          if (data) {
            const payload: unknown = JSON.parse(data);
            if (!payload || typeof payload !== 'object' || !('text' in payload) || typeof payload.text !== 'string') {
              throw new Error('Die Antwort des Servers ist ungültig.');
            }
            if (type === 'error') throw new Error(payload.text);
            if (type === 'status' || type === 'result') subscriber.next({ type, text: payload.text });
            if (type === 'done') {
              finished = true;
              subscriber.next({ type, text: payload.text });
            }
          }
          separator = buffer.search(/\r?\n\r?\n/);
        }
      };
      const subscription = this.http.post(
        url, body,
        { observe: 'events', responseType: 'text', reportProgress: true, headers },
      ).subscribe({
        next: (event) => {
          try {
            if (event.type === HttpEventType.DownloadProgress && event.partialText !== undefined) consume(event.partialText);
            if (event.type === HttpEventType.Response) {
              if (!event.headers.get('content-type')?.includes('text/event-stream')) {
                throw new Error('Der Server hat einen ungültigen Antwortstream gesendet.');
              }
              consume(event.body ?? '');
              if (!finished) throw new Error('Die Antwort wurde unerwartet unterbrochen.');
            }
          } catch (error) {
            subscriber.error(error instanceof SyntaxError
              ? new Error('Die Antwort des Servers ist ungültig.')
              : error instanceof Error ? error : new Error('Die Antwort konnte nicht gelesen werden.'));
          }
        },
        error: (error) => subscriber.error(error),
        complete: () => { if (!finished) subscriber.error(new Error('Die Antwort wurde unerwartet unterbrochen.')); else subscriber.complete(); },
      });
      return () => subscription.unsubscribe();
    });
  }
  updateWord(profile: number, word: number, item: WordInput) {
    return this.http.put<VocabularyWord>(`${this.base}/profiles/${profile}/words/${word}`, item);
  }
  deleteWord(profile: number, word: number) {
    return this.http.delete<void>(`${this.base}/profiles/${profile}/words/${word}`);
  }
  settings(profile: number, language: string) {
    return this.http.get<VocabularySettings>(`${this.base}/profiles/${profile}/settings/${encodeURIComponent(language)}`);
  }
  saveSettings(profile: number, language: string, agent_id: number | null) {
    return this.http.put<VocabularySettings>(`${this.base}/profiles/${profile}/settings/${encodeURIComponent(language)}`, { agent_id });
  }
  tests(profile: number, language: string) {
    return this.http.get<TrainingSummary[]>(`${this.base}/profiles/${profile}/tests`, { params: { language } });
  }
  progress(profile: number, language: string) {
    return this.http.get<VocabularyProgress>(`${this.base}/profiles/${profile}/progress`, { params: { language } });
  }
  createTest(profile: number, language: string) {
    return this.http.post<TrainingAttempt>(`${this.base}/profiles/${profile}/tests`, { language });
  }
  repeatTest(profile: number, test: number) {
    return this.http.post<TrainingAttempt>(`${this.base}/profiles/${profile}/tests/${test}/attempts`, {});
  }
  attempt(profile: number, attempt: number) {
    return this.http.get<TrainingAttempt>(`${this.base}/profiles/${profile}/attempts/${attempt}`);
  }
  evaluatePhoto(profile: number, attempt: number, version: number, image: File) {
    const form = new FormData();
    form.append('image', image, image.name);
    return this.http.post<PhotoEvaluationJob>(
      `${this.base}/profiles/${profile}/attempts/${attempt}/photo-evaluation`, form, {
        headers: { 'X-Vocabulary-Version': String(version) },
      },
    );
  }
  photoEvaluationJob(profile: number, attempt: number, jobId: string) {
    return this.http.get<PhotoEvaluationJob>(
      `${this.base}/profiles/${profile}/attempts/${attempt}/photo-evaluation/jobs/${encodeURIComponent(jobId)}`,
    );
  }
  photo(profile: number, attempt: number) {
    const url = `${this.base}/profiles/${profile}/attempts/${attempt}/photo`;
    return this.http.post<{ token: string }>(`${url}-token`, {}).pipe(
      switchMap(({ token }) => this.http.get(url, {
        responseType: 'blob', headers: { 'X-Vocabulary-Photo-Token': token },
      })),
    );
  }
  revealAttempt(profile: number, attempt: number, version: number) {
    return this.http.post<TrainingAttempt>(`${this.base}/profiles/${profile}/attempts/${attempt}/reveal`, { version });
  }
  completeAttempt(profile: number, attempt: number, version: number, command_id: string,
    results: { position: number; status: TrainingResult; categories?: VocabularyCategory[] }[]) {
    return this.http.post<TrainingAttempt>(
      `${this.base}/profiles/${profile}/attempts/${attempt}/complete`, { version, command_id, results },
    );
  }
  correctAttempt(profile: number, attempt: number, version: number, command_id: string, position: number) {
    return this.http.post<TrainingAttempt>(
      `${this.base}/profiles/${profile}/attempts/${attempt}/corrections`, { version, command_id, position },
    );
  }
  cancelAttempt(profile: number, attempt: number, version: number) {
    return this.http.post<void>(`${this.base}/profiles/${profile}/attempts/${attempt}/cancel`, { version });
  }
}
