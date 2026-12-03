import { HttpClient } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { BehaviorSubject, EMPTY, Observable, Subject, catchError, distinctUntilChanged, fromEvent, map, merge, of, startWith, switchMap, timer } from 'rxjs';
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
  active_profile_ids?: number[];
  profile_names_available?: boolean;
  individual?: boolean;
  mutual_names?: boolean;
  all_member_names?: boolean;
  can_view_invited_family?: boolean;
  reverse_of_share_id?: number;
}

export interface InvitedFamily {
  family_name: string;
  members: Array<{ id: number; name: string }>;
  reverse_share_id?: number;
}

export interface RequestableMember {
  id: number;
  name: string;
  status: 'none' | 'pending' | 'approved' | 'denied';
  visible?: boolean;
  color_code?: string;
}

export interface SharedMemberSelection extends RequestableMember {
  connectionId: number;
  shareId: number | null;
  outgoing: boolean;
}

export interface ProfileRequest {
  share_id: number;
  profile_id: number;
  profile_name: string;
  requester_name: string;
  status: 'pending' | 'approved' | 'denied';
}

export interface PatchworkCalendar {
  id: number;
  family_name: string;
  visible: boolean;
  permission: 'read' | 'write';
  profiles: Array<{ id: number; name: string; color_code: string; visible?: boolean; state_code: string | null; assigned_plan_id: number | null }>;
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
  individual?: boolean;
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
  readonly changes$ = this.refreshSubject.asObservable();
  private readonly calendarsSubject = new BehaviorSubject<PatchworkCalendar[]>([]);
  readonly calendars$ = this.calendarsSubject.asObservable();
  private readonly loadErrorSubject = new BehaviorSubject<string | null>(null);
  readonly loadError$ = this.loadErrorSubject.asObservable();

  constructor(private readonly http: HttpClient, auth: AuthService) {
    auth.state$.pipe(
      switchMap(({ account }) => {
        this.calendarsSubject.next([]);
        this.loadErrorSubject.next(null);
        if (!account || !['admin', 'adult'].includes(account.role)) return EMPTY;
        return fromEvent(document, 'visibilitychange').pipe(
          startWith(null),
          map(() => document.visibilityState === 'visible'),
          distinctUntilChanged(),
          switchMap((visible) => {
            if (!visible) {
              this.calendarsSubject.next([]);
              this.loadErrorSubject.next(null);
              return EMPTY;
            }
            return merge(timer(0, 10000), this.refreshSubject).pipe(
              switchMap(() => this.list().pipe(
                switchMap((shares) => {
                  const incoming = shares.filter((share) => !share.outgoing && share.accepted && share.approved);
                  const eligible = new Map(incoming.map((share) => [share.id, share]));
                  const order = new Map(incoming.map((share, index) => [share.id, index]));
                  this.calendarsSubject.next(this.calendarsSubject.value
                    .filter((calendar) => {
                      const share = eligible.get(calendar.id);
                      return share !== undefined && share.profile_names_available !== false &&
                        share.active_profile_ids !== undefined &&
                        share.permission === calendar.permission &&
                        share.active_profile_ids.length === calendar.profiles.length &&
                        calendar.profiles.every((profile) => share.active_profile_ids!.includes(profile.id));
                    })
                    .map((calendar) => ({ ...calendar, visible: eligible.get(calendar.id)!.visible })));
                  this.loadErrorSubject.next(null);
                  return merge(...incoming.map((share) => this.calendar(share.id).pipe(
                    map((calendar) => ({ id: share.id, calendar: { ...calendar, visible: share.visible }, order })),
                    catchError((error: unknown) => {
                      console.error('Ein freigegebener Kalender konnte nicht geladen werden:', error);
                      this.loadErrorSubject.next('Einige freigegebene Kalender konnten nicht geladen werden.');
                      return of({ id: share.id, calendar: null, order });
                    }),
                  )));
                }),
                catchError((error: unknown) => {
                  console.error('Freigegebene Kalender konnten nicht geladen werden:', error);
                  this.calendarsSubject.next([]);
                  this.loadErrorSubject.next('Freigegebene Kalender konnten nicht geladen werden.');
                  return EMPTY;
                }),
              )),
            );
          }),
        );
      }),
    ).subscribe(({ id, calendar, order }) => {
      const others = this.calendarsSubject.value.filter((item) => item.id !== id);
      this.calendarsSubject.next((calendar ? [...others, calendar] : others)
        .sort((left, right) => order.get(left.id)! - order.get(right.id)!));
    });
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

  inviteToFamilyCalendar(email: string): Observable<{ id: number; pending_registration: boolean }> {
    return this.http.post<{ id: number; pending_registration: boolean }>(`${this.base}/shares`, {
      email, profile_ids: [], permission: 'read', individual: true, mutual_names: true, all_member_names: true,
    });
  }

  invitedFamily(shareId: number): Observable<InvitedFamily> {
    return this.http.get<InvitedFamily>(`${this.base}/shares/${shareId}/invited-family`);
  }

  familyMembers(shareId: number): Observable<Array<{ id: number; name: string }>> {
    return this.http.get<Array<{ id: number; name: string }>>(`${this.base}/shares/${shareId}/family-members`);
  }

  requestableMembers(shareId: number): Observable<RequestableMember[]> {
    return this.http.get<RequestableMember[]>(`${this.base}/shares/${shareId}/members`);
  }

  requestMember(shareId: number, profileId: number): Observable<{ status: string }> {
    return this.http.post<{ status: string }>(`${this.base}/shares/${shareId}/members/${profileId}/request`, {});
  }

  requestInvitedMember(shareId: number, profileId: number): Observable<{ status: string }> {
    return this.http.post<{ status: string }>(`${this.base}/shares/${shareId}/invited-members/${profileId}/request`, {});
  }

  setMemberPreferences(shareId: number, profileId: number, visible: boolean, colorCode: string): Observable<unknown> {
    return this.http.put(`${this.base}/shares/${shareId}/members/${profileId}/preferences`, {
      visible, color_code: colorCode,
    });
  }

  profileRequests(): Observable<ProfileRequest[]> {
    return this.http.get<ProfileRequest[]>(`${this.base}/profile-requests`);
  }

  decideProfileRequest(shareId: number, profileId: number, allow: boolean): Observable<{ status: string }> {
    return this.http.put<{ status: string }>(`${this.base}/profile-requests/${shareId}/${profileId}`, { allow });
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

  accept(id: number, mutualNames = false, allMemberNames = false): Observable<{ accepted: boolean }> {
    return this.http.post<{ accepted: boolean }>(`${this.base}/shares/${id}/accept`,
      mutualNames ? { mutual_names: true, ...(allMemberNames ? { all_member_names: true } : {}) } : {});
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
