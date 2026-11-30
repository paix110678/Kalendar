import logging
from datetime import date
from typing import Literal

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator

import auth_database
import database
from ocr import recognize_image
from private_data import private_data_cipher
from routers.school import check_school_access
from security import AccountContext, require_authenticated

router = APIRouter(prefix="/api/sport", tags=["Sport"])
logger = logging.getLogger(__name__)


class SportMetric(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    value: float = Field(..., ge=-1_000_000_000, le=1_000_000_000, allow_inf_nan=False)
    unit: str = Field(default="", max_length=30)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Bezeichnung darf nicht leer sein.")
        return value


class SportEntry(BaseModel):
    date: date
    source: str = Field(default="", max_length=100)
    recognized_text: str = Field(default="", max_length=30000)
    metrics: list[SportMetric] = Field(..., min_length=1, max_length=50)


class SportGoal(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=2000)
    achieved: bool = False

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Ziel darf nicht leer sein.")
        return value


def check_access(actor: AccountContext, account_id: int) -> None:
    if actor.role == "guest":
        raise HTTPException(status_code=404, detail="Konto nicht gefunden.")
    if actor.id == account_id:
        return
    if actor.role in {"admin", "adult"}:
        conn = auth_database.get_auth_connection()
        try:
            child = conn.execute(
                """SELECT 1 FROM accounts WHERE id = ? AND family_id = ?
                   AND role IN ('child', 'teen') AND is_active = 1""",
                (account_id, actor.family_id),
            ).fetchone()
        finally:
            conn.close()
        if child:
            return
    raise HTTPException(status_code=404, detail="Konto nicht gefunden.")


@router.get("/people")
def list_people(actor: AccountContext = Depends(require_authenticated)):
    if actor.role == "guest":
        return []
    people = []
    if actor.role in {"admin", "adult"}:
        people.append({"type": "account", "id": actor.id, "name": actor.display_name})
    conn = database.get_db_connection()
    try:
        if actor.role in {"admin", "adult"}:
            children = conn.execute(
                """SELECT id, name FROM users WHERE role IN ('child_10', 'child_14')
                   AND is_active = 1 ORDER BY name, id"""
            ).fetchall()
        else:
            children = conn.execute(
                """SELECT id, name FROM users WHERE id = ? AND role IN ('child_10', 'child_14')
                   AND is_active = 1""", (actor.profile_id,)
            ).fetchall()
        people.extend({"type": "profile", "id": row["id"], "name": row["name"]} for row in children)
    finally:
        conn.close()
    return people


def prepare_profile(conn, actor: AccountContext, user_id: int) -> None:
    check_school_access(conn, actor, user_id)
    if not auth_database.AUTH_DB_FILE.is_file():
        raise HTTPException(status_code=503, detail="Die Kontodaten sind nicht verfügbar.")
    conn.execute("ATTACH DATABASE ? AS sport_auth", (str(auth_database.AUTH_DB_FILE),))
    conn.execute("BEGIN IMMEDIATE")
    try:
        check_school_access(conn, actor, user_id)
        account = conn.execute(
            """SELECT id FROM sport_auth.accounts
               WHERE family_id = ? AND profile_id = ? AND role IN ('child', 'teen')""",
            (actor.family_id, user_id),
        ).fetchone()
        if account:
            conn.execute(
                """INSERT INTO sport_profile_items (family_id, user_id, kind, encrypted_data)
                   SELECT family_id, ?, kind, encrypted_data FROM sport_items
                   WHERE family_id = ? AND account_id = ?""",
                (user_id, actor.family_id, account["id"]),
            )
            conn.execute(
                "DELETE FROM sport_items WHERE family_id = ? AND account_id = ?",
                (actor.family_id, account["id"]),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def open_owner(actor: AccountContext, owner_id: int, profile: bool):
    conn = database.get_db_connection()
    try:
        if profile:
            prepare_profile(conn, actor, owner_id)
        else:
            check_access(actor, owner_id)
        return conn
    except Exception:
        conn.close()
        raise


def list_items(account_id: int, kind: Literal["entry", "goal"], actor: AccountContext, profile: bool = False):
    model = SportEntry if kind == "entry" else SportGoal
    conn = open_owner(actor, account_id, profile)
    table, owner = ("sport_profile_items", "user_id") if profile else ("sport_items", "account_id")
    try:
        cipher = private_data_cipher()
        rows = conn.execute(
            f"""SELECT id, encrypted_data FROM {table}
               WHERE family_id = ? AND {owner} = ? AND kind = ? ORDER BY id DESC""",
            (actor.family_id, account_id, kind),
        ).fetchall()
        items = []
        for row in rows:
            try:
                data = model.model_validate_json(cipher.decrypt(row["encrypted_data"].encode("ascii")))
            except (InvalidToken, ValueError):
                logger.error("Sportdaten konnten nicht entschlüsselt werden.")
                raise HTTPException(status_code=500, detail="Sportdaten konnten nicht entschlüsselt werden.")
            items.append({"id": row["id"], **data.model_dump(mode="json")})
        return items
    finally:
        conn.close()


def save_item(account_id: int, kind: Literal["entry", "goal"], payload: SportEntry | SportGoal,
              actor: AccountContext, item_id: int | None = None, profile: bool = False):
    conn = open_owner(actor, account_id, profile)
    table, owner = ("sport_profile_items", "user_id") if profile else ("sport_items", "account_id")
    try:
        encrypted = private_data_cipher().encrypt(payload.model_dump_json().encode("utf-8")).decode("ascii")
        if item_id is None:
            cursor = conn.execute(
                f"INSERT INTO {table} (family_id, {owner}, kind, encrypted_data) VALUES (?, ?, ?, ?)",
                (actor.family_id, account_id, kind, encrypted),
            )
            item_id = cursor.lastrowid
        else:
            cursor = conn.execute(
                f"""UPDATE {table} SET encrypted_data = ?
                   WHERE id = ? AND family_id = ? AND {owner} = ? AND kind = ?""",
                (encrypted, item_id, actor.family_id, account_id, kind),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Eintrag nicht gefunden.")
        conn.commit()
        return {"id": item_id, **payload.model_dump(mode="json")}
    finally:
        conn.close()


def delete_item(account_id: int, kind: Literal["entry", "goal"], item_id: int, actor: AccountContext,
                profile: bool = False):
    conn = open_owner(actor, account_id, profile)
    table, owner = ("sport_profile_items", "user_id") if profile else ("sport_items", "account_id")
    try:
        cursor = conn.execute(
            f"DELETE FROM {table} WHERE id = ? AND family_id = ? AND {owner} = ? AND kind = ?",
            (item_id, actor.family_id, account_id, kind),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Eintrag nicht gefunden.")
        conn.commit()
    finally:
        conn.close()


@router.get("/accounts/{account_id}/entries")
def get_entries(account_id: int, actor: AccountContext = Depends(require_authenticated)):
    return list_items(account_id, "entry", actor)


@router.post("/accounts/{account_id}/entries", status_code=status.HTTP_201_CREATED)
def create_entry(account_id: int, payload: SportEntry, actor: AccountContext = Depends(require_authenticated)):
    return save_item(account_id, "entry", payload, actor)


@router.put("/accounts/{account_id}/entries/{item_id}")
def update_entry(account_id: int, item_id: int, payload: SportEntry, actor: AccountContext = Depends(require_authenticated)):
    return save_item(account_id, "entry", payload, actor, item_id)


@router.delete("/accounts/{account_id}/entries/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(account_id: int, item_id: int, actor: AccountContext = Depends(require_authenticated)):
    delete_item(account_id, "entry", item_id, actor)


@router.get("/accounts/{account_id}/goals")
def get_goals(account_id: int, actor: AccountContext = Depends(require_authenticated)):
    return list_items(account_id, "goal", actor)


@router.post("/accounts/{account_id}/goals", status_code=status.HTTP_201_CREATED)
def create_goal(account_id: int, payload: SportGoal, actor: AccountContext = Depends(require_authenticated)):
    return save_item(account_id, "goal", payload, actor)


@router.put("/accounts/{account_id}/goals/{item_id}")
def update_goal(account_id: int, item_id: int, payload: SportGoal, actor: AccountContext = Depends(require_authenticated)):
    return save_item(account_id, "goal", payload, actor, item_id)


@router.delete("/accounts/{account_id}/goals/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_goal(account_id: int, item_id: int, actor: AccountContext = Depends(require_authenticated)):
    delete_item(account_id, "goal", item_id, actor)


@router.post("/accounts/{account_id}/recognize")
async def recognize(account_id: int, request: Request, actor: AccountContext = Depends(require_authenticated)):
    check_access(actor, account_id)
    private_data_cipher()
    return await recognize_image(request)


@router.get("/profiles/{user_id}/entries")
def get_profile_entries(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    return list_items(user_id, "entry", actor, profile=True)


@router.post("/profiles/{user_id}/entries", status_code=status.HTTP_201_CREATED)
def create_profile_entry(user_id: int, payload: SportEntry, actor: AccountContext = Depends(require_authenticated)):
    return save_item(user_id, "entry", payload, actor, profile=True)


@router.put("/profiles/{user_id}/entries/{item_id}")
def update_profile_entry(user_id: int, item_id: int, payload: SportEntry, actor: AccountContext = Depends(require_authenticated)):
    return save_item(user_id, "entry", payload, actor, item_id, profile=True)


@router.delete("/profiles/{user_id}/entries/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile_entry(user_id: int, item_id: int, actor: AccountContext = Depends(require_authenticated)):
    delete_item(user_id, "entry", item_id, actor, profile=True)


@router.get("/profiles/{user_id}/goals")
def get_profile_goals(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    return list_items(user_id, "goal", actor, profile=True)


@router.post("/profiles/{user_id}/goals", status_code=status.HTTP_201_CREATED)
def create_profile_goal(user_id: int, payload: SportGoal, actor: AccountContext = Depends(require_authenticated)):
    return save_item(user_id, "goal", payload, actor, profile=True)


@router.put("/profiles/{user_id}/goals/{item_id}")
def update_profile_goal(user_id: int, item_id: int, payload: SportGoal, actor: AccountContext = Depends(require_authenticated)):
    return save_item(user_id, "goal", payload, actor, item_id, profile=True)


@router.delete("/profiles/{user_id}/goals/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile_goal(user_id: int, item_id: int, actor: AccountContext = Depends(require_authenticated)):
    delete_item(user_id, "goal", item_id, actor, profile=True)


@router.post("/profiles/{user_id}/recognize")
async def recognize_profile(user_id: int, request: Request, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_school_access(conn, actor, user_id)
        private_data_cipher()
    finally:
        conn.close()
    return await recognize_image(request)
