import {
  Component,
  Input,
  Output,
  EventEmitter,
  OnDestroy,
  OnInit,
  ViewChild,
  ViewEncapsulation,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  ApiService,
  DatabaseBackup,
  DatabaseBackupList,
  FamilyTask,
  Holiday,
  HolidayStateData,
  PlanDefinition,
  TaskDefinition,
  WeatherLocation,
} from '../../../services/api.service';
import { CalendarService, Category } from '../../../services/calendar.service';
import { Subscription } from 'rxjs';
import { ToastService } from '../../../services/toast.service';

import { User } from '../../../services/calendar.service';
import {
  ActionFooterComponent,
  AdminEditorActions,
} from './action-footer/action-footer.component';
import { AuthService } from '../../../services/auth.service';
import { AccountTreeData } from './main/accounts/account-management.component';
import {
  AdminNavigationAction,
  AdminNavigationComponent,
  AdminTab,
} from './menu/admin-navigation.component';
import { AdminNavigationTreeComponent } from './tree/admin-navigation-tree.component';
import { ConfigMainComponent } from './main/config-main.component';
import { SharedMemberSelection } from '../../../services/patchwork.service';
import { AiAgent } from '../../../services/api.service';

@Component({
  selector: 'app-config',
  standalone: true,
  imports: [
    CommonModule,
    ActionFooterComponent,
    AdminNavigationComponent,
    AdminNavigationTreeComponent,
    ConfigMainComponent,
  ],
  templateUrl: './config.component.html',
  styleUrl: './config.component.css',
  encapsulation: ViewEncapsulation.None,
})
export class ConfigComponent implements OnInit, OnDestroy {
  public aiAgents: AiAgent[] = [];
  public selectedAiAgentId: number | null = null;
  public aiAgentsLoading = false;
  public aiAgentsError = '';
  @Input() activeUsers: User[] = [];
  @Input() activeRewards: any[] = [];

  // REPARIERT: Stellt das vom Shell-Template gesuchte Eingangsfeld fehlerfrei wieder her!
  @Input() selectedUser: any = null;

  @Output() closeAdmin = new EventEmitter<void>();

  @ViewChild(ConfigMainComponent) private mainComponent?: ConfigMainComponent;

  public activeTab: AdminTab = 'users';
  public selectedMemberId: number | null = null;
  public selectedSharedMember: SharedMemberSelection | null = null;
  public selectedAccountItemId: string | null = null;
  public accountTreeData: AccountTreeData = {
    accounts: [],
    invitations: [],
    loading: true,
    invitationsLoading: true,
    error: '',
  };
  public savedPlans: PlanDefinition[] = [];
  public selectedPlanId: number | null = null;
  public plansLoading = false;
  public plansLoadError = '';
  public savedHolidayStates: string[] = [];
  public savedHolidays: Holiday[] = [];
  public selectedHolidayState: string | null = null;
  public holidaysLoading = false;
  public holidaysLoadError = '';
  public dbTables: string[] = [];
  public databaseBackups: DatabaseBackup[] = [];
  public databaseBackupErrors: Array<{ file: string; error: string }> = [];
  public databaseBackupsLoading = false;
  public databaseBackupsError = '';
  public selectedDatabaseBackupId: string | null = null;
  public weatherLocations: WeatherLocation[] = [];
  public weatherLocationsLoading = false;
  public weatherLocationsError = '';
  public selectedWeatherLocationId: number | null = null;
  public calendarCategories: Category[] = [];
  public selectedCategoryId: number | null = null;
  public tasks: TaskDefinition[] = [];
  public tasksLoading = false;
  public tasksLoadError = '';
  public selectedTaskId: number | null = null;
  public familyTasks: FamilyTask[] = [];
  public familyTasksLoading = false;
  public familyTasksLoadError = '';
  public selectedFamilyTaskId: number | null = null;
  public selectedFamilyTaskMemberId: number | null = null;
  public selectedFamilyTaskParentId: number | null = null;
  public selectedFamilyTaskListMemberId: number | null = null;
  public expandedSections: Record<
    'plans' | 'holidays' | 'categories' | 'system' | 'database',
    boolean
  > = {
    plans: false,
    holidays: false,
    categories: false,
    system: false,
    database: false,
  };
  public editorActions: AdminEditorActions | null = null;
  public planSetupViewActive = false;
  public editorMessage = '';
  public editorError = false;
  private pendingNavigationAction: AdminNavigationAction | null = null;
  private pendingNavigationToastId: number | null = null;
  private openPlanTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly subscriptions = new Subscription();

