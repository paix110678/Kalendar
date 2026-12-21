import asyncio
import io
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

import database
import ocr
from routers import school
from security import AccountContext
from zeugnis_ocr.bild_analyse import extrahiere_zeilen_schnipsel


def actor(db_path: Path, role: str, profile_id: int | None):
    return AccountContext(
        id=1, family_id="family", email="test@example.invalid", display_name="Test",
        role=role, profile_id=profile_id, is_platform_admin=False, db_file=db_path,
    )


def valid_report_image() -> bytes:
    image = io.BytesIO()
    Image.new("L", (896, 896), 255).save(image, format="PNG")
    return image.getvalue()


def test_cpu_temperature_returns_celsius_or_none_when_unavailable(monkeypatch):
    monkeypatch.setattr(school.Path, "read_text", lambda self, encoding: "81250")
    assert school._cpu_temperature_c() == 81.25

    def missing_temperature_file(self, encoding):
        raise FileNotFoundError

    monkeypatch.setattr(school.Path, "read_text", missing_temperature_file)
    assert school._cpu_temperature_c() is None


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


def test_recognition_uses_configured_model_and_requires_authorized_profile(tmp_path, monkeypatch):
    db_path = tmp_path / "school-photo.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    image = io.BytesIO()
    Image.new("RGB", (2400, 1600), "white").save(image, format="PNG")
    original_image = image.getvalue()

    class Request:
        async def stream(self):
            yield original_image

    recognized_images = []
    saved_prompt = "Gespeicherter deutscher Zeugnis-Prompt"
    recognized_json = json.dumps({"Deutsch": "2", "Kunst": "---"})
    before_system = {
        "cpu_percent": 20.0,
        "cpu_temp_c": 72.0,
        "ram_total_mb": 8192.0,
        "ram_used_mb": 4096.0,
        "ram_available_mb": 4096.0,
        "swap_used_mb": 10.0,
    }
    after_system = {
        "cpu_percent": 85.0,
        "cpu_temp_c": 82.0,
        "ram_total_mb": 8192.0,
        "ram_used_mb": 6200.0,
        "ram_available_mb": 1992.0,
        "swap_used_mb": 250.0,
    }
    system_snapshots = iter((before_system, after_system))
    monkeypatch.setattr(school, "collect_system_metrics", lambda: next(system_snapshots))
    monkeypatch.setenv("OLLAMA_MODEL", "gemma3:4b-it-q4_K_M")
    response_metrics = {
        "total_duration": 2_000_000_000,
        "load_duration": 400_000_000,
        "prompt_eval_duration": 500_000_000,
        "prompt_eval_count": 80,
        "eval_duration": 1_000_000_000,
        "eval_count": 20,
    }

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        assert saved_prompt in prompt
        assert "beigefügte Zeugnisfoto" in prompt
        assert "Omit subjects that have no grade or are empty." in prompt
        assert json_schema is None
        assert json_mode is True
        assert keep_alive == "2m"
        assert options == {
            "num_thread": 4,
            "num_ctx": 4096,
            "num_predict": 300,
            "temperature": 0.1,
            "repeat_penalty": 1.15,
        }
        with Image.open(io.BytesIO(image)) as prepared_image:
            assert prepared_image.size == (600, 400)
            assert prepared_image.mode == "L"
        recognized_images.append(image)
        assert on_metrics is not None
        on_metrics(response_metrics)
        yield recognized_json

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
            accepted = await school.recognize_report(
                10, Request(), actor(db_path, "child", 10), method="ai",
            )
            assert accepted.status_code == 202
            accepted_body = json.loads(accepted.body)
            job_id = accepted_body["job_id"]
            assert accepted_body["status"] == "queued"
            queued = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            assert json.loads(queued.body)["status"] == "queued"
            await asyncio.gather(*list(school._report_recognition_tasks))
            complete = school.get_report_recognition_job(10, job_id, actor(db_path, "child", 10))
            completed_body = json.loads(complete.body)
            assert completed_body["job_id"] == job_id
            assert completed_body["status"] == "complete"
            result = completed_body["result"]
            assert result["title"] is None
            assert result["subjects"] == [{"name": "Deutsch", "grade": "2"}]
            assert result["raw_json"] == recognized_json
            assert result["duration_ms"] == pytest.approx(0, abs=2000)
            telemetry = result["telemetry"]
            assert telemetry["total_backend_duration_s"] >= 0
            assert telemetry["image_prep_duration_s"] >= 0
            assert telemetry["ollama_total_s"] == 2.0
            assert telemetry["ollama_model_load_s"] == 0.4
            assert telemetry["ollama_vision_prompt_eval_s"] == 0.5
            assert telemetry["prompt_eval_count"] == 80
            assert telemetry["ollama_text_gen_s"] == 1.0
            assert telemetry["eval_count"] == 20
            assert telemetry["tokens_per_second"] == 20.0
            assert telemetry["system_before"] == before_system
            assert telemetry["system_after"] == after_system
            assert telemetry["image_dimensions"]["width_px"] == 600
            assert telemetry["image_dimensions"]["height_px"] == 400
            assert telemetry["image_dimensions"]["size_kb"] > 0
            assert telemetry["model"] == "qwen2.5vl:3b"
            assert telemetry["options"] == school.REPORT_OLLAMA_OPTIONS
            with pytest.raises(HTTPException) as error:
                await school.recognize_report(10, Request(), actor(db_path, "guest", 10))
            assert error.value.status_code == 404

    asyncio.run(run())
    assert len(recognized_images) == 1


