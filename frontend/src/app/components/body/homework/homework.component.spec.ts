import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, Subject } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { HomeworkService } from '../../../services/homework.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { HomeworkComponent } from './homework.component';

describe('HomeworkComponent', () => {
  let fixture: ComponentFixture<HomeworkComponent>;
  const child: User = {
    id: 10, name: 'Alex', role: 'child_10', current_points: 0,
    status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
    state_code: null, assigned_plan_id: null, is_active: true,
  };
  const users = new BehaviorSubject<User[]>([child, { ...child, id: 11, name: 'Sam' }]);
  const sessionChanges = new Subject<void>();
  const account = { role: 'child', profile_id: 10 };
  const solve = vi.fn(async function* () {
    yield { type: 'status' as const, text: 'Foto wird gelesen.' };
    yield { type: 'token' as const, text: 'Ein Rechenschritt.' };
    yield { type: 'done' as const, text: 'Fertig.' };
  });

  beforeEach(async () => {
    account.role = 'child';
    solve.mockClear();
    await TestBed.configureTestingModule({
      imports: [HomeworkComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: CalendarService, useValue: { users$: users.asObservable() } },
        { provide: HomeworkService, useValue: { solve } },
        {
          provide: SessionBoundaryService,
          useValue: { changes$: sessionChanges.asObservable() },
        },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(HomeworkComponent);
    fixture.detectChanges();
  });

  it('only offers the signed-in child profile', () => {
    expect(fixture.componentInstance.children.map((user) => user.id)).toEqual([10]);
    expect(fixture.componentInstance.selectedUserId).toBe(10);
  });

  it('lets an adult select another child profile', () => {
    account.role = 'adult';
    users.next([...users.value]);
    fixture.detectChanges();

    const component = fixture.componentInstance;
    expect(component.children.map((user) => user.id)).toEqual([10, 11]);
    component.selectChild(11);
    expect(component.selectedUserId).toBe(11);
  });

  it('offers both camera capture and existing image files', () => {
    const inputs = fixture.nativeElement.querySelectorAll('input[type="file"]') as NodeListOf<HTMLInputElement>;
    expect(inputs).toHaveLength(2);
    expect(inputs[0].getAttribute('capture')).toBe('environment');
    expect(inputs[1].hasAttribute('capture')).toBe(false);
    const readPhoto = vi.spyOn(fixture.componentInstance, 'readPhoto').mockResolvedValue();
    inputs[1].dispatchEvent(new Event('change'));
    expect(readPhoto).toHaveBeenCalledOnce();
  });

  it('streams the answer without creating a stored report', async () => {
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'task.jpg', { type: 'image/jpeg' });
    await component.solve();

    expect(solve).toHaveBeenCalledWith(
      10,
      { image: component.image, subject: '', mode: 'explain', hint: '' },
      expect.any(AbortSignal),
    );
    expect(component.answer).toBe('Ein Rechenschritt.');
    expect(component.status).toContain('prüfe');
    expect(component.busy).toBe(false);
  });

  it('clears private photo and answer state when the account changes', () => {
    const component = fixture.componentInstance;
    component.image = new File(['photo'], 'task.jpg', { type: 'image/jpeg' });
    component.answer = 'Private Antwort';
    sessionChanges.next();

    expect(component.image).toBeNull();
    expect(component.answer).toBe('');
    expect(component.selectedUserId).toBeNull();
  });
});
