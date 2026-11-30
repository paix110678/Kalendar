import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { AuthService } from '../services/auth.service';
import { CalendarShellComponent } from './calendar-shell.component';

describe('Screenshot-Farben im Browser', () => {
  const cases = [
    { name: 'Standardfarbe', background: '#228be6', color: '#228be6' },
    {
      name: 'sRGB-Mischfarbe',
      background: 'color-mix(in srgb, #d32f2f 15%, white)',
      color: 'color-mix(in srgb, #d32f2f 15%, white)',
    },
    {
      name: 'OKLCH-Mischfarbe',
      background: 'color-mix(in oklch, #228be6 18%, white)',
      color: 'color-mix(in oklch, #228be6 18%, white)',
    },
    {
      name: 'transparente sRGB-Farbe im Verlauf',
      background: 'linear-gradient(color(srgb 0.2 0.4 0.6 / 0.35), color(srgb 0.2 0.4 0.6 / 0.35))',
      color: 'color(srgb 0.2 0.4 0.6 / 0.35)',
    },
    { name: 'Display-P3-Farbe', background: 'color(display-p3 1 0.2 0.3)', color: 'color(display-p3 1 0.2 0.3)' },
  ];

  it.each(cases)('übernimmt $name in den Screenshot', async ({ background, color }) => {
    await TestBed.configureTestingModule({
      imports: [CalendarShellComponent],
      providers: [{ provide: AuthService, useValue: { state$: of(null) } }],
    }).overrideComponent(CalendarShellComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(CalendarShellComponent);
    const backgroundElement = document.createElement('div');
    backgroundElement.style.cssText = 'position: fixed; top: 10px; left: 10px; width: 80px; height: 80px; z-index: 9999; background: white;';
    const element = document.createElement('div');
    element.style.cssText = 'width: 100%; height: 100%;';
    element.style.background = background;
    backgroundElement.appendChild(element);
    document.body.appendChild(backgroundElement);

    try {
      expect(element.style.background).not.toBe('');
      const expectedCanvas = document.createElement('canvas');
      const expectedContext = expectedCanvas.getContext('2d')!;
      expectedContext.fillStyle = '#fff';
      expectedContext.fillRect(0, 0, 1, 1);
      expectedContext.fillStyle = color;
      expectedContext.fillRect(0, 0, 1, 1);
      const expected = expectedContext.getImageData(0, 0, 1, 1).data;

      await fixture.componentInstance.openErrorReport();
      expect(fixture.componentInstance.screenshotError).toBe('');
      expect(fixture.componentInstance.screenshotDataUrl).toMatch(/^data:image\/jpeg/);
      const image = new Image();
      image.src = fixture.componentInstance.screenshotDataUrl!;
      await image.decode();
      const screenshot = document.createElement('canvas');
      screenshot.width = image.naturalWidth;
      screenshot.height = image.naturalHeight;
      const screenshotContext = screenshot.getContext('2d')!;
      screenshotContext.drawImage(image, 0, 0);
      const scale = Math.min(1, 1600 / document.documentElement.clientWidth);
      const actual = screenshotContext.getImageData(Math.floor(50 * scale), Math.floor(50 * scale), 1, 1).data;
      for (let channel = 0; channel < 4; channel += 1) {
        expect(Math.abs(actual[channel] - expected[channel]), `Farbkanal ${channel}`).toBeLessThanOrEqual(5);
      }
    } finally {
      backgroundElement.remove();
      fixture.destroy();
    }
  });
});
