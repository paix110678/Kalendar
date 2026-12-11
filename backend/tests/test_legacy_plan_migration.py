import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

import pytest

import auth_database
import backup_service
import database


@pytest.mark.parametrize("historical_schema", ["v1.3.0", "daily-times"])
def test_historical_plan_assignments_survive_init_and_backup_restore(tmp_path, monkeypatch, historical_schema):
    source = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(source)
    conn.row_factory = sqlite3.Row
    try:
        # These table definitions reflect commits e0119c2 and e590b93 respectively.
        conn.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                role TEXT CHECK(role IN ('adult', 'child_10', 'child_14', 'patchwork_guest')) NOT NULL,
                current_points INTEGER DEFAULT 0,
                status_school TEXT CHECK(status_school IN ('GREEN', 'RED')) DEFAULT 'GREEN',
                status_sport TEXT CHECK(status_sport IN ('BASE', 'SILBER')) DEFAULT 'BASE',
                color_code TEXT DEFAULT '#228be6', state_code TEXT, assigned_plan_id INTEGER,
                is_active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE user_plan_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL UNIQUE,
                plan_id INTEGER NOT NULL, title TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(plan_id) REFERENCES plans(id)
            );
            CREATE TABLE time_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL,
                short_title TEXT, day_of_week TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
                type TEXT NOT NULL, is_locked INTEGER DEFAULT 0,
                color TEXT, plan_assignment_id INTEGER, plan_period INTEGER,
                is_visible INTEGER NOT NULL DEFAULT 1, plan_event_type_id INTEGER, person_event_type_id INTEGER,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            """
        )
        if historical_schema == "v1.3.0":
            conn.execute(
                """CREATE TABLE plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                    start_day TEXT NOT NULL, end_day TEXT NOT NULL, hours_count INTEGER NOT NULL,
                    hours_json TEXT NOT NULL, exclude_school_holidays INTEGER NOT NULL DEFAULT 0,
                    exclude_public_holidays INTEGER NOT NULL DEFAULT 0
                )"""
            )
        else:
            conn.execute(
                """CREATE TABLE plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
                    start_day TEXT NOT NULL, end_day TEXT NOT NULL, days_json TEXT NOT NULL DEFAULT '[]',
                    hours_count INTEGER NOT NULL, hours_json TEXT NOT NULL,
                    uniform_time INTEGER NOT NULL DEFAULT 1, uniform_count INTEGER NOT NULL DEFAULT 1,
                    day_hours_json TEXT NOT NULL DEFAULT '{}',
                    exclude_school_holidays INTEGER NOT NULL DEFAULT 0,
                    exclude_public_holidays INTEGER NOT NULL DEFAULT 0
                )"""
            )
        hours = json.dumps([{"start_time": "08:00", "end_time": "09:00"}])
        for plan_id in (2, 3):
            conn.execute(
                """INSERT INTO plans (id, name, start_day, end_day, hours_count, hours_json,
                   exclude_school_holidays, exclude_public_holidays) VALUES (?, ?, 'Montag', 'Freitag', 1, ?, 1, 0)""",
                (plan_id, f"Plan {plan_id}", hours),
            )
        if historical_schema == "daily-times":
            conn.execute("UPDATE plans SET days_json = ?", (json.dumps(["Montag", "Mittwoch"]),))
            conn.execute(
                "UPDATE plans SET uniform_time = 0, day_hours_json = ? WHERE id = 2",
                (json.dumps({"Mittwoch": [{"start_time": "10:00", "end_time": "11:00"}]}),),
            )
        conn.executemany(
            "INSERT INTO users (id, name, role, assigned_plan_id) VALUES (?, ?, 'child_10', ?)",
            [(1, "Kind A", 2), (2, "Kind B", 3)],
        )
        conn.execute("INSERT INTO user_plan_assignments (id, user_id, plan_id, title) VALUES (21, 1, 2, 'Alt')")
        conn.executemany(
            """INSERT INTO time_blocks
               (id, user_id, title, day_of_week, start_time, end_time, type, plan_assignment_id)
               VALUES (?, ?, 'Schule', 'Montag', '08:00', '09:00', 'school', ?)""",
            [(11, 1, 21), (12, 2, None)],
        )
        conn.commit()
        payload = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    finally:
        conn.close()
    database.init_db(source)
    migrated_conn = database.get_db_connection(source)
    try:
        first_migration = backup_service._serialize_connection(migrated_conn, "test")
    finally:
        migrated_conn.close()
    database.init_db(source)
    migrated_conn = database.get_db_connection(source)
    try:
        assert backup_service._serialize_connection(migrated_conn, "test") == first_migration
    finally:
        migrated_conn.close()
    live = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    backup_service.restore_uploaded_backup(payload)

    for path in (source, live):
        migrated = database.get_db_connection(path)
        try:
            assignments = migrated.execute(
                "SELECT id, user_id, plan_id FROM user_plan_assignments ORDER BY user_id"
            ).fetchall()
            assert [(row["user_id"], row["plan_id"]) for row in assignments] == [(1, 2), (2, 3)]
            assert assignments[0]["id"] == 21
            blocks = migrated.execute(
                "SELECT id, user_id, plan_assignment_id FROM time_blocks ORDER BY id"
            ).fetchall()
            assert [(row["id"], row["plan_assignment_id"]) for row in blocks] == [
                (11, assignments[0]["id"]), (12, assignments[1]["id"])
            ]
            plans = migrated.execute(
                "SELECT id, days_json, hours_json, day_hours_json, exclude_school_holidays FROM plans ORDER BY id"
            ).fetchall()
            expected_days = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag"]
            if historical_schema == "daily-times":
                expected_days = ["Montag", "Mittwoch"]
            assert all(json.loads(row["days_json"]) == expected_days for row in plans)
            assert all(json.loads(row["hours_json"]) == json.loads(hours) for row in plans)
            assert all(row["exclude_school_holidays"] == 1 for row in plans)
            if historical_schema == "daily-times":
                assert json.loads(plans[0]["day_hours_json"]) == {
                    "Mittwoch": [{"start_time": "10:00", "end_time": "11:00"}]
                }
            assert migrated.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert migrated.execute("PRAGMA foreign_key_check").fetchall() == []
            migrated.execute(
                "INSERT INTO user_plan_assignments (user_id, plan_id, title) VALUES (1, 3, 'Weiterer Plan')"
            )
            migrated.rollback()
        finally:
            migrated.close()


def test_versioned_migration_preserves_legacy_data_and_survives_backup_restore(tmp_path, monkeypatch):
    live = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(live))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    conn = sqlite3.connect(live)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
            current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
            status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6'
        );
        CREATE TABLE notes (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL,
            content TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 1,
            reminder_date TEXT, created_at TEXT, updated_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        INSERT INTO users (id, name, role) VALUES (7, 'Alt', 'adult');
        INSERT INTO notes (id, user_id, title, content) VALUES (8, 7, 'encrypted title', 'encrypted body');
        PRAGMA user_version = 23;
        PRAGMA application_id = 1262570545;
        """
    )
    conn.close()

    database.init_db()
    conn = database.get_db_connection()
    try:
        assert [tuple(row) for row in conn.execute(
            "SELECT version, name FROM kalendar_schema_migrations"
        )] == [(1, "notes_user_index"), (2, "ai_agents"), (3, "vocabulary_lessons"), (4, "vocabulary_settings"), (5, "vocabulary_training"), (6, "vocabulary_photos"), (7, "vocabulary_weaknesses"), (8, "vocabulary_levels"), (9, "vocabulary_corrections"), (10, "family_messages"), (11, "fixed_report_agent")]
        assert tuple(conn.execute("SELECT id, user_id, title, content FROM notes").fetchone()) == (
            8, 7, "encrypted title", "encrypted body"
        )
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 23
        assert conn.execute("PRAGMA application_id").fetchone()[0] == 1262570545
        assert any("idx_notes_user_id" in row[3] for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM notes WHERE user_id = 7"
        ))
        snapshot = backup_service._serialize_connection(conn, "test")
    finally:
        conn.close()

    database.init_db()
    conn = database.get_db_connection()
    try:
        assert backup_service._serialize_connection(conn, "test") == snapshot
    finally:
        conn.close()
    backup_id = backup_service.create_backup()["id"]
    path = backup_service.download_backup(backup_id)
    original = path.read_bytes()
    assert backup_service.validate_backup_files() == []
    assert path.read_bytes() == original
    backup_service.restore_backup(backup_id)
    conn = database.get_db_connection()
    try:
        assert backup_service._serialize_connection(conn, "test") == snapshot
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()
    assert path.read_bytes() == original


