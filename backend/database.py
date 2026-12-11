import json
import sqlite3
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

from fixed_agents import FIXED_REPORT_AGENT_ID, FIXED_REPORT_AGENT_NAME, FIXED_REPORT_AGENT_PROMPT

# 1. Standardmäßig liegt die Datenbank im backend-Ordner; Container können den Pfad überschreiben.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.environ.get("KALENDAR_DB_PATH", os.path.join(BASE_DIR, "kalender.db"))
_active_db_file: ContextVar[str | None] = ContextVar("active_db_file", default=None)


class SchemaMigrationError(ValueError):
    pass


def get_active_db_file():
    return Path(_active_db_file.get() or DB_FILE)


@contextmanager
def use_database_file(db_file):
    token = _active_db_file.set(str(db_file))
    try:
        yield
    finally:
        _active_db_file.reset(token)

def get_db_connection(db_file=None):
    path = Path(db_file) if db_file is not None else get_active_db_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def get_plan_hours_by_day(plan_row, days):
    hours = json.loads(plan_row["hours_json"])
    day_hours = json.loads(plan_row["day_hours_json"])
    if not isinstance(hours, list) or not isinstance(day_hours, dict):
        raise ValueError("Der Plan enthält ungültige Stundenzeiten.")
    return {day: day_hours.get(day, hours) for day in days}


def delete_user_profile_data(conn, user_id, schema="main"):
    if schema not in {"main", "calendar"}:
        raise ValueError("Invalid calendar database schema")

    conn.execute(
        f"DELETE FROM {schema}.school_reports WHERE user_id = ?",
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.homework_attempts WHERE exercise_id IN (SELECT id FROM {schema}.homework_exercises WHERE user_id = ?)",
        (user_id,),
    )
    conn.execute(f"DELETE FROM {schema}.homework_exercises WHERE user_id = ?", (user_id,))
    conn.execute(
        f"DELETE FROM {schema}.family_message_acknowledgements WHERE message_id IN "
        f"(SELECT id FROM {schema}.family_messages WHERE profile_id = ?)", (user_id,)
    )
    conn.execute(f"DELETE FROM {schema}.family_messages WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.reward_claims WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_corrections WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_level_events WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_levels WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_weakness_events WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_word_weaknesses WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_weaknesses WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_ai_reviews WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_photo_keys WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_commands WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_attempts WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_tests WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_word_events WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_words WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_lessons WHERE profile_id = ?", (user_id,))
    conn.execute(f"DELETE FROM {schema}.vocab_settings WHERE profile_id = ?", (user_id,))
    conn.execute(
        f"DELETE FROM {schema}.sport_profile_items WHERE user_id = ?",
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.notes WHERE user_id = ?",
        (user_id,),
    )
    exclusive_task_ids = [
        row["task_id"]
        for row in conn.execute(
            f"""
            SELECT task_id
            FROM {schema}.task_participants
            GROUP BY task_id
            HAVING COUNT(*) = 1 AND MIN(user_id) = ?
            """,
            (user_id,),
        ).fetchall()
    ]
    conn.execute(
        f"""
        DELETE FROM {schema}.time_blocks
        WHERE user_id = ?
           OR plan_assignment_id IN (
               SELECT id FROM {schema}.user_plan_assignments WHERE user_id = ?
           )
        """,
        (user_id, user_id),
    )
    conn.execute(
        f"""
        DELETE FROM {schema}.family_task_comments
        WHERE task_id IN (
            SELECT id FROM {schema}.family_tasks WHERE member_id = ?
        )
        """,
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.family_tasks WHERE member_id = ?",
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.family_task_series WHERE member_id = ?",
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.task_participants WHERE user_id = ?",
        (user_id,),
    )
    for task_id in exclusive_task_ids:
        conn.execute(
            f"DELETE FROM {schema}.task_event_type_migrations WHERE task_id = ?",
            (task_id,),
        )
        conn.execute(f"DELETE FROM {schema}.tasks WHERE id = ?", (task_id,))
    conn.execute(
        f"""
        DELETE FROM {schema}.task_event_type_migrations
        WHERE event_type_id IN (
            SELECT id FROM {schema}.person_event_types WHERE user_id = ?
        )
        """,
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.person_event_types WHERE user_id = ?",
        (user_id,),
    )
    conn.execute(
        f"DELETE FROM {schema}.user_plan_assignments WHERE user_id = ?",
        (user_id,),
    )
    conn.execute(f"DELETE FROM {schema}.users WHERE id = ?", (user_id,))

