import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { BehaviorSubject } from 'rxjs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthAccount, AuthService, AuthState } from './auth.service';
import { PatchworkCalendar, PatchworkService, PatchworkShare } from './patchwork.service';

describe('PatchworkService', () => {
  afterEach(() => vi.useRealTimers());

  it('creates a mutual names invitation and sends explicit acceptance', () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(), provideHttpClientTesting(), PatchworkService,
        { provide: AuthService, useValue: { state$: new BehaviorSubject({ account: null }) } },
      ],
    });
    const service = TestBed.inject(PatchworkService);
    const http = TestBed.inject(HttpTestingController);
    service.inviteToFamilyCalendar('other@example.invalid').subscribe();
    const invitation = http.expectOne('/api/patchwork/shares');
    expect(invitation.request.body).toEqual({
      email: 'other@example.invalid', profile_ids: [], permission: 'read',
      individual: true, mutual_names: true, all_member_names: true,
    });
    invitation.flush({ id: 1, pending_registration: false });
    service.accept(1, true, true).subscribe();
    const acceptance = http.expectOne('/api/patchwork/shares/1/accept');
    expect(acceptance.request.body).toEqual({ mutual_names: true, all_member_names: true });
    acceptance.flush({ accepted: true });
    http.verify();
  });

  it('keeps working shares visible and removes failed or revoked shares', () => {
    vi.useFakeTimers();
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(), provideHttpClientTesting(), PatchworkService,
        { provide: AuthService, useValue: { state$: state.asObservable() } },
      ],
    });
    const service = TestBed.inject(PatchworkService);
    const http = TestBed.inject(HttpTestingController);
    let calendars: PatchworkCalendar[] = [];
    let error: string | null = null;
    service.calendars$.subscribe((value) => calendars = value);
    service.loadError$.subscribe((value) => error = value);
    const share = (id: number): PatchworkShare => ({
      id, outgoing: false, family_name: `Familie ${id}`, target_email: null,
      permission: 'read', accepted: true, visible: true, approved: true, own_approval: true,
      profile_ids: [id], active_profile_ids: [id], profile_names: ['Kind'],
    });
    const calendar = (id: number): Omit<PatchworkCalendar, 'visible'> => ({
      id, family_name: `Familie ${id}`, permission: 'read',
      profiles: [{ id, name: 'Kind', color_code: '#ffffff', state_code: null, assigned_plan_id: null }],
      blocks: [], categories: [], plans: [], holidays: [],
    });
    vi.advanceTimersByTime(0);
    http.expectOne('/api/patchwork/shares').flush([share(1), share(2)]);
    http.expectOne('/api/patchwork/shares/1/calendar').flush(calendar(1));
    http.expectOne('/api/patchwork/shares/2/calendar').flush({}, { status: 503, statusText: 'Unavailable' });
    expect(calendars.map((item) => item.id)).toEqual([1]);
    expect(error).toContain('freigegebene Kalender');

    service.refresh();
    http.expectOne('/api/patchwork/shares').flush([share(2)]);
    expect(calendars).toEqual([]);
    http.expectOne('/api/patchwork/shares/2/calendar').flush(calendar(2));
    expect(calendars.map((item) => item.id)).toEqual([2]);
    expect(error).toBeNull();

    service.refresh();
    http.expectOne('/api/patchwork/shares').flush([{ ...share(2), profile_ids: [2, 3], active_profile_ids: [3] }]);
    expect(calendars).toEqual([]);
    http.expectOne('/api/patchwork/shares/2/calendar').flush({
      ...calendar(2), profiles: [{ ...calendar(2).profiles[0], id: 3 }],
    });
    expect(calendars[0].profiles.map((profile) => profile.id)).toEqual([3]);

    service.refresh();
    http.expectOne('/api/patchwork/shares').flush({}, { status: 503, statusText: 'Unavailable' });
    expect(calendars).toEqual([]);
    expect(error).toContain('Freigegebene Kalender');
    state.next({ status: 'ready', account: null, error: null });
    expect(error).toBeNull();
    http.verify();
  });

  it('pauses polling while hidden, clears stale calendars and refreshes immediately on return', () => {
    vi.useFakeTimers();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(), provideHttpClientTesting(), PatchworkService,
        { provide: AuthService, useValue: { state$: state.asObservable() } },
      ],
    });
    const service = TestBed.inject(PatchworkService);
    const http = TestBed.inject(HttpTestingController);
    let calendars: PatchworkCalendar[] = [];
    service.calendars$.subscribe((value) => calendars = value);
    const share = (id: number): PatchworkShare => ({
      id, outgoing: false, family_name: `Familie ${id}`, target_email: null,
      permission: 'read', accepted: true, visible: true, approved: true, own_approval: true,
      profile_ids: [id], active_profile_ids: [id], profile_names: ['Kind'],
    });
    const calendar = (id: number): Omit<PatchworkCalendar, 'visible'> => ({
      id, family_name: `Familie ${id}`, permission: 'read',
      profiles: [{ id, name: 'Kind', color_code: '#ffffff', state_code: null, assigned_plan_id: null }],
      blocks: [], categories: [], plans: [], holidays: [],
    });
    try {
      for (let cycle = 0; cycle < 4; cycle++) {
        vi.advanceTimersByTime(cycle === 0 ? 0 : 10000);
        http.expectOne('/api/patchwork/shares').flush([share(1), share(2)]);
        http.expectOne('/api/patchwork/shares/1/calendar').flush(calendar(1));
        http.expectOne('/api/patchwork/shares/2/calendar').flush(calendar(2));
      }
      expect(calendars.map((item) => item.id)).toEqual([1, 2]);

      service.refresh();
      http.expectOne('/api/patchwork/shares').flush([share(1), share(2)]);
      http.expectOne('/api/patchwork/shares/1/calendar').flush(calendar(1));
      const pending = http.expectOne('/api/patchwork/shares/2/calendar');
      visibility.mockReturnValue('hidden');
      document.dispatchEvent(new Event('visibilitychange'));
      expect(pending.cancelled).toBe(true);
      expect(calendars).toEqual([]);
      vi.advanceTimersByTime(60000);
      service.refresh();
      http.expectNone('/api/patchwork/shares');

      visibility.mockReturnValue('visible');
      document.dispatchEvent(new Event('visibilitychange'));
      vi.advanceTimersByTime(0);
      http.expectOne('/api/patchwork/shares').flush([]);
      expect(calendars).toEqual([]);
      state.next({ status: 'ready', account: null, error: null });
      http.verify();
    } finally {
      visibility.mockRestore();
    }
  });

  it('does not request shares when the application starts in a hidden tab', () => {
    vi.useFakeTimers();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(), provideHttpClientTesting(), PatchworkService,
        { provide: AuthService, useValue: { state$: state.asObservable() } },
      ],
    });
    const service = TestBed.inject(PatchworkService);
    const http = TestBed.inject(HttpTestingController);
    try {
      vi.advanceTimersByTime(60000);
      service.refresh();
      http.expectNone('/api/patchwork/shares');
      visibility.mockReturnValue('visible');
      document.dispatchEvent(new Event('visibilitychange'));
      vi.advanceTimersByTime(0);
      http.expectOne('/api/patchwork/shares').flush([]);
      state.next({ status: 'ready', account: null, error: null });
      http.verify();
    } finally {
      visibility.mockRestore();
    }
  });

  it('removes a revoked calendar on the next successful timed refresh', () => {
    vi.useFakeTimers();
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(), provideHttpClientTesting(), PatchworkService,
        { provide: AuthService, useValue: { state$: state.asObservable() } },
      ],
    });
    const service = TestBed.inject(PatchworkService);
    const http = TestBed.inject(HttpTestingController);
    const share: PatchworkShare = {
      id: 1, outgoing: false, family_name: 'Familie', target_email: null,
      permission: 'read', accepted: true, visible: true, approved: true, own_approval: true,
      profile_ids: [1], active_profile_ids: [1], profile_names: ['Kind'],
    };
    const calendar: Omit<PatchworkCalendar, 'visible'> = {
      id: 1, family_name: 'Familie', permission: 'read',
      profiles: [{ id: 1, name: 'Kind', color_code: '#ffffff', state_code: null, assigned_plan_id: null }],
      blocks: [], categories: [], plans: [], holidays: [],
    };
    let calendars: PatchworkCalendar[] = [];
    service.calendars$.subscribe((value) => calendars = value);
    try {
      vi.advanceTimersByTime(0);
      http.expectOne('/api/patchwork/shares').flush([share]);
      http.expectOne('/api/patchwork/shares/1/calendar').flush(calendar);
      vi.advanceTimersByTime(1000);
      expect(calendars).toHaveLength(1);
      vi.advanceTimersByTime(8999);
      http.expectNone('/api/patchwork/shares');
      expect(calendars).toHaveLength(1);
      vi.advanceTimersByTime(1);
      http.expectOne('/api/patchwork/shares').flush([]);
      expect(calendars).toEqual([]);
      state.next({ status: 'ready', account: null, error: null });
      http.verify();
    } finally {
      visibility.mockRestore();
    }
  });
});
