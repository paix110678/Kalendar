import { ChangeDetectorRef, Component, DestroyRef, inject, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { CalendarHeaderComponent } from './header/calendar-header/calendar-header.component';
import { CalendarBodyComponent } from './body/calendar-body.component';
import { CalendarGridComponent } from './body/calendar/calendar-grid/calendar-grid.component';
import { ConfigComponent } from './body/config/config.component';
import { RewardDashboardComponent } from './body/rewards/reward-dashboard/reward-dashboard.component';
import { AuthComponent } from './body/auth/auth.component';
import { AuthService } from '../services/auth.service';
import { GlobalToastComponent } from './shared/global-toast/global-toast.component';
import { SideMenuComponent, SideMenuPage } from './side-menu/side-menu.component';
import { NotesComponent } from './body/notes/notes.component';
import { ShoppingListComponent } from './body/shopping-list/shopping-list.component';
import { RecipesComponent } from './body/recipes/recipes.component';
import { SchoolComponent } from './body/school/school.component';
import { HomeworkComponent } from './body/homework/homework.component';
import { VocabularyComponent } from './body/vocabulary/vocabulary.component';
import { SportComponent } from './body/sport/sport.component';
import { FamilyInboxPageComponent } from './body/family-inbox/family-inbox.component';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { distinctUntilChanged, map } from 'rxjs';
import { accountSessionKey } from '../services/session-boundary.service';
import { CrossTabSessionService } from '../services/cross-tab-session.service';

@Component({
  selector: 'app-calendar-shell',
  standalone: true,
  imports: [
    CommonModule,
    CalendarHeaderComponent,
    CalendarBodyComponent,
    CalendarGridComponent,
    ConfigComponent,
    RewardDashboardComponent,
    AuthComponent,
    GlobalToastComponent,
    SideMenuComponent,
    NotesComponent,
    ShoppingListComponent,
    RecipesComponent,
    SchoolComponent,
    HomeworkComponent,
    VocabularyComponent,
    SportComponent,
    FamilyInboxPageComponent,
  ],
  templateUrl: './calendar-shell.component.html',
  styleUrls: [
    './calendar-shell.component.css',
    './calendar-shell.component.handy.css',
  ]
})
export class CalendarShellComponent {
  public readonly authService = inject(AuthService);
  private readonly changeDetector = inject(ChangeDetectorRef);
  public readonly authState$ = this.authService.state$;
  public readonly crossTabStorageAvailable$ = inject(CrossTabSessionService).storageAvailable$;
  public readonly accountSessionKey = accountSessionKey;
  public authHeaderTitle = 'Anmeldung';
  public authHeaderShowBack = false;
  @ViewChild(AuthComponent) public authComponent?: AuthComponent;
  public showAdminPage = false;
  public showAccountProfile = false;
  public showFamilyInbox = false;
  public showErrorReport = false;
  public activeMenuPage: SideMenuPage | null = null;
  public isCapturingScreenshot = false;
  public screenshotDataUrl: string | null = null;
  public screenshotError = '';
  private screenshotVersion = 0;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.screenshotVersion++);
    this.authState$.pipe(
      map((state) => accountSessionKey(state?.account ?? null)),
      distinctUntilChanged(),
      takeUntilDestroyed(),
    ).subscribe((key) => {
      this.showAdminPage = false;
      this.showAccountProfile = false;
      this.showFamilyInbox = false;
      this.showErrorReport = false;
      this.activeMenuPage = null;
      this.screenshotVersion++;
      this.isCapturingScreenshot = false;
      this.screenshotDataUrl = null;
      this.screenshotError = '';
      const url = new URL(window.location.href);
      if (key && url.searchParams.get('family-calendar-requests') === '1') {
        this.showAccountProfile = true;
        url.searchParams.delete('family-calendar-requests');
        window.history.replaceState(window.history.state, '', url.toString());
      }
    });
  }

  public openAdminPage(): void {
    this.showErrorReport = false;
    this.showAccountProfile = false;
    this.showFamilyInbox = false;
    this.activeMenuPage = null;
    this.showAdminPage = true;
  }

  public openFamilyInbox(calendarGrid: CalendarGridComponent): void {
    if (!['admin', 'adult'].includes(this.authService.currentAccount?.role ?? '')) return;
    this.showErrorReport = false;
    this.showAccountProfile = false;
    this.showAdminPage = false;
    this.showFamilyInbox = true;
    this.activeMenuPage = null;
    calendarGrid.showRewardPage = false;
  }

  public openMenuPage(page: SideMenuPage, calendarGrid: CalendarGridComponent): void {
    if (page === 'Vokabeltrainer' && !['admin', 'adult', 'child', 'teen'].includes(this.authService.currentAccount?.role ?? '')) return;
    this.showErrorReport = false;
    this.showAccountProfile = false;
    this.showAdminPage = false;
    this.showFamilyInbox = false;
    calendarGrid.showRewardPage = false;
    this.activeMenuPage = page;
  }

  public toggleAccountProfile(): void {
    this.showErrorReport = false;
    this.showAccountProfile = !this.showAccountProfile;
  }

  public setAuthHeader(state: { title: string; showBack: boolean }): void {
    this.authHeaderTitle = state.title;
    this.authHeaderShowBack = state.showBack;
  }

  public onAuthHeaderBack(): void {
    if (this.showErrorReport) {
      this.showErrorReport = false;
      return;
    }
    this.authComponent?.setMode('login');
  }

  public onHeaderBack(calendarGrid: CalendarGridComponent): void {
    if (this.showErrorReport) {
      this.showErrorReport = false;
      return;
    }
    if (this.showAccountProfile) {
      this.showAccountProfile = false;
      return;
    }
    if (this.showFamilyInbox) {
      this.showFamilyInbox = false;
      return;
    }
    this.showAdminPage = false;
    calendarGrid.showRewardPage = false;
    this.activeMenuPage = null;
  }

  public async openErrorReport(): Promise<void> {
    if (this.isCapturingScreenshot || this.showErrorReport) return;

    const screenshotVersion = this.screenshotVersion;
    this.showAccountProfile = false;
    this.isCapturingScreenshot = true;
    this.screenshotDataUrl = null;
    this.screenshotError = '';
    this.changeDetector.detectChanges();

    try {
      await new Promise<void>((resolve) => {
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
      });
      if (screenshotVersion !== this.screenshotVersion) return;
      const viewportWidth = document.documentElement.clientWidth || window.innerWidth;
      const viewportHeight = document.documentElement.clientHeight || window.innerHeight;
      const html2canvas = (await import('html2canvas/dist/html2canvas.esm.js')).default;
      if (screenshotVersion !== this.screenshotVersion) return;
      const canvas = await html2canvas(document.documentElement, {
        backgroundColor: '#ffffff',
        height: viewportHeight,
        logging: false,
        scale: Math.min(1, 1600 / viewportWidth),
        useCORS: true,
        width: viewportWidth,
        windowHeight: viewportHeight,
        windowWidth: viewportWidth,
        scrollX: window.scrollX,
        scrollY: window.scrollY,
        onclone: (clonedDocument) => {
          clonedDocument.querySelector('.screenshot-capture-overlay')?.remove();
          this.normalizeUnsupportedColors(clonedDocument);
        },
      });
      if (screenshotVersion === this.screenshotVersion) {
        this.screenshotDataUrl = canvas.toDataURL('image/jpeg', 0.8);
      }
    } catch (error) {
      if (screenshotVersion === this.screenshotVersion) {
        console.error('Screenshot für Fehlerbericht konnte nicht erstellt werden:', error);
        this.screenshotError = 'Der Screenshot konnte nicht erstellt werden. Du kannst den Bericht trotzdem ohne Bild senden.';
      }
    } finally {
      if (screenshotVersion === this.screenshotVersion) {
        this.isCapturingScreenshot = false;
        this.showErrorReport = true;
        this.changeDetector.detectChanges();
      }
    }
  }

  // html2canvas 1.x kann moderne CSS-Farbfunktionen nicht parsen; nur der Klon wird deshalb nach RGBA umgewandelt.
  private normalizeUnsupportedColors(clonedDocument: Document): void {
    const clonedWindow = clonedDocument.defaultView;
    const context = clonedDocument.createElement('canvas').getContext('2d', { willReadFrequently: true });
    if (!clonedWindow || !context) {
      throw new Error('Farbumwandlung für Screenshot nicht verfügbar.');
    }

    const colorFunction = /\b(?:oklch|oklab|lch|lab|color)\([^()]*\)/gi;
    for (const element of Array.from(clonedDocument.querySelectorAll<HTMLElement | SVGElement>('*'))) {
      const computedStyle = clonedWindow.getComputedStyle(element);
      for (let index = 0; index < computedStyle.length; index += 1) {
        const property = computedStyle.item(index);
        const value = computedStyle.getPropertyValue(property);
        if (!colorFunction.test(value)) continue;

        colorFunction.lastIndex = 0;
        const normalizedValue = value.replace(colorFunction, (color) => {
          if (!clonedWindow.CSS.supports('color', color)) {
            throw new Error(`Nicht unterstützte CSS-Farbe: ${color}`);
          }
          context.clearRect(0, 0, 1, 1);
          context.fillStyle = color;
          context.fillRect(0, 0, 1, 1);
          const [red, green, blue, alpha] = context.getImageData(0, 0, 1, 1).data;
          return `rgba(${red}, ${green}, ${blue}, ${alpha / 255})`;
        });
        element.style.setProperty(property, normalizedValue, 'important');
      }
    }
  }
}
