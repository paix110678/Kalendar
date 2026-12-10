from concurrent.futures import ThreadPoolExecutor
import asyncio
from datetime import date, datetime, timedelta, timezone
import io
import json
from threading import Barrier
from uuid import uuid4
import zipfile

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from starlette.requests import Request

import backup_service
import database
import main
import vocabulary
import homework
import vocabulary_import
import vocabulary_evaluation
import vocabulary_photos
import family_messages
from routers import vocabulary as vocabulary_router
from routers import homework as homework_router
from security import AccountContext


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("KALENDAR_VOCAB_PHOTO_DIR", str(tmp_path / "photos"))
    family = tmp_path / "family.db"
    other = tmp_path / "other.db"
    for db in (family, other):
        database.init_db(db)
        conn = database.get_db_connection(db)
        conn.executemany(
            "INSERT INTO users (id, name, role) VALUES (?, ?, 'child_10')",
            [(10, "Kind"), (11, "Geschwister")],
        )
        conn.commit()
        conn.close()
    actor = [AccountContext(1, "family", "test@example.invalid", "Test", "admin", None, False, family)]
    monkeypatch.setattr(main, "load_session", lambda token: (actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 8))
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    return client, actor, family, other


def account(role, db, profile_id=None):
    return AccountContext(1, "family", "test@example.invalid", "Test", role, profile_id, False, db)


def _docx_with_text(text: str) -> bytes:
    document = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>'
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("word/document.xml", document)
    return output.getvalue()


def _pdf_with_text(text: str, pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=100, height=100)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 10 50 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = content
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_document_import_extracts_text_formats_and_rejects_empty_or_invalid_documents():
    assert vocabulary_import.extract_document_text(".txt", b"cat - Katze\r\ndog - Hund") == "cat - Katze\r\ndog - Hund"
    assert vocabulary_import.extract_document_text(".docx", _docx_with_text("cat - Katze")) == "cat - Katze"
    assert vocabulary_import.extract_document_text(".pdf", _pdf_with_text("cat - Katze")) == "cat - Katze"

    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    pdf = io.BytesIO()
    writer.write(pdf)
    with pytest.raises(HTTPException) as empty_pdf:
        vocabulary_import.extract_document_text(".pdf", pdf.getvalue())
    assert empty_pdf.value.status_code == 422
    with pytest.raises(HTTPException) as invalid_docx:
        vocabulary_import.extract_document_text(".docx", b"not a docx")
    assert invalid_docx.value.status_code == 422
    with pytest.raises(HTTPException) as invalid_text:
        vocabulary_import.extract_document_text(".txt", b"bad \xff text")
    assert invalid_text.value.status_code == 422
    with pytest.raises(HTTPException) as too_many_pages:
        vocabulary_import.extract_document_text(".pdf", _pdf_with_text("cat", pages=31))
    assert too_many_pages.value.status_code == 422
    with pytest.raises(HTTPException) as text_too_long:
        vocabulary_import.extract_document_text(".txt", b"a" * 30_001)
    assert text_too_long.value.status_code == 413


def test_document_import_is_scoped_and_keeps_collection_metadata_encrypted(api, monkeypatch):
    client, actor, family, other = api
    profile = "/api/vocabulary/profiles/10"
    lesson = client.post(
        f"{profile}/lessons",
        json={"language": "Englisch", "class_name": "6b", "title": "Tiere"},
    )
    assert lesson.status_code == 201
    assert lesson.json()["class_name"] == "6b"
    assert lesson.json()["created_at"]
    conn = database.get_db_connection(family)
    encrypted_title = conn.execute("SELECT encrypted_title FROM vocab_lessons").fetchone()[0]
    assert vocabulary_router._lesson_data(encrypted_title) == {"title": "Tiere", "class_name": "6b"}
    assert encrypted_title != json.dumps({"title": "Tiere", "class_name": "6b"})
    conn.close()

    prompts = []
    async def fake_ollama(prompt, *, json_schema):
        prompts.append(prompt)
        yield json.dumps({"items": [{
            "foreign": "cat", "translation": "Katze", "example": None,
        }]})
    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    endpoint = f"{profile}/lessons/{lesson.json()['id']}/imports/document-preview"
    response = client.post(endpoint, files={"file": ("vocab.txt", b"cat - Katze", "text/plain")})
    assert response.status_code == 200 and "cat - Katze" in prompts[0]
    assert "result" in response.text and "cat" in response.text

    actor[0] = account("adult", other)
    denied = client.post(endpoint, files={"file": ("vocab.txt", b"cat - Katze", "text/plain")})
    assert denied.status_code == 404


def test_family_inbox_events_isolation_acknowledgements_and_backup(api):
    client, actor, family, other = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    assert client.post(f"{path}/reveal", json={"version": 1}).status_code == 200
    completion = {
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "falsch" if p == 1 else "korrekt"} for p in range(1, 6)],
    }
    assert client.post(f"{path}/complete", json=completion).status_code == 200
    assert client.post(f"{path}/complete", json=completion).status_code == 200
    correction = {"version": 3, "command_id": str(uuid4()), "position": 1}
    assert client.post(f"{path}/corrections", json=correction).status_code == 200
    assert client.post(f"{path}/corrections", json=correction).status_code == 200
    first = client.get("/api/messages?limit=1")
    assert first.headers["cache-control"] == "no-store"
    assert first.json()["open_count"] == 2
    item = first.json()["items"][0]
    assert item["title"] == "Vokabelantwort korrigiert"
    assert item["profile_name"] == "Kind" and "Falsch" in item["body"]
    second = client.get("/api/messages", params={"limit": 1, "cursor": first.json()["next_cursor"]}).json()
    assert second["next_cursor"] is None and second["items"][0]["title"] == "Vokabelübung abgeschlossen"
    assert client.post(f"/api/messages/{item['id']}/acknowledge").status_code == 204
    assert client.post(f"/api/messages/{item['id']}/acknowledge").status_code == 204
    assert client.get("/api/messages").json()["open_count"] == 1
    assert client.get("/api/messages?status=acknowledged").json()["items"][0]["id"] == item["id"]
    actor[0] = AccountContext(2, "family", "other@example.invalid", "Andere", "adult", None, False, family)
    assert client.get("/api/messages").json()["open_count"] == 2
    for role in ("child", "teen", "guest"):
        actor[0] = account(role, family, 10)
        assert client.get("/api/messages").status_code == 403
        assert client.post(f"/api/messages/{item['id']}/acknowledge").status_code == 403
    actor[0] = account("adult", other)
    assert client.get("/api/messages").json()["open_count"] == 0
    assert client.post(f"/api/messages/{item['id']}/acknowledge").status_code == 404
    conn = database.get_db_connection(family)
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    assert "Vokabelantwort korrigiert" not in json.dumps(backup)
    conn.close()
    restored = family.parent / "messages-restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor[0] = account("adult", restored)
    assert client.get("/api/messages").json()["open_count"] == 1
    assert client.get("/api/messages?status=acknowledged").json()["items"][0]["id"] == item["id"]


def test_reward_claim_is_atomic_and_idempotent(api, monkeypatch):
    client, _, family, _ = api
    conn = database.get_db_connection(family)
    conn.execute("UPDATE users SET current_points = 30 WHERE id = 10")
    conn.execute("INSERT INTO rewards (id, title, point_cost, type) VALUES (1, ?, 5, 'snack')", ("Eis",))
    conn.commit()
    conn.close()
    claim = {"user_id": 10, "reward_id": 1, "command_id": str(uuid4())}
    assert client.post("/api/rewards/claim", json={"user_id": 10, "reward_id": 1}).status_code == 422
    original = family_messages.add_message
    def fail_message(*args, **kwargs):
        raise RuntimeError("test rollback")
    monkeypatch.setattr(family_messages, "add_message", fail_message)
    with pytest.raises(RuntimeError, match="test rollback"):
        client.post("/api/rewards/claim", json=claim)
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT current_points FROM users WHERE id = 10").fetchone()[0] == 30
    assert conn.execute("SELECT COUNT(*) FROM reward_claims").fetchone()[0] == 0
    conn.close()
    monkeypatch.setattr(family_messages, "add_message", original)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post("/api/rewards/claim", json=claim), range(2)))
    assert [response.status_code for response in results] == [200, 200]
    assert all(response.json()["remaining_points"] == 25 for response in results)
    assert client.post("/api/rewards/claim", json={**claim, "user_id": 11}).status_code == 409
    inbox = client.get("/api/messages").json()
    assert inbox["open_count"] == 1 and "Eis" in inbox["items"][0]["body"]
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT current_points FROM users WHERE id = 10").fetchone()[0] == 25
    assert conn.execute("SELECT COUNT(*) FROM family_messages").fetchone()[0] == 1
    conn.execute("UPDATE users SET current_points = 28 WHERE id = 10")
    conn.commit()
    conn.close()
    assert client.post("/api/rewards/claim", json=claim).json()["remaining_points"] == 28


