import { CommonModule } from '@angular/common';
import { Component, DestroyRef, EventEmitter, Input, OnInit, Output, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { EMPTY, Observable, catchError, distinctUntilChanged, filter, forkJoin, fromEvent, map, merge, of, startWith, switchMap, takeUntil, timer } from 'rxjs';
import { ApiService } from '../../../../services/api.service';
import { AuthService } from '../../../../services/auth.service';
import { PatchworkService, RequestableMember, SharedMemberSelection } from '../../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../../services/session-boundary.service';

interface SharedFamily {
  shareId: number;
  name: string;
  members: SharedMemberSelection[];
  error: boolean;
}

@Component({
  selector: 'app-family-calendar-tree',
  standalone: true,
  imports: [CommonModule],
  styles: [`
    :host { display: block; min-width: 0; }
    .tree-family-heading { margin: 12px 8px 6px; font-size: 0.9rem; }
    .tree-message { margin: 6px 8px; overflow-wrap: anywhere; }
    .tree-error { color: #b42318; }
    .tree-item { display: flex; align-items: center; gap: 8px; width: 100%; min-width: 0; min-height: 34px; padding: 7px 8px; border: 0; border-radius: 6px; background: transparent; color: #495057; font: inherit; font-size: 12px; text-align: left; cursor: pointer; }
    .tree-item:hover { background: #e9ecef; }
    .tree-item-active { background: #e7f5ff; color: #1971c2; font-weight: 700; }
    .item-color { width: 9px; height: 9px; flex: 0 0 9px; border-radius: 50%; border: 1px solid rgb(0 0 0 / 15%); }
    .item-name { flex: 1; overflow-wrap: anywhere; }
    .member-status { font-size: 0.75rem; color: #555; }
    .member-status svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.7; }
  `],
  template: `
    @if (familyName) {
      <h3 class="tree-family-heading">Fam; {{ familyName }}</h3>
    } @else if (familyError) {
      <p class="tree-message tree-error" role="alert">{{ familyError }}</p>
    } @else {
      <p class="tree-message" role="status">Familie wird geladen …</p>
    }
    <ng-content></ng-content>
    @if (canViewInvitations) {
      @if (invitationError) {
        <p class="tree-message tree-error" role="alert">{{ invitationError }}</p>
      } @else if (loading) {
        <p class="tree-message" role="status">Familien werden geladen …</p>
      } @else {
        @for (family of sharedFamilies; track family.shareId) {
          <h3 class="tree-family-heading">Fam; {{ family.name }}</h3>
          @if (family.error) {
            <p class="tree-message tree-error" role="alert">Familienmitglieder konnten nicht geladen werden.</p>
          } @else {
            @for (member of family.members; track member.id) {
              <button type="button" class="tree-item"
                [class.tree-item-active]="selected?.connectionId === member.connectionId && selected?.id === member.id"
                (click)="selectedChange.emit(member)">
                <span class="item-color" [style.background-color]="member.color_code || 'transparent'"></span>
                <span class="item-name">{{ member.name }}</span>
                @if (member.status === 'pending') {
                  <span class="member-status">Bestätigung offen</span>
                } @else if (member.status === 'approved') {
                  <span class="member-status" role="img"
                    [attr.aria-label]="member.name + (member.visible === false ? ' in deinem Kalender ausgeblendet' : ' in deinem Kalender sichtbar')">
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M2 12s4-6 10-6 10 6 10 6-4 6-10 6S2 12 2 12Z" />
                      <circle cx="12" cy="12" r="2.5" />
                      @if (member.visible === false) { <path d="M4 4 20 20" /> }
                    </svg>
                  </span>
                }
              </button>
            } @empty {
              <p class="tree-message">Keine sichtbaren Familienmitglieder</p>
            }
          }
        }
      }
    }
  `,
})
export class FamilyCalendarTreeComponent implements OnInit {
  @Input() selected: SharedMemberSelection | null = null;
  @Output() selectedChange = new EventEmitter<SharedMemberSelection | null>();
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly patchwork = inject(PatchworkService);
  private readonly boundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);

  familyName = '';
  familyError = '';
  invitationError = '';
  loading = true;
  sharedFamilies: SharedFamily[] = [];

  get canViewInvitations(): boolean {
    return this.auth.currentAccount?.role === 'admin' || this.auth.currentAccount?.role === 'adult';
  }

  ngOnInit(): void {
    this.boundary.changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.familyName = '';
      this.sharedFamilies = [];
      this.loading = false;
    });
    this.api.getFamily().pipe(
      takeUntil(this.boundary.changes$),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (family) => { this.familyName = family.name; },
      error: (error: unknown) => {
        console.error('Familie konnte nicht geladen werden:', error);
        this.familyError = 'Familie konnte nicht geladen werden.';
      },
    });
    if (!this.canViewInvitations) return;
    fromEvent(document, 'visibilitychange').pipe(
      startWith(null),
      map(() => document.visibilityState === 'visible'),
      distinctUntilChanged(),
      switchMap((visible) => {
        if (visible) return merge(timer(10000, 10000), this.patchwork.changes$).pipe(startWith(undefined));
        this.sharedFamilies = [];
        this.loading = false;
        return EMPTY;
      }),
      switchMap(() => {
        return this.patchwork.list().pipe(
          switchMap((shares) => {
            this.invitationError = '';
            const visible = shares.filter((share) => !share.reverse_of_share_id && share.individual && share.accepted &&
              (!share.outgoing || (share.mutual_names && share.can_view_invited_family)));
            const families = visible.map((share): Observable<SharedFamily> => {
              const details: Observable<{ family_name: string; members: RequestableMember[]; shareId: number | null }> = share.outgoing
                ? this.patchwork.invitedFamily(share.id).pipe(
                    switchMap((family) => family.reverse_share_id
                      ? this.patchwork.requestableMembers(family.reverse_share_id).pipe(
                          map((members) => ({ ...family, members, shareId: family.reverse_share_id ?? null })),
                        )
                      : of({ ...family, members: family.members.map((member) => ({ ...member, status: 'none' as const })), shareId: null })),
                  )
                : this.patchwork.requestableMembers(share.id).pipe(map((members) => ({
                    family_name: share.family_name, members,
                    shareId: share.id,
                  })));
              return details.pipe(
                map((family) => ({
                  shareId: share.id, name: family.family_name,
                  members: family.members.map((member) => ({
                    ...member, connectionId: share.id, shareId: family.shareId, outgoing: share.outgoing,
                  })),
                  error: false,
                })),
                catchError((error: unknown) => {
                  console.error('Familienmitglieder konnten nicht geladen werden:', error);
                  return of({ shareId: share.id, name: share.outgoing ? 'Familie' : share.family_name, members: [], error: true });
                }),
              );
            });
            return families.length ? forkJoin(families) : of([] as SharedFamily[]);
          }),
          catchError((error: unknown) => {
            console.error('Familien konnten nicht geladen werden:', error);
            this.invitationError = 'Familien konnten nicht geladen werden.';
            return of([] as SharedFamily[]);
          }),
          takeUntil(fromEvent(document, 'visibilitychange').pipe(
            filter(() => document.visibilityState !== 'visible'),
          )),
        );
      }),
      takeUntil(this.boundary.changes$),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe((sharedFamilies) => {
      this.sharedFamilies = sharedFamilies;
      this.loading = false;
      if (this.selected) {
        const selected = sharedFamilies.flatMap((family) => family.members)
          .find((member) => member.connectionId === this.selected?.connectionId && member.id === this.selected?.id);
        this.selectedChange.emit(selected ?? null);
      }
    });
  }
}
