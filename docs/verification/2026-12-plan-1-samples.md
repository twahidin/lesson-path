# Plan 1 verification: real decks and the container

## Real sample decks

`samples/` was empty when plan 1 was finished, so no real PowerPoint deck was converted. The
check (slide count, conversion time, anything that looks wrong) moves to plan 2.

## Container (real LibreOffice)

Built from the repository root with `backend/Dockerfile`.

- `docker build -f backend/Dockerfile --target test -t tlp-backend-test .` then
  `docker run --rm tlp-backend-test python -m pytest -q -rs`: **321 passed**, nothing skipped.
  That includes `test_real_libreoffice_converts_three_slides`, which runs (it is skipped on a
  machine without LibreOffice and pdftoppm, as on the development Mac).
- `docker build -f backend/Dockerfile -t tlp-backend .` then
  `docker run --rm tlp-backend soffice --version`: `LibreOffice 26.8.3.1 680(Build:1)`.
- The image installs from `backend/constraints.txt`, a `pip freeze` of a fresh venv in which the
  suite passes (320 passed, 1 skipped locally, where LibreOffice is absent).

## End-to-end

`cd frontend && npm run e2e`: 4 passed (the whole-lesson spec and an API-setup spec, each in
Chromium and WebKit) against a real uvicorn with the fake converter.
