import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { ShoppingListItem } from './api.service';

export type RecipeIngredient = Pick<ShoppingListItem, 'name' | 'quantity' | 'unit'>;
export interface RecipePayload {
  title: string;
  instructions: string;
  ingredients: RecipeIngredient[];
}
export interface Recipe extends RecipePayload { id: number; }

@Injectable({ providedIn: 'root' })
export class RecipesService {
  private readonly http = inject(HttpClient);
  private readonly base = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/recipes`
    : '/api/recipes';

  list(): Observable<Recipe[]> { return this.http.get<Recipe[]>(this.base); }
  save(recipe: RecipePayload, id: number | null): Observable<Recipe> {
    return id === null ? this.http.post<Recipe>(this.base, recipe) : this.http.put<Recipe>(`${this.base}/${id}`, recipe);
  }
  delete(id: number): Observable<void> { return this.http.delete<void>(`${this.base}/${id}`); }
  addToShoppingList(id: number, items: { index: number; ingredient: RecipeIngredient }[]): Observable<{ added: number }> {
    return this.http.post<{ added: number }>(`${this.base}/${id}/shopping-list`, { items });
  }
  recognize(image: File): Observable<{ text: string }> {
    return this.http.post<{ text: string }>(`${this.base}/recognize`, image,
      { headers: { 'Content-Type': image.type || 'application/octet-stream' } });
  }
}
