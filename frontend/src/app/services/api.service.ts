import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, map } from 'rxjs';
import { User, TimeBlock, Reward, Category } from './calendar.service';

export interface AiAgent {
  id: number;
  name: string;
  system_prompt: string;
  fixed?: boolean;
}

export type AiAgentPayload = Pick<AiAgent, 'name' | 'system_prompt'>;

export interface PlanHour {
  start_time: string;
  end_time: string;
}

export interface PlanDefinition {
  id: number;
  name: string;
  days: string[];
  hours_count: number;
  hours: PlanHour[];
  uniform_time: boolean;
  uniform_count: boolean;
  uniform_activities?: boolean;
  uniform_task_id?: number | null;
  activity_subjects?: Record<string, number[]>;
  day_hours: Record<string, PlanHour[]>;
  exclude_school_holidays: boolean;
  exclude_public_holidays: boolean;
}

export interface PlanSubject {
  day_of_week: string;
  period: number;
  event_type_id: number;
  visible: boolean;
}

export interface PersonEventType {
  id: number;
  user_id: number;
  name: string;
  color: string;
  category_id?: number | null;
}

export interface TaskDefinition {
  id: number;
  title: string;
  color: string;
  category_id: number;
  category_label: string;
  member_ids: number[];
}

export type TaskPayload = Pick<TaskDefinition, 'title' | 'color' | 'category_id' | 'member_ids'>;

export interface FamilyTask {
  id: number;
  title: string;
  member_id: number;
  due_date: string;
  parent_id: number | null;
  points: number;
  completed: boolean;
  points_awarded: boolean;
  comments?: FamilyTaskComment[];
  series_id?: number | null;
  repeat_weekdays?: string[];
  series_start_date?: string;
  series_end_date?: string | null;
}

export interface FamilyTaskSeriesPayload {
  title: string;
  member_id: number;
  start_date: string;
  repeat_weekdays: string[];
  end_date: string | null;
  points: number;
  existing_task_id?: number;
}

export interface FamilyTaskSeriesResult {
  series_id: number;
  tasks: FamilyTask[];
}

export interface FamilyTaskComment {
  id: number;
  text: string;
  createdAt: string;
  updatedAt?: string;
  author?: string;
  can_edit: boolean;
}

export type FamilyTaskPayload = Pick<
  FamilyTask,
  'title' | 'member_id' | 'due_date' | 'parent_id' | 'points'
>;

export interface FamilyTaskCompletionResult {
  tasks: FamilyTask[];
  member_id: number;
  current_points: number;
}

export interface PlanConflict {
  id: number;
  title: string;
  day_of_week: string;
  start_time: string;
  end_time: string;
  type: string;
}

export interface PlanConflictResolution {
  block_id: number;
  action: 'delete' | 'move';
  day_of_week?: string;
  start_time?: string;
  end_time?: string;
}

export interface PlanAssignmentEvent extends Omit<PlanSubject, 'event_type_id'> {
  id: number;
  event_type_id: number | null;
  title: string;
  color: string;
  start_time: string;
  end_time: string;
}

export interface PlanAssignment {
  id: number;
  user_id: number;
  plan_id: number;
  title: string;
  events: PlanAssignmentEvent[];
}

export interface ApplyPlanResult {
  status: string;
  created_blocks: number;
  assigned_plan_id: number;
  assignment_id: number;
}

export interface UpdateUserProfileResult {
  user: User;
  blocks_changed: boolean;
}

export interface WeatherLocation {
  id: number;
  weather_city: string;
  weather_plz: string;
  weather_latitude: number | null;
  weather_longitude: number | null;
  location_error?: string | null;
}

export interface ProfileWeatherData {
  locations: WeatherLocation[];
  selected_location_id: number | null;
  weather_city: string;
  weather_plz: string;
  weather_latitude: number | null;
  weather_longitude: number | null;
  live_temp: string;
  live_rain: string;
  high_temp: string;
  low_temp: string;
}

export interface ShoppingListItem {
  id: number;
  name: string;
  quantity: number;
  unit: string;
  checked: boolean;
  created_at: string;
}

