import { Component, EventEmitter, Input, Output, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { AuthService } from '../../../services/auth.service';
import { KALENDAR_VERSION } from '../../../version';
import { FamilyInboxComponent } from '../../family-inbox/family-inbox.component';

@Component({
  selector: 'app-header-account-actions',
  standalone: true,
  imports: [CommonModule, FamilyInboxComponent],
  templateUrl: './header-account-actions.component.html',
  styleUrls: [
    './header-account-actions.component.css',
    './header-account-actions.component.handy.css',
  ],
})
export class HeaderAccountActionsComponent {
  public readonly authService = inject(AuthService);

  @Input() isCapturingScreenshot = false;
  @Input() accountProfileOpen = false;
  @Output() adminPageOpened = new EventEmitter<void>();
  @Output() errorReportRequested = new EventEmitter<void>();
  @Output() accountProfileToggled = new EventEmitter<void>();
  @Output() inboxOpened = new EventEmitter<void>();

  readonly version = KALENDAR_VERSION;

  get canOpenAdmin(): boolean {
    const account = this.authService.currentAccount;
    return ['admin', 'adult'].includes(account?.role ?? '') || account?.is_platform_admin === true;
  }

  get canOpenFamilyInbox(): boolean {
    return ['admin', 'adult'].includes(this.authService.currentAccount?.role ?? '');
  }

  get accountInitials(): string {
    const name = this.authService.currentAccount?.display_name.trim() ?? '';
    const parts = name.split(/\s+/).filter(Boolean);
    if (parts.length === 0) return '?';
    return `${parts[0][0]}${parts.length > 1 ? parts[parts.length - 1][0] : ''}`.toLocaleUpperCase();
  }

}