def test_recognition_defaults_to_ocr_and_passes_uploaded_crop(tmp_path, monkeypatch):
    db_path = tmp_path / "school-ocr-default.sqlite3"
    database.init_db(db_path)
    monkeypatch.setenv("KALENDAR_SCHOOL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    image = valid_report_image()

    class Request:
        async def stream(self):
            yield image

    received_images = []
    ocr_json = json.dumps([{"fach": "Deutsch", "note": "2"}])

    def recognize(cropped_image):
        received_images.append(cropped_image)
        return ocr_json

    monkeypatch.setattr(school, "zeugnis_auslesen_json", recognize)
    with database.use_database_file(db_path):
        conn = database.get_db_connection()
        conn.execute("INSERT INTO users (id, name, role) VALUES (10, 'Alex', 'child_10')")
        conn.commit()
        conn.close()

    async def run():
        with database.use_database_file(db_path):
            accepted = await school.recognize_report(
                10, Request(), actor(db_path, "child", 10),
            )
            accepted_body = json.loads(accepted.body)
            await asyncio.gather(*list(school._report_recognition_tasks))
            completed = school.get_report_recognition_job(
                10, accepted_body["job_id"], actor(db_path, "child", 10),
            )
            return json.loads(completed.body)

    result = asyncio.run(run())

    assert received_images == [image]
    assert result["status"] == "complete"
    assert result["result"]["subjects"] == [{"name": "Deutsch", "grade": "2"}]


def test_report_image_is_kept_in_memory():
    source = io.BytesIO()
    Image.new("RGB", (1200, 600), "black").save(source, format="PNG")

    prepared = school.prepare_report_image(source.getvalue())

    with Image.open(io.BytesIO(prepared)) as image:
        assert image.size == (600, 300)
        assert image.mode == "L"
        assert image.getpixel((0, 0)) == 0
        assert image.getpixel((300, 150)) == 0


def test_report_image_binarizes_at_threshold_140():
    source = io.BytesIO()
    image = Image.new("L", (2, 2))
    image.putdata([0, 140, 141, 255])
    image.save(source, format="PNG")

    prepared = school.prepare_report_image(source.getvalue())

    with Image.open(io.BytesIO(prepared)) as result:
        assert result.mode == "L"
        assert [
            result.getpixel((x, y))
            for y in range(2)
            for x in range(2)
        ] == [0, 0, 255, 255]


def test_ocr_extracts_subjects_with_and_without_grades(monkeypatch):
    received_images = []
    ocr_json = json.dumps([
        {"fach": "Deutsch", "note": "3"},
        {"fach": "Mathematik", "note": None},
        {"fach": "Englisch", "note": "2+"},
    ])

    def recognize(image):
        received_images.append(image)
        return ocr_json

    monkeypatch.setattr(school, "zeugnis_auslesen_json", recognize)

    result = asyncio.run(school.extract_report_details_ocr(b"cropped report"))

    assert received_images == [b"cropped report"]
    assert result["subjects"] == [
        {"name": "Deutsch", "grade": "3"},
        {"name": "Mathematik", "grade": None},
        {"name": "Englisch", "grade": "2+"},
    ]
    assert result["raw_json"] == ocr_json
    assert "telemetry" not in result


def test_ocr_extract_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(school, "zeugnis_auslesen_json", lambda _image: '{"fach":')

    with pytest.raises(HTTPException) as error:
        asyncio.run(school.extract_report_details_ocr(b"cropped report"))

    assert error.value.status_code == 502


def test_ocr_json_wrapper_serializes_library_rows(monkeypatch):
    from zeugnis_ocr import extractor, zeugnis_auslesen_json

    monkeypatch.setattr(
        extractor,
        "zeugnis_auslesen",
        lambda _image: [{"fach": "Deutsch", "note": "3"}],
    )

    assert json.loads(zeugnis_auslesen_json(b"cropped report")) == [
        {"fach": "Deutsch", "note": "3"},
    ]


def test_ocr_segments_subject_and_grade_from_same_table_row(monkeypatch):
    image = np.full((420, 620), 255, dtype=np.uint8)
    for y in (70, 170, 270, 370):
        cv2.line(image, (15, y), (605, y), 190, 2)
    for subject, grade, y in (
        ("Deutsch", "3", 135),
        ("Mathematik", "2", 235),
        ("Englisch", "4", 335),
    ):
        cv2.putText(
            image, subject, (40, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 2, cv2.LINE_AA,
        )
        cv2.putText(
            image, grade, (500, y), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 2, cv2.LINE_AA,
        )
    encoded, buffer = cv2.imencode(".png", image)
    assert encoded

    subject_crops, grade_crops, _ = extrahiere_zeilen_schnipsel(buffer.tobytes())

    assert len(subject_crops) == len(grade_crops) == 3
    assert all(np.any(cv2.bitwise_not(crop) > 0) for crop in subject_crops)
    assert all(np.any(cv2.bitwise_not(crop) > 0) for crop in grade_crops)

    from zeugnis_ocr import extractor, zeugnis_auslesen_json

    monkeypatch.setattr(
        extractor,
        "_ocr_auf_sammelbild",
        lambda _image: "Deutsch\nMathematik\nEnglisch",
    )
    assert json.loads(zeugnis_auslesen_json(buffer.tobytes())) == [
        {"fach": "Deutsch", "note": "3"},
        {"fach": "Mathematik", "note": "2"},
        {"fach": "Englisch", "note": "4"},
    ]


def test_recognition_maps_flat_subject_grades_and_omits_empty_values(monkeypatch):
    recognized_json = json.dumps({
        "Deutsch": "3",
        "Kunst": "---",
        "Mathematik": "",
        "Biologie": "2",
        "Physik": "{4}",
    })

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        assert "Übernimm keine Zensur aus einer Nachbarzeile" in prompt
        assert "Im Zweifel lässt du das Fach weg" in prompt
        assert "Oberstufenpunkte 00 bis 15" in prompt
        assert "Omit subjects that have no grade or are empty." in prompt
        assert (
            "Rate oder erfinde nichts."
            in school.RecognizedSubject.model_fields["grade"].description
        )
        assert json_schema is None
        assert json_mode is True
        assert keep_alive == "2m"
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details(valid_report_image()))
    assert result["title"] is None
    assert result["subjects"] == [
        {"name": "Deutsch", "grade": "3"},
        {"name": "Biologie", "grade": "2"},
        {"name": "Physik", "grade": "4"},
    ]
    assert result["raw_json"] == recognized_json


def test_recognition_returns_empty_subjects_when_flat_map_is_empty(monkeypatch):
    recognized_json = "{}"

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details(valid_report_image()))
    assert result["title"] is None
    assert result["subjects"] == []
    assert result["raw_json"] == recognized_json


