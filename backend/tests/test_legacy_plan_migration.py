import json
import sqlite3
from datetime import datetime, timezone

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
