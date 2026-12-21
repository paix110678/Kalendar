import asyncio
import base64
import io
import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import monotonic, perf_counter
from typing import Literal
from uuid import uuid4

import psutil
import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse, StreamingResponse
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, field_validator

import database
import homework
from ocr import read_image
from private_data import private_data_cipher
from fixed_agents import FIXED_REPORT_AGENT_PROMPT
from routers.ai_agents import load_fixed_report_agent_prompt
from routers.homework import inference_gate
from security import AccountContext, check_child_profile_access, require_authenticated
from zeugnis_ocr import zeugnis_auslesen_json

router = APIRouter(prefix="/api/school", tags=["School"])
zeugnis_router = APIRouter(prefix="/api/zeugnis", tags=["Zeugnis"])
logger = logging.getLogger(__name__)
MAX_RECOGNITION_RESPONSE_LENGTH = 12_000
MAX_PENDING_REPORT_RECOGNITION_JOBS = 2
MAX_RETAINED_REPORT_RECOGNITION_JOBS = 20
REPORT_RECOGNITION_JOB_TTL_SECONDS = 10 * 60
REPORT_OLLAMA_OPTIONS: dict[str, int | float] = {
    "num_thread": 4,
    "num_ctx": 4096,
    "num_predict": 300,
    "temperature": 0.1,
    "repeat_penalty": 1.15,
}


@dataclass
class _ReportRecognitionJob:
    family_id: str
    user_id: int
    created_at: float
    status: Literal["queued", "processing", "complete", "error"] = "queued"
    result: dict[str, object] | None = None
    error: str | None = None


_report_recognition_jobs_lock = RLock()
_report_recognition_jobs: dict[str, _ReportRecognitionJob] = {}
_report_recognition_tasks: set[asyncio.Task] = set()


