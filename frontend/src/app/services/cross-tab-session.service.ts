import { Injectable, OnDestroy } from '@angular/core';
import { BehaviorSubject, Subject } from 'rxjs';

export const SESSION_CHANGE_KEY = 'kalendar:session-change';

@Injectable({ providedIn: 'root' })
export class CrossTabSessionService implements OnDestroy {
  private readonly changesSubject = new Subject<void>();
  readonly changes$ = this.changesSubject.asObservable();
  private readonly storageAvailableSubject = new BehaviorSubject(true);
  readonly storageAvailable$ = this.storageAvailableSubject.asObservable();
  private marker: string | null = null;
  private readAvailable = true;
  private writeAvailable = true;
  private storageWarningLogged = false;
  private readonly onStorage = (event: StorageEvent) => {
    if (event.key === SESSION_CHANGE_KEY || event.key === null) this.checkForChange();
  };
  private readonly onVisibilityChange = () => {
    if (document.visibilityState === 'visible') this.checkForChange();
  };

  constructor() {
    this.marker = this.readMarker();
    window.addEventListener('storage', this.onStorage);
    document.addEventListener('visibilitychange', this.onVisibilityChange);
  }

  checkForChange(): boolean {
    const marker = this.readMarker();
    if (marker === this.marker) return false;
    this.marker = marker;
    this.changesSubject.next();
    return true;
  }

  announceChange(): void {
    const marker = `${Date.now()}-${Math.random()}`;
    try {
      localStorage.setItem(SESSION_CHANGE_KEY, marker);
      this.marker = marker;
      this.writeAvailable = true;
      this.updateAvailability();
    } catch (error) {
      this.writeAvailable = false;
      this.reportStorageError(error);
    }
  }

  ngOnDestroy(): void {
    window.removeEventListener('storage', this.onStorage);
    document.removeEventListener('visibilitychange', this.onVisibilityChange);
    this.changesSubject.complete();
    this.storageAvailableSubject.complete();
  }

  private readMarker(): string | null {
    try {
      const marker = localStorage.getItem(SESSION_CHANGE_KEY);
      this.readAvailable = true;
      this.updateAvailability();
      return marker;
    } catch (error) {
      this.readAvailable = false;
      this.reportStorageError(error);
      return this.marker;
    }
  }

  private reportStorageError(error: unknown): void {
    this.updateAvailability();
    if (this.storageWarningLogged) return;
    this.storageWarningLogged = true;
    console.error('Sitzungswechsel zwischen Browser-Tabs können nicht erkannt werden:', error);
  }

  private updateAvailability(): void {
    const available = this.readAvailable && this.writeAvailable;
    if (available !== this.storageAvailableSubject.value) this.storageAvailableSubject.next(available);
    if (available) this.storageWarningLogged = false;
  }
}
