import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import logging
from threading import RLock
from time import monotonic
from typing import Literal
import unicodedata
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field, StrictInt, ValidationError, field_validator, model_validator
from starlette.responses import JSONResponse, Response, StreamingResponse

import database
import vocabulary
import homework
import vocabulary_import
import vocabulary_evaluation
import vocabulary_photos
import family_messages
from routers.homework import _sse, inference_gate
from routers.notes import cipher_suite
from security import AccountContext, check_child_profile_access, require_authenticated, require_roles


router = APIRouter(prefix="/api/vocabulary", tags=["Vocabulary"])
logger = logging.getLogger(__name__)
require_adult = require_roles("admin", "adult")
_import_tasks: set[asyncio.Task] = set()
IMPORT_HEARTBEAT_SECONDS = 15
PHOTO_IMPORT_JOB_TTL_SECONDS = 600
MAX_PENDING_PHOTO_JOBS = 2
MAX_RETAINED_PHOTO_IMPORT_JOBS = 20
_photo_import_jobs_lock = RLock()
PHOTO_EVALUATION_JOB_TTL_SECONDS = 600
MAX_RETAINED_PHOTO_EVALUATION_JOBS = 20
_photo_evaluation_jobs_lock = RLock()
_photo_jobs_admission_lock = RLock()


@dataclass
class _PhotoImportJob:
    family_id: str
    profile_id: int
    lesson_id: int
    created_at: float
    status: Literal["queued", "processing", "complete", "error"] = "queued"
    items: list[dict[str, str | None]] | None = None
    error: str | None = None


_photo_import_jobs: dict[str, _PhotoImportJob] = {}


@dataclass
class _PhotoEvaluationJob:
    family_id: str
    profile_id: int
    attempt_id: int
    created_at: float
    status: Literal["queued", "processing", "complete", "error"] = "queued"
    error: str | None = None


_photo_evaluation_jobs: dict[str, _PhotoEvaluationJob] = {}


def _pending_photo_jobs_count() -> int:
    with _photo_import_jobs_lock:
        import_jobs = sum(job.status in {"queued", "processing"} for job in _photo_import_jobs.values())
    with _photo_evaluation_jobs_lock:
        evaluation_jobs = sum(
            job.status in {"queued", "processing"} for job in _photo_evaluation_jobs.values()
        )
    return import_jobs + evaluation_jobs


def _validate_language(value: str) -> str:
    value = value.strip()
    if not value or value in {".", ".."} or any(
        character in "/\\" or unicodedata.category(character) == "Cc" for character in value
    ):
        raise ValueError("Bitte eine gültige Sprache angeben.")
    return value


class LessonPayload(BaseModel):
    language: str = Field(min_length=1, max_length=50)
    class_name: str = Field(default="", max_length=50)
    title: str = Field(min_length=1, max_length=100)

    @field_validator("language")
    @classmethod
    def valid_language(cls, value: str) -> str:
        return _validate_language(value)

    @field_validator("class_name")
    @classmethod
    def trim_class_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("title")
    @classmethod
    def nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Das Feld darf nicht leer sein.")
        return value


