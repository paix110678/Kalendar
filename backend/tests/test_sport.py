import asyncio
import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

import auth_database
import database
import ocr
from routers import auth, sport
from security import AccountContext


@pytest.fixture
def setup_sport(tmp_path, monkeypatch):
    family_db = tmp_path / "family.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(family_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    database.init_db(family_db)
    auth_database.init_auth_db()
    calendar = database.get_db_connection(family_db)
    calendar.executemany("INSERT INTO users (id, name, role) VALUES (?, ?, ?)", [
        (20, "Alex", "child_10"), (30, "Sam", "child_14"), (40, "Kim", "child_10"),
    ])
    calendar.commit()
    calendar.close()
    conn = auth_database.get_auth_connection()
    conn.execute("INSERT INTO families (id, name, db_key, created_at) VALUES ('f', 'Familie', 'default', '2026')")
    conn.execute("INSERT INTO families (id, name, db_key, created_at) VALUES ('other', 'Andere', 'other', '2026')")
    for account_id, family, role in [(1, "f", "admin"), (2, "f", "child"), (3, "f", "teen"),
                                     (4, "f", "adult"), (5, "other", "child"), (6, "f", "guest")]:
        conn.execute(
            """INSERT INTO accounts (id, family_id, email, display_name, password_hash, role, profile_id, created_at)
               VALUES (?, ?, ?, ?, 'hash', ?, ?, '2026')""",
            (account_id, family, f"{account_id}@example.invalid", f"Person {account_id}", role,
             {2: 20, 3: 30}.get(account_id)),
        )
    conn.commit()
    conn.close()
    return family_db


def account(db: Path, account_id: int, role: str, family: str = "f") -> AccountContext:
    return AccountContext(id=account_id, family_id=family, email="test@example.invalid",
                          display_name=f"Person {account_id}", role=role, profile_id={2: 20, 3: 30}.get(account_id),
                          is_platform_admin=False, db_file=db)


def test_sport_data_is_encrypted_and_parents_can_access_only_family_children(setup_sport):
    db = setup_sport
    parent = account(db, 1, "admin")
    child = account(db, 2, "child")
    sibling = account(db, 3, "teen")
    entry = sport.SportEntry(date="2026-11-30", source="Garmin", recognized_text="Privater Text",
                             metrics=[sport.SportMetric(name="Gewicht", value=72.5, unit="kg")])
    goal = sport.SportGoal(title="Mehr Bewegung", description="Jeden Tag spazieren")
    with database.use_database_file(db):
        created = sport.create_entry(2, entry, child)
        saved_goal = sport.create_goal(2, goal, parent)
        assert sport.get_entries(2, parent) == [created]
        assert sport.get_goals(2, child) == [saved_goal]
        assert {(person["type"], person["id"]) for person in sport.list_people(parent)} == {
            ("account", 1), ("profile", 20), ("profile", 30), ("profile", 40),
        }
        assert {(person["type"], person["id"]) for person in sport.list_people(child)} == {("profile", 20)}
        conn = database.get_db_connection()
        stored = " ".join(row[0] for row in conn.execute("SELECT encrypted_data FROM sport_items"))
        conn.close()
        for secret in ("Gewicht", "72.5", "Privater Text", "Mehr Bewegung", "Jeden Tag"):
            assert secret not in stored

        conn = database.get_db_connection()
        conn.execute(
            "INSERT INTO sport_items (family_id, account_id, kind, encrypted_data) VALUES (?, ?, ?, ?)",
            ("other", 2, "entry", stored.split()[0]),
        )
        conn.commit()
        conn.close()
        assert sport.get_entries(2, child) == [created]

        for denied, target in [(sibling, 2), (child, 3), (parent, 4), (parent, 5),
                               (account(db, 6, "guest"), 6)]:
            with pytest.raises(HTTPException) as error:
                sport.get_entries(target, denied)
            assert error.value.status_code == 404
        with pytest.raises(HTTPException):
            sport.delete_entry(2, created["id"], sibling)
        with pytest.raises(HTTPException):
            sport.update_entry(2, created["id"], entry, sibling)
        updated = sport.update_goal(2, saved_goal["id"], sport.SportGoal(title="Erreicht", achieved=True), parent)
        assert sport.get_goals(2, child) == [updated]
        sport.delete_goal(2, saved_goal["id"], child)
        sport.delete_entry(2, created["id"], parent)
        assert sport.get_entries(2, child) == []


def test_sport_ocr_requires_access_and_uses_local_recognition(setup_sport, monkeypatch):
    db = setup_sport
    image = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(image, format="PNG")

    class Request:
        async def stream(self):
            yield image.getvalue()

    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"Schritte: 1234")

    monkeypatch.setattr(ocr.subprocess, "run", run)
    assert asyncio.run(sport.recognize(2, Request(), account(db, 1, "admin"))) == {"text": "Schritte: 1234"}
    assert calls[0][0] == ["tesseract", "stdin", "stdout", "-l", "deu"]
    assert calls[0][1]["input"] == image.getvalue()
    with pytest.raises(HTTPException):
        asyncio.run(sport.recognize(2, Request(), account(db, 3, "teen")))
    assert len(calls) == 1


