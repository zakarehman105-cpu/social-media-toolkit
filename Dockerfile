FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY frontend ./frontend
RUN mkdir -p /app/storage && useradd -m appuser && chown -R appuser /app
USER appuser
ENV STORAGE_DIR=/app/storage MAX_UPLOAD_MB=500 FILE_TTL_SECONDS=3600
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD curl -f http://localhost:8000/api/health || exit 1
CMD uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
