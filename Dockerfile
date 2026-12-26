# ==========================================
# SortSense Pure-Python FastAPI Dockerfile
# Serves the full web application (SSR + HTMX)
# and Cloud API from a single Python image.
# ==========================================

FROM python:3.12-slim AS api

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ ./api/
COPY public/ ./public/
COPY scripts/ ./scripts/
COPY tests/ ./tests/

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "api.index:app", "--host", "0.0.0.0", "--port", "8000"]

FROM api AS fullstack
