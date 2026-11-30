import logging
import os

from cryptography.fernet import Fernet
from fastapi import HTTPException

logger = logging.getLogger(__name__)


def private_data_cipher() -> Fernet:
    key = os.environ.get("KALENDAR_SCHOOL_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(
            status_code=503,
            detail="Der Verschlüsselungsschlüssel für Schul- und Sportdaten ist nicht eingerichtet.",
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        logger.error("Ungültiger Verschlüsselungsschlüssel für Schul- und Sportdaten.")
        raise HTTPException(
            status_code=503,
            detail="Der Verschlüsselungsschlüssel für Schul- und Sportdaten ist ungültig.",
        )
