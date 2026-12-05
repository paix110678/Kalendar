import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { Recipe, RecipeIngredient, RecipePayload, RecipesService } from '../../../services/recipes.service';
import { RecipesComponent } from './recipes.component';

describe('RecipesComponent', () => {
  let fixture: ComponentFixture<RecipesComponent>;
  const recipe: Recipe = { id: 1, title: 'Suppe', instructions: 'Kochen.', ingredients: [
    { name: 'Kartoffeln', quantity: 0.5, unit: 'kg' },
    { name: 'Milch', quantity: 1, unit: 'l' },
  ] };
  const list = vi.fn(() => of([recipe]));
  const save = vi.fn((payload: RecipePayload) => of({ id: 2, ...payload }));
  const addToShoppingList = vi.fn((_id: number, items: { index: number; ingredient: RecipeIngredient }[]) => of({ added: items.length }));
  const recognize = vi.fn(() => of({ text: 'Suppe\n200 g Mehl\n1,5 l Milch\n2. Rühren' }));

  beforeEach(async () => {
    vi.clearAllMocks();
    await TestBed.configureTestingModule({
      imports: [RecipesComponent],
      providers: [{ provide: RecipesService, useValue: { list, save, addToShoppingList, recognize } }],
    }).compileComponents();
    fixture = TestBed.createComponent(RecipesComponent);
    fixture.detectChanges();
  });

  it('creates a recipe with shared food suggestions', () => {
    const component = fixture.componentInstance;
    component.newRecipe();
    if (!component.editing) throw new Error('Expected recipe editor');
    component.editing.title = 'Brot';
    component.addIngredient();
    component.editing.ingredients[0].name = 'Milch';
    component.onIngredientNameChange(component.editing.ingredients[0]);
    component.editing.ingredients[0].quantity = 0.25;
    component.saveRecipe();
    expect(save).toHaveBeenCalledWith(expect.objectContaining({
      title: 'Brot', ingredients: [{ name: 'Milch', quantity: 0.25, unit: 'l' }],
    }), null);
    expect(component.recipes.map((item) => item.title)).toEqual(['Brot', 'Suppe']);
  });

  it('reads a photo and lets the user review and accept ingredient suggestions', () => {
    const component = fixture.componentInstance;
    component.newRecipe();
    const input = document.createElement('input');
    input.type = 'file';
    const file = new File(['image'], 'recipe.png', { type: 'image/png' });
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    component.readPhoto(event);
    expect(recognize).toHaveBeenCalledWith(file);
    expect(component.ingredientSuggestions).toEqual([
      { name: 'Mehl', quantity: 200, unit: 'g' },
      { name: 'Milch', quantity: 1.5, unit: 'l' },
    ]);
    expect(component.editing?.ingredients).toEqual([]);
    component.addSuggestions();
    expect(component.editing?.ingredients).toHaveLength(2);
    component.useRecognizedText();
    expect(component.editing?.instructions).toContain('200 g Mehl');
    expect(save).not.toHaveBeenCalled();
  });

  it('offers camera capture and existing image files', () => {
    fixture.componentInstance.newRecipe();
    fixture.detectChanges();
    const inputs = fixture.nativeElement.querySelectorAll('input[type="file"]') as NodeListOf<HTMLInputElement>;
    expect(inputs).toHaveLength(2);
    expect(inputs[0].getAttribute('capture')).toBe('environment');
    expect(inputs[1].hasAttribute('capture')).toBe(false);
    const readPhoto = vi.spyOn(fixture.componentInstance, 'readPhoto');
    inputs[1].dispatchEvent(new Event('change'));
    expect(readPhoto).toHaveBeenCalledOnce();
  });

  it('transfers only checked ingredients with their original snapshot', () => {
    const component = fixture.componentInstance;
    component.toggleRecipe(recipe);
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = false;
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    component.toggleIngredient(0, event);
    component.addToShoppingList(recipe);
    expect(addToShoppingList).toHaveBeenCalledWith(1, [{ index: 1, ingredient: recipe.ingredients[1] }]);
    expect(component.message).toContain('1 Zutat wurde');
  });
});
