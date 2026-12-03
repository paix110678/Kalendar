import logging
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import database


AUTH_DB_FILE = Path(
    os.environ.get(
        "KALENDAR_AUTH_DB_PATH",
        str(Path(database.DB_FILE).resolve().parent / "auth.sqlite3"),
    )
)
TENANT_DB_DIR = Path(
    os.environ.get(
        "KALENDAR_TENANT_DB_DIR",
        str(Path(database.DB_FILE).resolve().parent / "families"),
    )
)
_DB_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}$")
logger = logging.getLogger(__name__)


def get_auth_connection():
    AUTH_DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(AUTH_DB_FILE, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_auth_db():
    conn = get_auth_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS families (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                db_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'adult', 'teen', 'child', 'guest')),
                profile_id INTEGER,
                weather_location_id INTEGER,
                email_verified INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                is_platform_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(family_id) REFERENCES families(id)
            );
            CREATE INDEX IF NOT EXISTS idx_accounts_family ON accounts(family_id);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_family_profile
                ON accounts(family_id, profile_id) WHERE profile_id IS NOT NULL;
            CREATE TABLE IF NOT EXISTS account_hidden_calendar_profiles (
                account_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                PRIMARY KEY(account_id, profile_id),
                FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS account_calendar_visibility_settings (
                account_id INTEGER PRIMARY KEY,
                FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS patchwork_shares (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_family_id TEXT NOT NULL,
                target_account_id INTEGER NOT NULL,
                created_by INTEGER NOT NULL,
                permission TEXT NOT NULL CHECK(permission IN ('read', 'write')),
                accepted INTEGER NOT NULL DEFAULT 0,
                hidden INTEGER NOT NULL DEFAULT 0,
                revoked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(source_family_id) REFERENCES families(id),
                FOREIGN KEY(target_account_id) REFERENCES accounts(id) ON DELETE CASCADE,
                FOREIGN KEY(created_by) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS patchwork_share_profiles (
                share_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                allow_legacy INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(share_id, profile_id),
                FOREIGN KEY(share_id) REFERENCES patchwork_shares(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS patchwork_share_approvals (
                share_id INTEGER NOT NULL,
                account_id INTEGER NOT NULL,
                PRIMARY KEY(share_id, account_id),
                FOREIGN KEY(share_id) REFERENCES patchwork_shares(id) ON DELETE CASCADE,
                FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS patchwork_profile_preferences (
                share_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                visible INTEGER NOT NULL DEFAULT 1,
                color_code TEXT,
                PRIMARY KEY(share_id, profile_id),
                FOREIGN KEY(share_id, profile_id)
                    REFERENCES patchwork_share_profiles(share_id, profile_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS patchwork_profile_requests (
                share_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'denied')),
                approved_by INTEGER,
                owner_account_id INTEGER,
                PRIMARY KEY(share_id, profile_id),
                FOREIGN KEY(share_id) REFERENCES patchwork_shares(id) ON DELETE CASCADE,
                FOREIGN KEY(approved_by) REFERENCES accounts(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS patchwork_invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_family_id TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE,
                created_by INTEGER NOT NULL,
                permission TEXT NOT NULL CHECK(permission IN ('read', 'write')),
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                activated INTEGER NOT NULL DEFAULT 0,
                share_id INTEGER,
                FOREIGN KEY(source_family_id) REFERENCES families(id),
                FOREIGN KEY(created_by) REFERENCES accounts(id) ON DELETE CASCADE,
                FOREIGN KEY(share_id) REFERENCES patchwork_shares(id) ON DELETE SET NULL
            );
            CREATE TABLE IF NOT EXISTS patchwork_invitation_profiles (
                invitation_id INTEGER NOT NULL,
                profile_id INTEGER NOT NULL,
                allow_legacy INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(invitation_id, profile_id),
                FOREIGN KEY(invitation_id) REFERENCES patchwork_invitations(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL,
                csrf_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_account ON sessions(account_id);
            CREATE TABLE IF NOT EXISTS email_tokens (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL,
                purpose TEXT NOT NULL CHECK(purpose IN ('verify', 'reset')),
                expires_at TEXT NOT NULL,
                consumed_at TEXT,
                FOREIGN KEY(account_id) REFERENCES accounts(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_email_tokens_account
                ON email_tokens(account_id, purpose);
            CREATE TABLE IF NOT EXISTS invitations (
                    invitation_id TEXT NOT NULL,
                token_hash TEXT PRIMARY KEY,
                family_id TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE,
                role TEXT NOT NULL CHECK(role IN ('admin', 'adult', 'teen', 'child', 'guest')),
                profile_id INTEGER,
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                consumed_at TEXT,
                revoked_at TEXT,
                FOREIGN KEY(family_id) REFERENCES families(id),
                FOREIGN KEY(created_by) REFERENCES accounts(id)
            );
            CREATE TABLE IF NOT EXISTS auth_rate_limits (
                key_hash TEXT PRIMARY KEY,
                window_started INTEGER NOT NULL,
                attempts INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS password_reset_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id TEXT,
                account_id INTEGER,
                email TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_password_reset_logs_created
                ON password_reset_logs(created_at);
            CREATE INDEX IF NOT EXISTS idx_password_reset_logs_family
                ON password_reset_logs(family_id, created_at);
            CREATE TABLE IF NOT EXISTS error_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                diagnostics TEXT NOT NULL,
                screenshot BLOB,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                source_db_key TEXT,
                source_report_id INTEGER
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_error_reports_legacy_source
                ON error_reports(source_db_key, source_report_id)
                WHERE source_db_key IS NOT NULL AND source_report_id IS NOT NULL;
            """
        )
        _migrate_invitation_history(conn)
        _migrate_platform_admin(conn)
        _migrate_account_weather_location(conn)
        _migrate_patchwork_visibility(conn)
        _migrate_patchwork_invitation_activation(conn)
        _migrate_individual_patchwork(conn)
        _migrate_mutual_patchwork_names(conn)
        _migrate_all_patchwork_names(conn)
        _migrate_patchwork_legacy_profile_consent(conn)
        _migrate_reverse_patchwork_shares(conn)
        conn.commit()
        _migrate_existing_calendar(conn)
        _migrate_legacy_error_reports(conn)
    finally:
        conn.close()


def _migrate_invitation_history(conn):
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(invitations)").fetchall()
    }
    if "invitation_id" not in columns:
        conn.execute("ALTER TABLE invitations ADD COLUMN invitation_id TEXT")
    if "created_at" not in columns:
        conn.execute("ALTER TABLE invitations ADD COLUMN created_at TEXT")
    if "revoked_at" not in columns:
        conn.execute("ALTER TABLE invitations ADD COLUMN revoked_at TEXT")

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_invitations_id ON invitations(invitation_id)"
    )
    rows = conn.execute(
        """
        SELECT rowid, invitation_id, created_at, expires_at
        FROM invitations
        WHERE invitation_id IS NULL OR created_at IS NULL
        """
    ).fetchall()
    for row in rows:
        expires_at = datetime.fromisoformat(row["expires_at"])
        conn.execute(
            """
            UPDATE invitations
            SET invitation_id = COALESCE(invitation_id, ?),
                created_at = COALESCE(created_at, ?)
            WHERE rowid = ?
            """,
            (
                uuid.uuid4().hex,
                (expires_at - timedelta(days=7)).isoformat(),
                row["rowid"],
            ),
        )


def _migrate_platform_admin(conn):
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()
    }
    if "is_platform_admin" not in columns:
        conn.execute(
            "ALTER TABLE accounts ADD COLUMN is_platform_admin INTEGER NOT NULL DEFAULT 0"
        )


def _migrate_account_weather_location(conn):
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()
    }
    if "weather_location_id" not in columns:
        conn.execute("ALTER TABLE accounts ADD COLUMN weather_location_id INTEGER")


def _migrate_patchwork_visibility(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(patchwork_shares)")}
    if "hidden" not in columns:
        conn.execute("ALTER TABLE patchwork_shares ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")


def _migrate_patchwork_invitation_activation(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(patchwork_invitations)")}
    if "activated" not in columns:
        conn.execute("ALTER TABLE patchwork_invitations ADD COLUMN activated INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE patchwork_invitations SET activated = 1 WHERE share_id IS NOT NULL")


def _migrate_individual_patchwork(conn):
    for table in ("patchwork_shares", "patchwork_invitations"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "individual" not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN individual INTEGER NOT NULL DEFAULT 0")


def _migrate_mutual_patchwork_names(conn):
    for table in ("patchwork_shares", "patchwork_invitations"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "mutual_names" not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN mutual_names INTEGER NOT NULL DEFAULT 0")


def _migrate_all_patchwork_names(conn):
    for table in ("patchwork_shares", "patchwork_invitations"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "all_member_names" not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN all_member_names INTEGER NOT NULL DEFAULT 0")


def _migrate_patchwork_legacy_profile_consent(conn):
    for table in ("patchwork_share_profiles", "patchwork_invitation_profiles"):
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if "allow_legacy" not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN allow_legacy INTEGER NOT NULL DEFAULT 0")


def _migrate_reverse_patchwork_shares(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(patchwork_shares)")}
    if "reverse_of_share_id" not in columns:
        conn.execute("ALTER TABLE patchwork_shares ADD COLUMN reverse_of_share_id INTEGER REFERENCES patchwork_shares(id) ON DELETE CASCADE")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS revoke_reverse_patchwork_share
        AFTER UPDATE OF revoked ON patchwork_shares
        WHEN NEW.revoked = 1 AND OLD.revoked = 0
        BEGIN
            UPDATE patchwork_shares SET revoked = 1
            WHERE reverse_of_share_id = NEW.id AND revoked = 0;
        END
    """)


def _migrate_existing_calendar(auth_conn):
    if auth_conn.execute(
        "SELECT 1 FROM families WHERE db_key = 'default'"
    ).fetchone():
        return

    calendar_conn = database.get_db_connection(database.DB_FILE)
    try:
        has_existing_data = any(
            calendar_conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
            for table in ("users", "time_blocks", "tasks", "rewards")
        )
    finally:
        calendar_conn.close()

    if has_existing_data:
        auth_conn.execute(
            "INSERT INTO families (id, name, db_key, created_at) VALUES (?, ?, 'default', ?)",
            (uuid.uuid4().hex, "Familienkalender", _now()),
        )
        auth_conn.commit()


def _migrate_legacy_error_reports(auth_conn):
    family_db_keys = [
        row["db_key"]
        for row in auth_conn.execute(
            "SELECT db_key FROM families ORDER BY created_at"
        ).fetchall()
    ]
    family_db_keys = list(dict.fromkeys(["default", *family_db_keys]))

    for db_key in family_db_keys:
        if db_key != "default" and not _DB_KEY_PATTERN.fullmatch(db_key):
            logger.warning(
                "Fehlerberichte für ungültigen Familiendatenbankschlüssel %r "
                "konnten nicht migriert werden.",
                db_key,
            )
            continue
        calendar_path = get_family_db_path(db_key)
        if not calendar_path.is_file():
            continue

        auth_conn.execute(
            "ATTACH DATABASE ? AS legacy_calendar", (str(calendar_path),)
        )
        try:
            table_exists = auth_conn.execute(
                """
                SELECT 1
                FROM legacy_calendar.sqlite_master
                WHERE type = 'table' AND name = 'error_reports'
                """
            ).fetchone()
            if table_exists is None:
                continue

            auth_conn.execute("BEGIN IMMEDIATE")
            auth_conn.execute(
                """
                INSERT OR IGNORE INTO error_reports (
                    description, diagnostics, screenshot, created_at,
                    source_db_key, source_report_id
                )
                SELECT description, diagnostics, screenshot, created_at, ?, id
                FROM legacy_calendar.error_reports
                """,
                (db_key,),
            )
            auth_conn.execute("DROP TABLE legacy_calendar.error_reports")
            auth_conn.commit()
        except sqlite3.Error:
            auth_conn.rollback()
            raise
        finally:
            auth_conn.execute("DETACH DATABASE legacy_calendar")


def get_family_db_path(db_key: str) -> Path:
    if db_key == "default":
        return Path(database.DB_FILE).resolve()
    if not _DB_KEY_PATTERN.fullmatch(db_key):
        raise ValueError("Invalid family database key")
    return TENANT_DB_DIR.resolve() / f"{db_key}.sqlite3"


def get_family(family_id: str):
    conn = get_auth_connection()
    try:
        return conn.execute(
            "SELECT id, name, db_key FROM families WHERE id = ?",
            (family_id,),
        ).fetchone()
    finally:
        conn.close()


def list_family_db_paths() -> list[Path]:
    conn = get_auth_connection()
    try:
        rows = conn.execute("SELECT db_key FROM families ORDER BY created_at").fetchall()
        return [get_family_db_path(row["db_key"]) for row in rows]
    finally:
        conn.close()


def clear_password_reset_logs() -> int:
    conn = get_auth_connection()
    try:
        cursor = conn.execute("DELETE FROM password_reset_logs")
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def _now():
    return datetime.now(timezone.utc).isoformat()
