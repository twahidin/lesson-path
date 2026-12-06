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
lesson), `summary` (the dashboard's per-step figure, from each student's `Cell`) and
`tracks_activity` (feeds "stuck") and, optionally, `detail` and `student_events` (the teacher's
detail routes look them up with `getattr`; a module without them answers 404). An interactive's per-student state lives in
`services/step_states.py`; a step holding students' work is never removed nor retyped. Nothing else
switches on a type name; an unknown stored type answers 500, so never rename or remove one that
has shipped. The front end mirrors the list in `src/modules/registry.tsx`
(`registry.test.ts` fails when they differ).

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
