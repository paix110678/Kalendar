import { HttpClient, HttpErrorResponse, HttpResponse } from '@angular/common/http';
import { DestroyRef, Injectable } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { BehaviorSubject, map, Observable, Subscription, tap } from 'rxjs';
import { CrossTabSessionService } from './cross-tab-session.service';
import { SessionBoundaryService } from './session-boundary.service';

export type AccountRole = 'admin' | 'adult' | 'teen' | 'child' | 'guest';

export interface AuthAccount {
  id: number;
  family_id: string;
  email: string;
  display_name: string;
  role: AccountRole;
  profile_id: number | null;
  profile_name?: string | null;
  email_verified: boolean;
  is_active: boolean;
  is_platform_admin?: boolean;
  created_at?: string;
}

export interface AuthState {
  status: 'loading' | 'ready' | 'error';
  account: AuthAccount | null;
  error: string | null;
}

export interface AccountInvitation {
  email: string;
  profile_id: number;
}

export interface AccountInvitationRecord {
  id: string;
  email: string;
  role: AccountRole;
  profile_id: number | null;
  profile_name: string | null;
  created_at: string;
  expires_at: string;
  status: 'pending' | 'expired' | 'accepted' | 'revoked';
}

export interface AccountUpdate {
  role: AccountRole;
  profile_id: number;
  is_active: boolean;
}

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly apiBase =
    window.location.port === '4200'
      ? `${window.location.protocol}//${window.location.hostname}:8000/api`
      : '/api';
  private readonly stateSubject = new BehaviorSubject<AuthState>({
    status: 'loading',
    account: null,
    error: null,
  });
  readonly state$ = this.stateSubject.asObservable();
  private refreshSubscription: Subscription | null = null;

  constructor(
    private readonly http: HttpClient,
    private readonly sessionBoundary: SessionBoundaryService,
    private readonly crossTabSession: CrossTabSessionService,
    destroyRef: DestroyRef,
  ) {
    this.crossTabSession.changes$.pipe(takeUntilDestroyed(destroyRef))
      .subscribe(() => this.refreshSession());
    if (typeof window !== 'undefined') {
      const onSessionExpired = () => {
        this.stopSessionRefresh();
        this.setState({ status: 'ready', account: null, error: null });
      };
      const onSessionChanged = () => this.refreshSession();
      window.addEventListener('kalendar:session-expired', onSessionExpired);
      window.addEventListener('kalendar:session-changed', onSessionChanged);
      destroyRef.onDestroy(() => window.removeEventListener('kalendar:session-expired', onSessionExpired));
      destroyRef.onDestroy(() => window.removeEventListener('kalendar:session-changed', onSessionChanged));
    }
    this.refreshSession();
  }

  get currentAccount(): AuthAccount | null {
    return this.stateSubject.value.account;
  }

  private setState(state: AuthState): void {
    this.sessionBoundary.setAccount(state.account);
    this.stateSubject.next(state);
  }

  private stopSessionRefresh(): void {
    this.refreshSubscription?.unsubscribe();
    this.refreshSubscription = null;
  }

  refreshSession(): void {
    this.stopSessionRefresh();
    this.setState({ status: 'loading', account: null, error: null });
    this.refreshSubscription = this.http.get<AuthAccount>(`${this.apiBase}/auth/me`, { observe: 'response' }).subscribe({
      next: (response) => {
        if (!response.body) {
          this.setState({
            status: 'error',
            account: null,
            error: 'Die Serverantwort zur Sitzung war leer.',
          });
          return;
        }
        this.setState({ status: 'ready', account: response.body, error: null });
      },
      error: (error: unknown) => {
        const status = error instanceof HttpErrorResponse ? error.status : null;
        this.setState({
          status: status === 401 ? 'ready' : 'error',
          account: null,
          error: status === 401 ? null : 'Der Anmeldestatus konnte nicht geprüft werden.',
        });
      },
    });
  }

  login(email: string, password: string): Observable<AuthAccount> {
    return this.http
      .post<AuthAccount>(`${this.apiBase}/auth/login`, { email, password }, { observe: 'response' })
      .pipe(
        map((response: HttpResponse<AuthAccount>) => {
          if (!response.body) throw new Error('Die Serverantwort zur Anmeldung war leer.');
          return response.body;
        }),
        tap((account) => {
          this.stopSessionRefresh();
          this.setState({ status: 'ready', account, error: null });
          this.crossTabSession.announceChange();
        }),
      );
  }

  logout(): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/logout`, {}).pipe(
      tap(() => {
        this.stopSessionRefresh();
        this.setState({ status: 'ready', account: null, error: null });
        this.crossTabSession.announceChange();
      }),
    );
  }

  register(payload: {
    family_name: string;
    display_name: string;
    email: string;
    password: string;
    bootstrap_token?: string;
  }): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/register`, payload);
  }

  verifyEmail(token: string): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/verify-email`, { token });
  }

  resendVerification(email: string): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/resend-verification`, {
      email,
    });
  }

  requestPasswordReset(email: string): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/request-password-reset`, {
      email,
    });
  }

  resetPassword(token: string, password: string): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/reset-password`, {
      token,
      password,
    });
  }

  acceptInvitation(
    token: string,
    displayName: string,
    password: string,
  ): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/accept-invitation`, {
      token,
      display_name: displayName,
      password,
    });
  }

  getAccounts(): Observable<AuthAccount[]> {
    return this.http.get<AuthAccount[]>(`${this.apiBase}/auth/accounts`);
  }

  inviteAccount(invitation: AccountInvitation): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiBase}/auth/invitations`, invitation);
  }

  getInvitations(): Observable<AccountInvitationRecord[]> {
    return this.http.get<AccountInvitationRecord[]>(`${this.apiBase}/auth/invitations`);
  }

  resendInvitation(invitationId: string): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(
      `${this.apiBase}/auth/invitations/${encodeURIComponent(invitationId)}/resend`,
      {},
    );
  }

  updateAccount(accountId: number, update: AccountUpdate): Observable<{ message: string }> {
    return this.http.put<{ message: string }>(`${this.apiBase}/auth/accounts/${accountId}`, update);
  }

  deleteAccount(accountId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/auth/accounts/${accountId}`);
  }
}