class WordPayload(BaseModel):
    foreign: str = Field(min_length=1, max_length=150)
    translation: str = Field(min_length=1, max_length=150)
    example: str | None = Field(default=None, max_length=300)

    @field_validator("foreign", "translation")
    @classmethod
    def nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Das Feld darf nicht leer sein.")
        return value

    @field_validator("example")
    @classmethod
    def trim_example(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class WordBatch(BaseModel):
    items: list[WordPayload] = Field(min_length=1, max_length=40)


class WordSuggestionRequest(BaseModel):
    count: StrictInt = Field(ge=1, le=5)
    draft_words: list[WordPayload] = Field(default_factory=list, max_length=40)


class TeacherSelection(BaseModel):
    agent_id: StrictInt | None = Field(..., gt=0)


class StartTest(BaseModel):
    language: str = Field(min_length=1, max_length=50)

    @field_validator("language")
    @classmethod
    def valid_language(cls, value: str) -> str:
        return _validate_language(value)


class VersionPayload(BaseModel):
    version: StrictInt = Field(ge=1)


class Assessment(BaseModel):
    position: StrictInt = Field(ge=1, le=5)
    status: Literal["korrekt", "fast", "falsch", "nicht_beurteilbar"]
    categories: list[vocabulary_evaluation.Category] = Field(default_factory=list, max_length=2)

    @field_validator("categories")
    @classmethod
    def unique_categories(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Kategorien müssen unterschiedlich sein.")
        return sorted(value)

    @model_validator(mode="after")
    def categories_for_errors_only(self):
        if self.categories and self.status not in ("fast", "falsch"):
            raise ValueError("Kategorien können nur bei fehlerhaften Antworten ausgewählt werden.")
        return self


class CompleteAttempt(VersionPayload):
    command_id: UUID
    results: list[Assessment] = Field(min_length=5, max_length=5)

    @field_validator("results")
    @classmethod
    def unique_positions(cls, value: list[Assessment]) -> list[Assessment]:
        if {item.position for item in value} != {1, 2, 3, 4, 5}:
            raise ValueError("Für jedes der fünf Wörter ist eine Bewertung erforderlich.")
        return value


class CorrectAttempt(VersionPayload):
    command_id: UUID
    position: StrictInt = Field(ge=1, le=5)


class SnapshotItem(BaseModel):
    word_id: int
    word_event_id: int
    content: WordPayload


class TestSnapshot(BaseModel):
    items: list[SnapshotItem] = Field(min_length=5, max_length=5)
    teacher_name: str
    teacher_prompt: str | None
    teacher_key: str | None = Field(default=None, pattern=r"^(standard|agent:[1-9][0-9]*)$")
    focus_category: vocabulary_evaluation.Category | None = None
    focus_positions: list[StrictInt] = Field(default_factory=list, max_length=2)

    @field_validator("items")
    @classmethod
    def distinct_words(cls, value):
        if len({item.word_id for item in value}) != len(value):
            raise ValueError("Die Übung muss unterschiedliche Wörter enthalten.")
        return value

    @model_validator(mode="after")
    def valid_focus(self):
        if (len(set(self.focus_positions)) != len(self.focus_positions)
                or any(position < 1 or position > 5 for position in self.focus_positions)
                or bool(self.focus_positions) != (self.focus_category is not None)):
            raise ValueError("Der Übungsschwerpunkt ist ungültig.")
        return self


class CorrectionInfo(BaseModel):
    original_status: Literal["fast", "falsch", "nicht_beurteilbar"]
    corrected_at: str
    account_id: StrictInt


class StoredAssessment(Assessment):
    progress_updated: bool
    correction: CorrectionInfo | None = None


class StoredResults(BaseModel):
    items: list[StoredAssessment] = Field(min_length=5, max_length=5)


def _encrypt(data: dict) -> str:
    return cipher_suite.encrypt(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("ascii")


def _decrypt(value: str) -> dict:
    try:
        result = json.loads(cipher_suite.decrypt(value.encode("ascii")))
        if not isinstance(result, dict):
            raise ValueError("Invalid vocabulary data")
        return result
    except (InvalidToken, ValueError, UnicodeError):
        logger.error("Vokabeldaten konnten nicht entschlüsselt werden.")
        raise HTTPException(status_code=503, detail="Vokabeldaten konnten nicht gelesen werden.") from None


def _lesson(conn, profile_id: int, lesson_id: int):
    row = conn.execute(
        "SELECT * FROM vocab_lessons WHERE id = ? AND profile_id = ?", (lesson_id, profile_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Lektion nicht gefunden.")
    return row


def _word_content(value: str) -> WordPayload:
    try:
        return WordPayload.model_validate(_decrypt(value))
    except ValidationError:
        logger.error("Gespeicherte Vokabeldaten sind ungültig.")
        raise HTTPException(status_code=503, detail="Vokabeldaten konnten nicht gelesen werden.") from None


def _word_key(word: WordPayload) -> tuple[str, str]:
    return (
        unicodedata.normalize("NFKC", word.foreign).casefold(),
        unicodedata.normalize("NFKC", word.translation).casefold(),
    )


def _word(conn, profile_id: int, word_id: int):
    row = conn.execute(
        "SELECT * FROM vocab_words WHERE id = ? AND profile_id = ? AND archived_at IS NULL",
        (word_id, profile_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Vokabel nicht gefunden.")
    return row


def _word_response(row, content: WordPayload) -> dict:
    return {
        "id": row["id"], **content.model_dump(),
        "box_level": row["box_level"], "due_date": row["due_date"],
    }


def _existing_word_keys(conn, profile_id: int, lesson_id: int, excluded_id: int = 0) -> set[tuple[str, str]]:
    rows = conn.execute(
        """SELECT encrypted_content FROM vocab_words
           WHERE lesson_id = ? AND profile_id = ? AND archived_at IS NULL AND id != ?""",
        (lesson_id, profile_id, excluded_id),
    ).fetchall()
    return {_word_key(_word_content(row["encrypted_content"])) for row in rows}


def _lesson_data(value: str) -> dict[str, str]:
    data = _decrypt(value)
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        logger.error("Gespeicherte Lektionsdaten sind ungültig.")
        raise HTTPException(status_code=503, detail="Vokabeldaten konnten nicht gelesen werden.")
    class_name = data.get("class_name", "")
    if not isinstance(class_name, str):
        logger.error("Gespeicherte Klassenzuordnung ist ungültig.")
        raise HTTPException(status_code=503, detail="Vokabeldaten konnten nicht gelesen werden.")
    return {"title": data["title"], "class_name": class_name}


def _language(value: str) -> str:
    try:
        return _validate_language(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="Bitte eine gültige Sprache angeben.") from None


def _teacher(conn, profile_id: int, language: str) -> dict:
    row = conn.execute(
        """SELECT vocab_settings.agent_id, ai_agents.name
           FROM vocab_settings LEFT JOIN ai_agents ON ai_agents.id = vocab_settings.agent_id
           WHERE vocab_settings.profile_id = ? AND vocab_settings.language = ?""",
        (profile_id, language),
    ).fetchone()
    if row is None or row["agent_id"] is None:
        return {"language": language, "agent_id": None, "agent_name": "Standard-Lehrer"}
    if row["name"] is None:
        logger.error("Ein zugewiesener KI-Lehrer ist nicht mehr vorhanden.")
        raise HTTPException(status_code=503, detail="Der zugewiesene Lehrer konnte nicht geladen werden.")
    return {"language": language, "agent_id": row["agent_id"], "agent_name": row["name"]}


@router.get("/profiles/{profile_id}/settings/{language}")
def get_teacher(
    profile_id: int, language: str = Path(min_length=1, max_length=50),
    actor: AccountContext = Depends(require_authenticated),
):
    language = _language(language)
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        return _teacher(conn, profile_id, language)
    finally:
        conn.close()


@router.put("/profiles/{profile_id}/settings/{language}")
def set_teacher(
    profile_id: int, payload: TeacherSelection, language: str = Path(min_length=1, max_length=50),
    actor: AccountContext = Depends(require_adult),
):
    language = _language(language)
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        if payload.agent_id is not None and conn.execute(
            "SELECT 1 FROM ai_agents WHERE id = ?", (payload.agent_id,)
        ).fetchone() is None:
            raise HTTPException(status_code=404, detail="KI-Lehrer nicht gefunden.")
        conn.execute(
            """INSERT INTO vocab_settings (profile_id, language, agent_id) VALUES (?, ?, ?)
               ON CONFLICT(profile_id, language) DO UPDATE SET agent_id = excluded.agent_id""",
            (profile_id, language, payload.agent_id),
        )
        result = _teacher(conn, profile_id, language)
        conn.commit()
        return result
    finally:
        conn.close()


@router.get("/profiles/{profile_id}/lessons")
def list_lessons(profile_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        rows = conn.execute(
            "SELECT * FROM vocab_lessons WHERE profile_id = ? ORDER BY id", (profile_id,)
        ).fetchall()
        result = []
        for row in rows:
            data = _lesson_data(row["encrypted_title"])
            result.append({
                "id": row["id"], "language": row["language"], **data,
                "created_at": row["created_at"],
            })
        return result
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/lessons", status_code=status.HTTP_201_CREATED)
def create_lesson(profile_id: int, payload: LessonPayload, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        created_at = datetime.now(timezone.utc).isoformat()
        cursor = conn.execute(
            "INSERT INTO vocab_lessons (profile_id, language, encrypted_title, created_at) VALUES (?, ?, ?, ?)",
            (profile_id, payload.language, _encrypt({
                "title": payload.title, "class_name": payload.class_name,
            }), created_at),
        )
        conn.commit()
        return {"id": cursor.lastrowid, **payload.model_dump(), "created_at": created_at}
    finally:
        conn.close()


@router.get("/profiles/{profile_id}/lessons/{lesson_id}/words")
def list_words(profile_id: int, lesson_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        _lesson(conn, profile_id, lesson_id)
        rows = conn.execute(
            """SELECT * FROM vocab_words WHERE lesson_id = ? AND profile_id = ?
               AND archived_at IS NULL ORDER BY id""", (lesson_id, profile_id),
        ).fetchall()
        return [
            _word_response(row, _word_content(row["encrypted_content"]))
            for row in rows
        ]
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/lessons/{lesson_id}/words", status_code=status.HTTP_201_CREATED)
def create_words(
    profile_id: int, lesson_id: int, payload: WordBatch,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        lesson = _lesson(conn, profile_id, lesson_id)
        existing = _existing_word_keys(conn, profile_id, lesson_id)
        keys = [_word_key(word) for word in payload.items]
        if len(set(keys)) != len(keys) or existing.intersection(keys):
            raise HTTPException(status_code=409, detail="Mindestens ein Wortpaar ist bereits in dieser Lektion vorhanden.")
        due_date = vocabulary.family_today().isoformat()
        created_at = datetime.now(timezone.utc).isoformat()
        result = []
        for word in payload.items:
            content = word.model_dump()
            encrypted = _encrypt(content)
            cursor = conn.execute(
                """INSERT INTO vocab_words
                   (lesson_id, profile_id, language, encrypted_content, box_level, due_date)
                   VALUES (?, ?, ?, ?, 1, ?)""",
                (lesson_id, profile_id, lesson["language"], encrypted, due_date),
            )
            conn.execute(
                """INSERT INTO vocab_word_events (word_id, profile_id, type, encrypted_snapshot, created_at)
                   VALUES (?, ?, 'created', ?, ?)""",
                (cursor.lastrowid, profile_id, encrypted, created_at),
            )
            result.append({"id": cursor.lastrowid, **content, "box_level": 1, "due_date": due_date})
        conn.commit()
        return result
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/lessons/{lesson_id}/imports/preview")
async def preview_import(
    profile_id: int, lesson_id: int, request: Request,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        language = _lesson(conn, profile_id, lesson_id)["language"]
    finally:
        conn.close()
    content = await vocabulary_import.read_photo(request)
    return _import_response(vocabulary_import.extract_words(content, language))


def _prune_photo_import_jobs() -> None:
    now = monotonic()
    with _photo_import_jobs_lock:
        expired = [
            job_id for job_id, job in _photo_import_jobs.items()
            if job.status in {"complete", "error"}
            and now - job.created_at > PHOTO_IMPORT_JOB_TTL_SECONDS
        ]
        for job_id in expired:
            _photo_import_jobs.pop(job_id, None)
        completed = sorted(
            (
                (job.created_at, job_id)
                for job_id, job in _photo_import_jobs.items()
                if job.status in {"complete", "error"}
            ),
        )
        for _, job_id in completed[:-MAX_RETAINED_PHOTO_IMPORT_JOBS]:
            _photo_import_jobs.pop(job_id, None)


def _update_photo_import_job(
    job_id: str, *, status: Literal["queued", "processing", "complete", "error"],
    items: list[dict[str, str | None]] | None = None, error: str | None = None,
) -> None:
    with _photo_import_jobs_lock:
        job = _photo_import_jobs.get(job_id)
        if job is not None:
            job.status = status
            job.items = items
            job.error = error


def _discard_photo_import_job(job_id: str) -> None:
    with _photo_import_jobs_lock:
        _photo_import_jobs.pop(job_id, None)


async def _process_photo_import_job(job_id: str, content: bytes, language: str) -> None:
    acquired = False
    try:
        await inference_gate.acquire()
        acquired = True
        _update_photo_import_job(job_id, status="processing")
        items = None
        async for event, text in vocabulary_import.extract_words(content, language):
            if event == "result":
                items = json.loads(text)["items"]
        if items is None:
            raise homework.HomeworkServiceError("Die lokale KI hat keine Wortpaare zurückgegeben.")
        _update_photo_import_job(job_id, status="complete", items=items)
    except asyncio.CancelledError:
        _update_photo_import_job(
            job_id, status="error", error="Die Erkennung wurde unterbrochen. Bitte versuche es erneut.",
        )
        raise
    except HTTPException as error:
        _update_photo_import_job(job_id, status="error", error=str(error.detail))
    except homework.HomeworkServiceError as error:
        _update_photo_import_job(job_id, status="error", error=error.detail)
    except Exception:
        logger.exception("Vokabelimport-Job fehlgeschlagen.")
        _update_photo_import_job(
            job_id, status="error", error="Das Foto konnte nicht ausgewertet werden. Bitte versuche es erneut.",
        )
    finally:
        if acquired:
            inference_gate.release()


@router.post("/profiles/{profile_id}/lessons/{lesson_id}/imports/jobs", status_code=202)
async def create_photo_import_job(
    profile_id: int, lesson_id: int, request: Request,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        language = _lesson(conn, profile_id, lesson_id)["language"]
    finally:
        conn.close()
    _prune_photo_import_jobs()
    _prune_photo_evaluation_jobs()
    with _photo_jobs_admission_lock:
        if _pending_photo_jobs_count() >= MAX_PENDING_PHOTO_JOBS:
            raise HTTPException(
                status_code=503,
                detail="Die lokale KI-Warteschlange ist voll. Bitte versuche es gleich erneut.",
            )
        job_id = uuid4().hex
        with _photo_import_jobs_lock:
            _photo_import_jobs[job_id] = _PhotoImportJob(
                family_id=actor.family_id,
                profile_id=profile_id,
                lesson_id=lesson_id,
                created_at=monotonic(),
            )
    try:
        content = await vocabulary_import.read_photo(request)
    except BaseException:
        _discard_photo_import_job(job_id)
        raise
    task = asyncio.create_task(_process_photo_import_job(job_id, content, language))
    _import_tasks.add(task)
    task.add_done_callback(_import_tasks.discard)
    return JSONResponse(
        {"job_id": job_id, "status": "queued"},
        status_code=202,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/profiles/{profile_id}/lessons/{lesson_id}/imports/jobs/{job_id}")
def get_photo_import_job(
    profile_id: int, lesson_id: int, job_id: str,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        _lesson(conn, profile_id, lesson_id)
    finally:
        conn.close()
    _prune_photo_import_jobs()
    with _photo_import_jobs_lock:
        job = _photo_import_jobs.get(job_id)
        if job is None or (
            job.family_id != actor.family_id
            or job.profile_id != profile_id
            or job.lesson_id != lesson_id
        ):
            raise HTTPException(status_code=404, detail="Die Fotoauswertung wurde nicht gefunden.")
        payload: dict[str, object] = {"job_id": job_id, "status": job.status}
        if job.status == "complete":
            payload["items"] = job.items
        if job.status == "error":
            payload["error"] = job.error
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@router.post("/profiles/{profile_id}/lessons/{lesson_id}/imports/document-preview")
async def preview_document_import(
    profile_id: int, lesson_id: int, request: Request,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        language = _lesson(conn, profile_id, lesson_id)["language"]
    finally:
        conn.close()
    extension, content = await vocabulary_import.read_document(request)
    text = await asyncio.to_thread(vocabulary_import.extract_document_text, extension, content)
    return _import_response(vocabulary_import.extract_words_from_text(text, language))


@router.post("/profiles/{profile_id}/lessons/{lesson_id}/suggestions/preview")
async def preview_word_suggestions(
    profile_id: int, lesson_id: int, payload: WordSuggestionRequest,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        lesson = _lesson(conn, profile_id, lesson_id)
        lesson_data = _lesson_data(lesson["encrypted_title"])
        stored_rows = conn.execute(
            """SELECT encrypted_content FROM vocab_words
               WHERE lesson_id = ? AND profile_id = ? AND archived_at IS NULL ORDER BY id""",
            (lesson_id, profile_id),
        ).fetchall()
        existing_words = [_word_content(row["encrypted_content"]).model_dump() for row in stored_rows]
        existing_words.extend(word.model_dump() for word in payload.draft_words)
        current_keys = [_word_key(WordPayload.model_validate(word)) for word in existing_words]
        if len(current_keys) != len(set(current_keys)):
            raise HTTPException(status_code=422, detail="Die vorhandenen Wortpaare enthalten Duplikate.")
        if len(payload.draft_words) + payload.count > 40:
            raise HTTPException(status_code=422, detail="Es können höchstens 40 Wortpaare gleichzeitig geprüft werden.")
        teacher = _teacher(conn, profile_id, lesson["language"])
        level = _level(conn, profile_id, lesson["language"], _teacher_key(teacher["agent_id"]))
        learning_context = _retrieved_learning_context(conn, profile_id, lesson["language"])
    finally:
        conn.close()
    return _import_response(vocabulary_import.suggest_words(
        language=lesson["language"],
        class_name=lesson_data["class_name"],
        title=lesson_data["title"],
        level=level,
        count=payload.count,
        existing_words=existing_words,
        learning_context=learning_context,
    ))


def _import_response(extract):
    events: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()

    async def work():
        acquired = False
        try:
            await inference_gate.acquire()
            acquired = True
            async for event in extract:
                await events.put(event)
        except asyncio.CancelledError:
            raise
        except HTTPException as error:
            await events.put(("error", str(error.detail)))
        except homework.HomeworkServiceError as error:
            await events.put(("error", error.detail))
        except Exception:
            logger.exception("Vokabelimport fehlgeschlagen.")
            await events.put(("error", "Der Vokabelimport ist fehlgeschlagen. Bitte versuche es erneut."))
        finally:
            if acquired:
                inference_gate.release()
            await events.put(None)

    async def stream():
        yield _sse("status", "Der Vokabelimport wartet auf die lokale KI.")
        task = asyncio.create_task(work())
        _import_tasks.add(task)
        task.add_done_callback(_import_tasks.discard)
        while True:
            try:
                event = await asyncio.wait_for(events.get(), timeout=IMPORT_HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                yield _sse("status", "Bitte warte: Die lokale KI arbeitet oder wartet auf eine freie Stelle.")
                continue
            if event is None:
                break
            yield _sse(*event)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )


@router.put("/profiles/{profile_id}/words/{word_id}")
def update_word(
    profile_id: int, word_id: int, payload: WordPayload,
    actor: AccountContext = Depends(require_adult),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _word(conn, profile_id, word_id)
        if _word_key(payload) in _existing_word_keys(conn, profile_id, row["lesson_id"], word_id):
            raise HTTPException(status_code=409, detail="Dieses Wortpaar ist bereits in dieser Lektion vorhanden.")
        encrypted = _encrypt(payload.model_dump())
        conn.execute("UPDATE vocab_words SET encrypted_content = ? WHERE id = ?", (encrypted, word_id))
        conn.execute(
            """INSERT INTO vocab_word_events (word_id, profile_id, type, encrypted_snapshot, created_at)
               VALUES (?, ?, 'updated', ?, ?)""",
            (word_id, profile_id, encrypted, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        return _word_response(row, payload)
    finally:
        conn.close()


@router.delete("/profiles/{profile_id}/words/{word_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_word(profile_id: int, word_id: int, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _word(conn, profile_id, word_id)
        archived_at = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE vocab_words SET archived_at = ? WHERE id = ?", (archived_at, word_id))
        conn.execute(
            """INSERT INTO vocab_word_events (word_id, profile_id, type, encrypted_snapshot, created_at)
               VALUES (?, ?, 'archived', ?, ?)""",
            (word_id, profile_id, row["encrypted_content"], archived_at),
        )
        conn.commit()
    finally:
        conn.close()


def _snapshot(value: str) -> TestSnapshot:
    try:
        return TestSnapshot.model_validate(_decrypt(value))
    except ValidationError:
        logger.error("Gespeicherte Übungsdaten sind ungültig.")
        raise HTTPException(status_code=503, detail="Die Übung konnte nicht gelesen werden.") from None


def _results(value: str) -> StoredResults:
    try:
        result = StoredResults.model_validate(_decrypt(value))
        if {item.position for item in result.items} != {1, 2, 3, 4, 5}:
            raise ValueError("Invalid positions")
        return result
    except (ValidationError, ValueError):
        logger.error("Gespeicherte Bewertungen sind ungültig.")
        raise HTTPException(status_code=503, detail="Die Bewertungen konnten nicht gelesen werden.") from None


def _stored_completion_request(value: str) -> dict:
    data = _decrypt(value)
    try:
        results = sorted(
            (Assessment.model_validate(item) for item in data["results"]), key=lambda item: item.position
        )
        if {item.position for item in results} != {1, 2, 3, 4, 5} or len(results) != 5:
            raise ValueError("Invalid positions")
        return {"attempt_id": data["attempt_id"], "version": data["version"],
                "results": [item.model_dump() for item in results]}
    except (ValidationError, ValueError, TypeError, KeyError):
        logger.error("Gespeicherte Abschlussanfrage ist ungültig.")
        raise HTTPException(status_code=503, detail="Die Abschlussanfrage konnte nicht gelesen werden.") from None


def _attempt(conn, profile_id: int, attempt_id: int):
    row = conn.execute(
        """SELECT a.*, t.encrypted_snapshot, r.encrypted_feedback FROM vocab_attempts a
           JOIN vocab_tests t ON t.id = a.test_id AND t.profile_id = a.profile_id
           LEFT JOIN vocab_ai_reviews r ON r.attempt_id = a.id AND r.profile_id = a.profile_id
           WHERE a.profile_id = ? AND a.id = ?""",
        (profile_id, attempt_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Übung nicht gefunden.")
    return row


def _attempt_view(row) -> dict:
    snapshot = _snapshot(row["encrypted_snapshot"])
    assessments = {}
    if row["state"] == "completed":
        if row["encrypted_results"] is None:
            logger.error("Abgeschlossener Versuch enthält keine Bewertung.")
            raise HTTPException(status_code=503, detail="Die Bewertungen konnten nicht gelesen werden.")
        assessments = {item.position: item for item in _results(row["encrypted_results"]).items}
    items = []
    for position, item in enumerate(snapshot.items, start=1):
        entry = {"position": position, "question": item.content.translation}
        if row["state"] in ("review", "completed"):
            entry["solution"] = item.content.foreign
        if position in assessments:
            assessment = assessments[position]
            entry.update(status=assessment.status, progress_updated=assessment.progress_updated, categories=assessment.categories)
            if assessment.correction is not None:
                entry["correction"] = assessment.correction.model_dump()
        items.append(entry)
    feedback = None
    if row["encrypted_feedback"] is not None:
        try:
            feedback = vocabulary_evaluation.Evaluation.model_validate(_decrypt(row["encrypted_feedback"])).model_dump()
        except ValidationError:
            logger.error("Gespeicherte KI-Bewertung ist ungültig.")
            raise HTTPException(status_code=503, detail="Die KI-Bewertung konnte nicht gelesen werden.") from None
    return {
        "id": row["id"], "test_id": row["test_id"], "language": row["language"],
        "state": row["state"], "version": row["version"],
        "completed_date": row["completed_date"], "items": items, "feedback": feedback,
        "teacher_name": snapshot.teacher_name, "focus_category": snapshot.focus_category,
        "focus_positions": snapshot.focus_positions,
    }


def _require_open_slot(conn, profile_id: int, language: str):
    if conn.execute(
        """SELECT 1 FROM vocab_attempts
           WHERE profile_id = ? AND language = ? AND state IN ('draft', 'review')""",
        (profile_id, language),
    ).fetchone():
        raise HTTPException(status_code=409, detail="Für diese Sprache ist bereits eine Übung offen.")


def _focus_category(conn, profile_id: int, language: str) -> str | None:
    row = conn.execute(
        """SELECT category FROM vocab_weaknesses
           WHERE profile_id = ? AND language = ? AND active = 1
           ORDER BY score DESC, last_increased_event_id DESC, category ASC LIMIT 1""",
        (profile_id, language),
    ).fetchone()
    return row["category"] if row else None


def _retrieved_learning_context(conn, profile_id: int, language: str) -> dict:
    focuses = [
        {"category": row["category"], "score": row["score"]}
        for row in conn.execute(
            """SELECT category, score FROM vocab_weaknesses
               WHERE profile_id = ? AND language = ? AND active = 1
               ORDER BY score DESC, last_increased_event_id DESC, category ASC LIMIT 3""",
            (profile_id, language),
        )
    ]
    examples = []
    if focuses:
        rows = conn.execute(
            """SELECT ww.category, w.encrypted_content
               FROM vocab_word_weaknesses ww
               JOIN vocab_words w ON w.id = ww.word_id AND w.profile_id = ww.profile_id
               JOIN vocab_word_events e ON e.id = ww.word_event_id
                 AND e.word_id = ww.word_id AND e.profile_id = ww.profile_id
                 AND e.type IN ('created', 'updated')
               JOIN vocab_weaknesses focus ON focus.profile_id = ww.profile_id
                 AND focus.language = w.language AND focus.category = ww.category AND focus.active = 1
               WHERE ww.profile_id = ? AND w.language = ? AND w.archived_at IS NULL
                 AND ww.category IN (
                   SELECT category FROM vocab_weaknesses
                   WHERE profile_id = ? AND language = ? AND active = 1
                   ORDER BY score DESC, last_increased_event_id DESC, category ASC LIMIT 3
                 )
               ORDER BY focus.score DESC, focus.last_increased_event_id DESC, ww.category, ww.word_id
               LIMIT 6""",
            (profile_id, language, profile_id, language),
        ).fetchall()
        examples = [
            {"category": row["category"], **_word_content(row["encrypted_content"]).model_dump()}
            for row in rows
        ]
    return {"focuses": focuses, "examples": examples}


def _teacher_key(agent_id: int | None) -> str:
    return f"agent:{agent_id}" if agent_id is not None else "standard"


def _level(conn, profile_id: int, language: str, teacher_key: str) -> int:
    row = conn.execute(
        "SELECT level FROM vocab_levels WHERE profile_id = ? AND language = ? AND teacher_key = ?",
        (profile_id, language, teacher_key),
    ).fetchone()
    return row["level"] if row else 5


def _apply_level(conn, profile_id: int, language: str, attempt_id: int, teacher_key: str, results: StoredResults):
    previous = conn.execute(
        """SELECT a.encrypted_results FROM vocab_level_events e
           JOIN vocab_attempts a ON a.id = e.attempt_id
           WHERE e.profile_id = ? AND e.language = ? AND e.teacher_key = ?
           ORDER BY e.id DESC LIMIT 2""",
        (profile_id, language, teacher_key),
    ).fetchall()
    rounds = []
    for row in previous:
        if row["encrypted_results"] is None:
            logger.error("Ein Niveauereignis enthält keine Bewertung.")
            raise HTTPException(status_code=503, detail="Das Lernniveau konnte nicht aktualisiert werden.")
        rounds.append([item.status for item in _results(row["encrypted_results"]).items])
    rounds.append([item.status for item in results.items])
    old_level = _level(conn, profile_id, language, teacher_key)
    new_level = vocabulary.next_level(old_level, rounds)
    conn.execute(
        """INSERT INTO vocab_levels (profile_id, language, teacher_key, level) VALUES (?, ?, ?, ?)
           ON CONFLICT(profile_id, language, teacher_key) DO UPDATE SET level = excluded.level""",
        (profile_id, language, teacher_key, new_level),
    )
    conn.execute(
        """INSERT INTO vocab_level_events
           (attempt_id, profile_id, language, teacher_key, old_level, new_level)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (attempt_id, profile_id, language, teacher_key, old_level, new_level),
    )


def _rebuild_learning(conn, profile_id: int, language: str, word_id: int, update_word: bool):
    rows = conn.execute(
        """SELECT a.id, a.completed_date, a.encrypted_results, t.encrypted_snapshot
           FROM vocab_attempts a JOIN vocab_tests t ON t.id = a.test_id AND t.profile_id = a.profile_id
           WHERE a.profile_id = ? AND a.language = ? AND a.state = 'completed' ORDER BY a.id""",
        (profile_id, language),
    ).fetchall()
    word = conn.execute(
        "SELECT due_date FROM vocab_words WHERE id = ? AND profile_id = ?", (word_id, profile_id)
    ).fetchone()
    if word is None:
        logger.error("Eine korrigierte Vokabel fehlt.")
        raise HTTPException(status_code=503, detail="Der Lernstand konnte nicht aktualisiert werden.")
    box_level = 1
    due_date = date.fromisoformat(word["due_date"])
    conn.execute("DELETE FROM vocab_weakness_events WHERE profile_id = ? AND language = ?", (profile_id, language))
    conn.execute(
        """DELETE FROM vocab_word_weaknesses WHERE profile_id = ?
           AND word_id IN (SELECT id FROM vocab_words WHERE profile_id = ? AND language = ?)""",
        (profile_id, profile_id, language),
    )
    conn.execute("DELETE FROM vocab_weaknesses WHERE profile_id = ? AND language = ?", (profile_id, language))
    conn.execute("DELETE FROM vocab_level_events WHERE profile_id = ? AND language = ?", (profile_id, language))
    conn.execute("DELETE FROM vocab_levels WHERE profile_id = ? AND language = ?", (profile_id, language))
    for row in rows:
        if row["encrypted_results"] is None or row["completed_date"] is None:
            logger.error("Eine abgeschlossene Übung enthält unvollständige Lernstandsdaten.")
            raise HTTPException(status_code=503, detail="Der Lernstand konnte nicht aktualisiert werden.")
        snapshot = _snapshot(row["encrypted_snapshot"])
        results = _results(row["encrypted_results"])
        for assessment, item in zip(sorted(results.items, key=lambda value: value.position), snapshot.items):
            if not assessment.progress_updated:
                continue
            if update_word and item.word_id == word_id:
                box_level, due_date = vocabulary.next_box(
                    box_level, assessment.status, date.fromisoformat(row["completed_date"]), due_date
                )
            _apply_weaknesses(conn, profile_id, language, row["id"], item, assessment)
        if snapshot.teacher_key is not None:
            _apply_level(conn, profile_id, language, row["id"], snapshot.teacher_key, results)
    if update_word:
        conn.execute(
            "UPDATE vocab_words SET box_level = ?, due_date = ? WHERE id = ? AND profile_id = ?",
            (box_level, due_date.isoformat(), word_id, profile_id),
        )


@router.get("/profiles/{profile_id}/progress")
def progress(
    profile_id: int, language: str = Query(min_length=1, max_length=50),
    actor: AccountContext = Depends(require_authenticated),
):
    language = _language(language)
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN")
        check_child_profile_access(conn, actor, profile_id)
        rows = conn.execute(
            """SELECT category, score, active, resolved FROM vocab_weaknesses
               WHERE profile_id = ? AND language = ? ORDER BY category""",
            (profile_id, language),
        ).fetchall()
        teacher = _teacher(conn, profile_id, language)
        return {
            "focus": _focus_category(conn, profile_id, language),
            "level": _level(conn, profile_id, language, _teacher_key(teacher["agent_id"])),
            "teacher_name": teacher["agent_name"],
            "items": [
                {"category": row["category"], "score": row["score"],
                 "state": "active" if row["active"] else "resolved" if row["score"] == 0 and row["resolved"] else "learning"}
                for row in rows
            ],
        }
    finally:
        conn.close()


def _apply_weaknesses(conn, profile_id: int, language: str, attempt_id: int, item: SnapshotItem, assessment: Assessment):
    if assessment.status == "nicht_beurteilbar":
        return
    if assessment.status == "korrekt":
        categories = [
            row["category"] for row in conn.execute(
                """SELECT category FROM vocab_word_weaknesses
                   WHERE profile_id = ? AND word_id = ? AND word_event_id = ? ORDER BY category""",
                (profile_id, item.word_id, item.word_event_id),
            )
        ]
    else:
        categories = assessment.categories
    for category in categories:
        if assessment.status in ("fast", "falsch"):
            conn.execute(
                """INSERT INTO vocab_word_weaknesses (profile_id, word_id, word_event_id, category)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(profile_id, word_id, category)
                   DO UPDATE SET word_event_id = excluded.word_event_id""",
                (profile_id, item.word_id, item.word_event_id, category),
            )
        row = conn.execute(
            """SELECT score, active, resolved, last_increased_event_id FROM vocab_weaknesses
               WHERE profile_id = ? AND language = ? AND category = ?""",
            (profile_id, language, category),
        ).fetchone()
        if row is None and assessment.status == "korrekt":
            logger.error("Eine Schwerpunktzuordnung hat keinen zugehörigen Stand.")
            raise HTTPException(status_code=503, detail="Der Lernstand konnte nicht aktualisiert werden.")
        old_score = row["score"] if row else 0
        score, active, resolved = vocabulary.next_weakness(
            old_score, bool(row["active"]) if row else False, bool(row["resolved"]) if row else False,
            assessment.status,
        )
        change = score - old_score
        if not change:
            continue
        event = conn.execute(
            """INSERT INTO vocab_weakness_events
               (attempt_id, profile_id, language, word_id, word_event_id, category, change)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (attempt_id, profile_id, language, item.word_id, item.word_event_id, category, change),
        )
        last_increased = event.lastrowid if change > 0 else row["last_increased_event_id"]
        conn.execute(
            """INSERT INTO vocab_weaknesses
               (profile_id, language, category, score, active, resolved, last_increased_event_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(profile_id, language, category) DO UPDATE SET
               score = excluded.score, active = excluded.active, resolved = excluded.resolved,
               last_increased_event_id = excluded.last_increased_event_id""",
            (profile_id, language, category, score, int(active), int(resolved), last_increased),
        )


def _new_attempt(conn, profile_id: int, test_id: int, language: str) -> int:
    _require_open_slot(conn, profile_id, language)
    cursor = conn.execute(
        """INSERT INTO vocab_attempts (test_id, profile_id, language, state, version, started_at)
           VALUES (?, ?, ?, 'draft', 1, ?)""",
        (test_id, profile_id, language, datetime.now(timezone.utc).isoformat()),
    )
    return cursor.lastrowid


@router.get("/profiles/{profile_id}/tests")
def list_tests(
    profile_id: int, language: str = Query(min_length=1, max_length=50),
    actor: AccountContext = Depends(require_authenticated),
):
    language = _language(language)
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        rows = conn.execute(
            """SELECT t.id, t.language, t.last_completed_date, a.id AS attempt_id, a.state, a.version, a.completed_date
               FROM vocab_tests t JOIN vocab_attempts a ON a.test_id = t.id AND a.profile_id = t.profile_id
               WHERE t.profile_id = ? AND t.language = ? ORDER BY a.id DESC""",
            (profile_id, language),
        ).fetchall()
        today = vocabulary.family_today().isoformat()
        has_open = any(row["state"] in ("draft", "review") for row in rows)
        return [
            {"id": row["id"], "language": row["language"], "attempt_id": row["attempt_id"],
             "state": row["state"], "version": row["version"], "completed_date": row["completed_date"],
             "can_repeat": not has_open and (row["last_completed_date"] is None or row["last_completed_date"] < today)}
            for row in rows
        ]
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/tests", status_code=status.HTTP_201_CREATED)
def create_test(profile_id: int, payload: StartTest, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        _require_open_slot(conn, profile_id, payload.language)
        rows = conn.execute(
            """SELECT w.*, (SELECT MAX(e.id) FROM vocab_word_events e
                            WHERE e.word_id = w.id AND e.type IN ('created', 'updated')) AS word_event_id
               FROM vocab_words w WHERE w.profile_id = ? AND w.language = ?
               AND w.archived_at IS NULL AND w.due_date <= ? ORDER BY w.due_date, w.id""",
            (profile_id, payload.language, vocabulary.family_today().isoformat()),
        ).fetchall()
        focus = _focus_category(conn, profile_id, payload.language)
        focus_words = set()
        if focus:
            focus_words = {
                (row["word_id"], row["word_event_id"])
                for row in conn.execute(
                    """SELECT word_id, word_event_id FROM vocab_word_weaknesses
                       WHERE profile_id = ? AND category = ?""", (profile_id, focus)
                )
            }
        items = []
        seen = set()
        focus_positions = []

        def append_word(row):
            content = _word_content(row["encrypted_content"])
            key = _word_key(content)
            if key in seen:
                return False
            if row["word_event_id"] is None:
                logger.error("Eine Vokabel hat keine gespeicherte Ursprungsversion.")
                raise HTTPException(status_code=503, detail="Die Übung konnte nicht erstellt werden.")
            seen.add(key)
            items.append(SnapshotItem(word_id=row["id"], word_event_id=row["word_event_id"], content=content))
            return True

        for row in rows:
            if (row["id"], row["word_event_id"]) in focus_words and append_word(row):
                focus_positions.append(len(items))
                if len(focus_positions) == 2:
                    break
        for row in rows:
            append_word(row)
            if len(items) == 5:
                break
        if len(items) < 5:
            raise HTTPException(
                status_code=409,
                detail=f"Es sind nur {len(items)} unterschiedliche Wörter fällig. Für eine Übung werden fünf benötigt.",
            )
        teacher = _teacher(conn, profile_id, payload.language)
        prompt = None
        if teacher["agent_id"] is not None:
            prompt = conn.execute("SELECT system_prompt FROM ai_agents WHERE id = ?", (teacher["agent_id"],)).fetchone()[0]
        snapshot = TestSnapshot(
            items=items, teacher_name=teacher["agent_name"], teacher_prompt=prompt,
            teacher_key=_teacher_key(teacher["agent_id"]),
            focus_category=focus if focus_positions else None, focus_positions=focus_positions,
        )
        cursor = conn.execute(
            """INSERT INTO vocab_tests (profile_id, language, encrypted_snapshot, created_at)
               VALUES (?, ?, ?, ?)""",
            (profile_id, payload.language, _encrypt(snapshot.model_dump()), datetime.now(timezone.utc).isoformat()),
        )
        attempt_id = _new_attempt(conn, profile_id, cursor.lastrowid, payload.language)
        result = _attempt_view(_attempt(conn, profile_id, attempt_id))
        conn.commit()
        return result
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/tests/{test_id}/attempts", status_code=status.HTTP_201_CREATED)
def repeat_test(profile_id: int, test_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        test = conn.execute(
            "SELECT * FROM vocab_tests WHERE id = ? AND profile_id = ?", (test_id, profile_id)
        ).fetchone()
        if test is None:
            raise HTTPException(status_code=404, detail="Übung nicht gefunden.")
        if test["last_completed_date"] and test["last_completed_date"] >= vocabulary.family_today().isoformat():
            raise HTTPException(status_code=409, detail="Diese Übung kann frühestens am nächsten Kalendertag wiederholt werden.")
        attempt_id = _new_attempt(conn, profile_id, test_id, test["language"])
        result = _attempt_view(_attempt(conn, profile_id, attempt_id))
        conn.commit()
        return result
    finally:
        conn.close()


@router.get("/profiles/{profile_id}/attempts/{attempt_id}")
def get_attempt(profile_id: int, attempt_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        return _attempt_view(_attempt(conn, profile_id, attempt_id))
    finally:
        conn.close()


def _prune_photo_evaluation_jobs() -> None:
    now = monotonic()
    with _photo_evaluation_jobs_lock:
        expired = [
            job_id for job_id, job in _photo_evaluation_jobs.items()
            if job.status in {"complete", "error"}
            and now - job.created_at > PHOTO_EVALUATION_JOB_TTL_SECONDS
        ]
        for job_id in expired:
            _photo_evaluation_jobs.pop(job_id, None)
        completed = sorted(
            (
                (job.created_at, job_id)
                for job_id, job in _photo_evaluation_jobs.items()
                if job.status in {"complete", "error"}
            ),
        )
        for _, job_id in completed[:-MAX_RETAINED_PHOTO_EVALUATION_JOBS]:
            _photo_evaluation_jobs.pop(job_id, None)


def _update_photo_evaluation_job(
    job_id: str, *, status: Literal["queued", "processing", "complete", "error"],
    error: str | None = None,
) -> None:
    with _photo_evaluation_jobs_lock:
        job = _photo_evaluation_jobs.get(job_id)
        if job is not None:
            job.status = status
            job.error = error


def _discard_photo_evaluation_job(job_id: str) -> None:
    with _photo_evaluation_jobs_lock:
        _photo_evaluation_jobs.pop(job_id, None)


def _persist_photo_evaluation(
    content: bytes,
    uploaded_at: datetime,
    feedback: vocabulary_evaluation.Evaluation,
    actor: AccountContext,
    profile_id: int,
    attempt_id: int,
    version: int,
) -> None:
    family = database.get_db_connection(actor.db_file)
    try:
        def save_review(transaction):
            check_child_profile_access(transaction, actor, profile_id)
            current = _attempt(transaction, profile_id, attempt_id)
            if current["state"] != "draft" or current["version"] != version:
                raise HTTPException(status_code=409, detail="Die Übung wurde inzwischen geändert. Bitte neu laden.")
            key = uuid4().hex
            transaction.execute(
                """INSERT INTO vocab_photo_keys (attempt_id, profile_id, photo_key) VALUES (?, ?, ?)
                   ON CONFLICT(attempt_id) DO UPDATE SET profile_id = excluded.profile_id, photo_key = excluded.photo_key""",
                (attempt_id, profile_id, key),
            )
            transaction.execute(
                """INSERT INTO vocab_ai_reviews (attempt_id, profile_id, encrypted_feedback) VALUES (?, ?, ?)
                   ON CONFLICT(attempt_id) DO UPDATE SET encrypted_feedback = excluded.encrypted_feedback""",
                (attempt_id, profile_id, _encrypt(feedback.model_dump())),
            )
            transaction.execute(
                "UPDATE vocab_attempts SET state = 'review', version = version + 1 WHERE id = ?", (attempt_id,)
            )
            return key

        vocabulary_photos.save_photo(
            family, actor.family_id, profile_id, actor.db_file, content, uploaded_at, save_review,
        )
    finally:
        family.close()


async def _process_photo_evaluation_job(
    job_id: str,
    content: bytes,
    uploaded_at: datetime,
    language: str,
    items: list[dict[str, int | str]],
    teacher_prompt: str | None,
    level: int | None,
    actor: AccountContext,
    profile_id: int,
    attempt_id: int,
    version: int,
) -> None:
    acquired = False
    try:
        await inference_gate.acquire()
        acquired = True
        _update_photo_evaluation_job(job_id, status="processing")
        feedback = await vocabulary_evaluation.evaluate(content, language, items, teacher_prompt, level)
        await asyncio.to_thread(
            _persist_photo_evaluation, content, uploaded_at, feedback, actor, profile_id, attempt_id, version,
        )
        _update_photo_evaluation_job(job_id, status="complete")
    except asyncio.CancelledError:
        _update_photo_evaluation_job(
            job_id, status="error", error="Die Auswertung wurde unterbrochen. Bitte versuche es erneut.",
        )
        raise
    except HTTPException as error:
        _update_photo_evaluation_job(job_id, status="error", error=str(error.detail))
    except homework.HomeworkServiceError as error:
        _update_photo_evaluation_job(job_id, status="error", error=error.detail)
    except Exception:
        logger.exception("Auswertung des Vokabelfotos fehlgeschlagen.")
        _update_photo_evaluation_job(
            job_id, status="error",
            error="Das Foto konnte nicht ausgewertet werden. Bitte versuche es erneut oder bewerte selbst.",
        )
    finally:
        if acquired:
            inference_gate.release()


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/photo-evaluation", status_code=202)
async def evaluate_photo(
    profile_id: int, attempt_id: int, request: Request,
    actor: AccountContext = Depends(require_authenticated),
):
    version_text = request.headers.get("x-vocabulary-version", "")
    if not version_text.isascii() or not version_text.isdecimal() or len(version_text) > 10 or int(version_text) < 1:
        raise HTTPException(status_code=422, detail="Die Übungsversion ist ungültig.")
    version = int(version_text)
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        row = _attempt(conn, profile_id, attempt_id)
        if row["state"] != "draft" or row["version"] != version:
            raise HTTPException(status_code=409, detail="Die Übung wurde bereits geändert. Bitte neu laden.")
        snapshot = _snapshot(row["encrypted_snapshot"])
        language = row["language"]
        level = _level(conn, profile_id, language, snapshot.teacher_key) if snapshot.teacher_key else None
    finally:
        conn.close()

    _prune_photo_import_jobs()
    _prune_photo_evaluation_jobs()
    with _photo_jobs_admission_lock:
        if _pending_photo_jobs_count() >= MAX_PENDING_PHOTO_JOBS:
            raise HTTPException(
                status_code=503,
                detail="Die lokale KI-Warteschlange ist voll. Bitte versuche es gleich erneut.",
            )
        job_id = uuid4().hex
        with _photo_evaluation_jobs_lock:
            _photo_evaluation_jobs[job_id] = _PhotoEvaluationJob(
                family_id=actor.family_id,
                profile_id=profile_id,
                attempt_id=attempt_id,
                created_at=monotonic(),
            )
    try:
        content = await vocabulary_import.read_photo(request)
    except BaseException:
        _discard_photo_evaluation_job(job_id)
        raise

    uploaded_at = datetime.now(timezone.utc)
    items = [
        {"position": position, "question": item.content.translation, "solution": item.content.foreign}
        for position, item in enumerate(snapshot.items, start=1)
    ]
    task = asyncio.create_task(_process_photo_evaluation_job(
        job_id, content, uploaded_at, language, items, snapshot.teacher_prompt, level,
        actor, profile_id, attempt_id, version,
    ))
    _import_tasks.add(task)
    task.add_done_callback(_import_tasks.discard)
    return JSONResponse(
        {"job_id": job_id, "status": "queued"},
        status_code=202,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/profiles/{profile_id}/attempts/{attempt_id}/photo-evaluation/jobs/{job_id}")
def get_photo_evaluation_job(
    profile_id: int, attempt_id: int, job_id: str,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        _attempt(conn, profile_id, attempt_id)
    finally:
        conn.close()
    _prune_photo_evaluation_jobs()
    with _photo_evaluation_jobs_lock:
        job = _photo_evaluation_jobs.get(job_id)
        if job is None or (
            job.family_id != actor.family_id
            or job.profile_id != profile_id
            or job.attempt_id != attempt_id
        ):
            raise HTTPException(status_code=404, detail="Die Fotoauswertung wurde nicht gefunden.")
        payload: dict[str, object] = {"job_id": job_id, "status": job.status}
        if job.status == "error":
            payload["error"] = job.error
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


def _photo_key(conn, profile_id: int, attempt_id: int) -> str:
    _attempt(conn, profile_id, attempt_id)
    row = conn.execute(
        "SELECT photo_key FROM vocab_photo_keys WHERE attempt_id = ? AND profile_id = ?", (attempt_id, profile_id)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Das Foto ist nicht mehr verfügbar.")
    return row["photo_key"]


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/photo-token")
def photo_token(profile_id: int, attempt_id: int, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        key = _photo_key(conn, profile_id, attempt_id)
        return JSONResponse(
            {"token": vocabulary_photos.issue_token(actor.family_id, actor.id, profile_id, key)},
            headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
        )
    finally:
        conn.close()


@router.get("/profiles/{profile_id}/attempts/{attempt_id}/photo")
def photo(profile_id: int, attempt_id: int, request: Request, actor: AccountContext = Depends(require_adult)):
    conn = database.get_db_connection()
    try:
        check_child_profile_access(conn, actor, profile_id)
        key = _photo_key(conn, profile_id, attempt_id)
        content, content_type = vocabulary_photos.consume_photo(
            actor.family_id, actor.id, profile_id, key, request.headers.get("x-vocabulary-photo-token", "")
        )
        return Response(content, media_type=content_type, headers={
            "Cache-Control": "no-store", "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'",
        })
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/reveal")
def reveal_attempt(
    profile_id: int, attempt_id: int, payload: VersionPayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _attempt(conn, profile_id, attempt_id)
        if row["state"] != "draft" or row["version"] != payload.version:
            raise HTTPException(status_code=409, detail="Die Übung wurde bereits geändert. Bitte neu laden.")
        conn.execute("UPDATE vocab_attempts SET state = 'review', version = version + 1 WHERE id = ?", (attempt_id,))
        result = _attempt_view(_attempt(conn, profile_id, attempt_id))
        conn.commit()
        return result
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_attempt(
    profile_id: int, attempt_id: int, payload: VersionPayload,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _attempt(conn, profile_id, attempt_id)
        if row["state"] not in ("draft", "review") or row["version"] != payload.version:
            raise HTTPException(status_code=409, detail="Die Übung wurde bereits geändert. Bitte neu laden.")
        conn.execute("UPDATE vocab_attempts SET state = 'cancelled', version = version + 1 WHERE id = ?", (attempt_id,))
        conn.commit()
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/complete")
def complete_attempt(
    profile_id: int, attempt_id: int, payload: CompleteAttempt,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _attempt(conn, profile_id, attempt_id)
        sorted_results = sorted(payload.results, key=lambda item: item.position)
        request = {"attempt_id": attempt_id, "version": payload.version,
                   "results": [item.model_dump() for item in sorted_results]}
        command = conn.execute(
            "SELECT * FROM vocab_commands WHERE profile_id = ? AND command_id = ?",
            (profile_id, str(payload.command_id)),
        ).fetchone()
        if command is not None:
            if _stored_completion_request(command["encrypted_request"]) != request or command["attempt_id"] != attempt_id:
                raise HTTPException(status_code=409, detail="Diese Abschlusskennung wurde bereits anders verwendet.")
            return _attempt_view(row)
        if row["state"] != "review" or row["version"] != payload.version:
            raise HTTPException(status_code=409, detail="Die Übung wurde bereits geändert. Bitte neu laden.")
        today = vocabulary.family_today()
        snapshot = _snapshot(row["encrypted_snapshot"])
        stored = []
        for assessment, item in zip(sorted_results, snapshot.items):
            word = conn.execute(
                """SELECT w.*, (SELECT MAX(e.id) FROM vocab_word_events e
                                 WHERE e.word_id = w.id AND e.type IN ('created', 'updated')) AS word_event_id
                   FROM vocab_words w WHERE w.id = ? AND w.profile_id = ?""",
                (item.word_id, profile_id),
            ).fetchone()
            unchanged = word is not None and word["archived_at"] is None and word["word_event_id"] == item.word_event_id
            if unchanged:
                level, due = vocabulary.next_box(
                    word["box_level"], assessment.status, today, date.fromisoformat(word["due_date"])
                )
                conn.execute(
                    "UPDATE vocab_words SET box_level = ?, due_date = ? WHERE id = ?",
                    (level, due.isoformat(), item.word_id),
                )
                _apply_weaknesses(conn, profile_id, row["language"], attempt_id, item, assessment)
            stored.append(StoredAssessment(**assessment.model_dump(), progress_updated=unchanged))
        results = StoredResults(items=stored)
        encrypted = _encrypt(results.model_dump())
        conn.execute(
            """UPDATE vocab_attempts SET state = 'completed', version = version + 1,
               completed_at = ?, completed_date = ?, encrypted_results = ? WHERE id = ?""",
            (datetime.now(timezone.utc).isoformat(), today.isoformat(), encrypted, attempt_id),
        )
        conn.execute("UPDATE vocab_tests SET last_completed_date = ? WHERE id = ?", (today.isoformat(), row["test_id"]))
        if snapshot.teacher_key is not None:
            _apply_level(conn, profile_id, row["language"], attempt_id, snapshot.teacher_key, results)
        conn.execute(
            "INSERT INTO vocab_commands (profile_id, command_id, encrypted_request, attempt_id) VALUES (?, ?, ?, ?)",
            (profile_id, str(payload.command_id), _encrypt(request), attempt_id),
        )
        result = _attempt_view(_attempt(conn, profile_id, attempt_id))
        counts = {key: sum(item.status == key for item in sorted_results)
                  for key in ("korrekt", "fast", "falsch", "nicht_beurteilbar")}
        body = (
            f"{row['language']}: {counts['korrekt']} richtig, {counts['fast']} fast richtig, "
            f"{counts['falsch']} falsch, {counts['nicht_beurteilbar']} nicht bewertet."
        )
        feedback = result["feedback"]
        if feedback is not None:
            stars = feedback["handwriting"]["stars"]
            body += f" Schriftbild: {stars}/5 Sterne." if stars is not None else " Schriftbild nicht sicher bewertbar."
            if any(item.status != suggestion["status"] for item, suggestion in zip(sorted_results, feedback["items"])):
                body += " Mindestens eine Bewertung weicht vom KI-Vorschlag ab."
            if feedback["image_notice"] in ("moeglicherweise_gedruckt", "moeglicherweise_bildschirm"):
                body += " Die KI meldet eine mögliche Bildauffälligkeit; das ist kein sicherer Nachweis."
        family_messages.add_message(
            conn, "vocabulary_completed", profile_id, attempt_id,
            family_messages.MessageContent(
                title="Vokabelübung abgeschlossen", body=body, attempt_id=attempt_id, has_photo=feedback is not None,
            ),
        )
        conn.commit()
        return result
    finally:
        conn.close()


@router.post("/profiles/{profile_id}/attempts/{attempt_id}/corrections")
def correct_attempt(
    profile_id: int, attempt_id: int, payload: CorrectAttempt,
    actor: AccountContext = Depends(require_authenticated),
):
    conn = database.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        check_child_profile_access(conn, actor, profile_id)
        row = _attempt(conn, profile_id, attempt_id)
        command = conn.execute(
            "SELECT * FROM vocab_corrections WHERE profile_id = ? AND command_id = ?",
            (profile_id, str(payload.command_id)),
        ).fetchone()
        if command is not None:
            details = _decrypt(command["encrypted_details"])
            if (command["attempt_id"] != attempt_id or command["position"] != payload.position
                    or details.get("version") != payload.version or details.get("account_id") != actor.id):
                raise HTTPException(status_code=409, detail="Diese Korrekturkennung wurde bereits anders verwendet.")
            return _attempt_view(row)
        if row["state"] != "completed" or row["version"] != payload.version:
            raise HTTPException(status_code=409, detail="Die Übung wurde bereits geändert. Bitte neu laden.")
        if row["encrypted_results"] is None:
            logger.error("Abgeschlossener Versuch enthält keine Bewertung.")
            raise HTTPException(status_code=503, detail="Die Bewertungen konnten nicht gelesen werden.")
        results = _results(row["encrypted_results"])
        assessment = next(item for item in results.items if item.position == payload.position)
        if assessment.status == "korrekt" or assessment.correction is not None:
            raise HTTPException(status_code=409, detail="Diese Antwort ist bereits als richtig bewertet.")
        snapshot = _snapshot(row["encrypted_snapshot"])
        item = snapshot.items[payload.position - 1]
        correction = CorrectionInfo(
            original_status=assessment.status, corrected_at=datetime.now(timezone.utc).isoformat(), account_id=actor.id
        )
        details = {
            "version": payload.version, "account_id": actor.id,
            "original_status": assessment.status, "original_categories": assessment.categories,
            "corrected_at": correction.corrected_at,
        }
        assessment.status = "korrekt"
        assessment.categories = []
        assessment.correction = correction
        correction_event = conn.execute(
            """INSERT INTO vocab_corrections
               (profile_id, attempt_id, position, command_id, encrypted_details) VALUES (?, ?, ?, ?, ?)""",
            (profile_id, attempt_id, payload.position, str(payload.command_id), _encrypt(details)),
        )
        conn.execute(
            "UPDATE vocab_attempts SET encrypted_results = ?, version = version + 1 WHERE id = ?",
            (_encrypt(results.model_dump()), attempt_id),
        )
        _rebuild_learning(conn, profile_id, row["language"], item.word_id, assessment.progress_updated)
        result = _attempt_view(_attempt(conn, profile_id, attempt_id))
        labels = {"fast": "Fast richtig", "falsch": "Falsch", "nicht_beurteilbar": "Nicht bewertet"}
        family_messages.add_message(
            conn, "vocabulary_corrected", profile_id, correction_event.lastrowid,
            family_messages.MessageContent(
                title="Vokabelantwort korrigiert",
                body=f"{row['language']}: Antwort {payload.position} wurde von „{labels[correction.original_status]}“ auf „Richtig“ gesetzt.",
                attempt_id=attempt_id, has_photo=row["encrypted_feedback"] is not None,
            ),
        )
        conn.commit()
        return result
    finally:
        conn.close()
