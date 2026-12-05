# Built from the repository root: `docker build -f backend/Dockerfile .`
# Every COPY path starts at the root. Stages: `runtime`, `test` and a final `production` (so a plain
# build, and Railway, get the runtime image without the tests). `test` adds the dev extra and the tests so the suite can run against the real LibreOffice:
#   docker build -f backend/Dockerfile --target test -t tlp-backend-test .
#   docker run --rm tlp-backend-test python -m pytest -q -rs
FROM python:3.12-slim AS runtime

# LibreOffice (Impress only) turns a .pptx into a PDF; pdftoppm (poppler) turns that into PNGs.
# The fonts are metric-compatible with Calibri, Cambria and Arial/Times, so slides keep their
# line breaks.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-impress poppler-utils \
        fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation2 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/pyproject.toml backend/constraints.txt ./
COPY backend/app ./app
# constraints.txt is `pip freeze` of a clean venv the suite passes in: the image installs exactly
# those versions, not whatever is newest today.
RUN pip install --no-cache-dir -c constraints.txt .

ENV TLP_SOFFICE_PATH=soffice
# The database and every uploaded or converted file live under /data. /data MUST be a mounted
# volume (on Railway, a Volume at /data): without one every redeploy starts empty and loses
# the classes, lessons and slides.
ENV TLP_DATABASE_PATH=/data/tlp.sqlite TLP_FILES_DIR=/data/files
# The directory exists so the image still starts without a volume (for a quick local run).
RUN mkdir -p /data

# One worker, one replica: job tables and caches are per-process. Never add --workers.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS test
RUN pip install --no-cache-dir -c constraints.txt ".[dev]"
COPY backend/tests ./tests
CMD ["python", "-m", "pytest", "-q", "-rs"]

# Last stage = what a plain `docker build` produces: the runtime image, without pytest or tests.
FROM runtime AS production
