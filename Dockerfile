# ---------- Stage 1: base (shared by the test and final stages) ----------
FROM python:3.12-slim AS base
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY checker.py app.py db.py firestore_db.py ./
COPY templates/ templates/

# ---------- Stage 2: test (the build stops here if any test fails) ----------
FROM base AS test
COPY requirements-dev.txt pytest.ini ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests/ tests/
RUN pytest -v && touch /tests-passed

# ---------- Stage 3: final (this becomes the image) ----------
FROM base AS final

# Without this line Docker would skip the test stage, because nothing needed it
COPY --from=test /tests-passed /tmp/tests-passed

# Build information, filled in when the image is built (later: by the pipeline)
ARG APP_VERSION=dev
ARG GIT_COMMIT=local
ARG BUILD_TIME=unknown
ENV APP_VERSION=$APP_VERSION \
    GIT_COMMIT=$GIT_COMMIT \
    BUILD_TIME=$BUILD_TIME \
    PORT=8080

# Don't run as root
RUN useradd --create-home pulse
USER pulse

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')" || exit 1

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 0 app:app"]
