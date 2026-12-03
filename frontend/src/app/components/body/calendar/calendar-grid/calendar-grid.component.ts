import { Component, OnInit, OnDestroy, inject, ChangeDetectorRef, computed, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  CalendarResource,
  CalendarEvent,
  DayAnnotation,
  GridCalendar,
  GridConfig,
  GridLabels,
  GridTheme,
  GridViewMode,
  VisibleRange,
  CalendarTask,
} from '@swbpapk_acmtemu/grid-calendar';
import { FamilyTask, PlanDefinition } from '../../../../services/api.service';
import { CalendarService, TimeBlock, User } from '../../../../services/calendar.service';
import { PatchworkCalendar, PatchworkService } from '../../../../services/patchwork.service';
import { BlockEditorComponent } from '../block-editor/block-editor.component';
import { TaskCommentsDialogComponent } from './task-comments-dialog/task-comments-dialog.component';
import { toSignal } from '@angular/core/rxjs-interop';
import { EMPTY, Subject, Subscription, catchError, concatMap } from 'rxjs';
import { ToastService } from '../../../../services/toast.service';

@Component({
  selector: 'app-calendar-grid',
  standalone: true,
  imports: [
    CommonModule,
    GridCalendar,
    BlockEditorComponent,
    TaskCommentsDialogComponent,
  ],
  templateUrl: './calendar-grid.component.html',
  styleUrls: [
    './calendar-grid.component.css',
    './calendar-grid.component.handy.css',
  ]
})
export class CalendarGridComponent implements OnInit, OnDestroy {
  public calendarService = inject(CalendarService);
  private cdr = inject(ChangeDetectorRef);
  private readonly toastService = inject(ToastService);
  private readonly patchwork = inject(PatchworkService);
  public readonly sharedCalendarError$ = this.patchwork.loadError$;
  private sharedCalendars: PatchworkCalendar[] = [];
  private readonly sharedResourceIds = new Map<string, number>();
  private readonly sharedEventIds = new Map<string, number>();