class SchoolSubject(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    grade: str = Field(default="", max_length=100)
    goal: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Fach darf nicht leer sein.")
        return name


class SchoolReportPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    school_year: int | None = Field(default=None, ge=1900, le=2200)
    semester: Literal[1, 2] | None = None
    school_class: str | None = Field(default=None, max_length=20)
    recognized_text: str = Field(default="", max_length=30000)
    subjects: list[SchoolSubject] = Field(default_factory=list, max_length=100)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Titel darf nicht leer sein.")
        return title


class SchoolReportWritePayload(SchoolReportPayload):
    @field_validator("subjects")
    @classmethod
    def validate_subjects(cls, value: list[SchoolSubject]) -> list[SchoolSubject]:
        if not value or any(not subject.grade.strip() for subject in value):
            raise ValueError("Bitte gib mindestens ein Fach und für jedes Fach eine Zensur ein.")
        return value


class RecognizedSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    grade: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "Nur die Zensur, die direkt im Zensurenfeld derselben Fachzeile sichtbar steht. "
            "Verwende null bei einem leeren Feld, einem Strich, einer unleserlichen Zensur "
            "oder einer nicht zweifelsfreien Zuordnung. Übertrage keine Zensur aus einer "
            "anderen Zeile und ergänze nichts aus vermuteten Mustern. Zulässige sichtbare Werte "
            "sind Zahlen 1 bis 6 mit optionalem Plus oder Minus, Oberstufenpunkte 00 bis 15 "
            "sowie die deutschen Wörter "
            "„sehr gut“, „gut“, „befriedigend“, „ausreichend“, „mangelhaft“ oder „ungenügend“. "
            "Rate oder erfinde nichts."
        ),
    )

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Das Fach darf nicht leer sein.")
        return value

    @field_validator("grade", mode="before")
    @classmethod
    def normalize_grade(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 15:
                return "00" if value == 0 else str(value)
            return None
        if not isinstance(value, str):
            return value
        value = " ".join(value.split())
        wrapped_grade = re.fullmatch(r"[\[{(]\s*([1-6][+-]?)\s*[\]})]", value)
        if wrapped_grade:
            value = wrapped_grade.group(1)
        if re.fullmatch(r"[.\-\s]+", value) or value.casefold() in {
            "", "n. b.", "nicht benotet",
        }:
            return None
        allowed_grade = re.fullmatch(
            r"(?:[1-6][+-]?|(?:0[0-9]|1[0-5])|sehr gut|gut|befriedigend|ausreichend|mangelhaft|ungenügend)",
            value.casefold(),
        )
        return value.casefold() if allowed_grade else None


class RecognizedGradeMap(RootModel[dict[str, str]]):
    model_config = ConfigDict(strict=True)


def normalize_recognized_grade_map(parsed_json: object) -> dict[str, str]:
    normalized: dict[str, str] = {}

    if isinstance(parsed_json, list):
        entries = parsed_json
    elif isinstance(parsed_json, dict):
        subjects = parsed_json.get("subjects")
        entries = subjects if isinstance(subjects, list) else None
        if entries is None:
            entries = parsed_json
    else:
        return normalized

    if isinstance(entries, list):
        recognized_entry = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name") or entry.get("subject") or entry.get("fach")
            grade = entry.get("grade")
            if grade is None:
                grade = entry.get("zensur")
            if grade is None:
                grade = entry.get("note")
            if grade is None:
                grade = entry.get("grade_value")
            if isinstance(name, str):
                normalized[name] = str(grade) if grade is not None else "..."
                recognized_entry = True
        if entries and not recognized_entry:
            raise ValueError("Unbekannte Fachlistenstruktur")
        return normalized

    if isinstance(entries, dict):
        unsupported_value = False
        for name, value in entries.items():
            if not isinstance(name, str):
                continue
            if isinstance(value, str) or isinstance(value, int) and not isinstance(value, bool):
                normalized[name] = str(value)
            elif isinstance(value, dict):
                grade = value.get("grade")
                if grade is None:
                    grade = value.get("zensur")
                if grade is None:
                    grade = value.get("grade_value")
                if grade is not None:
                    normalized[name] = str(grade)
                else:
                    unsupported_value = True
            else:
                unsupported_value = True
        if entries and unsupported_value and not normalized:
            raise ValueError("Unbekannte Objektstruktur")
    return normalized


def recognition_error_detail(reason: str, raw_json: str) -> str:
    preview = raw_json.strip()
    if len(preview) > 6000:
        preview = preview[:6000] + "\n… (Antwort gekürzt)"
    return f"{reason}\n\nRohe KI-Antwort:\n{preview}"


def extract_complete_grade_items(
    generated_text: str,
    emitted_items: set[tuple[str, str]],
) -> list[dict[str, str]]:
    pattern = re.compile(
        r'"((?:[^"\\]|\\.)*)"\s*:\s*"((?:[^"\\]|\\.)*)"\s*(?=[,}])'
    )
    items: list[dict[str, str]] = []
    for match in pattern.finditer(generated_text):
        try:
            subject = json.loads(f'"{match.group(1)}"')
            grade = json.loads(f'"{match.group(2)}"')
        except json.JSONDecodeError:
            continue
        if not isinstance(subject, str) or not isinstance(grade, str):
            continue
        item_key = (subject, grade)
        if item_key in emitted_items:
            continue
        emitted_items.add(item_key)
        items.append({"subject": subject, "grade": grade})
    return items


async def warmup_qwen_model() -> None:
    base_url = homework._ollama_url()
    timeout = httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            await client.post(
                f"{base_url}/api/generate",
                json={
                    "model": homework.ollama_model_name(),
                    "prompt": "",
                    "keep_alive": "5m",
                },
            )
    except httpx.HTTPError:
        logger.warning("Pre-Warming des lokalen Zeugnismodells fehlgeschlagen.")


@zeugnis_router.post("/warmup")
async def warmup_zeugnis_model(_: AccountContext = Depends(require_authenticated)):
    asyncio.create_task(warmup_qwen_model())
    return {"status": "warming"}


def _cpu_temperature_c() -> float | None:
    try:
        raw_temperature = Path("/sys/class/thermal/thermal_zone0/temp").read_text(encoding="ascii")
        return round(float(raw_temperature.strip()) / 1000, 2)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("CPU-Temperatur konnte nicht ausgelesen werden.")
        return None


def collect_system_metrics() -> dict[str, float | None]:
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    mib = 1024 * 1024
    return {
        "cpu_percent": round(psutil.cpu_percent(interval=0.1), 2),
        "cpu_temp_c": _cpu_temperature_c(),
        "ram_total_mb": round(memory.total / mib, 2),
        "ram_used_mb": round(memory.used / mib, 2),
        "ram_available_mb": round(memory.available / mib, 2),
        "swap_used_mb": round(swap.used / mib, 2),
    }


def _duration_seconds(duration_ns: int | None) -> float | None:
    return round(duration_ns / 1_000_000_000, 2) if duration_ns is not None else None


def serialize_report(row, cipher: Fernet) -> dict:
    try:
        data = SchoolReportPayload.model_validate_json(
            cipher.decrypt(row["encrypted_data"].encode("ascii"))
        )
    except (InvalidToken, ValueError):
        logger.error("Schulzeugnis konnte nicht entschlüsselt werden.")
        raise HTTPException(status_code=500, detail="Zeugnis konnte nicht entschlüsselt werden.")
    return {"id": row["id"], **data.model_dump(exclude_none=True)}


def prepare_report_image(content: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(content)) as source:
            source.verify()
        with Image.open(io.BytesIO(content)) as source:
            grayscale = ImageOps.exif_transpose(source).convert("L")
            grayscale.thumbnail((600, 600), Image.Resampling.LANCZOS)
            binarized = grayscale.point(lambda value: 255 if value > 140 else 0)
            prepared = io.BytesIO()
            binarized.save(prepared, format="PNG")
            return prepared.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        logger.exception("Zeugnisfoto konnte für die lokale KI nicht vorbereitet werden.")
        raise HTTPException(
            status_code=422,
            detail="Das Zeugnisfoto konnte nicht für die Erkennung vorbereitet werden.",
        ) from None


def build_report_prompt(prompt: str) -> str:
    return (
        f"{prompt}\n\n"
        "Analysiere ausschließlich das beigefügte Zeugnisfoto. "
        "Behandle das ganze Foto als eine einzige Fächer- und Zensur-Tabelle mit zwei Hauptspalten: "
        "links das Fach und rechts die Zensur. "
        "Erfinde keine Fächer oder Zensuren. "
        "Ordne jede Zensur nur der Fachzeile zu, in der sie sichtbar steht. "
        "Unterstütze Ziffern 1 bis 6 mit optionalem + oder -, Oberstufenpunkte 00 bis 15 "
        "und ausgeschriebene deutsche Noten. Ignoriere Überschriften, Kopfnoten und "
        "Freitext unter Bemerkungen. Diese Ausgabevorgabe hat Vorrang vor abweichenden "
        "Formatvorgaben im vorherigen Prompt. Antworte ausschließlich als flaches JSON-Objekt, "
        "dessen Fachnamen die Schlüssel und die sichtbaren Zensuren die String-Werte sind, "
        "zum Beispiel {\"Deutsch\":\"3\",\"Englisch\":\"4\"}. "
        "Lass Fächer ohne klare Zensur oder mit leerem Notenfeld vollständig weg. "
        "Omit subjects that have no grade or are empty."
    )


async def extract_report_details(
    image: bytes,
    prompt: str = FIXED_REPORT_AGENT_PROMPT,
    *,
    image_prep_duration_s: float = 0.0,
    backend_started_at: float | None = None,
) -> dict:
    if backend_started_at is None:
        backend_started_at = perf_counter()
    system_before = collect_system_metrics()
    ollama_metrics: dict[str, int] = {}
    response_tokens = []
    async for token in homework.stream_ollama(
        build_report_prompt(prompt),
        image=image,
        json_mode=True,
        keep_alive="2m",
        options=REPORT_OLLAMA_OPTIONS,
        on_metrics=ollama_metrics.update,
    ):
        response_tokens.append(token)
    system_after = collect_system_metrics()
    raw_json = "".join(response_tokens)
    if len(raw_json) > MAX_RECOGNITION_RESPONSE_LENGTH:
        raise HTTPException(status_code=502, detail="Die erkannte Zeugnisliste ist zu umfangreich.")
    if not raw_json.strip():
        logger.warning("Das lokale KI-Modell lieferte keine Zeugnisantwort.")
        raise HTTPException(
            status_code=502,
            detail="Das lokale KI-Modell hat keine Zeugnisdaten zurückgegeben. Bitte prüfe das Foto und versuche es erneut.",
        ) from None
    try:
        parsed_json = json.loads(raw_json)
    except json.JSONDecodeError as error:
        logger.warning(
            "Das lokale KI-Modell lieferte kein gültiges JSON bei Zeichen %d (Zeile %d, Spalte %d).",
            error.pos,
            error.lineno,
            error.colno,
        )
        raise HTTPException(
            status_code=502,
            detail=recognition_error_detail(
                "Das lokale KI-Modell hat ungültiges JSON geliefert "
                f"(Zeile {error.lineno}, Spalte {error.colno}). "
                "Bitte prüfe das Foto oder versuche es erneut.",
                raw_json,
            ),
        ) from None
    try:
        normalized_json = normalize_recognized_grade_map(parsed_json)
        extracted = RecognizedGradeMap.model_validate(normalized_json)
    except (ValidationError, ValueError) as error:
        logger.warning("Das lokale KI-Modell lieferte eine falsche Zeugnisdatenstruktur: %s", str(error))
        raise HTTPException(
            status_code=502,
            detail=recognition_error_detail(
                "Das lokale KI-Modell hat keine lesbare Zeugnisdatenstruktur geliefert. "
                "Bitte prüfe die Antwort und versuche es erneut.",
                raw_json,
            ),
        ) from None

    recognized_subjects = []
    for name, grade in extracted.root.items():
        try:
            subject = RecognizedSubject(name=name, grade=grade)
        except ValidationError:
            logger.warning("Die lokale KI lieferte einen ungültigen Fachnamen; Eintrag wurde nicht übernommen.")
            continue
        if subject.grade is not None:
            recognized_subjects.append({"name": subject.name, "grade": subject.grade})

    prompt_eval_duration = ollama_metrics.get("prompt_eval_duration")
    eval_duration = ollama_metrics.get("eval_duration")
    eval_count = ollama_metrics.get("eval_count")
    try:
        with Image.open(io.BytesIO(image)) as sent_image:
            image_dimensions = {
                "width_px": sent_image.width,
                "height_px": sent_image.height,
                "size_kb": round(len(image) / 1024, 2),
            }
    except (OSError, ValueError, Image.DecompressionBombError):
        logger.exception("Zeugnisbild-Maße konnten für die Diagnose nicht ermittelt werden.")
        raise HTTPException(
            status_code=422,
            detail="Das Zeugnisfoto konnte nicht für die Diagnose ausgelesen werden.",
        ) from None

    return {
        "title": None,
        "subjects": recognized_subjects,
        "raw_json": raw_json,
        "telemetry": {
            "total_backend_duration_s": round(perf_counter() - backend_started_at, 2),
            "image_prep_duration_s": round(image_prep_duration_s, 2),
            "ollama_total_s": _duration_seconds(ollama_metrics.get("total_duration")),
            "ollama_model_load_s": _duration_seconds(ollama_metrics.get("load_duration")),
            "ollama_vision_prompt_eval_s": _duration_seconds(prompt_eval_duration),
            "prompt_eval_count": ollama_metrics.get("prompt_eval_count"),
            "ollama_text_gen_s": _duration_seconds(eval_duration),
            "eval_count": eval_count,
            "tokens_per_second": (
                round(eval_count / (eval_duration / 1_000_000_000), 2)
                if eval_count is not None and eval_duration
                else None
            ),
            "system_before": system_before,
            "system_after": system_after,
            "image_dimensions": image_dimensions,
            "model": homework.ollama_model_name(),
            "options": dict(REPORT_OLLAMA_OPTIONS),
        },
    }


async def extract_report_details_ocr(image: bytes) -> dict[str, object]:
    try:
        raw_json = await asyncio.to_thread(zeugnis_auslesen_json, image)
    except FileNotFoundError:
        logger.exception("Tesseract ist für die Zeugnis-OCR nicht verfügbar.")
        raise HTTPException(
            status_code=503,
            detail="Die lokale OCR-Texterkennung ist nicht installiert.",
        ) from None
    except subprocess.TimeoutExpired:
        raise HTTPException(
            status_code=503,
            detail="Die lokale OCR-Texterkennung hat zu lange gedauert.",
        ) from None
    except RuntimeError:
        logger.exception("Die lokale OCR konnte das Zeugnisfoto nicht auslesen.")
        raise HTTPException(
            status_code=503,
            detail="Die lokale OCR-Texterkennung konnte das Foto nicht auswerten.",
        ) from None
    if not isinstance(raw_json, str) or len(raw_json) > MAX_RECOGNITION_RESPONSE_LENGTH:
        raise HTTPException(status_code=502, detail="Die OCR-Antwort ist ungültig oder zu umfangreich.")
    try:
        parsed_json = json.loads(raw_json)
        if not isinstance(parsed_json, list):
            raise ValueError("Die OCR-Antwort ist keine Fachliste.")
        normalized_json = normalize_recognized_grade_map(parsed_json)
        extracted = RecognizedGradeMap.model_validate(normalized_json)
    except (json.JSONDecodeError, ValidationError, ValueError):
        logger.warning("Die lokale OCR lieferte eine ungültige Zeugnisdatenstruktur.")
        raise HTTPException(
            status_code=502,
            detail="Die lokale OCR lieferte keine lesbare Fach- und Notenliste.",
        ) from None

    recognized_subjects = []
    for name, grade in extracted.root.items():
        try:
            subject = RecognizedSubject(name=name, grade=grade)
        except ValidationError:
            logger.warning("Die lokale OCR lieferte einen ungültigen Fachnamen; Eintrag wurde nicht übernommen.")
            continue
        if subject.grade is not None:
            recognized_subjects.append({"name": subject.name, "grade": subject.grade})

    return {
        "title": None,
        "subjects": recognized_subjects,
        "raw_json": raw_json,
    }


@router.get("/profiles/{user_id}/reports")
def list_reports(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        cipher = private_data_cipher()
        rows = conn.execute(
            "SELECT id, encrypted_data FROM school_reports WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        return [serialize_report(row, cipher) for row in rows]
    finally:
        conn.close()


@router.post("/profiles/{user_id}/reports", status_code=status.HTTP_201_CREATED)
def create_report(
    user_id: int,
    payload: SchoolReportWritePayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        serialized = payload.model_dump_json(exclude_none=True)
        encrypted = private_data_cipher().encrypt(serialized.encode("utf-8")).decode("ascii")
        cursor = conn.execute(
            "INSERT INTO school_reports (user_id, encrypted_data) VALUES (?, ?)",
            (user_id, encrypted),
        )
        conn.commit()
        return {"id": cursor.lastrowid, **payload.model_dump(exclude_none=True)}
    finally:
        conn.close()


@router.put("/profiles/{user_id}/reports/{report_id}")
def update_report(
    user_id: int,
    report_id: int,
    payload: SchoolReportWritePayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        serialized = payload.model_dump_json(exclude_none=True)
        encrypted = private_data_cipher().encrypt(serialized.encode("utf-8")).decode("ascii")
        cursor = conn.execute(
            "UPDATE school_reports SET encrypted_data = ? WHERE id = ? AND user_id = ?",
            (encrypted, report_id, user_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Zeugnis nicht gefunden.")
        conn.commit()
        return {"id": report_id, **payload.model_dump(exclude_none=True)}
    finally:
        conn.close()


@router.delete("/profiles/{user_id}/reports/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(
    user_id: int,
    report_id: int,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        cursor = conn.execute(
            "DELETE FROM school_reports WHERE id = ? AND user_id = ?",
            (report_id, user_id),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Zeugnis nicht gefunden.")
        conn.commit()
    finally:
        conn.close()


def _prune_report_recognition_jobs() -> None:
    now = monotonic()
    with _report_recognition_jobs_lock:
        expired = [
            job_id for job_id, job in _report_recognition_jobs.items()
            if job.status in {"complete", "error"}
            and now - job.created_at > REPORT_RECOGNITION_JOB_TTL_SECONDS
        ]
        for job_id in expired:
            _report_recognition_jobs.pop(job_id, None)
        completed = sorted(
            (job.created_at, job_id)
            for job_id, job in _report_recognition_jobs.items()
            if job.status in {"complete", "error"}
        )
        for _, job_id in completed[:-MAX_RETAINED_REPORT_RECOGNITION_JOBS]:
            _report_recognition_jobs.pop(job_id, None)


def _update_report_recognition_job(
    job_id: str,
    *,
    status: Literal["queued", "processing", "complete", "error"],
    result: dict[str, object] | None = None,
    error: str | None = None,
) -> None:
    with _report_recognition_jobs_lock:
        job = _report_recognition_jobs.get(job_id)
        if job is not None:
            job.status = status
            job.result = result
            job.error = error


async def _process_report_recognition_job(
    job_id: str,
    image: bytes,
    method: Literal["ai", "ocr"],
) -> None:
    acquired = False
    started_at = perf_counter()
    try:
        await inference_gate.acquire()
        acquired = True
        _update_report_recognition_job(job_id, status="processing")
        if method == "ocr":
            result = await extract_report_details_ocr(image)
        else:
            image_prep_started_at = perf_counter()
            prepared_image = await asyncio.to_thread(prepare_report_image, image)
            image_prep_duration_s = perf_counter() - image_prep_started_at
            conn = database.get_db_connection()
            try:
                prompt = load_fixed_report_agent_prompt(conn)
            finally:
                conn.close()
            result = await extract_report_details(
                prepared_image,
                prompt,
                image_prep_duration_s=image_prep_duration_s,
                backend_started_at=started_at,
            )
        result["duration_ms"] = round((perf_counter() - started_at) * 1000)
        _update_report_recognition_job(
            job_id,
            status="complete",
            result=result,
        )
    except asyncio.CancelledError:
        _update_report_recognition_job(
            job_id, status="error", error="Die Zeugnis-Erkennung wurde unterbrochen. Bitte versuche es erneut.",
        )
        raise
    except HTTPException as error:
        _update_report_recognition_job(job_id, status="error", error=str(error.detail))
    except homework.HomeworkServiceError as error:
        _update_report_recognition_job(job_id, status="error", error=error.detail)
    except Exception:
        logger.exception("Zeugnis-Erkennung fehlgeschlagen.")
        _update_report_recognition_job(
            job_id, status="error", error="Das Zeugnisfoto konnte nicht ausgewertet werden. Bitte versuche es erneut.",
        )
    finally:
        if acquired:
            inference_gate.release()


@zeugnis_router.post("/extract-stream")
async def extract_zeugnis_stream(
    request: Request,
    _: AccountContext = Depends(require_authenticated),
):
    try:
        image = await read_image(request)
    except BaseException:
        raise
    image_prep_started_at = perf_counter()
    prepared_image = await asyncio.to_thread(prepare_report_image, image)
    image_prep_duration_s = perf_counter() - image_prep_started_at
    conn = database.get_db_connection()
    try:
        prompt = load_fixed_report_agent_prompt(conn)
    finally:
        conn.close()

    async def stream_response():
        acquired = False
        started_at = perf_counter()
        system_before = collect_system_metrics()
        ollama_metrics: dict[str, int] = {}
        emitted_items: set[tuple[str, str]] = set()
        try:
            await inference_gate.acquire()
            acquired = True
            base_url = homework._ollama_url()
            timeout = httpx.Timeout(connect=5.0, read=300.0, write=30.0, pool=5.0)
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                payload = {
                    "model": homework.ollama_model_name(),
                    "prompt": build_report_prompt(prompt),
                    "stream": True,
                    "keep_alive": "5m",
                    "format": "json",
                    "images": [
                        base64.b64encode(prepared_image).decode("ascii")
                    ],
                    "options": dict(REPORT_OLLAMA_OPTIONS),
                }
                async with client.stream("POST", f"{base_url}/api/generate", json=payload) as response:
                    if response.status_code >= 400:
                        try:
                            error_body = await response.aread()
                            error_payload = json.loads(error_body)
                            ollama_detail = (
                                error_payload.get("error")
                                if isinstance(error_payload, dict)
                                and isinstance(error_payload.get("error"), str)
                                else error_body.decode("utf-8", errors="replace").strip()
                            )
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            ollama_detail = ""
                        error = "Das lokale KI-Modell hat die Streaming-Anfrage abgelehnt."
                        if ollama_detail:
                            error = f"{error} Ollama meldet: {ollama_detail}"
                        yield json.dumps({
                            "type": "error",
                            "error": error,
                        }, ensure_ascii=False) + "\n"
                        return
                    generated_text = ""
                    finished = False
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if not isinstance(chunk, dict):
                            continue
                        token = chunk.get("response")
                        if isinstance(token, str) and token:
                            generated_text += token
                            yield json.dumps({
                                "type": "raw",
                                "text": generated_text,
                            }, ensure_ascii=False) + "\n"
                            for item in extract_complete_grade_items(generated_text, emitted_items):
                                yield json.dumps({"type": "item", **item}, ensure_ascii=False) + "\n"
                        if chunk.get("done") is True:
                            finished = True
                            for key in (
                                "total_duration",
                                "load_duration",
                                "prompt_eval_duration",
                                "prompt_eval_count",
                                "eval_duration",
                                "eval_count",
                            ):
                                value = chunk.get(key)
                                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                                    ollama_metrics[key] = value
                            break
                    if not finished:
                        yield json.dumps({
                            "type": "error",
                            "error": "Die Live-Ausgabe des lokalen KI-Modells wurde unterbrochen.",
                        }, ensure_ascii=False) + "\n"
                        return
        except asyncio.CancelledError:
            raise
        except HTTPException as error:
            yield json.dumps({
                "type": "error",
                "error": str(error.detail),
            }, ensure_ascii=False) + "\n"
            return
        except (httpx.HTTPError, TimeoutError):
            yield json.dumps({
                "type": "error",
                "error": "Die Verbindung zum lokalen KI-Modell ist fehlgeschlagen.",
            }, ensure_ascii=False) + "\n"
            return
        finally:
            if acquired:
                inference_gate.release()

        system_after = collect_system_metrics()
        try:
            with Image.open(io.BytesIO(prepared_image)) as sent_image:
                image_dimensions = {
                    "width_px": sent_image.width,
                    "height_px": sent_image.height,
                    "size_kb": round(len(prepared_image) / 1024, 2),
                }
        except (OSError, ValueError, Image.DecompressionBombError):
            image_dimensions = {
                "width_px": 600,
                "height_px": 600,
                "size_kb": round(len(prepared_image) / 1024, 2),
            }
        prompt_eval_duration = ollama_metrics.get("prompt_eval_duration")
        eval_duration = ollama_metrics.get("eval_duration")
        eval_count = ollama_metrics.get("eval_count")
        telemetry = {
            "total_backend_duration_s": round(perf_counter() - started_at, 2),
            "image_prep_duration_s": round(image_prep_duration_s, 2),
            "ollama_total_s": _duration_seconds(ollama_metrics.get("total_duration")),
            "ollama_model_load_s": _duration_seconds(ollama_metrics.get("load_duration")),
            "ollama_vision_prompt_eval_s": _duration_seconds(prompt_eval_duration),
            "prompt_eval_count": ollama_metrics.get("prompt_eval_count"),
            "ollama_text_gen_s": _duration_seconds(eval_duration),
            "eval_count": eval_count,
            "tokens_per_second": (
                round(eval_count / (eval_duration / 1_000_000_000), 2)
                if eval_count is not None and eval_duration
                else None
            ),
            "system_before": system_before,
            "system_after": system_after,
            "image_dimensions": image_dimensions,
            "model": homework.ollama_model_name(),
            "options": dict(REPORT_OLLAMA_OPTIONS),
        }
        yield json.dumps({"type": "done", "telemetry": telemetry}, ensure_ascii=False) + "\n"

    return StreamingResponse(
        stream_response(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/profiles/{user_id}/recognize", status_code=202)
async def recognize_report(
    user_id: int,
    request: Request,
    actor: AccountContext = Depends(require_authenticated),
    method: Literal["ai", "ocr"] = "ocr",
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
        private_data_cipher()
    finally:
        conn.close()

    _prune_report_recognition_jobs()
    with _report_recognition_jobs_lock:
        pending = sum(
            job.status in {"queued", "processing"} for job in _report_recognition_jobs.values()
        )
        if pending >= MAX_PENDING_REPORT_RECOGNITION_JOBS:
            raise HTTPException(
                status_code=503,
                detail="Die lokale Zeugnis-Erkennung ist ausgelastet. Bitte versuche es später erneut.",
            )
        job_id = uuid4().hex
        _report_recognition_jobs[job_id] = _ReportRecognitionJob(
            family_id=actor.family_id,
            user_id=user_id,
            created_at=monotonic(),
        )
    try:
        image = await read_image(request)
    except BaseException:
        with _report_recognition_jobs_lock:
            _report_recognition_jobs.pop(job_id, None)
        raise

    task = asyncio.create_task(_process_report_recognition_job(job_id, image, method))
    _report_recognition_tasks.add(task)
    task.add_done_callback(_report_recognition_tasks.discard)
    return JSONResponse(
        {"job_id": job_id, "status": "queued"},
        status_code=202,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/profiles/{user_id}/recognize/jobs/{job_id}")
def get_report_recognition_job(
    user_id: int,
    job_id: str,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, user_id)
    finally:
        conn.close()
    _prune_report_recognition_jobs()
    with _report_recognition_jobs_lock:
        job = _report_recognition_jobs.get(job_id)
        if job is None or (
            job.family_id != actor.family_id
            or job.user_id != user_id
        ):
            raise HTTPException(status_code=404, detail="Die Zeugnis-Erkennung wurde nicht gefunden.")
        payload: dict[str, object] = {"job_id": job_id, "status": job.status}
        if job.status == "complete":
            payload["result"] = job.result
        if job.status == "error":
            payload["error"] = job.error
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})
