import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, finalize } from 'rxjs';
import { ApiService, ShoppingListItem } from '../../../services/api.service';
import { CalendarService } from '../../../services/calendar.service';
import { foodSuggestions, shoppingUnits } from '../../../services/food-suggestions';
import { ToastService } from '../../../services/toast.service';

@Component({
  selector: 'app-shopping-list',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './shopping-list.component.html',
  styleUrl: './shopping-list.component.css',
})
export class ShoppingListComponent implements OnInit, OnDestroy {
  private readonly apiService = inject(ApiService);
  private readonly calendarService = inject(CalendarService);
  private readonly toastService = inject(ToastService);
  private readonly subscriptions = new Subscription();

  readonly suggestions = foodSuggestions();
  readonly units = shoppingUnits();

  items: ShoppingListItem[] = [];
  isLoading = true;
  isSaving = false;
  isCommitting = false;
  showAddDialog = false;
  itemName = '';
  quantity: number | null = 1;
  unit = 'Stück';
  weatherPlz = '';
  weatherCity = '';
  private readonly busyItemIds = new Set<number>();

  ngOnInit(): void {
    this.subscriptions.add(
      this.apiService.getShoppingList().subscribe({
        next: (items) => {
          this.items = items;
          this.isLoading = false;
        },
        error: (error: unknown) => {
          console.error('Einkaufsliste konnte nicht geladen werden:', error);
          this.toastService.show(false, 'Einkaufsliste konnte nicht geladen werden.');
          this.isLoading = false;
        },
      }),
    );
    this.subscriptions.add(
      this.calendarService.refreshProfileWeather().subscribe({
        next: (weather) => {
          this.weatherPlz = weather.weather_plz;
          this.weatherCity = weather.weather_city;
        },
        error: (error: unknown) => {
          console.error('Wetterstandort für die Einkaufsliste konnte nicht geladen werden:', error);
        },
      }),
    );
  }

  ngOnDestroy(): void {
    this.subscriptions.unsubscribe();
  }

  openAddDialog(): void {
    this.itemName = '';
    this.quantity = 1;
    this.unit = 'Stück';
    this.showAddDialog = true;
  }

  closeAddDialog(): void {
    this.showAddDialog = false;
  }

  onItemNameChange(): void {
    const suggestion = this.suggestions.find(
      ({ name }) => name.toLocaleLowerCase('de-DE') === this.itemName.trim().toLocaleLowerCase('de-DE'),
    );
    if (suggestion) this.unit = suggestion.unit;
  }

  addItem(): void {
    const name = this.itemName.trim();
    if (
      !name
      || this.quantity === null
      || !Number.isFinite(this.quantity)
      || this.quantity <= 0
      || this.quantity > 9999
    ) return;

    this.isSaving = true;
    this.apiService.addShoppingListItem({ name, quantity: this.quantity, unit: this.unit }).pipe(
      finalize(() => this.isSaving = false),
    ).subscribe({
      next: (item) => {
        this.items = [...this.items, item];
        this.closeAddDialog();
        this.toastService.show(true, 'Artikel zur Einkaufsliste hinzugefügt.');
      },
      error: (error: unknown) => {
        console.error('Artikel konnte nicht zur Einkaufsliste hinzugefügt werden:', error);
        this.toastService.show(false, 'Artikel konnte nicht hinzugefügt werden.');
      },
    });
  }

  toggleChecked(item: ShoppingListItem): void {
    if (this.isCommitting || this.busyItemIds.has(item.id)) return;
    this.busyItemIds.add(item.id);
    this.apiService.setShoppingListItemChecked(item.id, !item.checked).pipe(
      finalize(() => this.busyItemIds.delete(item.id)),
    ).subscribe({
      next: (updatedItem) => this.replaceItem(updatedItem),
      error: (error: unknown) => {
        console.error('Artikelstatus konnte nicht gespeichert werden:', error);
        this.toastService.show(false, 'Artikelstatus konnte nicht gespeichert werden.');
      },
    });
  }

  saveList(): void {
    const ids = this.items.filter((item) => item.checked).map((item) => item.id);
    if (!ids.length || this.busyItemIds.size || this.isCommitting) return;
    this.isCommitting = true;
    this.apiService.saveShoppingList(ids).pipe(
      finalize(() => this.isCommitting = false),
    ).subscribe({
      next: ({ removed, items }) => {
        this.items = items;
        if (removed !== ids.length) {
          this.toastService.show(false, 'Einige Artikel wurden inzwischen geändert und nicht entfernt.');
        } else {
          this.toastService.show(true, 'Gestrichene Artikel wurden entfernt.');
        }
      },
      error: (error: unknown) => {
        console.error('Einkaufsliste konnte nicht gespeichert werden:', error);
        this.toastService.show(false, 'Einkaufsliste konnte nicht gespeichert werden.');
      },
    });
  }

  isItemBusy(itemId: number): boolean {
    return this.isCommitting || this.busyItemIds.has(itemId);
  }

  formatQuantity(quantity: number): string {
    return new Intl.NumberFormat('de-DE', { maximumSignificantDigits: 15 }).format(quantity);
  }

  get remainingItemCount(): number {
    return this.items.filter((item) => !item.checked).length;
  }

  get canSaveList(): boolean {
    return !this.isCommitting && !this.isSaving && this.busyItemIds.size === 0 && this.items.some((item) => item.checked);
  }

  private replaceItem(updatedItem: ShoppingListItem): void {
    this.items = this.items.map((item) => item.id === updatedItem.id ? updatedItem : item);
  }
}
