# Kompass: one image, one port. The API serves the built frontend, and the
# Whisper and embedding models are baked in so it starts fast and works
# without internet access (the Anthropic API excepted).

# --- frontend build ----------------------------------------------------------
FROM node:20-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npx tsc --noEmit && npx vite build

# --- runtime -------------------------------------------------------------------
FROM python:3.11-slim AS runtime

ARG WHISPER_MODEL=base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/hf \
    FASTEMBED_CACHE_PATH=/models/fastembed \
    WHISPER_MODEL=${WHISPER_MODEL} \
    STATIC_DIR=/app/static \
    DATABASE_PATH=/data/kompass.db

WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt

# Download models at build time, not on first request.
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('${WHISPER_MODEL}', device='cpu', compute_type='int8')" \
 && python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"

COPY backend/app ./app
COPY backend/data/sample_audio ./data/sample_audio
COPY --from=frontend /src/dist ./static

RUN useradd --system --uid 10001 kompass \
 && mkdir -p /data \
 && chown -R kompass /data /models
USER kompass
VOLUME ["/data"]

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

# One worker on purpose: running meetings live in this process's memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