def init_db(db_file=None):
    conn = get_db_connection(db_file)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _read_schema_migrations(conn)
        _init_db_connection(conn)
        _run_schema_migrations(conn)
        _install_family_data_revision_triggers(conn.cursor())
        conn.commit()
        print("✅ System-Datenbank erfolgreich geprüft!")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _init_db_connection(conn):
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT CHECK(role IN ('adult', 'child_10', 'child_14', 'patchwork_guest')) NOT NULL,
            current_points INTEGER DEFAULT 0,
            status_school TEXT CHECK(status_school IN ('GREEN', 'RED')) DEFAULT 'GREEN',
            status_sport TEXT CHECK(status_sport IN ('BASE', 'SILBER')) DEFAULT 'BASE',
            color_code TEXT DEFAULT '#228be6',
            state_code TEXT,
            assigned_plan_id INTEGER,
            is_active INTEGER NOT NULL DEFAULT 1
        )
    """)

    cursor.execute("PRAGMA table_info(users)")
    user_columns = {row["name"] for row in cursor.fetchall()}
    if "is_active" not in user_columns:
        cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 1,
            reminder_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS rewards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            point_cost INTEGER NOT NULL,
            type TEXT CHECK(type IN ('snack', 'extra_time', 'cash')) NOT NULL
        )
    """)

    # NEU: Die dynamische Kategorie-Tabelle speichert Name, Farbe und Standard-Abkürzung
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            value TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            color TEXT NOT NULL,
            default_short TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            color TEXT NOT NULL,
            category_id INTEGER NOT NULL,
            FOREIGN KEY(category_id) REFERENCES categories(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            member_id INTEGER NOT NULL,
            due_date TEXT NOT NULL,
            parent_id INTEGER,
            series_id INTEGER,
            points INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0,
            points_awarded INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(member_id) REFERENCES users(id),
            FOREIGN KEY(parent_id) REFERENCES family_tasks(id)
        )
    """)
    cursor.execute("PRAGMA table_info(family_tasks)")
    family_task_columns = {row["name"] for row in cursor.fetchall()}
    if "series_id" not in family_task_columns:
        cursor.execute("ALTER TABLE family_tasks ADD COLUMN series_id INTEGER")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_task_series (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            member_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            repeat_weekdays TEXT NOT NULL,
            end_date TEXT,
            points INTEGER NOT NULL DEFAULT 0,
            generated_through TEXT,
            FOREIGN KEY(member_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_family_tasks_series_date
        ON family_tasks(series_id, due_date)
        WHERE series_id IS NOT NULL
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_task_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            author_account_id INTEGER NOT NULL,
            author TEXT NOT NULL,
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT,
            FOREIGN KEY(task_id) REFERENCES family_tasks(id)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_family_task_comments_task_created
        ON family_task_comments(task_id, created_at, id)
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shopping_list_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit TEXT NOT NULL,
            checked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            instructions TEXT NOT NULL,
            ingredients_json TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS school_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            encrypted_data TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS homework_exercises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            encrypted_data TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS homework_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exercise_id INTEGER NOT NULL,
            encrypted_data TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(exercise_id) REFERENCES homework_exercises(id)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sport_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id TEXT NOT NULL,
            account_id INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('entry', 'goal')),
            encrypted_data TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_sport_items_account_kind
        ON sport_items(family_id, account_id, kind)
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sport_profile_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('entry', 'goal')),
            encrypted_data TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_sport_profile_items_user_kind
        ON sport_profile_items(family_id, user_id, kind)
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_participants (
            task_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY(task_id, user_id),
            FOREIGN KEY(task_id) REFERENCES tasks(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_event_type_migrations (
            event_type_id INTEGER PRIMARY KEY,
            task_id INTEGER NOT NULL
        )
    """)

    # NEU: Das geänderte Tabellenmodell für die Zeitblöcke mit dem Abkürzungsfeld 'short_title'
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS time_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            short_title TEXT, -- Speichert die passgenaue Abkürzung für schmale Blöcke
            day_of_week TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            type TEXT NOT NULL,
            is_locked INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS system_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            weather_city TEXT DEFAULT 'Bremen',
            weather_plz TEXT DEFAULT '28195',
            weather_service TEXT DEFAULT 'open_meteo',
            api_key TEXT DEFAULT '',
            weather_latitude REAL,
            weather_longitude REAL,
            live_temp TEXT DEFAULT '--',
            live_rain TEXT DEFAULT '--',
            header_show_users INTEGER NOT NULL DEFAULT 1,
            header_show_view_mode INTEGER NOT NULL DEFAULT 1,
            header_show_weather INTEGER NOT NULL DEFAULT 1,
            api_url_open_meteo TEXT,
            api_url_weather_api TEXT,
            api_url_zippopotam TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS weather_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            weather_city TEXT NOT NULL DEFAULT '',
            weather_plz TEXT NOT NULL DEFAULT '',
            weather_latitude REAL,
            weather_longitude REAL,
            is_active INTEGER NOT NULL DEFAULT 0
        )
    """)
    _migrate_weather_locations(cursor)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            start_day TEXT NOT NULL,
            end_day TEXT NOT NULL,
            days_json TEXT NOT NULL DEFAULT '[]',
            hours_count INTEGER NOT NULL,
            hours_json TEXT NOT NULL,
            uniform_time INTEGER NOT NULL DEFAULT 1,
            uniform_count INTEGER NOT NULL DEFAULT 1,
            uniform_activities INTEGER NOT NULL DEFAULT 1,
            uniform_task_id INTEGER,
            activity_subjects_json TEXT NOT NULL DEFAULT '{}',
            day_hours_json TEXT NOT NULL DEFAULT '{}',
            exclude_school_holidays INTEGER NOT NULL DEFAULT 0,
            exclude_public_holidays INTEGER NOT NULL DEFAULT 0
        )
    """)

    cursor.execute("PRAGMA table_info(plans)")
    plan_columns = {row["name"] for row in cursor.fetchall()}
    if "days_json" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN days_json TEXT NOT NULL DEFAULT '[]'")
        weekdays = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
        for plan in cursor.execute("SELECT id, start_day, end_day FROM plans").fetchall():
            try:
                first_day = weekdays.index(plan["start_day"])
                last_day = weekdays.index(plan["end_day"])
                days = list(weekdays[first_day:last_day + 1]) if first_day <= last_day else []
            except ValueError:
                days = []
            cursor.execute(
                "UPDATE plans SET days_json = ? WHERE id = ?",
                (json.dumps(days), plan["id"]),
            )
    if "exclude_school_holidays" not in plan_columns:
        cursor.execute(
            "ALTER TABLE plans ADD COLUMN exclude_school_holidays INTEGER NOT NULL DEFAULT 0"
        )
    if "exclude_public_holidays" not in plan_columns:
        cursor.execute(
            "ALTER TABLE plans ADD COLUMN exclude_public_holidays INTEGER NOT NULL DEFAULT 0"
        )
    if "uniform_time" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN uniform_time INTEGER NOT NULL DEFAULT 1")
    if "uniform_count" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN uniform_count INTEGER NOT NULL DEFAULT 1")
    if "uniform_activities" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN uniform_activities INTEGER NOT NULL DEFAULT 1")
    if "uniform_task_id" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN uniform_task_id INTEGER")
    if "activity_subjects_json" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN activity_subjects_json TEXT NOT NULL DEFAULT '{}'")
    if "day_hours_json" not in plan_columns:
        cursor.execute("ALTER TABLE plans ADD COLUMN day_hours_json TEXT NOT NULL DEFAULT '{}'")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS holiday_states (
            state_code TEXT PRIMARY KEY,
            added_at TEXT NOT NULL
        )
    """)

    cursor.execute("PRAGMA table_info(holiday_states)")
    holiday_state_columns = {row["name"] for row in cursor.fetchall()}
    if "api_url" in holiday_state_columns or "api_key" in holiday_state_columns:
        cursor.execute("""
            CREATE TABLE holiday_states_new (
                state_code TEXT PRIMARY KEY,
                added_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            INSERT INTO holiday_states_new (state_code, added_at)
            SELECT state_code, added_at FROM holiday_states
        """)
        cursor.execute("DROP TABLE holiday_states")
        cursor.execute("ALTER TABLE holiday_states_new RENAME TO holiday_states")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS holiday_years (
            state_code TEXT NOT NULL,
            year INTEGER NOT NULL,
            synced_at TEXT NOT NULL,
            PRIMARY KEY (state_code, year)
        )
    """)

    cursor.execute("PRAGMA table_info(holiday_years)")
    holiday_year_columns = {row["name"] for row in cursor.fetchall()}
    if "source_url" in holiday_year_columns:
        cursor.execute("""
            CREATE TABLE holiday_years_new (
                state_code TEXT NOT NULL,
                year INTEGER NOT NULL,
                synced_at TEXT NOT NULL,
                PRIMARY KEY (state_code, year)
            )
        """)
        cursor.execute("""
            INSERT INTO holiday_years_new (state_code, year, synced_at)
            SELECT state_code, year, synced_at FROM holiday_years
        """)
        cursor.execute("DROP TABLE holiday_years")
        cursor.execute("ALTER TABLE holiday_years_new RENAME TO holiday_years")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS holidays (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            state_code TEXT NOT NULL,
            year INTEGER NOT NULL,
            holiday_type TEXT NOT NULL DEFAULT 'school',
            name TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            UNIQUE (state_code, year, holiday_type, name, start_date, end_date)
        )
    """)

    cursor.execute("PRAGMA table_info(holidays)")
    holiday_columns = {row["name"] for row in cursor.fetchall()}
    if "holiday_type" not in holiday_columns:
        cursor.execute(
            "ALTER TABLE holidays ADD COLUMN holiday_type TEXT NOT NULL DEFAULT 'school'"
        )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS plan_event_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            color TEXT NOT NULL,
            UNIQUE(name, color)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS person_event_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            color TEXT NOT NULL,
            UNIQUE(user_id, name, color),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_plan_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            plan_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(plan_id) REFERENCES plans(id)
        )
    """)

    # A member may use multiple plans. Older databases contain the UNIQUE(user_id)
    # constraint, so recreate the table without it when that constraint is present.
    cursor.execute("PRAGMA index_list('user_plan_assignments')")
    unique_indexes = [
        row
        for row in cursor.fetchall()
        if row["unique"]
        and row["origin"] != "pk"
    ]
    for index in unique_indexes:
        cursor.execute(f"PRAGMA index_info('{index['name']}')")
        indexed_columns = [row["name"] for row in cursor.fetchall()]
        if indexed_columns == ["user_id"]:
            cursor.execute("ALTER TABLE user_plan_assignments RENAME TO user_plan_assignments_old")
            cursor.execute("""
                CREATE TABLE user_plan_assignments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    plan_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(plan_id) REFERENCES plans(id),
                    UNIQUE(user_id, plan_id)
                )
            """)
            cursor.execute("""
                INSERT INTO user_plan_assignments (id, user_id, plan_id, title)
                SELECT id, user_id, plan_id, title
                FROM user_plan_assignments_old
            """)
            cursor.execute("DROP TABLE user_plan_assignments_old")
            break

    cursor.execute("PRAGMA table_info(users)")
    user_cols = [row["name"] for row in cursor.fetchall()]
    if "state_code" not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN state_code TEXT")
    if "assigned_plan_id" not in user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN assigned_plan_id INTEGER")
    
    # REPARIERT & ERWEITERT: Migrationsschutz für bestehende Installationen (Fügt Spalten live hinzu)
    cursor.execute("PRAGMA table_info(time_blocks)")
    block_cols = [row["name"] for row in cursor.fetchall()]
    if "short_title" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN short_title TEXT")
    if "color" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN color TEXT")
    if "plan_assignment_id" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN plan_assignment_id INTEGER")
    if "plan_period" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN plan_period INTEGER")
    if "is_visible" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN is_visible INTEGER NOT NULL DEFAULT 1")
    if "plan_event_type_id" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN plan_event_type_id INTEGER")
    if "person_event_type_id" not in block_cols:
        cursor.execute("ALTER TABLE time_blocks ADD COLUMN person_event_type_id INTEGER")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_time_blocks_plan_assignment "
        "ON time_blocks(plan_assignment_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_time_blocks_plan_event_type "
        "ON time_blocks(plan_event_type_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_time_blocks_person_event_type "
        "ON time_blocks(person_event_type_id)"
    )

    weekdays = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
    assigned_users = cursor.execute(
        """
        SELECT users.id AS user_id, users.assigned_plan_id, plans.name, plans.days_json,
               plans.hours_json, plans.day_hours_json
        FROM users
        JOIN plans ON plans.id = users.assigned_plan_id
        LEFT JOIN user_plan_assignments ON user_plan_assignments.user_id = users.id
        WHERE user_plan_assignments.id IS NULL
        """
    ).fetchall()
    for assigned_user in assigned_users:
        assignment_cursor = cursor.execute(
            "INSERT INTO user_plan_assignments (user_id, plan_id, title) VALUES (?, ?, ?)",
            (assigned_user["user_id"], assigned_user["assigned_plan_id"], assigned_user["name"]),
        )
        try:
            plan_days = json.loads(assigned_user["days_json"])
            plan_hours_by_day = get_plan_hours_by_day(assigned_user, plan_days)
        except (ValueError, TypeError, json.JSONDecodeError):
            continue
        if (
            not isinstance(plan_days, list)
            or not plan_days
            or any(day not in weekdays for day in plan_days)
            or any(
                not isinstance(day_hours, list)
                or not day_hours
                or any(
                    not isinstance(hour, dict)
                    or not isinstance(hour.get("start_time"), str)
                    or not isinstance(hour.get("end_time"), str)
                    for hour in day_hours
                )
                for day_hours in plan_hours_by_day.values()
            )
        ):
            continue
        assignment_id = assignment_cursor.lastrowid
        for day in weekdays:
            if day not in plan_days:
                continue
            for period, hour in enumerate(plan_hours_by_day[day], start=1):
                cursor.execute(
                    """
                    UPDATE time_blocks
                    SET plan_assignment_id = ?, plan_period = ?,
                        color = COALESCE(color, '#fd7e14')
                    WHERE user_id = ? AND type = 'school' AND day_of_week = ?
                      AND start_time = ? AND end_time = ? AND plan_assignment_id IS NULL
                    """,
                    (
                        assignment_id,
                        period,
                        assigned_user["user_id"],
                        day,
                        hour.get("start_time"),
                        hour.get("end_time"),
                    ),
                )

    legacy_plan_blocks = cursor.execute(
        """
        SELECT id, title, color
        FROM time_blocks
        WHERE plan_assignment_id IS NOT NULL AND plan_event_type_id IS NULL
        """
    ).fetchall()
    for block in legacy_plan_blocks:
        color = str(block["color"] or "#fd7e14")
        if (
            len(color) != 7
            or color[0] != "#"
            or any(character not in "0123456789abcdefABCDEF" for character in color[1:])
        ):
            color = "#fd7e14"
        cursor.execute(
            "INSERT OR IGNORE INTO plan_event_types (name, color) VALUES (?, ?)",
            (block["title"], color),
        )
        event_type = cursor.execute(
            "SELECT id FROM plan_event_types WHERE name = ? AND color = ?",
            (block["title"], color),
        ).fetchone()
        cursor.execute(
            "UPDATE time_blocks SET plan_event_type_id = ? WHERE id = ?",
            (event_type["id"], block["id"]),
        )

    legacy_plan_blocks = cursor.execute(
        """
        SELECT time_blocks.id, time_blocks.user_id, time_blocks.title, time_blocks.color,
               plan_event_types.name AS event_type_name,
               plan_event_types.color AS event_type_color
        FROM time_blocks
        LEFT JOIN plan_event_types ON plan_event_types.id = time_blocks.plan_event_type_id
        WHERE time_blocks.plan_assignment_id IS NOT NULL
          AND time_blocks.person_event_type_id IS NULL
        """
    ).fetchall()
    for block in legacy_plan_blocks:
        name = block["event_type_name"] or block["title"]
        color = str(block["event_type_color"] or block["color"] or "#fd7e14")
        if (
            len(color) != 7
            or color[0] != "#"
            or any(character not in "0123456789abcdefABCDEF" for character in color[1:])
        ):
            color = "#fd7e14"
        cursor.execute(
            "INSERT OR IGNORE INTO person_event_types (user_id, name, color) VALUES (?, ?, ?)",
            (block["user_id"], name, color),
        )
        event_type = cursor.execute(
            """
            SELECT id FROM person_event_types
            WHERE user_id = ? AND name = ? AND color = ?
            """,
            (block["user_id"], name, color),
        ).fetchone()
        cursor.execute(
            "UPDATE time_blocks SET person_event_type_id = ? WHERE id = ?",
            (event_type["id"], block["id"]),
        )

    cursor.execute("PRAGMA table_info(system_config)")
    cols = [row["name"] for row in cursor.fetchall()]
    if "api_url_open_meteo" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN api_url_open_meteo TEXT")
    if "api_url_weather_api" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN api_url_weather_api TEXT")
    if "api_url_zippopotam" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN api_url_zippopotam TEXT")
    if "weather_latitude" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN weather_latitude REAL")
    if "weather_longitude" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN weather_longitude REAL")
    if "header_show_users" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN header_show_users INTEGER NOT NULL DEFAULT 1")
    if "header_show_view_mode" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN header_show_view_mode INTEGER NOT NULL DEFAULT 1")
    if "header_show_weather" not in cols:
        cursor.execute("ALTER TABLE system_config ADD COLUMN header_show_weather INTEGER NOT NULL DEFAULT 1")
    
    cursor.execute("""
        UPDATE system_config 
        SET api_url_open_meteo = 'https://' || 'api.' || 'open-meteo' || '.com/v1/' || 'fore' || 'cast'
    """)
    cursor.execute("""
        UPDATE system_config 
        SET api_url_weather_api = 'http://' || 'api.' || 'weatherapi' || '.com/v1/' || 'fore' || 'cast' || '.json'
    """)
    cursor.execute("""
        UPDATE system_config 
        SET api_url_zippopotam = 'https://' || 'api.' || 'zippopotam' || '.us/de/'
    """)
    cursor.execute("UPDATE system_config SET weather_service = 'open_meteo' WHERE weather_service = 'manual'")
    # NEU: Befüllt die Kategorien-Tabelle mit deinen originalen Familienfarben, falls sie leer ist
    cat_count = cursor.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    if cat_count == 0:
        default_cats = [
            ('duty', 'Pflicht (Duty)', '#fa5252', 'Duty'),
            ('media', 'Medienzeit', '#be4bdb', 'Media'),
            ('school', 'Schule / Hausaufgaben', '#fd7e14', 'Schule'),
            ('sport', 'Sport / Verein', '#40c057', 'Sport'),
            ('patchwork_garden', 'Garten / Patchwork', '#fab005', 'Garten'),
            ('family', 'Familienzeit', '#15aabf', 'Family')
        ]
        cursor.executemany("INSERT INTO categories (value, label, color, default_short) VALUES (?, ?, ?, ?)", default_cats)

    school_category = cursor.execute(
        "SELECT id FROM categories WHERE value = 'school' ORDER BY id LIMIT 1"
    ).fetchone()
    if school_category is None:
        school_category = cursor.execute(
            "SELECT id FROM categories ORDER BY id LIMIT 1"
        ).fetchone()
    if school_category is not None:
        legacy_event_types = cursor.execute(
            """
            SELECT person_event_types.id, person_event_types.user_id,
                   person_event_types.name, person_event_types.color
            FROM person_event_types
            LEFT JOIN task_event_type_migrations
                ON task_event_type_migrations.event_type_id = person_event_types.id
            WHERE task_event_type_migrations.event_type_id IS NULL
            ORDER BY person_event_types.id
            """
        ).fetchall()
        for event_type in legacy_event_types:
            task_cursor = cursor.execute(
                "INSERT INTO tasks (title, color, category_id) VALUES (?, ?, ?)",
                (event_type["name"], event_type["color"], school_category["id"]),
            )
            task_id = task_cursor.lastrowid
            cursor.execute(
                "INSERT INTO task_participants (task_id, user_id) VALUES (?, ?)",
                (task_id, event_type["user_id"]),
            )
            cursor.execute(
                "INSERT INTO task_event_type_migrations (event_type_id, task_id) VALUES (?, ?)",
                (event_type["id"], task_id),
            )

    cursor.execute(
        """
        UPDATE person_event_types
        SET name = (
                SELECT tasks.title
                FROM task_event_type_migrations
                JOIN tasks ON tasks.id = task_event_type_migrations.task_id
                WHERE task_event_type_migrations.event_type_id = person_event_types.id
            ),
            color = (
                SELECT tasks.color
                FROM task_event_type_migrations
                JOIN tasks ON tasks.id = task_event_type_migrations.task_id
                WHERE task_event_type_migrations.event_type_id = person_event_types.id
            )
        WHERE id IN (SELECT event_type_id FROM task_event_type_migrations)
          AND EXISTS (
              SELECT 1
              FROM task_event_type_migrations
              JOIN tasks ON tasks.id = task_event_type_migrations.task_id
              WHERE task_event_type_migrations.event_type_id = person_event_types.id
                AND (person_event_types.name IS NOT tasks.title
                     OR person_event_types.color IS NOT tasks.color)
          )
        """
    )
    cursor.execute(
        """
        UPDATE time_blocks
        SET title = (
                SELECT person_event_types.name
                FROM person_event_types
                WHERE person_event_types.id = time_blocks.person_event_type_id
            ),
            short_title = (
                SELECT substr(person_event_types.name, 1, 6)
                FROM person_event_types
                WHERE person_event_types.id = time_blocks.person_event_type_id
            ),
            color = (
                SELECT person_event_types.color
                FROM person_event_types
                WHERE person_event_types.id = time_blocks.person_event_type_id
            )
        WHERE person_event_type_id IN (SELECT event_type_id FROM task_event_type_migrations)
          AND (title IS NOT (
                  SELECT person_event_types.name
                  FROM person_event_types
                  WHERE person_event_types.id = time_blocks.person_event_type_id
              )
              OR short_title IS NOT (
                  SELECT substr(person_event_types.name, 1, 6)
                  FROM person_event_types
                  WHERE person_event_types.id = time_blocks.person_event_type_id
              )
              OR color IS NOT (
                  SELECT person_event_types.color
                  FROM person_event_types
                  WHERE person_event_types.id = time_blocks.person_event_type_id
              ))
        """
    )
    config_count = cursor.execute("SELECT COUNT(*) FROM system_config").fetchone()[0]
    if config_count == 0:
        cursor.execute("""
            INSERT INTO system_config (
                weather_city, weather_plz, weather_service, api_key, live_temp, live_rain, api_url_open_meteo, api_url_weather_api, api_url_zippopotam
            ) VALUES (
                'Bremen', '28195', 'open_meteo', '', '--', '--', 
                'https://' || 'api.' || 'open-meteo' || '.com/v1/' || 'fore' || 'cast',
                'http://' || 'api.' || 'weatherapi' || '.com/v1/' || 'fore' || 'cast' || '.json',
                'https://' || 'api.' || 'zippopotam' || '.us/de/'
            )
        """)

    location_count = cursor.execute("SELECT COUNT(*) FROM weather_locations").fetchone()[0]
    if location_count == 0:
        legacy_config = cursor.execute(
            """
            SELECT weather_city, weather_plz, weather_service, api_key,
                   weather_latitude, weather_longitude
            FROM system_config ORDER BY id ASC LIMIT 1
            """
        ).fetchone()
        if legacy_config:
            cursor.execute(
                """
                INSERT INTO weather_locations (
                    weather_city, weather_plz, weather_latitude, weather_longitude, is_active
                )
                VALUES (?, ?, ?, ?, 1)
                """,
                (
                    legacy_config["weather_city"] or "",
                    legacy_config["weather_plz"] or "",
                    legacy_config["weather_latitude"],
                    legacy_config["weather_longitude"],
                ),
            )

    cursor.execute("DROP TABLE IF EXISTS holiday_settings")

