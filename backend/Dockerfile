FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/data \
    KALENDAR_DB_PATH=/data/kalender.db

WORKDIR /app

COPY requirements.txt .
COPY requirements-homework.txt .
COPY vendor/zeugnis_ocr-0.0.3 ./vendor/zeugnis_ocr-0.0.3
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 libgomp1 tesseract-ocr tesseract-ocr-deu \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir \
        --index-url https://www.paddlepaddle.org.cn/packages/stable/cpu/ \
        paddlepaddle==2.6.2 \
    && pip install --no-cache-dir -r requirements.txt -r requirements-homework.txt \
    && mkdir -p /data

COPY main.py database.py auth_database.py security.py backup_service.py ocr.py homework.py ollama_config.py ollama_init.py private_data.py vocabulary.py vocabulary_import.py vocabulary_evaluation.py vocabulary_photos.py family_messages.py fixed_agents.py ./
COPY routers ./routers
RUN python -c "import main"

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
