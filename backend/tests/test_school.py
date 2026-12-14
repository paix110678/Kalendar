import asyncio
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

import database
import homework
import ocr
from routers import school
from security import AccountContext


def actor(db_path: Path, role: str, profile_id: int | None):
    return AccountContext(
        id=1, family_id="family", email="test@example.invalid", display_name="Test",
        role=role, profile_id=profile_id, is_platform_admin=False, db_file=db_path,
    )


def test_reports_are_encrypted_and_restricted_to_parents_and_the_child(tmp_path, monkeypatch):
    db_path = tmp_path / "school.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.execute("INSERT INTO users (id, name, role) VALUES (11, 'Sam', 'child_14')")
        conn.commit()
        conn.close()
        parent = actor(db_path, "adult", None)
        child = actor(db_path, "child", 10)
        payload = school.SchoolReportWritePayload(
            title="Halbjahr", school_year=2026, semester=1, school_class="6b", recognized_text="Zeugnistext",
            subjects=[school.SchoolSubject(name="Deutsch", grade="2", goal="Mehr lesen")],
        )
        report = school.create_report(10, payload, parent)
        assert school.list_reports(10, child) == [report]
        assert report["school_class"] == "6b"

        conn = database.get_db_connection()
        stored = conn.execute("SELECT encrypted_data FROM school_reports").fetchone()[0]
        conn.close()
        assert "Deutsch" not in stored and "Zeugnistext" not in stored and "Mehr lesen" not in stored

        for unauthorized in (actor(db_path, "child", 11), actor(db_path, "teen", 11), actor(db_path, "guest", 10)):
            with pytest.raises(HTTPException) as error:
                school.list_reports(10, unauthorized)
            assert error.value.status_code == 404
            with pytest.raises(HTTPException):
                school.update_report(10, report["id"], payload, unauthorized)
            with pytest.raises(HTTPException):
                school.delete_report(10, report["id"], unauthorized)

        updated = school.update_report(
            10, report["id"],
            school.SchoolReportWritePayload(
                title="Halbjahr", school_year=2026, semester=1, school_class="6b", subjects=[
                    school.SchoolSubject(name="Deutsch", grade="2", goal="Täglich lesen")
                ],
            ), child,
        )
        assert school.list_reports(10, parent) == [updated]
        school.delete_report(10, report["id"], child)
        assert school.list_reports(10, parent) == []


def test_legacy_reports_without_new_metadata_are_still_readable(tmp_path, monkeypatch):
    db_path = tmp_path / "school-legacy.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        legacy = school.SchoolReportPayload(
            title="Halbjahr", subjects=[school.SchoolSubject(name="Deutsch", grade="2", goal="Mehr lesen")],
        )
        encrypted = school.private_data_cipher().encrypt(
            legacy.model_dump_json(exclude_none=True).encode("utf-8")
        ).decode("ascii")
        conn.execute("INSERT INTO school_reports (user_id, encrypted_data) VALUES (?, ?)", (10, encrypted))
        conn.commit()
        conn.close()

        report = school.list_reports(10, actor(db_path, "adult", None))[0]
        assert report["title"] == "Halbjahr"
        assert "school_year" not in report
        assert "semester" not in report
        assert "school_class" not in report
        assert report["subjects"][0]["goal"] == "Mehr lesen"


def test_missing_key_fails_closed(tmp_path, monkeypatch):
    db_path = tmp_path / "school-key.sqlite3"
    database.init_db(db_path)
    monkeypatch.delenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", raising=False)
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.commit()
        conn.close()
        with pytest.raises(HTTPException) as error:
            school.create_report(
                10, school.SchoolReportWritePayload(
                    title="Zeugnis",
                    subjects=[school.SchoolSubject(name="Deutsch", grade="2")],
                ),
                actor(db_path, "adult", None),
            )
        assert error.value.status_code == 503


def test_removing_profile_also_removes_its_school_data(tmp_path, monkeypatch):
    db_path = tmp_path / "school-delete.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.commit()
        conn.close()
        school.create_report(
            10, school.SchoolReportWritePayload(
                title="Zeugnis",
                subjects=[school.SchoolSubject(name="Deutsch", grade="2")],
            ),
            actor(db_path, "adult", None),
        )
        conn = database.get_db_connection()
        try:
            database.delete_user_profile_data(conn, 10)
            conn.commit()
            assert conn.execute("SELECT COUNT(*) FROM school_reports").fetchone()[0] == 0
        finally:
            conn.close()