  constructor(
    private apiService: ApiService,
    public readonly calendarService: CalendarService,
    private readonly authService: AuthService,
    private readonly toastService: ToastService,
  ) {}

  get isAdmin(): boolean {
    return this.authService.currentAccount?.role === 'admin';
  }

  get canManageAi(): boolean {
    return this.isAdmin || this.authService.currentAccount?.role === 'adult';
  }

  get isPlatformAdmin(): boolean {
    return this.authService.currentAccount?.is_platform_admin === true;
  }

  ngOnInit(): void {
    this.subscriptions.add(
      this.calendarService.categories$.subscribe((categories) => {
        this.calendarCategories = categories;
        if (
          this.selectedCategoryId !== null &&
          !categories.some((category) => category.id === this.selectedCategoryId)
        ) {
          this.selectedCategoryId = null;
        }
      }),
    );
    this.subscriptions.add(
      this.calendarService.savedPlansState$.subscribe((state) => {
        if (state.data !== null) this.savedPlans = state.data;
        this.plansLoading = state.loading;
        this.plansLoadError = state.error ?? '';
      }),
    );
    this.subscriptions.add(
      this.calendarService.savedHolidayDataState$.subscribe((state) => {
        if (state.data !== null) {
          this.savedHolidayStates = state.data.states;
          this.savedHolidays = state.data.holidays;
        }
        this.holidaysLoading = state.loading;
        this.holidaysLoadError = state.error ?? '';
      }),
    );
    this.subscriptions.add(
      this.calendarService.familyDataChanges$.subscribe(() => {
        if (this.editorActions?.dirty || this.editorActions?.busy) return;
        if (this.expandedSections.categories) this.refreshSavedTasks();
        if (this.activeTab === 'familyTasks') this.refreshFamilyTasks();
        if (this.expandedSections.system) this.refreshWeatherLocations();
      }),
    );
    this.subscriptions.add(
      this.calendarService.familyTasks$.subscribe((tasks) => {
        this.familyTasks = tasks;
      }),
    );
  }

  ngOnDestroy(): void {
    if (this.pendingNavigationToastId !== null) {
      this.toastService.cancelAction(this.pendingNavigationToastId);
    }
    if (this.openPlanTimer !== null) clearTimeout(this.openPlanTimer);
    this.calendarService.setFamilyDataRefreshPaused(false);
    this.subscriptions.unsubscribe();
  }

  onNavigationAction(action: AdminNavigationAction): void {
    if (this.activeTab === 'ai' && this.editorActions?.busy) return;
    if (this.editorActions?.dirty && !this.editorActions.busy) {
      if (this.pendingNavigationToastId !== null) {
        this.toastService.cancelAction(this.pendingNavigationToastId);
      }
      this.pendingNavigationAction = action;
      this.pendingNavigationToastId = this.toastService.beginWarning(
        'Ungespeicherte Änderungen',
        5000,
        () => this.confirmPendingNavigation(),
        () => {
          this.pendingNavigationAction = null;
          this.pendingNavigationToastId = null;
        },
      );
      return;
    }

    this.applyNavigationAction(action);
  }

  private confirmPendingNavigation(): void {
    const action = this.pendingNavigationAction;
    this.pendingNavigationAction = null;
    this.pendingNavigationToastId = null;
    if (!action) return;
    if (this.editorActions?.dirty) this.editorActions.cancel();
    this.applyNavigationAction(action);
  }

