import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, of, Subject } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SchoolReport, SchoolService } from '../../../services/school.service';
import { SchoolComponent } from './school.component';

describe('SchoolComponent', () => {
  let fixture: ComponentFixture<SchoolComponent>;
  const child: User = {
    id: 10, name: 'Alex', role: 'child_10', current_points: 0,
    status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
    state_code: null, assigned_plan_id: null, is_active: true,
  };
  const reports: SchoolReport[] = [{
    id: 5,
    title: 'Halbjahreszeugnis',
    school_year: null,
    semester: null,
    school_class: null,
    recognized_text: '',
    subjects: [{ name: 'Deutsch', grade: '2', goal: 'Mehr lesen' }],
  }];
  const users = new BehaviorSubject<User[]>([child, { ...child, id: 11, name: 'Sam' }]);
  const account = { role: 'child', profile_id: 10 };
  const listReports = vi.fn(() => of(reports));

  beforeEach(async () => {
    account.role = 'child';
    listReports.mockReset();
    listReports.mockReturnValue(of(reports));
    await TestBed.configureTestingModule({
      imports: [SchoolComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: CalendarService, useValue: { users$: users.asObservable() } },
        { provide: SchoolService, useValue: { listReports } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(SchoolComponent);
    fixture.detectChanges();
  });

  it('only offers the signed-in child profile', () => {
    expect(fixture.componentInstance.children.map((user) => user.id)).toEqual([10]);
    expect(listReports).toHaveBeenCalledWith(10);
  });

  it('lets an adult select another child profile', () => {
    account.role = 'adult';
    users.next([...users.value]);
    fixture.detectChanges();
    expect(fixture.componentInstance.children.map((user) => user.id)).toEqual([10, 11]);
    const select = fixture.nativeElement.querySelector('select') as HTMLSelectElement;
    select.selectedIndex = 1;
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    expect(listReports).toHaveBeenLastCalledWith(11);
  });

  it('keeps the existing goals visible without offering certificate editing', () => {
    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Mehr lesen');
    expect(element.textContent).toContain('Einstellungen → Mitglieder');
    expect(element.querySelector('.add-button')).toBeNull();
    expect(element.querySelector('textarea')).toBeNull();
    expect(element.textContent).not.toContain('Zeugnis hinzufügen');
  });

  it('shows only report subjects that have a goal', () => {
    const component = fixture.componentInstance;
    component.reports = [{
      ...reports[0],
      id: 6,
      title: 'Neues Zeugnis',
      subjects: [{ name: 'Mathematik', grade: '1', goal: '' }],
    }];
    fixture.detectChanges();

    expect(component.reportsWithGoals).toEqual([]);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Noch keine Ziele eingetragen.');
    expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('Neues Zeugnis');
  });

  it('does not display reports from a profile selected after the request started', () => {
    const component = fixture.componentInstance;
    const pending = new Subject<SchoolReport[]>();
    listReports.mockReturnValueOnce(pending);
    component.selectChild(11);
    component.selectChild(10);
    pending.next([{ ...reports[0], id: 7, title: 'Fremdes Profil' }]);
    pending.complete();

    expect(component.reports).toEqual(reports);
  });
});
