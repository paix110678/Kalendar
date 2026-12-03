import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Observable, Subject, catchError, forkJoin, map, of, startWith, switchMap, takeUntil } from 'rxjs';
import { AuthService } from '../../../services/auth.service';
import { PatchworkInvitation, PatchworkService, PatchworkShare, ProfileRequest, RequestableMember } from '../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';

interface IncomingCalendar {
  share: PatchworkShare;
  members: RequestableMember[];
  error: boolean;
}

@Component({
  selector: 'app-family-calendar-requests',
  standalone: true,
  imports: [CommonModule, FormsModule],
  styleUrl: './patchwork-settings.component.css',
  template: `
    <section aria-labelledby="family-calendar-title">
      <h3 id="family-calendar-title">Familienkalender</h3>
      <button type="button" [disabled]="busy || loading" (click)="refresh()">Aktualisieren</button>
      @if (canInvite) {
        <p>Nach der Annahme sehen beide Konten die Namen aller Familienmitglieder der jeweils anderen Familie. Kalendertermine bleiben zunächst privat.</p>
        <label>E-Mail des erwachsenen Kontos
          <input type="email" [(ngModel)]="email" [disabled]="busy">
        </label>
        <button type="button" (click)="invite()" [disabled]="busy || !email.trim()">Einladen</button>
      }
      @if (loading) { <p role="status">Anfragen werden geladen …</p> }
      @if (error) { <p role="alert">{{ error }}</p> }
      @if (message) { <p role="status">{{ message }}</p> }
      @for (invitation of invitations; track invitation.id) {
        <article>
          <p>Einladung an {{ invitation.email }} · Registrierung ausstehend</p>
          <button type="button" [disabled]="busy" (click)="revokeInvitation(invitation.id)">Einladung widerrufen</button>
        </article>
      }
      @for (share of outgoing; track share.id) {
        <article>
          <p>Familienkalender für {{ share.target_email }} · {{ share.accepted ? 'Angenommen' : 'Einladung ausstehend' }}</p>
          <button type="button" [disabled]="busy" (click)="revoke(share.id)">Einladung widerrufen</button>
        </article>
      }
      @for (request of requests; track request.share_id + ':' + request.profile_id) {
        <article>
          <p>{{ request.requester_name }} fragt nach den Kalenderterminen von {{ request.profile_name }}.</p>
          <p>{{ request.status === 'approved' ? 'Freigegeben' : request.status === 'denied' ? 'Abgelehnt' : 'Antwort ausstehend' }}</p>
          @if (request.status !== 'approved') {
            <button type="button" [disabled]="busy" (click)="decide(request, true)">Kalender freigeben</button>
          }
          @if (request.status !== 'denied') {
            <button type="button" [disabled]="busy" (click)="decide(request, false)">
              {{ request.status === 'approved' ? 'Freigabe widerrufen' : 'Ablehnen' }}
            </button>
          }
        </article>
      }
      @for (calendar of incoming; track calendar.share.id) {
        <article>
          <h4>{{ calendar.share.family_name }}</h4>
          @if (!calendar.share.accepted) {
            <p>Einladung zum Familienkalender</p>
            @if (calendar.share.mutual_names) {
              @if (calendar.share.all_member_names) {
                <p>Mit der Annahme sehen beide Konten die Namen aller Mitglieder der jeweils anderen Familie. Kalendertermine bleiben zunächst privat.</p>
              } @else {
                <p>Mit der Annahme sehen beide Konten die Namen der Familienmitglieder, die früher nicht ausgeblendet waren. Kalendertermine bleiben zunächst privat. Für die Namen aller Mitglieder ist eine neue Einladung nötig.</p>
              }
            }
            <button type="button" [disabled]="busy" (click)="accept(calendar.share)">Einladung annehmen</button>
          } @else if (calendar.error) {
            <p role="alert">Familienmitglieder konnten nicht geladen werden.</p>
          } @else {
            @for (member of calendar.members; track member.id) {
              <p>
                {{ member.name }} ·
                {{ member.status === 'approved' ? 'Kalender freigegeben' : member.status === 'pending' ? 'Anfrage ausstehend' : member.status === 'denied' ? 'Anfrage abgelehnt' : 'Noch nicht angefragt' }}
                @if (member.status === 'none' || member.status === 'denied') {
                  <button type="button" [disabled]="busy" (click)="request(calendar.share.id, member.id)">Kalender anfragen</button>
                }
              </p>
            } @empty {
              <p>Keine Familienmitglieder für diese Anfrage verfügbar.</p>
            }
          }
          <button type="button" [disabled]="busy" (click)="revoke(calendar.share.id)">Familienkalender entfernen</button>
        </article>
      }
    </section>
  `,
})
export class FamilyCalendarRequestsComponent implements OnInit {
  private readonly patchwork = inject(PatchworkService);
  private readonly auth = inject(AuthService);
  private readonly boundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly reload = new Subject<void>();

