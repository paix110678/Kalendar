import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { ApiService, FamilyTask } from '../../../services/api.service';
import { AuthService } from '../../../services/auth.service';
import { CalendarService } from '../../../services/calendar.service';
import { ToastService } from '../../../services/toast.service';
import { AdminEditorActions } from './action-footer/action-footer.component';
import { ConfigComponent } from './config.component';

describe('ConfigComponent family task navigation', () => {
  it('cancels a pending navigation warning when the settings page is destroyed', () => {
    vi.useFakeTimers();
    const toast = new ToastService();
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: CalendarService, useValue: { setFamilyDataRefreshPaused: vi.fn() } },
        { provide: AuthService, useValue: {} },
      ],
    });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService), TestBed.inject(AuthService), toast,
    );
    const cancel = vi.fn();
    component.editorActions = {
      dirty: true, canDelete: false, busy: false, saveLabel: 'Speichern',
      save: () => undefined, cancel,
    };
    try {
      component.onNavigationAction({ type: 'members' });
      component.ngOnDestroy();
      vi.advanceTimersByTime(6000);
      expect(cancel).not.toHaveBeenCalled();
      let state: unknown;
      toast.state$.subscribe((value) => state = value);
      expect(state).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('cancels delayed plan navigation when the settings page is destroyed', () => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: CalendarService, useValue: { setFamilyDataRefreshPaused: vi.fn() } },
        { provide: AuthService, useValue: {} },
        { provide: ToastService, useValue: {} },
      ],
    });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService),
      TestBed.inject(AuthService), TestBed.inject(ToastService),
    );
    component.tasksLoading = true;
    component.calendarCategories = [{ id: 1, value: 'school', label: 'Schule', color: '#ffffff', default_short: 'S' }];
    try {
      component.openSavedPlan(1);
      expect(vi.getTimerCount()).toBe(1);
      component.ngOnDestroy();
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.clearAllTimers();
      vi.useRealTimers();
    }
  });

  it('returns to the invitation form from a selected account', () => {
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: CalendarService, useValue: {} },
        { provide: AuthService, useValue: { currentAccount: { role: 'admin' } } },
        { provide: ToastService, useValue: {} },
      ],
    });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService),
      TestBed.inject(AuthService), TestBed.inject(ToastService),
    );
    component.activeTab = 'accounts';
    component.selectedAccountItemId = 'account:1';

    component.onNavigationAction({ type: 'accounts' });

    expect(component.activeTab).toBe('accounts');
    expect(component.selectedAccountItemId).toBeNull();
  });

  it('keeps the editor actions when the same plus is selected again', () => {
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: CalendarService, useValue: {} },
        { provide: AuthService, useValue: {} },
        { provide: ToastService, useValue: {} },
      ],
    });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService),
      TestBed.inject(AuthService), TestBed.inject(ToastService),
    );
    const actions: AdminEditorActions = {
      dirty: false, showSave: true, canDelete: false, busy: false,
      saveLabel: 'Aufgabe hinzufügen', save: () => {}, cancel: () => {},
    };
    const parent: FamilyTask = {
      id: 21, title: 'Lesen', member_id: 7, due_date: '2099-01-05',
      parent_id: null, points: 0, completed: false, points_awarded: false,
      series_id: 3,
    };
    component.familyTasks = [parent];

    component.openNewFamilyTask(7);
    component.editorActions = actions;
    component.openNewFamilyTask(7);
    expect(component.editorActions).toBe(actions);

    component.openNewFamilySubtask(parent.id);
    expect(component.editorActions).toBeNull();
    component.editorActions = actions;
    component.openNewFamilySubtask(parent.id);
    expect(component.editorActions).toBe(actions);

    component.openFamilyTaskList(7);
    component.closeFamilyTaskList();
    expect(component.selectedFamilyTaskMemberId).toBeNull();
    expect(component.editorActions).toBeNull();
  });
});
