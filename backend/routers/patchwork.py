from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
import logging
import os
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator

import auth_database
import database
from routers import auth
from security import AccountContext, consume_rate_limit, require_authenticated, require_roles

router = APIRouter(prefix="/api/patchwork", tags=["Patchwork"])
logger = logging.getLogger(__name__)


class ShareCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    profile_ids: list[int] = Field(max_length=100)
    permission: Literal["read", "write"]
    individual: bool = False
    mutual_names: bool = False
    all_member_names: bool = False

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not auth._EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Bitte eine gültige E-Mail-Adresse eingeben.")
        return value


class SharedBlock(BaseModel):
    profile_id: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=100)
    day_of_week: Literal["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    start_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    end_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    type: str = Field(min_length=1, max_length=50)


class ShareVisibility(BaseModel):
    visible: bool


class ProfileVisibility(BaseModel):
    visible: bool
    color_code: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class ProfileRequestDecision(BaseModel):
    allow: bool


class ShareAcceptance(BaseModel):
    mutual_names: bool = False
    all_member_names: bool = False


def _approved(conn, share_id: int, family_id: str) -> bool:
    individual = conn.execute(
        "SELECT individual FROM patchwork_shares WHERE id = ?", (share_id,)
    ).fetchone()
    if individual and individual["individual"]:
        return True
    return conn.execute(
        """SELECT EXISTS (
               SELECT 1 FROM accounts a
               WHERE a.family_id = ? AND a.role IN ('admin', 'adult') AND a.is_active = 1
           ) AND NOT EXISTS (
               SELECT 1 FROM accounts a
               WHERE a.family_id = ? AND a.role IN ('admin', 'adult')
                 AND a.is_active = 1
                 AND NOT EXISTS (
                     SELECT 1 FROM patchwork_share_approvals p
                     WHERE p.share_id = ? AND p.account_id = a.id
                 )
           ) AS approved""",
        (family_id, family_id, share_id),
    ).fetchone()["approved"] == 1


def _individual_approved_ids(conn, share_id: int, family_id: str) -> set[int]:
    requests = conn.execute(
        """SELECT profile_id, approved_by, owner_account_id FROM patchwork_profile_requests
           WHERE share_id = ? AND status = 'approved'""",
        (share_id,),
    ).fetchall()
    approved = set()
    for request in requests:
        owner = conn.execute(
            "SELECT id FROM accounts WHERE family_id = ? AND profile_id = ?",
            (family_id, request["profile_id"]),
        ).fetchone()
        approver = conn.execute(
            """SELECT id, role, profile_id FROM accounts
               WHERE id = ? AND family_id = ? AND is_active = 1 AND email_verified = 1""",
            (request["approved_by"], family_id),
        ).fetchone()
        if approver is None:
            continue
        if (owner["id"] if owner else None) != request["owner_account_id"]:
            continue
        if owner is not None:
            if owner["id"] == approver["id"] and approver["profile_id"] == request["profile_id"]:
                approved.add(request["profile_id"])
        elif approver["role"] in ("admin", "adult"):
            approved.add(request["profile_id"])
    return approved


@router.post("/shares", status_code=status.HTTP_201_CREATED)
def create_share(payload: ShareCreate, actor: AccountContext = Depends(require_roles("admin", "adult"))):
    consume_rate_limit(f"patchwork-invite:{actor.id}", 30, 3600)
    profile_ids = set(payload.profile_ids)
    if payload.mutual_names and not payload.individual:
        raise HTTPException(status_code=422, detail="Gegenseitige Namenssichtbarkeit benötigt eine Familieneinladung.")
    if payload.all_member_names and not payload.mutual_names:
        raise HTTPException(status_code=422, detail="Alle Mitgliedsnamen benötigen gegenseitige Namenssichtbarkeit.")
    if payload.individual:
        if profile_ids or payload.permission != "read":
            raise HTTPException(status_code=422, detail="Bei persönlichen Anfragen werden Mitglieder später ausgewählt.")
    elif not profile_ids:
        raise HTTPException(status_code=422, detail="Bitte mindestens ein Familienmitglied auswählen.")
    conn = auth_database.get_auth_connection()
    invitation_id = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        calendar = database.get_db_connection(actor.db_file)
        try:
            available = {row["id"] for row in calendar.execute("SELECT id FROM users")}
        finally:
            calendar.close()
        if not profile_ids.issubset(available):
            raise HTTPException(status_code=422, detail="Ein Familienmitglied ist nicht verfügbar.")
        target = conn.execute(
            "SELECT id, family_id, role, is_active, email_verified FROM accounts WHERE email = ? COLLATE NOCASE",
            (payload.email,),
        ).fetchone()
        if target is None:
            if not auth._smtp_configured():
                raise HTTPException(status_code=503, detail="E-Mail-Versand muss vor dem Einladen konfiguriert werden.")
            now = datetime.now(timezone.utc)
            cursor = conn.execute(
                """INSERT INTO patchwork_invitations
                   (source_family_id, email, created_by, permission, created_at, expires_at,
                    individual, mutual_names, all_member_names)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (actor.family_id, payload.email, actor.id, payload.permission,
                 now.isoformat(), (now + timedelta(days=7)).isoformat(), int(payload.individual),
                 int(payload.mutual_names), int(payload.all_member_names)),
            )
            invitation_id = cursor.lastrowid
            conn.executemany(
                "INSERT INTO patchwork_invitation_profiles (invitation_id, profile_id, allow_legacy) VALUES (?, ?, 1)",
                [(invitation_id, profile_id) for profile_id in sorted(profile_ids)],
            )
            conn.commit()
        elif (target["family_id"] == actor.family_id or target["role"] not in ("admin", "adult")
              or not target["is_active"] or not target["email_verified"]):
            raise HTTPException(
                status_code=404,
                detail="Kein aktives erwachsenes Konto einer anderen Familie gefunden.",
            )
        else:
            cursor = conn.execute(
                """INSERT INTO patchwork_shares
                   (source_family_id, target_account_id, created_by, permission, created_at,
                    individual, mutual_names, all_member_names)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (actor.family_id, target["id"], actor.id, payload.permission,
                 datetime.now(timezone.utc).isoformat(), int(payload.individual),
                 int(payload.mutual_names), int(payload.all_member_names)),
            )
            share_id = cursor.lastrowid
            conn.executemany(
                "INSERT INTO patchwork_share_profiles (share_id, profile_id, allow_legacy) VALUES (?, ?, 1)",
                [(share_id, profile_id) for profile_id in sorted(profile_ids)],
            )
            conn.execute(
                "INSERT INTO patchwork_share_approvals (share_id, account_id) VALUES (?, ?)",
                (share_id, actor.id),
            )
            conn.commit()
            return {"id": share_id, "pending_registration": False}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    try:
        base_url = os.environ.get("KALENDAR_PUBLIC_URL", "http://localhost:4200").rstrip("/")
        if payload.individual:
            names_description = (
                "Nach Annahme sehen beide Konten die Namen aller Mitglieder der jeweils anderen Familie. "
                if payload.all_member_names else
                "Nach Annahme sehen beide Konten die Namen der Familienmitglieder, die früher nicht ausgeblendet waren. "
                if payload.mutual_names else ""
            )
            email_body = (
                "Du wurdest zu einem Familienkalender eingeladen. Registriere ein eigenes Familienkonto "
                f"mit dieser E-Mail-Adresse: {base_url}/?flow=register\n\n"
                f"{names_description}Nach Bestätigung der E-Mail und Anmeldung kannst du die Einladung in deinen Kontodetails "
                "annehmen und für einzelne Familienmitglieder deren Kalender anfragen."
            )
        else:
            email_body = (
                "Du wurdest zu einer Kalenderfreigabe eingeladen. Registriere ein eigenes Familienkonto "
                f"mit dieser E-Mail-Adresse: {base_url}/?flow=register\n\n"
                "Nach Bestätigung der E-Mail und Anmeldung findest du die Freigabe in deinen Kontodetails. "
                "Die Einladung gilt sieben Tage; die Freigabe benötigt die Zustimmung der Familie und deine Annahme."
            )
        auth._send_email(
            payload.email, "Einladung zum Patchwork-Kalender",
            email_body,
        )
    except Exception:
        conn = auth_database.get_auth_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT share_id FROM patchwork_invitations WHERE id = ?", (invitation_id,)).fetchone()
            if row and row["share_id"] is not None:
                conn.execute("UPDATE patchwork_shares SET revoked = 1 WHERE id = ?", (row["share_id"],))
            conn.execute("UPDATE patchwork_invitations SET revoked = 1 WHERE id = ?", (invitation_id,))
            conn.commit()
        finally:
            conn.close()
        raise
    return {"id": invitation_id, "pending_registration": True}


@router.get("/invitations")
def list_invitations(actor: AccountContext = Depends(require_roles("admin", "adult"))):
    conn = auth_database.get_auth_connection()
    try:
        rows = conn.execute(
            """SELECT id, email, permission, expires_at, individual, mutual_names, all_member_names FROM patchwork_invitations
               WHERE source_family_id = ? AND revoked = 0 AND activated = 0 AND expires_at > ?
               ORDER BY id DESC""",
            (actor.family_id, datetime.now(timezone.utc).isoformat()),
        ).fetchall()
        return [
            {**{key: row[key] for key in ("id", "email", "permission", "expires_at")},
             **({"individual": True} if row["individual"] else {}),
             **({"mutual_names": True} if row["mutual_names"] else {}),
             **({"all_member_names": True} if row["all_member_names"] else {}),
             "profile_ids": [p["profile_id"] for p in conn.execute(
                "SELECT profile_id FROM patchwork_invitation_profiles WHERE invitation_id = ? ORDER BY profile_id",
                (row["id"],),
            )]}
            for row in rows
        ]
    finally:
        conn.close()


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(invitation_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))):
    conn = auth_database.get_auth_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        invitation = conn.execute(
            """SELECT share_id FROM patchwork_invitations
               WHERE id = ? AND source_family_id = ? AND revoked = 0""",
            (invitation_id, actor.family_id),
        ).fetchone()
        if invitation is None:
            raise HTTPException(status_code=404, detail="Einladung nicht gefunden.")
        if invitation["share_id"] is not None:
            conn.execute("UPDATE patchwork_shares SET revoked = 1 WHERE id = ?", (invitation["share_id"],))
        conn.execute("UPDATE patchwork_invitations SET revoked = 1 WHERE id = ?", (invitation_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _activate_invitations(conn, actor: AccountContext) -> None:
    now = datetime.now(timezone.utc).isoformat()
    invitations = conn.execute(
        """SELECT i.* FROM patchwork_invitations i
           JOIN accounts creator ON creator.id = i.created_by AND creator.family_id = i.source_family_id
           JOIN accounts recipient ON recipient.id = ? AND recipient.email = i.email COLLATE NOCASE
           WHERE i.revoked = 0 AND i.activated = 0 AND i.expires_at > ?
             AND i.source_family_id <> recipient.family_id
             AND creator.is_active = 1 AND creator.email_verified = 1 AND creator.role IN ('admin', 'adult')
             AND recipient.is_active = 1 AND recipient.email_verified = 1
             AND recipient.role IN ('admin', 'adult')""",
        (actor.id, now),
    ).fetchall()
    for invitation in invitations:
        cursor = conn.execute(
            """INSERT INTO patchwork_shares
               (source_family_id, target_account_id, created_by, permission, created_at,
                individual, mutual_names, all_member_names)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (invitation["source_family_id"], actor.id, invitation["created_by"],
             invitation["permission"], now, invitation["individual"], invitation["mutual_names"],
             invitation["all_member_names"]),
        )
        share_id = cursor.lastrowid
        conn.execute(
            """INSERT INTO patchwork_share_profiles (share_id, profile_id, allow_legacy)
               SELECT ?, profile_id, allow_legacy FROM patchwork_invitation_profiles WHERE invitation_id = ?""",
            (share_id, invitation["id"]),
        )
        conn.execute(
            "INSERT INTO patchwork_share_approvals (share_id, account_id) VALUES (?, ?)",
            (share_id, invitation["created_by"]),
        )
        conn.execute(
            "UPDATE patchwork_invitations SET share_id = ?, activated = 1 WHERE id = ?",
            (share_id, invitation["id"]),
        )


@router.get("/shares")
def list_shares(actor: AccountContext = Depends(require_roles("admin", "adult"))):
    conn = auth_database.get_auth_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        _activate_invitations(conn, actor)
        rows = conn.execute(
            """SELECT s.*, f.name AS family_name, a.email AS target_email
               FROM patchwork_shares s
               JOIN families f ON f.id = s.source_family_id
               JOIN accounts a ON a.id = s.target_account_id
               WHERE s.revoked = 0 AND (s.source_family_id = ? OR s.target_account_id = ?)
                 AND (s.reverse_of_share_id IS NULL OR EXISTS (
                     SELECT 1 FROM patchwork_shares parent
                     JOIN accounts original_recipient ON original_recipient.id = parent.target_account_id
                     WHERE parent.id = s.reverse_of_share_id AND parent.revoked = 0
                       AND parent.accepted = 1 AND parent.mutual_names = 1
                       AND parent.created_by = s.target_account_id AND parent.target_account_id = s.created_by
                       AND parent.source_family_id = (SELECT family_id FROM accounts WHERE id = s.target_account_id)
                       AND original_recipient.family_id = s.source_family_id
                       AND original_recipient.is_active = 1 AND original_recipient.email_verified = 1
                       AND original_recipient.role IN ('admin', 'adult')
                 ))
               ORDER BY s.id DESC""",
            (actor.family_id, actor.id),
        ).fetchall()
        result = []
        active_profiles_by_family: dict[str, dict[int, tuple[str, bool]]] = {}
        for row in rows:
            outgoing = row["source_family_id"] == actor.family_id
            approved = bool(_approved(conn, row["id"], row["source_family_id"]))
            own_approval = conn.execute(
                "SELECT 1 FROM patchwork_share_approvals WHERE share_id = ? AND account_id = ?",
                (row["id"], actor.id),
            ).fetchone() is not None
            profile_ids = []
            legacy_allowed_ids: set[int] = set()
            profile_names = []
            active_profile_ids = []
            profile_names_available = True
            if outgoing or approved:
                profiles = conn.execute(
                    "SELECT profile_id, allow_legacy FROM patchwork_share_profiles WHERE share_id = ? ORDER BY profile_id",
                    (row["id"],),
                ).fetchall()
                profile_ids = [profile["profile_id"] for profile in profiles]
                legacy_allowed_ids = {profile["profile_id"] for profile in profiles if profile["allow_legacy"]}
                if row["individual"]:
                    valid_ids = _individual_approved_ids(conn, row["id"], row["source_family_id"])
                    profile_ids = [profile_id for profile_id in profile_ids if profile_id in valid_ids]
            if not outgoing and approved:
                family_id = row["source_family_id"]
                names = active_profiles_by_family.get(family_id)
                if names is None:
                    family = conn.execute(
                        "SELECT db_key FROM families WHERE id = ?", (family_id,)
                    ).fetchone()
                    path = auth_database.get_family_db_path(family["db_key"])
                    if not path.is_file():
                        profile_names_available = False
                    else:
                        try:
                            calendar = database.get_db_connection(path)
                            try:
                                names = {profile["id"]: (profile["name"], bool(profile["is_active"])) for profile in calendar.execute(
                                    "SELECT id, name, is_active FROM users"
                                )}
                            finally:
                                calendar.close()
                            active_profiles_by_family[family_id] = names
                        except (OSError, sqlite3.Error):
                            names = None
                            profile_names_available = False
                if names is not None:
                    active_profile_ids = [
                        profile_id for profile_id in profile_ids
                        if profile_id in names and (names[profile_id][1] or profile_id in legacy_allowed_ids)
                    ]
                    profile_names = [names[profile_id][0] for profile_id in active_profile_ids]
                if not profile_names_available:
                    logger.warning("Familienmitglieder für Freigabe %s konnten nicht geladen werden.", row["id"])
            serialized = {
                "id": row["id"], "outgoing": outgoing, "family_name": row["family_name"],
                "target_email": row["target_email"] if outgoing else None,
                "permission": row["permission"], "accepted": bool(row["accepted"]),
                "visible": not bool(row["hidden"]),
                "approved": approved, "own_approval": own_approval, "profile_ids": profile_ids,
                "profile_names": profile_names,
                "active_profile_ids": active_profile_ids,
                "profile_names_available": profile_names_available,
            }
            if row["individual"]:
                serialized["individual"] = True
            if row["reverse_of_share_id"] is not None:
                serialized["reverse_of_share_id"] = row["reverse_of_share_id"]
            if row["mutual_names"]:
                serialized["mutual_names"] = True
                if outgoing and row["created_by"] == actor.id:
                    serialized["can_view_invited_family"] = True
            if row["all_member_names"]:
                serialized["all_member_names"] = True
            result.append(serialized)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/shares/{share_id}/approve")
def approve_share(share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))):
    conn = auth_database.get_auth_connection()
    try:
        share = conn.execute(
            "SELECT id FROM patchwork_shares WHERE id = ? AND source_family_id = ? AND revoked = 0",
            (share_id, actor.family_id),
        ).fetchone()
        if share is None:
            raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
        conn.execute(
            "INSERT OR IGNORE INTO patchwork_share_approvals (share_id, account_id) VALUES (?, ?)",
            (share_id, actor.id),
        )
        conn.commit()
        return {"approved": True}
    finally:
        conn.close()


@router.post("/shares/{share_id}/accept")
def accept_share(
    share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult")),
    payload: ShareAcceptance | None = None,
):
    conn = auth_database.get_auth_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        share = conn.execute(
            """SELECT source_family_id, mutual_names, all_member_names FROM patchwork_shares
               WHERE id = ? AND target_account_id = ? AND revoked = 0""",
            (share_id, actor.id),
        ).fetchone()
        if share is None or not _approved(conn, share_id, share["source_family_id"]):
            raise HTTPException(status_code=404, detail="Freigabe nicht gefunden oder Zustimmung ausstehend.")
        if share["mutual_names"] and (payload is None or not payload.mutual_names):
            raise HTTPException(status_code=422, detail="Bitte der gegenseitigen Namenssichtbarkeit zustimmen.")
        if share["all_member_names"] and (payload is None or not payload.all_member_names):
            raise HTTPException(status_code=422, detail="Bitte auch der Sichtbarkeit aller Mitgliedsnamen zustimmen.")
        cursor = conn.execute(
            "UPDATE patchwork_shares SET accepted = 1 WHERE id = ? AND target_account_id = ? AND revoked = 0",
            (share_id, actor.id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
        conn.commit()
        return {"accepted": True}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.delete("/shares/{share_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_share(share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))):
    conn = auth_database.get_auth_connection()
    try:
        cursor = conn.execute(
            """UPDATE patchwork_shares SET revoked = 1
               WHERE id = ? AND revoked = 0 AND (source_family_id = ? OR target_account_id = ?)""",
            (share_id, actor.family_id, actor.id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
        conn.commit()
    finally:
        conn.close()


@router.put("/shares/{share_id}/visibility")
def update_visibility(
    share_id: int, payload: ShareVisibility, actor: AccountContext = Depends(require_roles("admin", "adult"))
):
    conn = auth_database.get_auth_connection()
    try:
        cursor = conn.execute(
            """UPDATE patchwork_shares SET hidden = ?
               WHERE id = ? AND target_account_id = ? AND accepted = 1 AND revoked = 0""",
            (int(not payload.visible), share_id, actor.id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
        conn.commit()
        return {"visible": payload.visible}
    finally:
        conn.close()


def authorized_share(conn, share_id: int, actor: AccountContext, write: bool = False):
    share = conn.execute(
        """SELECT s.*, f.db_key, f.name AS family_name
           FROM patchwork_shares s JOIN families f ON f.id = s.source_family_id
           JOIN accounts a ON a.id = s.target_account_id
           WHERE s.id = ? AND s.target_account_id = ? AND s.accepted = 1 AND s.revoked = 0
             AND a.is_active = 1 AND a.email_verified = 1 AND a.role IN ('admin', 'adult')
             AND a.family_id <> s.source_family_id
             AND (s.reverse_of_share_id IS NULL OR EXISTS (
                 SELECT 1 FROM patchwork_shares parent
                 JOIN accounts original_recipient ON original_recipient.id = parent.target_account_id
                 WHERE parent.id = s.reverse_of_share_id AND parent.revoked = 0
                   AND parent.accepted = 1 AND parent.mutual_names = 1
                   AND parent.created_by = s.target_account_id AND parent.target_account_id = s.created_by
                   AND parent.source_family_id = (SELECT family_id FROM accounts WHERE id = s.target_account_id)
                   AND original_recipient.family_id = s.source_family_id
                   AND original_recipient.is_active = 1 AND original_recipient.email_verified = 1
                   AND original_recipient.role IN ('admin', 'adult')
             ))""",
        (share_id, actor.id),
    ).fetchone()
    if (share is None or not _approved(conn, share_id, share["source_family_id"])
            or (write and share["permission"] != "write")):
        raise HTTPException(status_code=404, detail="Freigabe nicht gefunden.")
    return share


@contextmanager
def locked_share(share_id: int, actor: AccountContext, write: bool = False):
    conn = auth_database.get_auth_connection()
    try:
        share = authorized_share(conn, share_id, actor, write)
        path = auth_database.get_family_db_path(share["db_key"])
        if not path.is_file():
            raise HTTPException(status_code=503, detail="Die freigegebene Familiendatenbank ist nicht verfügbar.")
        conn.execute("ATTACH DATABASE ? AS shared_calendar", (str(path),))
        conn.execute("BEGIN IMMEDIATE")
        share = authorized_share(conn, share_id, actor, write)
        if share["individual"]:
            conn.execute("CREATE TEMP TABLE authorized_profiles (profile_id INTEGER PRIMARY KEY)")
            conn.executemany(
                "INSERT INTO authorized_profiles (profile_id) VALUES (?)",
                [(profile_id,) for profile_id in _individual_approved_ids(conn, share_id, share["source_family_id"])],
            )
        yield conn, share
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.get("/shares/{share_id}/members")
def list_requestable_members(
    share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))
):
    with locked_share(share_id, actor) as (conn, share):
        if not share["individual"]:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        valid = _individual_approved_ids(conn, share_id, share["source_family_id"])
        requests = {
            row["profile_id"]: row["status"]
            for row in conn.execute(
                "SELECT profile_id, status FROM patchwork_profile_requests WHERE share_id = ?",
                (share_id,),
            )
        }
        members = conn.execute(
            """SELECT u.id, u.name, u.is_active, u.color_code, p.profile_id AS granted_id,
                      COALESCE(p.allow_legacy, 0) AS allow_legacy,
                      pref.visible, pref.color_code AS preferred_color
               FROM shared_calendar.users u
               LEFT JOIN patchwork_share_profiles p ON p.share_id = ? AND p.profile_id = u.id
               LEFT JOIN patchwork_profile_preferences pref ON pref.share_id = p.share_id AND pref.profile_id = p.profile_id
               WHERE u.is_active = 1 OR ? = 1 ORDER BY u.name, u.id""",
            (share_id, share["all_member_names"]),
        ).fetchall()
        result = []
        for member in members:
            status_value = (
                "approved" if member["granted_id"] is not None and member["id"] in valid
                and (member["is_active"] or member["allow_legacy"]) else
                "pending" if requests.get(member["id"]) == "approved" else
                requests.get(member["id"], "none")
            )
            item = {
                "id": member["id"],
                "name": member["name"],
                "status": status_value,
            }
            if status_value == "approved":
                item["visible"] = bool(member["visible"]) if member["visible"] is not None else True
                item["color_code"] = member["preferred_color"] or member["color_code"]
            result.append(item)
        return result


@router.get("/shares/{share_id}/invited-family")
def list_invited_family(
    share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))
):
    conn = auth_database.get_auth_connection()
    query = """SELECT f.name, f.db_key, s.all_member_names FROM patchwork_shares s
               JOIN accounts recipient ON recipient.id = s.target_account_id
               JOIN families f ON f.id = recipient.family_id
               WHERE s.id = ? AND s.created_by = ? AND s.source_family_id = ?
                 AND s.individual = 1 AND s.mutual_names = 1
                 AND s.accepted = 1 AND s.revoked = 0
                 AND recipient.family_id <> s.source_family_id
                 AND recipient.is_active = 1 AND recipient.email_verified = 1
                 AND recipient.role IN ('admin', 'adult')"""
    try:
        family = conn.execute(query, (share_id, actor.id, actor.family_id)).fetchone()
        if family is None:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        path = auth_database.get_family_db_path(family["db_key"])
        if not path.is_file():
            raise HTTPException(status_code=503, detail="Die Familiendatenbank ist nicht verfügbar.")
        conn.execute("ATTACH DATABASE ? AS invited_calendar", (str(path),))
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(query, (share_id, actor.id, actor.family_id)).fetchone()
        if current is None or current["db_key"] != family["db_key"]:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        members = conn.execute(
            "SELECT id, name FROM invited_calendar.users WHERE is_active = 1 OR ? = 1 ORDER BY name, id",
            (current["all_member_names"],),
        ).fetchall()
        reverse = conn.execute(
            """SELECT id FROM patchwork_shares
               WHERE reverse_of_share_id = ? AND target_account_id = ? AND revoked = 0
               ORDER BY id DESC LIMIT 1""", (share_id, actor.id),
        ).fetchone()
        result = {"family_name": current["name"], "members": [dict(member) for member in members]}
        if reverse is not None:
            result["reverse_share_id"] = reverse["id"]
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.get("/shares/{share_id}/family-members")
def list_family_member_names(
    share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))
):
    with locked_share(share_id, actor) as (conn, share):
        if not share["individual"]:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        rows = conn.execute(
            "SELECT id, name FROM shared_calendar.users WHERE is_active = 1 OR ? = 1 ORDER BY name, id",
            (share["all_member_names"],),
        ).fetchall()
        return [dict(row) for row in rows]


@router.post("/shares/{share_id}/members/{profile_id}/request")
def request_member_calendar(
    share_id: int, profile_id: int,
    actor: AccountContext = Depends(require_roles("admin", "adult")),
):
    recipients: list[str]
    with locked_share(share_id, actor) as (conn, share):
        if not share["individual"]:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        if conn.execute(
            "SELECT 1 FROM shared_calendar.users WHERE id = ? AND (is_active = 1 OR ? = 1)",
            (profile_id, share["all_member_names"]),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Familienmitglied nicht gefunden.")
        granted = conn.execute(
            """SELECT 1 FROM patchwork_share_profiles p
               JOIN shared_calendar.users u ON u.id = p.profile_id
               WHERE p.share_id = ? AND p.profile_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1)""",
            (share_id, profile_id),
        ).fetchone()
        if granted and profile_id in _individual_approved_ids(conn, share_id, share["source_family_id"]):
            raise HTTPException(status_code=409, detail="Der Kalender ist bereits freigegeben.")
        if not auth._smtp_configured():
            raise HTTPException(status_code=503, detail="E-Mail-Versand muss für die Freigabeanfrage eingerichtet sein.")
        member = conn.execute("SELECT name FROM shared_calendar.users WHERE id = ?", (profile_id,)).fetchone()
        owner = conn.execute(
            """SELECT email, is_active, email_verified FROM accounts
               WHERE family_id = ? AND profile_id = ?""",
            (share["source_family_id"], profile_id),
        ).fetchone()
        if owner is not None:
            recipients = [owner["email"]] if owner["is_active"] and owner["email_verified"] else []
        else:
            recipients = [row["email"] for row in conn.execute(
                """SELECT email FROM accounts WHERE family_id = ? AND role IN ('admin', 'adult')
                   AND is_active = 1 AND email_verified = 1""", (share["source_family_id"],),
            )]
        if not recipients:
            raise HTTPException(status_code=409, detail="Für dieses Familienmitglied ist kein bestätigtes Konto erreichbar.")
        conn.execute(
            """INSERT INTO patchwork_profile_requests (share_id, profile_id, status)
               VALUES (?, ?, 'pending')
               ON CONFLICT(share_id, profile_id) DO UPDATE SET
                   status = 'pending', approved_by = NULL, owner_account_id = NULL""",
            (share_id, profile_id),
        )
        conn.execute(
            "DELETE FROM patchwork_share_profiles WHERE share_id = ? AND profile_id = ?",
            (share_id, profile_id),
        )
    base_url = os.environ.get("KALENDAR_PUBLIC_URL", "http://localhost:4200").rstrip("/")
    body = (
        f"{actor.display_name} bittet um Zugriff auf die Kalendertermine von {member['name']}.\n\n"
        f"Melde dich an und entscheide unter Kontodetails → Familienkalender:\n{base_url}/?family-calendar-requests=1\n\n"
        "Ohne deine Bestätigung werden keine Kalendertermine freigegeben."
    )
    try:
        for recipient in recipients:
            auth._send_email(recipient, "Anfrage zur Kalenderfreigabe", body)
    except (HTTPException, ValueError) as error:
        logger.exception("Freigabeanfrage gespeichert, E-Mail-Versand fehlgeschlagen.")
        raise HTTPException(
            status_code=503,
            detail="Die Anfrage wurde gespeichert, aber die E-Mail konnte nicht versendet werden. Bitte erneut senden.",
        ) from error
    return {"status": "pending"}


@router.post("/shares/{share_id}/invited-members/{profile_id}/request")
def request_invited_member_calendar(
    share_id: int, profile_id: int,
    actor: AccountContext = Depends(require_roles("admin", "adult")),
):
    family = list_invited_family(share_id, actor)
    if not any(member["id"] == profile_id for member in family["members"]):
        raise HTTPException(status_code=404, detail="Familienmitglied nicht gefunden.")
    if not auth._smtp_configured():
        raise HTTPException(status_code=503, detail="E-Mail-Versand muss für die Freigabeanfrage eingerichtet sein.")
    conn = auth_database.get_auth_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        parent = conn.execute(
            """SELECT s.*, a.family_id AS target_family_id FROM patchwork_shares s
               JOIN accounts a ON a.id = s.target_account_id
               WHERE s.id = ? AND s.created_by = ? AND s.source_family_id = ?
                 AND s.individual = 1 AND s.mutual_names = 1 AND s.accepted = 1 AND s.revoked = 0
                 AND a.is_active = 1 AND a.email_verified = 1 AND a.role IN ('admin', 'adult')""",
            (share_id, actor.id, actor.family_id),
        ).fetchone()
        if parent is None:
            raise HTTPException(status_code=404, detail="Familienkalender nicht gefunden.")
        reverse = conn.execute(
            """SELECT id FROM patchwork_shares WHERE reverse_of_share_id = ?
               AND target_account_id = ? AND revoked = 0 ORDER BY id DESC LIMIT 1""",
            (share_id, actor.id),
        ).fetchone()
        if reverse is None:
            cursor = conn.execute(
                """INSERT INTO patchwork_shares
                   (source_family_id, target_account_id, created_by, permission, accepted, created_at,
                    individual, mutual_names, all_member_names, reverse_of_share_id)
                   VALUES (?, ?, ?, 'read', 1, ?, 1, 1, ?, ?)""",
                (parent["target_family_id"], actor.id, parent["target_account_id"],
                 datetime.now(timezone.utc).isoformat(), parent["all_member_names"], share_id),
            )
            reverse_id = cursor.lastrowid
        else:
            reverse_id = reverse["id"]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return request_member_calendar(reverse_id, profile_id, actor)


@contextmanager
def locked_source_requests(actor: AccountContext):
    conn = auth_database.get_auth_connection()
    try:
        if not actor.db_file.is_file():
            raise HTTPException(status_code=503, detail="Der Familienkalender ist nicht verfügbar.")
        conn.execute("ATTACH DATABASE ? AS source_calendar", (str(actor.db_file),))
        conn.execute("BEGIN IMMEDIATE")
        account = conn.execute(
            """SELECT a.id, a.family_id, a.role, a.profile_id, f.db_key
               FROM accounts a JOIN families f ON f.id = a.family_id
               WHERE a.id = ? AND a.is_active = 1 AND a.email_verified = 1""", (actor.id,)
        ).fetchone()
        if (account is None or account["family_id"] != actor.family_id
                or auth_database.get_family_db_path(account["db_key"]) != actor.db_file):
            raise HTTPException(status_code=403, detail="Keine Berechtigung.")
        yield conn, account
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _request_actor_may_decide(conn, account, profile_id: int):
    member = conn.execute(
        "SELECT id FROM source_calendar.users WHERE id = ?", (profile_id,)
    ).fetchone()
    if member is None:
        return False, None
    owner = conn.execute(
        "SELECT id FROM accounts WHERE family_id = ? AND profile_id = ?",
        (account["family_id"], profile_id),
    ).fetchone()
    if owner:
        return owner["id"] == account["id"] and account["profile_id"] == profile_id, owner["id"]
    return account["role"] in ("admin", "adult"), None


@router.get("/profile-requests")
def list_profile_requests(actor: AccountContext = Depends(require_authenticated)):
    with locked_source_requests(actor) as (conn, account):
        rows = conn.execute(
            """SELECT r.share_id, r.profile_id, r.status, u.name AS profile_name,
                      u.is_active, COALESCE(p.allow_legacy, 0) AS allow_legacy,
                      a.display_name AS requester_name
               FROM patchwork_profile_requests r
               JOIN patchwork_shares s ON s.id = r.share_id
               JOIN accounts a ON a.id = s.target_account_id
               JOIN source_calendar.users u ON u.id = r.profile_id
               LEFT JOIN patchwork_share_profiles p ON p.share_id = r.share_id AND p.profile_id = r.profile_id
               WHERE s.source_family_id = ? AND s.individual = 1 AND s.revoked = 0
                 AND s.accepted = 1 AND a.is_active = 1 AND a.email_verified = 1
                 AND a.role IN ('admin', 'adult') AND a.family_id <> s.source_family_id
                 AND (s.reverse_of_share_id IS NULL OR EXISTS (
                     SELECT 1 FROM patchwork_shares parent
                     JOIN accounts original_recipient ON original_recipient.id = parent.target_account_id
                     WHERE parent.id = s.reverse_of_share_id AND parent.revoked = 0
                       AND parent.accepted = 1 AND parent.mutual_names = 1
                       AND parent.created_by = s.target_account_id AND parent.target_account_id = s.created_by
                       AND parent.source_family_id = (SELECT family_id FROM accounts WHERE id = s.target_account_id)
                       AND original_recipient.family_id = s.source_family_id
                       AND original_recipient.is_active = 1 AND original_recipient.email_verified = 1
                       AND original_recipient.role IN ('admin', 'adult')
                 ))
                 AND (u.is_active = 1 OR s.all_member_names = 1) ORDER BY r.share_id, u.name""",
            (actor.family_id,),
        ).fetchall()
        result = []
        valid_by_share: dict[int, set[int]] = {}
        for row in rows:
            allowed, _ = _request_actor_may_decide(conn, account, row["profile_id"])
            if not allowed:
                continue
            if row["share_id"] not in valid_by_share:
                valid_by_share[row["share_id"]] = _individual_approved_ids(
                    conn, row["share_id"], actor.family_id
                )
            item = dict(row)
            if item["status"] == "approved" and (
                item["profile_id"] not in valid_by_share[item["share_id"]]
                or not (item["is_active"] or item["allow_legacy"])
            ):
                item["status"] = "pending"
            item.pop("is_active")
            item.pop("allow_legacy")
            result.append(item)
        return result


@router.put("/profile-requests/{share_id}/{profile_id}")
def decide_profile_request(
    share_id: int, profile_id: int, payload: ProfileRequestDecision,
    actor: AccountContext = Depends(require_authenticated),
):
    with locked_source_requests(actor) as (conn, account):
        request = conn.execute(
            """SELECT r.status FROM patchwork_profile_requests r
               JOIN patchwork_shares s ON s.id = r.share_id
               JOIN accounts target ON target.id = s.target_account_id
               JOIN source_calendar.users u ON u.id = r.profile_id
               WHERE r.share_id = ? AND r.profile_id = ? AND s.source_family_id = ?
                 AND s.individual = 1 AND s.revoked = 0 AND s.accepted = 1
                 AND (u.is_active = 1 OR s.all_member_names = 1)
                 AND target.is_active = 1 AND target.email_verified = 1
                 AND target.role IN ('admin', 'adult') AND target.family_id <> s.source_family_id
                 AND (s.reverse_of_share_id IS NULL OR EXISTS (
                     SELECT 1 FROM patchwork_shares parent
                     JOIN accounts original_recipient ON original_recipient.id = parent.target_account_id
                     WHERE parent.id = s.reverse_of_share_id AND parent.revoked = 0
                       AND parent.accepted = 1 AND parent.mutual_names = 1
                       AND parent.created_by = s.target_account_id AND parent.target_account_id = s.created_by
                       AND parent.source_family_id = (SELECT family_id FROM accounts WHERE id = s.target_account_id)
                       AND original_recipient.family_id = s.source_family_id
                       AND original_recipient.is_active = 1 AND original_recipient.email_verified = 1
                       AND original_recipient.role IN ('admin', 'adult')
                 ))""",
            (share_id, profile_id, actor.family_id),
        ).fetchone()
        allowed, owner_id = _request_actor_may_decide(conn, account, profile_id)
        if request is None or not allowed:
            raise HTTPException(status_code=404, detail="Anfrage nicht gefunden.")
        conn.execute(
            """UPDATE patchwork_profile_requests
               SET status = ?, approved_by = ?, owner_account_id = ?
               WHERE share_id = ? AND profile_id = ?""",
            ("approved" if payload.allow else "denied", account["id"] if payload.allow else None,
             owner_id if payload.allow else None, share_id, profile_id),
        )
        if payload.allow:
            conn.execute(
                """INSERT INTO patchwork_share_profiles (share_id, profile_id, allow_legacy) VALUES (?, ?, 1)
                   ON CONFLICT(share_id, profile_id) DO UPDATE SET allow_legacy = 1""",
                (share_id, profile_id),
            )
        else:
            conn.execute(
                "DELETE FROM patchwork_share_profiles WHERE share_id = ? AND profile_id = ?",
                (share_id, profile_id),
            )
        return {"status": "approved" if payload.allow else "denied"}


@router.get("/shares/{share_id}/calendar")
def get_shared_calendar(share_id: int, actor: AccountContext = Depends(require_roles("admin", "adult"))):
    with locked_share(share_id, actor) as (conn, share):
        individual_filter = (
            "AND p.profile_id IN (SELECT profile_id FROM authorized_profiles)"
            if share["individual"] else ""
        )
        profiles = conn.execute(
            f"""SELECT u.id, u.name, COALESCE(pref.color_code, u.color_code) AS color_code,
                      COALESCE(pref.visible, 1) AS visible, u.state_code, u.assigned_plan_id
               FROM shared_calendar.users u
               JOIN patchwork_share_profiles p ON p.profile_id = u.id
               LEFT JOIN patchwork_profile_preferences pref
                 ON pref.share_id = p.share_id AND pref.profile_id = p.profile_id
               WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) {individual_filter} ORDER BY u.id""",
            (share_id,),
        ).fetchall()
        blocks = conn.execute(
            f"""SELECT b.id, b.user_id, COALESCE(e.name, b.title) AS title,
                      b.day_of_week, b.start_time, b.end_time, b.is_locked,
                      b.plan_assignment_id, b.person_event_type_id, b.type,
                      COALESCE(e.color, b.color) AS color
               FROM shared_calendar.time_blocks b
               JOIN patchwork_share_profiles p ON p.profile_id = b.user_id
               JOIN shared_calendar.users u ON u.id = b.user_id
               LEFT JOIN shared_calendar.person_event_types e
                 ON e.id = b.person_event_type_id AND e.user_id = b.user_id
               WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) AND b.is_visible = 1 {individual_filter}""",
            (share_id,),
        ).fetchall()
        categories = conn.execute(
            f"""SELECT DISTINCT c.value, c.label, c.color
               FROM shared_calendar.categories c
               JOIN shared_calendar.time_blocks b ON b.type = c.value
               JOIN patchwork_share_profiles p ON p.profile_id = b.user_id
               JOIN shared_calendar.users u ON u.id = b.user_id
               WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) AND b.is_visible = 1 {individual_filter}
               ORDER BY c.value""",
            (share_id,),
        ).fetchall()
        plans = conn.execute(
            f"""SELECT DISTINCT plan.id, plan.exclude_school_holidays, plan.exclude_public_holidays
               FROM shared_calendar.plans plan
               JOIN shared_calendar.users u ON u.assigned_plan_id = plan.id
               JOIN patchwork_share_profiles p ON p.profile_id = u.id
               WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) {individual_filter}""",
            (share_id,),
        ).fetchall()
        holidays = conn.execute(
            f"""SELECT DISTINCT h.state_code, h.holiday_type, h.start_date, h.end_date
               FROM shared_calendar.holidays h
               JOIN shared_calendar.users u ON u.state_code = h.state_code
               JOIN patchwork_share_profiles p ON p.profile_id = u.id
               WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) {individual_filter}""",
            (share_id,),
        ).fetchall()
        return {
            "id": share_id,
            "family_name": share["family_name"],
            "permission": share["permission"],
            "profiles": [{**dict(row), "visible": bool(row["visible"])} for row in profiles],
            "blocks": [dict(row) for row in blocks],
            "categories": [dict(row) for row in categories],
            "plans": [dict(row) for row in plans],
            "holidays": [dict(row) for row in holidays],
        }


@router.put("/shares/{share_id}/members/{profile_id}/preferences")
def update_shared_profile_preferences(
    share_id: int, profile_id: int, payload: ProfileVisibility,
    actor: AccountContext = Depends(require_roles("admin", "adult")),
):
    with locked_share(share_id, actor) as (conn, share):
        allowed_profile(conn, share_id, profile_id)
        if share["individual"] and conn.execute(
            "SELECT 1 FROM authorized_profiles WHERE profile_id = ?", (profile_id,),
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="Familienmitglied nicht freigegeben.")
        conn.execute(
            """INSERT INTO patchwork_profile_preferences (share_id, profile_id, visible, color_code)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(share_id, profile_id) DO UPDATE SET
                   visible = excluded.visible, color_code = excluded.color_code""",
            (share_id, profile_id, int(payload.visible), payload.color_code),
        )
        return {"visible": payload.visible, "color_code": payload.color_code}


def allowed_profile(conn, share_id: int, profile_id: int) -> None:
    if conn.execute(
        """SELECT 1 FROM patchwork_share_profiles p JOIN shared_calendar.users u ON u.id = p.profile_id
           WHERE p.share_id = ? AND p.profile_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1)""",
        (share_id, profile_id),
    ).fetchone() is None:
        raise HTTPException(status_code=404, detail="Familienmitglied nicht freigegeben.")


def allowed_category(conn, share_id: int, category: str) -> None:
    if conn.execute(
        """SELECT 1 FROM shared_calendar.categories c
           JOIN shared_calendar.time_blocks b ON b.type = c.value
           JOIN patchwork_share_profiles p ON p.profile_id = b.user_id
           JOIN shared_calendar.users u ON u.id = b.user_id
           WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1) AND b.is_visible = 1 AND c.value = ?""",
        (share_id, category),
    ).fetchone() is None:
        raise HTTPException(status_code=422, detail="Die Eventart ist nicht freigegeben.")


@router.post("/shares/{share_id}/blocks", status_code=status.HTTP_201_CREATED)
def create_shared_block(
    share_id: int, payload: SharedBlock, actor: AccountContext = Depends(require_roles("admin", "adult"))
):
    title = payload.title.strip()
    if not title or (payload.end_time != "00:00" and payload.end_time <= payload.start_time):
        raise HTTPException(status_code=422, detail="Titel oder Uhrzeit ist ungültig.")
    with locked_share(share_id, actor, write=True) as (conn, _):
        allowed_profile(conn, share_id, payload.profile_id)
        allowed_category(conn, share_id, payload.type)
        cursor = conn.execute(
            """INSERT INTO shared_calendar.time_blocks
               (user_id, title, short_title, day_of_week, start_time, end_time, type, is_locked)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            (payload.profile_id, title, title[:6], payload.day_of_week,
             payload.start_time, payload.end_time, payload.type),
        )
        return {"id": cursor.lastrowid}