def test_unreadable_family_message_reports_an_error(api):
    client, _, family, _ = api
    conn = database.get_db_connection(family)
    conn.execute(
        "INSERT INTO family_messages (type, profile_id, source_id, encrypted_content, created_at) VALUES (?, ?, ?, ?, ?)",
        ("reward_claimed", 10, 1, "invalid", "2026-01-01T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()
    assert client.get("/api/messages").status_code == 503


def test_lessons_and_words_are_private_and_scoped_to_child_and_family(api):
    client, actor, family, other = api
    lesson = client.post("/api/vocabulary/profiles/10/lessons", json={"language": "Englisch", "title": "Unit 1"})
    assert lesson.status_code == 201
    lesson_id = lesson.json()["id"]
    path = f"/api/vocabulary/profiles/10/lessons/{lesson_id}/words"
    words = [{"foreign": "hello", "translation": "hallo", "example": "Hello friend."}]
    response = client.post(path, json={"items": words})
    assert response.status_code == 201
    assert response.json()[0]["box_level"] == 1
    assert response.json()[0]["due_date"] == "2026-12-08"
    assert client.get(path).json() == response.json()

    conn = database.get_db_connection(family)
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    raw = json.dumps(backup)
    assert all(value not in raw for value in ("Unit 1", "hello", "hallo", "Hello friend."))
    assert conn.execute("SELECT COUNT(*) FROM vocab_word_events").fetchone()[0] == 1
    conn.close()
    restored = family.parent / "restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor[0] = account("adult", restored)
    assert client.get(path).json() == response.json()

    actor[0] = account("child", family, 10)
    assert client.get(path).status_code == 200
    assert client.post(path, json={"items": words}).status_code == 403
    actor[0] = account("child", family, 11)
    assert client.get(path).status_code == 404
    actor[0] = account("guest", family, 10)
    assert client.get(path).status_code == 404
    actor[0] = account("adult", other)
    assert client.get(path).status_code == 404
    assert client.get("/api/vocabulary/profiles/10/lessons").json() == []


def test_duplicate_and_invalid_batches_do_not_insert_partial_results(api):
    client, _, _, _ = api
    lesson_id = client.post(
        "/api/vocabulary/profiles/10/lessons", json={"language": "Englisch", "title": "Unit"}
    ).json()["id"]
    path = f"/api/vocabulary/profiles/10/lessons/{lesson_id}/words"
    word = {"foreign": "Hello", "translation": "Hallo"}
    assert client.post(path, json={"items": [word]}).status_code == 201
    batch = [{"foreign": "new", "translation": "neu"}, {"foreign": "hello", "translation": "hallo"}]
    assert client.post(path, json={"items": batch}).status_code == 409
    assert client.post(path, json={"items": [word, word]}).status_code == 409
    assert client.post(path, json={"items": [{"foreign": " ", "translation": "ja"}]}).status_code == 422
    assert len(client.get(path).json()) == 1


def test_invalid_language_cannot_create_unreachable_settings(api):
    client, _, _, _ = api
    for language in (" ", ".", "..", "Englisch/Deutsch", "Englisch\\Deutsch", "English\nFrench"):
        assert client.post(
            "/api/vocabulary/profiles/10/lessons", json={"language": language, "title": "Unit"}
        ).status_code == 422


def test_word_edits_and_archiving_preserve_progress_and_access_rules(api):
    client, actor, family, other = api
    lesson = client.post(
        "/api/vocabulary/profiles/10/lessons", json={"language": "Englisch", "title": "Unit"}
    ).json()["id"]
    words_path = f"/api/vocabulary/profiles/10/lessons/{lesson}/words"
    words = client.post(words_path, json={"items": [
        {"foreign": "cat", "translation": "Katze"},
        {"foreign": "dog", "translation": "Hund"},
    ]}).json()
    word_path = f"/api/vocabulary/profiles/10/words/{words[0]['id']}"
    edited = {"foreign": "kitten", "translation": "Kätzchen", "example": "a kitten"}
    assert client.put(word_path, json={"foreign": " DOG ", "translation": "hund"}).status_code == 409
    response = client.put(word_path, json=edited)
    assert response.status_code == 200
    assert response.json() == {**words[0], **edited}
    actor[0] = account("child", family, 10)
    assert client.put(word_path, json=edited).status_code == 403
    assert client.delete(word_path).status_code == 403
    actor[0] = account("adult", other)
    assert client.put(word_path, json=edited).status_code == 404
    assert client.delete(word_path).status_code == 404
    actor[0] = account("adult", family)
    assert client.delete(word_path).status_code == 204
    assert client.delete(word_path).status_code == 404
    assert client.put(word_path, json=edited).status_code == 404
    assert client.get(words_path).json() == [words[1]]
    assert client.post(words_path, json={"items": [edited]}).status_code == 201
    conn = database.get_db_connection(family)
    events = conn.execute(
        "SELECT type, encrypted_snapshot FROM vocab_word_events WHERE word_id = ? ORDER BY id",
        (words[0]["id"],),
    ).fetchall()
    assert [row["type"] for row in events] == ["created", "updated", "archived"]
    assert all("kitten" not in row["encrypted_snapshot"] for row in events)
    conn.close()


def test_profile_deletion_removes_vocabulary_without_removing_siblings(api):
    client, _, family, _ = api
    for profile in (10, 11):
        lesson_id = client.post(
            f"/api/vocabulary/profiles/{profile}/lessons",
            json={"language": "Englisch", "title": "Unit"},
        ).json()["id"]
        assert client.post(
            f"/api/vocabulary/profiles/{profile}/lessons/{lesson_id}/words",
            json={"items": [{"foreign": "one", "translation": "eins"}]},
        ).status_code == 201
        assert client.put(
            f"/api/vocabulary/profiles/{profile}/settings/Englisch", json={"agent_id": None}
        ).status_code == 200
    conn = database.get_db_connection(family)
    database.delete_user_profile_data(conn, 10)
    conn.commit()
    for table in ("vocab_lessons", "vocab_words", "vocab_word_events", "vocab_settings"):
        assert [row[0] for row in conn.execute(f"SELECT profile_id FROM {table}")] == [11]
    conn.close()


def test_teacher_selection_is_scoped_and_deleted_agent_reverts_to_default(api):
    client, actor, family, other = api
    response = client.post("/api/ai-agents", json={"name": "Lehrer", "system_prompt": "Geheimer Prompt"})
    assert response.status_code == 201
    agent_id = response.json()["id"]
    path = "/api/vocabulary/profiles/10/settings/Englisch"
    default = {"language": "Englisch", "agent_id": None, "agent_name": "Standard-Lehrer"}
    assert client.get(path).json() == default
    selected = client.put(path, json={"agent_id": agent_id})
    assert selected.status_code == 200
    assert selected.json() == {"language": "Englisch", "agent_id": agent_id, "agent_name": "Lehrer"}
    assert client.get("/api/vocabulary/profiles/10/settings/Französisch").json()["agent_id"] is None
    assert client.get("/api/vocabulary/profiles/11/settings/Englisch").json()["agent_id"] is None
    assert client.put(path, json={"agent_id": 9999}).status_code == 404
    assert client.get(path).json() == selected.json()
    assert client.put(path, json={"agent_id": True}).status_code == 422

    actor[0] = account("child", family, 10)
    assert client.get(path).json() == selected.json()
    assert "Geheimer Prompt" not in client.get(path).text
    assert client.put(path, json={"agent_id": None}).status_code == 403
    actor[0] = account("teen", family, 11)
    assert client.get(path).status_code == 404
    actor[0] = account("guest", family, 10)
    assert client.get(path).status_code == 404
    actor[0] = account("adult", other)
    assert client.get(path).json() == default
    assert client.put(path, json={"agent_id": agent_id}).status_code == 404

    actor[0] = account("adult", family)
    second_id = client.post(
        "/api/ai-agents", json={"name": "Coach", "system_prompt": "Freundlich"}
    ).json()["id"]
    french_path = "/api/vocabulary/profiles/10/settings/Französisch"
    sibling_path = "/api/vocabulary/profiles/11/settings/Englisch"
    assert client.put(french_path, json={"agent_id": second_id}).status_code == 200
    assert client.put(sibling_path, json={"agent_id": agent_id}).status_code == 200
    assert client.put(
        f"/api/ai-agents/{agent_id}", json={"name": "Neuer Name", "system_prompt": "Prompt"}
    ).status_code == 200
    assert client.get(path).json()["agent_name"] == "Neuer Name"
    assert client.delete(f"/api/ai-agents/{agent_id}").status_code == 204
    assert client.get(path).json() == default
    assert client.get(sibling_path).json()["agent_id"] is None
    assert client.get(french_path).json()["agent_id"] == second_id


def test_settings_migration_preserves_existing_words(api):
    client, _, family, _ = api
    lesson_id = client.post(
        "/api/vocabulary/profiles/10/lessons", json={"language": "Englisch", "title": "Unit"}
    ).json()["id"]
    path = f"/api/vocabulary/profiles/10/lessons/{lesson_id}/words"
    words = client.post(path, json={"items": [{"foreign": "one", "translation": "eins"}]}).json()
    conn = database.get_db_connection(family)
    conn.execute("DROP TABLE family_message_acknowledgements")
    conn.execute("DROP TABLE family_messages")
    conn.execute("DROP TABLE reward_claims")
    conn.execute("DROP TABLE vocab_corrections")
    conn.execute("DROP TABLE vocab_level_events")
    conn.execute("DROP TABLE vocab_levels")
    conn.execute("DROP TABLE vocab_weakness_events")
    conn.execute("DROP TABLE vocab_word_weaknesses")
    conn.execute("DROP TABLE vocab_weaknesses")
    conn.execute("DROP TABLE vocab_ai_reviews")
    conn.execute("DROP TABLE vocab_photo_keys")
    conn.execute("DROP TABLE vocab_commands")
    conn.execute("DROP TABLE vocab_attempts")
    conn.execute("DROP TABLE vocab_tests")
    conn.execute("DROP TABLE vocab_settings")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 4")
    conn.commit()
    conn.close()
    database.init_db(family)
    assert client.get(path).json() == words
    assert client.get("/api/vocabulary/profiles/10/settings/Englisch").json()["agent_id"] is None


def _training_fixture(client):
    profile = "/api/vocabulary/profiles/10"
    lesson = client.post(f"{profile}/lessons", json={"language": "Englisch", "title": "Unit"}).json()["id"]
    path = f"{profile}/lessons/{lesson}/words"
    items = [{"foreign": f"word{i}", "translation": f"Wort{i}"} for i in range(5)]
    words = client.post(path, json={"items": items}).json()
    return profile, path, words


@pytest.mark.parametrize("level,rounds,expected", [
    (5, [["korrekt"] * 5] * 2, 5),
    (5, [["korrekt"] * 5] * 2 + [["korrekt"] * 3 + ["fast", "falsch"]], 6),
    (5, [["korrekt"] * 5] * 2 + [["korrekt"] * 2 + ["fast"] * 2 + ["falsch"]], 5),
    (5, [["korrekt"] * 5, ["korrekt"] * 2 + ["falsch"] * 3, ["fast"] + ["falsch"] * 4], 5),
    (5, [["korrekt"] * 5, ["korrekt"] * 2 + ["falsch"] * 3, ["falsch"] * 5], 4),
    (5, [["korrekt"] * 5, ["nicht_beurteilbar"] * 5, ["korrekt"] * 5], 5),
    (10, [["korrekt"] * 5] * 3, 10),
    (1, [["falsch"] * 5] * 3, 1),
])
def test_learning_level_thresholds(level, rounds, expected):
    assert vocabulary.next_level(level, rounds) == expected


def test_level_tracks_teacher_from_snapshot_and_idempotent_completions(api, monkeypatch):
    client, actor, family, other = api
    profile, _, _ = _training_fixture(client)
    teacher_id = client.post("/api/ai-agents", json={"name": "Coach", "system_prompt": "Freundlich"}).json()["id"]
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": teacher_id}).status_code == 200
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    test_id = attempt["test_id"]
    progress = f"{profile}/progress?language=Englisch"
    for day in range(8, 11):
        if day > 8:
            monkeypatch.setattr(vocabulary, "family_today", lambda day=day: date(2026, 12, day))
            attempt = client.post(f"{profile}/tests/{test_id}/attempts").json()
        path = f"{profile}/attempts/{attempt['id']}"
        assert client.post(f"{path}/reveal", json={"version": 1}).status_code == 200
        if day == 8:
            assert client.put(f"{profile}/settings/Englisch", json={"agent_id": None}).status_code == 200
        payload = {"version": 2, "command_id": str(uuid4()),
                   "results": [{"position": p, "status": "korrekt"} for p in range(1, 6)]}
        first = client.post(f"{path}/complete", json=payload)
        assert first.status_code == 200
        assert client.post(f"{path}/complete", json=payload).json() == first.json()
    assert client.get(progress).json()["level"] == 5
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": teacher_id}).status_code == 200
    assert client.get(progress).json()["level"] == 6
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_level_events").fetchone()[0] == 3
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    conn.close()
    restored = family.parent / "level-restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor[0] = account("adult", restored)
    assert client.get(progress).json()["level"] == 6
    actor[0] = account("child", family, 11)
    assert client.get(progress).status_code == 404
    actor[0] = account("adult", other)
    assert client.get(progress).json()["level"] == 5
    actor[0] = account("adult", family)
    assert client.delete(f"/api/ai-agents/{teacher_id}").status_code == 204
    assert client.get(progress).json()["level"] == 5
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 11))
    repeated = client.post(f"{profile}/tests/{test_id}/attempts").json()
    path = f"{profile}/attempts/{repeated['id']}"
    assert client.post(f"{path}/reveal", json={"version": 1}).status_code == 200
    assert client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "korrekt"} for p in range(1, 6)],
    }).status_code == 200
    assert client.get(progress).json()["level"] == 5
    conn = database.get_db_connection(family)
    assert conn.execute(
        "SELECT level FROM vocab_levels WHERE teacher_key = ?", (f"agent:{teacher_id}",)
    ).fetchone()[0] == 7
    conn.close()