  public activeUsersSignal = toSignal(this.calendarService.users$, { initialValue: [] as User[] });
  public currentBlocksSignal = toSignal(this.calendarService.blocks$, { initialValue: [] as TimeBlock[] });
  private readonly familyTasksSignal = toSignal(this.calendarService.familyTasks$, {
    initialValue: [],
  });
  public commentsTaskId: number | null = null;
  public activeRewardsSignal = toSignal(this.calendarService.rewards$, { initialValue: [] as any[] });
  private readonly savedPlansSignal = toSignal(this.calendarService.savedPlansState$, {
    initialValue: { data: null, loading: false, error: null },
  });
  private readonly savedHolidayDataSignal = toSignal(this.calendarService.savedHolidayDataState$, {
    initialValue: { data: null, loading: false, error: null },
  });
  public readonly calendarDayAnnotations = computed(() => {
    const holidays = this.savedHolidayDataSignal().data?.holidays ?? [];
    const dates = this.visibleDates().map((date) => this.toDateKey(date));
    const resourceIds = this.visibleUserIds();
    const usersById = new Map(this.activeUsersSignal().map((user) => [user.id, user]));
    const annotationsByPersonAndDate = new Map<string, DayAnnotation>();

    for (const holiday of holidays) {
      if (!/^\d{4}-\d{2}-\d{2}$/.test(holiday.start_date) ||
          !/^\d{4}-\d{2}-\d{2}$/.test(holiday.end_date) ||
          holiday.end_date < holiday.start_date) {
        console.error('Ungültiger Ferien- oder Feiertagszeitraum:', holiday);
        continue;
      }

      const type = holiday.holiday_type === 'school' ? 'vacation' : 'holiday';
      for (const date of dates) {
        if (date < holiday.start_date || date > holiday.end_date) continue;
        for (const resourceId of resourceIds) {
          if (usersById.get(resourceId)?.state_code !== holiday.state_code) continue;
          const key = `${resourceId}:${date}:${type}`;
          const current = annotationsByPersonAndDate.get(key);
          if (!current || holiday.name.localeCompare(current.label) < 0) {
            annotationsByPersonAndDate.set(key, {
              date,
              resourceId,
              type,
              label: holiday.name,
            });
          }
        }
      }
    }

    return [...annotationsByPersonAndDate.values()].sort((left, right) =>
      left.date.localeCompare(right.date)
      || left.resourceId - right.resourceId
      || (left.type === right.type ? 0 : left.type === 'vacation' ? -1 : 1),
    );
  });
  public calendarEvents: CalendarEvent[] = [];
  public selectedUser: User | null = null;
  public showAdminPage = false;
  public showBlockEditor = false;
  public showRewardPage = false;
  public isEditingExisting = false;
  public currentViewMode: 'day' | '3days' | 'week' = 'day';
  public readonly visibleDates = signal<Date[]>([]);
  private readonly visibleUserIds = signal<number[]>([]);
  public hiddenUserIds: { [userId: number]: boolean } = {};
  public currentDayName!: TimeBlock['day_of_week'];
  public daysOfWeek: TimeBlock['day_of_week'][] = [
    'Montag',
    'Dienstag',
    'Mittwoch',
    'Donnerstag',
    'Freitag',
    'Samstag',
    'Sonntag',
  ];
  public currentEditingBlockId: number | null = null; 
  public readonly calendarConfig: GridConfig = {
    workingHoursStart: this.calendarService.START_HOUR,
    // Date treats hour 24 as 00:00, which would place the 24:00 label at the grid's start.
    workingHoursEnd: this.calendarService.END_HOUR - 1 / 60,
    pixelsPerHour: 60,
    gridLineIntervalMinutes: 5,
  };
  public readonly calendarTheme: GridTheme = {
    colorPrimary: '#212529',
    colorBackground: '#ffffff',
    colorBorder: '#212529',
    colorEventDefault: '#228be6',
    colorHourLine: '#495057',
    fontFamily: 'system-ui, sans-serif',
  };
  public readonly calendarLabels: Partial<GridLabels> = {
    today: 'Heute',
    previous: 'Vorheriger Zeitraum',
    next: 'Nächster Zeitraum',
    addNote: 'Kommentar hinzufügen',
    showNotes: 'Kommentare anzeigen ({count})',
  };
  public readonly anchorDate = this.getTodayAtMidnight();
  private visibleAnchorDate = new Date(this.anchorDate);
  private readonly blockSubscription = new Subscription();
  private readonly visibilityToggles = new Subject<number>();

  ngOnInit(): void {
    (window as any).hiddenUserIdsCache = this.hiddenUserIds;
    this.currentDayName = this.getDayName(this.visibleAnchorDate);
    this.blockSubscription.add(
      this.calendarService.blocks$.subscribe(() => this.syncCalendarEvents()),
    );
    this.blockSubscription.add(
      this.calendarService.users$.subscribe(() => {
        this.updateVisibleUserIds();
        this.syncCalendarEvents();
      }),
    );
    this.blockSubscription.add(
      this.calendarService.hiddenCalendarProfiles$.subscribe((ids) => {
        this.hiddenUserIds = Object.fromEntries(ids.map((id) => [id, true]));
        (window as any).hiddenUserIdsCache = this.hiddenUserIds;
        this.updateVisibleUserIds();
        this.syncCalendarEvents();
        this.cdr.markForCheck();
      }),
    );
    this.blockSubscription.add(
      this.visibilityToggles.pipe(
        concatMap((userId) => {
          if (!this.calendarService.calendarVisibilityReady) {
            this.toastService.show(false, 'Kalendersichtbarkeit ist noch nicht geladen.');
            return EMPTY;
          }
          const hiddenIds = new Set(
            Object.entries(this.hiddenUserIds).filter(([, hidden]) => hidden).map(([id]) => Number(id)),
          );
          if (hiddenIds.has(userId)) hiddenIds.delete(userId);
          else hiddenIds.add(userId);
          return this.calendarService.updateCalendarVisibility([...hiddenIds]).pipe(
            catchError((error: unknown) => {
              console.error('Kalendersichtbarkeit konnte nicht gespeichert werden:', error);
              this.toastService.show(false, 'Kalendersichtbarkeit konnte nicht gespeichert werden.');
              return EMPTY;
            }),
          );
        }),
      ).subscribe(),
    );
    this.blockSubscription.add(
      this.patchwork.calendars$.subscribe((calendars) => {
        this.sharedCalendars = calendars.filter((calendar) => calendar.visible);
        this.syncCalendarEvents();
        this.cdr.markForCheck();
      }),
    );
    this.blockSubscription.add(
      this.calendarService.savedPlansState$.subscribe(() => this.syncCalendarEvents()),
    );
    this.blockSubscription.add(
      this.calendarService.savedHolidayDataState$.subscribe(() => this.syncCalendarEvents()),
    );
    this.updateVisibleUserIds();
    this.updateViewTimeline();
  }

