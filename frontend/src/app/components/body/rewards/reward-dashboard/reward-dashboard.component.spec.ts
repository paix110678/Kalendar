import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CalendarService, TimeBlock, User } from '../../../../services/calendar.service';
import { RewardDashboardComponent } from './reward-dashboard.component';

describe('RewardDashboardComponent', () => {
  afterEach(() => vi.useRealTimers());

  it('stops its countdown and calendar subscription when the page is destroyed', () => {
    vi.useFakeTimers();
    const blocks = new Subject<TimeBlock[]>();
    TestBed.configureTestingModule({
      imports: [RewardDashboardComponent],
      providers: [{ provide: CalendarService, useValue: { blocks$: blocks } }],
    }).overrideComponent(RewardDashboardComponent, { set: { template: '' } });
    const fixture = TestBed.createComponent(RewardDashboardComponent);
    const user: User = {
      id: 1, name: 'Kind', role: 'child_10', current_points: 0,
      status_school: 'GREEN', status_sport: 'BASE', color_code: '#ffffff',
      state_code: null, assigned_plan_id: null, is_active: true,
    };
    fixture.componentRef.setInput('user', user);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.startPreCheckFailed();
    vi.advanceTimersByTime(1000);
    expect(component.countdownTime).toBe(599);
    expect(blocks.observed).toBe(true);

    fixture.destroy();
    vi.advanceTimersByTime(2000);
    expect(component.countdownTime).toBe(599);
    expect(blocks.observed).toBe(false);
  });
});