export interface Holiday {
  state_code: string;
  year: number;
  holiday_type: 'school' | 'public';
  name: string;
  start_date: string;
  end_date: string;
}

export interface HolidayStateData {
  state_code: string;
  years: number[];
  holidays: Holiday[];
}

export interface SavedHolidayData {
  states: string[];
  holidays: Holiday[];
}

export interface DatabaseBackup {
  id: string;
  created_at: string;
  size_bytes: number;
}

export interface DatabaseBackupList {
  backups: DatabaseBackup[];
  errors: Array<{ file: string; error: string }>;
}

export interface DatabaseTableData {
  columns: string[];
  rows: Array<Record<string, unknown>>;
  primary_key: string[];
  rowid_column: string | null;
}

export interface SystemTableData {
  columns: string[];
  rows: Array<Record<string, unknown>>;
  total_rows: number;
  truncated: boolean;
}

export interface DatabaseRestoreResult {
  restored_backup_id: string;
  recovery_backup_id: string;
  profile_links_restored: number;
  accounts_unlinked: number;
}

export interface HeaderPreferences {
  show_users: boolean;
  show_view_mode: boolean;
  show_weather: boolean;
}

export interface CalendarVisibility {
  hidden_profile_ids: number[];
}

export interface PlatformStatistics {
  calendar_count: number;
  calendars_created_last_30_days: number;
  account_count: number;
  accounts: Array<{ id: number; name: string; email: string; is_platform_admin: boolean }>;
  active_account_count: number;
  verified_account_count: number;
  accounts_created_last_30_days: number;
  profile_count: number;
  time_block_count: number;
  task_count: number;
}

export interface ErrorReportPayload {
  description: string;
  diagnostics: Record<string, string | number>;
  screenshot: string | null;
}

