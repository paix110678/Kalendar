import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { of, Subject, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService, PersonEventType, PlanDefinition } from '../../../../../../services/api.service';
import { CalendarService, User } from '../../../../../../services/calendar.service';
import { SessionBoundaryService } from '../../../../../../services/session-boundary.service';
import { SchoolService } from '../../../../../../services/school.service';
import { AdminEditorActions } from '../../../action-footer/action-footer.component';
import { MemberDetailsComponent } from './member-details.component';

describe('MemberDetailsComponent', () => {
  let fixture: ComponentFixture<MemberDetailsComponent>;

  const eventType: PersonEventType = {
    id: 12,
    user_id: 3,
    name: 'Mathematik',
    color: '#228be6',
    category_id: 8,
  };

  const secondEventType: PersonEventType = {
    id: 13,
    user_id: 3,
    name: 'Lesen',
    color: '#40c057',
    category_id: 9,
  };

  const plan: PlanDefinition = {
    id: 7,
    name: 'Schulplan',
    days: ['Montag', 'Mittwoch', 'Freitag'],
    hours_count: 2,
    hours: [
      { start_time: '08:00', end_time: '08:45' },
      { start_time: '08:50', end_time: '09:35' },
    ],
    uniform_time: false,
    uniform_count: false,
    day_hours: {
      Montag: [{ start_time: '08:00', end_time: '08:45' }],
      Mittwoch: [
        { start_time: '09:00', end_time: '09:45' },
        { start_time: '10:00', end_time: '10:45' },
      ],
      Freitag: [{ start_time: '08:30', end_time: '09:15' }],
    },
    exclude_school_holidays: false,
    exclude_public_holidays: false,
  };

  const user: User = {
    id: 3,
    name: 'Alex',
    role: 'child_10',
    current_points: 23,
    status_school: 'RED',
    status_sport: 'SILBER',
    color_code: '#228be6',
    state_code: null,
    assigned_plan_id: null,
    is_active: true,
  };
  const updateUserProfile = vi.fn((_userId: number, profile: Partial<User>) =>
    of({ user: { ...user, ...profile }, blocks_changed: false }),
  );
  const applyPlan = vi.fn(() => of({
    status: 'ok',
    created_blocks: 3,
    assigned_plan_id: plan.id,
    assignment_id: 12,
  }));
  const getUserPlanAssignment = vi.fn(() => of({
    id: 12,
    user_id: user.id,
    plan_id: plan.id,
    title: plan.name,
    events: [],
  }));
  const getFamily = vi.fn(() => of({ id: 'a', name: 'Familie Beispiel' }));
  const ensureHolidayState = vi.fn();

  beforeEach(async () => {
    updateUserProfile.mockClear();
    applyPlan.mockClear();
    getUserPlanAssignment.mockClear();
    getFamily.mockReset();
    getFamily.mockReturnValue(of({ id: 'a', name: 'Familie Beispiel' }));
    ensureHolidayState.mockReset();
    await TestBed.configureTestingModule({
      imports: [MemberDetailsComponent],
      providers: [
        {
          provide: ApiService,
          useValue: {
            getFamily,
            getPersonEventTypes: vi.fn(() => of([eventType, secondEventType])),
            getPlans: vi.fn(() => of([plan])),
            getUserPlanAssignment,
          },
        },
        {
          provide: CalendarService,
          useValue: {
            reloadUsers: vi.fn(() => of([user])),
            updateUserProfile,
            ensureHolidayState,
            applyPlan,
            categories$: of([
              { id: 8, label: 'Schule' },
              { id: 9, label: 'Freizeit' },
              { id: 10, label: 'Ohne Tasks' },
            ]),
          },
        },
        { provide: SchoolService, useValue: { listReports: vi.fn(() => of([])) } },
      ],
    }).compileComponents();

    TestBed.inject(SessionBoundaryService).setAccount({
      id: 1, family_id: 'a', profile_id: 1, role: 'adult',
      email: '', display_name: '', email_verified: true, is_active: true,
    });
    fixture = TestBed.createComponent(MemberDetailsComponent);
    fixture.componentRef.setInput('user', user);
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('shows the member’s family as a read-only field', () => {
    const field = fixture.nativeElement.querySelector('input[aria-label="Familie des Mitglieds"]') as HTMLInputElement;
    expect(field.value).toBe('Familie Beispiel');
    expect(field.readOnly).toBe(true);
  });

  it('shows certificate settings for children and teenagers only', () => {
    expect(fixture.nativeElement.querySelector('app-member-certificates')).not.toBeNull();

    fixture.componentRef.setInput('user', { ...user, role: 'adult' });
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('app-member-certificates')).toBeNull();

    fixture.componentRef.setInput('user', { ...user, role: 'child_14' });
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('app-member-certificates')).not.toBeNull();
  });

  it('forwards certificate save and cancel actions to the parent footer', () => {
    const component = fixture.componentInstance;
    const published: AdminEditorActions[] = [];
    const save = vi.fn();
    const cancel = vi.fn();
    component.editorActionsChange.subscribe((actions) => published.push(actions));
    component.onCertificateEditorActionsChange({
      dirty: true, canDelete: false, save, cancel,
    });

    const actions = published[published.length - 1];
    expect(actions.dirty).toBe(true);
    actions.save();
    actions.cancel();
    expect(save).toHaveBeenCalledOnce();
    expect(cancel).toHaveBeenCalledOnce();
  });

  it('does not retain the family name after a session change', () => {
    TestBed.inject(SessionBoundaryService).setAccount(null);
    fixture.detectChanges();
    const field = fixture.nativeElement.querySelector('input[aria-label="Familie des Mitglieds"]') as HTMLInputElement;
    expect(field.value).toBe('');
  });

  it('displays an error when the family cannot be loaded', async () => {
    getFamily.mockReturnValueOnce(throwError(() => new Error('offline')));
    const failingFixture = TestBed.createComponent(MemberDetailsComponent);
    failingFixture.componentRef.setInput('user', user);
    failingFixture.detectChanges();
    await failingFixture.whenStable();
    expect((failingFixture.nativeElement as HTMLElement).textContent)
      .toContain('Familie konnte nicht geladen werden.');
    failingFixture.destroy();
  });

  it('renders only the plan selection without the removed plan grid', () => {
    const component = fixture.componentInstance;
    component.selectPlan(plan.id);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;

    expect(element.textContent).not.toContain('Wähle für jede Stunde');
    expect(element.querySelector('lib-plan-learn')).toBeNull();
    expect(component.scheduleDays).toEqual(['Montag', 'Mittwoch', 'Freitag']);
    expect(component.scheduleEntries.map(({ day_of_week, period }) => ({ day_of_week, period }))).toEqual([
      { day_of_week: 'Montag', period: 1 },
      { day_of_week: 'Mittwoch', period: 1 },
      { day_of_week: 'Mittwoch', period: 2 },
      { day_of_week: 'Freitag', period: 1 },
    ]);
  });

  it('loads the saved assignment for the selected plan', async () => {
    const component = fixture.componentInstance;
    component.selectedPlanId = plan.id;
    component.loadPlans();

    await vi.waitFor(() => expect(getUserPlanAssignment).toHaveBeenCalledWith(user.id, plan.id));
  });

  it('displays plan application errors outside the conflict manager', async () => {
    const component = fixture.componentInstance;
    component.plans = [{ ...plan, uniform_activities: true, uniform_task_id: 42 }];
    component.selectPlan(plan.id);
    applyPlan.mockImplementationOnce(() => throwError(() => new HttpErrorResponse({
      status: 422,
      error: { detail: 'Der Plan kann nicht übernommen werden.' },
    })));

    component.applyPlan();

    await vi.waitFor(() => expect(component.planError).toBe('Der Plan kann nicht übernommen werden.'));
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('[role="alert"]')?.textContent)
      .toContain('Der Plan kann nicht übernommen werden.');
  });

  it('applies one selected task to every time slot for uniform activities', () => {
    const component = fixture.componentInstance;
    component.plans = [{ ...plan, uniform_activities: true, uniform_task_id: 42 }];
    component.selectPlan(plan.id);

    component.applyPlan();

    expect(applyPlan).toHaveBeenCalledWith(
      user.id,
      plan.id,
      plan.name,
      [],
      [],
    );
    expect(component.planError).toBe('');
  });

  it('does not reuse old assignment tasks for empty slots in a partly filled plan', () => {
    const component = fixture.componentInstance;
    const partlyFilledPlan: PlanDefinition = {
      ...plan,
      uniform_activities: false,
      activity_subjects: {
        Montag: [42],
        Mittwoch: [0, 0],
        Freitag: [0],
      },
    };
    component.plans = [partlyFilledPlan];
    component.selectPlan(plan.id);
    component.scheduleEntries = component.scheduleEntries.map((entry) => ({
      ...entry,
      event_type_id: eventType.id,
    }));

    component.applyPlan();

    expect(applyPlan).toHaveBeenCalledWith(
      user.id,
      plan.id,
      plan.name,
      [],
      [],
    );
  });

  it('keeps remaining conflicts open after saving and closes when the plan is applied', async () => {
    const component = fixture.componentInstance;
    component.plans = [{ ...plan, uniform_activities: true, uniform_task_id: 42 }];
    component.selectPlan(plan.id);
    component.conflicts = [
      {
        id: 21,
        title: 'Sport',
        day_of_week: 'Montag',
        start_time: '08:15',
        end_time: '09:00',
        type: 'sport',
        action: 'delete',
        newDay: 'Montag',
        newStart: '',
        newEnd: '',
      },
      {
        id: 22,
        title: 'Musik',
        day_of_week: 'Mittwoch',
        start_time: '09:00',
        end_time: '09:45',
        type: 'duty',
        action: 'delete',
        newDay: 'Mittwoch',
        newStart: '',
        newEnd: '',
      },
    ];
    component.conflictDialogOpen = true;
    applyPlan.mockImplementationOnce(() => throwError(() => new HttpErrorResponse({
      status: 409,
      error: {
        detail: {
          message: 'Ein Konflikt besteht weiterhin.',
          conflicts: [{
            id: 21,
            title: 'Sport',
            day_of_week: 'Montag',
            start_time: '08:15',
            end_time: '09:00',
            type: 'sport',
          }],
        },
      },
    })));
    applyPlan.mockImplementationOnce(() => of({
      status: 'ok',
      created_blocks: 3,
      assigned_plan_id: plan.id,
      assignment_id: 12,
    }));
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    const saveButton = element.querySelector<HTMLButtonElement>('.conflict-dialog-actions .footer-save');
    const cancelButton = element.querySelector<HTMLButtonElement>('.conflict-dialog-actions .footer-cancel');
    expect(saveButton?.getAttribute('aria-label')).toBe('Speichern');
    expect(cancelButton?.getAttribute('aria-label')).toBe('Abbrechen');
    expect(saveButton?.textContent?.trim()).toBe('');
    expect(cancelButton?.textContent?.trim()).toBe('');

    saveButton?.click();
    await vi.waitFor(() => expect(component.conflicts).toHaveLength(1));
    expect(component.conflictDialogOpen).toBe(true);

    saveButton?.click();
    await vi.waitFor(() => expect(component.conflictDialogOpen).toBe(false));
    expect(applyPlan).toHaveBeenCalledTimes(2);
  });

  it('closes the conflict dialog without applying the plan when cancelled', () => {
    const component = fixture.componentInstance;
    component.conflictDialogOpen = true;
    fixture.detectChanges();

    const cancelButton = (fixture.nativeElement as HTMLElement)
      .querySelector<HTMLButtonElement>('.conflict-dialog-actions .footer-cancel');
    cancelButton?.click();

    expect(component.conflictDialogOpen).toBe(false);
    expect(applyPlan).not.toHaveBeenCalled();
  });

  it('keeps managed fields out of member details and preserves stored values on profile updates', async () => {
    const settingsForm = (fixture.nativeElement as HTMLElement).querySelector('.settings-form');
    const component = fixture.componentInstance;

    expect(settingsForm?.textContent).not.toContain('Farbe');
    expect(settingsForm?.textContent).not.toContain('Aktiv');
    expect(settingsForm?.textContent).not.toContain('Schulstatus');
    expect(settingsForm?.textContent).not.toContain('Sportstatus');
    expect(settingsForm?.textContent).not.toContain('Sterne');
    expect(settingsForm?.querySelector('input[type="checkbox"]')).toBeNull();

    component.name = 'Alex Neu';
    await component.saveChanges();

    expect(updateUserProfile).toHaveBeenCalledWith(
      user.id,
      expect.objectContaining({
        current_points: user.current_points,
        status_school: user.status_school,
        status_sport: user.status_sport,
      }),
    );
  });

  it('does not save a member after the session changes while preparing holidays', async () => {
    const boundary = TestBed.inject(SessionBoundaryService);
    const account = {
      id: 1, family_id: 'a', profile_id: 1, role: 'adult' as const,
      email: '', display_name: '', email_verified: true, is_active: true,
    };
    boundary.setAccount(account);
    const holidays = new Subject<unknown>();
    ensureHolidayState.mockReturnValueOnce(holidays);
    const component = fixture.componentInstance;
    component.name = 'Alex Neu';
    component.stateCode = 'BE';
    const pending = component.saveChanges();
    holidays.next({ states: ['BE'], holidays: [] });
    boundary.setAccount({ ...account, id: 2, family_id: 'b' });
    boundary.setAccount(account);
    await pending;

    expect(updateUserProfile).not.toHaveBeenCalled();
    expect(applyPlan).not.toHaveBeenCalled();
  });

  it('does not apply a plan after the member page is destroyed during profile saving', async () => {
    const profileUpdate = new Subject<{ user: User; blocks_changed: boolean }>();
    updateUserProfile.mockReturnValueOnce(profileUpdate);
    const component = fixture.componentInstance;
    component.name = 'Alex Neu';
    component.selectedPlanId = plan.id;
    const pending = component.saveChanges();
    profileUpdate.next({ user, blocks_changed: false });
    fixture.destroy();
    await pending;

    expect(updateUserProfile).toHaveBeenCalledOnce();
    expect(applyPlan).not.toHaveBeenCalled();
  });

  it('discards a queued plan response when the account changes', () => {
    vi.useFakeTimers();
    const boundary = TestBed.inject(SessionBoundaryService);
    const component = fixture.componentInstance;
    component.selectedPlanId = plan.id;
    getUserPlanAssignment.mockClear();
    try {
      component.loadPlans();
      boundary.setAccount({
        id: 2, family_id: 'b', profile_id: 1, role: 'adult',
        email: '', display_name: '', email_verified: true, is_active: true,
      });
      vi.runAllTimers();
      expect(getUserPlanAssignment).not.toHaveBeenCalled();
    } finally {
      vi.clearAllTimers();
      vi.useRealTimers();
    }
  });
});
