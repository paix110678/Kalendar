import asyncio
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import auth_database
import backup_service
import database
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


def _insert_profile(conn, profile_id, name, role):
    conn.execute(
        """
        INSERT INTO users (id, name, role, current_points, status_school, status_sport, color_code)
        VALUES (?, ?, ?, 0, 'GREEN', 'BASE', '#228be6')
        """,
        (profile_id, name, role),
    )


def _create_account(conn, family_id, account_id, email, profile_id):
    conn.execute(
        """
        INSERT INTO accounts (
            id, family_id, email, display_name, password_hash, role,
            profile_id, email_verified, is_active, is_platform_admin, created_at
        ) VALUES (?, ?, ?, ?, ?, 'adult', ?, 1, 1, 0, ?)
        """,
        (
            account_id,
            family_id,
            email,
            email.split("@")[0],
            f"private-password-hash-{account_id}",
            profile_id,
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def test_restore_preserves_family_profile_links_without_exporting_accounts(tmp_path, monkeypatch):
    live_db = tmp_path / "calendar.sqlite3"
    auth_db = tmp_path / "auth.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", auth_db)
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    database.init_db()

    live_calendar = database.get_db_connection()
    try:
        _insert_profile(live_calendar, 1, "Kay", "adult")
        _insert_profile(live_calendar, 2, "Caro", "adult")
        _insert_profile(live_calendar, 3, "Old person", "child_10")
        live_calendar.commit()
    finally:
        live_calendar.close()

    auth_database.init_auth_db()
    auth_conn = auth_database.get_auth_connection()
    try:
        family = auth_conn.execute(
            "SELECT id FROM families WHERE db_key = 'default'"
        ).fetchone()
        _create_account(auth_conn, family["id"], 1, "kay@example.invalid", 1)
        _create_account(auth_conn, family["id"], 2, "caro@example.invalid", 2)
        _create_account(auth_conn, family["id"], 3, "old@example.invalid", 3)
        auth_conn.commit()
    finally:
        auth_conn.close()

    source_db = tmp_path / "source-calendar.sqlite3"
    database.init_db(str(source_db))
    source = database.get_db_connection(source_db)
    try:
        _insert_profile(source, 1, "Kay", "adult")
        _insert_profile(source, 12, "Caro", "adult")
        _insert_profile(source, 13, "New person", "child_14")
        source.commit()
        payload = backup_service._serialize_connection(
            source,
            datetime.now(timezone.utc).isoformat(),
        )
    finally:
        source.close()

    assert all(table["name"] != "accounts" for table in payload["tables"])
    assert all(
        "private-password-hash" not in json.dumps(table)
        for table in payload["tables"]
    )

    backup_service._restore_validated_payload(payload, "uploaded-test-backup")

    auth_conn = auth_database.get_auth_connection()
    try:
        accounts = {
            row["email"]: row
            for row in auth_conn.execute(
                """
                SELECT email, password_hash, profile_id
                FROM accounts ORDER BY id
                """
            )
        }
    finally:
        auth_conn.close()

    assert accounts["kay@example.invalid"]["profile_id"] == 1
    assert accounts["caro@example.invalid"]["profile_id"] == 12
    assert accounts["old@example.invalid"]["profile_id"] is None
    assert accounts["kay@example.invalid"]["password_hash"] == "private-password-hash-1"
    assert accounts["caro@example.invalid"]["password_hash"] == "private-password-hash-2"

    restored_calendar = database.get_db_connection()
    try:
        restored_people = {
            row["name"]: row["id"]
            for row in restored_calendar.execute("SELECT id, name FROM users")
        }
    finally:
        restored_calendar.close()
    assert restored_people == {"Kay": 1, "Caro": 12, "New person": 13}


def test_validate_backup_rejects_authentication_tables():
    payload = {
        "format": backup_service.BACKUP_FORMAT,
        "version": backup_service.BACKUP_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "database": {"user_version": 0, "application_id": 0},
        "schema": [{
            "type": "table",
            "name": "accounts",
            "tbl_name": "accounts",
            "sql": "CREATE TABLE accounts (id INTEGER PRIMARY KEY)",
        }],
        "tables": [{
            "name": "accounts",
            "columns": ["id"],
            "rows": [],
        }],
        "sequences": [],
    }

    with pytest.raises(
        backup_service.InvalidBackupError,
        match="keine Login- oder Authentifizierungsdaten",
    ):
        backup_service._validate_backup(payload)


@pytest.mark.parametrize("user_version", [0, 17, 2147483647])
def test_restore_legacy_backup_preserves_notes_and_recovery_backup(tmp_path, monkeypatch, user_version):
    live_db = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    conn = database.get_db_connection()
    try:
        _insert_profile(conn, 99, "Vorher", "adult")
        conn.commit()
    finally:
        conn.close()

    cipher = Fernet(Fernet.generate_key())
    title = cipher.encrypt(b"Notiz").decode()
    content = cipher.encrypt(b"Inhalt").decode()
    legacy_db = tmp_path / "legacy.sqlite3"
    legacy = sqlite3.connect(legacy_db)
    legacy.row_factory = sqlite3.Row
    try:
        legacy.execute(
            """CREATE TABLE users (
                   id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                   current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
                   status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6'
               )"""
        )
        legacy.execute(
            """CREATE TABLE notes (
                   id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL,
                   content TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 1,
                   reminder_date TEXT, created_at TEXT, updated_at TEXT,
                   FOREIGN KEY (user_id) REFERENCES users(id)
               )"""
        )
        legacy.execute("INSERT INTO users (id, name, role) VALUES (7, 'Alt', 'child_10')")
        legacy.execute("INSERT INTO notes (id, user_id, title, content) VALUES (8, 7, ?, ?)", (title, content))
        legacy.execute(f"PRAGMA user_version = {user_version}")
        legacy.execute("PRAGMA application_id = 1262570545")
        legacy.commit()
        payload = backup_service._serialize_connection(legacy, datetime.now(timezone.utc).isoformat())
    finally:
        legacy.close()
    original = legacy_db.read_bytes()

    result = backup_service.restore_uploaded_backup(payload)
    assert legacy_db.read_bytes() == original
    restored = database.get_db_connection()
    try:
        profile = restored.execute("SELECT id, name, is_active FROM users").fetchone()
        note = restored.execute("SELECT user_id, title, content FROM notes").fetchone()
        assert tuple(profile) == (7, "Alt", 1)
        assert note["user_id"] == 7
        assert cipher.decrypt(note["title"].encode()) == b"Notiz"
        assert cipher.decrypt(note["content"].encode()) == b"Inhalt"
        assert restored.execute("PRAGMA user_version").fetchone()[0] == user_version
        assert restored.execute("PRAGMA application_id").fetchone()[0] == 1262570545
    finally:
        restored.close()

    recovery = backup_service._load_backup(backup_service.download_backup(result["recovery_backup_id"]))
    recovered_users = next(table for table in recovery["tables"] if table["name"] == "users")
    assert any("Vorher" in row for row in recovered_users["rows"])

    assert backup_service.validate_backup_files() == []
    uploaded_path = backup_service.download_backup(result["restored_backup_id"])
    uploaded_bytes = uploaded_path.read_bytes()
    uploaded = backup_service._load_backup(uploaded_path)
    uploaded_notes = next(table for table in uploaded["tables"] if table["name"] == "notes")
    assert cipher.decrypt(uploaded_notes["rows"][0][uploaded_notes["columns"].index("content")].encode()) == b"Inhalt"
    assert uploaded["database"]["user_version"] == user_version
    assert uploaded["database"]["application_id"] == 1262570545
    assert backup_service.validate_backup_files() == []
    assert uploaded_path.read_bytes() == uploaded_bytes


@pytest.mark.parametrize("user_version", [0, 23, 2147483647])
def test_validating_unchanged_backup_does_not_rewrite_it(tmp_path, monkeypatch, user_version):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    conn = database.get_db_connection()
    try:
        _insert_profile(conn, 7, "Kind", "child_10")
        category_id = conn.execute("SELECT id FROM categories WHERE value = 'school'").fetchone()["id"]
        task_id = conn.execute(
            "INSERT INTO tasks (title, color, category_id) VALUES ('Mathematik', '#228be6', ?)",
            (category_id,),
        ).lastrowid
        event_id = conn.execute(
            "INSERT INTO person_event_types (user_id, name, color) VALUES (7, 'Alt', '#000000')"
        ).lastrowid
        conn.execute(
            "INSERT INTO task_event_type_migrations (event_type_id, task_id) VALUES (?, ?)",
            (event_id, task_id),
        )
        conn.execute(
            """INSERT INTO time_blocks
               (user_id, title, short_title, day_of_week, start_time, end_time, type, color, person_event_type_id)
               VALUES (7, 'Alt', 'Alt', 'Montag', '08:00', '09:00', 'school', '#000000', ?)""",
            (event_id,),
        )
        conn.execute(f"PRAGMA user_version = {user_version}")
        conn.commit()
    finally:
        conn.close()

    database.init_db()
    conn = database.get_db_connection()
    try:
        event = conn.execute("SELECT name, color FROM person_event_types WHERE id = ?", (event_id,)).fetchone()
        block = conn.execute("SELECT title, short_title, color FROM time_blocks").fetchone()
        revision = conn.execute("SELECT revision FROM family_data_revision WHERE id = 1").fetchone()[0]
        assert tuple(event) == ("Mathematik", "#228be6")
        assert tuple(block) == ("Mathematik", "Mathem", "#228be6")
    finally:
        conn.close()
    database.init_db()
    conn = database.get_db_connection()
    try:
        assert conn.execute("SELECT revision FROM family_data_revision WHERE id = 1").fetchone()[0] == revision
        assert conn.execute("PRAGMA user_version").fetchone()[0] == user_version
    finally:
        conn.close()

    backup_id = backup_service.create_backup()["id"]
    path = backup_service.download_backup(backup_id)
    original = path.read_bytes()
    assert backup_service.validate_backup_files() == []
    assert path.read_bytes() == original
    assert backup_service.validate_backup_files() == []
    assert path.read_bytes() == original


@pytest.mark.parametrize("validation_fails", [False, True])
def test_backup_validation_preserves_existing_files_on_failure(tmp_path, monkeypatch, validation_fails):
    live = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(backup_service, "_backup_validation_errors", {})
    database.init_db()
    legacy = sqlite3.connect(tmp_path / "legacy.sqlite3")
    legacy.row_factory = sqlite3.Row
    try:
        legacy.execute(
            """CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
               current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
               status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6')"""
        )
        legacy.execute("INSERT INTO users (id, name, role) VALUES (1, 'Alt', 'adult')")
        legacy.commit()
        payload = backup_service._serialize_connection(legacy, datetime.now(timezone.utc).isoformat())
    finally:
        legacy.close()
    backup_dir = backup_service.get_backup_directory()
    backup_dir.mkdir(parents=True)
    path = backup_service.get_backup_path("legacy")
    backup_service._write_backup(payload, path)
    original = path.read_bytes()
    existing = path.with_suffix(".json.migrating")
    existing.write_bytes(b"existing intermediate data")

    if validation_fails:
        original_sync = backup_service._sync_schema_from_database

        def fail_schema_sync(source, destination):
            raise sqlite3.OperationalError("simulated validation failure")

        monkeypatch.setattr(backup_service, "_sync_schema_from_database", fail_schema_sync)
    failures = backup_service.validate_backup_files()
    assert existing.read_bytes() == b"existing intermediate data"
    assert path.read_bytes() == original
    if validation_fails:
        assert [failure["file"] for failure in failures] == ["legacy.json"]
        assert [error["file"] for error in backup_service.list_backups()[1]] == ["legacy.json"]
        monkeypatch.setattr(backup_service, "_sync_schema_from_database", original_sync)
        assert backup_service.validate_backup_files() == []
        assert backup_service.list_backups()[1] == []
    else:
        assert failures == []
    assert path.read_bytes() == original
    assert existing.read_bytes() == b"existing intermediate data"
    assert not list(backup_dir.glob(".backup-*.json.tmp"))


def test_backup_write_preserves_existing_file_if_replace_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    database.init_db()
    backup_id = backup_service.create_backup()["id"]
    path = backup_service.download_backup(backup_id)
    original = path.read_bytes()
    payload = backup_service._load_backup(path)

    def fail_replace(source, destination):
        raise PermissionError("simulated replacement failure")

    monkeypatch.setattr(backup_service.os, "replace", fail_replace)
    with pytest.raises(PermissionError, match="simulated replacement failure"):
        backup_service._write_backup(payload, path)

    assert path.read_bytes() == original
    assert not list(path.parent.glob(".backup-*.json.tmp"))


def test_checking_legacy_backup_does_not_rewrite_it_and_it_can_be_restored(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    monkeypatch.setattr(backup_service, "_backup_validation_errors", {})
    database.init_db()
    legacy = sqlite3.connect(tmp_path / "legacy.sqlite3")
    legacy.row_factory = sqlite3.Row
    try:
        legacy.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
                current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
                status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6'
            );
            INSERT INTO users (id, name, role) VALUES (7, 'Alt', 'adult');
            CREATE TABLE weather_locations (
                id INTEGER PRIMARY KEY, name TEXT, weather_city TEXT, weather_plz TEXT,
                weather_service TEXT, api_key TEXT, weather_latitude REAL,
                weather_longitude REAL, is_active INTEGER
            );
            INSERT INTO weather_locations VALUES
                (3, 'Alt', 'Berlin', '10115', 'weather_api', 'test-key', 52.5, 13.4, 1);
            """
        )
        payload = backup_service._serialize_connection(legacy, datetime.now(timezone.utc).isoformat())
    finally:
        legacy.close()
    backup_dir = backup_service.get_backup_directory()
    backup_dir.mkdir(parents=True)
    path = backup_service.get_backup_path("legacy")
    backup_service._write_backup(payload, path)
    original = path.read_bytes()

    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("NOTES_PREVIOUS_ENCRYPTION_KEY", raising=False)
    import main

    async def idle_weather():
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "hourly_weather_cron_task", idle_weather)
    with TestClient(main.app):
        assert path.read_bytes() == original
    assert backup_service.validate_backup_files() == []
    assert path.read_bytes() == original
    assert backup_service.validate_backup_files() == []
    assert path.read_bytes() == original

    backup_service.restore_backup("legacy")
    with sqlite3.connect(database.DB_FILE) as restored:
        assert restored.execute("SELECT id, weather_city FROM weather_locations").fetchone() == (3, "Berlin")
    assert path.read_bytes() == original


def test_backup_validation_keeps_unreadable_file_and_continues(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "calendar.sqlite3"))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(backup_service, "_backup_validation_errors", {})
    database.init_db()
    valid_id = backup_service.create_backup()["id"]
    valid_path = backup_service.download_backup(valid_id)
    original_valid = valid_path.read_bytes()
    broken_path = backup_service.get_backup_directory() / "broken.json"
    broken_bytes = b"{invalid json"
    broken_path.write_bytes(broken_bytes)

    failures = backup_service.validate_backup_files()

    assert [failure["file"] for failure in failures] == ["broken.json"]
    assert broken_path.read_bytes() == broken_bytes
    assert valid_path.read_bytes() == original_valid
    backups, errors = backup_service.list_backups()
    assert [backup["id"] for backup in backups] == [valid_id]
    assert [error["file"] for error in errors] == ["broken.json"]


@pytest.mark.parametrize("failure", ["replace", "commit", "recovery"])
def test_restore_recovers_or_keeps_snapshot_on_failure(tmp_path, monkeypatch, failure):
    live_db = tmp_path / "calendar.sqlite3"
    auth_db = tmp_path / "auth.sqlite3"
    staged_db = tmp_path / "staged.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live_db))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", auth_db)
    monkeypatch.setattr(auth_database, "TENANT_DB_DIR", tmp_path / "families")
    database.init_db()
    database.init_db(staged_db)
    for path, name in [(live_db, "Vorher"), (staged_db, "Nachher")]:
        conn = database.get_db_connection(path)
        try:
            _insert_profile(conn, 1, name, "adult")
            conn.commit()
        finally:
            conn.close()
    auth_database.init_auth_db()
    auth_conn = auth_database.get_auth_connection()
    try:
        family_id = auth_conn.execute("SELECT id FROM families WHERE db_key = 'default'").fetchone()["id"]
        _create_account(auth_conn, family_id, 1, "test@example.invalid", 1)
        auth_conn.commit()
    finally:
        auth_conn.close()
    links = backup_service._family_profile_links(live_db)

    class CommitFailure(sqlite3.Connection):
        def commit(self):
            raise sqlite3.OperationalError("simulated commit failure")

    def failing_connection():
        conn = sqlite3.connect(auth_db, factory=CommitFailure)
        conn.row_factory = sqlite3.Row
        return conn

    original_replace = backup_service.os.replace
    replacements = 0

    def fail_rollback(source, destination):
        nonlocal replacements
        if Path(destination) == live_db:
            replacements += 1
            if (replacements == 1 and failure == "replace") or (
                replacements == 2 and failure == "recovery"
            ):
                raise OSError("simulated replacement failure")
        return original_replace(source, destination)

    monkeypatch.setattr(auth_database, "get_auth_connection", failing_connection)
    monkeypatch.setattr(backup_service.os, "replace", fail_rollback)
    expected_error = sqlite3.OperationalError if failure == "commit" else OSError
    with pytest.raises(expected_error):
        backup_service._replace_database_and_profile_links(live_db, staged_db, links)

    snapshots = list(tmp_path.glob(".database-*.sqlite3"))
    assert len(snapshots) == (1 if failure == "recovery" else 0)
    recovered_path = snapshots[0] if failure == "recovery" else live_db
    with sqlite3.connect(recovered_path) as recovered:
        assert recovered.execute("SELECT name FROM users WHERE id = 1").fetchone()[0] == "Vorher"
    with sqlite3.connect(auth_db) as auth:
        assert auth.execute("SELECT profile_id FROM accounts WHERE id = 1").fetchone()[0] == 1
