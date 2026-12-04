import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.background import BackgroundTask
from starlette.datastructures import UploadFile
from starlette.responses import StreamingResponse

import database
import homework
from routers.school import check_school_access
from security import AccountContext, require_authenticated

router = APIRouter(prefix="/api/homework", tags=["Homework"])
logger = logging.getLogger(__name__)
inference_gate = homework.InferenceGate()
MAX_FORM_OVERHEAD_BYTES = 16 * 1024
MAX_SUBJECT_LENGTH = 100
MAX_HINT_LENGTH = 1000
ALLOWED_MODES = {"explain", "solve", "summarize"}


def _sse(event: str, payload: str) -> str:
    return f"event: {event}\ndata: {json.dumps({'text': payload}, ensure_ascii=False)}\n\n"


@router.post("/profiles/{user_id}/solve")
async def solve_homework(
    user_id: int,
    request: Request,
    actor: AccountContext = Depends(require_authenticated),
):
    engine = getattr(request.app.state, "homework_ocr", None)
    if engine is None:
        raise HTTPException(
            status_code=503,
            detail="Die lokale Hausaufgabenhilfe ist derzeit nicht verfügbar.",
        )

    conn = database.get_db_connection()
    try:
        check_school_access(conn, actor, user_id)
    finally:
        conn.close()

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            request_size = int(content_length)
        except ValueError:
            raise HTTPException(status_code=400, detail="Ungültige Uploadgröße.") from None
        if request_size > homework.MAX_IMAGE_BYTES + MAX_FORM_OVERHEAD_BYTES:
            raise HTTPException(status_code=413, detail="Das Foto darf höchstens 8 MB groß sein.")

    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data;"):
        raise HTTPException(status_code=415, detail="Bitte ein Foto als JPEG- oder PNG-Datei senden.")

    form = await request.form(max_files=1, max_fields=3)

    try:
        image = form.get("image")
        subject = form.get("subject", "")
        mode = form.get("mode", "")
        hint = form.get("hint", "")
        if not isinstance(image, UploadFile):
            raise HTTPException(status_code=422, detail="Bitte ein Foto auswählen.")
        if not all(isinstance(value, str) for value in (subject, mode, hint)):
            raise HTTPException(status_code=422, detail="Die Angaben zur Aufgabe sind ungültig.")
        if len(subject) > MAX_SUBJECT_LENGTH or len(hint) > MAX_HINT_LENGTH:
            raise HTTPException(status_code=422, detail="Die Angaben zur Aufgabe sind zu lang.")
        if mode not in ALLOWED_MODES:
            raise HTTPException(status_code=422, detail="Bitte eine gültige Arbeitsweise auswählen.")

        content = await image.read(homework.MAX_IMAGE_BYTES + 1)
        if len(content) > homework.MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Das Foto darf höchstens 8 MB groß sein.")
        homework.validate_image(content, image.content_type or "")
    finally:
        await form.close()

    await inference_gate.acquire()

    async def stream():
        try:
            async for event, value in homework.generate_answer(engine, content, subject, mode, hint):
                yield _sse(event, value)
        except asyncio.CancelledError:
            raise
        except homework.HomeworkServiceError as error:
            logger.info("Hausaufgabenanfrage abgebrochen: %s", error.detail)
            yield _sse("error", error.detail)
        except Exception:
            logger.exception("Unerwarteter Fehler bei der Hausaufgabenhilfe.")
            yield _sse("error", "Die Hausaufgabe konnte nicht bearbeitet werden. Bitte versuche es erneut.")

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
        },
        background=BackgroundTask(inference_gate.release),
    )
