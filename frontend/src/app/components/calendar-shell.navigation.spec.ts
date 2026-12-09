import { Component, EventEmitter, Input, Output } from '@angular/core';
import { ComponentFixture, DeferBlockBehavior, TestBed } from '@angular/core/testing';
import { BehaviorSubject, of } from 'rxjs';
import { beforeEach, describe, expect, it } from 'vitest';
import { AuthAccount, AuthService, AuthState } from '../services/auth.service';
import { CalendarService } from '../services/calendar.service';
import { RecipesService } from '../services/recipes.service';
import { SportService } from '../services/sport.service';
import { ToastService } from '../services/toast.service';
import { CrossTabSessionService } from '../services/cross-tab-session.service';
import { AuthComponent } from './body/auth/auth.component';
import { CalendarBodyComponent } from './body/calendar-body.component';
import { CalendarGridComponent } from './body/calendar/calendar-grid/calendar-grid.component';
import { ConfigComponent } from './body/config/config.component';
import { RewardDashboardComponent } from './body/rewards/reward-dashboard/reward-dashboard.component';
import { CalendarShellComponent } from './calendar-shell.component';
import { VocabularyComponent } from './body/vocabulary/vocabulary.component';
import { FamilyInboxPageComponent } from './body/family-inbox/family-inbox.component';
import { GlobalToastComponent } from './shared/global-toast/global-toast.component';

@Component({
  selector: 'app-calendar-body',
  standalone: true,
  template: '@if (showErrorReport) { <div>Fehlerbericht</div> } @else { <ng-content /> }',
})
class TestCalendarBodyComponent {
  @Input() showErrorReport = false;
  @Input() showAccountProfile = false;
  @Input() screenshotDataUrl: string | null = null;
  @Input() screenshotError = '';
  @Output() errorReportClosed = new EventEmitter<void>();
  @Output() accountProfileClosed = new EventEmitter<void>();
}

@Component({ selector: 'app-calendar-grid', standalone: true, template: '' })
class TestCalendarGridComponent {
  showRewardPage = false;
  selectedUser = null;
  currentViewMode = 'day';
  activeUsersSignal = () => [];
  activeRewardsSignal = () => [];
  changeViewMode(): void {}
  toggleUserVisibility(): void {}
  openRewardDashboardForUser(): void {}
}

@Component({ selector: 'app-config', standalone: true, template: 'Einstellungen geöffnet' })
class TestConfigComponent {
  @Input() activeUsers = [];
  @Input() activeRewards = [];
  @Input() selectedUser = null;
  @Output() closeAdmin = new EventEmitter<void>();
}

@Component({ selector: 'app-reward-dashboard', standalone: true, template: '' })
class TestRewardDashboardComponent {
  @Input() user = null;
  @Input() activeRewards = [];
  @Output() closeDashboard = new EventEmitter<void>();
  @Output() adminPageOpened = new EventEmitter<void>();
}

@Component({ selector: 'app-global-toast', standalone: true, template: '' })
class TestGlobalToastComponent {}

@Component({ selector: 'app-vocabulary', standalone: true, template: '' })
class TestVocabularyComponent {}

@Component({ selector: 'app-family-inbox-page', standalone: true, template: '<h1>Familien-Posteingang</h1>' })
class TestFamilyInboxPageComponent {}