def _install_family_data_revision_triggers(cursor):
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS family_data_revision (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            revision INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    cursor.execute(
        "INSERT OR IGNORE INTO family_data_revision (id, revision) VALUES (1, 0)"
    )

    tables = (
        "users",
        "rewards",
        "categories",
        "tasks",
        "family_tasks",
        "family_task_series",
        "family_task_comments",
        "shopping_list_items",
        "recipes",
        "ai_agents",
        "vocab_lessons",
        "vocab_words",
        "vocab_settings",
        "vocab_tests",
        "vocab_attempts",
        "task_participants",
        "task_event_type_migrations",
        "time_blocks",
        "weather_locations",
        "plans",
        "holiday_states",
        "holiday_years",
        "holidays",
        "plan_event_types",
        "person_event_types",
        "user_plan_assignments",
    )
    for table in tables:
        for operation in ("INSERT", "UPDATE", "DELETE"):
            trigger_name = f"trg_family_revision_{table}_{operation.lower()}"
            cursor.execute(
                f"""
                CREATE TRIGGER IF NOT EXISTS {trigger_name}
                AFTER {operation} ON {table}
                BEGIN
                    UPDATE family_data_revision
                    SET revision = revision + 1
                    WHERE id = 1;
                END
                """
            )

    for operation in ("INSERT", "DELETE"):
        trigger_name = f"trg_family_revision_system_config_{operation.lower()}"
        cursor.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS {trigger_name}
            AFTER {operation} ON system_config
            BEGIN
                UPDATE family_data_revision
                SET revision = revision + 1
                WHERE id = 1;
            END
            """
        )

    cursor.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_family_revision_system_config_update
        AFTER UPDATE ON system_config
        WHEN OLD.weather_city IS NOT NEW.weather_city
          OR OLD.weather_plz IS NOT NEW.weather_plz
          OR OLD.weather_service IS NOT NEW.weather_service
          OR OLD.api_key IS NOT NEW.api_key
          OR OLD.weather_latitude IS NOT NEW.weather_latitude
          OR OLD.weather_longitude IS NOT NEW.weather_longitude
          OR OLD.header_show_users IS NOT NEW.header_show_users
          OR OLD.header_show_view_mode IS NOT NEW.header_show_view_mode
          OR OLD.header_show_weather IS NOT NEW.header_show_weather
          OR OLD.api_url_open_meteo IS NOT NEW.api_url_open_meteo
          OR OLD.api_url_weather_api IS NOT NEW.api_url_weather_api
          OR OLD.api_url_zippopotam IS NOT NEW.api_url_zippopotam
        BEGIN
            UPDATE family_data_revision
            SET revision = revision + 1
            WHERE id = 1;
        END
        """
    )


