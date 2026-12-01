import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet, InvalidToken

import auth_database
import backup_service
import database
import rotate_notes_copy


def _insert_note(conn, cipher, title, content):
    conn.execute(
        "INSERT INTO notes (user_id, title, content, created_at, updated_at) VALUES (1, ?, ?, 'before', 'after')",
        (cipher.encrypt(title.encode()).decode(), cipher.encrypt(content.encode()).decode()),
    )


def test_rotated_copy_preserves_source_and_restores_mixed_notes(tmp_path, monkeypatch):
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    old_cipher, new_cipher = Fernet(old_key), Fernet(new_key)
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "converted.sqlite3"
    database.init_db(source)
    conn = database.get_db_connection(source)
    try:
        conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
        _insert_note(conn, old_cipher, "Old", "Old content")
        _insert_note(conn, new_cipher, "New", "New content")
        conn.execute("PRAGMA user_version = 17")
        conn.commit()
    finally:
        conn.close()
    digest = hashlib.sha256(source.read_bytes()).digest()
    conn = database.get_db_connection(source)
    try:
        old_token = conn.execute("SELECT content FROM notes WHERE id = 1").fetchone()["content"].encode()
        original_payload = backup_service._serialize_connection(conn, "test")
    finally:
        conn.close()

    assert rotate_notes_copy.rotate_copy(source, destination, old_key, new_key) == 2
    assert hashlib.sha256(source.read_bytes()).digest() == digest
    assert old_token not in destination.read_bytes()
    with sqlite3.connect(destination) as converted:
        rows = converted.execute("SELECT title, content, created_at, updated_at FROM notes ORDER BY id").fetchall()
        assert converted.execute("PRAGMA user_version").fetchone()[0] == 17
        assert converted.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert [(new_cipher.decrypt(row[0].encode()), new_cipher.decrypt(row[1].encode())) for row in rows] == [
            (b"Old", b"Old content"), (b"New", b"New content")
        ]
        assert all(row[2:] == ("before", "after") for row in rows)
        with pytest.raises(InvalidToken):
            old_cipher.decrypt(rows[0][1].encode())
        converted.row_factory = sqlite3.Row
        payload = backup_service._serialize_connection(converted, "test")
    assert [table for table in payload["tables"] if table["name"] != "notes"] == [
        table for table in original_payload["tables"] if table["name"] != "notes"
    ]
    assert payload["schema"] == original_payload["schema"]
    assert payload["sequences"] == original_payload["sequences"]

    live = tmp_path / "live.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    backup_service.restore_uploaded_backup(payload)
    conn = database.get_db_connection()
    try:
        assert [new_cipher.decrypt(row["content"].encode()) for row in conn.execute(
            "SELECT content FROM notes ORDER BY id"
        )] == [b"Old content", b"New content"]
    finally:
        conn.close()


@pytest.mark.parametrize(
    "failure", ["wrong-key", "corrupt", "missing-table", "same-key", "equivalent-key", "trigger"]
)
def test_rotation_failure_preserves_source_and_removes_incomplete_copy(tmp_path, failure):
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "converted.sqlite3"
    database.init_db(source)
    conn = database.get_db_connection(source)
    try:
        conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
        _insert_note(conn, Fernet(old_key), "Title", "Content")
        _insert_note(conn, Fernet(old_key), "Second", "Second content")
        if failure == "corrupt":
            conn.execute("UPDATE notes SET content = 'not-a-token' WHERE id = 2")
        if failure == "missing-table":
            conn.execute("DROP TABLE notes")
        if failure == "trigger":
            conn.execute("CREATE TRIGGER notes_update AFTER UPDATE ON notes BEGIN DELETE FROM users; END")
        conn.commit()
    finally:
        conn.close()
    digest = hashlib.sha256(source.read_bytes()).digest()
    if failure == "wrong-key":
        old_key = Fernet.generate_key()
    if failure == "same-key":
        new_key = old_key
    if failure == "equivalent-key":
        new_key = b"!" + old_key
    with pytest.raises((ValueError, sqlite3.Error)):
        rotate_notes_copy.rotate_copy(source, destination, old_key, new_key)
    assert not destination.exists()
    assert hashlib.sha256(source.read_bytes()).digest() == digest


def test_cli_refuses_existing_destination_and_never_prints_keys(tmp_path):
    source, destination = tmp_path / "source.sqlite3", tmp_path / "destination.sqlite3"
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    old_file, new_file = tmp_path / "old.key", tmp_path / "new.key"
    old_file.write_bytes(old_key)
    new_file.write_bytes(new_key)
    database.init_db(source)
    destination.write_bytes(b"existing file")
    command = [
        sys.executable, str(Path(rotate_notes_copy.__file__)), str(source), str(destination),
        "--old-key-file", str(old_file), "--new-key-file", str(new_file),
    ]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert destination.read_bytes() == b"existing file"
    assert old_key.decode() not in result.stdout + result.stderr
    assert new_key.decode() not in result.stdout + result.stderr
    destination.unlink()
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert destination.is_file()
    assert old_key.decode() not in result.stdout + result.stderr
    assert new_key.decode() not in result.stdout + result.stderr


def test_existing_destination_sidecar_is_preserved(tmp_path):
    source, destination = tmp_path / "source.sqlite3", tmp_path / "destination.sqlite3"
    database.init_db(source)
    sidecar = Path(str(destination) + "-wal")
    sidecar.write_bytes(b"existing file")
    with pytest.raises(FileExistsError):
        rotate_notes_copy.rotate_copy(source, destination, Fernet.generate_key(), Fernet.generate_key())
    assert not destination.exists()
    assert sidecar.read_bytes() == b"existing file"


