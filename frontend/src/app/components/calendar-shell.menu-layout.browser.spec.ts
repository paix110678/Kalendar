import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { AuthService } from '../services/auth.service';
import { CalendarShellComponent } from './calendar-shell.component';
import { CalendarHeaderComponent } from './header/calendar-header/calendar-header.component';

@Component({ selector: 'app-calendar-header', standalone: true, template: '' })
class TestCalendarHeaderComponent {}

describe('Menüposition in der Shell', () => {
  it('liegt unter dem Header und im Handy-Modus unter dem Inhalt', async () => {
    await TestBed.configureTestingModule({
      imports: [CalendarShellComponent, TestCalendarHeaderComponent],
      providers: [{ provide: AuthService, useValue: { state$: of(null) } }],
    }).overrideComponent(CalendarShellComponent, {
      set: {
        template: `
          <div class="app-layout">
            <div class="dashboard-center-column">
              <app-calendar-header class="dashboard-frame-capsule"></app-calendar-header>
              <app-side-menu></app-side-menu>
              <div class="main-content main-content-with-menu dashboard-frame-capsule"></div>
            </div>
          </div>
        `,
      },
    }).overrideComponent(CalendarShellComponent, {
      remove: { imports: [CalendarHeaderComponent] },
      add: { imports: [TestCalendarHeaderComponent] },
    }).compileComponents();
    const fixture = TestBed.createComponent(CalendarShellComponent);
    fixture.detectChanges();

    try {
      const header = fixture.nativeElement.querySelector('app-calendar-header').getBoundingClientRect();
      const menu = fixture.nativeElement.querySelector('app-side-menu').getBoundingClientRect();
      const body = fixture.nativeElement.querySelector('.main-content').getBoundingClientRect();
      expect(menu.top).toBeGreaterThanOrEqual(header.bottom);
      expect(body.width).toBeGreaterThan(0);
      expect(body.height).toBeGreaterThan(0);
      if (window.matchMedia('(max-width: 760px), (max-width: 1024px) and (pointer: coarse)').matches) {
        expect(menu.top).toBeGreaterThanOrEqual(body.bottom);
        expect(menu.bottom).toBeLessThanOrEqual(window.innerHeight);
        expect(menu.width).toBeCloseTo(body.width, 0);
      } else {
        expect(menu.left).toBeGreaterThanOrEqual(body.right);
        expect(menu.top).toBeCloseTo(body.top, 0);
      }
      expect(fixture.nativeElement.querySelectorAll('app-side-menu button')).toHaveLength(4);
    } finally {
      fixture.destroy();
    }
  });
});