  private applyNavigationAction(action: AdminNavigationAction): void {
    if (action.type !== 'plans' && action.type !== 'savedPlan') {
      this.planSetupViewActive = false;
    }
    switch (action.type) {
      case 'ai':
        if (!this.canManageAi) return;
        this.editorActions = null;
        this.activeTab = 'ai';
        this.selectedAiAgentId = null;
        this.refreshAiAgents();
        break;
      case 'aiAgent':
        if (!this.canManageAi || this.activeTab !== 'ai') return;
        if (this.selectedAiAgentId === (typeof action.id === 'number' ? action.id : null)) return;
        this.selectedAiAgentId = typeof action.id === 'number' ? action.id : null;
        break;
      case 'refreshAiAgents':
        if (this.canManageAi && this.activeTab === 'ai') this.refreshAiAgents();
        break;
      case 'members':
        this.selectMembers();
        break;
      case 'member':
        if (typeof action.id === 'number') this.selectMember(action.id);
        break;
      case 'accounts':
        this.selectAccounts();
        break;
      case 'account':
        if (typeof action.id === 'number') {
          this.activeTab = 'accounts';
          this.selectedAccountItemId = `account:${action.id}`;
        }
        break;
      case 'invitation':
        if (typeof action.id === 'string') {
          this.activeTab = 'accounts';
          this.selectedAccountItemId = `invitation:${action.id}`;
        }
        break;
      case 'plans':
        this.openPlans();
        break;
      case 'savedPlan':
        if (typeof action.id === 'number') this.openSavedPlan(action.id);
        break;
      case 'holidays':
        this.openHolidays(typeof action.id === 'string' ? action.id : null);
        break;
      case 'categories':
        this.openCategories(typeof action.id === 'number' ? action.id : null);
        break;
      case 'task':
        this.openTask(typeof action.id === 'number' ? action.id : null, action.categoryId ?? null);
        break;
      case 'familyTasks':
        this.openFamilyTasks();
        break;
      case 'familyTask':
        if (typeof action.id === 'number') this.openFamilyTask(action.id);
        break;
      case 'familyTaskList':
        if (typeof action.id === 'number') this.openFamilyTaskList(action.id);
        break;
      case 'newFamilyTask':
        if (typeof action.id === 'number') this.openNewFamilyTask(action.id);
        break;
      case 'newFamilySubtask':
        if (typeof action.id === 'number') this.openNewFamilySubtask(action.id);
        break;
      case 'weather':
        this.openWeatherConfig();
        break;
      case 'weatherLocation':
        if (typeof action.id === 'number') {
          this.openWeatherLocation(action.id);
          this.mainComponent?.selectWeatherLocation(action.id);
        }
        break;
      case 'database':
        this.openDatabase();
        break;
      case 'backup':
        if (typeof action.id === 'string') this.openDatabase(action.id);
        break;
      case 'statistics':
        this.openStatistics();
        break;
      case 'refreshPlans':
        this.refreshSavedPlans();
        break;
      case 'refreshHolidays':
        this.refreshSavedHolidays();
        break;
      case 'refreshTasks':
        this.refreshSavedTasks();
        break;
      case 'refreshFamilyTasks':
        this.refreshFamilyTasks();
        break;
      case 'refreshWeather':
        this.refreshWeatherLocations();
        break;
      case 'refreshBackups':
        this.refreshDatabaseBackups();
        break;
    }
  }

  refreshAiAgents(): void {
    if (this.aiAgentsLoading) return;
    this.aiAgentsLoading = true;
    this.aiAgentsError = '';
    this.subscriptions.add(this.apiService.getAiAgents().subscribe({
      next: (agents) => {
        this.aiAgents = agents;
        this.aiAgentsLoading = false;
        if (this.selectedAiAgentId !== null && !agents.some((agent) => agent.id === this.selectedAiAgentId)) {
          this.selectedAiAgentId = null;
        }
      },
      error: () => {
        this.aiAgentsLoading = false;
        this.aiAgentsError = 'Agenten konnten nicht geladen werden.';
      },
    }));
  }

  openPlans(): void {
    this.planSetupViewActive = false;
    this.editorActions = null;
    const shouldLoad = !this.expandedSections.plans;
    this.expandedSections.plans = true;
    this.activeTab = 'plans';
    this.selectedPlanId = null;
    if (shouldLoad) this.refreshSavedPlans();
    this.loadPlanEditorDependencies();
    this.mainComponent?.resetPlanForm();
  }

  openSavedPlan(planId: number): void {
    this.planSetupViewActive = false;
    this.editorActions = null;
    this.expandedSections.plans = true;
    this.activeTab = 'plans';
    this.selectedPlanId = planId;
    this.loadPlanEditorDependencies();
    if (this.openPlanTimer !== null) clearTimeout(this.openPlanTimer);
    this.openPlanTimer = setTimeout(() => {
      this.openPlanTimer = null;
      if (this.activeTab === 'plans' && this.selectedPlanId === planId) {
        this.mainComponent?.openPlan(planId);
      }
    }, 50);
  }

  private loadPlanEditorDependencies(): void {
    if (this.calendarCategories.length === 0) this.calendarService.loadCategories();
    if (!this.tasksLoading) this.refreshSavedTasks();
  }