def _migrate_weather_locations(cursor):
    columns = {
        row["name"] for row in cursor.execute("PRAGMA table_info(weather_locations)")
    }
    if not {"name", "weather_service", "api_key"}.intersection(columns):
        return

    temporary_table = f"weather_locations_migration_{uuid4().hex}"
    started_transaction = not cursor.connection.in_transaction
    if started_transaction:
        cursor.execute("BEGIN")
    savepoint_open = False
    try:
        cursor.execute("SAVEPOINT weather_locations_migration")
        savepoint_open = True
        sequence = None
        if cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'"
        ).fetchone():
            sequence = cursor.execute(
                "SELECT seq FROM sqlite_sequence WHERE name = 'weather_locations'"
            ).fetchone()

        cursor.execute(
            f"""
            CREATE TABLE "{temporary_table}" (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                weather_city TEXT NOT NULL DEFAULT '',
                weather_plz TEXT NOT NULL DEFAULT '',
                weather_latitude REAL,
                weather_longitude REAL,
                is_active INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO "{temporary_table}" (
                id, weather_city, weather_plz, weather_latitude, weather_longitude, is_active
            )
            SELECT id, weather_city, weather_plz, weather_latitude, weather_longitude, is_active
            FROM weather_locations
            """
        )
        cursor.execute("DROP TABLE weather_locations")
        cursor.execute(f'ALTER TABLE "{temporary_table}" RENAME TO weather_locations')
        if sequence is not None and sequence[0] is not None:
            cursor.execute(
                "UPDATE sqlite_sequence SET seq = MAX(COALESCE(seq, 0), ?) WHERE name = 'weather_locations'",
                (sequence[0],),
            )
            if cursor.rowcount == 0:
                cursor.execute(
                    "INSERT INTO sqlite_sequence (name, seq) VALUES ('weather_locations', ?)",
                    (sequence[0],),
                )
        cursor.execute("RELEASE SAVEPOINT weather_locations_migration")
        savepoint_open = False
    except Exception:
        if savepoint_open:
            cursor.execute("ROLLBACK TO SAVEPOINT weather_locations_migration")
            cursor.execute("RELEASE SAVEPOINT weather_locations_migration")
        if started_transaction:
            cursor.connection.rollback()
        raise


