import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { FamilyTask } from '../../../../services/api.service';
import { User } from '../../../../services/calendar.service';
import { AccountInvitationRecord, AuthAccount } from '../../../../services/auth.service';
import { AuthService } from '../../../../services/auth.service';
import { ApiService } from '../../../../services/api.service';
import { PatchworkService } from '../../../../services/patchwork.service';
import { Subject, of } from 'rxjs';
import { AdminNavigationTreeComponent } from './admin-navigation-tree.component';

describe('AdminNavigationTreeComponent account entries', () => {
  let fixture: ComponentFixture<AdminNavigationTreeComponent>;
  let changes: Subject<void>;
  let shares: Array<Partial<import('../../../../services/patchwork.service').PatchworkShare>>;
  let delayedFamily: Subject<{ family_name: string; members: Array<{ id: number; name: string }> }> | null;

  const account: AuthAccount = {
    id: 12,
    family_id: 'family',
    email: 'account@example.invalid',
    display_name: 'Alex Beispiel',
    role: 'adult',
    profile_id: 7,
    profile_name: 'Alex',
    email_verified: true,
    is_active: true,
  };
  const invitation: AccountInvitationRecord = {
    id: 'invite-12',
    email: 'invited@example.invalid',
    role: 'child',
    profile_id: 9,
    profile_name: 'Sam',
    created_at: '2026-11-14T10:00:00Z',
    expires_at: '2026-11-21T10:00:00Z',
    status: 'pending',
  };

  beforeEach(async () => {
    changes = new Subject<void>();
    delayedFamily = null;
    shares = [
      { id: 33, individual: true, outgoing: true, target_email: 'gast@example.invalid', accepted: true,
        mutual_names: true, can_view_invited_family: true },
      { id: 34, individual: true, outgoing: false, family_name: 'Andere', accepted: true },
      { id: 35, individual: false, outgoing: true, target_email: 'offen@example.invalid', accepted: false },
    ];
    await TestBed.configureTestingModule({
      imports: [AdminNavigationTreeComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: ApiService, useValue: { getFamily: () => of({ id: 'family', name: 'Familie Beispiel' }) } },
        { provide: PatchworkService, useValue: {
          changes$: changes,
          list: () => of(shares),
          invitations: () => of([]),
          invitedFamily: () => delayedFamily ?? of({ family_name: 'Caro', members: [{ id: 1, name: 'Caro' }] }),
          requestableMembers: () => of([{ id: 1, name: 'Kim', status: 'pending' }, { id: 2, name: 'Inaktiv', status: 'none' }]),
        } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(AdminNavigationTreeComponent);
    fixture.componentRef.setInput('activeTab', 'accounts');
    fixture.componentRef.setInput('accounts', [account]);
    fixture.componentRef.setInput('invitations', [invitation]);
    fixture.detectChanges();
  });

  it('discards a late family response when the tab becomes hidden', () => {
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    delayedFamily = new Subject();
    fixture.componentRef.setInput('activeTab', 'users');
    fixture.detectChanges();
    visibility.mockReturnValue('hidden');
    document.dispatchEvent(new Event('visibilitychange'));
    delayedFamily.next({ family_name: 'Caro', members: [{ id: 1, name: 'Caro' }] });
    delayedFamily.complete();
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('Caro');
    visibility.mockRestore();
  });

  it('groups own and invited family members under their own family headings and clears revoked shares', () => {
    const member: User = {
      id: 7, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    fixture.componentRef.setInput('activeTab', 'users');
    fixture.componentRef.setInput('activeUsers', [member]);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(Array.from(element.querySelectorAll('.tree-family-heading')).map((heading) => heading.textContent?.trim()))
      .toEqual(['Fam; Familie Beispiel', 'Fam; Caro', 'Fam; Andere']);
    expect(element.textContent).toContain('Caro');
    expect(element.textContent).toContain('Kim');
    expect(element.textContent).toContain('Inaktiv');
    expect(element.textContent).not.toContain('offen@example.invalid');
    expect(element.querySelectorAll('button')).toHaveLength(4);
    expect(element.querySelector('button')?.textContent).toContain('Alex');
    const selections: Array<unknown> = [];
    fixture.componentInstance.sharedMemberChange.subscribe((selection) => selections.push(selection));
    const kim = Array.from(element.querySelectorAll('button')).find((button) => button.textContent?.includes('Kim'))!;
    kim.click();
    expect(selections).toEqual([{ connectionId: 34, shareId: 34, outgoing: false, id: 1, name: 'Kim', status: 'pending' }]);
    expect(kim.textContent).toContain('Bestätigung offen');
    shares = [];
    changes.next();
    fixture.detectChanges();
    expect(element.textContent).not.toContain('Caro');
    expect(element.textContent).not.toContain('Kim');
    expect(element.textContent).not.toContain('Inaktiv');
  });

  it('behält Familienmitglieder während einer verzögerten Aktualisierung sichtbar', () => {
    fixture.componentRef.setInput('activeTab', 'users');
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Caro');
    delayedFamily = new Subject();
    changes.next();
    fixture.detectChanges();
    expect(element.textContent).toContain('Caro');
    expect(element.textContent).not.toContain('Familien werden geladen');
    delayedFamily.next({ family_name: 'Caro', members: [{ id: 1, name: 'Caro' }] });
    delayedFamily.complete();
  });

  it('shows personal calendar visibility rather than the legacy profile status', () => {
    const member: User = {
      id: 7, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: false,
    };
    fixture.componentRef.setInput('activeTab', 'users');
    fixture.componentRef.setInput('activeUsers', [member]);
    fixture.componentRef.setInput('visibilityLoaded', true);
    fixture.componentRef.setInput('hiddenProfileIds', []);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('[aria-label="Alex in deinem Kalender sichtbar"]')).not.toBeNull();
    fixture.componentRef.setInput('hiddenProfileIds', [7]);
    fixture.detectChanges();
    expect(element.querySelector('[aria-label="Alex in deinem Kalender ausgeblendet"]')).not.toBeNull();
  });

  it('lists account and pending invitation entries and emits selection actions', () => {
    const actions: Array<{ type: string; id?: number | string | null }> = [];
    fixture.componentInstance.action.subscribe((action) => actions.push(action));

    const buttons = Array.from(fixture.nativeElement.querySelectorAll('button')) as HTMLButtonElement[];
    expect(buttons.map((button) => button.textContent)).toEqual([
      '＋Familienmitglied einladen',
      '●Alex Beispiel · account@example.invalid',
      '✉invited@example.invalid · Einladung offen',
    ]);

    buttons[0].click();
    buttons[1].click();
    buttons[2].click();
    expect(actions).toEqual([
      { type: 'accounts', id: undefined, categoryId: undefined },
      { type: 'account', id: 12, categoryId: undefined },
      { type: 'invitation', id: 'invite-12', categoryId: undefined },
    ]);
  });

  it('does not show invitations that are no longer pending', () => {
    fixture.componentRef.setInput('invitations', [{ ...invitation, status: 'expired' }]);
    fixture.detectChanges();

    const buttons = fixture.nativeElement.querySelectorAll('button');
    expect(buttons).toHaveLength(2);
    expect(buttons[1].textContent).toContain(account.email);
  });

  it('groups open family tasks by member and emits actions to add, list and select tasks', () => {
    const member: User = {
      id: 7,
      name: 'Alex',
      role: 'child_10',
      current_points: 0,
      status_school: 'GREEN',
      status_sport: 'BASE',
      color_code: '#228be6',
      state_code: null,
      assigned_plan_id: null,
      is_active: true,
    };
    const tasks: FamilyTask[] = [
      {
        id: 12,
        title: 'Ranzen packen',
        member_id: member.id,
        due_date: '2026-11-24',
        parent_id: null,
        points: 2,
        completed: false,
        points_awarded: false,
      },
      {
        id: 13,
        title: 'Hausaufgaben',
        member_id: member.id,
        due_date: '2026-11-24',
        parent_id: 12,
        points: 0,
        completed: true,
        points_awarded: false,
      },
    ];
    fixture.componentRef.setInput('activeTab', 'familyTasks');
    fixture.componentRef.setInput('activeUsers', [member]);
    fixture.componentRef.setInput('familyTasks', tasks);
    fixture.detectChanges();
    const actions: Array<{ type: string; id?: number | string | null }> = [];
    fixture.componentInstance.action.subscribe((action) => actions.push(action));

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelectorAll('.family-task-member')).toHaveLength(1);
    expect(Array.from(element.querySelectorAll('.family-task-item')).map((item) =>
      item.textContent?.replace(/\s+/g, ' ').trim(),
    )).toEqual(['Ranzen packen · 24.11. · 2 Punkte']);
    expect(element.querySelector('.family-task-item strong')?.textContent).toBe('Ranzen packen');
    expect(element.querySelector('.family-subtask-add')).toBeNull();
    expect(element.querySelector('.family-subtask-item')).toBeNull();

    const addTask = element.querySelector('.family-task-add') as HTMLButtonElement;
    const addSubtask = element.querySelector('.family-task-subtask-plus') as HTMLButtonElement;
    const listButton = element.querySelector('.family-task-list-button') as HTMLButtonElement;
    const taskButton = element.querySelector('.family-task-item') as HTMLButtonElement;
    expect(listButton.closest('.family-task-member-heading')).not.toBeNull();
    addTask.click();
    addSubtask.click();
    listButton.click();
    taskButton.click();

    expect(actions.map(({ type, id }) => [type, id])).toEqual([
      ['newFamilyTask', member.id],
      ['newFamilySubtask', tasks[0].id],
      ['familyTaskList', member.id],
      ['familyTask', tasks[0].id],
    ]);
  });

  it('offers the list for members without tasks and adds a subtask to the displayed series occurrence', () => {
    const member: User = {
      id: 7, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    const emptyMember = { ...member, id: 8, name: 'Sam' };
    const occurrence: FamilyTask = {
      id: 21, title: 'Lesen', member_id: member.id, due_date: '2099-01-05',
      parent_id: null, points: 2, completed: false, points_awarded: false,
      series_id: 3, repeat_weekdays: ['Montag', 'Mittwoch'], series_start_date: '2099-01-05',
      series_end_date: '2099-02-05',
    };
    fixture.componentRef.setInput('activeTab', 'familyTasks');
    fixture.componentRef.setInput('activeUsers', [member, emptyMember]);
    fixture.componentRef.setInput('familyTasks', [
      { ...occurrence, id: 22, due_date: '2099-01-12' }, occurrence,
    ]);
    fixture.detectChanges();

    const actions: Array<{ type: string; id?: number | string | null }> = [];
    fixture.componentInstance.action.subscribe((action) => actions.push(action));
    const element = fixture.nativeElement as HTMLElement;
    const listButtons = element.querySelectorAll<HTMLButtonElement>('.family-task-member-heading .family-task-list-button');
    expect(listButtons).toHaveLength(2);
    listButtons[1].click();
    const row = element.querySelector('.family-task-row') as HTMLElement;
    expect(row.querySelector('.family-task-item small')?.textContent)
      .toBe(' · 05.01. · wöchentl. Mo, Mi · 2 Punkte');
    expect(row.querySelector('.family-task-item strong')?.textContent).toBe('Lesen');
    expect(fixture.componentInstance.familyTaskDescription({ ...occurrence, series_end_date: null }))
      .toBe('05.01. · wöchentl. Mo, Mi · 2 Punkte');
    expect(row.querySelector('.family-task-item .item-name')?.firstElementChild)
      .toBe(row.querySelector('.series-marker'));
    (row.querySelector('.family-task-subtask-plus') as HTMLButtonElement).click();
    expect(actions.map(({ type, id }) => [type, id])).toEqual([
      ['familyTaskList', emptyMember.id],
      ['newFamilySubtask', occurrence.id],
    ]);
  });
});
