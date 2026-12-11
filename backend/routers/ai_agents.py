from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

import database
from fixed_agents import FIXED_REPORT_AGENT_ID, FIXED_REPORT_AGENT_NAME
from security import AccountContext, require_roles


router = APIRouter(prefix="/api/ai-agents", tags=["AI agents"])
require_adult = require_roles("admin", "adult")


class AgentPayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    system_prompt: str = Field(min_length=1, max_length=10000)

    @field_validator("name", "system_prompt")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Das Feld darf nicht leer sein.")
        return value


@router.get("")
def list_agents(actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        rows = conn.execute(
            "SELECT id, name, system_prompt FROM ai_agents "
            "WHERE id != ? ORDER BY name COLLATE NOCASE, id",
            (FIXED_REPORT_AGENT_ID,),
        ).fetchall()
        fixed = conn.execute(
            "SELECT id, name, system_prompt FROM ai_agents WHERE id = ?",
            (FIXED_REPORT_AGENT_ID,),
        ).fetchone()
        if fixed is None:
            raise HTTPException(status_code=500, detail="Der feste Zeugnis-Agent ist nicht verfügbar.")
        agents = [dict(row) for row in rows]
        agents.insert(0, {**dict(fixed), "fixed": True})
        return agents
    finally:
        conn.close()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_agent(payload: AgentPayload, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "INSERT INTO ai_agents (name, system_prompt) VALUES (?, ?)",
            (payload.name, payload.system_prompt),
        )
        conn.commit()
        return {"id": cursor.lastrowid, **payload.model_dump()}
    finally:
        conn.close()


@router.put("/{agent_id}")
def update_agent(agent_id: int, payload: AgentPayload, actor: AccountContext = Depends(require_adult)):
    if agent_id == FIXED_REPORT_AGENT_ID:
        if payload.name != FIXED_REPORT_AGENT_NAME:
            raise HTTPException(status_code=403, detail="Der Name des festen KI-Agenten kann nicht verändert werden.")
        conn = database.get_db_connection()
        try:
            cursor = conn.execute(
                "UPDATE ai_agents SET system_prompt = ? WHERE id = ?",
                (payload.system_prompt, FIXED_REPORT_AGENT_ID),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Fester KI-Agent nicht gefunden.")
            conn.commit()
            return {
                "id": FIXED_REPORT_AGENT_ID,
                "name": FIXED_REPORT_AGENT_NAME,
                "system_prompt": payload.system_prompt,
                "fixed": True,
            }
        finally:
            conn.close()
    conn = database.get_db_connection()
    try:
        cursor = conn.execute(
            "UPDATE ai_agents SET name = ?, system_prompt = ? WHERE id = ?",
            (payload.name, payload.system_prompt, agent_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="KI-Agent nicht gefunden.")
        conn.commit()
        return {"id": agent_id, **payload.model_dump()}
    finally:
        conn.close()


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(agent_id: int, actor: AccountContext = Depends(require_adult)):
    if agent_id == FIXED_REPORT_AGENT_ID:
        raise HTTPException(status_code=403, detail="Dieser feste KI-Agent kann nicht gelöscht werden.")
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM ai_agents WHERE id = ?", (agent_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="KI-Agent nicht gefunden.")
        conn.execute("UPDATE vocab_settings SET agent_id = NULL WHERE agent_id = ?", (agent_id,))
        conn.execute("DELETE FROM ai_agents WHERE id = ?", (agent_id,))
        conn.commit()
    finally:
        conn.close()


def load_fixed_report_agent_prompt(conn) -> str:
    row = conn.execute(
        "SELECT system_prompt FROM ai_agents WHERE id = ?",
        (FIXED_REPORT_AGENT_ID,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=500, detail="Der feste Zeugnis-Agent ist nicht verfügbar.")
    return row["system_prompt"]
