import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { AuthService } from '../../../services/auth.service';
import { HeaderAccountActionsComponent } from './header-account-actions.component';

describe('HeaderAccountActionsComponent', () => {
  const account = {
    display_name: 'Alex Beispiel',
    role: 'adult',
    profile_id: 10,
    is_platform_admin: false,
  };

  it('places the inbox envelope after the profile and renders the report triangle as SVG', () => {
    TestBed.configureTestingModule({
      imports: [HeaderAccountActionsComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { currentAccount: account } },
      ],
    });
    const fixture = TestBed.createComponent(HeaderAccountActionsComponent);
    fixture.detectChanges();

    const row = fixture.nativeElement.querySelector('.action-row') as HTMLElement;
    const avatar = row.querySelector('.account-avatar') as HTMLElement;
    const inbox = row.querySelector('app-family-inbox') as HTMLElement;
    const reportIcon = row.querySelector('.btn-error-report svg') as SVGElement;
    expect(avatar).not.toBeNull();
    expect(avatar.textContent.trim()).toBe('AB');
    expect((avatar as HTMLButtonElement).style.backgroundColor).toBe('');
    expect(row.classList.contains('action-row-four-icons')).toBe(true);
    expect(inbox).not.toBeNull();
    expect(avatar.compareDocumentPosition(inbox) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(inbox.querySelector('.inbox-toggle svg')).not.toBeNull();
    expect(reportIcon.querySelector('path')?.getAttribute('d')).toContain('22 21H2');
    expect(reportIcon.querySelectorAll('path')).toHaveLength(2);
    expect(reportIcon.querySelector('circle')).not.toBeNull();

    fixture.destroy();
    TestBed.inject(HttpTestingController).verify({ ignoreCancelled: true });
  });

  it('keeps the family inbox hidden from child accounts', () => {
    TestBed.configureTestingModule({
      imports: [HeaderAccountActionsComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { currentAccount: { ...account, role: 'child' } } },
      ],
    });
    const fixture = TestBed.createComponent(HeaderAccountActionsComponent);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('app-family-inbox')).toBeNull();
    fixture.destroy();
    TestBed.inject(HttpTestingController).verify({ ignoreCancelled: true });
  });

  it('shows a user SVG instead of initials when signed out', () => {
    TestBed.configureTestingModule({
      imports: [HeaderAccountActionsComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { currentAccount: null } },
      ],
    });
    const fixture = TestBed.createComponent(HeaderAccountActionsComponent);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('.account-avatar')).toBeNull();
    expect(fixture.nativeElement.querySelector('.account-guest svg')).not.toBeNull();
    fixture.destroy();
    TestBed.inject(HttpTestingController).verify({ ignoreCancelled: true });
  });
});