@router.put("/shares/{share_id}/blocks/{block_id}")
def update_shared_block(
    share_id: int, block_id: int, payload: SharedBlock,
    actor: AccountContext = Depends(require_roles("admin", "adult")),
):
    title = payload.title.strip()
    if not title or (payload.end_time != "00:00" and payload.end_time <= payload.start_time):
        raise HTTPException(status_code=422, detail="Titel oder Uhrzeit ist ungültig.")
    with locked_share(share_id, actor, write=True) as (conn, _):
        allowed_profile(conn, share_id, payload.profile_id)
        allowed_category(conn, share_id, payload.type)
        cursor = conn.execute(
            """UPDATE shared_calendar.time_blocks
               SET title = ?, short_title = ?, day_of_week = ?, start_time = ?, end_time = ?, type = ?
               WHERE id = ? AND user_id = ? AND is_visible = 1 AND is_locked = 0 AND plan_assignment_id IS NULL
                 AND person_event_type_id IS NULL""",
            (title, title[:6], payload.day_of_week, payload.start_time, payload.end_time,
             payload.type, block_id, payload.profile_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Kalendertermin nicht gefunden oder nicht bearbeitbar.")
        return {"id": block_id}


@router.delete("/shares/{share_id}/blocks/{block_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shared_block(
    share_id: int, block_id: int, actor: AccountContext = Depends(require_roles("admin", "adult")),
):
    with locked_share(share_id, actor, write=True) as (conn, _):
        cursor = conn.execute(
            """DELETE FROM shared_calendar.time_blocks
               WHERE id = ? AND is_visible = 1 AND is_locked = 0 AND plan_assignment_id IS NULL AND person_event_type_id IS NULL
                 AND user_id IN (SELECT p.profile_id FROM patchwork_share_profiles p
                     JOIN shared_calendar.users u ON u.id = p.profile_id
                     WHERE p.share_id = ? AND (u.is_active = 1 OR p.allow_legacy = 1))""",
            (block_id, share_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Kalendertermin nicht gefunden oder nicht bearbeitbar.")
