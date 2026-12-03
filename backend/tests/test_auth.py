import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import auth_database
import backup_service
import create_local_test_account
import database
import main
from routers import auth
from security import AccountContext


def test_invalid_requests_return_safe_json_without_logging_input(tmp_path, monkeypatch, capsys):
    actor = AccountContext(1, "family", "admin@example.invalid", "Admin", "admin", 1, False, tmp_path / "calendar.sqlite3")
    monkeypatch.setattr(main, "load_session", lambda token: (actor, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    secret = "private-validation-marker"
    responses = [
        client.post("/api/auth/login", json={"password": secret}),
        client.post("/api/users", headers={"X-CSRF-Token": "test"}, json={"name": secret, "role": "invalid"}),
        client.post("/api/auth/login", content=f'{{"password":"{secret}"', headers={"content-type": "application/json"}),
    ]
    for response in responses:
        assert response.status_code == 422
        assert response.json() == {"detail": "Ungültige Eingabe."}
        assert secret not in response.text
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err


def test_expected_account_rejects_stale_requests_before_reading_or_writing(tmp_path, monkeypatch):
    family_db = tmp_path / "calendar.sqlite3"
    database.init_db(family_db)
    actor = AccountContext(2, "family", "admin@example.invalid", "Admin", "admin", 1, False, family_db)
    monkeypatch.setattr(main, "load_session", lambda token: (actor, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    assert client.get("/api/users", headers={"X-Expected-Account": "1"}).status_code == 409
    response = client.post(
        "/api/users",
        headers={"X-CSRF-Token": "test", "X-Expected-Account": "1"},
        json={"name": "Darf nicht gespeichert werden", "role": "adult"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "session_changed"
    conn = database.get_db_connection(family_db)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    conn.close()
    assert client.get("/api/users", headers={"X-Expected-Account": "2"}).status_code == 200
    assert client.get("/api/users").status_code == 200
    preflight = client.options("/api/users", headers={
        "Origin": "http://localhost:4200",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-Expected-Account",
    })
    assert preflight.status_code == 200
    assert "x-expected-account" in preflight.headers["access-control-allow-headers"].lower()


def test_existing_invitations_get_history_fields(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    auth_path = tmp_path / "auth.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", auth_path)
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    database.init_db()

    created_at = datetime.now(timezone.utc)
    conn = sqlite3.connect(auth_path)
    conn.executescript(
        """
        CREATE TABLE families (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, db_key TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );
        CREATE TABLE accounts (
            id INTEGER PRIMARY KEY, family_id TEXT NOT NULL, email TEXT NOT NULL,
            display_name TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL,
            profile_id INTEGER, email_verified INTEGER NOT NULL, is_active INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE invitations (
            token_hash TEXT PRIMARY KEY, family_id TEXT NOT NULL, email TEXT NOT NULL,
            role TEXT NOT NULL, profile_id INTEGER, created_by INTEGER NOT NULL,
            expires_at TEXT NOT NULL, consumed_at TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO families VALUES ('family', 'Family', 'family-key', ?)",
        (created_at.isoformat(),),
    )
    conn.execute(
        """
        INSERT INTO accounts VALUES
            (1, 'family', 'admin@example.invalid', 'Admin', 'hash', 'admin',
             1, 1, 1, ?)
        """,
        (created_at.isoformat(),),
    )
    conn.execute(
        """
        INSERT INTO invitations VALUES
            ('token-hash', 'family', 'invite@example.invalid', 'child', 2, 1, ?, NULL)
        """,
        ((created_at + timedelta(days=7)).isoformat(),),
    )
    conn.commit()
    conn.close()

    auth_database.init_auth_db()

    conn = auth_database.get_auth_connection()
    try:
        invitation = conn.execute(
            "SELECT invitation_id, created_at FROM invitations"
        ).fetchone()
        platform_admin = conn.execute(
            "SELECT is_platform_admin FROM accounts WHERE id = 1"
        ).fetchone()
    finally:
        conn.close()
    assert invitation["invitation_id"]
    assert datetime.fromisoformat(invitation["created_at"]) == created_at
    assert platform_admin["is_platform_admin"] == 0


def _token_from_email(email_body: str) -> str:
    match = re.search(r"token=([A-Za-z0-9_-]+)", email_body)
    assert match is not None
    return match.group(1)


def _register_admin(client: TestClient, email: str, family_name: str, sent_emails: list[str]):
    response = client.post(
        "/api/auth/register",
        json={
            "family_name": family_name,
            "display_name": "Family Admin",
            "email": email,
            "password": "A-strong-password-123",
        },
    )
    assert response.status_code == 202
    verify_token = _token_from_email(sent_emails[-1])
    assert client.post("/api/auth/verify-email", json={"token": verify_token}).status_code == 200
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "A-strong-password-123"},
    )
    assert response.status_code == 200
    assert response.headers["X-CSRF-Token"] == client.cookies.get("kalendar_csrf")
    return response.json()


def test_local_test_account_has_separate_family_and_can_sign_in_without_smtp(tmp_path, monkeypatch):
    family_db = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(family_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.delenv("KALENDAR_SMTP_HOST", raising=False)
    monkeypatch.delenv("KALENDAR_SMTP_FROM", raising=False)
    database.init_db()
    auth_database.init_auth_db()
    conn = auth_database.get_auth_connection()
    conn.execute("INSERT INTO families (id, name, db_key, created_at) VALUES ('f', 'Familie', 'default', '2026')")
    conn.execute(
        """INSERT INTO accounts (family_id, email, display_name, password_hash, role, created_at)
           VALUES ('f', 'existing@example.invalid', 'Person', 'hash', 'admin', '2026')"""
    )
    conn.commit()
    conn.close()
    payload = auth.RegisterPayload(
        family_name="Caro", display_name="Caro", email="caro@example.invalid",
        password="a-test-password-123",
    )

    client = TestClient(main.app)
    registration = client.post("/api/auth/register", json=payload.model_dump())
    assert registration.status_code == 503
    create_local_test_account.create_test_account(payload)
    response = client.post("/api/auth/login", json={"email": payload.email, "password": payload.password})
    assert response.status_code == 200
    account = response.json()
    assert account["family_id"] != "f"
    assert account["email_verified"] is True
    assert client.get("/api/auth/family").json()["name"] == "Caro"
    conn = database.get_db_connection(family_db)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    conn.close()
    assert auth_database.get_family_db_path(auth_database.get_family(account["family_id"])["db_key"]).is_file()


def test_local_test_account_rejects_real_addresses_and_missing_default_account(tmp_path, monkeypatch):
    family_db = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(family_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    database.init_db()
    auth_database.init_auth_db()
    payload = auth.RegisterPayload(
        family_name="Test", display_name="Test", email="test@example.com", password="a-test-password-123",
    )
    with pytest.raises(ValueError, match="invalid"):
        create_local_test_account.create_test_account(payload)
    with pytest.raises(ValueError, match="Standardkalender"):
        create_local_test_account.create_test_account(payload.model_copy(update={"email": "test@example.invalid"}))
    conn = auth_database.get_auth_connection()
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0
    conn.close()


def test_local_test_account_cli_does_not_expose_invalid_password(monkeypatch):
    for key in ("KALENDAR_DB_PATH", "KALENDAR_AUTH_DB_PATH", "KALENDAR_TENANT_DB_DIR"):
        monkeypatch.delenv(key, raising=False)
    answers = iter(["Caro", "Caro", "caro@example.invalid"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(create_local_test_account.getpass, "getpass", lambda prompt: "secret")
    with pytest.raises(SystemExit) as error:
        create_local_test_account.main()
    assert "password" in str(error.value)
    assert "secret" not in str(error.value)


def test_calendar_visibility_is_per_account_and_never_deactivates_profiles(tmp_path, monkeypatch):
    family_db = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(family_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    database.init_db()
    auth_database.init_auth_db()
    conn = database.get_db_connection(family_db)
    conn.executemany(
        "INSERT INTO users (id, name, role, is_active) VALUES (?, ?, 'child_10', ?)",
        [(10, 'Kind', 1), (11, 'Früher ausgeblendet', 0), (12, 'Anderes Kind', 1)],
    )
    conn.commit()
    conn.close()
    conn = auth_database.get_auth_connection()
    conn.execute("INSERT INTO families (id, name, db_key, created_at) VALUES ('f', 'Familie', 'default', '2026')")
    conn.executemany(
        """INSERT INTO accounts (id, family_id, email, display_name, password_hash, role, profile_id, created_at)
           VALUES (?, 'f', ?, 'Person', 'hash', ?, ?, '2026')""",
        [(1, 'admin@example.invalid', 'admin', None), (2, 'child@example.invalid', 'child', 10),
         (3, 'adult@example.invalid', 'adult', None)],
    )
    conn.commit()
    conn.close()
    actor = [AccountContext(1, 'f', 'admin@example.invalid', 'Admin', 'admin', None, False, Path(family_db))]
    monkeypatch.setattr(main, "load_session", lambda token: (actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [11]}
    response = client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                          json={"hidden_profile_ids": [10]})
    assert response.status_code == 200
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [10]}
    assert client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                      json={"hidden_profile_ids": [999]}).status_code == 422
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [10]}
    actor[0] = AccountContext(3, 'f', 'adult@example.invalid', 'Person', 'adult', None, False, Path(family_db))
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [11]}
    assert client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                      json={"hidden_profile_ids": [11, 12]}).status_code == 200
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [11, 12]}
    actor[0] = AccountContext(3, 'f', 'adult@example.invalid', 'Person', 'child', 10, False, Path(family_db))
    assert client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                      json={"hidden_profile_ids": [10]}).status_code == 200
    actor[0] = AccountContext(3, 'f', 'adult@example.invalid', 'Person', 'adult', None, False, Path(family_db))
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [10, 11, 12]}
    actor[0] = AccountContext(2, 'f', 'child@example.invalid', 'Kind', 'child', 10, False, Path(family_db))
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": []}
    assert client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                      json={"hidden_profile_ids": [10]}).status_code == 200
    assert client.put("/api/config/calendar-visibility", headers={"X-CSRF-Token": "test"},
                      json={"hidden_profile_ids": [11]}).status_code == 422
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [10]}
    actor[0] = AccountContext(1, 'f', 'admin@example.invalid', 'Admin', 'admin', None, False, Path(family_db))
    assert client.get("/api/config/calendar-visibility").json() == {"hidden_profile_ids": [10]}
    response = client.post(
        "/api/blocks", headers={"X-CSRF-Token": "test"},
        json={"user_id": 11, "title": "Termin", "day_of_week": "Montag",
              "start_time": "09:00", "end_time": "10:00", "type": "school"},
    )
    assert response.status_code == 200
    conn = database.get_db_connection(family_db)
    assert conn.execute("SELECT is_active FROM users WHERE id = 10").fetchone()[0] == 1
    assert conn.execute("SELECT is_active FROM users WHERE id = 11").fetchone()[0] == 0
    conn.close()
    conn = auth_database.get_auth_connection()
    assert conn.execute("SELECT is_active FROM accounts WHERE id = 2").fetchone()[0] == 1
    conn.close()


def test_family_isolation_roles_and_csrf(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")
    monkeypatch.setenv("KALENDAR_PUBLIC_URL", "http://testserver")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    with TestClient(main.app) as client:
        assert client.get("/api/users").status_code == 401
        admin = _register_admin(client, "admin@example.invalid", "One Family", sent_emails)
        first_family = client.get("/api/auth/family").json()
        csrf = client.cookies.get("kalendar_csrf")
        assert csrf
        assert client.get("/api/auth/me").headers["X-CSRF-Token"] == csrf

        assert client.post(
            "/api/users",
            json={"name": "Child", "role": "child_10"},
        ).status_code == 403
        response = client.post(
            "/api/users",
            json={"name": "Child", "role": "child_10"},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 200
        child_profile_id = response.json()["user_id"]

        assert client.post(
            "/api/blocks",
            json={
                "user_id": admin["profile_id"],
                "title": "Adult private item",
                "day_of_week": "Montag",
                "start_time": "09:00",
                "end_time": "10:00",
                "type": "school",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code == 200
        assert client.post(
            "/api/blocks",
            json={
                "user_id": child_profile_id,
                "title": "Child private item",
                "day_of_week": "Montag",
                "start_time": "10:00",
                "end_time": "11:00",
                "type": "school",
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code == 200
        categories = client.get("/api/blocks/categories").json()
        assert categories
        task = client.post(
            "/api/tasks",
            json={
                "title": "Family task",
                "color": "#228be6",
                "category_id": categories[0]["id"],
                "member_ids": [admin["profile_id"], child_profile_id],
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert task.status_code == 201

        invite = client.post(
            "/api/auth/invitations",
            json={
                "email": "child@example.invalid",
                "profile_id": child_profile_id,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert invite.status_code == 201
        assert "flow=accept-invitation" in sent_emails[-1]
        invitation = client.get("/api/auth/invitations")
        assert invitation.status_code == 200
        invitation_record = invitation.json()[0]
        assert invitation_record["email"] == "child@example.invalid"
        assert invitation_record["role"] == "child"
        assert invitation_record["profile_name"] == "Child"
        assert invitation_record["status"] == "pending"

        resent = client.post(
            f"/api/auth/invitations/{invitation_record['id']}/resend",
            headers={"X-CSRF-Token": csrf},
        )
        assert resent.status_code == 200
        assert "flow=accept-invitation" in sent_emails[-1]
        original_invitation_token = _token_from_email(sent_emails[-2])
        invitation_token = _token_from_email(sent_emails[-1])

        child_client = TestClient(main.app)
        assert child_client.post(
            "/api/auth/accept-invitation",
            json={
                "token": original_invitation_token,
                "display_name": "Child Login",
                "password": "Another-strong-password-456",
            },
        ).status_code == 400
        accepted = child_client.post(
            "/api/auth/accept-invitation",
            json={
                "token": invitation_token,
                "display_name": "Child Login",
                "password": "Another-strong-password-456",
            },
        )
        assert accepted.status_code == 201
        assert client.get("/api/auth/invitations").json()[0]["status"] == "accepted"
        login = child_client.post(
            "/api/auth/login",
            json={
                "email": "child@example.invalid",
                "password": "Another-strong-password-456",
            },
        )
        assert login.status_code == 200
        assert child_client.post(
            "/api/auth/request-password-reset",
            json={"email": "child@example.invalid"},
        ).status_code == 200
        reset_token = _token_from_email(sent_emails[-1])
        assert child_client.post(
            "/api/auth/reset-password",
            json={
                "token": reset_token,
                "password": "A-new-child-password-789",
            },
        ).status_code == 200
        assert child_client.post(
            "/api/auth/login",
            json={
                "email": "child@example.invalid",
                "password": "A-new-child-password-789",
            },
        ).status_code == 200
        child_csrf = child_client.cookies.get("kalendar_csrf")

        visible_users = child_client.get("/api/users").json()
        assert [user["id"] for user in visible_users] == [child_profile_id]
        visible_blocks = child_client.get("/api/blocks/all").json()
        assert [block["title"] for block in visible_blocks] == ["Child private item"]
        visible_tasks = child_client.get("/api/tasks").json()
        assert [item["title"] for item in visible_tasks] == ["Family task"]
        assert visible_tasks[0]["member_ids"] == [child_profile_id]
        assert child_client.get(f"/api/blocks/{admin['profile_id']}").status_code == 404
        assert child_client.get("/api/plans").status_code == 403
        assert child_client.get("/api/config/settings").status_code == 403
        assert child_client.post(
            "/api/users",
            json={"name": "Unauthorized", "role": "child_10"},
            headers={"X-CSRF-Token": child_csrf or ""},
        ).status_code == 403
        assert client.put(
            f"/api/users/{child_profile_id}/status-school",
            json={"status": "RED"},
            headers={"X-CSRF-Token": csrf},
        ).status_code == 200
        assert child_client.post(
            "/api/blocks",
            json={
                "user_id": child_profile_id,
                "title": "Restricted item",
                "day_of_week": "Dienstag",
                "start_time": "10:00",
                "end_time": "11:00",
                "type": "school",
            },
            headers={"X-CSRF-Token": child_csrf or ""},
        ).status_code == 403

        second_client = TestClient(main.app)
        _register_admin(second_client, "second@example.invalid", "Other Family", sent_emails)
        second_family = second_client.get("/api/auth/family").json()
        assert first_family["id"] != second_family["id"]
        assert first_family["name"] == "One Family"
        assert second_family["name"] == "Other Family"
        second_users = second_client.get("/api/users").json()
        assert [user["name"] for user in second_users] == ["Family Admin"]
        assert second_client.get("/api/blocks/all").json() == []
        assert second_client.get("/api/auth/accounts").json()[0]["email"] == "second@example.invalid"
        assert second_client.get("/api/auth/invitations").json() == []


def test_profile_visibility_cannot_be_changed_globally(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")
    monkeypatch.setenv("KALENDAR_PUBLIC_URL", "http://testserver")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    with TestClient(main.app) as client:
        _register_admin(client, "admin@example.invalid", "One Family", sent_emails)
        csrf = client.cookies.get("kalendar_csrf")
        response = client.post(
            "/api/users",
            json={"name": "Patrizia", "role": "child_10"},
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 200
        user_id = response.json()["user_id"]

        validation_calls: list[tuple[int, str, str]] = []

        def reject_role_change(user_id: int, role: str, family_id: str) -> None:
            validation_calls.append((user_id, role, family_id))
            raise HTTPException(
                status_code=409,
                detail="Die Profilrolle passt nicht mehr zu einem verknüpften Login-Konto.",
            )

        monkeypatch.setattr("routers.users.ensure_linked_account_role", reject_role_change)
        profile = {
            "name": "Patrizia",
            "role": "child_10",
            "color_code": "#228be6",
            "current_points": 0,
            "status_school": "GREEN",
            "status_sport": "BASE",
            "state_code": None,
            "is_active": False,
        }
        response = client.put(
            f"/api/users/{user_id}/profile",
            json=profile,
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 422
        assert validation_calls == []
        assert next(user for user in client.get("/api/users").json() if user["id"] == user_id)["is_active"] is True

        response = client.put(
            f"/api/users/{user_id}/profile",
            json={**profile, "role": "child_14", "is_active": True},
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 409
        assert len(validation_calls) == 1
        assert validation_calls[0][:2] == (user_id, "child_14")
        assert validation_calls[0][2]


def test_visibility_never_blocks_linked_accounts_and_legacy_blocks_can_be_released(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")
    monkeypatch.setenv("KALENDAR_PUBLIC_URL", "http://testserver")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    with TestClient(main.app) as client:
        _register_admin(client, "admin@example.invalid", "One Family", sent_emails)
        csrf = client.cookies.get("kalendar_csrf")
        profile_response = client.post(
            "/api/users",
            json={"name": "Patrizia", "role": "child_10"},
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert profile_response.status_code == 200
        profile_id = profile_response.json()["user_id"]
        family_id = client.get("/api/auth/me").json()["family_id"]

        conn = auth_database.get_auth_connection()
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts (
                    family_id, email, display_name, password_hash, role, profile_id,
                    email_verified, is_active, is_platform_admin, created_at
                ) VALUES (?, ?, ?, ?, 'child', ?, 1, 1, 0, ?)
                """,
                (
                    family_id,
                    "patrizia@example.invalid",
                    "Patrizia",
                    "unused",
                    profile_id,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            account_id = cursor.lastrowid
            conn.execute(
                """
                INSERT INTO sessions (
                    token_hash, account_id, csrf_hash, expires_at, created_at
                ) VALUES ('session-hash', ?, 'csrf-hash', '2999-01-01T00:00:00+00:00',
                          '2026-01-01T00:00:00+00:00')
                """,
                (account_id,),
            )
            conn.commit()
        finally:
            conn.close()

        profile = {
            "name": "Patrizia",
            "role": "child_10",
            "color_code": "#228be6",
            "current_points": 0,
            "status_school": "GREEN",
            "status_sport": "BASE",
            "state_code": None,
            "is_active": False,
        }
        response = client.put(
            f"/api/users/{profile_id}/profile",
            json=profile,
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 422

        conn = auth_database.get_auth_connection()
        try:
            account = conn.execute(
                "SELECT is_active FROM accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
            sessions = conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE account_id = ?",
                (account_id,),
            ).fetchone()[0]
        finally:
            conn.close()
        assert account["is_active"] == 1
        assert sessions == 1

        response = client.put(
            f"/api/auth/accounts/{account_id}",
            json={"role": "child", "profile_id": profile_id, "is_active": False},
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 422

        conn = auth_database.get_auth_connection()
        conn.execute("UPDATE accounts SET is_active = 0 WHERE id = ?", (account_id,))
        conn.commit()
        conn.close()
        conn = database.get_db_connection()
        conn.execute("UPDATE users SET is_active = 0 WHERE id = ?", (profile_id,))
        conn.commit()
        conn.close()
        response = client.put(
            f"/api/auth/accounts/{account_id}",
            json={"role": "child", "profile_id": profile_id, "is_active": True},
            headers={"X-CSRF-Token": csrf or ""},
        )
        assert response.status_code == 200


def test_legacy_calendar_requires_bootstrap_token(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")
    monkeypatch.setenv("KALENDAR_BOOTSTRAP_TOKEN", "a-legacy-calendar-bootstrap-secret")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    database.init_db()
    conn = database.get_db_connection()
    conn.execute("INSERT INTO users (name, role) VALUES ('Existing Adult', 'adult')")
    conn.commit()
    conn.close()

    with TestClient(main.app) as client:
        payload = {
            "family_name": "Existing Family",
            "display_name": "Owner",
            "email": "owner@example.invalid",
            "password": "A-strong-password-123",
        }
        assert client.post("/api/auth/register", json=payload).status_code == 403
        payload["bootstrap_token"] = "a-legacy-calendar-bootstrap-secret"
        assert client.post("/api/auth/register", json=payload).status_code == 202


def test_password_reset_revokes_sessions_and_token_is_single_use(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    with TestClient(main.app) as client:
        _register_admin(client, "admin@example.invalid", "One Family", sent_emails)
        unknown_reset = client.post(
            "/api/auth/request-password-reset",
            json={"email": "unknown@example.invalid"},
        )
        assert unknown_reset.status_code == 200
        conn = auth_database.get_auth_connection()
        try:
            conn.execute(
                "UPDATE accounts SET email_verified = 0 WHERE email = ?",
                ("admin@example.invalid",),
            )
            conn.commit()
        finally:
            conn.close()
        unverified_reset = client.post(
            "/api/auth/request-password-reset",
            json={"email": "admin@example.invalid"},
        )
        assert unverified_reset.status_code == 200
        conn = auth_database.get_auth_connection()
        try:
            conn.execute(
                "UPDATE accounts SET email_verified = 1 WHERE email = ?",
                ("admin@example.invalid",),
            )
            conn.commit()
        finally:
            conn.close()
        monkeypatch.delenv("KALENDAR_SMTP_HOST")
        assert client.post(
            "/api/auth/request-password-reset",
            json={"email": "admin@example.invalid"},
        ).status_code == 503
        monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
        monkeypatch.setattr(
            "routers.auth._send_email",
            lambda recipient, subject, body: (_ for _ in ()).throw(
                HTTPException(
                    status_code=503,
                    detail="E-Mail konnte nicht versendet werden. Bitte später erneut versuchen.",
                )
            ),
        )
        assert client.post(
            "/api/auth/request-password-reset",
            json={"email": "admin@example.invalid"},
        ).status_code == 503
        monkeypatch.setattr(
            "routers.auth._send_email",
            lambda recipient, subject, body: sent_emails.append(body),
        )
        csrf = client.cookies.get("kalendar_csrf")
        request_reset = client.post(
            "/api/auth/request-password-reset",
            json={"email": "admin@example.invalid"},
        )
        assert request_reset.status_code == 200
        reset_token = _token_from_email(sent_emails[-1])

        updated_password = "A-different-password-789"
        reset_response = client.post(
            "/api/auth/reset-password",
            json={"token": reset_token, "password": updated_password},
        )
        assert reset_response.status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.post(
            "/api/auth/reset-password",
            json={"token": reset_token, "password": "Third-strong-password-012"},
        ).status_code == 400
        assert client.post(
            "/api/auth/login",
            json={
                "email": "admin@example.invalid",
                "password": "A-strong-password-123",
            },
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": "admin@example.invalid", "password": updated_password},
        ).status_code == 200
        assert client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": client.cookies.get("kalendar_csrf") or csrf or ""},
        ).status_code == 200

    conn = auth_database.get_auth_connection()
    try:
        reset_logs = conn.execute(
            """
            SELECT email, status, family_id, account_id, detail
            FROM password_reset_logs ORDER BY id
            """
        ).fetchall()
    finally:
        conn.close()
    assert [row["status"] for row in reset_logs] == [
        "account_not_found",
        "email_not_verified",
        "smtp_not_configured",
        "smtp_send_failed",
        "smtp_accepted",
    ]
    assert reset_logs[0]["family_id"] is None
    assert reset_logs[1]["family_id"] == reset_logs[2]["family_id"]
    assert reset_logs[3]["family_id"] == reset_logs[4]["family_id"]
    assert reset_logs[3]["account_id"] == reset_logs[4]["account_id"]
    assert "Token" not in reset_logs[4]["detail"]
    assert auth_database.clear_password_reset_logs() == 5
    conn = auth_database.get_auth_connection()
    try:
        assert conn.execute("SELECT COUNT(*) FROM password_reset_logs").fetchone()[0] == 0
    finally:
        conn.close()


def test_family_backup_directories_are_isolated(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))

    with database.use_database_file(database_path):
        default_backup_dir = backup_service.get_backup_directory()
    with database.use_database_file(tmp_path / "families" / "first.sqlite3"):
        first_backup_dir = backup_service.get_backup_directory()
    with database.use_database_file(tmp_path / "families" / "second.sqlite3"):
        second_backup_dir = backup_service.get_backup_directory()

    assert default_backup_dir == tmp_path / "backups"
    assert first_backup_dir != second_backup_dir


def test_platform_statistics_are_restricted_and_aggregate_families(tmp_path, monkeypatch):
    database_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(database_path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_COOKIE_SECURE", "false")
    monkeypatch.setenv("KALENDAR_SMTP_HOST", "mail.invalid")
    monkeypatch.setenv("KALENDAR_SMTP_FROM", "calendar@example.invalid")
    monkeypatch.setenv("KALENDAR_PUBLIC_URL", "http://testserver")

    sent_emails: list[str] = []
    monkeypatch.setattr(
        "routers.auth._send_email",
        lambda recipient, subject, body: sent_emails.append(body),
    )

    with TestClient(main.app) as platform_client:
        platform_account = _register_admin(
            platform_client,
            "platform@example.invalid",
            "Platform Family",
            sent_emails,
        )
        assert platform_account["is_platform_admin"] is False
        assert platform_client.get("/api/platform/statistics").status_code == 403

        with TestClient(main.app) as family_client:
            family_account = _register_admin(
                family_client,
                "family@example.invalid",
                "Second Family",
                sent_emails,
            )
            family = auth_database.get_family(family_account["family_id"])
            family_database = auth_database.get_family_db_path(family["db_key"])
            with database.use_database_file(family_database):
                conn = database.get_db_connection()
                try:
                    additional_profile_cursor = conn.execute(
                        "INSERT INTO users (name, role) VALUES (?, ?)",
                        ("Additional profile", "child_10"),
                    )
                    additional_profile_id = additional_profile_cursor.lastrowid
                    conn.execute(
                        """
                        INSERT INTO time_blocks (
                            user_id, title, day_of_week, start_time, end_time, type
                        ) VALUES (?, 'Personal block', 'Montag', '09:00', '10:00', 'school')
                        """,
                        (family_account["profile_id"],),
                    )
                    conn.execute(
                        """
                        INSERT INTO categories (value, label, color, default_short)
                        VALUES ('delete-test', 'Delete test', '#228be6', 'DT')
                        """
                    )
                    category_id = conn.execute(
                        "SELECT id FROM categories WHERE value = 'delete-test'"
                    ).fetchone()["id"]
                    task_cursor = conn.execute(
                        "INSERT INTO tasks (title, color, category_id) VALUES (?, ?, ?)",
                        ("Shared task", "#228be6", category_id),
                    )
                    task_id = task_cursor.lastrowid
                    conn.executemany(
                        "INSERT INTO task_participants (task_id, user_id) VALUES (?, ?)",
                        [
                            (task_id, family_account["profile_id"]),
                            (task_id, additional_profile_id),
                        ],
                    )
                    private_task_cursor = conn.execute(
                        "INSERT INTO tasks (title, color, category_id) VALUES (?, ?, ?)",
                        ("Personal task", "#228be6", category_id),
                    )
                    private_task_id = private_task_cursor.lastrowid
                    conn.execute(
                        "INSERT INTO task_participants (task_id, user_id) VALUES (?, ?)",
                        (private_task_id, family_account["profile_id"]),
                    )
                    conn.execute(
                        "INSERT INTO person_event_types (user_id, name, color) VALUES (?, ?, ?)",
                        (family_account["profile_id"], "Personal event", "#228be6"),
                    )
                    conn.execute(
                        """
                        INSERT INTO plans (
                            name, start_day, end_day, hours_count, hours_json
                        ) VALUES ('Test plan', 'Montag', 'Freitag', 1, '[]')
                        """
                    )
                    plan_id = conn.execute(
                        "SELECT id FROM plans WHERE name = 'Test plan'"
                    ).fetchone()["id"]
                    assignment_cursor = conn.execute(
                        """
                        INSERT INTO user_plan_assignments (user_id, plan_id, title)
                        VALUES (?, ?, 'Assigned test plan')
                        """,
                        (family_account["profile_id"], plan_id),
                    )
                    conn.execute(
                        """
                        INSERT INTO time_blocks (
                            user_id, title, day_of_week, start_time, end_time, type,
                            plan_assignment_id
                        ) VALUES (?, 'Plan block', 'Dienstag', '11:00', '12:00', 'plan', ?)
                        """,
                        (family_account["profile_id"], assignment_cursor.lastrowid),
                    )
                    conn.commit()
                finally:
                    conn.close()

            assert family_client.get("/api/platform/statistics").status_code == 403

        conn = auth_database.get_auth_connection()
        try:
            cursor = conn.execute(
                "UPDATE accounts SET is_platform_admin = 1 WHERE email = ?",
                ("platform@example.invalid",),
            )
            conn.commit()
            assert cursor.rowcount == 1
        finally:
            conn.close()

        assert platform_client.get("/api/auth/me").json()["is_platform_admin"] is True
        csrf = platform_client.cookies.get("kalendar_csrf")
        assert csrf
        assert platform_client.delete(
            f"/api/platform/accounts/{platform_account['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code == 400
        statistics = platform_client.get("/api/platform/statistics")
        assert statistics.status_code == 200
        assert statistics.json() == {
            "calendar_count": 2,
            "calendars_created_last_30_days": 2,
            "account_count": 2,
            "accounts": [
                {
                    "id": family_account["id"],
                    "name": "Family Admin",
                    "email": "family@example.invalid",
                    "is_platform_admin": False,
                },
                {
                    "id": platform_account["id"],
                    "name": "Family Admin",
                    "email": "platform@example.invalid",
                    "is_platform_admin": True,
                },
            ],
            "active_account_count": 2,
            "verified_account_count": 2,
            "accounts_created_last_30_days": 2,
            "profile_count": 3,
            "time_block_count": 2,
            "task_count": 2,
        }

        deleted = platform_client.delete(
            f"/api/platform/accounts/{family_account['id']}",
            headers={"X-CSRF-Token": csrf},
        )
        assert deleted.status_code == 204

        conn = auth_database.get_auth_connection()
        try:
            assert conn.execute(
                "SELECT 1 FROM accounts WHERE id = ?",
                (family_account["id"],),
            ).fetchone() is None
        finally:
            conn.close()

        with database.use_database_file(family_database):
            conn = database.get_db_connection()
            try:
                assert conn.execute(
                    "SELECT 1 FROM users WHERE id = ?",
                    (family_account["profile_id"],),
                ).fetchone() is None
                assert conn.execute(
                    "SELECT COUNT(*) FROM time_blocks WHERE user_id = ?",
                    (family_account["profile_id"],),
                ).fetchone()[0] == 0
                assert conn.execute(
                    "SELECT COUNT(*) FROM person_event_types WHERE user_id = ?",
                    (family_account["profile_id"],),
                ).fetchone()[0] == 0
                assert conn.execute(
                    "SELECT COUNT(*) FROM user_plan_assignments WHERE user_id = ?",
                    (family_account["profile_id"],),
                ).fetchone()[0] == 0
                assert conn.execute(
                    "SELECT COUNT(*) FROM task_participants WHERE task_id = ?",
                    (task_id,),
                ).fetchone()[0] == 1
                assert conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE id = ?",
                    (task_id,),
                ).fetchone()[0] == 1
                assert conn.execute(
                    "SELECT COUNT(*) FROM tasks WHERE id = ?",
                    (private_task_id,),
                ).fetchone()[0] == 0
                assert conn.execute(
                    "SELECT 1 FROM users WHERE id = ?",
                    (additional_profile_id,),
                ).fetchone() is not None
            finally:
                conn.close()
