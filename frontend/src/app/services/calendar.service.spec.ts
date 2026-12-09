import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, NEVER, Subject, of, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { ApiService, PlanDefinition } from './api.service';
import { AuthAccount, AuthService, AuthState } from './auth.service';
import { CalendarService, Category, TimeBlock, User } from './calendar.service';

describe('CalendarService account changes', () => {
  it('reuses the pending reward command id after a failed request', () => {
    sessionStorage.clear();
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    const claimReward = vi.fn()
      .mockReturnValueOnce(throwError(() => new Error('offline')))
      .mockReturnValueOnce(of({ remaining_points: 5 }));
    TestBed.configureTestingModule({
      providers: [
        CalendarService,
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: ApiService, useValue: {
          getFamilyDataRevision: vi.fn(() => NEVER),
          getUsers: vi.fn(() => of([])),
          claimReward,
        } },
      ],
    });
    const service = TestBed.inject(CalendarService);
    let firstCommand = '';
    service.claimReward(10, 4).subscribe({ error: () => undefined });
    firstCommand = claimReward.mock.calls[0][2];
    service.claimReward(10, 4).subscribe();
    expect(firstCommand).toMatch(/^[0-9a-f-]{36}$/i);
    expect(claimReward.mock.calls[1][2]).toBe(firstCommand);
    expect(sessionStorage.length).toBe(0);
    state.next({ status: 'ready', account: null, error: null });
  });

  it('clears cached family data when the same account receives a different role', () => {
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    const user = { id: 1, name: 'Privat' } as User;
    TestBed.configureTestingModule({
      providers: [
        CalendarService,
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: ApiService, useValue: {
          getFamilyDataRevision: vi.fn(() => NEVER),
          getUsers: vi.fn(() => of([user])),
        } },
      ],
    });
    const service = TestBed.inject(CalendarService);
    let users: User[] = [];
    service.users$.subscribe((value) => users = value);
    service.refreshUsers();
    expect(users).toEqual([user]);
    state.next({ status: 'ready', account: { ...account, role: 'child' }, error: null });
    expect(users).toEqual([]);
    state.next({ status: 'ready', account: null, error: null });
  });

  it('cancels pending family data loads and does not publish an earlier account’s results', () => {
    const first: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account: first, error: null });
    const users = new Subject<User[]>();
    const categories = new Subject<Category[]>();
    const blocks = new Subject<TimeBlock[]>();
    const plans = new Subject<PlanDefinition[]>();
    TestBed.configureTestingModule({
      providers: [
        CalendarService,
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: ApiService, useValue: {
          getFamilyDataRevision: vi.fn(() => NEVER),
          getUsers: vi.fn(() => users),
          getCategories: vi.fn(() => categories),
          getAllBlocks: vi.fn(() => blocks),
          getPlans: vi.fn(() => plans),
        } },
      ],
    });
    const service = TestBed.inject(CalendarService);
    let currentUsers: User[] = [];
    let currentCategories: Category[] = [];
    let currentBlocks: TimeBlock[] = [];
    let currentPlans: PlanDefinition[] | null = null;
    service.users$.subscribe((value) => currentUsers = value);
    service.categories$.subscribe((value) => currentCategories = value);
    service.blocks$.subscribe((value) => currentBlocks = value);
    service.savedPlansState$.subscribe((value) => currentPlans = value.data);
    service.refreshUsers();
    service.loadCategories();
    service.loadAllBlocks();
    service.loadSavedPlans();

    state.next({ status: 'ready', account: { ...first, id: 2, family_id: 'b' }, error: null });
    expect(users.observed).toBe(false);
    expect(categories.observed).toBe(false);
    expect(blocks.observed).toBe(false);
    expect(plans.observed).toBe(false);
    users.next([{ id: 1, name: 'Privat' } as User]);
    categories.next([{ id: 1, label: 'Privat' } as Category]);
    blocks.next([{ id: 1, title: 'Privat' } as TimeBlock]);
    plans.next([{ id: 1, name: 'Privat' } as PlanDefinition]);
    expect(currentUsers).toEqual([]);
    expect(currentCategories).toEqual([]);
    expect(currentBlocks).toEqual([]);
    expect(currentPlans).toBeNull();
    state.next({ status: 'ready', account: null, error: null });
  });

  it('keeps a newly added family member visible when an older user request finishes later', () => {
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    const oldUsers = new Subject<User[]>();
    const newUsers = new Subject<User[]>();
    const member: User = {
      id: 1, name: 'Kind', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    TestBed.configureTestingModule({
      providers: [
        CalendarService,
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: ApiService, useValue: {
          getFamilyDataRevision: vi.fn(() => NEVER),
          getUsers: vi.fn().mockReturnValueOnce(oldUsers).mockReturnValueOnce(newUsers),
          addUser: vi.fn(() => of({ user_id: member.id })),
        } },
      ],
    });
    const service = TestBed.inject(CalendarService);
    let users: User[] = [];
    service.users$.subscribe((value) => users = value);
    service.refreshUsers();
    service.addUser(member.name, member.role).subscribe();
    newUsers.next([member]);
    oldUsers.next([]);
    expect(users).toEqual([member]);
    state.next({ status: 'ready', account: null, error: null });
  });

  it('does not replace a saved visibility choice with an older load response', () => {
    const account: AuthAccount = {
      id: 1, family_id: 'a', profile_id: 1, email: '', display_name: '',
      role: 'adult', email_verified: true, is_active: true,
    };
    const state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    const oldVisibility = new Subject<{ hidden_profile_ids: number[] }>();
    TestBed.configureTestingModule({
      providers: [
        CalendarService,
        { provide: AuthService, useValue: { state$: state.asObservable(), get currentAccount() { return state.value.account; } } },
        { provide: ApiService, useValue: {
          getFamilyDataRevision: vi.fn(() => NEVER),
          getCalendarVisibility: vi.fn(() => oldVisibility),
          updateCalendarVisibility: vi.fn((ids: number[]) => of({ hidden_profile_ids: ids })),
        } },
      ],
    });
    const service = TestBed.inject(CalendarService);
    let hidden: number[] = [];
    service.hiddenCalendarProfiles$.subscribe((ids) => hidden = ids);
    service.loadCalendarVisibility();
    service.updateCalendarVisibility([1]).subscribe();
    oldVisibility.next({ hidden_profile_ids: [] });
    expect(hidden).toEqual([1]);
    expect(service.calendarVisibilityReady).toBe(true);
    state.next({ status: 'ready', account: null, error: null });
    expect(hidden).toEqual([]);
    expect(service.calendarVisibilityReady).toBe(false);
  });
});