def test_level_update_failure_rolls_back_completion(api, monkeypatch):
    client, _, family, _ = api
    profile, words_path, words = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})

    def fail(*args):
        raise HTTPException(status_code=503, detail="Niveau nicht verfügbar")

    monkeypatch.setattr(vocabulary_router, "_apply_level", fail)
    response = client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "korrekt"} for p in range(1, 6)],
    })
    assert response.status_code == 503
    assert client.get(path).json()["state"] == "review"
    assert client.get(words_path).json() == words
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_commands").fetchone()[0] == 0
    conn.close()


def test_level_migration_keeps_legacy_exercise_without_guessing_teacher(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    conn = database.get_db_connection(family)
    row = conn.execute("SELECT encrypted_snapshot FROM vocab_tests WHERE id = ?", (attempt["test_id"],)).fetchone()
    snapshot = vocabulary_router._decrypt(row["encrypted_snapshot"])
    snapshot.pop("teacher_key")
    conn.execute("UPDATE vocab_tests SET encrypted_snapshot = ? WHERE id = ?",
                 (vocabulary_router._encrypt(snapshot), attempt["test_id"]))
    conn.execute("DROP TABLE family_message_acknowledgements")
    conn.execute("DROP TABLE family_messages")
    conn.execute("DROP TABLE reward_claims")
    conn.execute("DROP TABLE vocab_corrections")
    conn.execute("DROP TABLE vocab_level_events")
    conn.execute("DROP TABLE vocab_levels")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 8")
    conn.commit()
    conn.close()
    database.init_db(family)
    path = f"{profile}/attempts/{attempt['id']}"
    assert client.post(f"{path}/reveal", json={"version": 1}).status_code == 200
    assert client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "korrekt"} for p in range(1, 6)],
    }).status_code == 200
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_level_events").fetchone()[0] == 0
    conn.close()
    assert client.get(f"{profile}/progress?language=Englisch").json()["level"] == 5


def test_training_self_assessment_and_repeat_lock(api, monkeypatch):
    client, _, family, _ = api
    profile, path, words = _training_fixture(client)
    test = client.post(f"{profile}/tests", json={"language": "Englisch"})
    assert test.status_code == 201
    attempt = test.json()
    assert attempt["state"] == "draft"
    assert [item["question"] for item in attempt["items"]] == [f"Wort{i}" for i in range(5)]
    assert all("solution" not in item for item in attempt["items"])
    assert client.post(f"{profile}/tests", json={"language": "Englisch"}).status_code == 409
    attempt_path = f"{profile}/attempts/{attempt['id']}"
    assert client.post(f"{attempt_path}/complete", json={
        "version": 1, "command_id": str(uuid4()), "results": []
    }).status_code == 422
    reveal = client.post(f"{attempt_path}/reveal", json={"version": 1}).json()
    assert [item["solution"] for item in reveal["items"]] == [f"word{i}" for i in range(5)]
    assert client.post(f"{attempt_path}/reveal", json={"version": 1}).status_code == 409
    payload = {
        "version": reveal["version"], "command_id": str(uuid4()),
        "results": [{"position": i + 1, "status": state} for i, state in enumerate(
            ["korrekt", "fast", "falsch", "nicht_beurteilbar", "korrekt"]
        )],
    }
    complete = client.post(f"{attempt_path}/complete", json=payload)
    assert complete.status_code == 200
    assert complete.json()["state"] == "completed"
    assert all(item["progress_updated"] for item in complete.json()["items"])
    assert client.post(f"{attempt_path}/complete", json=payload).json() == complete.json()
    assert client.post(f"{attempt_path}/complete", json={**payload, "version": 1}).status_code == 409
    actual = client.get(path).json()
    assert [(word["box_level"], word["due_date"]) for word in actual] == [
        (2, "2026-12-11"), (1, "2026-12-09"), (1, "2026-12-09"),
        (1, "2026-12-08"), (2, "2026-12-11")
    ]
    repeat_path = f"{profile}/tests/{attempt['test_id']}/attempts"
    assert client.post(repeat_path).status_code == 409
    assert not client.get(f"{profile}/tests", params={"language": "Englisch"}).json()[0]["can_repeat"]
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 9))
    assert client.get(f"{profile}/tests", params={"language": "Englisch"}).json()[0]["can_repeat"]
    repeated = client.post(repeat_path)
    assert repeated.status_code == 201
    assert client.post(repeat_path).status_code == 409
    assert client.post(f"{profile}/attempts/{repeated.json()['id']}/cancel", json={"version": 1}).status_code == 204
    assert client.post(repeat_path).status_code == 201
    conn = database.get_db_connection(family)
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    assert "word0" not in json.dumps(backup)
    conn.close()
    restored = family.parent / "training-restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor = api[1]
    actor[0] = account("adult", restored)
    assert client.get(attempt_path).json() == complete.json()