def test_recognition_uses_resized_image_and_requires_authorized_profile(tmp_path, monkeypatch):
    db_path = tmp_path / "school-photo.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    image = io.BytesIO()
    Image.new("RGB", (2400, 1600), "white").save(image, format="PNG")
    original_image = image.getvalue()
    inference_started = asyncio.Event()
    release_inference = asyncio.Event()
    recognized_engine = object()

    class Request:
        app = SimpleNamespace(
            state=SimpleNamespace(homework_ocr=recognized_engine),
        )

        async def stream(self):
            yield original_image

    recognized_images = []
    saved_prompt = "Gespeicherter deutscher Zeugnis-Prompt"
    recognized_json = json.dumps({
        "school_name": "Grundschule Am Park",
        "school_year": "2025/2026",
        "semester": "1. und 2. Halbjahr",
        "subjects": [
            {"name": "Deutsch", "grade": "2"},
            {"name": "Musik", "grade": None},
            {"name": "Kunst", "grade": "---"},
        ],
    })

    async def stream_ollama(prompt, *, json_schema):
        assert saved_prompt in prompt
        assert "<ocr_text>\nGrundschule Am Park\nDeutsch 2\n</ocr_text>" in prompt
        assert json_schema == school.RecognizedSchoolReport.model_json_schema()
        inference_started.set()
        await release_inference.wait()
        yield recognized_json

    async def recognize_columns(engine, image):
        assert engine is recognized_engine
        with Image.open(io.BytesIO(image)) as prepared:
            assert prepared.format == "PNG"
            assert prepared.size == (1600, 1067)
        recognized_images.append(image)
        return "Grundschule Am Park\nDeutsch 2"

    monkeypatch.setattr(school.homework, "recognize_columns", recognize_columns)
    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.execute(
            "UPDATE ai_agents SET system_prompt = ? WHERE id = -1",
            (saved_prompt,),
        )
        conn.commit()
        conn.close()

    async def run():
        with database.use_database_file(db_path):
            accepted = await school.recognize_report(10, Request(), actor(db_path, "child", 10))
            assert accepted.status_code == 202
            accepted_body = json.loads(accepted.body)
            job_id = accepted_body["job_id"]
            assert accepted_body["status"] == "queued"
            queued = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            assert json.loads(queued.body)["status"] == "queued"
            await asyncio.wait_for(asyncio.gather(*list(school._report_recognition_tasks)), timeout=1)
            ocr_complete = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            assert json.loads(ocr_complete.body) == {
                "job_id": job_id,
                "status": "ocr_complete",
                "ocr_text": "Grundschule Am Park\nDeutsch 2",
            }
            assert not inference_started.is_set()

            accepted_ai = await school.analyze_report(10, job_id, actor(db_path, "child", 10))
            assert accepted_ai.status_code == 202
            await asyncio.wait_for(inference_started.wait(), timeout=1)
            processing = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            assert json.loads(processing.body) == {
                "job_id": job_id,
                "status": "processing",
                "ocr_text": "Grundschule Am Park\nDeutsch 2",
            }
            release_inference.set()
            await asyncio.gather(*list(school._report_recognition_tasks))
            complete = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            assert json.loads(complete.body) == {
                "job_id": job_id,
                "status": "complete",
                "result": {
                    "title": "Grundschule Am Park · 1. und 2. Halbjahr · 2025/2026",
                    "subjects": [
                        {"name": "Deutsch", "grade": "2"},
                        {"name": "Musik", "grade": None},
                        {"name": "Kunst", "grade": None},
                    ],
                    "raw_json": recognized_json,
                    "ocr_text": "Grundschule Am Park\nDeutsch 2",
                },
            }
            with pytest.raises(HTTPException) as error:
                await school.recognize_report(10, Request(), actor(db_path, "guest", 10))
            assert error.value.status_code == 404

    asyncio.run(run())
    assert len(recognized_images) == 1


def test_report_image_is_scaled_to_the_target_ocr_resolution():
    source = io.BytesIO()
    Image.new("RGB", (700, 500), "white").save(source, format="PNG")

    prepared = school.prepare_report_image(source.getvalue())

    with Image.open(io.BytesIO(prepared)) as image:
        assert image.format == "PNG"
        assert image.size == (1600, 1143)


def test_report_image_applies_clahe_with_document_parameters(monkeypatch):
    captured = {}

    class Clahe:
        def apply(self, lightness):
            return lightness

    def create_clahe(**kwargs):
        captured.update(kwargs)
        return Clahe()

    monkeypatch.setattr(school.cv2, "createCLAHE", create_clahe)
    source = io.BytesIO()
    Image.new("RGB", (700, 500), "white").save(source, format="PNG")

    school.prepare_report_image(source.getvalue())

    assert captured == {"clipLimit": 3.0, "tileGridSize": (8, 8)}


