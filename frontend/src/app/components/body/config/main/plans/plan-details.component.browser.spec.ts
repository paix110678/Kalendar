import { TestBed } from '@angular/core/testing';
import { userEvent } from 'vitest/browser';
import { describe, expect, it } from 'vitest';
import { PlanDetailsComponent } from './plan-details.component';

describe('Stundenzeiten mit Tastatur', () => {
  it.each([true, false])('erlaubt die Tastatureingabe bei einheitlichen Zeiten: %s', async (uniformTime) => {
    await TestBed.configureTestingModule({ imports: [PlanDetailsComponent] }).compileComponents();
    const fixture = TestBed.createComponent(PlanDetailsComponent);
    fixture.componentRef.setInput('uniformTime', uniformTime);
    fixture.componentRef.setInput('hours', [{ start_time: '08:00', end_time: '09:00' }]);
    fixture.componentRef.setInput('selectedDays', ['Montag']);
    fixture.componentRef.setInput('dayHours', { Montag: [{ start_time: '08:00', end_time: '09:00' }] });
    fixture.detectChanges();
    await fixture.whenStable();
    try {
      const label = uniformTime ? '1. Stunde Beginn' : 'Montag, 1. Stunde Beginn';
      const input = fixture.nativeElement.querySelector(`input[aria-label="${label}"]`) as HTMLInputElement;
      input.focus();
      expect(document.activeElement).toBe(input);
      await userEvent.keyboard('{ArrowUp}');
      expect(input.value).not.toBe('08:00');
    } finally {
      fixture.destroy();
    }
  });
});
