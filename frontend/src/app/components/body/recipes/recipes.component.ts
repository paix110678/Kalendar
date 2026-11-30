import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { foodSuggestions, shoppingUnits } from '../../../services/food-suggestions';
import { Recipe, RecipeIngredient, RecipePayload, RecipesService } from '../../../services/recipes.service';

interface IngredientDraft { name: string; quantity: number | null; unit: string; }
interface RecipeDraft { title: string; instructions: string; ingredients: IngredientDraft[]; }

@Component({
  selector: 'app-recipes',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './recipes.component.html',
  styleUrl: './recipes.component.css',
})
export class RecipesComponent implements OnInit {
  private readonly service = inject(RecipesService);
  private readonly destroyRef = inject(DestroyRef);
  readonly foods = foodSuggestions();
  readonly units = [...shoppingUnits(), 'TL', 'EL', 'Prise'];
  recipes: Recipe[] = [];
  loading = true;
  busy = false;
  error = '';
  message = '';
  editing: RecipeDraft | null = null;
  editingId: number | null = null;
  recognizedText = '';
  openId: number | null = null;
  selectedIngredients = new Set<number>();

  ngOnInit(): void { this.loadRecipes(); }

  loadRecipes(): void {
    this.loading = true;
    this.error = '';
    this.service.list().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (recipes) => {
        this.recipes = recipes;
        this.openId = null;
        this.selectedIngredients.clear();
        this.loading = false;
      },
      error: (error: unknown) => {
        this.error = this.errorMessage(error, 'Rezepte konnten nicht geladen werden.');
        this.loading = false;
      },
    });
  }

  newRecipe(): void {
    this.editingId = null;
    this.editing = { title: '', instructions: '', ingredients: [] };
    this.recognizedText = '';
    this.error = '';
    this.message = '';
  }

  editRecipe(recipe: Recipe): void {
    this.editingId = recipe.id;
    this.editing = { title: recipe.title, instructions: recipe.instructions,
      ingredients: recipe.ingredients.map((ingredient) => ({ ...ingredient })) };
    this.recognizedText = '';
    this.error = '';
    this.message = '';
  }

  toggleRecipe(recipe: Recipe): void {
    this.openId = this.openId === recipe.id ? null : recipe.id;
    this.selectedIngredients = new Set(this.openId === null ? [] : recipe.ingredients.map((_, index) => index));
    this.message = '';
    this.error = '';
  }

  toggleIngredient(index: number, event: Event): void {
    if (!(event.target instanceof HTMLInputElement)) return;
    if (event.target.checked) this.selectedIngredients.add(index);
    else this.selectedIngredients.delete(index);
  }

  addIngredient(): void { this.editing?.ingredients.push({ name: '', quantity: 1, unit: 'Stück' }); }
  removeIngredient(index: number): void { this.editing?.ingredients.splice(index, 1); }
  formatQuantity(quantity: number): string {
    return new Intl.NumberFormat('de-DE', { maximumSignificantDigits: 15 }).format(quantity);
  }
  onIngredientNameChange(ingredient: IngredientDraft): void {
    const food = this.foods.find((item) => item.name.toLocaleLowerCase('de-DE') === ingredient.name.trim().toLocaleLowerCase('de-DE'));
    if (food) ingredient.unit = food.unit;
  }

  readPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const file = input.files[0];
    input.value = '';
    if (file.size > 8 * 1024 * 1024) {
      this.error = 'Das Foto darf höchstens 8 MB groß sein.';
      return;
    }
    this.busy = true;
    this.error = '';
    this.service.recognize(file).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: ({ text }) => this.recognizedText = text,
      error: (error: unknown) => this.error = this.errorMessage(error, 'Das Foto konnte nicht eingelesen werden.'),
    });
  }

  get ingredientSuggestions(): RecipeIngredient[] {
    if (!this.editing) return [];
    const names = new Set(this.editing.ingredients.map((item) => item.name.trim().toLocaleLowerCase('de-DE')));
    const suggestions: RecipeIngredient[] = [];
    for (const line of this.recognizedText.split(/\r?\n/)) {
      const match = line.trim().match(/^(\d+(?:[.,]\d{1,2})?)\s*(kg|g|ml|l|stück|tl|el|prise|packung|becher)\s+(.{1,100})$/iu);
      if (!match) continue;
      const quantity = Number(match[1].replace(',', '.'));
      const unit = this.units.find((item) => item.toLocaleLowerCase('de-DE') === match[2].toLocaleLowerCase('de-DE'));
      const name = match[3].trim();
      const key = name.toLocaleLowerCase('de-DE');
      if (!name || !unit || quantity <= 0 || quantity > 9999 || names.has(key)) continue;
      names.add(key);
      suggestions.push({ name, quantity, unit });
    }
    return suggestions;
  }

  addSuggestions(): void {
    if (!this.editing) return;
    this.editing.ingredients.push(...this.ingredientSuggestions.slice(0, 50 - this.editing.ingredients.length));
  }

  useRecognizedText(): void {
    if (!this.editing || !this.recognizedText) return;
    if (this.editing.instructions && !window.confirm('Die bisherige Zubereitung durch den erkannten Text ersetzen?')) return;
    this.editing.instructions = this.recognizedText;
  }

  saveRecipe(): void {
    if (!this.editing || this.busy) return;
    if (!this.editing.title.trim()) {
      this.error = 'Bitte gib deinem Rezept einen Namen.';
      return;
    }
    const ingredients: RecipeIngredient[] = [];
    for (const item of this.editing.ingredients) {
      if (!item.name.trim() || !item.unit.trim() || item.quantity === null
        || !Number.isFinite(item.quantity) || item.quantity <= 0 || item.quantity > 9999) {
        this.error = 'Bitte für jede Zutat einen Namen, eine Menge und eine Einheit eingeben.';
        return;
      }
      ingredients.push({ name: item.name.trim(), quantity: item.quantity, unit: item.unit.trim() });
    }
    const payload: RecipePayload = { title: this.editing.title.trim(), instructions: this.editing.instructions, ingredients };
    this.busy = true;
    this.error = '';
    this.service.save(payload, this.editingId).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: (saved) => {
        this.recipes = [saved, ...this.recipes.filter((recipe) => recipe.id !== saved.id)]
          .sort((a, b) => a.title.localeCompare(b.title, 'de-DE'));
        this.editing = null;
        this.recognizedText = '';
        this.openId = null;
        this.message = 'Rezept gespeichert.';
      },
      error: (error: unknown) => this.error = this.errorMessage(error, 'Das Rezept konnte nicht gespeichert werden.'),
    });
  }

  deleteRecipe(recipe: Recipe): void {
    if (this.busy || !window.confirm(`„${recipe.title}“ löschen?`)) return;
    this.busy = true;
    this.error = '';
    this.service.delete(recipe.id).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: () => {
        this.recipes = this.recipes.filter((item) => item.id !== recipe.id);
        this.openId = null;
        this.message = 'Rezept gelöscht.';
      },
      error: (error: unknown) => this.error = this.errorMessage(error, 'Das Rezept konnte nicht gelöscht werden.'),
    });
  }

  addToShoppingList(recipe: Recipe): void {
    if (this.busy || !this.selectedIngredients.size) return;
    const items = [...this.selectedIngredients].sort((a, b) => a - b)
      .map((index) => ({ index, ingredient: recipe.ingredients[index] }));
    this.busy = true;
    this.error = '';
    this.message = '';
    this.service.addToShoppingList(recipe.id, items).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: ({ added }) => this.message = `${added} ${added === 1 ? 'Zutat wurde' : 'Zutaten wurden'} zur Einkaufsliste hinzugefügt.`,
      error: (error: unknown) => this.error = this.errorMessage(error, 'Die Zutaten konnten nicht zur Einkaufsliste hinzugefügt werden.'),
    });
  }

  private errorMessage(error: unknown, fallback: string): string {
    console.error(fallback, error);
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string' ? error.error.detail : fallback;
  }
}
