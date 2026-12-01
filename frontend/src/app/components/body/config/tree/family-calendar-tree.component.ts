import { CommonModule } from '@angular/common';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, forkJoin, of, startWith, switchMap, takeUntil } from 'rxjs';
import { ApiService } from '../../../../services/api.service';
import { AuthService } from '../../../../services/auth.service';
import { PatchworkInvitation, PatchworkService, PatchworkShare } from '../../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../../services/session-boundary.service';

@Component({
  selector: 'app-family-calendar-tree',
  standalone: true,
  imports: [CommonModule],
  styles: [`
    :host { display: block; min-width: 0; }
    .tree-family-heading { margin: 12px 8px 6px; font-size: 0.9rem; }
    .tree-message { margin: 6px 8px; overflow-wrap: anywhere; }
    .tree-error { color: #b42318; }
  `],
  template: `
    @if (familyName) {
      <h3 class="tree-family-heading">{{ familyName }}</h3>
    } @else if (familyError) {
      <p class="tree-message tree-error" role="alert">{{ familyError }}</p>
    } @else {
      <p class="tree-message" role="status">Familie wird geladen …</p>
    }
    <ng-content></ng-content>
    @if (canViewInvitations) {
      <h3 class="tree-family-heading">Familienkalender</h3>
      @if (invitationError) {
        <p class="tree-message tree-error" role="alert">{{ invitationError }}</p>
      } @else if (loading) {
        <p class="tree-message" role="status">Einladungen werden geladen …</p>
      } @else {
        @for (share of outgoing; track share.id) {
          <p class="tree-message">{{ share.target_email }} · {{ share.accepted ? 'Angenommen' : 'Eingeladen' }}</p>
        }
        @for (invitation of invitations; track invitation.id) {
          <p class="tree-message">{{ invitation.email }} · Registrierung ausstehend</p>
        }
        @if (outgoing.length === 0 && invitations.length === 0) {
          <p class="tree-message">Keine eingeladenen Konten</p>
        }
      }
    }
  `,
})
export class FamilyCalendarTreeComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly patchwork = inject(PatchworkService);
  private readonly boundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);

  familyName = '';
  familyError = '';
  invitationError = '';
  loading = true;
  outgoing: PatchworkShare[] = [];
  invitations: PatchworkInvitation[] = [];

  get canViewInvitations(): boolean {
    return this.auth.currentAccount?.role === 'admin' || this.auth.currentAccount?.role === 'adult';
  }

  ngOnInit(): void {
    this.boundary.changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.familyName = '';
      this.outgoing = [];
      this.invitations = [];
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
    this.patchwork.changes$.pipe(
      startWith(undefined),
      switchMap(() => {
        this.loading = true;
        this.invitationError = '';
        return forkJoin({ shares: this.patchwork.list(), invitations: this.patchwork.invitations() }).pipe(
          catchError((error: unknown) => {
            console.error('Einladungen konnten nicht geladen werden:', error);
            this.invitationError = 'Einladungen konnten nicht geladen werden.';
            return of({ shares: [] as PatchworkShare[], invitations: [] as PatchworkInvitation[] });
          }),
        );
      }),
      takeUntil(this.boundary.changes$),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe(({ shares, invitations }) => {
      this.outgoing = shares.filter((share) => share.outgoing);
      this.invitations = invitations;
      this.loading = false;
    });
  }
}
