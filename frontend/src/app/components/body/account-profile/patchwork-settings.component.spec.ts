import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { CalendarService, User } from '../../../services/calendar.service';
import { PatchworkService, PatchworkShare } from '../../../services/patchwork.service';
import { PatchworkSettingsComponent } from './patchwork-settings.component';

describe('PatchworkSettingsComponent', () => {
  it('fragt nur ausgewählte Familienmitglieder an und zeigt keine Annahme vor Zustimmung', async () => {
    const profile: User = {
      id: 1, name: 'Alex', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    const share: PatchworkShare = {
      id: 1, outgoing: false, family_name: 'Andere Familie', target_email: null,
      permission: 'read', accepted: false, visible: true, approved: false, own_approval: false,
      profile_ids: [], profile_names: [],
    };
    const service = {
      list: vi.fn(() => of([share])),
      invitations: vi.fn(() => of([])),
      create: vi.fn(() => of({ id: 2, pending_registration: false })),
      refresh: vi.fn(),
      calendars$: of([]),
    };
    await TestBed.configureTestingModule({
      imports: [PatchworkSettingsComponent],
      providers: [
        { provide: PatchworkService, useValue: service },
        { provide: CalendarService, useValue: { users$: of([profile]) } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(PatchworkSettingsComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).not.toContain('Einladung annehmen');
    const component = fixture.componentInstance;
    component.email = 'familie@example.invalid';
    component.selected.add(1);
    component.create();
    expect(service.create).toHaveBeenCalledWith('familie@example.invalid', [1], 'read');
    expect(service.refresh).toHaveBeenCalled();
    fixture.destroy();
  });
});