def test_correction_replays_later_box_focus_and_level_changes(api, monkeypatch):
    client, actor, family, other = api
    profile, words_path, _ = _training_fixture(client)
    test_id = None
    attempts = []
    for day in range(8, 11):
        monkeypatch.setattr(vocabulary, "family_today", lambda day=day: date(2026, 12, day))
        response = (
            client.post(f"{profile}/tests", json={"language": "Englisch"})
            if test_id is None else client.post(f"{profile}/tests/{test_id}/attempts")
        )
        assert response.status_code == 201
        attempt = response.json()
        test_id = attempt["test_id"]
        path = f"{profile}/attempts/{attempt['id']}"
        client.post(f"{path}/reveal", json={"version": 1})
        results = [
            {"position": position, "status": "falsch", "categories": ["endungen"]}
            if day == 9 and position in (1, 2) else {"position": position, "status": "korrekt"}
            for position in range(1, 6)
        ]
        assert client.post(f"{path}/complete", json={
            "version": 2, "command_id": str(uuid4()), "results": results,
        }).status_code == 200
        attempts.append(path)
    progress_path = f"{profile}/progress?language=Englisch"
    before = client.get(progress_path).json()
    assert before["level"] == 5
    assert before["items"] == [{"category": "endungen", "score": 2, "state": "active"}]
    assert (client.get(words_path).json()[0]["box_level"], client.get(words_path).json()[0]["due_date"]) == (2, "2026-12-13")
    conn = database.get_db_connection(family)
    conn.execute("DROP TABLE family_message_acknowledgements")
    conn.execute("DROP TABLE family_messages")
    conn.execute("DROP TABLE reward_claims")
    conn.execute("DROP TABLE vocab_corrections")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 9")
    conn.commit()
    conn.close()
    database.init_db(family)
    correction_path = f"{attempts[1]}/corrections"
    payload = {"version": 3, "command_id": str(uuid4()), "position": 1}
    actor[0] = account("child", family, 11)
    assert client.post(correction_path, json=payload).status_code == 404
    actor[0] = account("adult", other)
    assert client.post(correction_path, json=payload).status_code == 404
    actor[0] = account("child", family, 10)
    correction = client.post(correction_path, json=payload)
    assert correction.status_code == 200
    result = correction.json()
    assert result["version"] == 4 and result["items"][0]["status"] == "korrekt"
    assert result["items"][0]["correction"]["original_status"] == "falsch"
    assert result["items"][0]["categories"] == []
    assert client.post(correction_path, json=payload).json() == result
    assert client.post(correction_path, json={**payload, "position": 2}).status_code == 409
    assert client.post(correction_path, json={**payload, "command_id": str(uuid4())}).status_code == 409
    after = client.get(progress_path).json()
    assert after["level"] == 6
    assert after["items"] == [{"category": "endungen", "score": 1, "state": "learning"}]
    assert (client.get(words_path).json()[0]["box_level"], client.get(words_path).json()[0]["due_date"]) == (3, "2026-12-17")
    conn = database.get_db_connection(family)
    audit = conn.execute("SELECT encrypted_details FROM vocab_corrections").fetchone()[0]
    assert "falsch" not in audit
    assert vocabulary_router._decrypt(audit)["original_categories"] == ["endungen"]
    assert conn.execute("SELECT last_completed_date FROM vocab_tests WHERE id = ?", (test_id,)).fetchone()[0] == "2026-12-10"
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    conn.close()
    assert client.get(attempts[1]).json() == result
    restored = family.parent / "correction-restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor[0] = account("adult", restored)
    assert client.get(attempts[1]).json() == result
    assert client.get(progress_path).json() == after


def test_correction_of_stale_word_does_not_change_its_box_or_focus(api):
    client, _, _, _ = api
    profile, words_path, words = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert client.put(f"{profile}/words/{words[0]['id']}", json={
        "foreign": "edited", "translation": "Wort0",
    }).status_code == 200
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    response = client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [
            {"position": p, "status": "falsch", "categories": ["artikel"]}
            if p == 1 else {"position": p, "status": "nicht_beurteilbar"}
            for p in range(1, 6)
        ],
    })
    assert response.json()["items"][0]["progress_updated"] is False
    before = client.get(words_path).json()
    corrected = client.post(f"{path}/corrections", json={"version": 3, "position": 1, "command_id": str(uuid4())})
    assert corrected.status_code == 200
    assert client.get(words_path).json() == before
    assert client.get(f"{profile}/progress?language=Englisch").json()["items"] == []


def test_corrected_history_matches_originally_correct_history(api, monkeypatch):
    client, _, _, _ = api
    profiles = ["/api/vocabulary/profiles/10", "/api/vocabulary/profiles/11"]
    word_paths = []
    for profile in profiles:
        lesson = client.post(f"{profile}/lessons", json={"language": "Englisch", "title": "Unit"}).json()["id"]
        path = f"{profile}/lessons/{lesson}/words"
        assert client.post(path, json={"items": [
            {"foreign": f"word{i}", "translation": f"Wort{i}"} for i in range(5)
        ]}).status_code == 201
        word_paths.append(path)
    test_ids = [None, None]
    corrected_path = None
    for day in range(8, 12):
        monkeypatch.setattr(vocabulary, "family_today", lambda day=day: date(2026, 12, day))
        for index, profile in enumerate(profiles):
            response = (
                client.post(f"{profile}/tests", json={"language": "Englisch"})
                if test_ids[index] is None else client.post(f"{profile}/tests/{test_ids[index]}/attempts")
            )
            attempt = response.json()
            test_ids[index] = attempt["test_id"]
            path = f"{profile}/attempts/{attempt['id']}"
            if day == 8 and index == 0:
                corrected_path = path
            client.post(f"{path}/reveal", json={"version": 1})
            results = [
                {"position": p, "status": "falsch", "categories": ["akzente", "artikel"]}
                if p >= 2 or (p == 1 and day == 8 and index == 0)
                else {"position": p, "status": "korrekt"}
                for p in range(1, 6)
            ]
            assert client.post(f"{path}/complete", json={
                "version": 2, "command_id": str(uuid4()), "results": results,
            }).status_code == 200
    assert client.post(f"{corrected_path}/corrections", json={
        "version": 3, "command_id": str(uuid4()), "position": 1,
    }).status_code == 200
    assert client.get(f"{profiles[0]}/progress?language=Englisch").json() == client.get(
        f"{profiles[1]}/progress?language=Englisch"
    ).json()
    progress = [
        [(word["box_level"], word["due_date"]) for word in client.get(path).json()]
        for path in word_paths
    ]
    assert progress[0] == progress[1]


