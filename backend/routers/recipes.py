import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, TypeAdapter, ValidationError, field_validator

import database
from ocr import recognize_image
from routers.shopping_list import ShoppingListItemPayload
from security import AccountContext, require_authenticated

router = APIRouter(prefix="/api/recipes", tags=["Recipes"])
logger = logging.getLogger(__name__)
ingredients_adapter = TypeAdapter(list[ShoppingListItemPayload])


class RecipePayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    instructions: str = Field(default="", max_length=30000)
    ingredients: list[ShoppingListItemPayload] = Field(default_factory=list, max_length=50)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Titel darf nicht leer sein.")
        return value


class SelectedIngredient(BaseModel):
    index: int = Field(..., ge=0)
    ingredient: ShoppingListItemPayload


class IngredientSelection(BaseModel):
    items: list[SelectedIngredient] = Field(..., min_length=1, max_length=50)

    @field_validator("items")
    @classmethod
    def validate_items(cls, values: list[SelectedIngredient]) -> list[SelectedIngredient]:
        if len({item.index for item in values}) != len(values):
            raise ValueError("Ungültige Zutatenauswahl.")
        return values


def serialize_recipe(row):
    try:
        ingredients = ingredients_adapter.validate_json(row["ingredients_json"])
    except (ValidationError, ValueError):
        logger.error("Zutaten eines Rezepts konnten nicht gelesen werden.")
        raise HTTPException(status_code=500, detail="Das Rezept konnte nicht gelesen werden.")
    return {
        "id": row["id"],
        "title": row["title"],
        "instructions": row["instructions"],
        "ingredients": [item.model_dump() for item in ingredients],
    }


@router.get("")
def list_recipes(actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM recipes ORDER BY title COLLATE NOCASE, id").fetchall()
        return [serialize_recipe(row) for row in rows]
    finally:
        conn.close()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_recipe(payload: RecipePayload, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "INSERT INTO recipes (title, instructions, ingredients_json) VALUES (?, ?, ?)",
            (payload.title, payload.instructions, json.dumps([item.model_dump() for item in payload.ingredients], ensure_ascii=False)),
        )
        conn.commit()
        return {"id": cursor.lastrowid, **payload.model_dump()}
    finally:
        conn.close()


@router.put("/{recipe_id}")
def update_recipe(recipe_id: int, payload: RecipePayload, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "UPDATE recipes SET title = ?, instructions = ?, ingredients_json = ? WHERE id = ?",
            (payload.title, payload.instructions, json.dumps([item.model_dump() for item in payload.ingredients], ensure_ascii=False), recipe_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Rezept nicht gefunden.")
        conn.commit()
        return {"id": recipe_id, **payload.model_dump()}
    finally:
        conn.close()


@router.delete("/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recipe(recipe_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Rezept nicht gefunden.")
        conn.commit()
    finally:
        conn.close()


@router.post("/{recipe_id}/shopping-list", status_code=status.HTTP_201_CREATED)
def add_ingredients_to_shopping_list(recipe_id: int, selection: IngredientSelection,
                                     actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Rezept nicht gefunden.")
        ingredients = serialize_recipe(row)["ingredients"]
        if any(item.index >= len(ingredients) or ingredients[item.index] != item.ingredient.model_dump()
               for item in selection.items):
            raise HTTPException(status_code=409, detail="Das Rezept wurde geändert. Bitte neu laden.")
        selected = [ingredients[item.index] for item in selection.items]
        conn.executemany(
            "INSERT INTO shopping_list_items (name, quantity, unit) VALUES (?, ?, ?)",
            [(item["name"], item["quantity"], item["unit"]) for item in selected],
        )
        conn.commit()
        return {"added": len(selected)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/recognize")
async def recognize_recipe(request: Request, actor: AccountContext = Depends(require_authenticated)):
    return await recognize_image(request)
