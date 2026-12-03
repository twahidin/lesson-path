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
(`.env.example` lists them). `core/` holds pure helpers (`codes`, `security`, `errors`).

A service that must refuse an action for a reason the user can act on raises
`core.errors.Blocked(reason)`; `main.py` answers every `Blocked` with 409 `{"detail": reason}`.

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
