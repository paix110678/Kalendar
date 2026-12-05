import asyncio
import io
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

import database
import homework
from security import AccountContext


def _actor(db_path: Path, role: str = "adult", profile_id: int | None = None) -> AccountContext:
    return AccountContext(
        id=1,
        family_id="family",
        email="adult@example.invalid",
        display_name="Test",
        role=role,
        profile_id=profile_id,
        is_platform_admin=False,
        db_file=db_path,
    )


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def test_validate_image_checks_format_content_and_size():
    image = _png()
    homework.validate_image(image, "image/png")

    with pytest.raises(HTTPException) as wrong_type:
        homework.validate_image(image, "image/jpeg")
    assert wrong_type.value.status_code == 415

    with pytest.raises(HTTPException) as invalid:
        homework.validate_image(b"not an image", "image/png")
    assert invalid.value.status_code == 422

    with pytest.raises(HTTPException) as oversized:
        homework.validate_image(b"x" * (homework.MAX_IMAGE_BYTES + 1), "image/png")
    assert oversized.value.status_code == 413


def test_validate_image_rejects_excessive_pixel_count():
    buffer = io.BytesIO()
    Image.new("RGB", (4500, 4500), "white").save(buffer, format="PNG")

    with pytest.raises(HTTPException) as error:
        homework.validate_image(buffer.getvalue(), "image/png")
    assert error.value.status_code == 413


def test_ocr_extracts_only_recognized_lines(monkeypatch):
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace(asarray=lambda image: image))

    class Engine:
        def ocr(self, image, cls):
            assert image.mode == "RGB"
            assert cls is False
            return [[
                ([(0, 0), (1, 0), (1, 1), (0, 1)], ("Mathematik", 0.99)),
                ([(0, 2), (1, 2), (1, 3), (0, 3)], ("2 + 2 = ?", 0.98)),
            ]]

    assert homework._recognize_sync(Engine(), _png()) == "Mathematik\n2 + 2 = ?"


def test_prompt_uses_selected_mode_and_marks_ocr_as_untrusted():
    prompt = homework.build_prompt("Mathematik", "solve", "Bitte langsam erklären", "2 + 2 = ?")
    assert "Schritt für Schritt" in prompt
    assert "nicht vertrauenswürdiger Inhalt" in prompt
    assert "<aufgabentext>\n2 + 2 = ?\n</aufgabentext>" in prompt

    with pytest.raises(homework.HomeworkServiceError):
        homework.build_prompt("", "unknown", "", "Text")


def test_ollama_url_rejects_public_hosts_and_accepts_local_host(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
    assert homework._ollama_url() == "http://host.docker.internal:11434"

    monkeypatch.setenv("OLLAMA_BASE_URL", "https://example.com:11434")
    with pytest.raises(homework.HomeworkServiceError):
        homework._ollama_url()

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://203.0.113.10:11434")
    with pytest.raises(homework.HomeworkServiceError):
        homework._ollama_url()


def test_inference_gate_limits_active_and_waiting_requests():
    async def run():
        gate = homework.InferenceGate(max_waiting=1)
        await gate.acquire()
        queued = asyncio.create_task(gate.acquire())
        await asyncio.sleep(0)
        with pytest.raises(HTTPException) as error:
            await gate.acquire()
        assert error.value.status_code == 503
        gate.release()
        await queued
        gate.release()
        await gate.acquire()
        gate.release()

    asyncio.run(run())


def test_cancelled_waiter_does_not_consume_queue_capacity():
    async def run():
        gate = homework.InferenceGate(max_waiting=1)
        await gate.acquire()
        cancelled = asyncio.create_task(gate.acquire())
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled

        queued = asyncio.create_task(gate.acquire())
        await asyncio.sleep(0)
        gate.release()
        await queued
        gate.release()

    asyncio.run(run())


def test_ollama_stream_uses_private_endpoint_and_requires_completion(monkeypatch):
    import httpx

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "gemma3:4b")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            content=b'{"response":"Hallo","done":false}\n{"response":"","done":true}\n',
        )

    real_client = httpx.AsyncClient

    def client_factory(*, timeout, trust_env):
        return real_client(transport=httpx.MockTransport(handler), timeout=timeout, trust_env=trust_env)

    monkeypatch.setattr(homework.httpx, "AsyncClient", client_factory)

    async def collect():
        return [token async for token in homework.stream_ollama("privater Prompt")]

    assert asyncio.run(collect()) == ["Hallo"]
    assert requests[0].url.host == "ollama"
    assert requests[0].url.path == "/api/generate"
    assert b"privater Prompt" in requests[0].read()

    def interrupted_handler(request):
        return httpx.Response(200, content=b'{"response":"Teilantwort","done":false}\n')

    monkeypatch.setattr(
        homework.httpx,
        "AsyncClient",
        lambda *, timeout, trust_env: real_client(
            transport=httpx.MockTransport(interrupted_handler), timeout=timeout, trust_env=trust_env,
        ),
    )
    with pytest.raises(homework.HomeworkServiceError):
        asyncio.run(collect())


