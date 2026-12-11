from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import backup_service
import database
import main
from security import AccountContext


def test_existing_database_is_migrated_without_losing_family_data(tmp_path):
    db = tmp_path / "existing.db"
    database.init_db(db)
    conn = database.get_db_connection(db)
    conn.execute("INSERT INTO users (name, role) VALUES ('Familie', 'adult')")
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
    conn.execute("DROP TABLE vocab_word_events")
    conn.execute("DROP TABLE vocab_words")
    conn.execute("DROP TABLE vocab_lessons")
    conn.execute("DROP TABLE ai_agents")
    conn.execute("DELETE FROM kalendar_schema_migrations WHERE version >= 2")
    conn.commit()
    conn.close()
    database.init_db(db)
    conn = database.get_db_connection(db)
    assert conn.execute("SELECT name FROM users").fetchone()[0] == "Familie"
    assert conn.execute("SELECT name FROM kalendar_schema_migrations WHERE version = 2").fetchone()[0] == "ai_agents"
    fixed_agent = conn.execute(
        "SELECT id, name FROM ai_agents WHERE id = -1"
    ).fetchone()
    assert tuple(fixed_agent) == (-1, "Zeugnis-Erkennungslehrer")
    conn.close()


def test_missing_recorded_agent_table_stops_initialization(tmp_path):
    db = tmp_path / "family.db"
    database.init_db(db)
    conn = database.get_db_connection(db)
    conn.execute("DROP TABLE ai_agents")
    conn.commit()
    conn.close()
    with pytest.raises(database.SchemaMigrationError, match="KI-Agententabelle"):
        database.init_db(db)


def test_agent_settings_are_family_scoped_and_adult_only(tmp_path, monkeypatch):
    first, second = tmp_path / "first.db", tmp_path / "second.db"
    database.init_db(first)
    database.init_db(second)

    def account(role, db):
        return AccountContext(1, "family", "test@example.invalid", "Test", role, None, False, db)

    actor = [account("admin", first)]
    monkeypatch.setattr(main, "load_session", lambda token: (actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    payload = {"name": "  Lehrer  ", "system_prompt": "  Erkläre geduldig.  "}

    listed = client.get("/api/ai-agents").json()
    fixed = next(item for item in listed if item["id"] == -1)
    assert fixed["name"] == "Zeugnis-Erkennungslehrer"
    assert fixed["fixed"] is True
    assert "Zensuren" in fixed["system_prompt"]
    updated_fixed = client.put(
        "/api/ai-agents/-1",
        json={"name": "Zeugnis-Erkennungslehrer", "system_prompt": "Neuer deutscher Zeugnis-Prompt"},
        headers=headers,
    )
    assert updated_fixed.status_code == 200
    assert updated_fixed.json()["fixed"] is True
    assert updated_fixed.json()["system_prompt"] == "Neuer deutscher Zeugnis-Prompt"
    assert client.put(
        "/api/ai-agents/-1",
        json={"name": "Anderer Name", "system_prompt": "Prompt"},
        headers=headers,
    ).status_code == 403
    assert client.delete("/api/ai-agents/-1", headers=headers).status_code == 403

    response = client.post("/api/ai-agents", json=payload, headers=headers)
    assert response.status_code == 201
    agent = response.json()
    assert agent == {"id": agent["id"], "name": "Lehrer", "system_prompt": "Erkläre geduldig."}
    actor[0] = account("adult", first)
    listed = client.get("/api/ai-agents").json()
    assert listed[0]["fixed"] is True
    assert agent in listed
    updated = {"name": "Sportberater", "system_prompt": "Hilf beim Training."}
    assert client.put(f"/api/ai-agents/{agent['id']}", json=updated, headers=headers).json() == {
        "id": agent["id"], **updated
    }

    for role in ("child", "teen", "guest"):
        actor[0] = account(role, first)
        assert client.get("/api/ai-agents").status_code == 403
        assert client.post("/api/ai-agents", json=payload, headers=headers).status_code == 403
        assert client.put(f"/api/ai-agents/{agent['id']}", json=payload, headers=headers).status_code == 403
        assert client.delete(f"/api/ai-agents/{agent['id']}", headers=headers).status_code == 403

    actor[0] = account("adult", second)
    second_list = client.get("/api/ai-agents").json()
    assert len(second_list) == 1
    assert second_list[0]["fixed"] is True
    assert client.delete(f"/api/ai-agents/{agent['id']}", headers=headers).status_code == 404
    actor[0] = account("adult", first)
    assert client.delete(f"/api/ai-agents/{agent['id']}", headers=headers).status_code == 204
    remaining = client.get("/api/ai-agents").json()
    assert len(remaining) == 1
    assert remaining[0]["fixed"] is True
    assert client.delete(f"/api/ai-agents/{agent['id']}", headers=headers).status_code == 404


def test_agent_validation_and_family_change_signal(tmp_path, monkeypatch):
    db = tmp_path / "family.db"
    database.init_db(db)
    actor = AccountContext(1, "family", "test@example.invalid", "Test", "admin", None, False, db)
    monkeypatch.setattr(main, "load_session", lambda token: (actor, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    for payload in [
        {"name": " ", "system_prompt": "Beschreibung"},
        {"name": "Lehrer", "system_prompt": " \n "},
        {"name": "x" * 101, "system_prompt": "Beschreibung"},
        {"name": "Lehrer", "system_prompt": "x" * 10001},
    ]:
        assert client.post("/api/ai-agents", json=payload, headers=headers).status_code == 422
    conn = database.get_db_connection(db)
    before = conn.execute("SELECT revision FROM family_data_revision").fetchone()[0]
    response = client.post("/api/ai-agents", json={"name": "Lehrer", "system_prompt": "Erkläre."}, headers=headers)
    assert response.status_code == 201
    assert conn.execute("SELECT revision FROM family_data_revision").fetchone()[0] == before + 1
    backup = backup_service._serialize_connection(conn, datetime.now(timezone.utc).isoformat())
    agent_table = next(table for table in backup["tables"] if table["name"] == "ai_agents")
    assert any("Lehrer" in row and "Erkläre." in row for row in agent_table["rows"])
    conn.close()
