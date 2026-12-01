import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthAccount, AuthService } from './auth.service';
import { authInterceptor } from './auth.interceptor';
import { toastInterceptor } from './toast.interceptor';
import { SESSION_CHANGE_KEY } from './cross-tab-session.service';

describe('account-bound API requests', () => {
  afterEach(() => {
    localStorage.removeItem(SESSION_CHANGE_KEY);
    vi.clearAllTimers();
    vi.useRealTimers();
  });

  it('cancels old reads and unsent saves when another account signs in', () => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor, toastInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const first: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const second: AuthAccount = { ...first, id: 2, family_id: 'b' };
    http.expectOne('/api/auth/me').flush(first);
    const received = vi.fn();
    client.get('/api/recipes').subscribe(received);
    const pendingRead = http.expectOne('/api/recipes');
    client.post('/api/recipes', { title: 'Privat' }).subscribe();
    http.expectNone('/api/recipes');
    auth.login('new@example.invalid', 'password').subscribe();
    http.expectOne('/api/auth/login').flush(second);

    expect(pendingRead.cancelled).toBe(true);
    expect(received).not.toHaveBeenCalled();
    vi.advanceTimersByTime(3000);
    http.expectNone('/api/recipes');
    expect(auth.currentAccount?.id).toBe(2);
    http.verify();
  });

  it('leaves requests active when the same account is refreshed', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    http.expectOne('/api/auth/me').flush(account);
    const received = vi.fn();
    client.get('/api/recipes').subscribe(received);
    const pending = http.expectOne('/api/recipes');
    auth.login('same@example.invalid', 'password').subscribe();
    http.expectOne('/api/auth/login').flush({ ...account, display_name: 'Neu' });
    expect(pending.cancelled).toBe(false);
    pending.flush([{ id: 1 }]);
    expect(received).toHaveBeenCalledWith([{ id: 1 }]);
    http.verify();
  });

  it('does not let an older session check replace a successful login', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const http = TestBed.inject(HttpTestingController);
    const pendingCheck = http.expectOne('/api/auth/me');
    const account: AuthAccount = {
      id: 2, family_id: 'b', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    auth.login('new@example.invalid', 'password').subscribe();
    http.expectOne('/api/auth/login').flush(account);
    expect(pendingCheck.cancelled).toBe(true);
    expect(auth.currentAccount).toEqual(account);
    http.verify();
  });

  it('cancels account data requests after a successful logout', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    http.expectOne('/api/auth/me').flush(account);
    client.get('/api/school/reports').subscribe();
    const pending = http.expectOne('/api/school/reports');
    auth.logout().subscribe();
    http.expectOne('/api/auth/logout').flush({ message: 'Abgemeldet' });
    expect(pending.cancelled).toBe(true);
    expect(auth.currentAccount).toBeNull();
    http.verify();
  });

  it('clears the previous session when another tab changes its account', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const first: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const second: AuthAccount = { ...first, id: 2, family_id: 'b' };
    http.expectOne('/api/auth/me').flush(first);
    client.get('/api/recipes').subscribe();
    const pending = http.expectOne('/api/recipes');
    localStorage.setItem(SESSION_CHANGE_KEY, 'other-tab-change');
    window.dispatchEvent(new StorageEvent('storage', { key: SESSION_CHANGE_KEY, newValue: 'other-tab-change' }));

    expect(pending.cancelled).toBe(true);
    expect(auth.currentAccount).toBeNull();
    let status: number | undefined;
    client.post('/api/auth/logout', {}).subscribe({ error: (error) => status = error.status });
    expect(status).toBe(409);
    http.expectNone('/api/auth/logout');
    http.expectOne('/api/auth/me').flush(second);
    expect(auth.currentAccount).toEqual(second);
    client.get('/api/recipes').subscribe();
    http.expectOne('/api/recipes').flush([]);
    http.verify();
  });

  it('blocks a stale request even before the other tab’s storage event arrives', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    http.expectOne('/api/auth/me').flush(account);
    localStorage.setItem(SESSION_CHANGE_KEY, 'not-yet-delivered');
    let status: number | undefined;
    client.get('/api/recipes').subscribe({ error: (error) => status = error.status });
    expect(status).toBe(409);
    expect(auth.currentAccount).toBeNull();
    http.expectNone('/api/recipes');
    http.expectOne('/api/auth/me').flush(account);
    http.verify();
  });

  it('rechecks the session if the server detects a changed account', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    const auth = TestBed.inject(AuthService);
    const client = TestBed.inject(HttpClient);
    const http = TestBed.inject(HttpTestingController);
    const first: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const second: AuthAccount = { ...first, id: 2, family_id: 'b' };
    http.expectOne('/api/auth/me').flush(first);
    client.get('/api/recipes').subscribe({ error: () => undefined });
    const pending = http.expectOne('/api/recipes');
    expect(pending.request.headers.get('X-Expected-Account')).toBe('1');
    pending.flush({ code: 'session_changed' }, { status: 409, statusText: 'Conflict' });
    expect(auth.currentAccount).toBeNull();
    http.expectOne('/api/auth/me').flush(second);
    expect(auth.currentAccount).toEqual(second);
    http.verify();
  });
});
