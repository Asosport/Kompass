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

# --- python deps + models ------------------------------------------------------
FROM python:3.11-slim AS builder
ARG WHISPER_MODEL=base
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models/hf \
    FASTEMBED_CACHE_PATH=/models/fastembed

RUN python -m venv /venv
ENV PATH=/venv/bin:$PATH
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# faster-whisper pulls in PyAV (a bundled ffmpeg, ~130 MB) only to decode
# audio *files*. Kompass always hands it raw 16 kHz samples, so swap PyAV
# for a stub that fails loudly if anything ever tries to use it. CI and the
# smoke test load Whisper through this stub on every build.
RUN pip uninstall -y av \
 && site=$(python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])") \
 && mkdir "$site/av" \
 && printf '%s\n' \
      '"""Stub: Kompass feeds Whisper raw samples, so PyAV is not installed."""' \
      'def __getattr__(name):' \
      '    raise ImportError("PyAV is not installed in this image; pass audio as samples.")' \
      > "$site/av/__init__.py"

# Download the models at build time, not on first request.
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('${WHISPER_MODEL}', device='cpu', compute_type='int8')" \
 && python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"

# pip and setuptools are only needed to build the venv.
RUN python -m pip uninstall -y pip setuptools

# --- runtime -------------------------------------------------------------------
FROM python:3.11-slim AS runtime
ARG WHISPER_MODEL=base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/venv/bin:$PATH \
    HF_HOME=/models/hf \
    FASTEMBED_CACHE_PATH=/models/fastembed \
    WHISPER_MODEL=${WHISPER_MODEL} \
    STATIC_DIR=/app/static \
    DATABASE_PATH=/data/kompass.db

RUN useradd --create-home --uid 10001 kompass && mkdir -p /data && chown kompass /data
WORKDIR /app

# --chown on COPY sets ownership in the same layer. A separate `chown -R`
# step would store a second copy of every model in the image.
COPY --from=builder /venv /venv
COPY --from=builder --chown=kompass /models /models
COPY backend/app ./app
COPY backend/data/sample_audio ./data/sample_audio
COPY --from=frontend /src/dist ./static

USER kompass
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

# One worker on purpose: running meetings live in this process's memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
