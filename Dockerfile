FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="RenFlow" \
      org.opencontainers.image.authors="NKOCOKA" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    RENFLOW_ENV=production \
    RENFLOW_DATA_DIR=/app/data

WORKDIR /app

RUN groupadd --gid 10001 renflow \
    && useradd --uid 10001 --gid renflow --create-home renflow \
    && mkdir -p /app/data \
    && chown -R renflow:renflow /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=renflow:renflow app ./app

USER renflow

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --workers ${RENFLOW_WORKERS:-1}"]
