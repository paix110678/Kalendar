from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
import pytest

import backup_service
import database
import vocabulary_photos as photos


@pytest.fixture
def photo_store(tmp_path, monkeypatch):
    monkeypatch.setenv("KALENDAR_VOCAB_PHOTO_DIR", str(tmp_path / "photos"))
    now = [datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(photos, "_now", lambda: now[0])

    def family(name):
        path = tmp_path / f"{name}.db"
        database.init_db(path)
        conn = database.get_db_connection(path)
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Kind', 'child_10')")
        conn.execute(
            """INSERT INTO vocab_tests (id, profile_id, language, encrypted_snapshot, created_at)
               VALUES (1, 10, 'Englisch', 'encrypted', ?)""", (now[0].isoformat(),)
        )
        for attempt in (1, 2):
            conn.execute(
                """INSERT INTO vocab_attempts (id, test_id, profile_id, language, state, version, started_at)
                   VALUES (?, 1, 10, 'Englisch', 'completed', 1, ?)""", (attempt, now[0].isoformat())
            )
        conn.commit()
        conn.close()
        return path

    def save(path, family_id, attempt, content=b"private-photo"):
        conn = database.get_db_connection(path)
        try:
            def save_review(transaction):
                key = uuid4().hex
                transaction.execute("INSERT INTO vocab_photo_keys VALUES (?, 10, ?)", (attempt, key))
                return key

            expiry = photos.save_photo(conn, family_id, 10, path, content, now[0], save_review)
            key = conn.execute("SELECT photo_key FROM vocab_photo_keys WHERE attempt_id = ?", (attempt,)).fetchone()[0]
            return key, expiry
        finally:
            conn.close()

    return now, family, save, tmp_path / "photos"


def test_photo_migration_rejects_missing_unique_key(photo_store):
    _, family, _, _ = photo_store
    path = family("family")
    conn = database.get_db_connection(path)
    conn.execute("DROP TABLE vocab_photo_keys")
    conn.execute(
        """CREATE TABLE vocab_photo_keys (
            attempt_id INTEGER PRIMARY KEY REFERENCES vocab_attempts(id),
            profile_id INTEGER NOT NULL REFERENCES users(id),
            photo_key TEXT NOT NULL
        )"""
    )
    conn.commit()
    conn.close()
    with pytest.raises(database.SchemaMigrationError, match="Fotoindex"):
        database.init_db(path)


def test_expiration_token_binding_and_encrypted_storage(photo_store):
    now, family, save, directory = photo_store
    path = family("family")
    key, expiry = save(path, "family", 1)
    encrypted = next(directory.glob("*.enc"))
    assert b"private-photo" not in encrypted.read_bytes()
    now[0] += timedelta(hours=23, minutes=59)
    token = photos.issue_token("family", 1, 10, key)
    with pytest.raises(HTTPException) as error:
        photos.consume_photo("family", 2, 10, key, token)
    assert error.value.status_code == 403
    assert photos.consume_photo("family", 1, 10, key, token)[0] == b"private-photo"
    with pytest.raises(HTTPException):
        photos.consume_photo("family", 1, 10, key, token)
    now[0] = expiry
    with pytest.raises(HTTPException) as error:
        photos.issue_token("family", 1, 10, key)
    assert error.value.status_code == 404
    photos.cleanup()
    assert not encrypted.exists()


def test_deletion_restore_and_orphan_cleanup(photo_store, monkeypatch):
    now, family, save, directory = photo_store
    path = family("family")
    key, _ = save(path, "family", 1)
    conn = database.get_db_connection(path)
    payload = backup_service._serialize_connection(conn, now[0].isoformat())
    conn.close()
    assert "private-photo" not in str(payload)
    monkeypatch.setattr(backup_service, "_family_profile_links", lambda _: None)
    with database.use_database_file(path):
        backup_service.restore_uploaded_backup(payload)
    conn = database.get_db_connection(path)
    assert conn.execute("SELECT COUNT(*) FROM vocab_photo_keys").fetchone()[0] == 0
    conn.close()
    orphan = directory / f"{uuid4().hex}.enc"
    orphan.write_bytes(b"orphan")
    photos.cleanup()
    assert not list(directory.glob("*.enc"))
    with pytest.raises(HTTPException):
        photos.issue_token("family", 1, 10, key)
    save(path, "family", 2)
    conn = database.get_db_connection(path)
    database.delete_user_profile_data(conn, 10)
    conn.commit()
    conn.close()
    photos.cleanup()
    assert not list(directory.glob("*.enc"))


@pytest.mark.parametrize("quota", ["family", "global"])
def test_parallel_uploads_cannot_exceed_quotas(photo_store, monkeypatch, quota):
    _, family, save, directory = photo_store
    one = family("one")
    two = one if quota == "family" else family("two")
    monkeypatch.setattr(photos, "FAMILY_LIMIT", 4096 if quota == "family" else 8192)
    monkeypatch.setattr(photos, "GLOBAL_LIMIT", 4096 if quota == "global" else 8192)
    barrier = Barrier(2)

    def write(path, name, attempt):
        barrier.wait(timeout=5)
        try:
            save(path, name, attempt)
            return 201
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(write, one, "family-one", 1)
        second = pool.submit(write, two, "family-one" if quota == "family" else "family-two", 2)
        assert sorted([first.result(), second.result()]) == [201, 507]
    assert len(list(directory.glob("*.enc"))) == 1


def test_backward_clock_denies_access_and_purges_photos(photo_store):
    now, family, save, directory = photo_store
    path = family("family")
    key, _ = save(path, "family", 1)
    now[0] -= timedelta(seconds=1)
    with pytest.raises(HTTPException) as error:
        photos.issue_token("family", 1, 10, key)
    assert error.value.status_code == 503
    photos.cleanup()
    assert not list(directory.glob("*.enc"))


def test_time_observed_by_failed_access_prevents_later_clock_rollback(photo_store):
    now, family, save, directory = photo_store
    path = family("family")
    key, _ = save(path, "family", 1)
    original = now[0]
    now[0] += timedelta(days=2)
    with pytest.raises(HTTPException) as expired:
        photos.issue_token("family", 1, 10, key)
    assert expired.value.status_code == 404
    now[0] = original + timedelta(hours=1)
    with pytest.raises(HTTPException) as rollback:
        photos.issue_token("family", 1, 10, key)
    assert rollback.value.status_code == 503
    photos.cleanup()
    assert not list(directory.glob("*.enc"))


def test_expired_tokens_and_missing_files_are_reconciled(photo_store):
    now, family, save, directory = photo_store
    path = family("family")
    key, _ = save(path, "family", 1)
    token = photos.issue_token("family", 1, 10, key)
    now[0] += timedelta(minutes=5)
    with pytest.raises(HTTPException):
        photos.consume_photo("family", 1, 10, key, token)
    next(directory.glob("*.enc")).unlink()
    photos.cleanup()
    with pytest.raises(HTTPException) as error:
        photos.issue_token("family", 1, 10, key)
    assert error.value.status_code == 404


def test_write_failure_rolls_back_review_and_removes_partial_file(photo_store, monkeypatch):
    _, family, save, directory = photo_store
    path = family("family")
    monkeypatch.setattr(photos.os, "fsync", lambda _: (_ for _ in ()).throw(OSError("disk error")))
    with pytest.raises(OSError):
        save(path, "family", 1)
    conn = database.get_db_connection(path)
    assert conn.execute("SELECT COUNT(*) FROM vocab_photo_keys").fetchone()[0] == 0
    conn.close()
    assert not list(directory.glob("*.enc"))


def test_incompatible_journal_mode_rejects_storage_without_partial_review(photo_store):
    _, family, save, directory = photo_store
    path = family("family")
    conn = database.get_db_connection(path)
    assert conn.execute("PRAGMA journal_mode = WAL").fetchone()[0].lower() == "wal"
    conn.close()
    with pytest.raises(HTTPException) as error:
        save(path, "family", 1)
    assert error.value.status_code == 503
    conn = database.get_db_connection(path)
    assert conn.execute("SELECT COUNT(*) FROM vocab_photo_keys").fetchone()[0] == 0
    conn.close()
    assert not list(directory.glob("*.enc"))