def test_recognition_reports_empty_ollama_response(monkeypatch):
    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield ""

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with pytest.raises(HTTPException) as error:
        asyncio.run(school.extract_report_details(valid_report_image()))
    assert "keine Zeugnisdaten" in error.value.detail


@pytest.mark.parametrize(
    ("recognized_json", "expected_detail"),
    [
        ('{"Deutsch":', "Zeile"),
        ('{"Deutsch":[]}', "Zeugnisdatenstruktur"),
    ],
)
def test_recognition_reports_invalid_ollama_output(monkeypatch, recognized_json, expected_detail):
    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    with pytest.raises(HTTPException) as error:
        asyncio.run(school.extract_report_details(valid_report_image()))
    assert expected_detail in error.value.detail
    assert "Rohe KI-Antwort:" in error.value.detail
    assert recognized_json in error.value.detail


def test_recognition_normalizes_list_and_nested_grade_outputs(monkeypatch):
    recognized_json = json.dumps({
        "subjects": [
            {"name": "Deutsch", "grade": 2},
            {"fach": "Mathematik", "zensur": "3+"},
        ],
    })

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details(valid_report_image()))
    assert result["subjects"] == [
        {"name": "Deutsch", "grade": "2"},
        {"name": "Mathematik", "grade": "3+"},
    ]


def test_extract_complete_grade_items_emits_once_and_ignores_partial_pairs():
    emitted = set()
    assert school.extract_complete_grade_items('{"Deutsch":"3"', emitted) == []
    assert school.extract_complete_grade_items('{"Deutsch":"3"}', emitted) == [
        {"subject": "Deutsch", "grade": "3"},
    ]
    assert school.extract_complete_grade_items('{"Deutsch":"3"}', emitted) == []


def test_warmup_schedules_model_request(monkeypatch):
    warmed = asyncio.Event()

    async def warmup():
        warmed.set()

    monkeypatch.setattr(school, "warmup_qwen_model", warmup)

    async def run():
        result = await school.warmup_zeugnis_model(object())
        await asyncio.sleep(0)
        assert warmed.is_set()
        return result

    assert asyncio.run(run()) == {"status": "warming"}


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


def test_recognition_returns_raw_json_without_subjects(monkeypatch):
    recognized_json = "{}"

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details(valid_report_image()))
    assert result["title"] is None
    assert result["subjects"] == []
    assert result["raw_json"] == recognized_json


def test_recognition_returns_raw_json_with_flat_grade_map(monkeypatch):
    recognized_json = json.dumps({"Deutsch": "2"})

    async def stream_ollama(
        prompt, *, image=None, json_schema=None, keep_alive=None, json_mode=False, options=None,
        on_metrics=None,
    ):
        yield recognized_json

    monkeypatch.setattr(school.homework, "stream_ollama", stream_ollama)
    result = asyncio.run(school.extract_report_details(valid_report_image()))
    assert result["title"] is None
    assert result["subjects"] == [{"name": "Deutsch", "grade": "2"}]
    assert result["raw_json"] == recognized_json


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