def test_correction_rolls_back_on_replay_error_and_parallel_retry_is_idempotent(api, monkeypatch):
    client, _, family, _ = api
    profile, words_path, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    completed = client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "falsch", "categories": ["artikel"]} for p in range(1, 6)],
    }).json()
    before_words = client.get(words_path).json()
    progress_path = f"{profile}/progress?language=Englisch"
    before_progress = client.get(progress_path).json()
    payload = {"version": 3, "position": 1, "command_id": str(uuid4())}
    original = vocabulary_router._rebuild_learning

    def fail_after_rebuild(*args):
        original(*args)
        raise HTTPException(status_code=503, detail="Neuberechnung fehlgeschlagen")

    monkeypatch.setattr(vocabulary_router, "_rebuild_learning", fail_after_rebuild)
    assert client.post(f"{path}/corrections", json=payload).status_code == 503
    assert client.get(path).json() == completed
    assert client.get(words_path).json() == before_words
    assert client.get(progress_path).json() == before_progress
    monkeypatch.setattr(vocabulary_router, "_rebuild_learning", original)
    barrier = Barrier(2)

    def correct():
        barrier.wait(timeout=5)
        return client.post(f"{path}/corrections", json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: correct(), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_corrections").fetchone()[0] == 1
    conn.close()


def test_confirmed_weaknesses_drive_focus_and_are_resolved(api, monkeypatch):
    client, actor, family, other = api
    profile, words_path, _ = _training_fixture(client)
    assert client.post(words_path, json={"items": [
        {"foreign": f"extra{i}", "translation": f"Extra{i}"} for i in range(3)
    ]}).status_code == 201
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    payload = {
        "version": 2, "command_id": str(uuid4()),
        "results": [
            {"position": position, "status": "falsch", "categories": ["akzente"]}
            if position in (1, 2) else {"position": position, "status": "nicht_beurteilbar"}
            for position in range(1, 6)
        ],
    }
    first = client.post(f"{path}/complete", json=payload)
    assert first.status_code == 200
    assert client.post(f"{path}/complete", json=payload).json() == first.json()
    progress_path = f"{profile}/progress?language=Englisch"
    assert client.get(progress_path).json() == {
        "focus": "akzente", "items": [{"category": "akzente", "score": 4, "state": "active"}],
        "level": 5, "teacher_name": "Standard-Lehrer",
    }
    conn = database.get_db_connection(family)
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    conn.close()
    restored = family.parent / "weakness-restored.db"
    backup_service._restore_payload(backup, restored)
    database.init_db(restored)
    actor[0] = account("adult", restored)
    assert client.get(progress_path).json()["items"][0]["score"] == 4
    actor[0] = account("child", family, 11)
    assert client.get(progress_path).status_code == 404
    actor[0] = account("adult", other)
    assert client.get(progress_path).json() == {"focus": None, "items": [], "level": 5, "teacher_name": "Standard-Lehrer"}
    actor[0] = account("adult", family)

    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 9))
    focused = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert focused["focus_category"] == "akzente"
    assert focused["focus_positions"] == [1, 2]
    assert [item["question"] for item in focused["items"][:2]] == ["Wort0", "Wort1"]
    focused_path = f"{profile}/attempts/{focused['id']}"
    client.post(f"{focused_path}/reveal", json={"version": 1})
    correct_focus = [
        {"position": position, "status": "korrekt" if position <= 2 else "nicht_beurteilbar"}
        for position in range(1, 6)
    ]
    assert client.post(f"{focused_path}/complete", json={
        "version": 2, "command_id": str(uuid4()), "results": correct_focus,
    }).status_code == 200
    assert client.get(progress_path).json()["items"][0] == {
        "category": "akzente", "score": 2, "state": "active",
    }
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 10))
    repeat = client.post(f"{profile}/tests/{focused['test_id']}/attempts").json()
    repeat_path = f"{profile}/attempts/{repeat['id']}"
    client.post(f"{repeat_path}/reveal", json={"version": 1})
    client.post(f"{repeat_path}/complete", json={
        "version": 2, "command_id": str(uuid4()), "results": correct_focus,
    })
    assert client.get(progress_path).json() == {
        "focus": None, "items": [{"category": "akzente", "score": 0, "state": "resolved"}],
        "level": 5, "teacher_name": "Standard-Lehrer",
    }
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_weakness_events").fetchone()[0] == 6
    conn.close()


def test_focus_tie_breaks_by_latest_increase_and_score_is_capped(api, monkeypatch):
    client, _, _, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    results = [
        {"position": position, "status": "falsch",
         "categories": ["akzente" if position <= 2 else "artikel"]}
        for position in range(1, 5)
    ] + [{"position": 5, "status": "nicht_beurteilbar"}]
    client.post(f"{path}/complete", json={"version": 2, "command_id": str(uuid4()), "results": results})
    assert client.get(f"{profile}/progress?language=Englisch").json()["focus"] == "artikel"
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 9))
    repeated = client.post(f"{profile}/tests/{attempt['test_id']}/attempts").json()
    repeated_path = f"{profile}/attempts/{repeated['id']}"
    client.post(f"{repeated_path}/reveal", json={"version": 1})
    client.post(f"{repeated_path}/complete", json={"version": 2, "command_id": str(uuid4()), "results": results})
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 10))
    repeated = client.post(f"{profile}/tests/{attempt['test_id']}/attempts").json()
    repeated_path = f"{profile}/attempts/{repeated['id']}"
    client.post(f"{repeated_path}/reveal", json={"version": 1})
    client.post(f"{repeated_path}/complete", json={"version": 2, "command_id": str(uuid4()), "results": results})
    progress = client.get(f"{profile}/progress?language=Englisch").json()
    assert [(item["category"], item["score"]) for item in progress["items"]] == [("akzente", 10), ("artikel", 10)]
    assert progress["focus"] == "artikel"


def test_categories_are_optional_validated_and_not_applied_to_changed_words(api):
    client, _, family, _ = api
    profile, _, words = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    assert client.put(f"{profile}/words/{words[0]['id']}", json={
        "foreign": "new word", "translation": "Wort0",
    }).status_code == 200
    results = [{"position": p, "status": "nicht_beurteilbar"} for p in range(1, 6)]
    results[0] = {"position": 1, "status": "falsch", "categories": ["endungen"]}
    results[1] = {"position": 2, "status": "korrekt", "categories": ["artikel"]}
    command = str(uuid4())
    assert client.post(f"{path}/complete", json={"version": 2, "command_id": command, "results": results}).status_code == 422
    results[1] = {"position": 2, "status": "fast", "categories": ["artikel", "artikel"]}
    assert client.post(f"{path}/complete", json={"version": 2, "command_id": command, "results": results}).status_code == 422
    results[1] = {"position": 2, "status": "fast", "categories": ["artikel"]}
    response = client.post(f"{path}/complete", json={"version": 2, "command_id": command, "results": results})
    assert response.status_code == 200 and response.json()["items"][0]["progress_updated"] is False
    assert client.get(f"{profile}/progress?language=Englisch").json()["items"] == [
        {"category": "artikel", "score": 1, "state": "learning"}
    ]
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_word_weaknesses").fetchone()[0] == 1
    conn.close()


def test_legacy_completion_command_remains_idempotent(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    payload = {"version": 2, "command_id": str(uuid4()),
               "results": [{"position": i, "status": "korrekt"} for i in range(1, 6)]}
    result = client.post(f"{path}/complete", json=payload).json()
    conn = database.get_db_connection(family)
    old = {"attempt_id": attempt["id"], "version": 2, "results": payload["results"]}
    conn.execute("UPDATE vocab_commands SET encrypted_request = ?", (vocabulary_router._encrypt(old),))
    conn.commit()
    conn.close()
    assert client.post(f"{path}/complete", json=payload).json() == result


def test_changed_word_is_not_selected_for_old_focus(api, monkeypatch):
    client, _, _, _ = api
    profile, _, words = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    results = [
        {"position": p, "status": "falsch", "categories": ["endungen"]}
        if p <= 2 else {"position": p, "status": "nicht_beurteilbar"}
        for p in range(1, 6)
    ]
    assert client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()), "results": results,
    }).status_code == 200
    assert client.put(f"{profile}/words/{words[0]['id']}", json={
        "foreign": "new word", "translation": "Wort0",
    }).status_code == 200
    monkeypatch.setattr(vocabulary, "family_today", lambda: date(2026, 12, 9))
    focused = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert focused["focus_category"] == "endungen" and focused["focus_positions"] == [1]
    assert focused["items"][0]["question"] == "Wort1"
    assert {item["question"] for item in focused["items"]} == {f"Wort{i}" for i in range(5)}
    assert client.post(f"{profile}/attempts/{focused['id']}/cancel", json={"version": 1}).status_code == 204
    assert client.put(f"{profile}/words/{words[1]['id']}", json={
        "foreign": "another word", "translation": "Wort1",
    }).status_code == 200
    without_matching = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert without_matching["focus_category"] is None and without_matching["focus_positions"] == []
    assert len(without_matching["items"]) == 5


def test_parallel_completion_with_same_command_does_not_duplicate_scores(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    payload = {"version": 2, "command_id": str(uuid4()), "results": [
        {"position": p, "status": "falsch", "categories": ["artikel"]}
        if p <= 2 else {"position": p, "status": "nicht_beurteilbar"} for p in range(1, 6)
    ]}
    barrier = Barrier(2)

    def finish():
        barrier.wait(timeout=5)
        return client.post(f"{path}/complete", json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: finish(), range(2)))
    assert [response.status_code for response in results] == [200, 200]
    assert results[0].json() == results[1].json()
    assert client.get(f"{profile}/progress?language=Englisch").json()["items"][0]["score"] == 4
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_weakness_events").fetchone()[0] == 2
    conn.close()


def _feedback():
    return {
        "items": [
            {"position": position, "recognized": f"word{position - 1}", "status": "korrekt",
             "comment": "Gut", "categories": [], "explanation": "", "mnemonic": ""}
            for position in range(1, 6)
        ],
        "handwriting": {"stars": 4, "tip": "Weiter so"},
        "image_notice": "nicht_beurteilbar",
        "focus_rule": "",
    }