  ngOnDestroy(): void {
    this.blockSubscription.unsubscribe();
  }

  public get calendarViewMode(): GridViewMode {
    return this.currentViewMode === '3days' ? '3day' : this.currentViewMode;
  }

  public get calendarResources(): CalendarResource[] {
    const own = this.getVisibleUsers().map((user) => ({
      id: user.id,
      name: user.name,
      color: user.color_code,
    }));
    return [...own, ...this.sharedCalendars.flatMap((calendar) => calendar.profiles.filter((profile) => profile.visible !== false).map((profile) => ({
      id: this.sharedResourceId(calendar.id, profile.id),
      name: `${profile.name} (${calendar.family_name})`,
      color: profile.color_code,
    })))];
  }

  private sharedResourceId(shareId: number, profileId: number): number {
    const key = `${shareId}:${profileId}`;
    if (!this.sharedResourceIds.has(key)) this.sharedResourceIds.set(key, -(this.sharedResourceIds.size + 1));
    return this.sharedResourceIds.get(key)!;
  }

  private sharedEventId(shareId: number, blockId: number, date: string): number {
    const key = `${shareId}:${blockId}:${date}`;
    if (!this.sharedEventIds.has(key)) this.sharedEventIds.set(key, Number.MAX_SAFE_INTEGER - this.sharedEventIds.size);
    return this.sharedEventIds.get(key)!;
  }

  public get calendarTasks(): CalendarTask[] {
    return this.familyTasksSignal().map((task) => ({
      id: task.id,
      name: task.title,
      date: task.due_date,
      resourceId: task.member_id,
      ...(task.parent_id === null ? {} : { parentId: task.parent_id }),
      completed: task.completed,
      comments: task.comments ?? [],
    }));
  }

  public get familyTasks(): FamilyTask[] {
    return this.familyTasksSignal();
  }

  public get commentsTask(): FamilyTask | null {
    return this.familyTasks.find((task) => task.id === this.commentsTaskId) ?? null;
  }

  public openTaskComments(taskId: number): void {
    if (!this.familyTasks.some((task) => task.id === taskId)) {
      console.error(`Kommentare können nicht geöffnet werden: Aufgabe ${taskId} wurde nicht gefunden.`);
      return;
    }
    this.commentsTaskId = taskId;
  }

  public closeTaskComments(): void {
    this.commentsTaskId = null;
  }

  public onFamilyTasksChanged(tasks: FamilyTask[]): void {
    this.calendarService.setFamilyTasks(tasks);
  }

  public onCalendarTasksChange(updatedTasks: CalendarTask[]): void {
    const currentTasks = this.familyTasksSignal();
    const parents = new Set(
      currentTasks.flatMap((task) => task.parent_id === null ? [] : [task.parent_id]),
    );
    const updatedById = new Map(updatedTasks.map((task) => [task.id, task]));
    const changedTask = currentTasks.find((task) => {
      const updated = updatedById.get(task.id);
      return !parents.has(task.id) && updated !== undefined && updated.completed !== task.completed;
    });
    if (!changedTask) return;
    const updatedTask = updatedById.get(changedTask.id);
    if (!updatedTask) return;

    this.calendarService.updateFamilyTaskCompletion(changedTask.id, updatedTask.completed).subscribe({
      error: (error: unknown) => {
        console.error('Aufgabe konnte nicht aktualisiert werden:', error);
        this.calendarService.loadFamilyTasks();
      },
    });
  }

  public changeViewMode(mode: 'day' | '3days' | 'week'): void {
    this.currentViewMode = mode;
    this.updateViewTimeline();
  }

