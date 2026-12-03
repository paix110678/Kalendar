import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, Input, OnChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Observable, takeUntil } from 'rxjs';
import { PatchworkService, SharedMemberSelection } from '../../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../../services/session-boundary.service';
import { ColorPickerComponent } from './color-picker/color-picker.component';

@Component({
  selector: 'app-shared-member',
  standalone: true,
  imports: [ColorPickerComponent],
  template: `
    <section>
      <h2>{{ member.name }}</h2>
      @if (member.status === 'approved') {
        <p>Kalender freigegeben</p>
        <label>
          <input type="checkbox" [checked]="member.visible !== false" [disabled]="busy"
            (change)="changeVisibility($event)">
          In meinem Kalender sichtbar
        </label>
        <p>Farbe in meinem Kalender</p>
        <app-color-picker [value]="member.color_code || '#228be6'" [compact]="true"
          [accessibleLabel]="'Farbe für ' + member.name + ' auswählen'"
          (valueChange)="changeColor($event)"></app-color-picker>
      } @else {
        <p>{{ member.status === 'pending' ? 'Bestätigung ausstehend' : member.status === 'denied' ? 'Anfrage abgelehnt' : 'Kalender noch nicht freigegeben' }}</p>
        <p>Sichtbarkeit und Farbe kannst du nach der Freigabe einstellen.</p>
        <button type="button" [disabled]="busy" (click)="request()">
          {{ member.status === 'pending' ? 'Anfrage erneut senden' : 'Freigabe erbitten' }}
        </button>
      }
      @if (error) { <p role="alert">{{ error }}</p> }
      @if (message) { <p role="status">{{ message }}</p> }
    </section>
  `,
})
export class SharedMemberComponent implements OnChanges {
  @Input({ required: true }) member!: SharedMemberSelection;
  private readonly patchwork = inject(PatchworkService);
  private readonly boundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);
  private selectedKey = '';
  busy = false;
  error = '';
  message = '';

  ngOnChanges(): void {
    const key = `${this.member.connectionId}:${this.member.id}`;
    if (key !== this.selectedKey) {
      this.selectedKey = key;
      this.error = '';
      this.message = '';
    }
  }

  request(): void {
    const operation = this.member.outgoing
      ? this.patchwork.requestInvitedMember(this.member.connectionId, this.member.id)
      : this.patchwork.requestMember(this.member.connectionId, this.member.id);
    this.run(operation, 'Anfrage und E-Mail gesendet.');
  }

  changeVisibility(event: Event): void {
    if (event.target instanceof HTMLInputElement) {
      this.save(event.target.checked, this.member.color_code || '#228be6');
      event.target.checked = this.member.visible !== false;
    }
  }

  changeColor(color: string): void {
    this.save(this.member.visible !== false, color);
  }

  private save(visible: boolean, color: string): void {
    if (this.member.shareId === null || this.member.status !== 'approved') return;
    this.run(this.patchwork.setMemberPreferences(this.member.shareId, this.member.id, visible, color),
      'Einstellungen gespeichert.');
  }

  private run(operation: Observable<unknown>, message: string): void {
    if (this.busy) return;
    this.busy = true;
    this.error = '';
    this.message = '';
    operation.pipe(takeUntil(this.boundary.changes$), takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        this.busy = false;
        this.message = message;
        this.patchwork.refresh();
      },
      error: (error: unknown) => {
        this.busy = false;
        console.error('Familienmitglied konnte nicht aktualisiert werden:', error);
        this.error = error instanceof HttpErrorResponse && typeof error.error?.detail === 'string'
          ? error.error.detail : 'Die Aktion konnte nicht abgeschlossen werden.';
        this.patchwork.refresh();
      },
    });
  }
}