  email = '';
  requests: ProfileRequest[] = [];
  incoming: IncomingCalendar[] = [];
  outgoing: PatchworkShare[] = [];
  invitations: PatchworkInvitation[] = [];
  error = '';
  message = '';
  loading = true;
  busy = false;

  get canInvite(): boolean {
    return this.auth.currentAccount?.role === 'admin' || this.auth.currentAccount?.role === 'adult';
  }

  ngOnInit(): void {
    this.boundary.changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.requests = [];
      this.incoming = [];
      this.outgoing = [];
      this.invitations = [];
      this.email = '';
      this.loading = false;
      this.busy = false;
      this.error = '';
      this.message = '';
    });
    this.reload.pipe(
      startWith(undefined),
      switchMap(() => {
        this.loading = true;
        this.error = '';
        return forkJoin({
          requests: this.patchwork.profileRequests(),
          shares: this.canInvite ? this.patchwork.list() : of([] as PatchworkShare[]),
          invitations: this.canInvite ? this.patchwork.invitations() : of([] as PatchworkInvitation[]),
        }).pipe(
          switchMap(({ requests, shares, invitations }) => {
            const incoming = shares.filter((share) => share.individual && !share.outgoing && !share.reverse_of_share_id);
            const outgoing = shares.filter((share) => share.individual && share.outgoing && !share.reverse_of_share_id);
            const calendars = incoming.map((share): Observable<IncomingCalendar> => {
              if (!share.accepted) return of({ share, members: [], error: false });
              return this.patchwork.requestableMembers(share.id).pipe(
                map((members) => ({ share, members, error: false })),
                catchError((error: unknown) => {
                  console.error('Familienmitglieder konnten nicht geladen werden:', error);
                  return of({ share, members: [], error: true });
                }),
              );
            });
            return (calendars.length ? forkJoin(calendars) : of([] as IncomingCalendar[]))
              .pipe(map((items) => ({
                requests, incoming: items, outgoing,
                invitations: invitations.filter((invitation) => invitation.individual),
              })));
          }),
          catchError((error: unknown) => {
            console.error('Familienkalender konnten nicht geladen werden:', error);
            this.error = 'Familienkalender und Anfragen konnten nicht geladen werden.';
            return of({
              requests: [] as ProfileRequest[], incoming: [] as IncomingCalendar[],
              outgoing: [] as PatchworkShare[], invitations: [] as PatchworkInvitation[],
            });
          }),
        );
      }),
      takeUntil(this.boundary.changes$),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe(({ requests, incoming, outgoing, invitations }) => {
      this.requests = requests;
      this.incoming = incoming;
      this.outgoing = outgoing;
      this.invitations = invitations;
      this.loading = false;
    });
  }

  invite(): void {
    if (!this.canInvite || !this.email.trim()) return;
    this.run(this.patchwork.inviteToFamilyCalendar(this.email.trim()), 'Einladung erstellt.', () => { this.email = ''; });
  }

  refresh(): void {
    this.reload.next();
  }

  accept(share: PatchworkShare): void {
    this.run(this.patchwork.accept(share.id, share.mutual_names === true, share.all_member_names === true),
      'Einladung angenommen.');
  }

  revoke(shareId: number): void {
    this.run(this.patchwork.revoke(shareId), 'Familienkalender entfernt.');
  }

  revokeInvitation(invitationId: number): void {
    this.run(this.patchwork.revokeInvitation(invitationId), 'Einladung widerrufen.');
  }

  request(shareId: number, profileId: number): void {
    this.run(this.patchwork.requestMember(shareId, profileId), 'Anfrage gesendet.');
  }

  decide(request: ProfileRequest, allow: boolean): void {
    this.run(this.patchwork.decideProfileRequest(request.share_id, request.profile_id, allow),
      allow ? 'Kalender freigegeben.' : request.status === 'approved' ? 'Freigabe widerrufen.' : 'Anfrage abgelehnt.');
  }

  private run<T>(operation: Observable<T>, message: string, onSuccess?: () => void): void {
    if (this.busy) return;
    this.busy = true;
    this.error = '';
    this.message = '';
    operation.pipe(
      takeUntil(this.boundary.changes$),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => {
        this.busy = false;
        this.message = message;
        onSuccess?.();
        this.patchwork.refresh();
        this.reload.next();
      },
      error: (error: unknown) => {
        this.busy = false;
        if (error instanceof HttpErrorResponse && error.status === 499 && error.error?.code === 'SAVE_CANCELLED') return;
        console.error('Familienkalender-Aktion fehlgeschlagen:', error);
        this.error = error instanceof HttpErrorResponse && typeof error.error?.detail === 'string'
          ? error.error.detail : 'Die Aktion konnte nicht abgeschlossen werden.';
        this.patchwork.refresh();
      },
    });
  }
}