def test_report_image_applies_background_division_and_erode(monkeypatch):
    captured = {}

    def gaussian_blur(_gray, kernel, sigma):
        captured["blur"] = (kernel, sigma)
        return _gray

    def divide(gray, _blur, scale):
        captured["divide"] = scale
        return gray

    def erode(gray, kernel, iterations):
        captured["erode"] = (kernel.shape, iterations)
        return gray

    monkeypatch.setattr(school.cv2, "GaussianBlur", gaussian_blur)
    monkeypatch.setattr(school.cv2, "divide", divide)
    monkeypatch.setattr(school.cv2, "erode", erode)
    source = io.BytesIO()
    Image.new("RGB", (700, 500), "white").save(source, format="PNG")

    school.prepare_report_image(source.getvalue())

    assert captured == {
        "blur": ((55, 55), 0),
        "divide": 255,
        "erode": ((2, 2), 1),
    }


def test_ai_error_keeps_ocr_text_and_retry_uses_updated_prompt(tmp_path, monkeypatch):
    db_path = tmp_path / "school-ai-retry.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    image = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(image, format="PNG")
    recognized_engine = object()

    class Request:
        app = SimpleNamespace(
            state=SimpleNamespace(homework_ocr=recognized_engine),
        )

        async def stream(self):
            yield image.getvalue()

    async def recognize_columns(_engine, _image):
        return "Grundschule\nDeutsch 2"

    calls = 0
    recognized_json = json.dumps({
        "school_name": "Grundschule",
        "school_year": None,
        "semester": None,
        "subjects": [{"name": "Deutsch", "grade": "2"}],
    })

    async def stream_ollama(prompt, *, json_schema):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise homework.HomeworkServiceError("KI nicht erreichbar")
        assert "Neuer Zeugnis-Prompt" in prompt
        yield recognized_json

    monkeypatch.setattr(school.homework, "recognize_columns", recognize_columns)
    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.commit()
        conn.close()

    async def run():
        with database.use_database_file(db_path):
            accepted = await school.recognize_report(10, Request(), actor(db_path, "child", 10))
            job_id = json.loads(accepted.body)["job_id"]
            await asyncio.gather(*list(school._report_recognition_tasks))

            await school.analyze_report(10, job_id, actor(db_path, "child", 10))
            await asyncio.gather(*list(school._report_recognition_tasks))
            failed = json.loads(
                school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10)).body
            )
            assert failed["status"] == "error"
            assert failed["ocr_text"] == "Grundschule\nDeutsch 2"

            conn = database.get_db_connection()
            conn.execute(
                "UPDATE ai_agents SET system_prompt = ? WHERE id = -1",
                ("Neuer Zeugnis-Prompt",),
            )
            conn.commit()
            conn.close()

            await school.analyze_report(10, job_id, actor(db_path, "child", 10))
            await asyncio.gather(*list(school._report_recognition_tasks))
            complete = json.loads(
                school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10)).body
            )
            assert complete["status"] == "complete"
            assert complete["result"]["ocr_text"] == "Grundschule\nDeutsch 2"

    asyncio.run(run())
    assert calls == 2


def test_recognition_accepts_both_semesters_and_preserves_ungraded_subjects(monkeypatch):
    recognized_json = json.dumps({
        "school_name": None,
        "school_year": None,
        "semester": "1. und 2. Halbjahr",
        "subjects": [
            {"name": "Deutsch", "grade": "3"},
            {"name": "Musik", "grade": None},
            {"name": "Kunst", "grade": "---"},
            {"name": "Mathematik", "grade": ""},
            {"name": "Biologie", "grade": 2},
            {"name": "Physik", "grade": "{4}"},
        ],
    })

    async def stream_ollama(prompt, *, json_schema):
        assert "Übernimm keine Zensur aus einer Nachbarzeile" in prompt
        assert "Im Zweifel ist null richtig" in prompt
        assert "Fach | Wert" in prompt
        assert "echtes JSON null" in prompt
        assert "Oberstufenpunkte 00 bis 15" in prompt
        assert (
            "Rate oder erfinde nichts."
            in json_schema["$defs"]["RecognizedSubject"]["properties"]["grade"]["description"]
        )
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details("Grundschule\nDeutsch 3"))
    assert result == {
        "title": "1. und 2. Halbjahr",
        "subjects": [
            {"name": "Deutsch", "grade": "3"},
            {"name": "Musik", "grade": None},
            {"name": "Kunst", "grade": None},
            {"name": "Mathematik", "grade": None},
            {"name": "Biologie", "grade": "2"},
            {"name": "Physik", "grade": "4"},
        ],
        "raw_json": recognized_json,
    }


