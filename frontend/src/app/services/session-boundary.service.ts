import { Injectable } from '@angular/core';
import { Subject } from 'rxjs';
import type { AuthAccount } from './auth.service';

export function accountSessionKey(account: AuthAccount | null): string | null {
  return account
    ? JSON.stringify([account.id, account.family_id, account.profile_id, account.role])
    : null;
}

@Injectable({ providedIn: 'root' })
export class SessionBoundaryService {
  private identity: string | null = null;
  private currentAccountId: number | null = null;
  private currentVersion = 0;
  private readonly changesSubject = new Subject<void>();
  readonly changes$ = this.changesSubject.asObservable();

  get hasAccount(): boolean {
    return this.identity !== null;
  }

  get accountId(): number | null {
    return this.currentAccountId;
  }

  get version(): number {
    return this.currentVersion;
  }

  setAccount(account: AuthAccount | null): void {
    const identity = accountSessionKey(account);
    if (identity === this.identity) return;
    this.identity = identity;
    this.currentAccountId = account?.id ?? null;
    this.currentVersion++;
    this.changesSubject.next();
  }
}
