import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

import database
from security import AccountContext, require_authenticated

router = APIRouter(prefix="/api/shopping-list", tags=["Shopping List"])


class ShoppingListItemPayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    quantity: float = Field(..., gt=0, le=9999)
    unit: str = Field(..., min_length=1, max_length=20)

    @field_validator("name", "unit")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("Dieses Feld darf nicht leer sein.")
        return text


class ShoppingListItemChecked(BaseModel):
    checked: bool


class ShoppingListSave(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=10000)

    @field_validator("ids")
    @classmethod
    def validate_ids(cls, values: list[int]) -> list[int]:
        if any(value <= 0 for value in values) or len(set(values)) != len(values):
            raise ValueError("Ungültige Artikelauswahl.")
        return values


def serialize_item(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "quantity": row["quantity"],
        "unit": row["unit"],
        "checked": bool(row["checked"]),
        "created_at": row["created_at"],
    }


@router.get("")
def list_shopping_items(actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM shopping_list_items ORDER BY id"
        ).fetchall()
        return [serialize_item(row) for row in rows]
    finally:
        conn.close()


@router.post("/save")
def save_shopping_list(
    payload: ShoppingListSave,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        removed = 0
        for item_id in payload.ids:
            removed += conn.execute(
                "DELETE FROM shopping_list_items WHERE id = ? AND checked = 1", (item_id,)
            ).rowcount
        rows = conn.execute("SELECT * FROM shopping_list_items ORDER BY id").fetchall()
        conn.commit()
        return {"removed": removed, "items": [serialize_item(row) for row in rows]}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_shopping_item(
    payload: ShoppingListItemPayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO shopping_list_items (name, quantity, unit)
            VALUES (?, ?, ?)
            """,
            (payload.name, payload.quantity, payload.unit),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM shopping_list_items WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return serialize_item(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.put("/{item_id}/checked")
def update_shopping_item_checked(
    item_id: int,
    payload: ShoppingListItemChecked,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "UPDATE shopping_list_items SET checked = ? WHERE id = ?",
            (int(payload.checked), item_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Artikel nicht gefunden.")
        conn.commit()
        row = conn.execute(
            "SELECT * FROM shopping_list_items WHERE id = ?",
            (item_id,),
        ).fetchone()
        return serialize_item(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shopping_item(
    item_id: int,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "DELETE FROM shopping_list_items WHERE id = ?",
            (item_id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Artikel nicht gefunden.")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