def test_recognition_returns_subjects_even_when_all_grades_are_unknown(monkeypatch):
    recognized_json = json.dumps({
        "school_name": "Grundschule",
        "school_year": "2025/2026",
        "semester": "1. Halbjahr",
        "subjects": [{"name": "Musik", "grade": None}],
    })

    async def stream_ollama(prompt, *, json_schema):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details("Grundschule\nMusik"))
    assert result == {
        "title": "Grundschule · 1. Halbjahr · 2025/2026",
        "subjects": [{"name": "Musik", "grade": None}],
        "raw_json": recognized_json,
    }


def test_fixed_grade_validation_rejects_unseen_text():
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "gut"}).grade == "gut"
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "sehr gut"}).grade == "sehr gut"
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "erfundene Zensur"}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "{7}"}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "----"}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "...."}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "0"}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "00"}).grade == "00"
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "15"}).grade == "15"
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": "16"}).grade is None
    assert school.RecognizedSubject.model_validate({"name": "Sport", "grade": 16}).grade is None


def test_recognition_rejects_reports_without_subjects(monkeypatch):
    async def stream_ollama(prompt, *, json_schema):
        yield json.dumps({
            "school_name": "Grundschule",
            "school_year": "2025/2026",
            "semester": "1. Halbjahr",
            "subjects": [],
        })

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with pytest.raises(HTTPException) as error:
        asyncio.run(school.extract_report_details("Grundschule"))
    assert error.value.status_code == 422
    assert "keine Fächer erkannt" in error.value.detail


def test_recognition_requires_at_least_one_title_field(monkeypatch):
    async def stream_ollama(prompt, *, json_schema):
        yield json.dumps({
            "school_name": None,
            "school_year": None,
            "semester": None,
            "subjects": [{"name": "Deutsch", "grade": "2"}],
        })

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with pytest.raises(HTTPException) as error:
        asyncio.run(school.extract_report_details("Deutsch 2"))
    assert error.value.status_code == 422
    assert "Schulname, Halbjahr oder Schuljahr" in error.value.detail


def test_http_access_and_validation_do_not_leak_report_data(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "school-http.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("NOTES_ENCRYPTION_KEY", Fernet.generate_key().decode())
    import main

    conn = database.get_db_connection(db_path)
    conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
    conn.execute("INSERT INTO users (id, name, role) VALUES (11, 'Sam', 'child_14')")
    conn.commit()
    conn.close()
    active_actor = [actor(db_path, "adult", None)]
    monkeypatch.setattr(main, "load_session", lambda token: (active_actor[0], "csrf"))
    monkeypatch.setattr(main, "check_csrf", lambda *args: True)
    client = TestClient(main.app, cookies={"kalendar_session": "test", "kalendar_csrf": "test"})

    response = client.post(
        "/api/school/profiles/10/reports",
        headers={"X-CSRF-Token": "test"},
        json={
            "title": "Zeugnis",
            "recognized_text": "Privater Zeugnistext",
            "subjects": [{"name": "Deutsch", "grade": "2"}],
        },
    )
    assert response.status_code == 201
    assert response.json()["title"] == "Zeugnis"
    assert "school_year" not in response.json()
    assert "semester" not in response.json()
    assert "school_class" not in response.json()
    active_actor[0] = actor(db_path, "child", 11)
    assert client.get("/api/school/profiles/10/reports").status_code == 404
    active_actor[0] = actor(db_path, "child", 10)
    assert client.get("/api/school/profiles/10/reports").json()[0]["title"] == "Zeugnis"

    invalid = client.post(
        "/api/school/profiles/10/reports",
        headers={"X-CSRF-Token": "test"},
        json={
            "title": "",
            "recognized_text": "Privater Zeugnistext",
            "subjects": [{"name": "Deutsch", "grade": "2"}],
        },
    )
    assert invalid.status_code == 422
    assert "Privater Zeugnistext" not in invalid.text
    assert "Privater Zeugnistext" not in capsys.readouterr().out

    missing_grade = client.post(
        "/api/school/profiles/10/reports",
        headers={"X-CSRF-Token": "test"},
        json={
            "title": "Zeugnis",
            "subjects": [{"name": "Deutsch", "grade": ""}],
        },
    )
    assert missing_grade.status_code == 422