def test_rotated_json_backup_preserves_other_data_and_restores(tmp_path, monkeypatch):
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    old_cipher, new_cipher = Fernet(old_key), Fernet(new_key)
    live = tmp_path / "live.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    conn = database.get_db_connection()
    try:
        conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
        _insert_note(conn, old_cipher, "Alt", "Alter Inhalt")
        _insert_note(conn, new_cipher, "Neu", "Neuer Inhalt")
        conn.commit()
    finally:
        conn.close()
    original = backup_service.download_backup(backup_service.create_backup()["id"])
    original_bytes = original.read_bytes()
    original_payload = backup_service._load_backup(original)
    converted = tmp_path / "converted.json"
    assert rotate_notes_copy.rotate_backup_copy(original, converted, old_key, new_key) == 2
    assert original.read_bytes() == original_bytes
    payload = backup_service._load_backup(converted)
    assert {key: value for key, value in payload.items() if key != "tables"} == {
        key: value for key, value in original_payload.items() if key != "tables"
    }
    assert [table for table in payload["tables"] if table["name"] != "notes"] == [
        table for table in original_payload["tables"] if table["name"] != "notes"
    ]
    backup_service.restore_uploaded_backup(payload)
    conn = database.get_db_connection()
    try:
        rows = conn.execute("SELECT title, content, created_at, updated_at FROM notes ORDER BY id").fetchall()
        assert [(new_cipher.decrypt(row["title"].encode()), new_cipher.decrypt(row["content"].encode())) for row in rows] == [
            ("Alt".encode(), "Alter Inhalt".encode()), ("Neu".encode(), "Neuer Inhalt".encode())
        ]
        assert all((row["created_at"], row["updated_at"]) == ("before", "after") for row in rows)
        with pytest.raises(InvalidToken):
            old_cipher.decrypt(rows[0]["content"].encode())
    finally:
        conn.close()


@pytest.mark.parametrize("failure", ["wrong-key", "corrupt-note", "missing-column", "invalid-json", "existing"])
def test_json_backup_rotation_failure_does_not_change_source_or_existing_destination(tmp_path, failure):
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    source_db = tmp_path / "source.sqlite3"
    database.init_db(source_db)
    conn = database.get_db_connection(source_db)
    try:
        conn.execute("INSERT INTO users (id, name, role) VALUES (1, 'A', 'adult')")
        _insert_note(conn, Fernet(old_key), "First", "Content")
        _insert_note(conn, Fernet(old_key), "Second", "More")
        conn.commit()
        payload = backup_service._serialize_connection(conn, "test")
    finally:
        conn.close()
    table = next(table for table in payload["tables"] if table["name"] == "notes")
    if failure == "corrupt-note":
        table["rows"][1][table["columns"].index("content")] = "invalid"
    if failure == "missing-column":
        index = table["columns"].index("content")
        table["columns"].pop(index)
        for row in table["rows"]:
            row.pop(index)
    source, destination = tmp_path / "source.json", tmp_path / "converted.json"
    source.write_text("{invalid" if failure == "invalid-json" else json.dumps(payload), encoding="utf-8")
    original = source.read_bytes()
    if failure == "existing":
        destination.write_bytes(b"existing")
    if failure == "wrong-key":
        old_key = Fernet.generate_key()
    with pytest.raises((ValueError, OSError)):
        rotate_notes_copy.rotate_backup_copy(source, destination, old_key, new_key)
    assert source.read_bytes() == original
    if failure == "existing":
        assert destination.read_bytes() == b"existing"
    else:
        assert not destination.exists()


def test_json_backup_cli_handles_legacy_backup_without_notes(tmp_path):
    source_db = tmp_path / "source.sqlite3"
    database.init_db(source_db)
    conn = database.get_db_connection(source_db)
    try:
        conn.execute("DROP TABLE notes")
        conn.commit()
        payload = backup_service._serialize_connection(conn, "test")
    finally:
        conn.close()
    source, destination = tmp_path / "source.json", tmp_path / "converted.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    original = source.read_bytes()
    old_key, new_key = Fernet.generate_key(), Fernet.generate_key()
    old_file, new_file = tmp_path / "old.key", tmp_path / "new.key"
    old_file.write_bytes(old_key)
    new_file.write_bytes(new_key)
    result = subprocess.run(
        [sys.executable, str(Path(rotate_notes_copy.__file__)), str(source), str(destination),
         "--format", "backup", "--old-key-file", str(old_file), "--new-key-file", str(new_file)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    assert source.read_bytes() == original
    assert backup_service._load_backup(destination) == payload
    assert old_key.decode() not in result.stdout + result.stderr
    assert new_key.decode() not in result.stdout + result.stderr


def test_json_backup_write_failure_removes_partial_output(tmp_path, monkeypatch):
    source_db = tmp_path / "source.sqlite3"
    database.init_db(source_db)
    conn = database.get_db_connection(source_db)
    try:
        payload = backup_service._serialize_connection(conn, "test")
    finally:
        conn.close()
    source, destination = tmp_path / "source.json", tmp_path / "converted.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    original = source.read_bytes()

    def fail_write(*args, **kwargs):
        raise OSError("simulated write failure")

    monkeypatch.setattr(rotate_notes_copy.json, "dump", fail_write)
    with pytest.raises(OSError, match="simulated write failure"):
        rotate_notes_copy.rotate_backup_copy(source, destination, Fernet.generate_key(), Fernet.generate_key())
    assert source.read_bytes() == original
    assert not destination.exists()
