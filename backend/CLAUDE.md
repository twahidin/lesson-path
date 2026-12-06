# backend/CLAUDE.md

FastAPI service over one SQLite file. Python 3.12; use nothing 3.13-only.

## Commands

Run everything from `backend/`, through the project venv. Bare `pytest` or `uvicorn` can pick up
the wrong interpreter.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]'   # first-time setup
.venv/bin/python -m pytest                                      # full suite
.venv/bin/python -m pytest tests/test_db.py -k migrate          # one test
.venv/bin/uvicorn app.main:app --reload                         # dev server on :8000
.venv/bin/python -m app.cli create-teacher <username> [--admin] # another account
```

The real-LibreOffice conversion test skips on a machine without `soffice`. It runs in the
container, which is the check that matters before a deploy (from the repository root):

```bash
docker build -f backend/Dockerfile --target test -t tlp-backend-test .
docker run --rm tlp-backend-test python -m pytest -q -rs   # expect 0 skipped
docker build -f backend/Dockerfile -t tlp-backend .         # the runtime image (Railway)
```

The image keeps its data in `/data` (`TLP_DATABASE_PATH`, `TLP_FILES_DIR`): mount a volume
there or every redeploy loses classes, lessons and slides.

**The suite must stay green with zero warnings.** `pyproject.toml` sets
`filterwarnings = ["error"]`, so a new warning is a failing test: fix it in the commit that
introduced it.

## Layering

Calls only go downward.

```
api/        thin HTTP routers: parse, authorise, call a service, shape the response
  |
services/   business rules; one transaction per user action
  |