def _verify_notes_user_index(conn):
    index = conn.execute(
        "SELECT type, tbl_name FROM sqlite_master WHERE name = ? COLLATE NOCASE",
        ("idx_notes_user_id",),
    ).fetchone()
    if index is None or tuple(index) != ("index", "notes"):
        raise SchemaMigrationError("Migration 1: Notizindex fehlt oder gehört zu einer anderen Tabelle.")
    indexes = conn.execute('PRAGMA index_list("notes")').fetchall()
    matching = [row for row in indexes if row[1] == "idx_notes_user_id"]
    columns = conn.execute('PRAGMA index_info("idx_notes_user_id")').fetchall()
    if len(matching) != 1 or matching[0][2] or matching[0][4] or [row[2] for row in columns] != ["user_id"]:
        raise SchemaMigrationError("Migration 1: Notizindex hat eine unerwartete Definition.")


def _create_notes_user_index(conn):
    conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_user_id ON notes (user_id)")
    _verify_notes_user_index(conn)


def _create_ai_agents(conn):
    conn.execute(
        """CREATE TABLE ai_agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            system_prompt TEXT NOT NULL
        )"""
    )


def _verify_ai_agents(conn):
    table = conn.execute(
        "SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE",
        ("ai_agents",),
    ).fetchone()
    columns = [
        (row[1], row[2].upper(), row[3], row[5], row[6])
        for row in conn.execute('PRAGMA table_xinfo("ai_agents")')
    ]
    if table is None or table[0] != "table" or columns != [
        ("id", "INTEGER", 0, 1, 0),
        ("name", "TEXT", 1, 0, 0),
        ("system_prompt", "TEXT", 1, 0, 0),
    ]:
        raise SchemaMigrationError("Migration 2: KI-Agententabelle fehlt oder hat ein unerwartetes Schema.")