  public onVisibleRangeChange(range: VisibleRange): void {
    if (!this.isValidDate(range.from) || !this.isValidDate(range.to) || range.to < range.from) {
      console.error('Der Kalender hat einen ungültigen sichtbaren Zeitraum gemeldet:', range);
      return;
    }

    this.visibleAnchorDate = new Date(
      range.from.getFullYear(),
      range.from.getMonth(),
      range.from.getDate(),
    );
    this.currentDayName = this.getDayName(this.visibleAnchorDate);
    this.calendarService.loadFamilyTasks(this.toDateKey(range.to));
    this.updateViewTimeline();
  }

  private updateViewTimeline(): void {
    const visibleDayCount = this.currentViewMode === 'day'
      ? 1
      : this.currentViewMode === '3days'
        ? 3
        : 7;
    this.visibleDates.set(Array.from({ length: visibleDayCount }, (_, index) => {
      const date = new Date(this.visibleAnchorDate);
      date.setDate(date.getDate() + index);
      return date;
    }));
    this.syncCalendarEvents();
    this.cdr.detectChanges();
  }

  public editExistingBlock(block: TimeBlock): void {
    this.isEditingExisting = true;
    const owner = this.activeUsersSignal().find(u => u.id === block.user_id);
    if (owner) {
      localStorage.setItem('EDITING_BLOCK_ID', block.id.toString());
      this.currentEditingBlockId = block.id; 
      this.selectedUser = owner;
      this.showBlockEditor = true;
      this.cdr.detectChanges();
    }
  }

  public onEditorSuccess(): void {
    this.showBlockEditor = false;
    this.isEditingExisting = false;
    this.currentEditingBlockId = null;
    this.calendarEvents = this.calendarEvents.filter((event) => event.id >= 0);
    localStorage.removeItem('EDITING_BLOCK_ID');
    localStorage.removeItem('DRAWN_DAY');
    localStorage.removeItem('DRAWN_START_TIME');
    localStorage.removeItem('DRAWN_END_TIME');
    this.cdr.detectChanges();
  }

  public onEditorCancel(): void {
    this.showBlockEditor = false;
    this.isEditingExisting = false;
    this.currentEditingBlockId = null;
    this.calendarEvents = this.calendarEvents.filter((event) => event.id >= 0);
    localStorage.removeItem('EDITING_BLOCK_ID');
    localStorage.removeItem('DRAWN_DAY');
    localStorage.removeItem('DRAWN_START_TIME');
    localStorage.removeItem('DRAWN_END_TIME');
    this.calendarService.loadAllBlocks();
    this.cdr.detectChanges();
  }

  public toggleUserVisibility(userId: number, event: MouseEvent): void {
    event.stopPropagation();
    this.visibilityToggles.next(userId);
  }

  public isUserVisible(userId: number): boolean { 
    return !this.hiddenUserIds[userId]; 
  }

  public getVisibleUsers(): User[] { 
    return this.activeUsersSignal().filter(u => this.isUserVisible(u.id));
  }

  public openRewardDashboardForUser(user: User): void { 
    this.selectedUser = user; 
    this.showRewardPage = true; 
    this.cdr.detectChanges(); 
  }

  public onCalendarEventsChange(events: CalendarEvent[]): void {
    this.calendarEvents = events;
  }

  public onCalendarEventCreated(event: CalendarEvent): void {
    const user = this.activeUsersSignal().find((candidate) => candidate.id === event.resourceId);
    if (!user) {
      console.error(`Kalenderentwurf ${event.id} verweist auf keinen sichtbaren Benutzer.`);
      this.syncCalendarEvents();
      return;
    }

    const start = new Date(event.start);
    const end = new Date(event.end);
    if (!this.isValidDate(start) || !this.isValidDate(end)) {
      console.error(`Kalenderentwurf ${event.id} enthält eine ungültige Zeitspanne.`);
      this.syncCalendarEvents();
      return;
    }

    localStorage.removeItem('EDITING_BLOCK_ID');
    localStorage.setItem('DRAWN_DAY', this.getDayName(start));
    localStorage.setItem('DRAWN_START_TIME', this.formatTime(start));
    localStorage.setItem('DRAWN_END_TIME', this.formatTime(end));
    this.currentEditingBlockId = null;
    this.isEditingExisting = false;
    this.selectedUser = user;
    this.showBlockEditor = true;
    this.cdr.detectChanges();
  }

