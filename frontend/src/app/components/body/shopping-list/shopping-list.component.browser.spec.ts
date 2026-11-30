import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { ApiService, ShoppingListItem } from '../../../services/api.service';
import { CalendarService } from '../../../services/calendar.service';
import { ToastService } from '../../../services/toast.service';
import { ShoppingListComponent } from './shopping-list.component';

describe('Einkaufsliste auf Papierlinien', () => {
  it.each([320, 700])('richtet auch lange Artikel bei %s px Breite an den Linien aus', async (width) => {
    const items: ShoppingListItem[] = [
      { id: 1, name: 'Milch', quantity: 1, unit: 'l', checked: false, created_at: '' },
      { id: 2, name: 'Ein sehr langer Lebensmittelname mit mehreren Wörtern', quantity: 2, unit: 'kg', checked: false, created_at: '' },
      { id: 3, name: 'Brot', quantity: 1, unit: 'Stück', checked: false, created_at: '' },
    ];
    await TestBed.configureTestingModule({
      imports: [ShoppingListComponent],
      providers: [
        { provide: ApiService, useValue: { getShoppingList: () => of(items) } },
        { provide: CalendarService, useValue: { refreshProfileWeather: () => of({ weather_plz: '', weather_city: '' }) } },
        { provide: ToastService, useValue: { show: () => {} } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(ShoppingListComponent);
    fixture.nativeElement.style.width = `${width}px`;
    fixture.nativeElement.style.height = '500px';
    fixture.detectChanges();

    try {
      const paper = fixture.nativeElement.querySelector('.shopping-paper') as HTMLElement;
      const rows = Array.from(fixture.nativeElement.querySelectorAll('.shopping-row')) as HTMLElement[];
      const paperTop = paper.getBoundingClientRect().top;
      expect(getComputedStyle(paper).backgroundAttachment).toContain('local');
      expect(rows).toHaveLength(3);
      for (const row of rows) {
        const bounds = row.getBoundingClientRect();
        const offset = (bounds.top - paperTop) / 37;
        expect(Math.abs(offset - Math.round(offset))).toBeLessThan(0.03);
        expect(Math.abs(bounds.height / 37 - Math.round(bounds.height / 37))).toBeLessThan(0.03);
        const range = document.createRange();
        range.selectNodeContents(row.querySelector('.item-name')!);
        for (const text of Array.from(range.getClientRects())) {
          const lineBottom = paperTop + (Math.floor((text.top - paperTop) / 37) + 1) * 37;
          expect(lineBottom - text.bottom).toBeGreaterThanOrEqual(-1);
          expect(lineBottom - text.bottom).toBeLessThan(12);
        }
      }
      if (width === 320) expect(rows[1].getBoundingClientRect().height).toBeGreaterThan(37);
    } finally {
      fixture.destroy();
    }
  });
});