def _create_vocabulary_tables(conn):
    conn.execute(
        """CREATE TABLE vocab_lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            encrypted_title TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_id INTEGER NOT NULL REFERENCES vocab_lessons(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            encrypted_content TEXT NOT NULL,
            box_level INTEGER NOT NULL CHECK (box_level BETWEEN 1 AND 3),
            due_date TEXT NOT NULL,
            archived_at TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_word_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word_id INTEGER NOT NULL REFERENCES vocab_words(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            type TEXT NOT NULL,
            encrypted_snapshot TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute(
        "CREATE INDEX idx_vocab_words_due ON vocab_words (profile_id, language, due_date)"
    )


def _verify_vocabulary_tables(conn):
    expected = {
        "vocab_lessons": [
            ("id", "INTEGER", 0, 1, 0), ("profile_id", "INTEGER", 1, 0, 0),
            ("language", "TEXT", 1, 0, 0), ("encrypted_title", "TEXT", 1, 0, 0),
            ("created_at", "TEXT", 1, 0, 0),
        ],
        "vocab_words": [
            ("id", "INTEGER", 0, 1, 0), ("lesson_id", "INTEGER", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("language", "TEXT", 1, 0, 0),
            ("encrypted_content", "TEXT", 1, 0, 0), ("box_level", "INTEGER", 1, 0, 0),
            ("due_date", "TEXT", 1, 0, 0), ("archived_at", "TEXT", 0, 0, 0),
        ],
        "vocab_word_events": [
            ("id", "INTEGER", 0, 1, 0), ("word_id", "INTEGER", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("type", "TEXT", 1, 0, 0),
            ("encrypted_snapshot", "TEXT", 1, 0, 0), ("created_at", "TEXT", 1, 0, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute(
            "SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 3: Vokabeltabellen fehlen oder haben ein unerwartetes Schema.")
    index = conn.execute(
        "SELECT type, tbl_name FROM sqlite_master WHERE name = 'idx_vocab_words_due'"
    ).fetchone()
    if index is None or tuple(index) != ("index", "vocab_words") or [
        row[2] for row in conn.execute('PRAGMA index_info("idx_vocab_words_due")')
    ] != ["profile_id", "language", "due_date"]:
        raise SchemaMigrationError("Migration 3: Vokabelindex fehlt oder hat eine unerwartete Definition.")


def _create_vocabulary_settings(conn):
    conn.execute(
        """CREATE TABLE vocab_settings (
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            agent_id INTEGER REFERENCES ai_agents(id),
            PRIMARY KEY (profile_id, language)
        )"""
    )


def _verify_vocabulary_settings(conn):
    table = conn.execute(
        "SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", ("vocab_settings",)
    ).fetchone()
    columns = [
        (row[1], row[2].upper(), row[3], row[5], row[6])
        for row in conn.execute('PRAGMA table_xinfo("vocab_settings")')
    ]
    if table is None or table[0] != "table" or columns != [
        ("profile_id", "INTEGER", 1, 1, 0), ("language", "TEXT", 1, 2, 0),
        ("agent_id", "INTEGER", 0, 0, 0),
    ]:
        raise SchemaMigrationError("Migration 4: Vokabeleinstellungen fehlen oder haben ein unerwartetes Schema.")


def _create_vocabulary_training(conn):
    conn.execute(
        """CREATE TABLE vocab_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            encrypted_snapshot TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_completed_date TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id INTEGER NOT NULL REFERENCES vocab_tests(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('draft', 'review', 'completed', 'cancelled')),
            version INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            completed_date TEXT,
            encrypted_results TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_commands (
            profile_id INTEGER NOT NULL REFERENCES users(id),
            command_id TEXT NOT NULL,
            encrypted_request TEXT NOT NULL,
            attempt_id INTEGER NOT NULL REFERENCES vocab_attempts(id),
            PRIMARY KEY (profile_id, command_id)
        )"""
    )
    conn.execute(
        """CREATE UNIQUE INDEX idx_vocab_open_attempt ON vocab_attempts (profile_id, language)
           WHERE state IN ('draft', 'review')"""
    )
    conn.execute("CREATE INDEX idx_vocab_attempts_test ON vocab_attempts (test_id, id)")


def _verify_vocabulary_training(conn):
    expected = {
        "vocab_tests": [
            ("id", "INTEGER", 0, 1, 0), ("profile_id", "INTEGER", 1, 0, 0),
            ("language", "TEXT", 1, 0, 0), ("encrypted_snapshot", "TEXT", 1, 0, 0),
            ("created_at", "TEXT", 1, 0, 0), ("last_completed_date", "TEXT", 0, 0, 0),
        ],
        "vocab_attempts": [
            ("id", "INTEGER", 0, 1, 0), ("test_id", "INTEGER", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("language", "TEXT", 1, 0, 0),
            ("state", "TEXT", 1, 0, 0), ("version", "INTEGER", 1, 0, 0),
            ("started_at", "TEXT", 1, 0, 0), ("completed_at", "TEXT", 0, 0, 0),
            ("completed_date", "TEXT", 0, 0, 0),
            ("encrypted_results", "TEXT", 0, 0, 0),
        ],
        "vocab_commands": [
            ("profile_id", "INTEGER", 1, 1, 0), ("command_id", "TEXT", 1, 2, 0),
            ("encrypted_request", "TEXT", 1, 0, 0), ("attempt_id", "INTEGER", 1, 0, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute(
            "SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 5: Übungstabellen fehlen oder haben ein unerwartetes Schema.")
    for name, table, columns, unique, partial in [
        ("idx_vocab_open_attempt", "vocab_attempts", ["profile_id", "language"], 1, 1),
        ("idx_vocab_attempts_test", "vocab_attempts", ["test_id", "id"], 0, 0),
    ]:
        indexes = conn.execute(f'PRAGMA index_list("{table}")').fetchall()
        match = [row for row in indexes if row[1] == name]
        if (len(match) != 1 or match[0][2] != unique or match[0][4] != partial
                or [row[2] for row in conn.execute(f'PRAGMA index_info("{name}")')] != columns):
            raise SchemaMigrationError("Migration 5: Übungsindex fehlt oder hat eine unerwartete Definition.")
    index_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_vocab_open_attempt'"
    ).fetchone()
    if index_sql is None or " ".join(index_sql[0].lower().split()) != (
        "create unique index idx_vocab_open_attempt on vocab_attempts (profile_id, language) "
        "where state in ('draft', 'review')"
    ):
        raise SchemaMigrationError("Migration 5: Übungsindex hat eine unerwartete Definition.")


def _create_vocabulary_photo_support(conn):
    conn.execute(
        """CREATE TABLE vocab_photo_keys (
            attempt_id INTEGER PRIMARY KEY REFERENCES vocab_attempts(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            photo_key TEXT NOT NULL UNIQUE
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_ai_reviews (
            attempt_id INTEGER PRIMARY KEY REFERENCES vocab_attempts(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            encrypted_feedback TEXT NOT NULL
        )"""
    )


def _verify_vocabulary_photo_support(conn):
    expected = {
        "vocab_photo_keys": [
            ("attempt_id", "INTEGER", 0, 1, 0), ("profile_id", "INTEGER", 1, 0, 0),
            ("photo_key", "TEXT", 1, 0, 0),
        ],
        "vocab_ai_reviews": [
            ("attempt_id", "INTEGER", 0, 1, 0), ("profile_id", "INTEGER", 1, 0, 0),
            ("encrypted_feedback", "TEXT", 1, 0, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute("SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 6: Fototabellen fehlen oder haben ein unerwartetes Schema.")
        references = {
            (row[3], row[2], row[4]) for row in conn.execute(f'PRAGMA foreign_key_list("{name}")')
        }
        if references != {("attempt_id", "vocab_attempts", "id"), ("profile_id", "users", "id")}:
            raise SchemaMigrationError("Migration 6: Foto-Fremdschlüssel fehlen oder sind ungültig.")
    indexes = conn.execute('PRAGMA index_list("vocab_photo_keys")').fetchall()
    if not any(
        index[2] == 1 and index[4] == 0
        and [row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (index[1],))] == ["photo_key"]
        for index in indexes
    ):
        raise SchemaMigrationError("Migration 6: Der Fotoindex fehlt oder ist ungültig.")


def _create_vocabulary_weaknesses(conn):
    categories = "('akzente', 'doppelkonsonanten', 'artikel', 'endungen', 'rechtschreibung', 'wortbedeutung', 'sonstiges')"
    conn.execute(
        f"""CREATE TABLE vocab_weakness_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id INTEGER NOT NULL REFERENCES vocab_attempts(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            word_id INTEGER NOT NULL REFERENCES vocab_words(id),
            word_event_id INTEGER NOT NULL REFERENCES vocab_word_events(id),
            category TEXT NOT NULL CHECK (category IN {categories}),
            change INTEGER NOT NULL CHECK (change IN (-1, 1, 2)),
            UNIQUE (attempt_id, word_id, category)
        )"""
    )
    conn.execute(
        f"""CREATE TABLE vocab_weaknesses (
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            category TEXT NOT NULL CHECK (category IN {categories}),
            score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 10),
            active INTEGER NOT NULL CHECK (active IN (0, 1)),
            resolved INTEGER NOT NULL CHECK (resolved IN (0, 1)),
            last_increased_event_id INTEGER NOT NULL,
            PRIMARY KEY (profile_id, language, category),
            CHECK ((active = 1 AND score > 0 AND resolved = 0) OR (active = 0 AND score < 4))
        )"""
    )
    conn.execute(
        f"""CREATE TABLE vocab_word_weaknesses (
            profile_id INTEGER NOT NULL REFERENCES users(id),
            word_id INTEGER NOT NULL REFERENCES vocab_words(id),
            word_event_id INTEGER NOT NULL REFERENCES vocab_word_events(id),
            category TEXT NOT NULL CHECK (category IN {categories}),
            PRIMARY KEY (profile_id, word_id, category)
        )"""
    )


def _verify_vocabulary_weaknesses(conn):
    expected = {
        "vocab_weakness_events": [
            ("id", "INTEGER", 0, 1, 0), ("attempt_id", "INTEGER", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("language", "TEXT", 1, 0, 0),
            ("word_id", "INTEGER", 1, 0, 0), ("word_event_id", "INTEGER", 1, 0, 0),
            ("category", "TEXT", 1, 0, 0), ("change", "INTEGER", 1, 0, 0),
        ],
        "vocab_weaknesses": [
            ("profile_id", "INTEGER", 1, 1, 0), ("language", "TEXT", 1, 2, 0),
            ("category", "TEXT", 1, 3, 0), ("score", "INTEGER", 1, 0, 0),
            ("active", "INTEGER", 1, 0, 0), ("resolved", "INTEGER", 1, 0, 0),
            ("last_increased_event_id", "INTEGER", 1, 0, 0),
        ],
        "vocab_word_weaknesses": [
            ("profile_id", "INTEGER", 1, 1, 0), ("word_id", "INTEGER", 1, 2, 0),
            ("word_event_id", "INTEGER", 1, 0, 0), ("category", "TEXT", 1, 3, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute("SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 7: Schwerpunktdaten fehlen oder haben ein unerwartetes Schema.")
        expected_references = {("profile_id", "users", "id")}
        if name in ("vocab_weakness_events", "vocab_word_weaknesses"):
            expected_references.update({
                ("word_id", "vocab_words", "id"), ("word_event_id", "vocab_word_events", "id"),
            })
        if name == "vocab_weakness_events":
            expected_references.add(("attempt_id", "vocab_attempts", "id"))
        references = {(row[3], row[2], row[4]) for row in conn.execute(f'PRAGMA foreign_key_list("{name}")')}
        if references != expected_references:
            raise SchemaMigrationError("Migration 7: Schwerpunkt-Fremdschlüssel fehlen oder sind ungültig.")
    indexes = conn.execute('PRAGMA index_list("vocab_weakness_events")').fetchall()
    if not any(
        index[2] == 1 and index[4] == 0
        and [row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (index[1],))]
        == ["attempt_id", "word_id", "category"]
        for index in indexes
    ):
        raise SchemaMigrationError("Migration 7: Der Schwerpunktindex fehlt oder ist ungültig.")


def _create_vocabulary_levels(conn):
    conn.execute(
        """CREATE TABLE vocab_levels (
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            teacher_key TEXT NOT NULL,
            level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 10),
            PRIMARY KEY (profile_id, language, teacher_key)
        )"""
    )
    conn.execute(
        """CREATE TABLE vocab_level_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id INTEGER NOT NULL UNIQUE REFERENCES vocab_attempts(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            language TEXT NOT NULL,
            teacher_key TEXT NOT NULL,
            old_level INTEGER NOT NULL CHECK (old_level BETWEEN 1 AND 10),
            new_level INTEGER NOT NULL CHECK (new_level BETWEEN 1 AND 10)
        )"""
    )
    conn.execute(
        "CREATE INDEX idx_vocab_level_history ON vocab_level_events (profile_id, language, teacher_key, id)"
    )


def _verify_vocabulary_levels(conn):
    expected = {
        "vocab_levels": [
            ("profile_id", "INTEGER", 1, 1, 0), ("language", "TEXT", 1, 2, 0),
            ("teacher_key", "TEXT", 1, 3, 0), ("level", "INTEGER", 1, 0, 0),
        ],
        "vocab_level_events": [
            ("id", "INTEGER", 0, 1, 0), ("attempt_id", "INTEGER", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("language", "TEXT", 1, 0, 0),
            ("teacher_key", "TEXT", 1, 0, 0), ("old_level", "INTEGER", 1, 0, 0),
            ("new_level", "INTEGER", 1, 0, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute("SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 8: Niveaudaten fehlen oder haben ein unerwartetes Schema.")
        references = {(row[3], row[2], row[4]) for row in conn.execute(f'PRAGMA foreign_key_list("{name}")')}
        expected_references = {("profile_id", "users", "id")}
        if name == "vocab_level_events":
            expected_references.add(("attempt_id", "vocab_attempts", "id"))
        if references != expected_references:
            raise SchemaMigrationError("Migration 8: Niveau-Fremdschlüssel fehlen oder sind ungültig.")
    indexes = conn.execute('PRAGMA index_list("vocab_level_events")').fetchall()
    if not any(
        index[2] == 1 and index[4] == 0
        and [row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (index[1],))] == ["attempt_id"]
        for index in indexes
    ):
        raise SchemaMigrationError("Migration 8: Der Niveauindex fehlt oder ist ungültig.")
    index = conn.execute(
        "SELECT type, tbl_name FROM sqlite_master WHERE name = 'idx_vocab_level_history'"
    ).fetchone()
    if index is None or tuple(index) != ("index", "vocab_level_events") or [
        row[2] for row in conn.execute('PRAGMA index_info("idx_vocab_level_history")')
    ] != ["profile_id", "language", "teacher_key", "id"]:
        raise SchemaMigrationError("Migration 8: Der Niveauverlaufindex fehlt oder ist ungültig.")


def _create_vocabulary_corrections(conn):
    conn.execute(
        """CREATE TABLE vocab_corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL REFERENCES users(id),
            attempt_id INTEGER NOT NULL REFERENCES vocab_attempts(id),
            position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 5),
            command_id TEXT NOT NULL,
            encrypted_details TEXT NOT NULL,
            UNIQUE (profile_id, command_id),
            UNIQUE (attempt_id, position)
        )"""
    )


def _verify_vocabulary_corrections(conn):
    name = "vocab_corrections"
    table = conn.execute("SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    columns = [
        (row[1], row[2].upper(), row[3], row[5], row[6])
        for row in conn.execute('PRAGMA table_xinfo("vocab_corrections")')
    ]
    if table is None or table[0] != "table" or columns != [
        ("id", "INTEGER", 0, 1, 0), ("profile_id", "INTEGER", 1, 0, 0),
        ("attempt_id", "INTEGER", 1, 0, 0), ("position", "INTEGER", 1, 0, 0),
        ("command_id", "TEXT", 1, 0, 0), ("encrypted_details", "TEXT", 1, 0, 0),
    ]:
        raise SchemaMigrationError("Migration 9: Korrekturdaten fehlen oder haben ein unerwartetes Schema.")
    references = {
        (row[3], row[2], row[4]) for row in conn.execute('PRAGMA foreign_key_list("vocab_corrections")')
    }
    if references != {("profile_id", "users", "id"), ("attempt_id", "vocab_attempts", "id")}:
        raise SchemaMigrationError("Migration 9: Korrektur-Fremdschlüssel fehlen oder sind ungültig.")
    indexes = conn.execute('PRAGMA index_list("vocab_corrections")').fetchall()
    unique_columns = {
        tuple(row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (index[1],)))
        for index in indexes if index[2] == 1 and index[4] == 0
    }
    if not {("profile_id", "command_id"), ("attempt_id", "position")} <= unique_columns:
        raise SchemaMigrationError("Migration 9: Korrekturindizes fehlen oder sind ungültig.")


def _create_family_messages(conn):
    conn.execute(
        """CREATE TABLE family_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            profile_id INTEGER NOT NULL REFERENCES users(id),
            source_id INTEGER NOT NULL,
            encrypted_content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (type, source_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE family_message_acknowledgements (
            message_id INTEGER NOT NULL REFERENCES family_messages(id),
            account_id INTEGER NOT NULL,
            acknowledged_at TEXT NOT NULL,
            PRIMARY KEY (message_id, account_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE reward_claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            command_id TEXT NOT NULL UNIQUE,
            account_id INTEGER NOT NULL,
            profile_id INTEGER NOT NULL REFERENCES users(id),
            reward_id INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX idx_family_message_ack_account ON family_message_acknowledgements (account_id, message_id)")


def _verify_family_messages(conn):
    expected = {
        "family_messages": [
            ("id", "INTEGER", 0, 1, 0), ("type", "TEXT", 1, 0, 0),
            ("profile_id", "INTEGER", 1, 0, 0), ("source_id", "INTEGER", 1, 0, 0),
            ("encrypted_content", "TEXT", 1, 0, 0), ("created_at", "TEXT", 1, 0, 0),
        ],
        "family_message_acknowledgements": [
            ("message_id", "INTEGER", 1, 1, 0), ("account_id", "INTEGER", 1, 2, 0),
            ("acknowledged_at", "TEXT", 1, 0, 0),
        ],
        "reward_claims": [
            ("id", "INTEGER", 0, 1, 0), ("command_id", "TEXT", 1, 0, 0),
            ("account_id", "INTEGER", 1, 0, 0), ("profile_id", "INTEGER", 1, 0, 0),
            ("reward_id", "INTEGER", 1, 0, 0), ("created_at", "TEXT", 1, 0, 0),
        ],
    }
    for name, columns in expected.items():
        table = conn.execute("SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if table is None or table[0] != "table" or [
            (row[1], row[2].upper(), row[3], row[5], row[6])
            for row in conn.execute(f'PRAGMA table_xinfo("{name}")')
        ] != columns:
            raise SchemaMigrationError("Migration 10: Posteingangsdaten fehlen oder haben ein unerwartetes Schema.")
        expected_references = (
            {("message_id", "family_messages", "id")} if name == "family_message_acknowledgements"
            else {("profile_id", "users", "id")}
        )
        references = {(row[3], row[2], row[4]) for row in conn.execute(f'PRAGMA foreign_key_list("{name}")')}
        if references != expected_references:
            raise SchemaMigrationError("Migration 10: Posteingangs-Fremdschlüssel fehlen oder sind ungültig.")
    for table, expected_columns in [
        ("family_messages", ["type", "source_id"]), ("reward_claims", ["command_id"]),
    ]:
        indexes = conn.execute(f'PRAGMA index_list("{table}")').fetchall()
        if not any(
            index[2] == 1 and index[4] == 0
            and [row[2] for row in conn.execute("SELECT * FROM pragma_index_info(?)", (index[1],))] == expected_columns
            for index in indexes
        ):
            raise SchemaMigrationError("Migration 10: Ein Posteingangsindex fehlt oder ist ungültig.")
    index = conn.execute(
        "SELECT type, tbl_name FROM sqlite_master WHERE name = 'idx_family_message_ack_account'"
    ).fetchone()
    if index is None or tuple(index) != ("index", "family_message_acknowledgements") or [
        row[2] for row in conn.execute('PRAGMA index_info("idx_family_message_ack_account")')
    ] != ["account_id", "message_id"]:
        raise SchemaMigrationError("Migration 10: Der Bestätigungsindex fehlt oder ist ungültig.")


def _create_fixed_report_agent(conn):
    conn.execute(
        "INSERT OR IGNORE INTO ai_agents (id, name, system_prompt) VALUES (?, ?, ?)",
        (FIXED_REPORT_AGENT_ID, FIXED_REPORT_AGENT_NAME, FIXED_REPORT_AGENT_PROMPT),
    )
    fixed_agent = conn.execute(
        "SELECT name FROM ai_agents WHERE id = ?",
        (FIXED_REPORT_AGENT_ID,),
    ).fetchone()
    if fixed_agent is None or fixed_agent["name"] != FIXED_REPORT_AGENT_NAME:
        raise SchemaMigrationError("Migration 11: Der feste Zeugnis-Agent konnte nicht angelegt werden.")


def _verify_fixed_report_agent(conn):
    fixed_agent = conn.execute(
        "SELECT name FROM ai_agents WHERE id = ?",
        (FIXED_REPORT_AGENT_ID,),
    ).fetchone()
    if fixed_agent is None or fixed_agent["name"] != FIXED_REPORT_AGENT_NAME:
        raise SchemaMigrationError("Migration 11: Der feste Zeugnis-Agent fehlt oder ist ungültig.")


_SCHEMA_MIGRATIONS = (
    (1, "notes_user_index", _create_notes_user_index),
    (2, "ai_agents", _create_ai_agents),
    (3, "vocabulary_lessons", _create_vocabulary_tables),
    (4, "vocabulary_settings", _create_vocabulary_settings),
    (5, "vocabulary_training", _create_vocabulary_training),
    (6, "vocabulary_photos", _create_vocabulary_photo_support),
    (7, "vocabulary_weaknesses", _create_vocabulary_weaknesses),
    (8, "vocabulary_levels", _create_vocabulary_levels),
    (9, "vocabulary_corrections", _create_vocabulary_corrections),
    (10, "family_messages", _create_family_messages),
    (11, "fixed_report_agent", _create_fixed_report_agent),
)


def _read_schema_migrations(conn):
    table = conn.execute(
        "SELECT type FROM sqlite_master WHERE name = ? COLLATE NOCASE",
        ("kalendar_schema_migrations",),
    ).fetchone()
    if table is None:
        return []
    if table[0] != "table":
        raise SchemaMigrationError("Die Migrationstabelle hat einen unerwarteten Typ.")
    columns = [
        (row[1], row[2].upper(), row[3], row[5], row[6])
        for row in conn.execute('PRAGMA table_xinfo("kalendar_schema_migrations")')
    ]
    if columns != [("version", "INTEGER", 0, 1, 0), ("name", "TEXT", 1, 0, 0)]:
        raise SchemaMigrationError("Die Migrationstabelle hat ein unerwartetes Schema.")
    applied = [
        tuple(row)
        for row in conn.execute(
            "SELECT version, name FROM kalendar_schema_migrations ORDER BY version"
        )
    ]
    expected = [(version, name) for version, name, _ in _SCHEMA_MIGRATIONS]
    if len(applied) > len(expected) or applied != expected[:len(applied)]:
        raise SchemaMigrationError("Die Datenbank enthält unbekannte oder unvollständige Migrationen.")
    if applied:
        _verify_notes_user_index(conn)
    if len(applied) >= 2:
        _verify_ai_agents(conn)
    if len(applied) >= 3:
        _verify_vocabulary_tables(conn)
    if len(applied) >= 4:
        _verify_vocabulary_settings(conn)
    if len(applied) >= 5:
        _verify_vocabulary_training(conn)
    if len(applied) >= 6:
        _verify_vocabulary_photo_support(conn)
    if len(applied) >= 7:
        _verify_vocabulary_weaknesses(conn)
    if len(applied) >= 8:
        _verify_vocabulary_levels(conn)
    if len(applied) >= 9:
        _verify_vocabulary_corrections(conn)
    if len(applied) >= 10:
        _verify_family_messages(conn)
    if len(applied) >= 11:
        _verify_fixed_report_agent(conn)
    return applied


def _run_schema_migrations(conn):
    started_transaction = not conn.in_transaction
    if started_transaction:
        conn.execute("BEGIN IMMEDIATE")
    try:
        applied = _read_schema_migrations(conn)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS kalendar_schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            )"""
        )
        for version, name, migrate in _SCHEMA_MIGRATIONS[len(applied):]:
            migrate(conn)
            conn.execute(
                "INSERT INTO kalendar_schema_migrations (version, name) VALUES (?, ?)",
                (version, name),
            )
        if started_transaction:
            conn.commit()
    except Exception:
        if started_transaction:
            conn.rollback()
        raise
