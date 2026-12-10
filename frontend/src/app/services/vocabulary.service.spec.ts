import { HttpEventType, HttpHeaders, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { VocabularyService } from './vocabulary.service';

describe('VocabularyService', () => {
  it('uploads a photo as a short job request and retrieves the result separately', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(VocabularyService);
    const http = TestBed.inject(HttpTestingController);
    const image = new File(['image'], 'page.jpg', { type: 'image/jpeg' });
    let result: unknown;

    api.startPhotoImport(10, 2, image).subscribe();
    const upload = http.expectOne((req) => req.url.endsWith('/profiles/10/lessons/2/imports/jobs'));
    expect(upload.request.method).toBe('POST');
    expect(upload.request.body instanceof FormData).toBe(true);
    expect((upload.request.body as FormData).get('image')).toBeInstanceOf(File);
    upload.flush({ job_id: 'photo-job', status: 'queued' });

    api.photoImportJob(10, 2, 'photo-job').subscribe((job) => { result = job; });
    const poll = http.expectOne((req) => req.url.endsWith('/profiles/10/lessons/2/imports/jobs/photo-job'));
    expect(poll.request.method).toBe('GET');
    poll.flush({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    });
    expect(result).toEqual({
      job_id: 'photo-job',
      status: 'complete',
      items: [{ foreign: 'cat', translation: 'Katze', example: null }],
    });
    http.verify();
  });

  it('streams import status and validates completion before saving anything', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(VocabularyService);
    const http = TestBed.inject(HttpTestingController);
    const events: string[] = [];
    let completed = false;
    api.previewImport(10, 2, new File(['image'], 'page.jpg', { type: 'image/jpeg' })).subscribe({
      next: (event) => events.push(event.type),
      complete: () => { completed = true; },
    });
    const request = http.expectOne((req) => req.url.endsWith('/profiles/10/lessons/2/imports/preview'));
    const frame = (type: string, text: string) => `event: ${type}\ndata: ${JSON.stringify({ text })}\n\n`;
    const status = frame('status', 'Warte');
    const full = status + frame('result', JSON.stringify({ items: [{ foreign: 'cat', translation: 'Katze', example: null }] }))
      + frame('done', 'Fertig');
    request.event({ type: HttpEventType.DownloadProgress, loaded: status.length, partialText: status });
    expect(events).toEqual(['status']);
    request.flush(full, { headers: new HttpHeaders({ 'Content-Type': 'text/event-stream' }) });
    expect(events).toEqual(['status', 'result', 'done']);
    expect(completed).toBe(true);
    http.verify();
  });

  it('reports an interrupted import rather than accepting an incomplete stream', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(VocabularyService);
    const http = TestBed.inject(HttpTestingController);
    let message = '';
    api.previewImport(10, 2, new File(['image'], 'page.jpg', { type: 'image/jpeg' })).subscribe({
      error: (error: Error) => { message = error.message; },
    });
    const request = http.expectOne((req) => req.url.endsWith('/imports/preview'));
    request.flush('event: status\ndata: {"text":"Warte"}\n\n',
      { headers: new HttpHeaders({ 'Content-Type': 'text/event-stream' }) });
    expect(message).toContain('unterbrochen');
    http.verify();
  });

  it('uploads pasted text as a document preview and validates its streamed proposal', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(VocabularyService);
    const http = TestBed.inject(HttpTestingController);
    const events: string[] = [];
    api.previewDocumentImport(10, 2, new File(['cat - Katze'], 'vokabeln.txt', { type: 'text/plain' }))
      .subscribe((event) => events.push(event.type));
    const request = http.expectOne((req) => req.url.endsWith('/imports/document-preview'));
    expect(request.request.body instanceof FormData).toBe(true);
    expect((request.request.body as FormData).get('file')).toBeInstanceOf(File);
    request.flush(
      'event: result\ndata: {"text":"{\\"items\\":[{\\"foreign\\":\\"cat\\",\\"translation\\":\\"Katze\\",\\"example\\":null}]}"}\n\n'
        + 'event: done\ndata: {"text":"Fertig"}\n\n',
      { headers: new HttpHeaders({ 'Content-Type': 'text/event-stream' }) },
    );
    expect(events).toEqual(['result', 'done']);
    http.verify();
  });

  it('submits photo evaluation as a job, polls its status, and requests the parent photo with a one-use token', () => {
      TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
      const api = TestBed.inject(VocabularyService);
      const http = TestBed.inject(HttpTestingController);
      let accepted: unknown;
      api.evaluatePhoto(10, 8, 1, new File(['image'], 'photo.jpg', { type: 'image/jpeg' }))
        .subscribe((job) => { accepted = job; });
      const upload = http.expectOne((req) => req.url.endsWith('/attempts/8/photo-evaluation'));
      expect(upload.request.headers.get('X-Vocabulary-Version')).toBe('1');
      expect(upload.request.body instanceof FormData).toBe(true);
      upload.flush({ job_id: 'evaluation-job', status: 'queued' }, { status: 202, statusText: 'Accepted' });
      expect(accepted).toEqual({ job_id: 'evaluation-job', status: 'queued' });
      let status: unknown;
      api.photoEvaluationJob(10, 8, 'evaluation-job').subscribe((job) => { status = job; });
      const poll = http.expectOne((req) => req.url.endsWith('/attempts/8/photo-evaluation/jobs/evaluation-job'));
      expect(poll.request.method).toBe('GET');
      poll.flush({ job_id: 'evaluation-job', status: 'complete' });
      expect(status).toEqual({ job_id: 'evaluation-job', status: 'complete' });
      let received: Blob | undefined;
      api.photo(10, 8).subscribe((photo) => { received = photo; });
      const token = http.expectOne((req) => req.url.endsWith('/attempts/8/photo-token'));
      expect(token.request.method).toBe('POST');
      token.flush({ token: 'one-use' });
      const photo = http.expectOne((req) => req.url.endsWith('/attempts/8/photo'));
      expect(photo.request.headers.get('X-Vocabulary-Photo-Token')).toBe('one-use');
      expect(photo.request.url).not.toContain('one-use');
      const blob = new Blob(['image'], { type: 'image/jpeg' });
      photo.flush(blob);
      expect(received).toBe(blob);
      http.verify();
  });

  it('uses the vocabulary API contract, including encoded languages and word management', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(VocabularyService);
    const http = TestBed.inject(HttpTestingController);
    const base = window.location.port === '4200'
      ? `${window.location.protocol}//${window.location.hostname}:8000/api/vocabulary/profiles/10`
      : '/api/vocabulary/profiles/10';
    const word = { foreign: 'hello', translation: 'hallo', example: null };
    const check = (url: string, method: string, body: unknown, response: object | null) => {
      const request = http.expectOne(url);
      expect(request.request.method).toBe(method);
      if (body !== undefined) expect(request.request.body).toEqual(body);
      request.flush(response);
    };
    api.lessons(10).subscribe();
    check(`${base}/lessons`, 'GET', undefined, []);
    api.createLesson(10, 'Englisch', 'Tiere', '6b').subscribe();
    check(`${base}/lessons`, 'POST', { language: 'Englisch', class_name: '6b', title: 'Tiere' }, { id: 2 });
    api.words(10, 2).subscribe();
    check(`${base}/lessons/2/words`, 'GET', undefined, []);
    api.addWords(10, 2, [word]).subscribe();
    check(`${base}/lessons/2/words`, 'POST', { items: [word] }, []);
    api.updateWord(10, 3, word).subscribe();
    check(`${base}/words/3`, 'PUT', word, { id: 3, ...word });
    api.deleteWord(10, 3).subscribe();
    const deletion = http.expectOne(`${base}/words/3`);
    expect(deletion.request.method).toBe('DELETE');
    deletion.flush(null, { status: 204, statusText: 'No Content' });
    api.settings(10, 'Altes Englisch').subscribe();
    check(`${base}/settings/Altes%20Englisch`, 'GET', undefined, {});
    api.saveSettings(10, 'Altes Englisch', null).subscribe();
    check(`${base}/settings/Altes%20Englisch`, 'PUT', { agent_id: null }, {});
    api.tests(10, 'Altes Englisch').subscribe();
    const history = http.expectOne((request) => request.url === `${base}/tests` && request.params.get('language') === 'Altes Englisch');
    expect(history.request.method).toBe('GET');
    history.flush([]);
    api.progress(10, 'Altes Englisch').subscribe();
    const progress = http.expectOne((request) => request.url === `${base}/progress` && request.params.get('language') === 'Altes Englisch');
    expect(progress.request.method).toBe('GET');
    progress.flush({ focus: null, items: [] });
    api.createTest(10, 'Englisch').subscribe();
    check(`${base}/tests`, 'POST', { language: 'Englisch' }, {});
    api.repeatTest(10, 4).subscribe();
    check(`${base}/tests/4/attempts`, 'POST', {}, {});
    api.attempt(10, 8).subscribe();
    check(`${base}/attempts/8`, 'GET', undefined, {});
    api.revealAttempt(10, 8, 1).subscribe();
    check(`${base}/attempts/8/reveal`, 'POST', { version: 1 }, {});
    const results = [{ position: 1, status: 'korrekt' as const }];
    api.completeAttempt(10, 8, 2, 'id', results).subscribe();
    check(`${base}/attempts/8/complete`, 'POST', { version: 2, command_id: 'id', results }, {});
    api.correctAttempt(10, 8, 3, 'correction', 1).subscribe();
    check(`${base}/attempts/8/corrections`, 'POST', { version: 3, command_id: 'correction', position: 1 }, {});
    api.cancelAttempt(10, 8, 1).subscribe();
    const cancel = http.expectOne(`${base}/attempts/8/cancel`);
    expect(cancel.request.body).toEqual({ version: 1 });
    cancel.flush(null, { status: 204, statusText: 'No Content' });
    http.verify();
  });
});
