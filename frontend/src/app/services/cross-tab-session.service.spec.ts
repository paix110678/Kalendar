import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { CrossTabSessionService, SESSION_CHANGE_KEY } from './cross-tab-session.service';

describe('CrossTabSessionService', () => {
  it('reports read failures without inventing a change and recovers when reading works', () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Storage unavailable', 'SecurityError');
    });
    const service = TestBed.inject(CrossTabSessionService);
    const availability: boolean[] = [];
    const changes = vi.fn();
    service.storageAvailable$.subscribe((value) => availability.push(value));
    service.changes$.subscribe(changes);
    try {
      expect(service.checkForChange()).toBe(false);
      expect(availability).toEqual([false]);
      expect(log).toHaveBeenCalledOnce();
      getItem.mockReturnValue(null);
      expect(service.checkForChange()).toBe(false);
      expect(availability).toEqual([false, true]);
      expect(changes).not.toHaveBeenCalled();
    } finally {
      TestBed.resetTestingModule();
      getItem.mockRestore();
      log.mockRestore();
    }
  });

  it('detects an external change when the page becomes visible, but not its own marker', () => {
    const previous = localStorage.getItem(SESSION_CHANGE_KEY);
    const service = TestBed.inject(CrossTabSessionService);
    const changes = vi.fn();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    service.changes$.subscribe(changes);
    try {
      service.announceChange();
      expect(localStorage.getItem(SESSION_CHANGE_KEY)).not.toBeNull();
      expect(service.checkForChange()).toBe(false);
      localStorage.setItem(SESSION_CHANGE_KEY, 'external-change');
      document.dispatchEvent(new Event('visibilitychange'));
      document.dispatchEvent(new Event('visibilitychange'));
      expect(changes).toHaveBeenCalledOnce();
    } finally {
      visibility.mockRestore();
      TestBed.resetTestingModule();
      if (previous === null) localStorage.removeItem(SESSION_CHANGE_KEY);
      else localStorage.setItem(SESSION_CHANGE_KEY, previous);
    }
  });

  it('reports a storage write failure until writing works again', () => {
    const previous = localStorage.getItem(SESSION_CHANGE_KEY);
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Storage unavailable', 'SecurityError');
    });
    const service = TestBed.inject(CrossTabSessionService);
    let available = true;
    service.storageAvailable$.subscribe((value) => available = value);
    try {
      service.announceChange();
      expect(available).toBe(false);
      service.checkForChange();
      expect(available).toBe(false);
      setItem.mockRestore();
      service.announceChange();
      expect(available).toBe(true);
      expect(log).toHaveBeenCalledOnce();
    } finally {
      setItem.mockRestore();
      log.mockRestore();
      TestBed.resetTestingModule();
      if (previous === null) localStorage.removeItem(SESSION_CHANGE_KEY);
      else localStorage.setItem(SESSION_CHANGE_KEY, previous);
    }
  });
});