@pytest.mark.parametrize("failure_stage", ["legacy", "versioned", "commit"])
def test_initialization_rolls_back_schema_and_data_on_failure(tmp_path, monkeypatch, failure_stage):
    path = tmp_path / "legacy.sqlite3"
    conn = database.get_db_connection(path)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
            current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
            status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6'
        );
        INSERT INTO users (id, name, role) VALUES (7, 'Alt', 'adult');
        PRAGMA user_version = 23;
        PRAGMA application_id = 1262570545;
        """
    )
    before = backup_service._serialize_connection(conn, "test")
    conn.close()

    def fail_legacy(cursor):
        raise sqlite3.OperationalError("simulated failure")

    def fail_versioned(conn):
        conn.execute("CREATE INDEX idx_notes_user_id ON notes (user_id)")
        raise sqlite3.OperationalError("simulated failure")

    class FailingCommitConnection(sqlite3.Connection):
        def commit(self):
            raise sqlite3.OperationalError("simulated failure")

    def failing_commit_connection(db_file=None):
        conn = sqlite3.connect(db_file, factory=FailingCommitConnection)
        conn.row_factory = sqlite3.Row
        return conn

    with monkeypatch.context() as patch:
        if failure_stage == "legacy":
            patch.setattr(database, "_install_family_data_revision_triggers", fail_legacy)
        elif failure_stage == "versioned":
            patch.setattr(database, "_SCHEMA_MIGRATIONS", ((1, "notes_user_index", fail_versioned),))
        else:
            patch.setattr(database, "get_db_connection", failing_commit_connection)
        with pytest.raises(sqlite3.OperationalError, match="simulated failure"):
            database.init_db(path)

    conn = database.get_db_connection(path)
    try:
        assert backup_service._serialize_connection(conn, "test") == before
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()

    database.init_db(path)
    conn = database.get_db_connection(path)
    try:
        assert tuple(conn.execute("SELECT id, name FROM users").fetchone()) == (7, "Alt")
        assert tuple(conn.execute("SELECT version, name FROM kalendar_schema_migrations").fetchone()) == (
            1, "notes_user_index"
        )
    finally:
        conn.close()


def test_concurrent_initialization_of_legacy_database(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
            current_points INTEGER DEFAULT 0, status_school TEXT DEFAULT 'GREEN',
            status_sport TEXT DEFAULT 'BASE', color_code TEXT DEFAULT '#228be6'
        );
        INSERT INTO users (id, name, role) VALUES (7, 'Alt', 'adult');
        """
    )
    conn.close()
    barrier = Barrier(2)

    def initialize():
        barrier.wait()
        database.init_db(path)

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda _: initialize(), range(2)))

    conn = database.get_db_connection(path)
    try:
        assert tuple(conn.execute("SELECT id, name FROM users").fetchone()) == (7, "Alt")
        assert conn.execute("SELECT COUNT(*) FROM kalendar_schema_migrations").fetchone()[0] == 11
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()


