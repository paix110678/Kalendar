import hashlib
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from cryptography.fernet import InvalidToken
from fastapi import HTTPException

import database
from routers.notes import cipher_suite


logger = logging.getLogger(__name__)
FAMILY_LIMIT = 100 * 1024 * 1024
GLOBAL_LIMIT = 1024 * 1024 * 1024
TOKEN_LIFETIME = timedelta(minutes=5)
PHOTO_LIFETIME = timedelta(hours=24)
FILE_ID = re.compile(r"^[0-9a-f]{32}$")


def _directory() -> Path:
    value = os.environ.get("KALENDAR_VOCAB_PHOTO_DIR")
    return Path(value) if value else Path(database.DB_FILE).resolve().parent / "vocabulary-photos"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _connect():
    directory = _directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or (os.name == "posix" and directory.stat().st_mode & 0o077):
        raise HTTPException(status_code=503, detail="Das Fotoverzeichnis ist nicht sicher geschützt.")
    conn = sqlite3.connect(directory / "registry.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """CREATE TABLE IF NOT EXISTS photos (
            file_id TEXT PRIMARY KEY, family_id TEXT NOT NULL, profile_id INTEGER NOT NULL,
            photo_key TEXT NOT NULL, db_path TEXT NOT NULL, content_type TEXT NOT NULL,
            stored_size INTEGER NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('active', 'retired'))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_active_photo_key ON photos(photo_key) WHERE state = 'active';
        CREATE TABLE IF NOT EXISTS tokens (
            token_hash TEXT PRIMARY KEY, file_id TEXT NOT NULL, account_id INTEGER NOT NULL,
            family_id TEXT NOT NULL, expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS clock (id INTEGER PRIMARY KEY CHECK(id = 1), last_seen TEXT NOT NULL);"""
    )
    return conn


def _checked_time(conn, schema: str = "main") -> datetime:
    now = _now()
    if now.tzinfo is None or now.year < 2020:
        raise HTTPException(status_code=503, detail="Die Serverzeit ist ungültig. Fotos sind vorübergehend nicht verfügbar.")
    row = conn.execute(f"SELECT last_seen FROM {schema}.clock WHERE id = 1").fetchone()
    if row and now < datetime.fromisoformat(row["last_seen"]):
        raise HTTPException(status_code=503, detail="Die Serverzeit wurde zurückgestellt. Fotos sind vorübergehend nicht verfügbar.")
    conn.execute(
        f"INSERT INTO {schema}.clock (id, last_seen) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen",
        (now.isoformat(),),
    )
    return now


def _path(file_id: str) -> Path:
    if not FILE_ID.fullmatch(file_id):
        raise ValueError("Ungültige Fotokennung.")
    return _directory() / f"{file_id}.enc"


def _unlink(file_id: str):
    _path(file_id).unlink(missing_ok=True)


def _remove_expired(conn, now: datetime, schema: str = "main"):
    rows = conn.execute(
        f"SELECT file_id FROM {schema}.photos WHERE state = 'retired' OR expires_at <= ?", (now.isoformat(),)
    ).fetchall()
    for row in rows:
        _unlink(row["file_id"])
        conn.execute(f"DELETE FROM {schema}.tokens WHERE file_id = ?", (row["file_id"],))
        conn.execute(f"DELETE FROM {schema}.photos WHERE file_id = ?", (row["file_id"],))
    conn.execute(f"DELETE FROM {schema}.tokens WHERE expires_at <= ?", (now.isoformat(),))


def _remove_orphans(conn, schema: str = "main"):
    known = {row[0] for row in conn.execute(f"SELECT file_id FROM {schema}.photos")}
    for path in _directory().glob("*.enc"):
        if FILE_ID.fullmatch(path.stem) and path.stem not in known:
            path.unlink(missing_ok=True)


def _write_encrypted(file_id: str, encrypted: bytes):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(_path(file_id), flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(encrypted)
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix":
            directory_fd = os.open(_directory(), os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except Exception:
        _unlink(file_id)
        raise


def save_photo(conn, family_id: str, profile_id: int, db_path: Path, content: bytes,
               uploaded_at: datetime, save_review) -> datetime:
    encrypted = cipher_suite.encrypt(content)
    storage_size = ((len(encrypted) + 4095) // 4096) * 4096
    content_type = "image/png" if content.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg"
    registry = _connect()
    registry.close()
    file_id = uuid4().hex
    wrote = False
    attached = False
    savepoint = False
    try:
        registry_path = _directory() / "registry.sqlite3"
        if db_path.stat().st_dev != registry_path.stat().st_dev:
            raise HTTPException(status_code=503, detail="Die Fotospeicherung benötigt dasselbe Dateisystem wie die Familiendatenbank.")
        conn.execute("ATTACH DATABASE ? AS photo_store", (str(registry_path),))
        attached = True
        for schema in ("main", "photo_store"):
            if (conn.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0].lower() != "delete"
                    or conn.execute(f"PRAGMA {schema}.synchronous").fetchone()[0] < 2):
                raise HTTPException(status_code=503, detail="Die Fotospeicherung ist nicht sicher konfiguriert.")
        conn.execute("BEGIN IMMEDIATE")
        now = _checked_time(conn, "photo_store")
        conn.execute("SAVEPOINT photo_work")
        savepoint = True
        if uploaded_at.tzinfo is None or uploaded_at > now or uploaded_at + PHOTO_LIFETIME <= now:
            raise HTTPException(status_code=503, detail="Die Serverzeit ist ungültig. Das Foto wurde nicht gespeichert.")
        _remove_expired(conn, now, "photo_store")
        _remove_orphans(conn, "photo_store")
        photo_key = save_review(conn)
        total, family_total = conn.execute(
            """SELECT COALESCE(SUM(stored_size), 0),
                      COALESCE(SUM(CASE WHEN family_id = ? THEN stored_size ELSE 0 END), 0)
               FROM photo_store.photos""", (family_id,),
        ).fetchone()
        if total + storage_size > GLOBAL_LIMIT or family_total + storage_size > FAMILY_LIMIT:
            raise HTTPException(status_code=507, detail="Für weitere Lösungsfotos ist nicht genug Speicherplatz frei.")
        _write_encrypted(file_id, encrypted)
        wrote = True
        conn.execute("UPDATE photo_store.photos SET state = 'retired' WHERE photo_key = ? AND state = 'active'", (photo_key,))
        conn.execute(
            """INSERT INTO photo_store.photos (file_id, family_id, profile_id, photo_key, db_path, content_type,
                                  stored_size, created_at, expires_at, state)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
            (file_id, family_id, profile_id, photo_key, str(db_path.resolve()), content_type,
             storage_size, uploaded_at.isoformat(), (uploaded_at + PHOTO_LIFETIME).isoformat()),
        )
        conn.commit()
        return uploaded_at + PHOTO_LIFETIME
    except Exception:
        if savepoint and conn.in_transaction:
            conn.execute("ROLLBACK TO photo_work")
            conn.execute("RELEASE photo_work")
            conn.commit()
        else:
            conn.rollback()
        if wrote:
            _unlink(file_id)
        raise
    finally:
        if attached:
            try:
                conn.execute("DETACH DATABASE photo_store")
            except sqlite3.Error:
                logger.exception("Die Foto-Datenbank konnte nicht gelöst werden.")


def issue_token(family_id: str, account_id: int, profile_id: int, photo_key: str) -> str:
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = _checked_time(conn)
        row = conn.execute(
            """SELECT * FROM photos WHERE photo_key = ? AND family_id = ? AND profile_id = ?
               AND state = 'active' AND expires_at > ?""",
            (photo_key, family_id, profile_id, now.isoformat()),
        ).fetchone()
        if row is None:
            conn.commit()
            raise HTTPException(status_code=404, detail="Das Foto ist nicht mehr verfügbar.")
        token = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM tokens WHERE file_id = ? AND account_id = ?", (row["file_id"], account_id))
        conn.execute(
            "INSERT INTO tokens VALUES (?, ?, ?, ?, ?)",
            (hashlib.sha256(token.encode("ascii")).hexdigest(), row["file_id"], account_id, family_id,
             min(now + TOKEN_LIFETIME, datetime.fromisoformat(row["expires_at"])).isoformat()),
        )
        conn.commit()
        return token
    finally:
        conn.close()


def consume_photo(family_id: str, account_id: int, profile_id: int, photo_key: str, token: str) -> tuple[bytes, str]:
    if len(token) > 128 or not token.isascii():
        raise HTTPException(status_code=403, detail="Der Fotozugang ist ungültig.")
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        now = _checked_time(conn)
        row = conn.execute(
            """SELECT p.* FROM photos p JOIN tokens t ON t.file_id = p.file_id
               WHERE t.token_hash = ? AND t.account_id = ? AND t.family_id = ?
               AND t.expires_at > ? AND p.family_id = ? AND p.profile_id = ?
               AND p.photo_key = ? AND p.state = 'active' AND p.expires_at > ?""",
            (digest, account_id, family_id, now.isoformat(), family_id, profile_id, photo_key, now.isoformat()),
        ).fetchone()
        if row is None:
            conn.commit()
            raise HTTPException(status_code=403, detail="Der Fotozugang ist ungültig oder abgelaufen.")
        conn.execute("DELETE FROM tokens WHERE token_hash = ?", (digest,))
        conn.commit()
        try:
            flags = os.O_RDONLY
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            with os.fdopen(os.open(_path(row["file_id"]), flags), "rb") as stream:
                data = stream.read(row["stored_size"] + 1)
            if len(data) > row["stored_size"]:
                raise ValueError("Invalid encrypted photo size")
            content = cipher_suite.decrypt(data)
        except (OSError, InvalidToken, ValueError):
            logger.error("Ein gespeichertes Lösungsfoto konnte nicht gelesen werden.")
            raise HTTPException(status_code=503, detail="Das Foto konnte nicht gelesen werden.") from None
        after = _now()
        if after < now:
            raise HTTPException(status_code=503, detail="Die Serverzeit wurde zurückgestellt. Fotos sind vorübergehend nicht verfügbar.")
        if after >= datetime.fromisoformat(row["expires_at"]):
            raise HTTPException(status_code=404, detail="Das Foto ist nicht mehr verfügbar.")
        return content, row["content_type"]
    finally:
        conn.close()


def cleanup():
    conn = _connect()
    savepoint = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        observed = _now()
        last = conn.execute("SELECT last_seen FROM clock WHERE id = 1").fetchone()
        if observed.tzinfo is None or observed.year < 2020 or (
            last and observed < datetime.fromisoformat(last["last_seen"])
        ):
            for row in conn.execute("SELECT file_id FROM photos").fetchall():
                _unlink(row["file_id"])
            conn.execute("DELETE FROM tokens")
            conn.execute("DELETE FROM photos")
            _remove_orphans(conn)
            if observed.tzinfo is not None and observed.year >= 2020:
                conn.execute("UPDATE clock SET last_seen = ? WHERE id = 1", (observed.isoformat(),))
            conn.commit()
            logger.warning("Lösungsfotos wegen ungültiger oder zurückgestellter Serverzeit gelöscht.")
            return
        now = _checked_time(conn)
        conn.execute("SAVEPOINT photo_cleanup")
        savepoint = True
        _remove_expired(conn, now)
        rows = conn.execute("SELECT file_id, db_path, photo_key FROM photos WHERE state = 'active'").fetchall()
        for row in rows:
            try:
                file_exists = stat.S_ISREG(_path(row["file_id"]).lstat().st_mode)
            except FileNotFoundError:
                file_exists = False
            except OSError:
                logger.warning("Ein Lösungsfoto konnte beim Abgleich vorübergehend nicht geprüft werden.")
                continue
            if not file_exists:
                _unlink(row["file_id"])
                conn.execute("DELETE FROM tokens WHERE file_id = ?", (row["file_id"],))
                conn.execute("DELETE FROM photos WHERE file_id = ?", (row["file_id"],))
                continue
            db_path = Path(row["db_path"])
            try:
                exists = False
                try:
                    db_path.stat()
                except FileNotFoundError:
                    pass
                else:
                    family = sqlite3.connect(db_path, timeout=1)
                    try:
                        exists = family.execute(
                            "SELECT 1 FROM vocab_photo_keys WHERE photo_key = ?", (row["photo_key"],)
                        ).fetchone() is not None
                    finally:
                        family.close()
            except (sqlite3.Error, OSError):
                logger.warning("Fotodaten konnten beim Abgleich vorübergehend nicht geprüft werden.")
                continue
            if not exists:
                _unlink(row["file_id"])
                conn.execute("DELETE FROM tokens WHERE file_id = ?", (row["file_id"],))
                conn.execute("DELETE FROM photos WHERE file_id = ?", (row["file_id"],))
        _remove_orphans(conn)
        conn.commit()
    except Exception:
        if savepoint and conn.in_transaction:
            conn.execute("ROLLBACK TO photo_cleanup")
            conn.execute("RELEASE photo_cleanup")
            conn.commit()
        else:
            conn.rollback()
        raise
    finally:
        conn.close()
