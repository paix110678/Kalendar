from concurrent.futures import ThreadPoolExecutor
import asyncio
from datetime import date, datetime, timedelta, timezone
import io
import json
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from PIL import Image
from starlette.requests import Request

import backup_service
import database
import main
import vocabulary
import homework
import vocabulary_import
import vocabulary_evaluation
import vocabulary_photos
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
    assert client.get(progress_path).json() == {"focus": None, "items": []}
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


def test_photo_evaluation_is_reviewed_and_parent_photo_is_one_use(api, monkeypatch):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    teacher_id = client.post(
        "/api/ai-agents", json={"name": "Coach", "system_prompt": "Bitte freundlich erklären"}
    ).json()["id"]
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": teacher_id}).status_code == 200
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    assert client.put(f"{profile}/settings/Englisch", json={"agent_id": None}).status_code == 200
    path = f"{profile}/attempts/{attempt['id']}"
    image = _book_image()
    seen = []

    async def fake_ollama(prompt, *, image, json_schema):
        seen.append((prompt, image, json_schema))
        yield json.dumps(_feedback())

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)
    actor[0] = account("child", family, 10)
    response = client.post(
        f"{path}/photo-evaluation", headers={"X-Vocabulary-Version": "1"},
        files={"image": ("photo.png", image, "image/png")},
    )
    assert response.status_code == 200 and "event: done" in response.text
    assert seen[0][1] == image and "word0" in seen[0][0]
    assert "Bitte freundlich erklären" in seen[0][0]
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


@pytest.mark.parametrize("kind", ["duplicate", "unreadable", "truncated", "stars", "categories"])
def test_invalid_photo_evaluation_keeps_self_assessment_available(api, monkeypatch, kind):
    client, _, family, _ = api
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
    response = client.post(
        f"{path}/photo-evaluation", headers={"X-Vocabulary-Version": "1"},
        files={"image": ("photo.png", _book_image(), "image/png")},
    )
    assert "event: error" in response.text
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
    for table in ("vocab_weakness_events", "vocab_word_weaknesses", "vocab_weaknesses", "vocab_ai_reviews", "vocab_photo_keys", "vocab_commands", "vocab_attempts", "vocab_tests"):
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
    for table in ("vocab_weakness_events", "vocab_word_weaknesses", "vocab_weaknesses"):
        conn.execute(f"DROP TABLE {table}")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version = 7")
    conn.commit()
    conn.close()
    database.init_db(family)
    assert client.get(path).json() == result
    assert client.get(f"{profile}/progress?language=Englisch").json() == {"focus": None, "items": []}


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


@pytest.mark.parametrize("disconnect", [True, False])
def test_photo_evaluation_survives_disconnect_and_rejects_conflicting_review(api, monkeypatch, disconnect):
    client, actor, family, _ = api
    profile, _, _ = _training_fixture(client)
    attempt = client.post(f"{profile}/tests", json={"language": "Englisch"}).json()
    gate = homework.InferenceGate()
    monkeypatch.setattr(vocabulary_router, "inference_gate", gate)
    monkeypatch.setattr(vocabulary_router, "IMPORT_HEARTBEAT_SECONDS", 0.01)

    async def run():
        processing = asyncio.Event()
        finish = asyncio.Event()

        async def slow_ollama(prompt, *, image, json_schema):
            processing.set()
            await finish.wait()
            yield json.dumps(_feedback())

        monkeypatch.setattr(homework, "stream_ollama", slow_ollama)
        body = (
            b'--photo\r\nContent-Disposition: form-data; name="image"; filename="photo.png"\r\n'
            b'Content-Type: image/png\r\n\r\n' + _book_image() + b'\r\n--photo--\r\n'
        )
        received = False

        async def receive():
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            received = True
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "headers": [
            (b"content-type", b"multipart/form-data; boundary=photo"), (b"x-vocabulary-version", b"1")
        ]}, receive)
        with database.use_database_file(family):
            response = await vocabulary_router.evaluate_photo(10, attempt["id"], request, actor[0])
        iterator = response.body_iterator
        assert "wartet" in await anext(iterator)
        assert "wertet" in await anext(iterator)
        await processing.wait()
        assert gate._semaphore.locked()
        if disconnect:
            await iterator.aclose()
        else:
            with database.use_database_file(family):
                vocabulary_router.reveal_attempt(10, attempt["id"], vocabulary_router.VersionPayload(version=1), actor[0])
        finish.set()
        await asyncio.gather(*list(vocabulary_router._import_tasks))
        assert not gate._semaphore.locked()
        if not disconnect:
            assert "event: error" in await anext(iterator)
            await iterator.aclose()

    asyncio.run(run())
    state = client.get(f"{profile}/attempts/{attempt['id']}").json()
    assert state["state"] == "review"
    assert (state["feedback"] is not None) is disconnect
    assert len(list((family.parent / "photos").glob("*.enc"))) == int(disconnect)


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
    conn = database.get_db_connection(family)
    database.delete_user_profile_data(conn, 10)
    conn.commit()
    for table in ("vocab_tests", "vocab_attempts", "vocab_commands",
                  "vocab_weaknesses", "vocab_word_weaknesses", "vocab_weakness_events"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE profile_id = 10").fetchone()[0] == 0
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
