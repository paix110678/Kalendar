import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { PlanDetailsComponent, PlanValidationIssue } from './plan-details.component';

describe('PlanDetailsComponent hour tables', () => {
  it('preserves editing and field-specific validation in shared and per-day modes', async () => {
    await TestBed.configureTestingModule({ imports: [PlanDetailsComponent] }).compileComponents();
    const fixture = TestBed.createComponent(PlanDetailsComponent);
    const component = fixture.componentInstance;
    const changed = vi.fn();
    component.hourTimesChange.subscribe(changed);
    const shared = [{ start_time: '08:00', end_time: '09:00' }];
    const monday = [{ start_time: '10:00', end_time: '11:00' }];
    const issues: PlanValidationIssue[] = [
      { target: 'hour', hourIndex: 0, field: 'start_time', message: 'Beginn prüfen' },
      { target: 'hour', day: 'Montag', hourIndex: 0, field: 'end_time', message: 'Ende prüfen' },
    ];
    fixture.componentRef.setInput('hours', shared);
    fixture.componentRef.setInput('selectedDays', ['Montag']);
    fixture.componentRef.setInput('dayHours', { Montag: monday });
    fixture.componentRef.setInput('validationIssues', issues);
    fixture.detectChanges();
    await fixture.whenStable();

    const sharedInput = fixture.nativeElement.querySelector('input[aria-label="1. Stunde Beginn"]') as HTMLInputElement;
    expect(sharedInput.getAttribute('aria-label')).toBe('1. Stunde Beginn');
    expect(sharedInput.getAttribute('aria-invalid')).toBe('true');
    expect(fixture.nativeElement.textContent).toContain('Beginn prüfen');
    sharedInput.value = '08:30';
    sharedInput.dispatchEvent(new Event('input'));
    expect(shared[0].start_time).toBe('08:30');
    expect(changed).toHaveBeenCalled();

    fixture.componentRef.setInput('uniformTime', false);
    fixture.detectChanges();
    await fixture.whenStable();
    const dayInput = fixture.nativeElement.querySelector('input[aria-label="Montag, 1. Stunde Ende"]') as HTMLInputElement;
    expect(dayInput.getAttribute('aria-label')).toBe('Montag, 1. Stunde Ende');
    expect(dayInput.getAttribute('aria-invalid')).toBe('true');
    expect(fixture.nativeElement.textContent).toContain('Ende prüfen');
    dayInput.value = '11:30';
    dayInput.dispatchEvent(new Event('input'));
    expect(monday[0].end_time).toBe('11:30');
  });
});
