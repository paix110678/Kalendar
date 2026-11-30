import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService, ProfileWeatherData, ShoppingListItem } from '../../../services/api.service';
import { CalendarService } from '../../../services/calendar.service';
import { ToastService } from '../../../services/toast.service';
import { ShoppingListComponent } from './shopping-list.component';

describe('ShoppingListComponent', () => {
  let fixture: ComponentFixture<ShoppingListComponent>;
  const profileWeather: ProfileWeatherData = {
    locations: [],
    selected_location_id: 1,
    weather_city: 'Musterstadt',
    weather_plz: '12345',
    weather_latitude: null,
    weather_longitude: null,
    live_temp: '',
    live_rain: '',
    high_temp: '',
    low_temp: '',
  };
  const addedItem: ShoppingListItem = {
    id: 1,
    name: 'Milch',
    quantity: 2,
    unit: 'l',
    checked: false,
    created_at: '2026-11-30T12:00:00',
  };
  const getShoppingList = vi.fn(() => of([] as ShoppingListItem[]));
  const addShoppingListItem = vi.fn(() => of(addedItem));
  const setShoppingListItemChecked = vi.fn(() => of({ ...addedItem, checked: true }));
  const saveShoppingList = vi.fn(() => of({ removed: 1, items: [] as ShoppingListItem[] }));
  const deleteShoppingListItem = vi.fn(() => of(undefined));
  const toastShow = vi.fn();

  beforeEach(async () => {
    getShoppingList.mockClear();
    addShoppingListItem.mockClear();
    setShoppingListItemChecked.mockClear();
    saveShoppingList.mockClear();
    deleteShoppingListItem.mockClear();
    toastShow.mockClear();

    await TestBed.configureTestingModule({
      imports: [ShoppingListComponent],
      providers: [
        {
          provide: ApiService,
          useValue: {
            getShoppingList,
            addShoppingListItem,
            setShoppingListItemChecked,
            saveShoppingList,
            deleteShoppingListItem,
          },
        },
        { provide: CalendarService, useValue: { refreshProfileWeather: () => of(profileWeather) } },
        { provide: ToastService, useValue: { show: toastShow } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(ShoppingListComponent);
    fixture.detectChanges();
  });

  it('loads the shared list and profile postal code', () => {
    const component = fixture.componentInstance;

    expect(getShoppingList).toHaveBeenCalledOnce();
    expect(component.isLoading).toBe(false);
    expect(component.weatherPlz).toBe('12345');
    expect(component.weatherCity).toBe('Musterstadt');
  });

  it('applies a suggested unit and adds the selected food with its quantity', () => {
    const component = fixture.componentInstance;
    component.openAddDialog();
    component.itemName = 'Milch';
    component.onItemNameChange();
    component.quantity = 2;
    component.addItem();

    expect(addShoppingListItem).toHaveBeenCalledWith({ name: 'Milch', quantity: 2, unit: 'l' });
    expect(component.items).toEqual([addedItem]);
    expect(component.showAddDialog).toBe(false);
  });

  it('displays small quantities without rounding them to zero', () => {
    expect(fixture.componentInstance.formatQuantity(0.001)).toBe('0,001');
  });

  it('strikes on double-click, restores on another and removes only on save', () => {
    const component = fixture.componentInstance;
    component.items = [addedItem];
    fixture.detectChanges();
    const button = fixture.nativeElement.querySelector('.item-toggle') as HTMLButtonElement;
    button.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    fixture.detectChanges();
    expect(setShoppingListItemChecked).toHaveBeenLastCalledWith(1, true);
    expect(component.items[0].checked).toBe(true);
    expect(saveShoppingList).not.toHaveBeenCalled();

    setShoppingListItemChecked.mockReturnValueOnce(of(addedItem));
    button.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    fixture.detectChanges();
    expect(setShoppingListItemChecked).toHaveBeenLastCalledWith(1, false);
    expect(component.items[0].checked).toBe(false);
    button.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    fixture.detectChanges();
    component.saveList();
    expect(saveShoppingList).toHaveBeenCalledWith([1]);
    expect(component.items).toEqual([]);
  });

  it('ignores a single pointer click and supports keyboard activation', () => {
    fixture.componentInstance.items = [addedItem];
    fixture.detectChanges();
    const button = fixture.nativeElement.querySelector('.item-toggle') as HTMLButtonElement;
    button.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
    expect(setShoppingListItemChecked).not.toHaveBeenCalled();
    button.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 0 }));
    expect(setShoppingListItemChecked).toHaveBeenCalledWith(1, true);
  });

  it('keeps struck items if saving fails and waits for pending changes', () => {
    const component = fixture.componentInstance;
    component.items = [{ ...addedItem, checked: true }];
    const pending = new Subject<ShoppingListItem>();
    setShoppingListItemChecked.mockReturnValueOnce(pending);
    component.toggleChecked(component.items[0]);
    component.saveList();
    expect(saveShoppingList).not.toHaveBeenCalled();
    pending.next(addedItem);
    pending.complete();
    component.items = [{ ...addedItem, checked: true }];
    saveShoppingList.mockReturnValueOnce(throwError(() => new Error('offline')));
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    try {
      component.saveList();
      expect(component.items[0].checked).toBe(true);
      expect(toastShow).toHaveBeenLastCalledWith(false, 'Einkaufsliste konnte nicht gespeichert werden.');
    } finally {
      consoleError.mockRestore();
    }
  });
});