db.py       connections, migrations, transactions, the clock
```

`config.py` is a pydantic-settings `Settings` singleton; every env var is `TLP_`-prefixed
(`.env.example` lists them). `core/` holds pure helpers (`codes`, `names`, `security`, `errors`);
`names` cleans and compares display names (trim, collapse whitespace, 40 characters, `casefold`
as the identity key), so students and classes share one rule.

A service that must refuse an action for a reason the user can act on raises
`core.errors.Blocked(reason)`; `main.py` answers every `Blocked` with 409 `{"detail": reason}`.

## Step types: the module registry

`app/modules/__init__.py` holds `REGISTRY`, the one place a step type is defined (`slides` and
`interactive`). A module (`modules/base.py`) provides `validate` (clean settings or `ValueError`
with a message for the teacher), `problem` (a warning when saved settings no longer fit the
lesson), `summary` (the dashboard's per-step figure, from each student's `Cell`),
`tracks_activity` (feeds "stuck") and `stuck_needs_report` (stuck only once the step has a
`step_states` row from that student in this run with more than time on screen: the
interactive's, so a page that makes no calls never flags its class) and, optionally, `detail`
and `student_events` (the teacher's detail routes look them up with `getattr`; a module without
them answers 404). An interactive's per-student state lives in `services/step_states.py`; a step
holding students' work is never removed nor retyped. **Work** is a kept event or a
`step_states` row with saved state, progress, a score, completion or `events > 0`
(`lessons.STATE_WORK`); a row with only seconds or dropped events is no one's, and
`replace_steps` deletes those of a removed or retyped step first. Nothing else
switches on a type name; an unknown stored type answers 500, so never rename or remove one that
has shipped. The front end mirrors the list in `src/modules/registry.tsx`
(`registry.test.ts` fails when they differ).

## Handouts, answers and interactives

- `services/docx_reader.py` turns a `.docx` into sections of `blocks` (highlight or run shading
  marks a blank); `handouts.py` stores them and re-matches blanks on a re-upload (four stages,
  shared answer first; a blank with no context carries only by a shared answer); `answers.py`
  saves and marks a student's blanks. **Answers are never in `blocks` nor in the snapshot**
  (`tests/test_secrecy.py`); release hands them over.
- Blank saves and interactive reports never bump `runs.rev` / `run_members.rev`; release does.
  `handouts.edit_blank` changes the version only when a blank's answers or match case really
  change while a live run of the lesson has released its answers: then it bumps the version and
  every live run's rev in the same transaction (each snapshot carries the version).
  Late writes get 10 s of grace after release or end. Interactive writes accept `open` or
  `review`, refuse `locked`, and only interactive steps take reports.
- **Strict edits:** nothing holding student work is deleted; the foreign keys from work to steps
  and blanks have no `ON DELETE`, so a delete of such a row fails instead of cascading.
- `GET /api/interactives/{sha}` needs no token (a frame cannot send one; the 64-hex hash is the
  capability), answers with `interactives.POLICY` (CSP `sandbox`, `connect-src 'none'`, CDN
  allow-list) and the `window.lesson` runtime (`lesson_runtime.inject`). `step_states`
  (`0007`) keeps each student's last score, progress, done, time on screen, saved state and
  events per step.
- **The poll reads on one request-scoped connection** (`ReadConn`, `app/api/deps.py`): keep any
  new poll read on it.
- `scripts/seed_demo.py` and `scripts/loadtest_poll.py` (usage in their docstrings; numbers in
  `docs/verification/2026-12-plan-2-load.md`); `scripts/make_e2e_handout.py` rebuilds
  `frontend/e2e/fixtures/handout.docx`. Deploying: `docs/deployment.md`.

## Jobs and the converter

A PowerPoint is converted in the background: `services/jobs.py` inserts a `jobs` row and runs the
work on a small thread pool (`TLP_CONVERT_MAX_CONCURRENT`), marking it `running`, then `done` or
`failed` (a `UserFacingError` stores its own message). Jobs left running by a restart are
swept at start-up. `services/convert.py` runs LibreOffice and `pdftoppm` as subprocesses, always
outside a database transaction. **`TLP_FAKE_CONVERTER=1`** swaps in a converter that draws plain
placeholder slides, with no LibreOffice needed: the e2e run and a demo use it, and
`GET /api/health` reports `"converter": "fake"` or `"libreoffice"`. Tests install an inline
executor (`tests/fakes.py`), so a job has finished when `jobs.start` returns.

## Runs, revisions and the snapshot cache

Every write to a run bumps `runs.rev` once, inside its own transaction; a student's own
position and opened steps have a separate `run_members.rev`, so a heartbeat never invalidates a
poll. `services/snapshot.py` builds the run's snapshot once per revision: the cache key is
**rev plus `started_at`** (an id that was deleted and reused must never hit an old entry),
and the shared dict it returns must be read, never mutated. Speaker notes are not in it; they
are teacher-only. `GET /api/student/state?run_rev=&me_rev=` and
`GET /api/teacher/runs/{id}/live?rev=` answer 200 always and leave `run` / `me` out when the
revision sent equals the current one; a client with nothing sends -1.

## Identity

`students.id`, `decks.id` and `runs.id` are `AUTOINCREMENT`: an id is never reused, so a token
or a conversion that outlives its row cannot attach to someone else's. Deleting a student, a
class or a teacher also revokes the students' sessions (`sessions.revoke_subjects`) in the same
transaction.

## Database

- `db.connect()` opens the file in autocommit mode with WAL, `synchronous=NORMAL` and
  `foreign_keys=ON`. Write through `with db.transaction() as conn:` (`BEGIN IMMEDIATE`, commit on
  success, rollback on any exception).
- **Writers are serialised in-process by `db._write_lock`**, held from before the connection
  opens to after it closes. One process owns the file; SQLite's own busy handler sleeps and
  retries, which under load leaves threads asleep and the polls behind them stalled. Reads take
  no lock. **Nothing slow or blocking inside a `with db.transaction()` block** (a subprocess, a
  conversion, a network call, a sleep, a wait on a `Future`): the lock is process-wide with no
  timeout. Do that work outside, then write.
- Work is found by step and by student through indexes (`0008`): a query that looks for work,
  or a delete that checks or cascades into it, must lead with `step_id` or `student_id` (or
  `run_id`), never scan every event inside the write lock.
- Schema changes are new numbered files in `app/migrations/` (`NNNN_name.sql`), applied in order
  at start-up by `db.migrate`, each in its own transaction with its `schema_migrations` row.
  Never edit a migration that has shipped. A rebuild of a table other tables reference starts
  with the `-- pragma: foreign_keys=off` marker line (see `db.migrate`).
- Every timestamp comes from `db.now()` (UTC ISO-8601 with `Z`), never from SQL defaults, so
  tests can pin the clock with `db.set_clock(fn)`. The autouse `_db` fixture resets it.

## Tests

`conftest.py` points `settings.database_path` and `settings.files_dir` at fresh paths under
`tmp_path` and migrates before every test (`_db`, autouse). `client` is an unauthenticated
`TestClient`; `conn` is a connection to the same database; `teacher_client` is the admin
`root`/`pw` signed in through the real route; `helper_client` is a plain teacher.

## Traps

- **FastAPI's `ORJSONResponse` is deprecated and warns on every use**, which
  `filterwarnings = ["error"]` turns into a failure. `app/main.py` defines its own orjson-backed
  `ORJSONResponse`; import that one.
- **`TestClient(app)` outside a `with` block does not run the lifespan.** The `_db` fixture
  migrates for you; do not rely on the lifespan in tests.