describe('CalendarShellComponent Fehlerbericht-Navigation', () => {
  const account: AuthAccount = {
    id: 1,
    family_id: 'family',
    email: 'test@example.invalid',
    display_name: 'Alex',
    role: 'admin',
    profile_id: null,
    email_verified: true,
    is_active: true,
  };
  let state: BehaviorSubject<AuthState>;
  let storageAvailable: BehaviorSubject<boolean>;
  let fixture: ComponentFixture<CalendarShellComponent>;

  beforeEach(async () => {
    state = new BehaviorSubject<AuthState>({ status: 'ready', account, error: null });
    storageAvailable = new BehaviorSubject(true);
    await TestBed.configureTestingModule({
      imports: [CalendarShellComponent],
      providers: [
        { provide: AuthService, useValue: { state$: state, currentAccount: account } },
        { provide: CrossTabSessionService, useValue: { storageAvailable$: storageAvailable } },
        {
          provide: CalendarService,
          useValue: {
            users$: of([]),
            profileWeather$: of(null),
            refreshProfileWeather: () => of({ weather_plz: '', weather_city: '' }),
            headerPreferences$: of({ show_users: false, show_view_mode: false, show_weather: false }),
          },
        },
        { provide: ToastService, useValue: {} },
        { provide: SportService, useValue: { people: () => of([]) } },
        { provide: RecipesService, useValue: { list: () => of([]) } },
      ],
      deferBlockBehavior: DeferBlockBehavior.Playthrough,
    })
      .overrideComponent(CalendarShellComponent, {
        remove: {
          imports: [CalendarBodyComponent, CalendarGridComponent, ConfigComponent, RewardDashboardComponent, GlobalToastComponent, VocabularyComponent, FamilyInboxPageComponent],
        },
        add: {
          imports: [TestCalendarBodyComponent, TestCalendarGridComponent, TestConfigComponent, TestRewardDashboardComponent, TestGlobalToastComponent, TestVocabularyComponent, TestFamilyInboxPageComponent],
        },
      })
      .overrideComponent(AuthComponent, { set: { template: '' } })
      .compileComponents();
    fixture = TestBed.createComponent(CalendarShellComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  });

  async function renderReport(): Promise<void> {
    fixture.componentInstance.showErrorReport = true;
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  function click(label: string): void {
    const button = fixture.nativeElement.querySelector(`button[aria-label="${label}"]`) as HTMLButtonElement | null;
    expect(button).not.toBeNull();
    button!.click();
    fixture.detectChanges();
  }

  it('öffnet nach der Anmeldung den Bestätigungsbereich aus dem E-Mail-Link', () => {
    const originalUrl = window.location.href;
    state.next({ status: 'ready', account: null, error: null });
    window.history.replaceState(null, '', '/?family-calendar-requests=1');
    state.next({ status: 'ready', account, error: null });
    expect(fixture.componentInstance.showAccountProfile).toBe(true);
    expect(new URL(window.location.href).searchParams.has('family-calendar-requests')).toBe(false);
    window.history.replaceState(null, '', originalUrl);
  });

  it('öffnet die Einstellungen aus dem Fehlerbericht', async () => {
    await renderReport();
    click('Einstellungen');
    await fixture.whenStable();
    fixture.detectChanges();

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.showAdminPage).toBe(true);
    expect(fixture.nativeElement.textContent).toContain('Einstellungen geöffnet');
  });

  it('öffnet jeden Menübereich und kehrt zum Kalender zurück', async () => {
    for (const [label, selector] of [
      ['Notizen', 'app-notes'],
      ['Einkaufsliste', 'app-shopping-list'],
      ['Rezepte', 'app-recipes'],
      ['Schule', 'app-school'],
      ['Hausaufgabenhilfe', 'app-homework'],
      ['Vokabeltrainer', 'app-vocabulary'],
      ['Sport', 'app-sport'],
    ]) {
      click(label);
      expect(fixture.nativeElement.querySelector(selector)).not.toBeNull();
      expect(fixture.nativeElement.querySelector(`button[aria-label="${label}"]`).getAttribute('aria-current')).toBe('page');
      expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain(label);
      expect(fixture.nativeElement.querySelector('.calendar-body').classList.contains('calendar-body-hidden')).toBe(true);
    }

    click('Zurück');
    expect(fixture.nativeElement.querySelector('app-sport')).toBeNull();
    expect(fixture.nativeElement.querySelector('.calendar-body').classList.contains('calendar-body-hidden')).toBe(false);
  });

  it('öffnet den Posteingang als Seite im Hauptbereich und kehrt über Zurück zum Kalender zurück', () => {
    const inboxButton = fixture.nativeElement.querySelector('.inbox-toggle') as HTMLButtonElement;
    expect(inboxButton).not.toBeNull();
    inboxButton.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.showFamilyInbox).toBe(true);
    expect(fixture.nativeElement.querySelector('app-family-inbox-page')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain('Posteingang');
    expect(fixture.nativeElement.querySelector('.calendar-body').classList.contains('calendar-body-hidden')).toBe(true);

    click('Zurück');
    expect(fixture.componentInstance.showFamilyInbox).toBe(false);
    expect(fixture.nativeElement.querySelector('app-family-inbox-page')).toBeNull();
    expect(fixture.nativeElement.querySelector('.calendar-body').classList.contains('calendar-body-hidden')).toBe(false);
  });

  it('wechselt aus den Einstellungen in einen Menübereich', async () => {
    fixture.componentInstance.openAdminPage();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    click('Notizen');

    expect(fixture.componentInstance.showAdminPage).toBe(false);
    expect(fixture.nativeElement.querySelector('app-notes')).not.toBeNull();
  });

  it('zeigt das Menü nicht ohne Anmeldung', () => {
    state.next({ status: 'ready', account: null, error: null });
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('app-side-menu')).toBeNull();
  });

  it('zeigt Gästen den Vokabeltrainer nicht', async () => {
    state.next({ status: 'ready', account: { ...account, role: 'guest' }, error: null });
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('button[aria-label="Vokabeltrainer"]')).toBeNull();
  });

  it('warns when tab synchronization is unavailable', () => {
    storageAvailable.next(false);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Kontowechsel in anderen Tabs können nicht automatisch erkannt werden');
  });

  it('clears private pages and screenshot state on a direct account switch', async () => {
    click('Rezepte');
    const oldPage = fixture.nativeElement.querySelector('app-recipes');
    const oldCalendar = fixture.nativeElement.querySelector('app-calendar-grid');
    expect(oldPage).not.toBeNull();
    fixture.componentInstance.screenshotDataUrl = 'data:image/jpeg;base64,private';
    fixture.componentInstance.showAccountProfile = true;
    fixture.componentInstance.showFamilyInbox = true;
    state.next({ status: 'ready', account: { ...account, id: 2, family_id: 'other' }, error: null });
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.componentInstance.activeMenuPage).toBeNull();
    expect(fixture.componentInstance.showAccountProfile).toBe(false);
    expect(fixture.componentInstance.showFamilyInbox).toBe(false);
    expect(fixture.componentInstance.screenshotDataUrl).toBeNull();
    expect(fixture.nativeElement.querySelector('app-recipes')).toBeNull();
    expect(fixture.nativeElement.querySelector('app-calendar-grid')).not.toBe(oldCalendar);
  });

  it('does not open a screenshot started before an account switch', async () => {
    const capture = fixture.componentInstance.openErrorReport();
    state.next({ status: 'ready', account: { ...account, id: 2, family_id: 'other' }, error: null });
    await capture;
    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.screenshotDataUrl).toBeNull();
  });

  it('does not open a screenshot after the shell is destroyed', async () => {
    const component = fixture.componentInstance;
    const capture = component.openErrorReport();
    fixture.destroy();
    await capture;
    expect(component.showErrorReport).toBe(false);
    expect(component.screenshotDataUrl).toBeNull();
  });

  it('zeigt Zurück und kehrt zur vorherigen Seite zurück', async () => {
    fixture.componentInstance.showAdminPage = true;
    fixture.detectChanges();
    await fixture.whenStable();
    await renderReport();
    expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain('Fehler melden');

    click('Zurück');

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.showAdminPage).toBe(true);
    expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain('Einstellungen');
  });

  it('kehrt aus dem Fehlerbericht zum Kalender zurück', async () => {
    await renderReport();

    click('Zurück');

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.showAdminPage).toBe(false);
    expect(fixture.nativeElement.querySelector('.header-title')).toBeNull();
  });

  it('öffnet Kontodetails aus dem Fehlerbericht', async () => {
    await renderReport();
    click('Kontodetails für Alex');

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.showAccountProfile).toBe(true);
    expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain('Kontodetails');
  });

  it('kehrt im nicht angemeldeten Bereich zum vorherigen Anmeldeschritt zurück', async () => {
    state.next({ status: 'ready', account: null, error: null });
    fixture.detectChanges();
    fixture.componentInstance.authComponent!.setMode('register');
    fixture.detectChanges();
    await renderReport();

    click('Zurück');

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.componentInstance.authComponent?.mode).toBe('register');
    expect(fixture.nativeElement.querySelector('.header-title').textContent).toContain('Registrierung');
  });

  it('bietet Zurück auch auf der Anmeldeseite an', async () => {
    state.next({ status: 'ready', account: null, error: null });
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('button[aria-label="Zurück"]')).toBeNull();
    await renderReport();

    click('Zurück');

    expect(fixture.componentInstance.showErrorReport).toBe(false);
    expect(fixture.nativeElement.querySelector('button[aria-label="Zurück"]')).toBeNull();
  });
});