  refreshSavedPlans(): void {
    this.calendarService.loadSavedPlans();
  }

  onPlansChanged(plans: PlanDefinition[]): void {
    this.savedPlans = plans;
    this.calendarService.setSavedPlans(plans);
    if (this.selectedPlanId !== null && !plans.some((plan) => plan.id === this.selectedPlanId)) {
      this.selectedPlanId = null;
    }
  }

  openHolidays(stateCode: string | null = null): void {
    this.editorActions = null;
    const shouldLoad = !this.expandedSections.holidays;
    this.expandedSections.holidays = true;
    this.activeTab = 'holidays';
    this.selectedHolidayState = stateCode;
    if (stateCode === null && shouldLoad) this.refreshSavedHolidays();
  }

  openCategories(categoryId: number | null = null): void {
    this.editorActions = null;
    const shouldLoad = !this.expandedSections.categories;
    this.activeTab = 'categories';
    this.selectedCategoryId = categoryId;
    this.selectedTaskId = null;
    this.selectedTaskCategoryId = null;
    this.expandedSections.categories = true;
    if (categoryId === null && shouldLoad) {
      this.calendarService.loadCategories();
      this.refreshSavedTasks();
    }
  }

  openTask(taskId: number | null, categoryId: number | null = null): void {
    this.editorActions = null;
    this.activeTab = 'tasks';
    this.selectedTaskId = taskId;
    this.selectedTaskCategoryId = categoryId;
    this.expandedSections.categories = true;
  }

  public selectedTaskCategoryId: number | null = null;

  openFamilyTasks(): void {
    this.editorActions = null;
    this.activeTab = 'familyTasks';
    this.selectedFamilyTaskId = null;
    this.selectedFamilyTaskMemberId = null;
    this.selectedFamilyTaskParentId = null;
    this.selectedFamilyTaskListMemberId = null;
    this.refreshFamilyTasks();
  }

  openFamilyTaskList(memberId: number): void {
    this.editorActions = null;
    this.activeTab = 'familyTasks';
    this.selectedFamilyTaskId = null;
    this.selectedFamilyTaskMemberId = memberId;
    this.selectedFamilyTaskParentId = null;
    this.selectedFamilyTaskListMemberId = memberId;
  }

  closeFamilyTaskList(): void {
    this.editorActions = null;
    this.selectedFamilyTaskListMemberId = null;
    this.selectedFamilyTaskId = null;
    this.selectedFamilyTaskMemberId = null;
    this.selectedFamilyTaskParentId = null;
  }

  openFamilyTask(taskId: number): void {
    const task = this.familyTasks.find((item) => item.id === taskId);
    if (!task) return;
    this.editorActions = null;
    this.activeTab = 'familyTasks';
    this.selectedFamilyTaskId = task.id;
    this.selectedFamilyTaskMemberId = task.member_id;
    this.selectedFamilyTaskParentId = task.parent_id;
    this.selectedFamilyTaskListMemberId = null;
  }

  openNewFamilyTask(memberId: number): void {
    if (
      this.activeTab === 'familyTasks'
      && this.selectedFamilyTaskListMemberId === null
      && this.selectedFamilyTaskId === null
      && this.selectedFamilyTaskMemberId === memberId
      && this.selectedFamilyTaskParentId === null
    ) return;
    this.editorActions = null;
    this.activeTab = 'familyTasks';
    this.selectedFamilyTaskId = null;
    this.selectedFamilyTaskMemberId = memberId;
    this.selectedFamilyTaskParentId = null;
    this.selectedFamilyTaskListMemberId = null;
  }

  openNewFamilySubtask(parentId: number): void {
    const parent = this.familyTasks.find((task) => task.id === parentId);
    if (!parent) return;
    if (
      this.activeTab === 'familyTasks'
      && this.selectedFamilyTaskListMemberId === null
      && this.selectedFamilyTaskId === null
      && this.selectedFamilyTaskMemberId === parent.member_id
      && this.selectedFamilyTaskParentId === parentId
    ) return;
    this.editorActions = null;
    this.activeTab = 'familyTasks';
    this.selectedFamilyTaskId = null;
    this.selectedFamilyTaskMemberId = parent.member_id;
    this.selectedFamilyTaskParentId = parent.id;
    this.selectedFamilyTaskListMemberId = null;
  }

