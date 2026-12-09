from datetime import datetime, timezone
import json
import logging

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError

from routers.notes import cipher_suite


logger = logging.getLogger(__name__)


class MessageContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=2000)
    attempt_id: StrictInt | None = Field(default=None, gt=0)
    has_photo: bool = False


def add_message(conn, kind: str, profile_id: int, source_id: int, content: MessageContent):
    encrypted = cipher_suite.encrypt(
        json.dumps(content.model_dump(), ensure_ascii=False).encode("utf-8")
    ).decode("ascii")
    conn.execute(
        """INSERT INTO family_messages (type, profile_id, source_id, encrypted_content, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (kind, profile_id, source_id, encrypted, datetime.now(timezone.utc).isoformat()),
    )


def read_content(encrypted: str) -> MessageContent:
    try:
        return MessageContent.model_validate_json(cipher_suite.decrypt(encrypted.encode("ascii")))
    except (InvalidToken, UnicodeError, ValidationError):
        logger.error("Eine Familiennachricht konnte nicht entschlüsselt oder gelesen werden.")
        raise HTTPException(status_code=503, detail="Eine Nachricht konnte nicht gelesen werden.") from None