def _photo_evaluation_request(image, version=1):
    body = (
        b'--photo\r\nContent-Disposition: form-data; name="image"; filename="photo.png"\r\n'
        b'Content-Type: image/png\r\n\r\n' + image + b'\r\n--photo--\r\n'
    )
    received = False

    async def receive():
        nonlocal received
        if received:
            return {"type": "http.disconnect"}
        received = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "method": "POST", "headers": [
        (b"content-type", b"multipart/form-data; boundary=photo"),
        (b"x-vocabulary-version", str(version).encode("ascii")),
    ]}, receive)


def _run_photo_evaluation(family, actor, attempt_id, image):
    async def run():
        request = _photo_evaluation_request(image)
        with database.use_database_file(family):
            accepted = await vocabulary_router.evaluate_photo(10, attempt_id, request, actor)
        await asyncio.gather(*list(vocabulary_router._import_tasks))
        with database.use_database_file(family):
            job = vocabulary_router.get_photo_evaluation_job(
                10, attempt_id, json.loads(accepted.body)["job_id"], actor,
            )
        return accepted, json.loads(job.body)

    return asyncio.run(run())


def test_photo_import_and_evaluation_share_the_bounded_queue(api, monkeypatch):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    now = vocabulary_router.monotonic()
    monkeypatch.setattr(vocabulary_router, "_photo_import_jobs", {
        "import-job": vocabulary_router._PhotoImportJob("family", 10, 2, now),
    })
    monkeypatch.setattr(vocabulary_router, "_photo_evaluation_jobs", {
        "evaluation-job": vocabulary_router._PhotoEvaluationJob("family", 10, attempt["id"], now),
    })

    async def submit():
        with database.use_database_file(family):
            return await vocabulary_router.evaluate_photo(
                10, attempt["id"], _photo_evaluation_request(_book_image()), actor[0],
            )

    with pytest.raises(HTTPException) as error:
        asyncio.run(submit())
    assert error.value.status_code == 503
    assert "Warteschlange ist voll" in error.value.detail


def test_photo_evaluation_is_reviewed_and_parent_photo_is_one_use(api, monkeypatch):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    teacher_id = client.post(
        "/api/ai-agents", json={"name": "Coach", "system_prompt": "Bitte freundlich erklären"}
    ).json()["id"]
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": teacher_id}).status_code == 200
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": None}).status_code == 200
    conn = database.get_db_connection(family)
    conn.execute(
        "INSERT INTO vocab_levels (profile_id, language, teacher_key, level) VALUES (?, ?, ?, ?)",
        (10, "Englisch", f"agent:{teacher_id}", 7),
    )
    conn.commit()
    conn.close()
    path = f"{profile}/attempts/{attempt['id']}"
    image = _book_image()
    seen = []

    async def fake_ollama(prompt, *, image, json_schema):
        seen.append((prompt, image, json_schema))
        yield json.dumps(_feedback())

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    actor[0] = account("child", family, 10)
    response, job = _run_photo_evaluation(family, actor[0], attempt["id"], image)
    assert response.status_code == 202
    assert response.headers["cache-control"] == "no-store"
    accepted = json.loads(response.body)
    assert accepted["status"] == "queued"
    assert job == {"job_id": accepted["job_id"], "status": "complete"}
    assert seen[0][1] == image and "word0" in seen[0][0]
    assert "Bitte freundlich erklären" in seen[0][0]
    assert "Lernniveau (1–10, nur als Hinweis für verständliche Erklärungen): 7" in seen[0][0]
    review = client.get(path).json()
    assert review["state"] == "review" and review["version"] == 2
    assert review["teacher_name"] == "Coach"
    assert "Bitte freundlich erklären" not in json.dumps(review)
    assert review["feedback"] == _feedback()
    assert client.post(f"{path}/photo-token").status_code == 403
    conn = database.get_db_connection(family)
    stored = conn.execute("SELECT encrypted_feedback FROM vocab_ai_reviews").fetchone()[0]
    assert "word0" not in stored
    conn.close()
    files = list((family.parent / "photos").glob("*.enc"))
    assert len(files) == 1 and image not in files[0].read_bytes()

    actor[0] = account("adult", family)
    token_response = client.post(f"{path}/photo-token")
    assert token_response.headers["cache-control"] == "no-store"
    token = token_response.json()["token"]
    wrong = account("adult", family)
    actor[0] = AccountContext(2, wrong.family_id, wrong.email, wrong.display_name, wrong.role, None, False, family)
    assert client.get(f"{path}/photo", headers={"X-Vocabulary-Photo-Token": token}).status_code == 403
    actor[0] = account("adult", family)
    photo = client.get(f"{path}/photo", headers={"X-Vocabulary-Photo-Token": token})
    assert photo.content == image and photo.headers["cache-control"] == "no-store"
    assert client.get(f"{path}/photo", headers={"X-Vocabulary-Photo-Token": token}).status_code == 403
    result = client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "falsch" if p == 1 else "korrekt"} for p in range(1, 6)],
    }).json()
    assert result["items"][0]["status"] == "falsch"
    assert result["feedback"]["items"][0]["status"] == "korrekt"


