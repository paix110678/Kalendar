import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { FamilyTask } from '../../../../services/api.service';
import { User } from '../../../../services/calendar.service';
import { AdminNavigationTreeComponent } from './admin-navigation-tree.component';

describe('Aufgabenbaum im Browser', () => {
  it.each([180, 280])('richtet Plus-Schaltflächen bei %s px Breite aus', async (width) => {
    await TestBed.configureTestingModule({
      imports: [AdminNavigationTreeComponent],
    }).compileComponents();
    const fixture = TestBed.createComponent(AdminNavigationTreeComponent);
    const member: User = {
      id: 1, name: 'Ein sehr langer Familienname', role: 'child_10',
      current_points: 0, status_school: 'GREEN', status_sport: 'BASE',
      color_code: '#228be6', state_code: null, assigned_plan_id: null, is_active: true,
    };
    const task: FamilyTask = {
      id: 1, title: 'Eine lange wiederkehrende Aufgabe', member_id: member.id,
      due_date: '2099-01-05', parent_id: null, points: 2, completed: false,
      points_awarded: false, series_id: 1, repeat_weekdays: ['Montag'],
    };
    fixture.nativeElement.style.width = `${width}px`;
    fixture.componentRef.setInput('activeTab', 'familyTasks');
    fixture.componentRef.setInput('activeUsers', [member, { ...member, id: 2, name: 'Sam' }]);
    fixture.componentRef.setInput('familyTasks', [task, { ...task, id: 2, member_id: 2, series_id: null }]);
    fixture.detectChanges();

    try {
      const buttons = Array.from(fixture.nativeElement.querySelectorAll(
        '.family-task-add, .family-task-subtask-plus',
      )) as HTMLButtonElement[];
      expect(buttons).toHaveLength(4);
      const centers = buttons.map((button) => {
        const bounds = button.getBoundingClientRect();
        expect(bounds.width).toBe(28);
        return bounds.left + bounds.width / 2;
      });
      expect(Math.max(...centers) - Math.min(...centers)).toBeLessThanOrEqual(0.5);
    } finally {
      fixture.destroy();
    }
  });
});
