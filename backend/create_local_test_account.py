import getpass
import os
from datetime import timedelta
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError

import auth_database
import database
from routers import auth


def create_test_account(payload: auth.RegisterPayload) -> int:
    if not payload.email.endswith(".invalid"):
        raise ValueError("Für Testkonten sind nur E-Mail-Adressen mit .invalid zulässig.")
    if not Path(database.DB_FILE).is_file() or not auth_database.AUTH_DB_FILE.is_file():
        raise ValueError("Die lokale Kalender- und Kontodatenbank müssen bereits vorhanden sein.")

    conn = auth_database.get_auth_connection()
    try:
        existing_family = conn.execute(
            """SELECT 1 FROM families f JOIN accounts a ON a.family_id = f.id
               WHERE f.db_key = 'default' LIMIT 1"""
        ).fetchone()
    finally:
        conn.close()
    if not existing_family:
        raise ValueError("Ein bestehender Standardkalender mit Konto wird benötigt.")

    account_id = auth._create_or_claim_family(payload)
    token = auth._issue_email_token(account_id, "verify", timedelta(hours=24))
    auth.verify_email(auth.TokenPayload(token=token))
    return account_id


def main() -> None:
    if any(os.environ.get(key) for key in (
        "KALENDAR_DB_PATH", "KALENDAR_AUTH_DB_PATH", "KALENDAR_TENANT_DB_DIR",
    )):
        raise SystemExit("Dieses Werkzeug verwendet nur die lokalen Standarddatenbanken ohne Pfadüberschreibungen.")

    print("Lokales Testkonto mit eigenem Familienkalender anlegen")
    family_name = input("Name des Familienkalenders: ")
    display_name = input("Name des Testkontos: ")
    email = input("Test-E-Mail-Adresse (endet auf .invalid): ")
    password = getpass.getpass("Passwort (mindestens 12 Zeichen): ")
    if password != getpass.getpass("Passwort wiederholen: "):
        raise SystemExit("Die Passwörter stimmen nicht überein.")

    try:
        payload = auth.RegisterPayload(
            family_name=family_name, display_name=display_name, email=email, password=password,
        )
        create_test_account(payload)
    except ValidationError as error:
        detail = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise SystemExit(f"Testkonto konnte nicht angelegt werden: {detail}") from None
    except (ValueError, HTTPException) as error:
        detail = error.detail if isinstance(error, HTTPException) else str(error)
        raise SystemExit(f"Testkonto konnte nicht angelegt werden: {detail}") from error
    print("Testkonto mit eigenem Familienkalender angelegt und lokal bestätigt.")


if __name__ == "__main__":
    main()
