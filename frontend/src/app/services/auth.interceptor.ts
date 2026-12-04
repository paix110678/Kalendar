import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, takeUntil, throwError } from 'rxjs';
import { SessionBoundaryService } from './session-boundary.service';
import { CrossTabSessionService } from './cross-tab-session.service';

const sessionEndpoints = new Set([
  '/api/auth/me', '/api/auth/login', '/api/auth/register',
  '/api/auth/verify-email', '/api/auth/resend-verification',
  '/api/auth/request-password-reset', '/api/auth/reset-password', '/api/auth/accept-invitation',
]);

export function csrfTokenFromCookie(): string | null {
  if (typeof document === 'undefined') return null;
  const cookies = document.cookie
    .split(';')
    .map((entry) => entry.trim())
    .filter((entry) => entry.startsWith('kalendar_csrf='));
  const cookie = cookies[cookies.length - 1];
  return cookie ? cookie.slice('kalendar_csrf='.length) : null;
}

export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const sessionBoundary = inject(SessionBoundaryService);
  const crossTabSession = inject(CrossTabSessionService);
  const pathname = new URL(request.url, window.location.origin).pathname;
  const accountBound = pathname.startsWith('/api/') && !sessionEndpoints.has(pathname);
  const sessionChanged = accountBound && crossTabSession.checkForChange();
  if (accountBound && (sessionChanged || !sessionBoundary.hasAccount)) {
    return throwError(() => new HttpErrorResponse({
      status: 409,
      error: { detail: 'Die Anmeldung wird geprüft. Bitte versuche es erneut.' },
    }));
  }
  const unsafeMethod = !['GET', 'HEAD', 'OPTIONS'].includes(request.method);
  const csrfToken = unsafeMethod ? csrfTokenFromCookie() : null;
  let headers = csrfToken
    ? request.headers.set('X-CSRF-Token', csrfToken)
    : request.headers;
  if (accountBound && sessionBoundary.accountId !== null) {
    headers = headers.set('X-Expected-Account', String(sessionBoundary.accountId));
  }
  const response = next(request.clone({ withCredentials: true, headers })).pipe(
    catchError((error: unknown) => {
      const body = error instanceof HttpErrorResponse ? error.error as { code?: unknown } | null : null;
      if (accountBound && error instanceof HttpErrorResponse && error.status === 409
        && body?.code === 'session_changed') {
        window.dispatchEvent(new Event('kalendar:session-changed'));
      }
      if (
        error instanceof HttpErrorResponse
        && error.status === 401
        && !request.url.includes('/auth/me')
        && !request.url.includes('/auth/login')
        && typeof window !== 'undefined'
      ) {
        if (!crossTabSession.checkForChange()) {
          window.dispatchEvent(new Event('kalendar:session-expired'));
        }
      }
      return throwError(() => error);
    }),
  );
  return accountBound
    ? response.pipe(takeUntil(sessionBoundary.changes$))
    : response;
};
