import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { PatchworkService, SharedMemberSelection } from '../../../../services/patchwork.service';
import { SessionBoundaryService } from '../../../../services/session-boundary.service';
import { SharedMemberComponent } from './shared-member.component';

describe('Freigabe unter Mitglieder', () => {
  it('bietet Einstellungen erst nach Freigabe und meldet gespeicherte Anfragen bei Versandfehlern', async () => {
    const refresh = vi.fn();
    const request = vi.fn(() => throwError(() => new HttpErrorResponse({
      status: 503, error: { detail: 'Die Anfrage wurde gespeichert, aber die E-Mail konnte nicht versendet werden.' },
    })));
    const save = vi.fn(() => of({}));
    await TestBed.configureTestingModule({
      imports: [SharedMemberComponent],
      providers: [
        { provide: PatchworkService, useValue: { requestInvitedMember: request, setMemberPreferences: save, refresh } },
        { provide: SessionBoundaryService, useValue: { changes$: new Subject<void>() } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(SharedMemberComponent);
    const member: SharedMemberSelection = {
      id: 2, name: 'Kim', connectionId: 4, shareId: null, outgoing: true, status: 'none',
    };
    fixture.componentRef.setInput('member', member);
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('input[type=checkbox]')).toBeNull();
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    (element.querySelector('button') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(request).toHaveBeenCalledWith(4, 2);
    expect(element.textContent).toContain('Anfrage wurde gespeichert');
    expect(refresh).toHaveBeenCalled();
    fixture.componentRef.setInput('member', { ...member, shareId: 5, status: 'approved', visible: true, color_code: '#123456' });
    fixture.detectChanges();
    const checkbox = element.querySelector('input[type=checkbox]') as HTMLInputElement;
    expect(checkbox).not.toBeNull();
    checkbox.click();
    expect(save).toHaveBeenCalledWith(5, 2, false, '#123456');
    log.mockRestore();
    fixture.destroy();
  });
});
