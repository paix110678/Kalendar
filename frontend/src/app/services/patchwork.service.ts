import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable, Subject, catchError, forkJoin, map, merge, of, switchMap, timer } from 'rxjs';
import { AuthService } from './auth.service';

export interface PatchworkShare {
  id: number;
  outgoing: boolean;
  family_name: string;
  target_email: string | null;
  permission: 'read' | 'write';
  accepted: boolean;
  visible: boolean;
  approved: boolean;
  own_approval: boolean;
  profile_ids: number[];
  profile_names: string[];
}

export interface PatchworkCalendar {
  id: number;
  family_name: string;
  visible: boolean;
  permission: 'read' | 'write';
  profiles: Array<{ id: number; name: string; color_code: string; state_code: string | null; assigned_plan_id: number | null }>;
  blocks: Array<{
    id: number;
    user_id: number;
    title: string;
    day_of_week: string;
    start_time: string;
    end_time: string;
    is_locked: boolean;
    plan_assignment_id: number | null;
    person_event_type_id: number | null;
    type: string;
    color: string | null;
  }>;
  categories: Array<{ value: string; label: string; color: string }>;
  plans: Array<{ id: number; exclude_school_holidays: boolean; exclude_public_holidays: boolean }>;
  holidays: Array<{ state_code: string; holiday_type: 'school' | 'public'; start_date: string; end_date: string }>;
}

export interface PatchworkInvitation {
  id: number;
  email: string;
  permission: 'read' | 'write';
  expires_at: string;
  profile_ids: number[];
}

export interface SharedBlock {
  profile_id: number;
  title: string;
  day_of_week: string;
  start_time: string;
  end_time: string;
  type: string;
}

@Injectable({ providedIn: 'root' })
export class PatchworkService {
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/patchwork`
    : '/api/patchwork';

  private readonly refreshSubject = new Subject<void>();
  private readonly calendarsSubject = new BehaviorSubject<PatchworkCalendar[]>([]);
  readonly calendars$ = this.calendarsSubject.asObservable();

  constructor(private readonly http: HttpClient, auth: AuthService) {
    auth.state$.pipe(
      switchMap(({ account }) => {
        this.calendarsSubject.next([]);
        if (!account || !['admin', 'adult'].includes(account.role)) return of([] as PatchworkCalendar[]);
        return merge(timer(0, 10000), this.refreshSubject).pipe(
          switchMap(() => this.list().pipe(
            switchMap((shares) => {
              const incoming = shares.filter((share) => !share.outgoing && share.accepted && share.approved);
              return incoming.length
                ? forkJoin(incoming.map((share) => this.calendar(share.id).pipe(map((calendar) => ({ ...calendar, visible: share.visible })))))
                : of([]);
            }),
            catchError((error: unknown) => {
              console.error('Freigegebene Kalender konnten nicht geladen werden:', error);
              return of([] as PatchworkCalendar[]);
            }),
          )),
        );
      }),
    ).subscribe((calendars) => this.calendarsSubject.next(calendars));
  }

  refresh(): void {
    this.refreshSubject.next();
  }

  list(): Observable<PatchworkShare[]> {
    return this.http.get<PatchworkShare[]>(`${this.base}/shares`);
  }

  create(email: string, profileIds: number[], permission: 'read' | 'write'): Observable<{ id: number; pending_registration: boolean }> {
    return this.http.post<{ id: number; pending_registration: boolean }>(`${this.base}/shares`, {
      email, profile_ids: profileIds, permission,
    });
  }

  invitations(): Observable<PatchworkInvitation[]> {
    return this.http.get<PatchworkInvitation[]>(`${this.base}/invitations`);
  }

  revokeInvitation(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/invitations/${id}`);
  }

  approve(id: number): Observable<{ approved: boolean }> {
    return this.http.post<{ approved: boolean }>(`${this.base}/shares/${id}/approve`, {});
  }

  accept(id: number): Observable<{ accepted: boolean }> {
    return this.http.post<{ accepted: boolean }>(`${this.base}/shares/${id}/accept`, {});
  }

  revoke(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/shares/${id}`);
  }

  setVisibility(id: number, visible: boolean): Observable<{ visible: boolean }> {
    return this.http.put<{ visible: boolean }>(`${this.base}/shares/${id}/visibility`, { visible });
  }

  calendar(id: number): Observable<Omit<PatchworkCalendar, 'visible'>> {
    return this.http.get<Omit<PatchworkCalendar, 'visible'>>(`${this.base}/shares/${id}/calendar`);
  }

  createBlock(shareId: number, block: SharedBlock): Observable<{ id: number }> {
    return this.http.post<{ id: number }>(`${this.base}/shares/${shareId}/blocks`, block);
  }

  updateBlock(shareId: number, blockId: number, block: SharedBlock): Observable<{ id: number }> {
    return this.http.put<{ id: number }>(`${this.base}/shares/${shareId}/blocks/${blockId}`, block);
  }

  deleteBlock(shareId: number, blockId: number): Observable<void> {
    return this.http.delete<void>(`${this.base}/shares/${shareId}/blocks/${blockId}`);
  }
}