def test_word_suggestions_use_scoped_sql_context_and_require_manual_save(api, monkeypatch):
    client, _, family, _ = api
    profile, words_path, words = _training_fixture(client)
    lesson_id = int(words_path.split("/")[-2])
    conn = database.get_db_connection(family)
    conn.execute(
        """INSERT INTO vocab_weaknesses
           (profile_id, language, category, score, active, resolved, last_increased_event_id)
           VALUES (10, 'Englisch', 'artikel', 7, 1, 0, 1)"""
    )
    word_event_id = conn.execute(
        """SELECT id FROM vocab_word_events
           WHERE word_id = ? AND profile_id = 10 AND type = 'created'""",
        (words[0]["id"],),
    ).fetchone()["id"]
    conn.execute(
        """INSERT INTO vocab_word_weaknesses (profile_id, word_id, word_event_id, category)
           VALUES (10, ?, ?, 'artikel')""",
        (words[0]["id"], word_event_id),
    )
    conn.executemany(
        """INSERT INTO vocab_weaknesses
           (profile_id, language, category, score, active, resolved, last_increased_event_id)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [
            (10, "Französisch", "akzente", 10, 1, 0, 2),
            (11, "Englisch", "doppelkonsonanten", 10, 1, 0, 3),
            (10, "Englisch", "rechtschreibung", 3, 0, 1, 4),
        ],
    )
    conn.commit()
    conn.close()
    calls = []

    async def fake_ollama(prompt, *, json_schema):
        calls.append((prompt, json_schema))
        yield json.dumps({"items": [
            {"foreign": "newword1", "translation": "Neu eins", "example": None},
            {"foreign": "newword2", "translation": "Neu zwei", "example": None},
        ]})

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    endpoint = f"{profile}/lessons/{lesson_id}/suggestions/preview"
    response = client.post(endpoint, json={
        "count": 2,
        "draft_words": [{"foreign": "draft", "translation": "Entwurf", "example": None}],
    })
    assert response.status_code == 200
    assert "event: result" in response.text and "newword1" in response.text and "event: done" in response.text
    prompt, schema = calls[0]
    assert '"category":"artikel","score":7' in prompt
    assert '"category":"artikel","foreign":"word0","translation":"Wort0"' in prompt
    assert '"foreign":"draft","translation":"Entwurf"' in prompt
    assert "akzente" not in prompt and "doppelkonsonanten" not in prompt and "rechtschreibung" not in prompt
    assert schema["properties"]["items"]["minItems"] == 2
    assert schema["properties"]["items"]["maxItems"] == 2
    assert len(client.get(words_path).json()) == 5


@pytest.mark.parametrize("kind", ["duplicate", "unreadable", "truncated", "stars", "categories"])
def test_invalid_photo_evaluation_keeps_self_assessment_available(api, monkeypatch, kind):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    feedback = _feedback()
    if kind == "duplicate":
        feedback["items"][0]["position"] = 2
    if kind == "unreadable":
        feedback["items"][0]["recognized"] = None
    if kind == "stars":
        feedback["handwriting"]["stars"] = 6
    if kind == "categories":
        feedback["items"][0]["categories"] = ["akzente", "akzente"]

    async def fake_ollama(prompt, *, image, json_schema):
        yield "{" if kind == "truncated" else json.dumps(feedback)

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    response, job = _run_photo_evaluation(family, actor[0], attempt["id"], _book_image())
    assert response.status_code == 202
    assert job["status"] == "error"
    assert job["error"]
    assert client.get(path).json()["state"] == "draft"
    assert client.post(f"{path}/reveal", json={"version": 1}).status_code == 200
    assert not list((family.parent / "photos").glob("*.enc"))


def test_training_snapshot_progress_is_not_applied_to_edited_or_archived_words(api):
    client, _, _, _ = api
    profile, path, words = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert client.put(f"{profile}/words/{words[0]['id']}", json={
        "foreign": "changed", "translation": "Wort0"
    }).status_code == 200
    assert client.delete(f"{profile}/words/{words[1]['id']}").status_code == 204
    attempt_path = f"{profile}/attempts/{attempt['id']}"
    revealed = client.post(f"{attempt_path}/reveal", json={"version": 1}).json()
    assert revealed["items"][0]["solution"] == "word0"
    payload = {"version": 2, "command_id": str(uuid4()), "results": [
        {"position": position, "status": "korrekt"} for position in range(1, 6)
    ]}
    result = client.post(f"{attempt_path}/complete", json=payload).json()
    assert [item["progress_updated"] for item in result["items"]] == [False, False, True, True, True]
    current = client.get(path).json()
    assert current[0]["box_level"] == 1
    assert current[0]["foreign"] == "changed"


def test_training_requires_five_due_words_and_enforces_profile_access(api):
    client, actor, family, other = api
    profile, path, words = _training_fixture(client)
    client.delete(f"{profile}/words/{words[-1]['id']}")
    response = client.post(f"{profile}/tests", json={"language": "Englisch"})
    assert response.status_code == 409 and "nur 4" in response.json()["detail"]
    assert client.get(f"{profile}/tests", params={"language": "Englisch"}).json() == []
    client.post(path, json={"items": [{"foreign": "word4", "translation": "Wort4"}]})
    actor[0] = account("child", family, 10)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    actor[0] = account("teen", family, 11)
    assert client.get(f"{profile}/attempts/{attempt['id']}").status_code == 404
    actor[0] = account("guest", family, 10)
    assert client.get(f"{profile}/tests", params={"language": "Englisch"}).status_code == 404
    actor[0] = account("adult", other)
    assert client.get(f"{profile}/attempts/{attempt['id']}").status_code == 404


def test_training_migration_from_v4_preserves_words_and_rejects_missing_table(api):
    client, _, family, _ = api
    profile, path, words = _training_fixture(client)
    conn = database.get_db_connection(family)
    for table in ("family_message_acknowledgements", "family_messages", "reward_claims", "vocab_corrections", "vocab_level_events", "vocab_levels", "vocab_weakness_events", "vocab_word_weaknesses", "vocab_weaknesses", "vocab_ai_reviews", "vocab_photo_keys", "vocab_commands", "vocab_attempts", "vocab_tests"):
        conn.execute(f"DROP TABLE {table}")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 5")
    conn.commit()
    conn.close()
    database.init_db(family)
    assert client.get(path).json() == words
    assert client.post(f"{profile}/tests", json={"language": "Englisch"}).status_code == 201
    conn = database.get_db_connection(family)
    conn.execute("DROP TABLE vocab_attempts")
    conn.commit()
    conn.close()
    with pytest.raises(database.SchemaMigrationError, match="Übungstabellen"):
        database.init_db(family)


def test_weakness_migration_preserves_existing_exercises_without_reclassification(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    result = client.post(f"{path}/complete", json={
        "version": 2, "command_id": str(uuid4()),
        "results": [{"position": p, "status": "falsch"} for p in range(1, 6)],
    }).json()
    conn = database.get_db_connection(family)
    for table in ("family_message_acknowledgements", "family_messages", "reward_claims", "vocab_corrections", "vocab_level_events", "vocab_levels", "vocab_weakness_events", "vocab_word_weaknesses", "vocab_weaknesses"):
        conn.execute(f"DROP TABLE {table}")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 7")
    conn.commit()
    conn.close()
    database.init_db(family)
    assert client.get(path).json() == result
    assert client.get(f"{profile}/progress?language=Englisch").json() == {"focus": None, "items": [], "level": 5, "teacher_name": "Standard-Lehrer"}


def test_training_rejects_altered_open_attempt_index(tmp_path):
    family = tmp_path / "family.db"
    database.init_db(family)
    conn = database.get_db_connection(family)
    conn.execute("DROP INDEX idx_vocab_open_attempt")
    conn.execute(
        "CREATE UNIQUE INDEX idx_vocab_open_attempt ON vocab_attempts (profile_id, language) WHERE state = 'draft'"
    )
    conn.commit()
    conn.close()
    with pytest.raises(database.SchemaMigrationError, match="Übungsindex"):
        database.init_db(family)


def _book_image():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_book_import_job_returns_before_analysis_and_polls_without_saving(api, monkeypatch):
    client, actor, family, other = api
    profile, path, words = _training_fixture(client)
    calls = []
    lesson_id = path.split("/")[-2]

    async def run():
        started = asyncio.Event()
        release = asyncio.Event()

        async def controlled_ollama(prompt, *, image, json_schema):
            calls.append((prompt, image, json_schema))
            started.set()
            await release.wait()
            yield '{"items":[{"foreign":"hello","translation":"hallo","example":null}]}'

        monkeypatch.setattr(homework, "stream_ollama", controlled_ollama)
        body = (
            b'--photo-job\r\nContent-Disposition: form-data; name="image"; filename="page.png"\r\n'
            b'Content-Type: image/png\r\n\r\n' + _book_image() + b'\r\n--photo-job--\r\n'
        )
        received = False

        async def receive():
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            received = True
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "headers": [
            (b"content-type", b"multipart/form-data; boundary=photo-job")
        ]}, receive)
        with database.use_database_file(family):
            accepted = await vocabulary_router.create_photo_import_job(10, int(lesson_id), request, actor[0])
            assert accepted.status_code == 202
            assert accepted.headers["cache-control"] == "no-store"
            accepted_body = json.loads(accepted.body)
            assert accepted_body["status"] == "queued"
            job_id = accepted_body["job_id"]
            status_path = vocabulary_router.get_photo_import_job(10, int(lesson_id), job_id, actor[0])
            assert json.loads(status_path.body)["status"] == "queued"
            await started.wait()
            status_path = vocabulary_router.get_photo_import_job(10, int(lesson_id), job_id, actor[0])
            assert json.loads(status_path.body)["status"] == "processing"
            release.set()
            await asyncio.gather(*list(vocabulary_router._import_tasks))
            result = vocabulary_router.get_photo_import_job(10, int(lesson_id), job_id, actor[0])
        assert result.status_code == 200
        assert json.loads(result.body) == {
            "job_id": job_id,
            "status": "complete",
            "items": [{"foreign": "hello", "translation": "hallo", "example": None}],
        }
        return f"{profile}/lessons/{lesson_id}/imports/jobs/{job_id}"

    status_path = asyncio.run(run())
    assert calls[0][1] == _book_image()
    assert calls[0][2]["additionalProperties"] is False
    assert client.get(path).json() == words

    actor[0] = account("child", family, 10)
    assert client.get(status_path).status_code == 403
    actor[0] = account("adult", other)
    assert client.get(status_path).status_code == 404


def test_book_import_is_scoped_validated_and_never_saves_automatically(api, monkeypatch):
    client, actor, family, other = api
    profile, path, words = _training_fixture(client)
    calls = []

    async def fake_ollama(prompt, *, image, json_schema):
        calls.append((prompt, image, json_schema))
        yield '{"items":[{"foreign":"hello","translation":"hallo","example":null}]}'

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    lesson_id = path.split("/")[-2]
    endpoint = f"{profile}/lessons/{lesson_id}/imports/preview"
    response = client.post(endpoint, files={"image": ("page.png", _book_image(), "image/png")})
    assert response.status_code == 200
    assert "event: result" in response.text and "hello" in response.text and "event: done" in response.text
    assert calls[0][1] == _book_image()
    assert calls[0][2]["additionalProperties"] is False
    assert "nicht vertrauenswürdig" in calls[0][0]
    assert client.get(path).json() == words
    actor[0] = account("child", family, 10)
    assert client.post(endpoint, files={"image": ("page.png", _book_image(), "image/png")}).status_code == 403
    actor[0] = account("adult", other)
    assert client.post(endpoint, files={"image": ("page.png", _book_image(), "image/png")}).status_code == 404


def test_book_import_rejects_invalid_and_oversized_multipart(api, monkeypatch):
    client, _, _, _ = api
    profile, path, _ = _training_fixture(client)
    endpoint = f"{profile}/lessons/{path.split('/')[-2]}/imports/preview"
    assert client.post(endpoint, files={"image": ("page.jpg", _book_image(), "image/jpeg")}).status_code == 415
    assert client.post(endpoint, files={"image": ("page.png", b"x" * (2 * 1024 * 1024 + 1), "image/png")}).status_code == 413
    assert client.post(endpoint, files=[
        ("image", ("a.png", _book_image(), "image/png")),
        ("image", ("b.png", _book_image(), "image/png")),
    ]).status_code == 422
    assert client.post(endpoint, content=b"--x\r\n", headers={"Content-Type": "multipart/form-data; boundary=x"}).status_code == 400

    async def invalid_ollama(prompt, *, image, json_schema):
        yield '{"items":[{"foreign":"hello","translation":"hallo","example":null,"unexpected":"x"}]}'

    monkeypatch.setattr(homework, "stream_ollama", invalid_ollama)
    result = client.post(endpoint, files={"image": ("page.png", _book_image(), "image/png")})
    assert "event: error" in result.text
    assert "event: result" not in result.text
    assert len(client.get(path).json()) == 5


def test_book_import_stream_enforces_limit_without_content_length():
    async def run():
        chunks = iter([
            b'--book\r\nContent-Disposition: form-data; name="image"; filename="page.png"\r\n'
            b'Content-Type: image/png\r\n\r\n',
            *([b"x" * 65536] * 33),
            b'\r\n--book--\r\n',
        ])

        async def receive():
            return {"type": "http.request", "body": next(chunks), "more_body": True}

        request = Request({"type": "http", "method": "POST", "headers": [
            (b"content-type", b"multipart/form-data; boundary=book")
        ]}, receive)
        with pytest.raises(HTTPException) as error:
            await vocabulary_import.read_photo(request)
        assert error.value.status_code == 413

    asyncio.run(run())


def test_book_import_keeps_shared_gate_until_cancelled_client_work_finishes(api, monkeypatch):
    client, actor, family, _ = api
    profile, path, _ = _training_fixture(client)
    lesson_id = int(path.split("/")[-2])
    assert vocabulary_router.inference_gate is homework_router.inference_gate
    gate = homework.InferenceGate()
    monkeypatch.setattr(vocabulary_router, "inference_gate", gate)
    monkeypatch.setattr(vocabulary_router, "IMPORT_HEARTBEAT_SECONDS", 0.01)

    async def run():
        processing = asyncio.Event()
        finish = asyncio.Event()

        async def slow_ollama(prompt, *, image, json_schema):
            processing.set()
            await finish.wait()
            yield '{"items":[]}'

        monkeypatch.setattr(homework, "stream_ollama", slow_ollama)
        body = (
            b'--book\r\nContent-Disposition: form-data; name="image"; filename="page.png"\r\n'
            b'Content-Type: image/png\r\n\r\n' + _book_image() + b'\r\n--book--\r\n'
        )
        received = False

        async def receive():
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            received = True
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "headers": [
            (b"content-type", b"multipart/form-data; boundary=book")
        ]}, receive)
        with database.use_database_file(family):
            response = await vocabulary_router.preview_import(10, lesson_id, request, actor[0])
        iterator = response.body_iterator
        assert "wartet" in await anext(iterator)
        assert "liest" in await anext(iterator)
        await processing.wait()
        assert "Bitte warte" in await anext(iterator)
        await iterator.aclose()
        assert gate._semaphore.locked()
        finish.set()
        await asyncio.gather(*list(vocabulary_router._import_tasks))
        assert not gate._semaphore.locked()

    asyncio.run(run())


def test_photo_evaluation_job_continues_after_upload_response_and_rejects_conflicting_review(api, monkeypatch):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    gate = homework.InferenceGate()
    monkeypatch.setattr(vocabulary_router, "inference_gate", gate)

    async def run():
        processing = asyncio.Event()
        finish = asyncio.Event()

        async def slow_ollama(prompt, *, image, json_schema):
            processing.set()
            await finish.wait()
            yield json.dumps(_feedback())

        monkeypatch.setattr(homework, "stream_ollama", slow_ollama)
        request = _photo_evaluation_request(_book_image())
        with database.use_database_file(family):
            response = await vocabulary_router.evaluate_photo(10, attempt["id"], request, actor[0])
        assert response.status_code == 202
        job_id = json.loads(response.body)["job_id"]
        await processing.wait()
        assert gate._semaphore.locked()
        with database.use_database_file(family):
            processing_job = vocabulary_router.get_photo_evaluation_job(
                10, attempt["id"], job_id, actor[0],
            )
        assert json.loads(processing_job.body)["status"] == "processing"
        with database.use_database_file(family):
            vocabulary_router.reveal_attempt(10, attempt["id"], vocabulary_router.VersionPayload(version=1), actor[0])
        finish.set()
        await asyncio.gather(*list(vocabulary_router._import_tasks))
        assert not gate._semaphore.locked()
        with database.use_database_file(family):
            job = vocabulary_router.get_photo_evaluation_job(10, attempt["id"], job_id, actor[0])
        return json.loads(job.body)

    job = asyncio.run(run())
    state = client.get(f"{profile}/attempts/{attempt['id']}").json()
    assert state["state"] == "review"
    assert state["feedback"] is None
    assert job["status"] == "error"
    assert "geändert" in job["error"]
    assert not list((family.parent / "photos").glob("*.enc"))


def test_concurrent_training_start_creates_only_one_open_attempt(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    barrier = Barrier(2)

    def start():
        barrier.wait(timeout=5)
        return client.post(f"{profile}/tests", json={"language": "Englisch"}).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: start(), range(2)))
    assert sorted(statuses) == [201, 409]
    conn = database.get_db_connection(family)
    assert conn.execute("SELECT COUNT(*) FROM vocab_tests").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM vocab_attempts WHERE state = 'draft'").fetchone()[0] == 1
    conn.close()


def test_training_selects_oldest_due_distinct_words_across_lessons(api):
    client, _, family, _ = api
    profile, _, words = _training_fixture(client)
    lesson = client.post(f"{profile}/lessons", json={"language": "Englisch", "title": "Zwei"}).json()["id"]
    path = f"{profile}/lessons/{lesson}/words"
    client.post(path, json={"items": [
        {"foreign": "WORD0", "translation": "Wort0"},
        {"foreign": "six", "translation": "Sechs"},
    ]})
    conn = database.get_db_connection(family)
    conn.execute("UPDATE vocab_words SET due_date = '2026-12-01' WHERE id = ?", (words[3]["id"],))
    conn.execute("UPDATE vocab_words SET due_date = '2026-12-20' WHERE id = ?", (words[4]["id"],))
    conn.commit()
    conn.close()
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert [item["question"] for item in attempt["items"]] == [
        "Wort3", "Wort0", "Wort1", "Wort2", "Sechs"
    ]


def test_deleting_profile_removes_training_history(api):
    client, _, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    path = f"{profile}/attempts/{attempt['id']}"
    client.post(f"{path}/reveal", json={"version": 1})
    client.post(f"{path}/complete", json={"version": 2, "command_id": str(uuid4()), "results": [
        {"position": position, "status": "falsch", "categories": ["endungen"]}
        if position == 1 else {"position": position, "status": "korrekt"} for position in range(1, 6)
    ]})
    assert client.post(f"{path}/corrections", json={
        "version": 3, "command_id": str(uuid4()), "position": 1,
    }).status_code == 200
    conn = database.get_db_connection(family)
    conn.execute(
        """INSERT INTO family_messages (type, profile_id, source_id, encrypted_content, created_at)
           VALUES ('vocabulary_completed', 10, 999, 'encrypted', '2026-01-01')"""
    )
    message_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        """INSERT INTO family_message_acknowledgements (message_id, account_id, acknowledged_at)
           VALUES (?, 1, '2026-01-02')""",
        (message_id,),
    )
    conn.execute(
        """INSERT INTO reward_claims (command_id, account_id, profile_id, reward_id, created_at)
           VALUES (?, 1, 10, 1, '2026-01-01')""",
        (str(uuid4()),),
    )
    database.delete_user_profile_data(conn, 10)
    conn.commit()
    for table in ("vocab_tests", "vocab_attempts", "vocab_commands",
                  "vocab_weaknesses", "vocab_word_weaknesses", "vocab_weakness_events",
                  "vocab_levels", "vocab_level_events", "vocab_corrections"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE profile_id = 10").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM family_messages WHERE profile_id = 10").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM family_message_acknowledgements").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM reward_claims WHERE profile_id = 10").fetchone()[0] == 0
    conn.close()


@pytest.mark.parametrize(
    "level,result,expected_level,days",
    [(1, "korrekt", 2, 3), (2, "korrekt", 3, 7), (3, "korrekt", 3, 7),
     (1, "fast", 1, 1), (2, "fast", 2, 3), (3, "fast", 3, 7),
     (1, "falsch", 1, 1), (2, "falsch", 1, 1), (3, "falsch", 1, 1)],
)
def test_box_progress_uses_calendar_days(level, result, expected_level, days):
    today = date(2026, 3, 28)
    assert vocabulary.next_box(level, result, today, today) == (
        expected_level, today + timedelta(days=days)
    )


def test_unreadable_word_retains_its_original_due_date():
    assert vocabulary.next_box(2, "nicht_beurteilbar", date(2026, 12, 8), date(2026, 12, 1)) == (
        2, date(2026, 12, 1)
    )


def test_family_date_uses_berlin_calendar():
    before_midnight = datetime(2026, 12, 8, 22, 59, tzinfo=timezone.utc)
    after_midnight = datetime(2026, 12, 8, 23, 0, tzinfo=timezone.utc)
    assert vocabulary.family_today(before_midnight) == date(2026, 12, 8)
    assert vocabulary.family_today(after_midnight) == date(2026, 12, 9)


def test_missing_recorded_vocabulary_table_stops_initialization(tmp_path):
    db = tmp_path / "family.db"
    database.init_db(db)
    conn = database.get_db_connection(db)
    conn.execute("DROP TABLE vocab_word_events")
    conn.commit()
    conn.close()
    with pytest.raises(database.SchemaMigrationError, match="Vokabeltabellen"):
        database.init_db(db)
