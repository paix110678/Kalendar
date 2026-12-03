import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject, of, tap } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { CalendarService, TimeBlock, User } from '../../../../services/calendar.service';
import { PatchworkCalendar, PatchworkService } from '../../../../services/patchwork.service';
import { CalendarGridComponent } from './calendar-grid.component';
import { ToastService } from '../../../../services/toast.service';

describe('Kalendersichtbarkeit', () => {
  it('wendet gespeicherte Sichtbarkeit an, ohne Familienmitglieder zu deaktivieren', async () => {
    const user: User = {
      id: 1, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: false,
    };
    const hidden = new BehaviorSubject<number[]>([1]);
    const emptyState = { data: [], loading: false, error: null };
    await TestBed.configureTestingModule({
      imports: [CalendarGridComponent],
      providers: [{
        provide: CalendarService,
        useValue: {
          users$: of([user]),
          blocks$: of([]),
          familyTasks$: of([]),
          rewards$: of([]),
          savedPlansState$: of(emptyState),
          savedHolidayDataState$: of({ data: null, loading: false, error: null }),
          hiddenCalendarProfiles$: hidden,
          calendarVisibilityReady: true,
          updateCalendarVisibility: (ids: number[]) => {
            hidden.next(ids);
            return of(ids);
          },
          START_HOUR: 6,
          END_HOUR: 24,
        },
      }, { provide: PatchworkService, useValue: { calendars$: of([]), loadError$: of(null) } }],
    }).overrideComponent(CalendarGridComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(CalendarGridComponent);
    fixture.detectChanges();

    expect(fixture.componentInstance.calendarResources).toEqual([]);
    expect(user.is_active).toBe(false);
    hidden.next([]);
    expect(fixture.componentInstance.calendarResources.map((resource) => resource.id)).toEqual([1]);
    fixture.componentInstance.toggleUserVisibility(1, new MouseEvent('click'));
    expect(fixture.componentInstance.calendarResources).toEqual([]);
    expect(user.is_active).toBe(false);
    fixture.destroy();
  });

  it('speichert schnelle Sichtbarkeitswechsel nacheinander und meldet Fehler', async () => {
    const user: User = {
      id: 1, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    const hidden = new BehaviorSubject<number[]>([]);
    const requests: Subject<number[]>[] = [];
    const update = vi.fn(() => {
      const request = new Subject<number[]>();
      requests.push(request);
      return request.pipe(tap((ids) => hidden.next(ids)));
    });
    const toast = { show: vi.fn() };
    const emptyState = { data: [], loading: false, error: null };
    await TestBed.configureTestingModule({
      imports: [CalendarGridComponent],
      providers: [{
        provide: CalendarService,
        useValue: {
          users$: of([user]), blocks$: of([]), familyTasks$: of([]), rewards$: of([]),
          savedPlansState$: of(emptyState), savedHolidayDataState$: of({ data: null, loading: false, error: null }),
          hiddenCalendarProfiles$: hidden, calendarVisibilityReady: true,
          updateCalendarVisibility: update, START_HOUR: 6, END_HOUR: 24,
        },
      }, { provide: PatchworkService, useValue: { calendars$: of([]), loadError$: of(null) } },
      { provide: ToastService, useValue: toast }],
    }).overrideComponent(CalendarGridComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(CalendarGridComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.toggleUserVisibility(1, new MouseEvent('click'));
    component.toggleUserVisibility(1, new MouseEvent('click'));
    expect(update).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenNthCalledWith(1, [1]);
    requests[0].next([1]);
    requests[0].complete();
    expect(update).toHaveBeenNthCalledWith(2, []);
    requests[1].next([]);
    requests[1].complete();
    expect(component.calendarResources.map((resource) => resource.id)).toEqual([1]);
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    component.toggleUserVisibility(1, new MouseEvent('click'));
    requests[2].error(new Error('offline'));
    expect(component.calendarResources.map((resource) => resource.id)).toEqual([1]);
    expect(toast.show).toHaveBeenCalledWith(false, 'Kalendersichtbarkeit konnte nicht gespeichert werden.');
    log.mockRestore();
    fixture.destroy();
  });

  it('trennt gleiche IDs fremder Familien und schreibt fremde Termine nicht in den eigenen Kalender', async () => {
    const user: User = {
      id: 1, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    const day = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag'][new Date().getDay()] as TimeBlock['day_of_week'];
    const block: TimeBlock = {
      id: Math.floor(Number.MAX_SAFE_INTEGER / 10), user_id: 1, title: 'Eigener Termin',
      short_title: 'Eigene', day_of_week: day, start_time: '09:00', end_time: '10:00',
      type: 'school', is_locked: false, is_visible: true,
    };
    const shared = (id: number, visible: boolean): PatchworkCalendar => ({
      id, family_name: `Familie ${id}`, visible, permission: 'write',
      profiles: [{ id: 1, name: 'Kind', color_code: '#123456', state_code: null, assigned_plan_id: null }],
      blocks: [{ id: 1, user_id: 1, title: `Fremd ${id}`, day_of_week: day,
        start_time: '11:00', end_time: '12:00', is_locked: false, plan_assignment_id: null,
        person_event_type_id: null, type: 'school', color: null }],
      categories: [], plans: [], holidays: [],
    });
    const calendars = new BehaviorSubject([shared(1, true), shared(2, true)]);
    const updateUserBlockOwner = vi.fn();
    const deleteTimeBlock = vi.fn();
    const emptyState = { data: [], loading: false, error: null };
    await TestBed.configureTestingModule({
      imports: [CalendarGridComponent],
      providers: [{
        provide: CalendarService,
        useValue: {
          users$: of([user]), blocks$: of([block]), familyTasks$: of([]), rewards$: of([]),
          savedPlansState$: of(emptyState), savedHolidayDataState$: of({ data: null, loading: false, error: null }),
          hiddenCalendarProfiles$: of([]), START_HOUR: 6, END_HOUR: 24,
          getCategoryColor: () => '#228be6', updateUserBlockOwner, deleteTimeBlock,
        },
      }, { provide: PatchworkService, useValue: { calendars$: calendars, loadError$: of(null) } }],
    }).overrideComponent(CalendarGridComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(CalendarGridComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    expect(new Set(component.calendarResources.map((resource) => resource.id)).size).toBe(3);
    const foreign = component.calendarEvents.find((event) => event.title === 'Fremd 1')!;
    expect(foreign.locked).toBe(true);
    component.onCalendarEventClicked(foreign);
    component.onCalendarEventDeleted(foreign);
    component.onCalendarEventMoved(foreign);
    expect(component.showBlockEditor).toBe(false);
    expect(deleteTimeBlock).not.toHaveBeenCalled();
    expect(updateUserBlockOwner).not.toHaveBeenCalled();
    const own = component.calendarEvents.find((event) => event.title === 'Eigener Termin')!;
    component.onCalendarEventMoved({ ...own, resourceId: foreign.resourceId });
    expect(updateUserBlockOwner).not.toHaveBeenCalled();
    calendars.next([shared(1, false), shared(2, true)]);
    expect(component.calendarResources.map((resource) => resource.name)).toEqual(['Alex', 'Kind (Familie 2)']);
    expect(component.calendarEvents.some((event) => event.title === 'Fremd 1')).toBe(false);
    const hiddenMember = shared(1, true);
    hiddenMember.profiles[0].visible = false;
    calendars.next([hiddenMember, shared(2, true)]);
    expect(component.calendarResources.map((resource) => resource.name)).toEqual(['Alex', 'Kind (Familie 2)']);
    expect(component.calendarEvents.some((event) => event.title === 'Fremd 1')).toBe(false);
    calendars.next([]);
    expect(component.calendarResources.map((resource) => resource.name)).toEqual(['Alex']);
    const duringHoliday = shared(3, true);
    const today = new Date();
    const date = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    duringHoliday.profiles[0].state_code = 'BE';
    duringHoliday.profiles[0].assigned_plan_id = 1;
    duringHoliday.blocks[0].plan_assignment_id = 1;
    duringHoliday.plans = [{ id: 1, exclude_school_holidays: true, exclude_public_holidays: false }];
    duringHoliday.holidays = [{ state_code: 'BE', holiday_type: 'school', start_date: date, end_date: date }];
    calendars.next([duringHoliday]);
    expect(component.calendarResources).toHaveLength(2);
    expect(component.calendarEvents.some((event) => event.title === 'Fremd 3')).toBe(false);
    fixture.destroy();
  });
});