  public onCalendarEventClicked(event: CalendarEvent): void {
    const block = this.findTimeBlockForEvent(event);
    if (block && !this.isBlockReadOnly(block)) {
      this.editExistingBlock(block);
    }
  }

  public onCalendarEventEdited(eventId: number): void {
    const event = this.calendarEvents.find((candidate) => candidate.id === eventId);
    if (event && !event.locked) {
      this.onCalendarEventClicked(event);
    }
  }

  public onCalendarEventDeleted(event: CalendarEvent): void {
    const block = this.findTimeBlockForEvent(event);
    if (block && this.isBlockReadOnly(block)) {
      this.syncCalendarEvents();
      return;
    }
    if (!block) {
      console.error(`Kein Datenbank-Zeitblock für Kalendertermin ${event.id} gefunden.`);
      this.syncCalendarEvents();
      return;
    }
    if (!confirm('Zeitblock löschen?')) {
      this.syncCalendarEvents();
      return;
    }

    this.calendarService.deleteTimeBlock(block.id).subscribe({
      error: (error: unknown) => {
        console.error('Zeitblock konnte nicht gelöscht werden:', error);
        this.syncCalendarEvents();
      },
    });
  }

  public onCalendarEventMoved(event: CalendarEvent): void {
    this.persistCalendarEvent(event);
  }

  public onCalendarEventUpdated(event: CalendarEvent): void {
    this.persistCalendarEvent(event);
  }

  private syncCalendarEvents(): void {
    const visibleUserIds = new Set(this.getVisibleUsers().map((user) => user.id));
    const usersById = new Map(this.activeUsersSignal().map((user) => [user.id, user]));
    const plansById = new Map(
      (this.savedPlansSignal().data ?? []).map((plan: PlanDefinition) => [plan.id, plan]),
    );
    const holidays = this.savedHolidayDataSignal().data?.holidays ?? [];
    const pendingDrafts = this.calendarEvents.filter((event) => event.id < 0);
    const events = this.currentBlocksSignal()
      .filter((block) => visibleUserIds.has(block.user_id) && block.is_visible !== false)
      .flatMap((block) =>
        this.visibleDates()
          .filter((date) =>
            this.getDayName(date) === block.day_of_week
            && !this.isExcludedPlanDate(block, date, usersById, plansById, holidays),
          )
          .map((date) => {
            const dayIndex = this.daysOfWeek.indexOf(this.getDayName(date));
            const endCrossesMidnight = block.end_time === '00:00'
              && block.start_time !== '00:00';

            return {
              id: block.id * 10 + dayIndex,
              title: block.title,
              shortTitle: block.short_title,
              start: this.toCalendarDateTime(date, block.start_time),
              end: this.toCalendarDateTime(date, block.end_time, endCrossesMidnight),
              resourceId: block.user_id,
              category: block.type,
              color: block.color || this.calendarService.getCategoryColor(block.type),
              locked: this.isBlockReadOnly(block),
              meta: { blockId: block.id },
            };
          }),
      );

    const sharedEvents = this.sharedCalendars.flatMap((calendar) => {
      const users = new Map(calendar.profiles.map((profile) => [profile.id, profile]));
      const plans = new Map(calendar.plans.map((plan) => [plan.id, plan]));
      return calendar.blocks.filter((block) => users.get(block.user_id)?.visible !== false).flatMap((block) =>
        this.visibleDates().filter((date) =>
          this.getDayName(date) === block.day_of_week
          && !this.isExcludedPlanDate(block, date, users, plans, calendar.holidays),
        ).map((date) => ({
          id: this.sharedEventId(calendar.id, block.id, this.toDateKey(date)),
          title: block.title,
          start: this.toCalendarDateTime(date, block.start_time),
          end: this.toCalendarDateTime(date, block.end_time, block.end_time === '00:00' && block.start_time !== '00:00'),
          resourceId: this.sharedResourceId(calendar.id, block.user_id),
          color: block.color ?? users.get(block.user_id)?.color_code,
          locked: true,
          meta: { shared: true },
        })),
      );
    });
    this.calendarEvents = [...events, ...sharedEvents, ...pendingDrafts];
  }