def test_account_deletion_removes_sport_data(setup_sport):
    db = setup_sport
    with database.use_database_file(db):
        sport.create_goal(2, sport.SportGoal(title="Ziel"), account(db, 2, "child"))
        sport.create_goal(3, sport.SportGoal(title="Anderes Ziel"), account(db, 3, "teen"))
        conn = database.get_db_connection()
        message = conn.execute(
            """INSERT INTO family_messages (type, profile_id, source_id, encrypted_content, created_at)
               VALUES ('vocabulary_completed', 20, 1, 'encrypted', '2026-01-01')"""
        )
        conn.execute(
            """INSERT INTO family_message_acknowledgements (message_id, account_id, acknowledged_at)
               VALUES (?, 2, '2026-01-02')""",
            (message.lastrowid,),
        )
        conn.commit()
        conn.close()
        auth.delete_account(2, account(db, 1, "admin"))
        conn = database.get_db_connection()
        assert [row[0] for row in conn.execute("SELECT account_id FROM sport_items")] == [3]
        assert conn.execute("SELECT COUNT(*) FROM family_messages").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM family_message_acknowledgements").fetchone()[0] == 0
        conn.close()


def test_http_validation_does_not_expose_sport_data(setup_sport, monkeypatch, capsys):
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    actor = account(setup_sport, 2, "child")
    monkeypatch.setattr(main, "load_session", lambda token: (actor, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    response = client.post(
        "/api/sport/accounts/2/entries", headers={"X-CSRF-Token": "test"},
        json={"date": "invalid", "recognized_text": "Privater Gesundheitswert", "metrics": []},
    )
    assert response.status_code == 422
    assert "Privater Gesundheitswert" not in response.text
    assert "Privater Gesundheitswert" not in capsys.readouterr().out


def test_http_parent_can_use_child_data_but_not_other_adults(setup_sport, monkeypatch):
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    active_actor = [account(setup_sport, 2, "child")]
    monkeypatch.setattr(main, "load_session", lambda token: (active_actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    response = client.post(
        "/api/sport/accounts/2/entries", headers={"X-CSRF-Token": "test"},
        json={"date": "2026-11-30", "source": "Fitbit", "metrics": [{"name": "Schritte", "value": 500}]},
    )
    assert response.status_code == 201
    active_actor[0] = account(setup_sport, 1, "admin")
    assert client.get("/api/sport/accounts/2/entries").json() == [response.json()]
    assert client.get("/api/sport/accounts/4/entries").status_code == 404
    active_actor[0] = account(setup_sport, 3, "teen")
    assert client.get("/api/sport/accounts/2/entries").status_code == 404


def test_missing_key_blocks_sport_storage(setup_sport, monkeypatch):
    monkeypatch.delenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", raising=False)
    with database.use_database_file(setup_sport):
        with pytest.raises(HTTPException) as error:
            sport.create_goal(2, sport.SportGoal(title="Ziel"), account(setup_sport, 2, "child"))
        assert error.value.status_code == 503


def test_parent_can_use_child_profiles_without_accounts_and_child_access_is_isolated(setup_sport):
    db = setup_sport
    parent = account(db, 1, "admin")
    child = account(db, 2, "child")
    sibling = account(db, 3, "teen")
    goal = sport.SportGoal(title="Radfahren")
    with database.use_database_file(db):
        created = sport.create_profile_goal(40, goal, parent)
        assert sport.get_profile_goals(40, parent) == [created]
        with pytest.raises(HTTPException):
            sport.get_profile_goals(40, child)
        with pytest.raises(HTTPException):
            sport.get_profile_goals(20, sibling)
        own = sport.create_profile_goal(20, goal, child)
        assert sport.get_profile_goals(20, parent) == [own]
        conn = database.get_db_connection()
        stored = conn.execute("SELECT encrypted_data FROM sport_profile_items WHERE user_id = 40").fetchone()[0]
        assert "Radfahren" not in stored
        database.delete_user_profile_data(conn, 40)
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM sport_profile_items WHERE user_id = 40").fetchone()[0] == 0
        conn.close()


def test_linked_child_account_data_is_migrated_once_to_profile(setup_sport):
    db = setup_sport
    child = account(db, 2, "child")
    parent = account(db, 1, "admin")
    with database.use_database_file(db):
        sport.create_goal(2, sport.SportGoal(title="Vorhandenes Ziel"), child)
        migrated = sport.get_profile_goals(20, parent)
        assert len(migrated) == 1 and migrated[0]["title"] == "Vorhandenes Ziel"
        assert sport.get_profile_goals(20, child) == migrated
        assert sport.get_goals(2, child) == []


def test_http_parent_can_select_child_without_login_and_other_children_cannot(setup_sport, monkeypatch):
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    active_actor = [account(setup_sport, 1, "admin")]
    monkeypatch.setattr(main, "load_session", lambda token: (active_actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    assert {"id": 40, "name": "Kim", "type": "profile"} in client.get("/api/sport/people").json()
    created = client.post("/api/sport/profiles/40/goals", headers={"X-CSRF-Token": "test"},
                          json={"title": "Radfahren"})
    assert created.status_code == 201
    assert client.get("/api/sport/profiles/40/goals").json() == [created.json()]
    active_actor[0] = account(setup_sport, 2, "child")
    assert client.get("/api/sport/profiles/40/goals").status_code == 404
