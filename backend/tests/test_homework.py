import asyncio
import base64
import io
import json
import logging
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


def _png(width: int = 20, height: int = 10) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, format="PNG")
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


def test_create_ocr_engine_uses_document_detection_parameters(monkeypatch):
    captured = {}

    class Engine:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setitem(sys.modules, "paddleocr", SimpleNamespace(PaddleOCR=Engine))
    homework.create_ocr_engine()

    assert captured["lang"] == "german"
    assert captured["use_angle_cls"] is True
    assert captured["det_limit_side_len"] == 1920
    assert captured["det_db_thresh"] == 0.1
    assert captured["det_db_box_thresh"] == 0.15
    assert captured["det_db_unclip_ratio"] == 2.2


def test_detector_preprocessing_uses_document_clahe_and_erode(monkeypatch):
    captured = {}

    class Clahe:
        def apply(self, lightness):
            return lightness

    def create_clahe(**kwargs):
        captured["clahe"] = kwargs
        return Clahe()

    def gaussian_blur(_gray, kernel, sigma):
        captured["blur"] = (kernel, sigma)
        return _gray

    def divide(gray, _blur, scale):
        captured["divide"] = scale
        return gray

    def erode(gray, kernel, iterations):
        captured["erode"] = (kernel.shape, iterations)
        return gray

    monkeypatch.setattr(homework.cv2, "createCLAHE", create_clahe)
    monkeypatch.setattr(homework.cv2, "GaussianBlur", gaussian_blur)
    monkeypatch.setattr(homework.cv2, "divide", divide)
    monkeypatch.setattr(homework.cv2, "erode", erode)

    homework._prepare_detector_image(
        __import__("numpy").asarray(Image.new("RGB", (20, 10), "white")),
    )

    assert captured["clahe"] == {"clipLimit": 3.0, "tileGridSize": (8, 8)}
    assert captured["blur"] == ((55, 55), 0)
    assert captured["divide"] == 255
    assert captured["erode"] == ((2, 2), 1)


def test_recognizer_crop_uses_soft_clahe_without_erode(monkeypatch):
    captured = {}

    class Clahe:
        def apply(self, gray):
            return gray

    def create_clahe(**kwargs):
        captured["clahe"] = kwargs
        return Clahe()

    def gaussian_blur(_gray, kernel, sigma):
        captured["blur"] = (kernel, sigma)
        return _gray

    def divide(gray, _blur, scale):
        captured["divide"] = scale
        return gray

    monkeypatch.setattr(homework.cv2, "createCLAHE", create_clahe)
    monkeypatch.setattr(homework.cv2, "GaussianBlur", gaussian_blur)
    monkeypatch.setattr(homework.cv2, "divide", divide)
    monkeypatch.setattr(
        homework.cv2,
        "threshold",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("Recognizer-Crop darf nicht binär thresholden.")
        ),
    )
    crop = __import__("numpy").asarray(Image.new("RGB", (20, 10), "white"))

    homework._prepare_recognizer_crop(crop)

    assert captured == {
        "blur": ((31, 31), 0),
        "divide": 255,
        "clahe": {"clipLimit": 2.0, "tileGridSize": (4, 4)},
    }