  onFamilyTaskIdChange(taskId: number | null): void {
    this.selectedFamilyTaskId = taskId;
    if (taskId === null) {
      this.selectedFamilyTaskParentId = null;
      return;
    }
    const task = this.familyTasks.find((item) => item.id === taskId);
    if (!task) return;
    this.selectedFamilyTaskMemberId = task.member_id;
    this.selectedFamilyTaskParentId = task.parent_id;
  }

  refreshFamilyTasks(): void {
    this.familyTasksLoading = true;
    this.familyTasksLoadError = '';
    this.subscriptions.add(
      this.calendarService.reloadFamilyTasks().subscribe({
        next: (tasks) => {
          this.familyTasks = tasks;
          this.familyTasksLoading = false;
          this.familyTasksLoadError = '';
          if (
            this.selectedFamilyTaskId !== null &&
            !tasks.some((task) => task.id === this.selectedFamilyTaskId)
          ) {
            this.selectedFamilyTaskId = null;
            this.selectedFamilyTaskParentId = null;
          }
        },
        error: (error: unknown) => {
          console.error('Familienaufgaben konnten nicht geladen werden:', error);
          this.familyTasksLoading = false;
          this.familyTasksLoadError = 'Aufgaben konnten nicht geladen werden.';
        },
      }),
    );
  }

  onFamilyTasksChanged(tasks: FamilyTask[]): void {
    this.familyTasks = tasks;
    this.calendarService.setFamilyTasks(tasks);
    this.refreshFamilyTasks();
  }

  refreshSavedTasks(): void {
    this.tasksLoading = true;
    this.tasksLoadError = '';
    this.apiService.getTasks().subscribe({
      next: (tasks) => {
        this.tasks = tasks;
        this.tasksLoading = false;
        this.tasksLoadError = '';
        if (
          this.selectedTaskId !== null &&
          !tasks.some((task) => task.id === this.selectedTaskId)
        ) {
          this.selectedTaskId = null;
        }
      },
      error: (error: unknown) => {
        console.error('Tasks im Navigationstree konnten nicht geladen werden:', error);
        this.tasksLoading = false;
        this.tasksLoadError = 'Tasks konnten nicht geladen werden.';
      },
    });
  }

  onTasksChanged(tasks: TaskDefinition[]): void {
    this.tasks = tasks;
    this.tasksLoading = false;
    this.tasksLoadError = '';
    if (this.selectedTaskId !== null && !tasks.some((task) => task.id === this.selectedTaskId)) {
      this.selectedTaskId = null;
    }
  }

  refreshSavedHolidays(): void {
    this.calendarService.loadSavedHolidayData();
  }

  openDatabase(backupId: string | null = null): void {
    if (!this.isAdmin) return;
    this.editorActions = null;
    const shouldLoad = !this.expandedSections.database;
    this.activeTab = 'database';
    this.selectedDatabaseBackupId = backupId;
    this.expandedSections.database = true;
    if (backupId === null && shouldLoad) {
      this.apiService.getDatabaseTables().subscribe({
        next: (tables) => (this.dbTables = tables),
        error: (error: unknown) =>
          console.error('Datenbanktabellen konnten nicht geladen werden:', error),
      });
      this.refreshDatabaseBackups();
    }
  }

  openWeatherConfig(): void {
    if (!this.isAdmin) return;
    if (this.activeTab !== 'system') this.editorActions = null;
    const shouldLoad = !this.expandedSections.system;
    this.activeTab = 'system';
    this.expandedSections.system = true;
    this.selectedWeatherLocationId = null;
    if (shouldLoad) this.refreshWeatherLocations();
  }

  openWeatherLocation(locationId: number): void {
    if (!this.isAdmin) return;
    if (this.activeTab !== 'system') this.editorActions = null;
    this.expandedSections.system = true;
    this.activeTab = 'system';
    this.selectedWeatherLocationId = locationId;
  }

  refreshWeatherLocations(): void {
    this.weatherLocationsLoading = true;
    this.weatherLocationsError = '';
    this.apiService.getWeatherLocations().subscribe({
      next: (locations) => {
        this.weatherLocations = locations;
        this.weatherLocationsLoading = false;
        this.weatherLocationsError = '';
      },
      error: (error: unknown) => {
        console.error('Wetterstandorte im Navigationstree konnten nicht geladen werden:', error);
        this.weatherLocationsLoading = false;
        this.weatherLocationsError = 'Wetterstandorte konnten nicht geladen werden.';
      },
    });
  }

