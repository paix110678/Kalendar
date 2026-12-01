import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, NEVER, Subject, of } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { ApiService, PlanDefinition } from './api.service';
import { AuthAccount, AuthService, AuthState } from './auth.service';
import { CalendarService, Category, TimeBlock, User } from './calendar.service';

describe('CalendarService account changes', () => {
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
});