def test_versioned_migration_rolls_back_schema_and_marker_on_failure():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            """
            CREATE TABLE notes (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL);
            CREATE VIEW idx_notes_user_id AS SELECT id FROM notes;
            """
        )
        with pytest.raises(sqlite3.OperationalError):
            database._run_schema_migrations(conn)
        assert not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'kalendar_schema_migrations'"
        ).fetchone()
        assert conn.execute(
            "SELECT type FROM sqlite_master WHERE name = 'idx_notes_user_id'"
        ).fetchone()[0] == "view"

        conn.execute("DROP VIEW idx_notes_user_id")
        database._run_schema_migrations(conn)
        assert [tuple(row) for row in conn.execute(
            "SELECT version, name FROM kalendar_schema_migrations"
        )] == [(1, "notes_user_index"), (2, "ai_agents"), (3, "vocabulary_lessons"), (4, "vocabulary_settings"), (5, "vocabulary_training"), (6, "vocabulary_photos"), (7, "vocabulary_weaknesses"), (8, "vocabulary_levels"), (9, "vocabulary_corrections"), (10, "family_messages"), (11, "fixed_report_agent")]
    finally:
        conn.close()


def test_versioned_migration_rolls_back_index_if_marker_cannot_be_recorded():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            """
            CREATE TABLE notes (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL);
            CREATE TABLE kalendar_schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TRIGGER reject_migration BEFORE INSERT ON kalendar_schema_migrations
            BEGIN SELECT RAISE(FAIL, 'simulated marker failure'); END;
            """
        )
        with pytest.raises(sqlite3.IntegrityError, match="simulated marker failure"):
            database._run_schema_migrations(conn)
        assert not conn.execute("SELECT 1 FROM kalendar_schema_migrations").fetchone()
        assert not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'idx_notes_user_id'"
        ).fetchone()
        conn.execute("DROP TRIGGER reject_migration")
        database._run_schema_migrations(conn)
        assert conn.execute("SELECT name FROM kalendar_schema_migrations").fetchone()[0] == "notes_user_index"
    finally:
        conn.close()