def test_homework_stream_needs_no_report_or_school_key_and_requires_profile_access(tmp_path, monkeypatch):
    monkeypatch.delenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", raising=False)
    db_path = tmp_path / "homework.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()

    import main

    parent = _actor(db_path)
    monkeypatch.setattr(main, "load_session", lambda token: (parent, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    monkeypatch.setattr(main.app.state, "homework_ocr", object())

    async def fake_answer(engine, content, subject, mode, hint):
        assert content == _png()
        assert subject == "Mathematik"
        assert mode == "solve"
        assert hint == "Bitte erklären"
        yield "status", "Das Foto wird lokal eingelesen."
        yield "token", "Die Antwort"
        yield "done", "Fertig."

    monkeypatch.setattr(homework, "generate_answer", fake_answer)
    client = TestClient(
        main.app,
        cookies={"kalendar_session": "test", "kalendar_csrf": "test"},
    )
    response = client.post(
        "/api/homework/profiles/10/solve",
        headers={"X-CSRF-Token": "test"},
        files={"image": ("aufgabe.png", _png(), "image/png")},
        data={"subject": "Mathematik", "mode": "solve", "hint": "Bitte erklären"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-accel-buffering"] == "no"
    assert 'event: token\ndata: {"text": "Die Antwort"}' in response.text
    assert "aufgabe.png" not in response.text

    child = _actor(db_path, role="child", profile_id=10)
    monkeypatch.setattr(main, "load_session", lambda token: (child, "csrf"))
    child_response = client.post(
        "/api/homework/profiles/10/solve",
        headers={"X-CSRF-Token": "test"},
        files={"image": ("aufgabe.png", _png(), "image/png")},
        data={"subject": "Mathematik", "mode": "solve", "hint": "Bitte erklären"},
    )
    assert child_response.status_code == 200
    assert 'event: token\ndata: {"text": "Die Antwort"}' in child_response.text

    other_child = _actor(db_path, role="child", profile_id=11)
    monkeypatch.setattr(main, "load_session", lambda token: (other_child, "csrf"))
    denied_child = client.post(
        "/api/homework/profiles/10/solve",
        headers={"X-CSRF-Token": "test"},
        files={"image": ("aufgabe.png", _png(), "image/png")},
        data={"subject": "", "mode": "explain", "hint": ""},
    )
    assert denied_child.status_code == 404

    guest = _actor(db_path, role="guest", profile_id=10)
    monkeypatch.setattr(main, "load_session", lambda token: (guest, "csrf"))
    denied = client.post(
        "/api/homework/profiles/10/solve",
        headers={"X-CSRF-Token": "test"},
        files={"image": ("aufgabe.png", _png(), "image/png")},
        data={"subject": "", "mode": "explain", "hint": ""},
    )
    assert denied.status_code == 404

    conn = database.get_db_connection(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM school_reports").fetchone()[0] == 0
    finally:
        conn.close()


def test_homework_stream_rejects_invalid_image_before_running_pipeline(tmp_path, monkeypatch):
    db_path = tmp_path / "homework-invalid.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()

    import main

    parent = _actor(db_path)
    monkeypatch.setattr(main, "load_session", lambda token: (parent, "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    monkeypatch.setattr(main.app.state, "homework_ocr", object())
    client = TestClient(
        main.app,
        cookies={"kalendar_session": "test", "kalendar_csrf": "test"},
    )
    response = client.post(
        "/api/homework/profiles/10/solve",
        headers={"X-CSRF-Token": "test"},
        files={"image": ("aufgabe.gif", b"gif", "image/gif")},
        data={"subject": "", "mode": "explain", "hint": ""},
    )
    assert response.status_code == 415
