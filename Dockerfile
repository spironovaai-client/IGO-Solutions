# syntax=docker/dockerfile:1.7
# IGO Solutions website: production image (FastAPI + Uvicorn, non-root, read-only friendly)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ENVIRONMENT=production \
    FORWARDED_ALLOW_IPS="*"

WORKDIR /srv/igo

RUN groupadd --system igo \
 && useradd --system --gid igo --home-dir /srv/igo --shell /usr/sbin/nologin igo

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=igo:igo app ./app
COPY --chown=igo:igo migrations ./migrations
COPY --chown=igo:igo alembic.ini ./
COPY --chown=igo:igo docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN mkdir -p var/media && chown -R igo:igo var

USER igo
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
# --proxy-headers + FORWARDED_ALLOW_IPS: trust X-Forwarded-* from the reverse proxy only.
# The app port is never published publicly; only the nginx container can reach it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", \
     "--proxy-headers", "--no-server-header", "--timeout-graceful-shutdown", "20"]
