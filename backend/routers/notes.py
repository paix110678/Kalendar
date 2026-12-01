from datetime import datetime
import logging
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

import database
from security import AccountContext, require_authenticated

router = APIRouter(prefix="/api/notes", tags=["notes"])
logger = logging.getLogger(__name__)
ENCRYPTION_KEY_FILE = Path(database.get_active_db_file()).parent / ".notes_key"


def _load_or_create_key() -> bytes:
    try:
        key = ENCRYPTION_KEY_FILE.read_bytes().strip()
    except FileNotFoundError:
        ENCRYPTION_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        key = Fernet.generate_key()
        try:
            fd = os.open(ENCRYPTION_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            key = ENCRYPTION_KEY_FILE.read_bytes().strip()
        else:
            with os.fdopen(fd, "wb") as file:
                file.write(key)
    Fernet(key)
    return key


def _create_cipher_suite() -> MultiFernet:
    primary_key = os.environ.get("NOTES_ENCRYPTION_KEY")
    previous_key = os.environ.get("NOTES_PREVIOUS_ENCRYPTION_KEY")
    if previous_key and not primary_key:
        raise ValueError("NOTES_PREVIOUS_ENCRYPTION_KEY requires NOTES_ENCRYPTION_KEY.")
    keys = [Fernet(primary_key.encode() if primary_key else _load_or_create_key())]
    if previous_key:
        keys.append(Fernet(previous_key.encode()))
    return MultiFernet(keys)


cipher_suite = _create_cipher_suite()


class NotePayload(BaseModel):
    title: str
    content: str
    priority: int
    reminder_date: str | None = None
    user_id: int


def _require_owner(actor: AccountContext, user_id: int) -> None:
    if actor.profile_id is None or actor.profile_id != user_id:
        raise HTTPException(status_code=404, detail="Notiz nicht gefunden.")


def _decrypt(value: str, note_id: int) -> str:
    try:
        return cipher_suite.decrypt(value.encode()).decode()
    except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError) as error:
        logger.error("Notiz %s konnte nicht entschlüsselt werden.", note_id)
        raise HTTPException(
            status_code=503,
            detail="Eine Notiz konnte nicht entschlüsselt werden. Bitte prüfe den Verschlüsselungsschlüssel.",
        ) from error


@router.post("/create", status_code=status.HTTP_201_CREATED)
async def create_note(note: NotePayload, actor: AccountContext = Depends(require_authenticated)):
    _require_owner(actor, note.user_id)
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO notes (user_id, title, content, priority, reminder_date, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (note.user_id, cipher_suite.encrypt(note.title.encode()).decode(),
             cipher_suite.encrypt(note.content.encode()).decode(), note.priority, note.reminder_date),
        )
        conn.commit()
        return {
            "id": cursor.lastrowid, "title": note.title, "content": note.content,
            "priority": note.priority, "reminder_date": note.reminder_date, "user_id": note.user_id,
            "created_at": datetime.now().isoformat(), "updated_at": datetime.now().isoformat(),
        }
    finally:
        conn.close()


@router.get("/user/{user_id}")
async def get_user_notes(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    _require_owner(actor, user_id)
    conn = database.get_db_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM notes WHERE user_id = ? ORDER BY priority DESC, created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "id": row["id"], "title": _decrypt(row["title"], row["id"]),
                "content": _decrypt(row["content"], row["id"]), "priority": row["priority"],
                "reminder_date": row["reminder_date"], "user_id": row["user_id"],
                "created_at": row["created_at"], "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()


@router.delete("/{note_id}")
async def delete_note(note_id: int, actor: AccountContext = Depends(require_authenticated)):
    if actor.profile_id is None:
        raise HTTPException(status_code=404, detail="Notiz nicht gefunden.")
    conn = database.get_db_connection()
    try:
        cursor = conn.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, actor.profile_id))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Notiz nicht gefunden.")
        conn.commit()
        return {"status": "deleted"}
    finally:
        conn.close()


@router.put("/{note_id}")
async def update_note(note_id: int, note: NotePayload, actor: AccountContext = Depends(require_authenticated)):
    _require_owner(actor, note.user_id)
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            """
            UPDATE notes
            SET title = ?, content = ?, priority = ?, reminder_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (cipher_suite.encrypt(note.title.encode()).decode(), cipher_suite.encrypt(note.content.encode()).decode(),
             note.priority, note.reminder_date, note_id, actor.profile_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Notiz nicht gefunden.")
        conn.commit()
        return {
            "id": note_id, "title": note.title, "content": note.content,
            "priority": note.priority, "reminder_date": note.reminder_date,
            "user_id": note.user_id, "updated_at": datetime.now().isoformat(),
        }
    finally:
        conn.close()
