# Revenue Intelligence — single-container image.
# Works as-is on Render, Fly.io, Railway, Koyeb and Hugging Face Spaces (Docker).

FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ENVIRONMENT=production

WORKDIR /app

# 1. Dependencies (own layer so app edits don't reinstall the heavy wheels)
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2. Application code + data
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY scripts/ ./scripts/
COPY fastapi_app.py data.csv ./

# 3. Bake the pre-cleaned cache into the image so cold starts are ~1s, not ~13s
RUN python scripts/build_cache.py

# 4. Drop privileges
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,sys,json,urllib.request; d=json.load(urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','8000')+'/api/health',timeout=4)); sys.exit(0 if d.get('data_ready') else 1)"

# Respect the platform-provided $PORT (Render, Fly, Railway...); default to 8000.
CMD ["sh", "-c", "exec uvicorn fastapi_app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