def test_versioned_migration_rejects_an_existing_wrong_index():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            """
            CREATE TABLE notes (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, priority INTEGER NOT NULL);
            CREATE INDEX idx_notes_user_id ON notes (priority);
            """
        )
        with pytest.raises(ValueError, match="Migration"):
            database._run_schema_migrations(conn)
        assert not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'kalendar_schema_migrations'"
        ).fetchone()
        assert conn.execute("PRAGMA index_info(idx_notes_user_id)").fetchone()[2] == "priority"
    finally:
        conn.close()


def test_versioned_migration_serializes_concurrent_initialization(tmp_path):
    path = tmp_path / "calendar.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL)")
    conn.close()
    barrier = Barrier(4)

    def migrate():
        conn = sqlite3.connect(path, timeout=5)
        try:
            barrier.wait(timeout=5)
            database._run_schema_migrations(conn)
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = [executor.submit(migrate) for _ in range(4)]
        for result in results:
            result.result(timeout=10)

    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT version, name FROM kalendar_schema_migrations").fetchall() == [
            (1, "notes_user_index"), (2, "ai_agents"), (3, "vocabulary_lessons"),
            (4, "vocabulary_settings"), (5, "vocabulary_training"), (6, "vocabulary_photos"), (7, "vocabulary_weaknesses"), (8, "vocabulary_levels"), (9, "vocabulary_corrections"), (10, "family_messages"), (11, "fixed_report_agent")
        ]
    finally:
        conn.close()


@pytest.mark.parametrize("version,name", [(12, "future"), (1, "unexpected")])
def test_unknown_migration_is_rejected_before_initialization_changes_db(tmp_path, version, name):
    path = tmp_path / "calendar.sqlite3"
    database.init_db(path)
    conn = sqlite3.connect(path)
    try:
        if version == 1:
            conn.execute("UPDATE kalendar_schema_migrations SET name = ? WHERE version = 1", (name,))
        else:
            conn.execute("INSERT INTO kalendar_schema_migrations (version, name) VALUES (?, ?)", (version, name))
        conn.commit()
    finally:
        conn.close()
    original = path.read_bytes()

    with pytest.raises(ValueError, match="Migration"):
        database.init_db(path)

    assert path.read_bytes() == original


def test_missing_recorded_index_is_rejected_before_initialization_changes_db(tmp_path):
    path = tmp_path / "calendar.sqlite3"
    database.init_db(path)
    conn = sqlite3.connect(path)
    conn.execute("DROP INDEX idx_notes_user_id")
    conn.close()
    original = path.read_bytes()

    with pytest.raises(ValueError, match="Migration"):
        database.init_db(path)

    assert path.read_bytes() == original


def test_existing_unrelated_migration_table_is_not_modified(tmp_path):
    path = tmp_path / "calendar.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE kalendar_schema_migrations (value TEXT);
        INSERT INTO kalendar_schema_migrations VALUES ('existing data');
        """
    )
    conn.close()
    original = path.read_bytes()

    with pytest.raises(ValueError, match="Migration"):
        database.init_db(path)

    assert path.read_bytes() == original


def test_newer_backup_migration_is_rejected_without_changing_live_data(tmp_path, monkeypatch):
    path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(database, "DB_FILE", str(path))
    monkeypatch.setattr(auth_database, "AUTH_DB_FILE", tmp_path / "auth.sqlite3")
    database.init_db()
    backup_id = backup_service.create_backup()["id"]
    backup_path = backup_service.download_backup(backup_id)
    backup_bytes = backup_path.read_bytes()
    payload = backup_service._load_backup(backup_path)
    migrations = next(table for table in payload["tables"] if table["name"] == "kalendar_schema_migrations")
    migrations["rows"].append([12, "future"])
    original = path.read_bytes()
    original_backups = {item.name for item in backup_path.parent.iterdir()}

    with pytest.raises(backup_service.InvalidBackupError, match="Migration"):
        backup_service.restore_uploaded_backup(payload)

    assert path.read_bytes() == original
    assert backup_path.read_bytes() == backup_bytes
    assert {item.name for item in backup_path.parent.iterdir()} == original_backups
