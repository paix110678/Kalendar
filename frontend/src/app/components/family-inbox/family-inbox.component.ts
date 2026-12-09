import { HttpClient, HttpParams } from '@angular/common/http';
import { Component, EventEmitter, NgZone, Output, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { EMPTY, Subject, catchError, filter, fromEvent, merge, switchMap, timer } from 'rxjs';

interface MessageCount {
  open_count: number;
}

@Component({
  selector: 'app-family-inbox',
  standalone: true,
  templateUrl: './family-inbox.component.html',
  styleUrl: './family-inbox.component.css',
})
export class FamilyInboxComponent {
  private readonly http = inject(HttpClient);
  private readonly ngZone = inject(NgZone);
  private readonly refreshRequests = new Subject<void>();
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/messages`
    : '/api/messages';

  @Output() readonly inboxOpened = new EventEmitter<void>();

  public openCount = 0;
  public error = '';

  constructor() {
    this.ngZone.runOutsideAngular(() => {
      merge(
        timer(0, 60_000),
        fromEvent(document, 'visibilitychange').pipe(filter(() => document.visibilityState === 'visible')),
        fromEvent(window, 'online').pipe(filter(() => document.visibilityState === 'visible')),
        this.refreshRequests,
      ).pipe(
        filter(() => document.visibilityState === 'visible'),
        switchMap(() => this.http.get<MessageCount>(this.base, {
          params: new HttpParams().set('status', 'open').set('limit', 1),
        }).pipe(
          catchError(() => {
            this.ngZone.run(() => { this.error = 'Die Anzahl offener Nachrichten konnte nicht geladen werden.'; });
            return EMPTY;
          }),
        )),
        takeUntilDestroyed(),
      ).subscribe((result) => this.ngZone.run(() => {
        this.openCount = result.open_count;
        this.error = '';
      }));
    });
  }

  public refresh(): void {
    this.refreshRequests.next();
  }
}
