import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Observable, of, Subject } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../../services/auth.service';
import { PatchworkService, PatchworkShare, ProfileRequest } from '../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { FamilyCalendarRequestsComponent } from './family-calendar-requests.component';

describe('FamilyCalendarRequestsComponent', () => {
  let fixture: ComponentFixture<FamilyCalendarRequestsComponent>;
  const account = {
    id: 1, family_id: 'a', profile_id: 1, role: 'adult' as const,
    email: '', display_name: '', email_verified: true, is_active: true,
  };
  const share: PatchworkShare = {
    id: 5, individual: true, outgoing: false, family_name: 'Andere Familie',
    target_email: null, permission: 'read', accepted: true, visible: true,
    approved: true, own_approval: false, profile_ids: [], profile_names: [],
  };
  const patchwork = {
    list: vi.fn(() => of([share])),
    invitations: vi.fn(() => of([])),
    profileRequests: vi.fn<() => Observable<ProfileRequest[]>>(() => of([{
      share_id: 8, profile_id: 2, profile_name: 'Sam',
      requester_name: 'Alex', status: 'pending',
    }])),
    requestableMembers: vi.fn(() => of([
      { id: 1, name: 'Kim', status: 'none' as const },
      { id: 2, name: 'Max', status: 'approved' as const },
    ])),
    requestMember: vi.fn(() => of({ status: 'pending' })),
    decideProfileRequest: vi.fn(() => of({ status: 'approved' })),
    inviteToFamilyCalendar: vi.fn(() => of({ id: 9, pending_registration: false })),
    accept: vi.fn(() => of({ accepted: true })),
    revoke: vi.fn(() => of(undefined)),
    revokeInvitation: vi.fn(() => of(undefined)),
    refresh: vi.fn(),
  };

  beforeEach(async () => {
    vi.clearAllMocks();
    await TestBed.configureTestingModule({
      imports: [FamilyCalendarRequestsComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: PatchworkService, useValue: patchwork },
      ],
    }).compileComponents();
    TestBed.inject(SessionBoundaryService).setAccount(account);
    fixture = TestBed.createComponent(FamilyCalendarRequestsComponent);
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('lets the invited account request individual members and answer its own requests', () => {
    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Andere Familie');
    expect(element.textContent).toContain('Kim');
    expect(element.textContent).toContain('Max');
    expect(element.textContent).toContain('Alex fragt nach den Kalenderterminen von Sam');
    const buttons = Array.from(element.querySelectorAll('button'));
    buttons.find((button) => button.textContent?.trim() === 'Kalender anfragen')?.click();
    expect(patchwork.requestMember).toHaveBeenCalledWith(5, 1);
    buttons.find((button) => button.textContent?.trim() === 'Kalender freigeben')?.click();
    expect(patchwork.decideProfileRequest).toHaveBeenCalledWith(8, 2, true);
  });

  it('discards late results after a session change', () => {
    const late = new Subject<ProfileRequest[]>();
    patchwork.profileRequests.mockReturnValueOnce(late);
    fixture.destroy();
    fixture = TestBed.createComponent(FamilyCalendarRequestsComponent);
    fixture.detectChanges();
    TestBed.inject(SessionBoundaryService).setAccount(null);
    late.next([{ share_id: 9, profile_id: 3, profile_name: 'Fremd', requester_name: 'Fremd', status: 'pending' }]);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('Fremd');
  });

  it('explains mutual name visibility before sending acceptance', () => {
    patchwork.list.mockReturnValueOnce(of([{ ...share, mutual_names: true, all_member_names: true, accepted: false }]));
    fixture.destroy();
    fixture = TestBed.createComponent(FamilyCalendarRequestsComponent);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Namen aller Mitglieder der jeweils anderen Familie');
    expect(element.textContent).toContain('Kalendertermine bleiben zunächst privat');
    Array.from(element.querySelectorAll('button'))
      .find((button) => button.textContent?.trim() === 'Einladung annehmen')?.click();
    expect(patchwork.accept).toHaveBeenCalledWith(5, true, true);
  });
});