  private isExcludedPlanDate(
    block: Pick<TimeBlock, 'user_id' | 'plan_assignment_id'>,
    date: Date,
    usersById: Map<number, Pick<User, 'state_code' | 'assigned_plan_id'>>,
    plansById: Map<number, Pick<PlanDefinition, 'exclude_school_holidays' | 'exclude_public_holidays'>>,
    holidays: Array<{ state_code: string; holiday_type: 'school' | 'public'; start_date: string; end_date: string }>,
  ): boolean {
    if (block.plan_assignment_id == null) return false;
    const user = usersById.get(block.user_id);
    const plan = user?.assigned_plan_id == null ? undefined : plansById.get(user.assigned_plan_id);
    if (!user?.state_code || !plan) return false;

    const dateKey = this.toDateKey(date);
    return holidays.some((holiday) =>
      holiday.state_code === user.state_code
      && dateKey >= holiday.start_date
      && dateKey <= holiday.end_date
      && (
        (holiday.holiday_type === 'school' && plan.exclude_school_holidays)
        || (holiday.holiday_type === 'public' && plan.exclude_public_holidays)
      ),
    );
  }

  private updateVisibleUserIds(): void {
    this.visibleUserIds.set(this.getVisibleUsers().map((user) => user.id));
  }

  private persistCalendarEvent(event: CalendarEvent): void {
    if (event.meta?.['shared'] === true || (event.resourceId != null && event.resourceId < 0)) {
      this.syncCalendarEvents();
      return;
    }
    const block = this.findTimeBlockForEvent(event);
    if (block && this.isBlockReadOnly(block)) {
      this.syncCalendarEvents();
      return;
    }
    const start = new Date(event.start);
    const end = new Date(event.end);
    if (!block || !this.isValidDate(start) || !this.isValidDate(end) || end <= start) {
      console.error(`Kalendertermin ${event.id} kann nicht gespeichert werden.`);
      this.syncCalendarEvents();
      return;
    }

    const userId = event.resourceId ?? block.user_id;
    const payload = {
      day_of_week: this.getDayName(start),
      start_time: this.formatTime(start),
      end_time: this.formatTime(end),
      title: block.title,
      short_title: block.short_title ?? null,
      type: block.type,
      user_id: userId,
    };

    this.calendarService.updateUserBlockOwner(block.id, userId).subscribe({
      next: () => {
        this.calendarService.moveTimeBlock(block.id, payload).subscribe({
          error: (error: unknown) => {
            console.error('Zeitblock konnte nicht verschoben werden:', error);
            this.calendarService.loadAllBlocks();
          },
        });
      },
      error: (error: unknown) => {
        console.error('Besitzer des Zeitblocks konnte nicht geändert werden:', error);
        this.calendarService.loadAllBlocks();
      },
    });
  }

  private findTimeBlockForEvent(event: CalendarEvent): TimeBlock | undefined {
    if (event.meta?.['shared'] === true || (event.resourceId != null && event.resourceId < 0)
        || [...this.sharedEventIds.values()].includes(event.id)) return undefined;
    const blockId = event.meta?.['blockId'];
    const databaseId = typeof blockId === 'number' ? blockId : Math.floor(event.id / 10);
    return this.currentBlocksSignal().find((block) => block.id === databaseId);
  }

  private isBlockReadOnly(block: TimeBlock): boolean {
    return block.is_locked || block.plan_assignment_id != null;
  }

  private getTodayAtMidnight(): Date {
    const today = new Date();
    return new Date(today.getFullYear(), today.getMonth(), today.getDate());
  }

  private toDateKey(date: Date): string {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  }

  private getDayName(date: Date): TimeBlock['day_of_week'] {
    return this.daysOfWeek[(date.getDay() + 6) % 7];
  }

  private toCalendarDateTime(date: Date, time: string, nextDay = false): string {
    const [hours, minutes] = time.split(':').map(Number);
    const dateTime = new Date(date);
    if (nextDay) {
      dateTime.setDate(dateTime.getDate() + 1);
    }
    dateTime.setHours(hours, minutes, 0, 0);
    return dateTime.toISOString();
  }

  private formatTime(date: Date): string {
    return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  }

  private isValidDate(date: Date): boolean {
    return !Number.isNaN(date.getTime());
  }
}
