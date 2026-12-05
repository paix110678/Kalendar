import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { CrossTabSessionService } from './cross-tab-session.service';
import { HomeworkService } from './homework.service';
import { SessionBoundaryService } from './session-boundary.service';

describe('HomeworkService', () => {
  const session = { hasAccount: true, accountId: 7, version: 3 };
  const crossTab = { checkForChange: vi.fn(() => false) };
  let service: HomeworkService;

  function configure(): void {
    TestBed.configureTestingModule({
      providers: [
        HomeworkService,
        { provide: SessionBoundaryService, useValue: session },
        { provide: CrossTabSessionService, useValue: crossTab },
      ],
    });
    service = TestBed.inject(HomeworkService);
  }

  it('sends multipart data with the standard account and CSRF headers and parses split SSE frames', async () => {
    document.cookie = 'kalendar_csrf=test-token';
    const encoder = new TextEncoder();
    const responseStream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('event: status\ndata: {"text":"Foto wird'));
        controller.enqueue(encoder.encode(' gelesen."}\n\nevent: token\ndata: {"text":"Lösung"}\n\n'));
        controller.enqueue(encoder.encode('event: done\ndata: {"text":"Fertig"}\n\n'));
        controller.close();
      },
    });
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(responseStream, {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
    }));
    vi.stubGlobal('fetch', fetchMock);
    configure();

    const events = [];
    for await (const event of service.solve(10, {
      image: new File(['photo'], 'task.jpg', { type: 'image/jpeg' }),
      subject: 'Mathematik',
      mode: 'solve',
      hint: 'Langsam',
    }, new AbortController().signal)) {
      events.push(event);
    }

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toContain('/api/homework/profiles/10/solve');
    expect(options?.credentials).toBe('include');
    const headers = new Headers(options?.headers);
    expect(headers.get('X-Expected-Account')).toBe('7');
    expect(headers.get('X-CSRF-Token')).toBe('test-token');
    expect(options?.body).toBeInstanceOf(FormData);
    expect((options?.body as FormData).get('subject')).toBe('Mathematik');
    expect(events).toEqual([
      { type: 'status', text: 'Foto wird gelesen.' },
      { type: 'token', text: 'Lösung' },
      { type: 'done', text: 'Fertig' },
    ]);
  });

  it('does not send a request after a cross-tab session change', async () => {
    crossTab.checkForChange.mockReturnValueOnce(true);
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
    configure();
    const iterator = service.solve(10, {
      image: new File(['photo'], 'task.jpg', { type: 'image/jpeg' }),
      subject: '',
      mode: 'explain',
      hint: '',
    }, new AbortController().signal);

    await expect(iterator.next()).rejects.toThrow('Anmeldung wird geprüft');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('sends exercise requests as authenticated JSON and streams the result', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => new Response(
      'event: token\ndata: {"text":"2 + 2?"}\n\nevent: done\ndata: {"text":"Fertig"}\n\n',
      { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
    ));
    vi.stubGlobal('fetch', fetchMock);
    configure();
    const events = [];
    for await (const event of service.createExercise(10, 'Mathematik', 'leicht', new AbortController().signal)) {
      events.push(event);
    }
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toContain('/profiles/10/exercise');
    expect(JSON.parse(options?.body as string)).toEqual({ subject: 'Mathematik', hint: 'leicht' });
    expect(new Headers(options?.headers).get('X-Expected-Account')).toBe('7');
    expect(events[0]).toEqual({ type: 'token', text: '2 + 2?' });
  });
});
