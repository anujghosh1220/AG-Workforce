# AG WORKFORCE backend — production-ish local image.
# NOTE: this runs the FULL stack (API + in-process scheduler + job worker).
# It is NOT a serverless function; it needs a persistent disk for SQLite
# and outputs. See CLOUD_ARCHITECTURE.md.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY tests ./tests

# Non-root user; data dirs are mounted at runtime.
RUN useradd -r -u 10001 workforce && mkdir -p /data/outputs /data/backups \
    && chown -R workforce /data /app
USER workforce

ENV OUTPUT_DIR=/data/outputs \
    DATABASE_URL=sqlite+aiosqlite:////data/agworkforce.db \
    PYTHONUNBUFFERED=1

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
