import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, forkJoin } from 'rxjs';
import { CalendarService, User } from '../../../services/calendar.service';
import { PatchworkCalendar, PatchworkInvitation, PatchworkService, PatchworkShare, SharedBlock } from '../../../services/patchwork.service';

@Component({
  selector: 'app-patchwork-settings',
  standalone: true,
  imports: [CommonModule, FormsModule],
  styleUrl: './patchwork-settings.component.css',
  template: `
    <section aria-labelledby="patchwork-title">
      <h3 id="patchwork-title">Patchwork-Freigaben</h3>
      <p>Familien behalten ihre eigenen Datenbanken. Eine Freigabe gilt erst, wenn alle erwachsenen Konten deiner Familie und das eingeladene Konto zugestimmt haben.</p>
      <p>Die eingeladene Person benötigt ein eigenes, bestätigtes Konto in einer anderen Familie. Falls noch keines besteht, erhält sie eine Einladung zur Registrierung.</p>
      <label>E-Mail des erwachsenen Kontos
        <input type="email" [(ngModel)]="email" [disabled]="busy">
      </label>
      <fieldset [disabled]="busy">
        <legend>Familienmitglieder für den Kalender freigeben</legend>
        @for (profile of profiles; track profile.id) {
          @if (profile.is_active) {
            <label>
              <input type="checkbox" [checked]="selected.has(profile.id)" (change)="toggle(profile.id, $event)">
              {{ profile.name }}
            </label>
          }
        }
      </fieldset>
      <label>Berechtigung
        <select [(ngModel)]="permission" [disabled]="busy">
          <option value="read">Kalender ansehen</option>
          <option value="write">Kalender ansehen und Termine bearbeiten</option>
        </select>
      </label>
      <button type="button" [disabled]="busy || !email.trim() || !selected.size" (click)="create()">Freigabe anfragen</button>
      @if (loading) { <p role="status">Freigaben werden geladen …</p> }
      @if (error) { <p role="alert">{{ error }}</p> }
      @if (message) { <p role="status">{{ message }}</p> }
      @for (invitation of invitations; track invitation.id) {
        <article>
          <strong>Einladung an {{ invitation.email }}</strong>
          <p>Familienmitglieder: {{ profileNames(invitation.profile_ids) }}</p>
          <p>{{ invitation.permission === 'write' ? 'Kalender ansehen und Termine bearbeiten' : 'Kalender ansehen' }}</p>
          <p>Registrierung und E-Mail-Bestätigung ausstehend · gültig bis {{ invitation.expires_at | date:'dd.MM.yyyy HH:mm' }}</p>
          <button type="button" [disabled]="busy" (click)="revokeInvitation(invitation.id)">Einladung widerrufen</button>
        </article>
      }
      @for (share of shares; track share.id) {
        <article>
          @if (share.outgoing) {
            <strong>Für {{ share.target_email }}</strong>
            <p>Familienmitglieder: {{ profileNames(share.profile_ids) }}</p>
          } @else {
            <strong>Von {{ share.family_name }}</strong>
            @if (share.approved) {
              @if (share.profile_names_available === false) {
                <p role="alert">Familienmitglieder konnten nicht geladen werden.</p>
              } @else {
                <p>Familienmitglieder: {{ share.profile_names.join(', ') }}</p>
              }
            }
          }
          <p>{{ share.permission === 'write' ? 'Kalender ansehen und Termine bearbeiten' : 'Kalender ansehen' }}</p>
          <p>{{ share.approved ? 'Familie hat zugestimmt' : 'Zustimmung der Familie ausstehend' }} · {{ share.accepted ? 'Einladung angenommen' : 'Einladung noch nicht angenommen' }}</p>
          @if (share.outgoing && !share.own_approval) {
            <button type="button" [disabled]="busy" (click)="approve(share.id)">Zustimmen</button>
          }
          @if (!share.outgoing && share.approved && !share.accepted) {
            <button type="button" [disabled]="busy" (click)="accept(share.id)">Einladung annehmen</button>
          }
          @if (!share.outgoing && share.accepted) {
            <label>
              <input type="checkbox" [checked]="share.visible" [disabled]="busy" (change)="changeVisibility(share.id, $event)">
              Im Kalender anzeigen
            </label>
          }
          <button type="button" [disabled]="busy" (click)="revoke(share.id)">Freigabe widerrufen</button>
        </article>
      }
      @for (calendar of calendars; track calendar.id) {
        <article>
          <h4>{{ calendar.family_name }}</h4>
          <p>Kalendertermine wiederholen sich wöchentlich.</p>
          @for (block of calendar.blocks; track block.id) {
            <p>{{ block.title }} · {{ block.day_of_week }} {{ block.start_time }}–{{ block.end_time }}
              @if (calendar.permission === 'write' && !block.is_locked && block.plan_assignment_id === null && block.person_event_type_id === null) {
                <button type="button" [disabled]="busy" (click)="editBlock(calendar, block)">Bearbeiten</button>
                <button type="button" [disabled]="busy" (click)="deleteBlock(calendar.id, block.id)">Löschen</button>
              }
            </p>
          }
          @if (calendar.permission === 'write' && calendar.profiles.length && calendar.categories.length) {
            <button type="button" [disabled]="busy" (click)="newBlock(calendar)">Kalendertermin hinzufügen</button>
          }
          @if (calendar.permission === 'write' && calendar.profiles.length && !calendar.categories.length) {
            <p>Für neue Termine muss die Familie zuerst einen Kalendertermin mit einer Eventart für ein freigegebenes Familienmitglied anlegen.</p>
          }
          @if (editing?.shareId === calendar.id && editing; as edit) {
            <fieldset [disabled]="busy">
              <legend>Kalendertermin</legend>
              <label>Familienmitglied
                <select [(ngModel)]="edit.block.profile_id" [disabled]="edit.blockId !== null">
                  @for (profile of calendar.profiles; track profile.id) {
                    <option [ngValue]="profile.id">{{ profile.name }}</option>
                  }
                </select>
              </label>
              <label>Titel <input [(ngModel)]="edit.block.title" maxlength="100"></label>
              <label>Tag
                <select [(ngModel)]="edit.block.day_of_week">
                  @for (day of days; track day) { <option [value]="day">{{ day }}</option> }
                </select>
              </label>
              <label>Beginn <input type="time" [(ngModel)]="edit.block.start_time"></label>
              <label>Ende <input type="time" [(ngModel)]="edit.block.end_time"></label>
              <label>Eventart
                <select [(ngModel)]="edit.block.type">
                  @for (category of calendar.categories; track category.value) {
                    <option [value]="category.value">{{ category.label }}</option>
                  }
                </select>
              </label>
              <button type="button" [disabled]="!edit.block.title.trim()" (click)="saveBlock()">Speichern</button>
              <button type="button" (click)="editing = null">Abbrechen</button>
            </fieldset>
          }
        </article>
      }
    </section>
  `,
})
export class PatchworkSettingsComponent implements OnInit, OnDestroy {
  private readonly patchwork = inject(PatchworkService);
  private readonly calendar = inject(CalendarService);
  private readonly subscriptions = new Subscription();
  profiles: User[] = [];
  shares: PatchworkShare[] = [];
  invitations: PatchworkInvitation[] = [];
  calendars: PatchworkCalendar[] = [];
  readonly days = ['Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'];
  editing: { shareId: number; blockId: number | null; block: SharedBlock } | null = null;
  selected = new Set<number>();
  email = '';
  permission: 'read' | 'write' = 'read';
  loading = false;
  busy = false;
  error = '';
  message = '';

