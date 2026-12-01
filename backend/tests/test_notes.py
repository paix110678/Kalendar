from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi.testclient import TestClient
import pytest

import database
import auth_database
import backup_service
from routers import notes
from security import AccountContext


def account(account_id, profile_id, db_path):
    return AccountContext(account_id, "family", f"{account_id}@example.invalid", "Person",
                          "adult", profile_id, False, Path(db_path))


def test_notes_are_private_and_initialized_in_each_family(tmp_path, monkeypatch, capsys):
    import main
    first = tmp_path / "first.sqlite3"
    second = tmp_path / "second.sqlite3"
    database.init_db(first)
    database.init_db(second)
    for db in (first, second):
        conn = database.get_db_connection(db)
        conn.executemany("INSERT INTO users (id, name, role) VALUES (?, ?, 'adult')", [(1, "A"), (2, "B")])
        conn.commit()
        conn.close()
    monkeypatch.setattr(notes, "cipher_suite", Fernet(Fernet.generate_key()))
    active = [account(1, 1, first)]
    monkeypatch.setattr(main, "load_session", lambda token: (active[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    payload = {"title": "Privater Titel", "content": "Privater Inhalt", "priority": 2, "user_id": 1}
    response = client.post("/api/notes/create", headers=headers, json=payload)
    assert response.status_code == 201
    note_id = response.json()["id"]
    conn = database.get_db_connection(first)
    row = conn.execute("SELECT title, content FROM notes WHERE id = ?", (note_id,)).fetchone()
    conn.close()
    assert row["title"] != payload["title"] and row["content"] != payload["content"]
    assert client.get("/api/notes/user/1").json()[0]["content"] == payload["content"]
    updated = {**payload, "content": "Geänderter Inhalt"}
    assert client.put(f"/api/notes/{note_id}", headers=headers, json=updated).status_code == 200
    assert client.get("/api/notes/user/1").json()[0]["content"] == "Geänderter Inhalt"
    invalid = client.post("/api/notes/create", headers=headers, json={**payload, "priority": "invalid"})
    assert invalid.status_code == 422
    assert payload["content"] not in invalid.text

    active[0] = account(2, 2, first)
    assert client.get("/api/notes/user/1").status_code == 404
    assert client.post("/api/notes/create", headers=headers, json=payload).status_code == 404
    assert client.put(f"/api/notes/{note_id}", headers=headers, json={**payload, "user_id": 2}).status_code == 404
    assert client.delete(f"/api/notes/{note_id}", headers=headers).status_code == 404
    active[0] = account(3, None, first)
    assert client.get("/api/notes/user/1").status_code == 404
    active[0] = account(4, 1, second)
    assert client.get("/api/notes/user/1").json() == []
    assert client.delete(f"/api/notes/{note_id}", headers=headers).status_code == 404
    active[0] = account(1, 1, first)
    assert client.delete(f"/api/notes/{note_id}", headers=headers).status_code == 200
    assert client.get("/api/notes/user/1").json() == []
    output = capsys.readouterr()
    assert payload["title"] not in output.out + output.err
    assert payload["content"] not in output.out + output.err
    assert "Geänderter Inhalt" not in output.out + output.err


def test_unreadable_notes_report_error_instead_of_disappearing(tmp_path, monkeypatch):
    import main
    path = tmp_path / "family.sqlite3"
    database.init_db(path)
    conn = database.get_db_connection(path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
    conn.execute("INSERT INTO notes (user_id, title, content) VALUES (1, 'invalid', 'invalid')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(notes, "cipher_suite", Fernet(Fernet.generate_key()))
    monkeypatch.setattr(main, "load_session", lambda token: (account(1, 1, path), "csrf"))
    client = TestClient(main.app, cookies={"kalendar_session": "test"})
    response = client.get("/api/notes/user/1")
    assert response.status_code == 503
    assert "invalid" not in response.text


def test_invalid_existing_key_is_not_replaced(tmp_path, monkeypatch):
    key_path = tmp_path / ".notes_key"
    key_path.write_bytes(b"invalid-key")
    monkeypatch.setattr(notes, "ENCRYPTION_KEY_FILE", key_path)
    with pytest.raises(ValueError):
        notes._load_or_create_key()
    assert key_path.read_bytes() == b"invalid-key"


def test_new_key_is_persisted_and_reused(tmp_path, monkeypatch):
    key_path = tmp_path / "new" / ".notes_key"
    monkeypatch.setattr(notes, "ENCRYPTION_KEY_FILE", key_path)
    first = notes._load_or_create_key()
    assert key_path.exists()
    assert notes._load_or_create_key() == first


def test_key_write_failure_is_not_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "ENCRYPTION_KEY_FILE", tmp_path / ".notes_key")
    def fail_open(*args):
        raise PermissionError("test")
    monkeypatch.setattr(notes.os, "open", fail_open)
    with pytest.raises(PermissionError):
        notes._load_or_create_key()


def test_previous_key_allows_old_notes_and_backups_without_encrypting_new_notes_with_it(tmp_path, monkeypatch):
    import main
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    old_cipher, new_cipher = Fernet(old_key), Fernet(new_key)
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", new_key.decode())
    monkeypatch.setenv("NOTES_PREVIOUS_ENCRYPTION_KEY", old_key.decode())
    monkeypatch.setattr(notes, "cipher_suite", notes._create_cipher_suite())
    path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
        conn.execute(
            "INSERT INTO notes (user_id, title, content) VALUES (1, ?, ?)",
            (old_cipher.encrypt(b"Old title").decode(), old_cipher.encrypt(b"Old content").decode()),
        )
        conn.commit()
    finally:
        conn.close()
    backup_id = backup_service.create_backup()["id"]
    monkeypatch.setattr(main, "load_session", lambda token: (account(1, 1, path), "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    assert client.get("/api/notes/user/1").json()[0]["content"] == "Old content"
    payload = {"title": "New title", "content": "New content", "priority": 1, "user_id": 1}
    assert client.post("/api/notes/create", headers={"X-CSRF-Token": "test"}, json=payload).status_code == 201
    conn = database.get_db_connection()
    try:
        new_note = conn.execute("SELECT title, content FROM notes ORDER BY id DESC LIMIT 1").fetchone()
        assert new_cipher.decrypt(new_note["content"].encode()) == b"New content"
        with pytest.raises(InvalidToken):
            old_cipher.decrypt(new_note["content"].encode())
    finally:
        conn.close()
    restore = backup_service.restore_backup(backup_id)
    restored = client.get("/api/notes/user/1")
    assert restored.status_code == 200
    assert restored.json()[0]["content"] == "Old content"
    backup_service.restore_backup(restore["recovery_backup_id"])
    mixed = client.get("/api/notes/user/1")
    assert mixed.status_code == 200
    assert {note["content"] for note in mixed.json()} == {"Old content", "New content"}
    monkeypatch.delenv("NOTES_PREVIOUS_ENCRYPTION_KEY")
    monkeypatch.setattr(notes, "cipher_suite", notes._create_cipher_suite())
    assert client.get("/api/notes/user/1").status_code == 503


def test_previous_key_requires_an_explicit_valid_primary_key(monkeypatch):
    monkeypatch.delenv("NOTES_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("NOTES_PREVIOUS_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with pytest.raises(ValueError, match="NOTES_ENCRYPTION_KEY"):
        notes._create_cipher_suite()
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("NOTES_PREVIOUS_ENCRYPTION_KEY", "invalid")
    with pytest.raises(ValueError):
        notes._create_cipher_suite()


def test_notes_survive_database_reinitialization_and_are_removed_with_profile(tmp_path):
    path = tmp_path / "family.sqlite3"
    database.init_db(path)
    conn = database.get_db_connection(path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
    conn.execute("INSERT INTO users (id, name, role) VALUES (2, 'B', 'adult')")
    conn.execute("INSERT INTO notes (user_id, title, content) VALUES (1, 'encrypted', 'encrypted')")
    conn.execute("INSERT INTO notes (user_id, title, content) VALUES (2, 'encrypted', 'encrypted')")
    conn.commit()
    conn.close()
    database.init_db(path)
    conn = database.get_db_connection(path)
    assert conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 2
    database.delete_user_profile_data(conn, 1)
    assert [row["user_id"] for row in conn.execute("SELECT user_id FROM notes")] == [2]
    conn.close()
