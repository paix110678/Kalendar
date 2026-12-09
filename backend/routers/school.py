import logging
from typing import Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator

import database
from ocr import recognize_image
from private_data import private_data_cipher
from security import AccountContext, check_child_profile_access, require_authenticated

router = APIRouter(prefix="/api/school", tags=["School"])
logger = logging.getLogger(__name__)


class SchoolSubject(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    grade: str = Field(default="", max_length=100)
    goal: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Fach darf nicht leer sein.")
        return name


class SchoolReportPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    school_year: int | None = Field(default=None, ge=1900, le=2200)
    semester: Literal[1, 2] | None = None
    school_class: str | None = Field(default=None, max_length=20)
    recognized_text: str = Field(default="", max_length=30000)
    subjects: list[SchoolSubject] = Field(default_factory=list, max_length=100)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Titel darf nicht leer sein.")
        return title


class SchoolReportWritePayload(SchoolReportPayload):
    @field_validator("subjects")
    @classmethod
    def validate_subjects(cls, value: list[SchoolSubject]) -> list[SchoolSubject]:
        if not value or any(not subject.grade.strip() for subject in value):
            raise ValueError("Bitte gib mindestens ein Fach und für jedes Fach eine Zensur ein.")
        return value


def serialize_report(row, cipher: Fernet) -> dict:
    try:
        data = SchoolReportPayload.model_validate_json(
            cipher.decrypt(row["encrypted_data"].encode("ascii"))
        )
    except (InvalidToken, ValueError):
        logger.error("Schulzeugnis konnte nicht entschlüsselt werden.")
        raise HTTPException(status_code=500, detail="Zeugnis konnte nicht entschlüsselt werden.")
    return {"id": row["id"], **data.model_dump(exclude_none=True)}


@router.get("/profiles/{user_id}/reports")
def list_reports(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        cipher = private_data_cipher()
        rows = conn.execute(
            "SELECT id, encrypted_data FROM school_reports WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        return [serialize_report(row, cipher) for row in rows]
    finally:
        conn.close()


@router.post("/profiles/{user_id}/reports", status_code=status.HTTP_201_CREATED)
def create_report(
    user_id: int,
    payload: SchoolReportWritePayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        serialized = payload.model_dump_json(exclude_none=True)
        encrypted = private_data_cipher().encrypt(serialized.encode("utf-8")).decode("ascii")
        cursor = conn.execute(
            "INSERT INTO school_reports (user_id, encrypted_data) VALUES (?, ?)",
            (user_id, encrypted),
        )
        conn.commit()
        return {"id": cursor.lastrowid, **payload.model_dump(exclude_none=True)}
    finally:
        conn.close()


@router.put("/profiles/{user_id}/reports/{report_id}")
def update_report(
    user_id: int,
    report_id: int,
    payload: SchoolReportWritePayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        serialized = payload.model_dump_json(exclude_none=True)
        encrypted = private_data_cipher().encrypt(serialized.encode("utf-8")).decode("ascii")
        cursor = conn.execute(
            "UPDATE school_reports SET encrypted_data = ? WHERE id = ? AND user_id = ?",
            (encrypted, report_id, user_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Zeugnis nicht gefunden.")
        conn.commit()
        return {"id": report_id, **payload.model_dump(exclude_none=True)}
    finally:
        conn.close()


@router.delete("/profiles/{user_id}/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    user_id: int,
    report_id: int,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        cursor = conn.execute(
            "DELETE FROM school_reports WHERE id = ? AND user_id = ?",
            (report_id, user_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Zeugnis nicht gefunden.")
        conn.commit()
    finally:
        conn.close()


@router.post("/profiles/{user_id}/recognize")
async def recognize_report(
    user_id: int,
    request: Request,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        private_data_cipher()
    finally:
        conn.close()

    return await recognize_image(request)