  ngOnInit(): void {
    this.subscriptions.add(this.calendar.users$.subscribe((profiles) => this.profiles = profiles));
    this.subscriptions.add(this.patchwork.calendars$.subscribe((calendars) => this.calendars = calendars));
    this.load();
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
  }

  toggle(id: number, event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement)) return;
    if (input.checked) this.selected.add(id);
    else this.selected.delete(id);
  }

  profileNames(ids: number[]): string {
    return ids.map((id) => this.profiles.find((profile) => profile.id === id)?.name ?? `#${id}`).join(', ');
  }

  load(): void {
    this.loading = true;
    forkJoin({ shares: this.patchwork.list(), invitations: this.patchwork.invitations() }).subscribe({
      next: ({ shares, invitations }) => {
        this.shares = shares.filter((share) => !share.individual);
        this.invitations = invitations.filter((invitation) => !invitation.individual);
        this.loading = false;
      },
      error: (error: unknown) => {
        console.error('Patchwork-Freigaben konnten nicht geladen werden:', error);
        this.error = 'Freigaben konnten nicht geladen werden.';
        this.loading = false;
      },
    });
  }

  create(): void {
    this.busy = true;
    this.error = '';
    this.patchwork.create(this.email.trim(), [...this.selected], this.permission).subscribe({
      next: (result) => {
        this.email = '';
        this.selected.clear();
        this.finish(result.pending_registration ? 'Einladung zur Registrierung versendet.' : 'Freigabe angefragt.');
      },
      error: (error: unknown) => this.fail(error),
    });
  }

  approve(id: number): void {
    this.busy = true;
    this.patchwork.approve(id).subscribe({
      next: () => this.finish('Freigabe bestätigt.'),
      error: (error: unknown) => this.fail(error),
    });
  }

  accept(id: number): void {
    this.busy = true;
    this.patchwork.accept(id).subscribe({
      next: () => this.finish('Einladung angenommen.'),
      error: (error: unknown) => this.fail(error),
    });
  }

  revoke(id: number): void {
    this.busy = true;
    this.patchwork.revoke(id).subscribe({
      next: () => this.finish('Freigabe widerrufen.'),
      error: (error: unknown) => this.fail(error),
    });
  }

  revokeInvitation(id: number): void {
    this.busy = true;
    this.patchwork.revokeInvitation(id).subscribe({
      next: () => this.finish('Einladung widerrufen.'),
      error: (error: unknown) => this.fail(error),
    });
  }

  changeVisibility(id: number, event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || this.busy) return;
    this.busy = true;
    this.patchwork.setVisibility(id, input.checked).subscribe({
      next: () => this.finish('Kalenderanzeige gespeichert.'),
      error: (error: unknown) => { input.checked = !input.checked; this.fail(error); },
    });
  }

  newBlock(calendar: PatchworkCalendar): void {
    this.editing = {
      shareId: calendar.id, blockId: null,
      block: { profile_id: calendar.profiles[0].id, title: '', day_of_week: 'Montag',
        start_time: '09:00', end_time: '10:00', type: calendar.categories[0].value },
    };
  }

  editBlock(calendar: PatchworkCalendar, block: PatchworkCalendar['blocks'][number]): void {
    this.editing = {
      shareId: calendar.id, blockId: block.id,
      block: { profile_id: block.user_id, title: block.title, day_of_week: block.day_of_week,
        start_time: block.start_time, end_time: block.end_time, type: block.type },
    };
  }

  saveBlock(): void {
    const edit = this.editing;
    if (!edit || this.busy) return;
    this.busy = true;
    const request = edit.blockId === null
      ? this.patchwork.createBlock(edit.shareId, edit.block)
      : this.patchwork.updateBlock(edit.shareId, edit.blockId, edit.block);
    request.subscribe({
      next: () => { this.editing = null; this.finish('Kalendertermin gespeichert.'); },
      error: (error: unknown) => this.fail(error),
    });
  }

  deleteBlock(shareId: number, blockId: number): void {
    if (this.busy || !window.confirm('Kalendertermin wirklich löschen?')) return;
    this.busy = true;
    this.patchwork.deleteBlock(shareId, blockId).subscribe({
      next: () => this.finish('Kalendertermin gelöscht.'),
      error: (error: unknown) => this.fail(error),
    });
  }

  private finish(message: string): void {
    this.busy = false;
    this.error = '';
    this.message = message;
    this.patchwork.refresh();
    this.load();
  }

  private fail(error: unknown): void {
    console.error('Patchwork-Freigabe konnte nicht geändert werden:', error);
    this.busy = false;
    const body = error instanceof HttpErrorResponse ? error.error as { detail?: unknown } | null : null;
    this.error = typeof body?.detail === 'string'
      ? body.detail
      : 'Freigabe konnte nicht geändert werden. Bitte prüfe die Angaben.';
  }
}
