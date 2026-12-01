import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CalendarService } from '../../../../../services/calendar.service';
import { toastInterceptor } from '../../../../../services/toast.interceptor';
import { ToastService, ToastState } from '../../../../../services/toast.service';
import { AdminEditorActions } from '../../action-footer/action-footer.component';
import { UsersComponent } from './users.component';

describe('UsersComponent deletion', () => {
  let component: UsersComponent;
  let http: HttpTestingController;
  let toast: ToastService;
  let state: ToastState | null;

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([toastInterceptor])),
        provideHttpClientTesting(),
        {
          provide: CalendarService,
          useFactory: (client: HttpClient) => ({
            deleteUser: (id: number) => client.delete(`/api/users/${id}`),
          }),
          deps: [HttpClient],
        },
      ],
    });
    component = TestBed.runInInjectionContext(() => new UsersComponent());
    http = TestBed.inject(HttpTestingController);
    toast = TestBed.inject(ToastService);
    state = null;
    toast.state$.subscribe((value) => { state = value; });
  });

  afterEach(() => {
    http.verify();
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('uses the cancelable toast instead of a browser confirmation', () => {
    const confirm = vi.spyOn(window, 'confirm');
    const closed = vi.fn();
    component.memberClosed.subscribe(closed);

    component.deleteUser(7);
    component.deleteUser(7);
    expect(confirm).not.toHaveBeenCalled();
    expect(state?.message).toBe('Wird gelöscht');
    expect(state?.cancelable).toBe(true);
    http.expectNone('/api/users/7');

    vi.advanceTimersByTime(3000);
    http.expectOne('/api/users/7').flush({});
    expect(closed).toHaveBeenCalledOnce();
    expect(state?.message).toBe('Wurde gelöscht.');
    expect(component.saving).toBe(false);
  });

  it('does not delete or report an error when the toast is cancelled', () => {
    const log = vi.spyOn(console, 'error');
    component.activeUsers = [{
      id: 7, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    }];
    component.selectedUserId = 7;
    const actions: AdminEditorActions[] = [];
    component.editorActionsChange.subscribe((value) => { actions.push(value); });
    component.onMemberActionsChanged({ dirty: false, canDelete: false, save() {}, cancel() {} });
    component.deleteUser(7);
    expect(actions[actions.length - 1].busy).toBe(true);
    const id = state?.id;
    if (id === undefined) throw new Error('Toast fehlt.');
    toast.cancelAction(id);

    http.expectNone('/api/users/7');
    expect(component.saving).toBe(false);
    expect(actions[actions.length - 1].busy).toBe(false);
    expect(component.userActionError).toBe('');
    expect(log).not.toHaveBeenCalled();
  });

  it('keeps the editor open and reports a deletion failure', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const closed = vi.fn();
    component.memberClosed.subscribe(closed);
    component.deleteUser(7);
    vi.advanceTimersByTime(3000);
    http.expectOne('/api/users/7').flush(
      { detail: 'Dieses Mitglied ist noch verknüpft.' },
      { status: 409, statusText: 'Conflict' },
    );

    expect(closed).not.toHaveBeenCalled();
    expect(component.saving).toBe(false);
    expect(state?.message).toBe('Dieses Mitglied ist noch verknüpft.');
  });
});