def test_ocr_sorts_blocks_by_columns_and_reading_order(monkeypatch):
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[]]
            return [[
                ([(55, 0), (80, 0), (80, 10), (55, 10)], ("Rechts oben", 0.99)),
                ([(5, 20), (30, 20), (30, 30), (5, 30)], ("Links unten", 0.98)),
                ([(5, 0), (30, 0), (30, 10), (5, 10)], ("Links oben", 0.97)),
                ([(55, 20), (80, 20), (80, 30), (55, 30)], ("Rechts unten", 0.96)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png(100, 100)) == (
        "Links oben\nLinks unten\nRechts oben\nRechts unten"
    )


def test_ocr_detects_one_column_and_groups_a_grade_on_the_same_line(monkeypatch):
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[]]
            return [[
                ([(0, 0), (6, 0), (6, 2), (0, 2)], ("Deutsch", 0.99)),
                ([(12, 0), (18, 0), (18, 2), (12, 2)], ("3", 0.35)),
                ([(0, 4), (6, 4), (6, 6), (0, 6)], ("Musik", 0.98)),
                ([(12, 4), (18, 4), (18, 6), (12, 6)], ("----", 0.35)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png()) == (
        "Deutsch: 3\nMusik: ----"
    )


def test_ocr_falls_back_to_recognizer_for_missing_grades(caplog):
    caplog.set_level(logging.INFO)
    class Engine:
        def __init__(self):
            self.fallback_texts = iter(["3", "2", "1", "----"])

        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[(next(self.fallback_texts), 0.99)]]
            return [[
                ([(5, 0), (30, 0), (30, 10), (5, 10)], ("Deutsch........", 0.99)),
                ([(55, 0), (80, 0), (80, 10), (55, 10)], ("Mathematik........", 0.99)),
                ([(5, 20), (30, 20), (30, 30), (5, 30)], ("Musik", 0.98)),
                ([(55, 20), (80, 20), (80, 30), (55, 30)], ("Sport", 0.98)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png(100, 100)) == (
        "Deutsch: 3\nMusik: 1\nMathematik: 2\nSport: ----"
    )
    assert "OCR-Fallback Fach='Deutsch' Crop=(38,0,41,13)" in caplog.text
    assert "OCR-Fallback Fach='Mathematik' Crop=(90,0,98,13)" in caplog.text
    assert "Ergebnis=" in caplog.text
    assert "Prüfe Fach 'Deutsch' (has_grade=False, split_x=45.0)" in caplog.text


def test_ocr_filters_dots_but_keeps_digits_and_dashes(monkeypatch):
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[]]
            return [[
                ([(0, 0), (2, 0), (2, 1), (0, 1)], ("........", 0.99)),
                ([(0, 2), (2, 2), (2, 3), (0, 3)], ("2", 0.35)),
                ([(0, 4), (2, 4), (2, 5), (0, 5)], ("----", 0.1)),
                ([(0, 6), (2, 6), (2, 7), (0, 7)], ("Fach", 0.34)),
                ([(0, 8), (2, 8), (2, 9), (0, 9)], ("Deutsch", 0.99)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png()) == "2\n----\nDeutsch"


def test_ocr_fallback_ignores_empty_recognizer_result():
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[]]
            return [[
                ([(5, 0), (30, 0), (30, 10), (5, 10)], ("Deutsch........", 0.99)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png(100, 100)) == "Deutsch"


def test_recognizer_text_handles_flat_and_boxed_results():
    assert homework._extract_recognizer_text(("3", 0.99)) == "3"
    assert homework._extract_recognizer_text([[(0, 0), (1, 1)], ("2", 0.98)]) == "2"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Kunst", True),
        ("Textiles Gestalten", True),
        ("Darstellendes Spiel", True),
        ("PFLICHTUNTERRICHT", False),
        ("Schuljahr 2025/2026", False),
        ("Versäumte Unterrichtstage: 2", False),
        ("Im Fach Biologie wird viel gelernt", False),
        ("AB", False),
        ("A" * 31, False),
    ],
)
def test_subject_name_filter_uses_general_layout_rules(text, expected):
    assert homework._is_subject_name(text) is expected


def test_has_grade_block_requires_strict_same_column_position():
    subject = (True, 5, 15, 10, "Deutsch", 5, 30, 0, 10, "Deutsch")
    blocks = [
        subject,
        (False, 5, 55, 10, "3", 55, 60, 0, 10, "3"),
        (True, 5, 35, 10, "3", 35, 40, 0, 10, "3"),
    ]

    assert homework._has_grade_block(subject, blocks, 50, 100) is True

    blocks[2] = (True, 5, 35, 10, "PFLICHTUNTERRICHT", 35, 60, 0, 10, "PFLICHTUNTERRICHT")
    assert homework._has_grade_block(subject, blocks, 50, 100) is False

    blocks[2] = (True, 5, 20, 10, "3", 20, 25, 0, 10, "3")
    assert homework._has_grade_block(subject, blocks, 50, 100) is False

    blocks[2] = (True, 25, 35, 10, "3", 35, 40, 0, 10, "3")
    assert homework._has_grade_block(subject, blocks, 50, 100) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("|3|", "3"),
        ("[1]", "1"),
        ("3]", "3"),
        ("1)", "1"),
        ("—", "-"),
        ("–_", "-"),
    ],
)
def test_recognizer_crop_cleans_frame_artifacts_and_returns_raw_text(raw, expected):
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            return [[(raw, 0.99)]]

    subject = (True, 5, 15, 10, "Deutsch", 10, 60, 0, 10, "Deutsch")
    image = __import__("numpy").zeros((100, 200, 3), dtype="uint8")

    result = homework._recognize_grade_crop(
        Engine(),
        image,
        subject,
        100,
        200,
        100,
    )

    assert result[0] == expected


def test_recognizer_crop_rejects_unrecognized_nonempty_text():
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            return [[("[Rahmen]", 0.99)]]

    subject = (True, 5, 15, 10, "Deutsch", 10, 60, 0, 10, "Deutsch")
    image = __import__("numpy").zeros((100, 200, 3), dtype="uint8")

    result = homework._recognize_grade_crop(
        Engine(),
        image,
        subject,
        100,
        200,
        100,
    )

    assert result is None


def test_ocr_fallback_does_not_swallow_recognizer_errors():
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                raise RuntimeError("Recognizer fehlgeschlagen")
            return [[
                ([(5, 0), (30, 0), (30, 10), (5, 10)], ("Deutsch........", 0.99)),
            ]]

    with pytest.raises(RuntimeError, match="Recognizer fehlgeschlagen"):
        homework._recognize_columns_sync(Engine(), _png(100, 100))


def test_ocr_fallback_is_independent_of_heading_position(caplog):
    caplog.set_level(logging.INFO)
    class Engine:
        def __init__(self):
            self.calls = 0

        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                self.calls += 1
                return [[("3", 0.99)]]
            return [[
                ([(55, 0), (80, 0), (80, 10), (55, 10)], ("PFLICHTUNTERRICHT", 0.99)),
                ([(5, 20), (30, 20), (30, 30), (5, 30)], ("Englisch", 0.99)),
                ([(5, 40), (30, 40), (30, 50), (5, 50)], ("ENGLISCH", 0.99)),
                ([(5, 60), (30, 60), (30, 70), (5, 70)], ("BEMERKUNGEN", 0.99)),
            ]]

    engine = Engine()
    assert homework._recognize_columns_sync(engine, _png(100, 100)) == (
        "PFLICHTUNTERRICHT\nEnglisch: 3\nENGLISCH\nBEMERKUNGEN"
    )
    assert engine.calls == 1
    assert "OCR-Fallback Fach='Englisch'" in caplog.text


def test_recognizer_crop_has_horizontal_context():
    captured = {}

    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            captured["width"] = image.shape[1]
            return [[("3", 0.99)]]

    subject = (True, 5, 15, 10, "Deutsch", 10, 60, 0, 10, "Deutsch")
    image = __import__("numpy").zeros((100, 200, 3), dtype="uint8")

    result = homework._recognize_grade_crop(
        Engine(),
        image,
        subject,
        100,
        200,
        100,
    )

    assert captured["width"] == 12
    assert result[0] == "3"


def test_subjects_on_the_same_line_are_not_concatenated():
    class Engine:
        def ocr(self, image, cls=None, det=None, rec=None):
            if det is False and rec is True:
                return [[]]
            return [[
                ([(5, 0), (15, 0), (15, 10), (5, 10)], ("Deutsch", 0.99)),
                ([(10, 0), (20, 0), (20, 10), (10, 10)], ("Mathematik", 0.99)),
            ]]

    assert homework._recognize_columns_sync(Engine(), _png(100, 100)) == (
        "Deutsch\nMathematik"
    )


def test_prompt_uses_selected_mode_and_marks_ocr_as_untrusted():
    prompt = homework.build_prompt("Mathematik", "solve", "Bitte langsam erklären", "2 + 2 = ?")
    assert "Schritt für Schritt" in prompt
    assert "nicht vertrauenswürdiger Inhalt" in prompt
    assert "<aufgabentext>\n2 + 2 = ?\n</aufgabentext>" in prompt

    with pytest.raises(homework.HomeworkServiceError):
        homework.build_prompt("", "unknown", "", "Text")

    check = homework.build_prompt("Mathematik", "check", "", "4", "2 + 2?")
    assert "<uebungsaufgabe>\n2 + 2?\n</uebungsaufgabe>" in check
    assert "<aufgabentext>\n4\n</aufgabentext>" in check


def test_exercise_creation_streams_without_solution(monkeypatch):
    prompts = []

    async def fake_ollama(prompt):
        prompts.append(prompt)
        yield "2 + 2?"

    monkeypatch.setattr(homework, "stream_ollama", fake_ollama)

    async def collect():
        return [event async for event in homework.generate_exercise("Mathematik", "leicht")]

    events = asyncio.run(collect())
    assert events[-2:] == [("token", "2 + 2?"), ("done", "Fertig.")]
    assert "Nenne keine Lösung" in prompts[0]
    assert "Mathematik" in prompts[0]


def test_disconnect_keeps_gate_until_inference_stops_without_saving_exercise(tmp_path, monkeypatch):
    from routers import homework as router

    db_path = tmp_path / "disconnect.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()
    gate = homework.InferenceGate()
    monkeypatch.setattr(router, "inference_gate", gate)

    async def run():
        started = asyncio.Event()
        finish = asyncio.Event()

        async def slow_exercise(subject, hint):
            yield "status", "Die KI arbeitet."
            started.set()
            await finish.wait()
            yield "token", "Eine Aufgabe"
            yield "done", "Fertig."

        monkeypatch.setattr(homework, "generate_exercise", slow_exercise)
        with database.use_database_file(db_path):
            response = await router.create_exercise(10, router.ExerciseRequest(subject="Mathe"), _actor(db_path))
        iterator = response.body_iterator
        assert "Die KI arbeitet" in await anext(iterator)
        await started.wait()
        await iterator.aclose()
        assert gate._semaphore.locked()
        finish.set()
        await asyncio.gather(*list(router._inference_tasks))
        assert not gate._semaphore.locked()

    asyncio.run(run())
    conn = database.get_db_connection(db_path)
    assert conn.execute("SELECT COUNT(*) FROM homework_exercises").fetchone()[0] == 0
    conn.close()


def test_exercise_stream_sends_heartbeats_while_inference_is_silent(tmp_path, monkeypatch):
    from routers import homework as router

    db_path = tmp_path / "exercise-heartbeat.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()
    gate = homework.InferenceGate()
    monkeypatch.setattr(router, "inference_gate", gate)
    monkeypatch.setattr(router, "STREAM_HEARTBEAT_SECONDS", 0.01)

    async def run():
        finish = asyncio.Event()

        async def silent_exercise(subject, hint):
            yield "status", "Die lokale KI arbeitet."
            await finish.wait()
            yield "done", "Fertig."

        monkeypatch.setattr(homework, "generate_exercise", silent_exercise)
        with database.use_database_file(db_path):
            response = await router.create_exercise(
                10, router.ExerciseRequest(subject="Mathe"), _actor(db_path),
            )
        iterator = response.body_iterator
        assert "Die lokale KI arbeitet" in await anext(iterator)
        assert await anext(iterator) == ": keepalive\n\n"
        await iterator.aclose()
        finish.set()
        await asyncio.gather(*list(router._inference_tasks))

    asyncio.run(run())
    assert not gate._semaphore.locked()


def test_exercise_endpoint_requires_access_and_subject(tmp_path, monkeypatch):
    db_path = tmp_path / "exercise.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()
    import main
    monkeypatch.setattr(main, "load_session", lambda token: (_actor(db_path), "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)

    async def fake_exercise(subject, hint):
        assert subject == "Mathematik"
        yield "token", "2 + 2?"
        yield "done", "Fertig."

    monkeypatch.setattr(homework, "generate_exercise", fake_exercise)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    response = client.post("/api/homework/profiles/10/exercise", headers=headers, json={"subject": "Mathematik"})
    assert response.status_code == 200
    assert 'event: token\ndata: {"text": "2 + 2?"}' in response.text
    assert 'event: done\ndata: {"text": "1"}' in response.text
    saved = client.get("/api/homework/profiles/10/exercises").json()
    assert saved[0]["exercise"] == "2 + 2?"
    conn = database.get_db_connection(db_path)
    assert "2 + 2" not in conn.execute("SELECT encrypted_data FROM homework_exercises").fetchone()[0]
    conn.close()
    assert client.post("/api/homework/profiles/10/exercise", headers=headers, json={"subject": " "}).status_code == 422
    monkeypatch.setattr(main, "load_session", lambda token: (_actor(db_path, role="guest"), "csrf"))
    assert client.post("/api/homework/profiles/10/exercise", headers=headers, json={"subject": "Mathematik"}).status_code == 404


def test_check_sends_exercise_and_solution_to_ocr_pipeline(tmp_path, monkeypatch):
    db_path = tmp_path / "check.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.commit()
    conn.close()
    import main
    from routers import homework as homework_router
    conn = database.get_db_connection(db_path)
    conn.execute(
        "INSERT INTO homework_exercises (id, user_id, encrypted_data) VALUES (?, ?, ?)",
        (1, 10, homework_router._encrypt({"subject": "Mathematik", "hint": "", "exercise": "2 + 2?"})),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(main, "load_session", lambda token: (_actor(db_path), "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    monkeypatch.setattr(main.app.state, "homework_ocr", object())
    prompts = []

    async def recognize(engine, content):
        assert content == _png()
        return "4"

    async def stream(prompt, *, json_mode=False):
        assert json_mode
        prompts.append(prompt)
        yield '{"percent": 100, "weaknesses": "Keine", "tips": "Weiter so", "explanation": "2 + 2 ist 4."}'

    monkeypatch.setattr(homework, "recognize", recognize)
    monkeypatch.setattr(homework, "stream_ollama", stream)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})
    headers = {"X-CSRF-Token": "test"}
    files = {"image": ("loesung.png", _png(), "image/png")}
    data = {"subject": "Mathematik", "mode": "check", "hint": "", "exercise": "1"}
    response = client.post("/api/homework/profiles/10/solve", headers=headers, files=files, data=data)
    assert response.status_code == 200
    assert 'event: done' in response.text
    assert "2 + 2?" in prompts[0]
    assert "Erkannte Lösung:\n4" in prompts[0]
    again = client.post("/api/homework/profiles/10/solve", headers=headers, files=files, data=data)
    assert 'event: done' in again.text
    saved = client.get("/api/homework/profiles/10/exercises").json()
    assert saved[0]["exercise"] == "2 + 2?"
    assert [attempt["percent"] for attempt in saved[0]["attempts"]] == [100, 100]
    conn = database.get_db_connection(db_path)
    encrypted = conn.execute("SELECT encrypted_data FROM homework_attempts").fetchone()[0]
    assert "Weiter so" not in encrypted
    conn.close()
    monkeypatch.setattr(main, "load_session", lambda token: (_actor(db_path, role="child", profile_id=11), "csrf"))
    assert client.get("/api/homework/profiles/10/exercises").status_code == 404
    assert client.delete("/api/homework/profiles/10/exercises/1", headers=headers).status_code == 404
    monkeypatch.setattr(main, "load_session", lambda token: (_actor(db_path), "csrf"))

    async def invalid_stream(prompt, *, json_mode=False):
        yield '{"percent": 101, "weaknesses": "x", "tips": "y", "explanation": "z"}'

    monkeypatch.setattr(homework, "stream_ollama", invalid_stream)
    invalid = client.post("/api/homework/profiles/10/solve", headers=headers, files=files, data=data)
    assert "event: error" in invalid.text
    assert len(client.get("/api/homework/profiles/10/exercises").json()[0]["attempts"]) == 2

    async def uncertain_stream(prompt, *, json_mode=False):
        yield '{"percent": null, "weaknesses": "Nicht lesbar", "tips": "Foto wiederholen", "explanation": "Text fehlt"}'

    monkeypatch.setattr(homework, "stream_ollama", uncertain_stream)
    uncertain = client.post("/api/homework/profiles/10/solve", headers=headers, files=files, data=data)
    assert "event: done" in uncertain.text
    assert client.get("/api/homework/profiles/10/exercises").json()[0]["attempts"][0]["percent"] is None
    assert client.delete("/api/homework/profiles/10/exercises/1", headers=headers).status_code == 204
    conn = database.get_db_connection(db_path)
    assert conn.execute("SELECT COUNT(*) FROM homework_attempts").fetchone()[0] == 0
    conn.close()
    data["exercise"] = ""
    assert client.post("/api/homework/profiles/10/solve", headers=headers, files=files, data=data).status_code == 422


def test_deleting_profile_removes_exercises_and_attempts(tmp_path):
    db_path = tmp_path / "homework-delete.sqlite3"
    database.init_db(db_path)
    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.execute("INSERT INTO homework_exercises (id, user_id, encrypted_data) VALUES (1, 10, 'encrypted')")
    conn.execute("INSERT INTO homework_attempts (exercise_id, encrypted_data) VALUES (1, 'encrypted')")
    database.delete_user_profile_data(conn, 10)
    assert conn.execute("SELECT COUNT(*) FROM homework_exercises").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM homework_attempts").fetchone()[0] == 0
    conn.close()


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
    monkeypatch.setenv("OLLAMA_MODEL", "gemma3:4b-it-q4_K_M")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            content=(
                b'{"response":"Hallo","done":false}\n'
                b'{"response":"","done":true,"total_duration":2000000000,'
                b'"load_duration":400000000,"prompt_eval_duration":500000000,'
                b'"prompt_eval_count":80,"eval_duration":1000000000,"eval_count":20}\n'
            ),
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
    schema = {"type": "object", "additionalProperties": False}

    async def collect_image():
        return [token async for token in homework.stream_ollama(
            "scan", image=b"bild", json_schema=schema, keep_alive="2m",
        )]

    assert asyncio.run(collect_image()) == ["Hallo"]
    payload = json.loads(requests[1].read())
    assert payload["images"] == [base64.b64encode(b"bild").decode("ascii")]
    assert payload["format"] == schema
    assert payload["model"] == "granite3.2-vision"
    assert payload["keep_alive"] == "2m"

    options = {
        "num_thread": 4,
        "num_ctx": 4096,
        "num_batch": 128,
        "num_predict": 200,
        "temperature": 0.1,
        "repeat_penalty": 1.15,
    }
    ollama_metrics = {}

    async def collect_certificate_image():
        return [token async for token in homework.stream_ollama(
            "zeugnis", json_mode=True, image=b"bild", keep_alive="2m", options=options,
            on_metrics=ollama_metrics.update,
        )]

    assert asyncio.run(collect_certificate_image()) == ["Hallo"]
    certificate_payload = json.loads(requests[2].read())
    assert certificate_payload["format"] == "json"
    assert certificate_payload["keep_alive"] == "2m"
    assert certificate_payload["options"] == options
    assert certificate_payload["model"] == "granite3.2-vision"
    assert ollama_metrics == {
        "total_duration": 2_000_000_000,
        "load_duration": 400_000_000,
        "prompt_eval_duration": 500_000_000,
        "prompt_eval_count": 80,
        "eval_duration": 1_000_000_000,
        "eval_count": 20,
    }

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


@pytest.mark.parametrize(
    ("status_code", "error_message", "expected_detail"),
    [
        (
            400,
            "request (2544 tokens) exceeds the available context size (2048 tokens), try increasing it",
            "kleineren Bildausschnitt",
        ),
        (404, "model 'granite3.2-vision' not found", "Modell wurde nicht gefunden"),
        (503, "runner unavailable", "internen Fehler"),
    ],
)
def test_ollama_http_errors_are_reported_clearly(monkeypatch, status_code, error_message, expected_detail):
    import httpx

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    real_client = httpx.AsyncClient

    def handler(request):
        return httpx.Response(status_code, json={"error": error_message})

    monkeypatch.setattr(
        homework.httpx,
        "AsyncClient",
        lambda *, timeout, trust_env: real_client(
            transport=httpx.MockTransport(handler), timeout=timeout, trust_env=trust_env,
        ),
    )

    async def collect():
        return [token async for token in homework.stream_ollama("privater Prompt")]

    with pytest.raises(homework.HomeworkServiceError) as error:
        asyncio.run(collect())
    assert expected_detail in error.value.detail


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
