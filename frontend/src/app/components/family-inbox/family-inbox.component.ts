import { CommonModule } from '@angular/common';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Component, DestroyRef, inject, NgZone } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { EMPTY, Subject, catchError, expand, filter, fromEvent, merge, reduce, switchMap, takeUntil, timer } from 'rxjs';
import { VocabularyService } from '../../services/vocabulary.service';

interface FamilyMessage {
  id: number;
  profile_id: number;
  profile_name: string;
  title: string;
  body: string;
  created_at: string;
  acknowledged_at: string | null;
  attempt_id: number | null;
  has_photo: boolean;
}

interface MessagePage {
  items: FamilyMessage[];
  next_cursor: number | null;
  open_count: number;
}

@Component({
  selector: 'app-family-inbox',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './family-inbox.component.html',
  styleUrl: './family-inbox.component.css',
})
export class FamilyInboxComponent {
  private readonly http = inject(HttpClient);
  private readonly vocabulary = inject(VocabularyService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly ngZone = inject(NgZone);
  private readonly refreshRequests = new Subject<void>();
  private readonly cancelPhoto = new Subject<void>();
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/messages`
    : '/api/messages';

  public expanded = false;
  public mode: 'open' | 'acknowledged' = 'open';
  public items: FamilyMessage[] = [];
  public openCount = 0;
  public loading = false;
  public error = '';
  public confirming: number | null = null;
  public photoUrl: string | null = null;
  public photoError = '';
  public photoLoading = false;
  private initialLoadCompleted = false;

  constructor() {
    this.ngZone.runOutsideAngular(() => {
      merge(
        timer(0, 60_000),
        fromEvent(document, 'visibilitychange').pipe(filter(() => document.visibilityState === 'visible')),
        fromEvent(window, 'online').pipe(filter(() => document.visibilityState === 'visible')),
        this.refreshRequests,
      ).pipe(
        filter(() => document.visibilityState === 'visible'),
        switchMap(() => {
          this.ngZone.run(() => {
            this.loading = true;
            this.error = '';
          });
          return this.loadPage(null).pipe(
            expand((page) => page.next_cursor === null ? EMPTY : this.loadPage(page.next_cursor)),
            reduce((all, page) => ({
              items: [...all.items, ...page.items],
              next_cursor: null,
              open_count: page.open_count,
            }), { items: [] as FamilyMessage[], next_cursor: null, open_count: 0 }),
            catchError(() => {
              this.ngZone.run(() => {
                this.loading = false;
                this.error = 'Nachrichten konnten nicht geladen werden. Bitte versuche es erneut.';
              });
              return EMPTY;
            }),
          );
        }),
        takeUntilDestroyed(this.destroyRef),
      ).subscribe((page) => this.ngZone.run(() => {
        this.items = page.items;
        this.openCount = page.open_count;
        this.loading = false;
        if (!this.initialLoadCompleted && page.open_count > 0) this.expanded = true;
        this.initialLoadCompleted = true;
      }));
    });
    this.destroyRef.onDestroy(() => this.closePhoto());
  }

  private loadPage(cursor: number | null) {
    let params = new HttpParams().set('status', this.mode).set('limit', 50);
    if (cursor !== null) params = params.set('cursor', cursor);
    return this.http.get<MessagePage>(this.base, { params });
  }

  public refresh(): void {
    this.refreshRequests.next();
  }

  public setMode(mode: 'open' | 'acknowledged'): void {
    if (this.mode === mode) return;
    this.mode = mode;
    this.items = [];
    this.closePhoto();
    this.refresh();
  }

  public acknowledge(message: FamilyMessage): void {
    if (this.confirming !== null) return;
    this.confirming = message.id;
    this.error = '';
    this.http.post(`${this.base}/${message.id}/acknowledge`, null).pipe(
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => {
        this.confirming = null;
        this.closePhoto();
        this.refresh();
      },
      error: () => {
        this.confirming = null;
        this.error = 'Die Nachricht konnte nicht bestätigt werden. Bitte versuche es erneut.';
      },
    });
  }

  public openPhoto(message: FamilyMessage): void {
    if (!message.attempt_id || this.photoLoading) return;
    this.closePhoto();
    this.photoLoading = true;
    this.vocabulary.photo(message.profile_id, message.attempt_id).pipe(
      takeUntil(this.cancelPhoto),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (blob) => {
        this.photoLoading = false;
        this.photoUrl = URL.createObjectURL(blob);
      },
      error: (error: HttpErrorResponse) => {
        this.photoLoading = false;
        this.photoError = error.status === 404
          ? 'Das Foto ist nicht mehr verfügbar.'
          : 'Das Foto konnte nicht geladen werden. Bitte versuche es erneut.';
      },
    });
  }

  public closePhoto(): void {
    this.cancelPhoto.next();
    if (this.photoUrl) URL.revokeObjectURL(this.photoUrl);
    this.photoUrl = null;
    this.photoError = '';
    this.photoLoading = false;
  }
}