  onWeatherLocationsChanged(locations: WeatherLocation[]): void {
    this.weatherLocations = locations;
    this.weatherLocationsLoading = false;
    this.weatherLocationsError = '';
    if (
      this.selectedWeatherLocationId !== null &&
      !locations.some((location) => location.id === this.selectedWeatherLocationId)
    ) {
      this.selectedWeatherLocationId = locations[0]?.id ?? null;
    }
  }

  onWeatherLocationSelected(locationId: number | null): void {
    this.selectedWeatherLocationId = locationId;
  }

  onEditorActionsChanged(actions: AdminEditorActions | null): void {
    this.editorActions = actions;
    this.calendarService.setFamilyDataRefreshPaused(Boolean(actions?.dirty || actions?.busy));
  }

  saveEditorChanges(): void {
    if (
      !this.editorActions ||
      (!this.editorActions.dirty && !this.editorActions.showSave) ||
      this.editorActions.busy
    )
      return;
    this.editorMessage = '';
    this.editorActions.save();
  }

  cancelEditorChanges(): void {
    if (!this.editorActions?.dirty || this.editorActions.busy) return;
    this.editorMessage = '';
    this.editorActions.cancel();
  }

  deleteEditorItem(): void {
    if (!this.editorActions?.canDelete || this.editorActions.busy) return;
    this.editorActions.delete?.();
  }

  refreshDatabaseBackups(): void {
    this.databaseBackupsLoading = true;
    this.databaseBackupsError = '';
    this.apiService.getDatabaseBackups().subscribe({
      next: (result) => this.onDatabaseBackupsChanged(result),
      error: (error: unknown) => {
        console.error('Datenbankbackups im Navigationstree konnten nicht geladen werden:', error);
        this.databaseBackupsLoading = false;
        this.databaseBackupsError = 'Backups konnten nicht geladen werden.';
      },
    });
  }

  onDatabaseBackupsChanged(result: DatabaseBackupList): void {
    this.databaseBackups = result.backups;
    this.databaseBackupErrors = result.errors;
    this.databaseBackupsLoading = false;
    this.databaseBackupsError = '';
  }

  onHolidayStateAdded(data: HolidayStateData): void {
    this.expandedSections.holidays = true;
    this.savedHolidayStates = [...new Set([...this.savedHolidayStates, data.state_code])].sort();
    this.savedHolidays = [
      ...this.savedHolidays.filter((holiday) => holiday.state_code !== data.state_code),
      ...data.holidays,
    ];
    this.selectedHolidayState = data.state_code;
    this.calendarService.setSavedHolidayData({
      states: this.savedHolidayStates,
      holidays: this.savedHolidays,
    });
  }

  onSavedHolidayDataChanged(data: { states: string[]; holidays: Holiday[] }): void {
    this.savedHolidayStates = data.states;
    this.savedHolidays = data.holidays;
    this.calendarService.setSavedHolidayData(data);
    if (this.selectedHolidayState && !data.states.includes(this.selectedHolidayState)) {
      this.selectedHolidayState = null;
    }
  }

  selectMembers(): void {
    this.editorActions = null;
    this.activeTab = 'users';
    this.selectedMemberId = null;
    this.selectedSharedMember = null;
  }

  selectAccounts(): void {
    if (!this.isAdmin) return;
    this.editorActions = null;
    this.selectedAccountItemId = null;
    this.activeTab = 'accounts';
  }

  openStatistics(): void {
    if (!this.isPlatformAdmin) return;
    this.editorActions = null;
    this.activeTab = 'statistics';
  }

  selectMember(userId: number): void {
    this.editorActions = null;
    this.activeTab = 'users';
    this.selectedMemberId = userId;
    this.selectedSharedMember = null;
  }

  selectSharedMember(member: SharedMemberSelection | null): void {
    if (!member || (this.selectedSharedMember?.connectionId === member.connectionId &&
      this.selectedSharedMember.id === member.id)) {
      this.selectedSharedMember = member;
      return;
    }
    const select = () => {
      this.editorActions = null;
      this.selectedMemberId = null;
      this.selectedSharedMember = member;
    };
    if (this.editorActions?.dirty && !this.editorActions.busy) {
      this.toastService.beginWarning('Ungespeicherte Änderungen', 5000, () => {
        this.editorActions?.cancel();
        select();
      }, () => {});
    } else {
      select();
    }
  }
}