export const GERMAN_STATES = [
  { code: 'BW', name: 'Baden-Württemberg' },
  { code: 'BY', name: 'Bayern' },
  { code: 'BE', name: 'Berlin' },
  { code: 'BB', name: 'Brandenburg' },
  { code: 'HB', name: 'Bremen' },
  { code: 'HH', name: 'Hamburg' },
  { code: 'HE', name: 'Hessen' },
  { code: 'MV', name: 'Mecklenburg-Vorpommern' },
  { code: 'NI', name: 'Niedersachsen' },
  { code: 'NW', name: 'Nordrhein-Westfalen' },
  { code: 'RP', name: 'Rheinland-Pfalz' },
  { code: 'SL', name: 'Saarland' },
  { code: 'SN', name: 'Sachsen' },
  { code: 'ST', name: 'Sachsen-Anhalt' },
  { code: 'SH', name: 'Schleswig-Holstein' },
  { code: 'TH', name: 'Thüringen' },
] as const;

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly apiBase = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api`
    : '/api';
  constructor(private http: HttpClient) {}

  getAiAgents(): Observable<AiAgent[]> { return this.http.get<AiAgent[]>(`${this.apiBase}/ai-agents`); }
  createAiAgent(payload: AiAgentPayload): Observable<AiAgent> {
    return this.http.post<AiAgent>(`${this.apiBase}/ai-agents`, payload);
  }
  updateAiAgent(id: number, payload: AiAgentPayload): Observable<AiAgent> {
    return this.http.put<AiAgent>(`${this.apiBase}/ai-agents/${id}`, payload);
  }
  deleteAiAgent(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/ai-agents/${id}`);
  }

  getFamilyDataRevision(): Observable<number> {
    return this.http.get<{ revision: number }>(`${this.apiBase}/sync/version`).pipe(
      map((response) => response.revision),
    );
  }

  getUsers(): Observable<User[]> { return this.http.get<User[]>(this.apiBase + '/users'); }
  getFamily(): Observable<{ id: string; name: string }> {
    return this.http.get<{ id: string; name: string }>(`${this.apiBase}/auth/family`);
  }
  getPlatformStatistics(): Observable<PlatformStatistics> {
    return this.http.get<PlatformStatistics>(`${this.apiBase}/platform/statistics`);
  }
  deletePlatformAccount(accountId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/platform/accounts/${accountId}`);
  }
  addUser(name: string, role: string, color: string): Observable<any> { return this.http.post(this.apiBase + '/users', { name, role, color_code: color }); }
  updateUser(id: number, name: string, role: string, color: string): Observable<any> { return this.http.put(this.apiBase + '/users/' + id, { name, role, color_code: color }); }
  updateUserProfile(id: number, profile: Pick<User, 'name' | 'role' | 'color_code' | 'current_points' | 'status_school' | 'status_sport' | 'state_code'> & Partial<Pick<User, 'is_active'>>): Observable<UpdateUserProfileResult> {
    return this.http.put<UpdateUserProfileResult>(`${this.apiBase}/users/${id}/profile`, profile);
  }
  applyPlan(userId: number, planId: number, title: string, subjects: PlanSubject[], resolutions: PlanConflictResolution[] = []): Observable<ApplyPlanResult> {
    return this.http.post<ApplyPlanResult>(`${this.apiBase}/users/${userId}/apply-plan`, {
      plan_id: planId,
      title,
      subjects,
      resolutions,
    });
  }
  getUserPlanAssignment(userId: number, planId?: number): Observable<PlanAssignment | null> {
    const query = planId === undefined ? '' : `?plan_id=${planId}`;
    return this.http.get<PlanAssignment | null>(`${this.apiBase}/users/${userId}/plan-assignment${query}`);
  }
  getUserPlanAssignments(userId: number): Observable<PlanAssignment[]> {
    return this.http.get<PlanAssignment[]>(`${this.apiBase}/users/${userId}/plan-assignments`);
  }
  deleteUserPlanAssignment(userId: number, assignmentId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/users/${userId}/plan-assignments/${assignmentId}`);
  }
  deleteUser(id: number): Observable<any> { return this.http.delete(this.apiBase + '/users/' + id); }
  saveUserOrder(ids: number[]): Observable<any> { return this.http.put(this.apiBase + '/users/reorder', { user_ids: ids }); }
  updateSchoolStatus(id: number, status: string): Observable<any> { return this.http.put(this.apiBase + '/users/' + id + '/status-school', { status }); }
  updateSportStatus(id: number, status: string): Observable<any> { return this.http.put(this.apiBase + '/users/' + id + '/status-sport', { status }); }
  passTuev(id: number): Observable<{ current_points: number }> { return this.http.post<{ current_points: number }>(this.apiBase + '/users/' + id + '/tuev-passed', {}); }

  getCategories(): Observable<Category[]> { return this.http.get<Category[]>(this.apiBase + '/blocks/categories'); }
  createCategory(category: { value: string; label: string; color: string; default_short: string }): Observable<Category> {
    return this.http.post<Category>(`${this.apiBase}/blocks/categories`, category);
  }
  updateCategory(id: number, label: string, color: string, short: string): Observable<any> { return this.http.put(`${this.apiBase}/blocks/categories/${id}`, { label, color, default_short: short }); }
  deleteCategory(id: number): Observable<void> { return this.http.delete<void>(`${this.apiBase}/blocks/categories/${id}`); }
  getTasks(): Observable<TaskDefinition[]> { return this.http.get<TaskDefinition[]>(`${this.apiBase}/tasks`); }
  createTask(task: TaskPayload): Observable<TaskDefinition> {
    return this.http.post<TaskDefinition>(`${this.apiBase}/tasks`, task);
  }
  updateTask(id: number, task: TaskPayload): Observable<TaskDefinition> {
    return this.http.put<TaskDefinition>(`${this.apiBase}/tasks/${id}`, task);
  }
  deleteTask(id: number): Observable<void> { return this.http.delete<void>(`${this.apiBase}/tasks/${id}`); }
  getFamilyTasks(through?: string): Observable<FamilyTask[]> {
    return this.http.get<FamilyTask[]>(`${this.apiBase}/family-tasks`, {
      params: through ? { through } : {},
    });
  }
  createFamilyTask(task: FamilyTaskPayload): Observable<FamilyTask> {
    return this.http.post<FamilyTask>(`${this.apiBase}/family-tasks`, task);
  }
  updateFamilyTask(id: number, task: FamilyTaskPayload): Observable<FamilyTask> {
    return this.http.put<FamilyTask>(`${this.apiBase}/family-tasks/${id}`, task);
  }
  deleteFamilyTask(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/family-tasks/${id}`);
  }
  createFamilyTaskSeries(payload: FamilyTaskSeriesPayload): Observable<FamilyTaskSeriesResult> {
    return this.http.post<FamilyTaskSeriesResult>(
      `${this.apiBase}/family-tasks/recurrences`,
      payload,
    );
  }
  updateFamilyTaskSeries(
    seriesId: number,
    payload: FamilyTaskSeriesPayload,
  ): Observable<FamilyTaskSeriesResult> {
    return this.http.put<FamilyTaskSeriesResult>(
      `${this.apiBase}/family-tasks/recurrences/${seriesId}`,
      payload,
    );
  }
  deleteFamilyTaskSeries(seriesId: number): Observable<FamilyTask[]> {
    return this.http.delete<FamilyTask[]>(
      `${this.apiBase}/family-tasks/recurrences/${seriesId}`,
    );
  }
  createFamilyTaskComment(taskId: number, text: string): Observable<FamilyTaskComment> {
    return this.http.post<FamilyTaskComment>(
      `${this.apiBase}/family-tasks/${taskId}/comments`,
      { text },
    );
  }
  updateFamilyTaskComment(
    taskId: number,
    commentId: number,
    text: string,
  ): Observable<FamilyTaskComment> {
    return this.http.put<FamilyTaskComment>(
      `${this.apiBase}/family-tasks/${taskId}/comments/${commentId}`,
      { text },
    );
  }
  deleteFamilyTaskComment(taskId: number, commentId: number): Observable<void> {
    return this.http.delete<void>(
      `${this.apiBase}/family-tasks/${taskId}/comments/${commentId}`,
    );
  }
  updateFamilyTaskCompletion(id: number, completed: boolean): Observable<FamilyTaskCompletionResult> {
    return this.http.put<FamilyTaskCompletionResult>(
      `${this.apiBase}/family-tasks/${id}/completion`,
      { completed },
    );
  }
  getAllBlocks(): Observable<TimeBlock[]> { return this.http.get<TimeBlock[]>(this.apiBase + '/blocks/all'); }
  addTimeBlock(block: any): Observable<any> { return this.http.post(this.apiBase + '/blocks', block); }
  deleteTimeBlock(id: number): Observable<any> { return this.http.delete(this.apiBase + '/blocks/' + id); }
  moveTimeBlock(id: number, payload: any): Observable<any> { return this.http.put(`${this.apiBase}/blocks/${id}/move`, payload); }
  setPlanEventVisibility(id: number, visible: boolean): Observable<{ id: number; is_visible: boolean }> {
    return this.http.put<{ id: number; is_visible: boolean }>(`${this.apiBase}/blocks/${id}/visibility`, { visible });
  }
  updateUserBlockOwner(id: number, uid: number): Observable<any> { return this.http.put(`${this.apiBase}/blocks/${id}/owner`, { user_id: uid }); }

  // NEU: Datenbank-Katalog-Abfragen
  getDatabaseTables(): Observable<string[]> { return this.http.get<string[]>(`${this.apiBase}/blocks/db/tables`); }
  getTableData(tableName: string): Observable<DatabaseTableData> {
    return this.http.get<DatabaseTableData>(`${this.apiBase}/blocks/db/tables/${encodeURIComponent(tableName)}`);
  }
  getSystemTables(): Observable<string[]> {
    return this.http.get<string[]>(`${this.apiBase}/auth/system-tables`);
  }
  getSystemTableData(tableName: string): Observable<SystemTableData> {
    return this.http.get<SystemTableData>(
      `${this.apiBase}/auth/system-tables/${encodeURIComponent(tableName)}`,
    );
  }
  updateTableRow(
    tableName: string,
    rowKey: Record<string, unknown>,
    values: Record<string, unknown>,
  ): Observable<void> {
    return this.http.put<void>(
      `${this.apiBase}/blocks/db/tables/${encodeURIComponent(tableName)}/rows`,
      { row_key: rowKey, values },
    );
  }
  deleteTableRow(tableName: string, rowKey: Record<string, unknown>): Observable<void> {
    return this.http.request<void>(
      'DELETE',
      `${this.apiBase}/blocks/db/tables/${encodeURIComponent(tableName)}/rows`,
      { body: { row_key: rowKey } },
    );
  }
  getDatabaseBackups(): Observable<DatabaseBackupList> {
    return this.http.get<DatabaseBackupList>(`${this.apiBase}/backups`);
  }
  createDatabaseBackup(): Observable<DatabaseBackup> {
    return this.http.post<DatabaseBackup>(`${this.apiBase}/backups`, {});
  }
  downloadDatabaseBackup(backupId: string): Observable<Blob> {
    return this.http.get(`${this.apiBase}/backups/${encodeURIComponent(backupId)}/download`, {
      responseType: 'blob',
    });
  }
  deleteDatabaseBackup(backupId: string): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/backups/${encodeURIComponent(backupId)}`);
  }
  submitErrorReport(report: ErrorReportPayload): Observable<{ id: number; status: string }> {
    return this.http.post<{ id: number; status: string }>(`${this.apiBase}/error-reports`, report);
  }
  restoreDatabaseBackup(backupId: string): Observable<DatabaseRestoreResult> {
    return this.http.post<DatabaseRestoreResult>(
      `${this.apiBase}/backups/${encodeURIComponent(backupId)}/restore`,
      {},
    );
  }
  restoreDatabaseBackupFile(payload: unknown): Observable<DatabaseRestoreResult> {
    return this.http.post<DatabaseRestoreResult>(
      `${this.apiBase}/backups/restore-file`,
      payload,
    );
  }

  getPlans(): Observable<PlanDefinition[]> { return this.http.get<PlanDefinition[]>(`${this.apiBase}/plans`); }
  createPlan(plan: Omit<PlanDefinition, 'id'>): Observable<PlanDefinition> { return this.http.post<PlanDefinition>(`${this.apiBase}/plans`, plan); }
  updatePlan(id: number, plan: Omit<PlanDefinition, 'id'>): Observable<PlanDefinition> { return this.http.put<PlanDefinition>(`${this.apiBase}/plans/${id}`, plan); }
  deletePlan(id: number): Observable<void> { return this.http.delete<void>(`${this.apiBase}/plans/${id}`); }
  getHolidayStates(): Observable<string[]> {
    return this.http.get<string[]>(`${this.apiBase}/holidays/states`);
  }
  getSavedHolidayData(): Observable<SavedHolidayData> {
    return this.http.get<SavedHolidayData>(`${this.apiBase}/holidays/states/data`);
  }
  addHolidayState(stateCode: string): Observable<HolidayStateData> {
    return this.http.post<HolidayStateData>(`${this.apiBase}/holidays/states`, {
      state_code: stateCode,
    });
  }
  deleteHolidayState(stateCode: string): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/holidays/states/${encodeURIComponent(stateCode)}`);
  }
  getHolidays(stateCode: string): Observable<Holiday[]> {
    return this.http.get<Holiday[]>(
      `${this.apiBase}/holidays/states/${encodeURIComponent(stateCode)}/holidays`,
    );
  }
  getPersonEventTypes(userId: number): Observable<PersonEventType[]> {
    return this.http.get<PersonEventType[]>(`${this.apiBase}/users/${userId}/event-types`);
  }
  createPersonEventType(userId: number, name: string, color: string): Observable<PersonEventType> {
    return this.http.post<PersonEventType>(`${this.apiBase}/users/${userId}/event-types`, { name, color });
  }
  updatePersonEventType(userId: number, eventTypeId: number, name: string, color: string): Observable<PersonEventType> {
    return this.http.put<PersonEventType>(`${this.apiBase}/users/${userId}/event-types/${eventTypeId}`, { name, color });
  }
  deletePersonEventType(userId: number, eventTypeId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/users/${userId}/event-types/${eventTypeId}`);
  }

  getRewards(): Observable<Reward[]> { return this.http.get<Reward[]>(this.apiBase + '/rewards'); }
  addReward(t: string, p: number, type: string): Observable<any> { return this.http.post(this.apiBase + '/rewards', { title: t, point_cost: p, type }); }
  updateReward(id: number, t: string, p: number, type: string): Observable<any> { return this.http.put(this.apiBase + '/rewards/' + id, { title: t, point_cost: p, type }); }
  deleteReward(id: number): Observable<any> { return this.http.delete(this.apiBase + '/rewards/' + id); }
  claimReward(uid: number, rid: number, commandId: string): Observable<{ remaining_points: number }> { return this.http.post<{ remaining_points: number }>(this.apiBase + '/rewards/claim', { user_id: uid, reward_id: rid, command_id: commandId }); }

  getHeaderPreferences(): Observable<HeaderPreferences> {
    return this.http.get<HeaderPreferences>(`${this.apiBase}/config/header-preferences`);
  }
  getCalendarVisibility(): Observable<CalendarVisibility> {
    return this.http.get<CalendarVisibility>(`${this.apiBase}/config/calendar-visibility`);
  }
  updateCalendarVisibility(hiddenProfileIds: number[]): Observable<CalendarVisibility> {
    return this.http.put<CalendarVisibility>(`${this.apiBase}/config/calendar-visibility`, {
      hidden_profile_ids: hiddenProfileIds,
    });
  }
  updateHeaderPreferences(preferences: HeaderPreferences): Observable<HeaderPreferences> {
    return this.http.put<HeaderPreferences>(`${this.apiBase}/config/header-preferences`, preferences);
  }
  getWeatherLocations(): Observable<WeatherLocation[]> {
    return this.http.get<WeatherLocation[]>(`${this.apiBase}/config/locations`);
  }
  createWeatherLocation(location: Pick<WeatherLocation, 'weather_plz'>): Observable<WeatherLocation> {
    return this.http.post<WeatherLocation>(`${this.apiBase}/config/locations`, location);
  }
  deleteWeatherLocation(locationId: number): Observable<{ status: string; message: string }> {
    return this.http.delete<{ status: string; message: string }>(
      `${this.apiBase}/config/locations/${locationId}`,
    );
  }
  getProfileWeather(): Observable<ProfileWeatherData> {
    return this.http.get<ProfileWeatherData>(`${this.apiBase}/config/profile-weather`);
  }
  updateProfileWeatherLocation(locationId: number): Observable<ProfileWeatherData> {
    return this.http.put<ProfileWeatherData>(`${this.apiBase}/config/profile-weather`, {
      location_id: locationId,
    });
  }
  getShoppingList(): Observable<ShoppingListItem[]> {
    return this.http.get<ShoppingListItem[]>(`${this.apiBase}/shopping-list`);
  }
  addShoppingListItem(item: Pick<ShoppingListItem, 'name' | 'quantity' | 'unit'>): Observable<ShoppingListItem> {
    return this.http.post<ShoppingListItem>(`${this.apiBase}/shopping-list`, item);
  }
  setShoppingListItemChecked(itemId: number, checked: boolean): Observable<ShoppingListItem> {
    return this.http.put<ShoppingListItem>(`${this.apiBase}/shopping-list/${itemId}/checked`, { checked });
  }
  saveShoppingList(ids: number[]): Observable<{ removed: number; items: ShoppingListItem[] }> {
    return this.http.post<{ removed: number; items: ShoppingListItem[] }>(`${this.apiBase}/shopping-list/save`, { ids });
  }
  deleteShoppingListItem(itemId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/shopping-list/${itemId}`);
  }
}
