import { TestBed } from '@angular/core/testing';
import { firstValueFrom, take, timeout } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { CrossTabSessionService, SESSION_CHANGE_KEY } from './cross-tab-session.service';

describe('Sitzungswechsel im anderen Browser-Kontext', () => {
  it('erkennt eine Speicheränderung aus einem zweiten Fensterkontext', async () => {
    const previous = localStorage.getItem(SESSION_CHANGE_KEY);
    TestBed.configureTestingModule({});
    const service = TestBed.inject(CrossTabSessionService);
    const frame = document.createElement('iframe');
    frame.srcdoc = '<!doctype html><title>Test</title>';
    document.body.appendChild(frame);
    try {
      const observed = firstValueFrom(service.changes$.pipe(take(1), timeout(3000)));
      frame.contentWindow!.localStorage.setItem(SESSION_CHANGE_KEY, `browser-test-${Date.now()}`);
      await observed;
      expect(service.checkForChange()).toBe(false);
    } finally {
      frame.remove();
      TestBed.resetTestingModule();
      if (previous === null) localStorage.removeItem(SESSION_CHANGE_KEY);
      else localStorage.setItem(SESSION_CHANGE_KEY, previous);
    }
  });
});
