import { ComponentFixture, TestBed } from '@angular/core/testing';
import { BehaviorSubject, of, Subject } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SchoolReport, SchoolReportPayload, SchoolService } from '../../../services/school.service';
import { SchoolComponent } from './school.component';

describe('SchoolComponent', () => {
  let fixture: ComponentFixture<SchoolComponent>;
  const child: User = {
    id: 10, name: 'Alex', role: 'child_10', current_points: 0,
    status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
    state_code: null, assigned_plan_id: null, is_active: true,
  };
  const users = new BehaviorSubject<User[]>([child, { ...child, id: 11, name: 'Sam' }]);
  const account = { role: 'child', profile_id: 10 };
  const listReports = vi.fn(() => of([] as SchoolReport[]));
  const recognize = vi.fn(() => of({ text: 'Deutsch: 2\nMathematik gut\nSchuljahr 2026' }));
  const createReport = vi.fn((userId: number, report: SchoolReportPayload) => of({ id: 5, ...report }));

  beforeEach(async () => {
    account.role = 'child';
    listReports.mockClear();
    recognize.mockClear();
    createReport.mockClear();
    await TestBed.configureTestingModule({
      imports: [SchoolComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: CalendarService, useValue: { users$: users.asObservable() } },
        { provide: SchoolService, useValue: { listReports, recognize, createReport } },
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

  it('offers camera capture and existing image files', () => {
    fixture.componentInstance.newReport();
    fixture.detectChanges();
    const inputs = fixture.nativeElement.querySelectorAll('input[type="file"]') as NodeListOf<HTMLInputElement>;
    expect(inputs).toHaveLength(2);
    expect(inputs[0].getAttribute('capture')).toBe('environment');
    expect(inputs[1].hasAttribute('capture')).toBe(false);
    const readPhoto = vi.spyOn(fixture.componentInstance, 'readPhoto');
    inputs[1].dispatchEvent(new Event('change'));
    expect(readPhoto).toHaveBeenCalledOnce();
  });

  it('lets the user review recognized subjects and save their goals', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected report editor');
    component.editing.title = 'Halbjahreszeugnis';
    component.editing.recognized_text = 'Deutsch: 2\nMathematik gut\nSchuljahr 2026';
    expect(component.subjectSuggestions.map((subject) => subject.name)).toEqual(['Deutsch', 'Mathematik']);
    component.addSuggestions();
    component.editing.subjects[0].goal = 'Mehr lesen';
    component.saveReport();

    expect(createReport).toHaveBeenCalledWith(10, expect.objectContaining({
      title: 'Halbjahreszeugnis',
      subjects: [
        { name: 'Deutsch', grade: '2', goal: 'Mehr lesen' },
        { name: 'Mathematik', grade: 'gut', goal: '' },
      ],
    }));
    expect(component.reports).toHaveLength(1);
    expect(component.editing).toBeNull();
  });

  it('does not show a saved report for a different selected child', () => {
    const component = fixture.componentInstance;
    const pending = new Subject<SchoolReport>();
    createReport.mockReturnValueOnce(pending);
    component.newReport();
    if (!component.editing) throw new Error('Expected report editor');
    component.editing.title = 'Zeugnis';
    const report = { id: 5, ...component.editing };
    component.saveReport();
    component.selectChild(11);
    pending.next(report);
    pending.complete();

    expect(component.reports).toEqual([]);
  });
});
