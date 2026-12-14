import asyncio
import io
import logging
import subprocess

from fastapi import HTTPException, Request
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000


async def read_image(request: Request) -> bytes:
    image = bytearray()
    async for chunk in request.stream():
        image.extend(chunk)
        if len(image) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="Das Foto darf höchstens 8 MB groß sein.")
    try:
        with Image.open(io.BytesIO(image)) as photo:
            if photo.format not in {"JPEG", "PNG"}:
                raise HTTPException(status_code=422, detail="Bitte ein JPEG- oder PNG-Foto auswählen.")
            if photo.width * photo.height > MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Das Foto ist zu groß.")
            photo.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(status_code=422, detail="Das Foto konnte nicht gelesen werden.")
    return bytes(image)


async def recognize_bytes(image: bytes) -> str:
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            ["tesseract", "stdin", "stdout", "-l", "deu"],
            input=image,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=503, detail="Die lokale Texterkennung ist nicht installiert.")
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=503, detail="Die Texterkennung hat zu lange gedauert.")
    if result.returncode != 0:
        logger.error("Lokale Texterkennung fehlgeschlagen (Code %s).", result.returncode)
        raise HTTPException(status_code=503, detail="Das Foto konnte nicht eingelesen werden.")
    text = result.stdout.decode("utf-8", errors="replace").strip()
    if not text:
        raise HTTPException(status_code=422, detail="Auf dem Foto wurde kein Text erkannt.")
    if len(text) > 30000:
        raise HTTPException(status_code=422, detail="Der erkannte Text ist zu lang.")
    return text


async def recognize_image(request: Request) -> dict:
    image = await read_image(request)
    return {"text": await recognize_bytes(image)}
