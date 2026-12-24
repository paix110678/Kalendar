FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/data \
    KALENDAR_DB_PATH=/data/kalender.db

WORKDIR /app

# 1. Systempakete (bleibt dauerhaft im Cache)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libgomp1 tesseract-ocr tesseract-ocr-deu \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /data

# 2. Schweres PaddlePaddle-Paket isoliert installieren (bleibt im Cache)
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url https://paddlepaddle.org.cn \
    paddlepaddle==2.6.2

# 3. Allgemeine Requirements installieren (ohne zeugnis_ocr -> bleibt im Cache!)
COPY requirements.txt requirements-homework.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    grep -v "zeugnis_ocr" requirements.txt > requirements-base.txt \
    && pip install -r requirements-base.txt -r requirements-homework.txt \
    && rm requirements-base.txt

# 4. Dein eigenes OCR-Paket ganz zum Schluss installieren (baut in Sekunden!)
COPY vendor/zeugnis_ocr-0.0.3 ./vendor/zeugnis_ocr-0.0.3
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-deps ./vendor/zeugnis_ocr-0.0.3

# 5. Anwendungscode kopieren
COPY main.py database.py auth_database.py security.py backup_service.py ocr.py homework.py ollama_config.py ollama_init.py private_data.py vocabulary.py vocabulary_import.py vocabulary_evaluation.py vocabulary_photos.py family_messages.py fixed_agents.py ./
COPY routers ./routers
RUN python -c "import main"

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
