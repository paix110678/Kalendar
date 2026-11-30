import { describe, expect, it, vi } from 'vitest';
import { CalendarShellComponent } from './calendar-shell.component';

describe('CalendarShellComponent screenshot colors', () => {
  it('converts modern colors, including colors inside gradients, in the cloned document', () => {
    const iframe = document.createElement('iframe');
    document.body.appendChild(iframe);
    const clonedDocument = iframe.contentDocument!;
    const clonedWindow = iframe.contentWindow! as Window & typeof globalThis;
    const element = clonedDocument.createElement('div');
    clonedDocument.body.appendChild(element);

    const computedStyle = {
      length: 3,
      item: (index: number) => ['background-color', 'background-image', 'color'][index],
      getPropertyValue: (property: string) => ({
        'background-color': 'oklch(0.8 0.1 40)',
        'background-image': 'linear-gradient(color(srgb 1 0.8 0.8), color(display-p3 1 0 0 / 0.5))',
        color: 'rgb(0, 0, 0)',
      })[property] ?? '',
    } as CSSStyleDeclaration;
    const emptyStyle = { length: 0 } as CSSStyleDeclaration;
    vi.spyOn(clonedWindow, 'getComputedStyle').mockImplementation((target) =>
      target === element ? computedStyle : emptyStyle,
    );
    Object.defineProperty(clonedWindow, 'CSS', {
      configurable: true,
      value: { supports: vi.fn().mockReturnValue(true) },
    });
    const context = {
      clearRect: vi.fn(),
      fillStyle: '',
      fillRect: vi.fn(),
      getImageData: vi.fn().mockReturnValue({ data: [255, 128, 0, 128] }),
    } as Partial<CanvasRenderingContext2D> as CanvasRenderingContext2D;
    vi.spyOn(clonedWindow.HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      context,
    );
    const setProperty = vi.spyOn(element.style, 'setProperty');

    try {
      CalendarShellComponent.prototype['normalizeUnsupportedColors'](clonedDocument);

      expect(setProperty).toHaveBeenCalledWith('background-color', 'rgba(255, 128, 0, 0.5019607843137255)', 'important');
      expect(setProperty).toHaveBeenCalledWith(
        'background-image',
        'linear-gradient(rgba(255, 128, 0, 0.5019607843137255), rgba(255, 128, 0, 0.5019607843137255))',
        'important',
      );
      expect(setProperty).toHaveBeenCalledTimes(2);
      expect(clonedWindow.CSS.supports).toHaveBeenCalledWith('color', 'color(srgb 1 0.8 0.8)');
      expect(clonedWindow.CSS.supports).toHaveBeenCalledWith('color', 'color(display-p3 1 0 0 / 0.5)');
    } finally {
      vi.restoreAllMocks();
      iframe.remove();
    }
  });
});
