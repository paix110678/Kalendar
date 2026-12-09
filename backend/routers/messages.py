from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, Response

import database
import family_messages
from security import AccountContext, require_roles


router = APIRouter(prefix="/api/messages", tags=["Family messages"])
require_adult = require_roles("admin", "adult")
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@router.get("")
def list_messages(
    status_filter: Literal["open", "acknowledged"] = Query(default="open", alias="status"),
    cursor: int | None = Query(default=None, gt=0),
    limit: int = Query(default=25, ge=1, le=50),
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN")
        open_count = conn.execute(
            """SELECT COUNT(*) FROM family_messages m
               WHERE NOT EXISTS (SELECT 1 FROM family_message_acknowledgements a
                                 WHERE a.message_id = m.id AND a.account_id = ?)""",
            (actor.id,),
        ).fetchone()[0]
        predicate = "a.account_id IS NULL" if status_filter == "open" else "a.account_id IS NOT NULL"
        rows = conn.execute(
            f"""SELECT m.id, m.type, m.profile_id, u.name AS profile_name, m.encrypted_content,
                       m.created_at, a.acknowledged_at
                FROM family_messages m JOIN users u ON u.id = m.profile_id
                LEFT JOIN family_message_acknowledgements a
                ON a.message_id = m.id AND a.account_id = ?
                WHERE {predicate} AND (? IS NULL OR m.id < ?)
                ORDER BY m.id DESC LIMIT ?""",
            (actor.id, cursor, cursor, limit + 1),
        ).fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        items = [
            {"id": row["id"], "type": row["type"], "profile_id": row["profile_id"], "profile_name": row["profile_name"],
             "created_at": row["created_at"], "acknowledged_at": row["acknowledged_at"],
             **family_messages.read_content(row["encrypted_content"]).model_dump()}
            for row in rows
        ]
        return JSONResponse(
            {"items": items, "next_cursor": rows[-1]["id"] if has_more else None, "open_count": open_count},
            headers=NO_STORE,
        )
    finally:
        conn.close()


@router.post("/{message_id}/acknowledge", status_code=status.HTTP_204_NO_CONTENT)
def acknowledge_message(message_id: int, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM family_messages WHERE id = ?", (message_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Nachricht nicht gefunden.")
        conn.execute(
            """INSERT INTO family_message_acknowledgements (message_id, account_id, acknowledged_at)
               VALUES (?, ?, ?) ON CONFLICT(message_id, account_id) DO NOTHING""",
            (message_id, actor.id, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        return Response(status_code=204, headers=NO_STORE)
    finally:
        conn.close()
