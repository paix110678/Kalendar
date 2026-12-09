from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime, timezone
import database
import family_messages
from security import AccountContext, require_authenticated, require_roles

router = APIRouter(prefix="/api", tags=["Rewards & Admin"])

class RewardCreate(BaseModel):
    title: str
    point_cost: int
    type: str = Field(..., pattern="^(snack|extra_time|cash)$")

class RewardUpdate(BaseModel):
    title: str
    point_cost: int
    type: str = Field(..., pattern="^(snack|extra_time|cash)$")

class RewardClaim(BaseModel):
    user_id: int
    reward_id: int
    command_id: UUID

@router.get("/rewards")
def get_rewards():
    conn = database.get_db_connection()
    rewards = conn.execute("SELECT * FROM rewards").fetchall()
    conn.close()
    return [dict(r) for r in rewards]

@router.post(
    "/rewards",
    dependencies=[Depends(require_roles("admin", "adult"))],
)
def create_reward(payload: RewardCreate):
    conn = database.get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO rewards (title, point_cost, type) VALUES (?, ?, ?)", (payload.title, payload.point_cost, payload.type))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return {"status": "success", "reward_id": new_id}

@router.put(
    "/rewards/{reward_id}",
    dependencies=[Depends(require_roles("admin", "adult"))],
)
def update_reward(reward_id: int, payload: RewardUpdate):
    conn = database.get_db_connection()
    conn.execute("UPDATE rewards SET title = ?, point_cost = ?, type = ? WHERE id = ?", (payload.title, payload.point_cost, payload.type, reward_id))
    conn.commit()
    conn.close()
    return {"status": "success"}

@router.delete(
    "/rewards/{reward_id}",
    dependencies=[Depends(require_roles("admin", "adult"))],
)
def delete_reward(reward_id: int):
    conn = database.get_db_connection()
    conn.execute("DELETE FROM rewards WHERE id = ?", (reward_id,))
    conn.commit()
    conn.close()
    return {"status": "success"}

@router.post("/rewards/claim")
def claim_reward(
    payload: RewardClaim,
    actor: AccountContext = Depends(require_authenticated),
):
    if actor.role == "guest" or (
        actor.role in {"teen", "child"} and actor.profile_id != payload.user_id
    ):
        raise HTTPException(status_code=403, detail="Du kannst nur eigene Belohnungen einlösen.")
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            "SELECT account_id, profile_id, reward_id FROM reward_claims WHERE command_id = ?",
            (str(payload.command_id),),
        ).fetchone()
        if previous is not None:
            if (previous["account_id"] != actor.id or previous["profile_id"] != payload.user_id
                    or previous["reward_id"] != payload.reward_id):
                raise HTTPException(status_code=409, detail="Diese Einlösekennung wurde bereits anders verwendet.")
            current = conn.execute("SELECT current_points FROM users WHERE id = ?", (payload.user_id,)).fetchone()
            if current is None:
                raise HTTPException(status_code=404, detail="Familienmitglied nicht gefunden.")
            return {"status": "success", "remaining_points": current["current_points"]}
        user = conn.execute(
            "SELECT current_points FROM users WHERE id = ?",
            (payload.user_id,),
        ).fetchone()
        reward = conn.execute(
            "SELECT title, point_cost FROM rewards WHERE id = ?",
            (payload.reward_id,),
        ).fetchone()

        if not user or not reward:
            raise HTTPException(status_code=404, detail="Objekt fehlt.")
        if user["current_points"] < reward["point_cost"]:
            raise HTTPException(status_code=400, detail="Mangelnde Sterne!")

        new_points = user["current_points"] - reward["point_cost"]
        conn.execute(
            "UPDATE users SET current_points = ? WHERE id = ?",
            (new_points, payload.user_id),
        )
        claim = conn.execute(
            """INSERT INTO reward_claims (command_id, account_id, profile_id, reward_id, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (str(payload.command_id), actor.id, payload.user_id, payload.reward_id, datetime.now(timezone.utc).isoformat()),
        )
        title = reward["title"]
        if len(title) > 300:
            title = title[:297] + "..."
        family_messages.add_message(
            conn, "reward_claimed", payload.user_id, claim.lastrowid,
            family_messages.MessageContent(
                title="Belohnung eingelöst",
                body=f"„{title}“ wurde für {reward['point_cost']} Sterne eingelöst.",
            ),
        )
        conn.commit()
        return {"status": "success", "remaining_points": new_points}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
