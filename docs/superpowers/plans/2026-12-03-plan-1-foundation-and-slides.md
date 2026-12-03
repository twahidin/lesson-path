# Plan 1: Foundation and slides — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A teacher can create a class from a pasted roster, print PINs, build a lesson from an
uploaded PowerPoint, and lead it live: every student device follows the teacher's slide, the
teacher can open a stretch of steps for students to move through themselves and bring them back,
and a live dashboard shows who is online and where.

**Architecture:** A new repository in `~/Developer/My T&L platform`, started from a selective copy
of the workshop tool (`~/Developer/design-thinking-workshop` at commit `e867822`): one FastAPI
process over one SQLite file, a Vite + React SPA, devices polling once a second. The workshop's
four fixed stages are replaced by a lesson made of ordered **steps**, each of a **module type**
looked up in a registry on both sides; plan 1 ships one type, `slides`. PowerPoint files are
converted to slide images by LibreOffice in a background job.

**Tech Stack:** Python 3.12, FastAPI, SQLite (WAL), python-pptx, Pillow, LibreOffice + poppler
(`pdftoppm`) in the container; React 19, TypeScript, Vite, react-router 7, vitest, MSW,
Playwright (Chromium and WebKit).

**Spec:** `docs/superpowers/specs/2026-12-03-lesson-platform-design.md`. Where this plan and the
spec disagree, the spec wins and the plan is fixed.

**Scope:** round 1a of the spec (§13) is two plans. This is plan 1. Plan 2 (written after this
lands) adds the follow-along handout from Word, uploaded interactives with reporting, the
dashboard's Notes and interactive panels, and the Railway deployment.

## Global Constraints

- **Workshop source:** copy files from `~/Developer/design-thinking-workshop` at `e867822`. Never
  modify that repository.
- **Python 3.12** (nothing 3.13-only); one uvicorn worker, one replica; never `--workers`.
- **Settings:** every env var is `TLP_`-prefixed, read through `app/config.py`; `.env` is
  gitignored, `backend/.env.example` is the only one committed.
- **Product name:** one string, `PRODUCT_NAME = "Lesson Path"` in `frontend/src/lib/product.ts`
  and `app/config.py` (a working name; renaming is one edit each).
- **Tokens:** 32 random bytes URL-safe base64, stored as SHA-256 hex; in `sessionStorage` as
  `tlp.student.token` and `tlp.teacher.token`, never `localStorage`. Student and teacher
  sessions last **12 h**.
- **Class codes:** 6 characters from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`; input upper-cased and
  stripped of anything else (`app/core/codes.py`, copied).
- **Names:** trimmed, inner whitespace collapsed, 1 to 40 characters, unique per class
  case-insensitively.
- **PINs:** 4 digits, generated with `secrets`, stored as plain text (a 4-digit hash protects
  nothing offline, and the PIN sheet must print them); compared with `secrets.compare_digest`.
  Five wrong PINs lock the student for **5 minutes**; the teacher can unlock.
- **Ownership:** a teacher sees only their own classes, lessons and runs (the admin too). An id
  that is not the caller's answers **404**, never 403.
- **Student routes** take no class, run or student id from the path, query or body: those come
  from the token. Step ids and positions travel in the JSON body.
- **Polling, not WebSockets:** 1 s while visible, 4 s hidden; always HTTP 200 for a poll; every
  poll response carries `server_time`; clients count down from the server offset.
- **Presence:** the student poll is the heartbeat; it writes `last_seen_at` at most once per 5 s;
  online means seen within 30 s.
- **Uploads:** `.pptx` only in plan 1, at most **50 MB**. Slide images are PNG **1920 px** wide;
  thumbnails **320 px** wide.
- **Stuck:** a student is stuck when online, on a step whose module tracks activity, with no
  activity for **5 minutes** (no plan 1 module tracks activity; the rule ships for plan 2).
- **Timer:** one per run, 10 s to 2 h, presets 5, 10, 15 min, "+2", clear; when it ends nothing
  locks (a cue only).
- **Database:** every write through `with db.transaction() as conn:`; nothing slow inside one
  (no subprocess, no file conversion). Every timestamp from `db.now()`. New schema is a new
  numbered file in `app/migrations/`.
- **Front end:** components never hardcode a colour (tokens in `src/styles/tokens.css`); no emoji
  in chrome. iPad landscape (1180 × 820) is the design size.
- **TDD:** failing test first; the backend suite stays green with **zero warnings**
  (`filterwarnings = ["error"]`); every assertion must be able to fail.
- **Commits:** from the repository root, after every green task, ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A roster saved from Excel** arrives with a UTF-8 BOM, a header row (`Name,Student ID`),
   quoted fields, trailing commas and blank lines: it imports cleanly, and duplicates are
   reported by line number without importing anything. Test in Task 3.
2. **A deck with hidden slides:** LibreOffice's PDF export skips hidden slides, so speaker notes
   read from every slide would shift by one. Notes must stay with their own slide. Test in Task 7.
3. **Two conversions at once** (two uploads, or a re-upload while one runs) must not collide on
   LibreOffice's user profile, and a conversion that hangs must fail with a readable error, not
   hold a pool slot forever. Tests in Task 7.
4. **A re-uploaded deck with fewer slides** leaves slides steps pointing past its end: the
   lesson reports the problem, and starting a run with it is refused with that message. Test in
   Task 8.
5. **A double-pressed Next, or two console tabs:** a move carries the position the console
   showed; a stale press is refused, not applied twice. Test in Task 10.

---

## File structure

```
My T&L platform/
  CLAUDE.md                         rules that hold everywhere (Task 1)
  .gitignore                        (exists: .superpowers/) + .env, node_modules, dist, files/, *.sqlite
  docs/superpowers/specs/…          (exists)
  samples/                          the teacher's real decks and handouts (exists, empty)
  backend/
    CLAUDE.md  pyproject.toml  .env.example  Dockerfile
    app/
      config.py  db.py  main.py  cli.py
      core/codes.py  core/security.py
      migrations/0001_accounts.sql 0002_classes.sql 0003_lessons.sql 0004_runs.sql
      modules/__init__.py           module registry (Task 8)
      modules/slides.py             the slides module (Task 8)
      services/sessions.py teachers.py classes.py roster.py students.py
      services/files.py jobs.py convert.py decks.py lessons.py
      services/runs.py timers.py members.py snapshot.py dashboard.py
      api/deps.py api/cors.py api/files.py
      api/teacher/auth.py accounts.py classes.py lessons.py runs.py
      api/signin.py api/student.py
    tests/…                         one file per service or router
    tests/fixtures/make_pptx.py     builds .pptx fixtures with python-pptx
  frontend/
    CLAUDE.md  package.json  vite.config.ts  playwright.config.ts  index.html  tsconfig*.json
    src/
      main.tsx  App.tsx
      lib/api.ts auth.ts theme.ts product.ts types.ts studentPoll.ts runPoll.ts
      styles/tokens.css base.css console.css student.css
      components/ConfirmDialog.tsx RequireAuth.tsx
      modules/registry.ts  modules/types.ts
      modules/slides/StudentView.tsx SettingsEditor.tsx ProjectorView.tsx
      features/signin/SignInPage.tsx
      features/student/StudentApp.tsx StepBar.tsx DoneScreen.tsx WaitingScreen.tsx
      features/teacher/index.tsx LoginPage.tsx AccountsPage.tsx ClassesPage.tsx ClassPage.tsx
        PinSheet.tsx LessonsPage.tsx LessonEditor.tsx DeckPanel.tsx StepsEditor.tsx
        RunPage.tsx ControlBar.tsx StretchPanel.tsx TimerPanel.tsx Dashboard.tsx PresenterPage.tsx
      test/setup.ts msw.ts fixtures.ts
    e2e/fixtures/backend.ts  e2e/fixtures/three-slides.pptx  e2e/lesson.spec.ts
```

---

### Task 1: Backend base from the workshop

**Files:**
- Create (by copying from the workshop's `backend/`, then editing as stated): `pyproject.toml`,
  `.env.example`, `app/__init__.py`, `app/db.py` (unchanged), `app/core/__init__.py`,
  `app/core/codes.py` (unchanged), `app/core/security.py` (unchanged), `app/config.py`,
  `app/services/__init__.py`, `app/services/sessions.py`, `app/services/teachers.py` (from
  `facilitators.py`), `app/api/__init__.py`, `app/api/cors.py` (unchanged), `app/api/deps.py`,
  `app/api/teacher/__init__.py`, `app/api/teacher/auth.py`, `app/api/teacher/accounts.py`,
  `app/main.py`, `app/cli.py`
- Create: `app/migrations/0001_accounts.sql`, `/CLAUDE.md`, `backend/CLAUDE.md`, `.gitignore`
  additions
- Test (copied and renamed, then edited): `tests/conftest.py`, `tests/test_db.py`,
  `tests/test_codes.py`, `tests/test_security.py`, `tests/test_cors_unit.py`,
  `tests/test_teacher_auth.py`, `tests/test_teacher_accounts.py`, `tests/test_teacher_seed.py`,
  `tests/test_health.py`

**Interfaces:**
- Produces: `db.transaction()`, `db.now()`, `db.set_clock()`, `db.connect()`, `db.migrate()`;
  `sessions.issue(scope: Literal["student","teacher"], subject_id: int) -> str`,
  `sessions.resolve(token: str, scope) -> int | None`, `sessions.revoke_subject(scope, id)`;
  `teachers.create(username, password, *, is_admin=False) -> int`, `teachers.ensure(...)`,
  `teachers.authenticate(username, password) -> int | None`, `teachers.get(id)`,
  `teachers.list_all()`, `teachers.delete(id)`; `deps.get_teacher -> int`,
  `deps.get_admin -> int`; routes `POST /api/teacher/login`, `GET /api/teacher/me`,
  `GET|POST /api/teacher/accounts`, `DELETE /api/teacher/accounts/{teacher_id}`,
  `GET /api/health -> {ok, schema, converter}`; CLI `python -m app.cli create-teacher <username> [--admin]`;
  `errors.Blocked(reason: str)`, answered 409 everywhere.

- [ ] **Step 1: Set up the repository.** In `~/Developer/My T&L platform`: `git init -b main`;
  append to `.gitignore`: `.env`, `node_modules/`, `dist/`, `files/`, `*.sqlite*`,
  `__pycache__/`, `.venv/`, `test-results/`, `.pytest_cache/`. Copy the files listed above.
- [ ] **Step 2: Rename and trim.** `config.py`: `env_prefix="TLP_"`, fields `database_path="./tlp.sqlite"`,
  `files_dir="./files"`, `allowed_origins="http://localhost:5173"`, `admin_username="admin"`,
  `admin_password=""`, `convert_max_concurrent: int = Field(2, ge=1)`,
  `convert_timeout_seconds: int = Field(180, ge=10)`, `soffice_path="soffice"`,
  `pdftoppm_path="pdftoppm"`, `fake_converter: bool = False`. `sessions.py`: `Scope =
  Literal["student", "teacher"]`, both TTLs `timedelta(hours=12)`. `teachers.py`: the
  facilitators service over table `teachers`. `deps.py`: `get_teacher`, `get_admin`, and
  `get_student` (Task 4 fills it). `main.py`: keep logging to stderr, the admin seed (from
  `TLP_ADMIN_*`), `ORJSONResponse`, `ProcessTimeMiddleware`, GZip, CORS, the lifespan
  (`migrate`, then `jobs.fail_orphans()` once Task 6 exists); drop everything AI, pictures,
  share, gallery. `pyproject.toml`: name `lesson-platform`; dependencies `fastapi`,
  `uvicorn[standard]`, `pydantic-settings`, `bcrypt`, `orjson`, `python-multipart`, `pillow`,
  `python-pptx`; dev `pytest`, `httpx`; `filterwarnings = ["error"]`.
- [ ] **Step 3: Write `0001_accounts.sql`:** `teachers (id, username UNIQUE, password_hash,
  is_admin INTEGER NOT NULL DEFAULT 0, created_at)`, `sessions (id, token_hash UNIQUE, scope
  CHECK IN ('student','teacher'), subject_id, expires_at, created_at)`.
- [ ] **Step 4: Edit the copied tests** to the new names (facilitator → teacher, participant →
  student, `DTW_` → `TLP_`), deleting tests of anything not copied. Add to `test_health.py`:

```python
def test_health_reports_schema_and_converter(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["schema"] == len(list(db.MIGRATIONS_DIR.glob("*.sql")))
    assert body["converter"] in ("libreoffice", "fake")
```

  Also create `app/core/errors.py` with `class Blocked(Exception)` (`reason: str`, the readable
  message) and register a handler in `main.py` that answers any `Blocked` with 409
  `{"detail": reason}`; `test_blocked_is_409` raises one from a test-only route.

- [ ] **Step 5: Run** `cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/python -m pytest -q`.
  Expected: all pass, zero warnings.
- [ ] **Step 6: Write `CLAUDE.md` (root and backend):** the Global Constraints above, the layering
  (`api → services → db`), and the commands. Commit: `chore: backend base copied from the workshop tool`.

---

### Task 2: Front-end base from the workshop

**Files:**
- Create (copied from the workshop's `frontend/`, then edited): `package.json`, `tsconfig.json`,
  `tsconfig.node.json`, `vite.config.ts`, `index.html`, `playwright.config.ts`, `src/main.tsx`,
  `src/styles/tokens.css`, `src/styles/base.css`, `src/lib/theme.ts`, `src/lib/api.ts`,
  `src/lib/auth.ts`, `src/components/ConfirmDialog.tsx`, `src/components/RequireAuth.tsx`,
  `src/test/setup.ts`, `src/test/msw.ts`, `e2e/fixtures/backend.ts`
- Create: `src/App.tsx`, `src/lib/product.ts`, `src/features/teacher/index.tsx`,
  `src/features/teacher/LoginPage.tsx`, `src/features/teacher/AccountsPage.tsx`,
  `src/styles/console.css`, `frontend/CLAUDE.md`
- Test: `src/lib/auth.test.ts`, `src/lib/api.test.ts`, `src/components/RequireAuth.test.tsx`,
  `src/features/teacher/LoginPage.test.tsx`

**Interfaces:**
- Consumes: Task 1's teacher routes.
- Produces: `auth.ts`: `type Scope = 'student' | 'teacher'`, `getToken(scope)`, `setStudentToken`,
  `setTeacherToken`, `clearStudentToken`, `clearTeacherToken`, `setStudentMe/getStudentMe(): {id,
  name, className} | null`, `onUnauthorized(scope)`; `api.ts`: `request<T>(scope, method, path,
  body?, init?)`, `ApiError {status, message}`, and three namespaces `api.signin`, `api.student`,
  `api.teacher`; routes `/` (sign-in, Task 4), `/learn` (student, Task 12), `/teacher/*` (lazy
  chunk).

- [ ] **Step 1: Copy and rename.** Storage keys `tlp.student.token`, `tlp.teacher.token`,
  `tlp.student.me`. The console's routes move from `/facilitator/*` to `/teacher/*`. The
  console header shows `PRODUCT_NAME`; the admin sees a "Teachers" link.
- [ ] **Step 2: Write the failing tests.** `api.test.ts` keeps the workshop's leak guard,
  re-pointed: every function in `api.student` is called with stub arguments and the test fails if
  any request path, query or body contains a key named `class_id`, `run_id` or `student_id`.
  `LoginPage.test.tsx`: submitting the form posts `{username, password}` to
  `/api/teacher/login`, stores the token under `tlp.teacher.token` and navigates to `/teacher`.
- [ ] **Step 3: Run** `cd frontend && npm install && npx vitest run`. Expected: the new tests
  fail before the renames, pass after.
- [ ] **Step 4: Run** `npm run typecheck && npm run lint && npm run build`. Expected: clean.
- [ ] **Step 5: Commit** `chore: front-end base and teacher sign-in copied from the workshop tool`.

---

### Task 3: Classes and rosters

**Files:**
- Create: `app/migrations/0002_classes.sql`, `app/services/classes.py`, `app/services/roster.py`,
  `app/services/students.py`, `app/api/teacher/classes.py`
- Test: `tests/test_roster.py`, `tests/test_students.py`, `tests/test_classes_api.py`

**Interfaces:**
- Consumes: `codes.new_join_code()`, `db.transaction()`, `deps.get_teacher`.
- Produces:
  - `classes.create(teacher_id: int, name: str) -> int`, `classes.list_for(teacher_id) ->
    list[dict]` (`id, name, code, student_count, live_run_id`), `classes.get_owned(teacher_id,
    class_id) -> sqlite3.Row` (LookupError → 404), `classes.rename(...)`, `classes.delete(...)`,
    `classes.by_code(code: str) -> sqlite3.Row | None`
  - `roster.RosterLine(name: str, student_ref: str)`, `roster.RosterError(problems: list[str])`,
    `roster.parse(text: str) -> list[RosterLine]`
  - `students.add_many(class_id, lines: list[RosterLine]) -> list[int]` (RosterError when any
    name clashes with the class, nothing written), `students.add(class_id, name, student_ref="")
    -> int`, `students.remove(class_id, student_id)`, `students.reset_pin(class_id, student_id)
    -> str`, `students.unlock(class_id, student_id)`, `students.list_for(class_id) -> list[dict]`
    (`id, name, student_ref, pin, locked_until`), `students.get(student_id) -> sqlite3.Row | None`,
    `PIN_LENGTH = 4`, `MAX_FAILED = 5`, `LOCK_MINUTES = 5`
  - Routes under `/api/teacher/classes`: `GET`, `POST {name}`, `GET /{cid}` (class + students),
    `PATCH /{cid} {name}`, `DELETE /{cid}`, `POST /{cid}/roster {text}` (201 with the students,
    422 `{detail: {problems: [...]}}`), `POST /{cid}/students {name, student_ref}`,
    `DELETE /{cid}/students/{sid}`, `POST /{cid}/students/{sid}/pin` → `{pin}`,
    `POST /{cid}/students/{sid}/unlock`

- [ ] **Step 1: Write `0002_classes.sql`:** `classes (id, teacher_id REFERENCES teachers ON DELETE
  CASCADE, name, code UNIQUE, created_at)`; `students (id, class_id REFERENCES classes ON DELETE
  CASCADE, name, name_key, student_ref TEXT NOT NULL DEFAULT '', pin TEXT NOT NULL, failed_pins
  INTEGER NOT NULL DEFAULT 0, locked_until TEXT, created_at, UNIQUE(class_id, name_key))` where
  `name_key` is the name lower-cased (the case-insensitive uniqueness).
- [ ] **Step 2: Write the failing tests.**

```python
def test_parse_excel_csv():
    text = "﻿Name,Student ID\r\n\"Tan, Aisha\",S123,\r\n\r\nBen Lim,,\r\n"
    assert roster.parse(text) == [RosterLine("Tan, Aisha", "S123"), RosterLine("Ben Lim", "")]

def test_parse_pasted_names_one_per_line():
    assert [l.name for l in roster.parse("Aisha Tan\n  Ben   Lim \n")] == ["Aisha Tan", "Ben Lim"]

def test_parse_reports_duplicates_and_long_names_by_line():
    with pytest.raises(RosterError) as e:
        roster.parse("Aisha\naisha\n" + "x" * 41)
    assert e.value.problems == ["Line 2: Aisha is already on line 1",
                                "Line 3: a name is at most 40 characters"]

def test_add_many_clash_with_class_writes_nothing(class_id):
    students.add(class_id, "Aisha Tan")
    with pytest.raises(RosterError):
        students.add_many(class_id, [RosterLine("Ben", ""), RosterLine("AISHA TAN", "")])
    assert [s["name"] for s in students.list_for(class_id)] == ["Aisha Tan"]

def test_pins_are_four_digits(class_id):
    students.add(class_id, "Aisha")
    assert re.fullmatch(r"\d{4}", students.list_for(class_id)[0]["pin"])

def test_reset_pin_stores_a_new_pin(class_id, monkeypatch):
    pins = iter(["1111", "2222"])
    monkeypatch.setattr(students, "_random_pin", lambda: next(pins))
    sid = students.add(class_id, "Aisha")
    assert students.reset_pin(class_id, sid) == "2222"
    assert students.list_for(class_id)[0]["pin"] == "2222"
```

  Also:
  `test_another_teachers_class_is_404` (teacher B's `GET /api/teacher/classes/{A's id}` → 404),
  `test_header_row_is_skipped_only_when_first_cell_is_name` (a first line `Name` or `Name,…`,
  any case, is a header; a student actually called "Name" further down is kept).
- [ ] **Step 3: Run** `.venv/bin/python -m pytest tests/test_roster.py tests/test_students.py tests/test_classes_api.py -q`. Expected: FAIL (modules missing).
- [ ] **Step 4: Implement** `roster.parse` with `csv.reader` over the text after stripping a
  BOM; a line's first cell is the name, its second (if any) the student ref; blank lines and
  trailing empty cells ignored; names normalised as in Global Constraints. `classes.create`
  draws an unused code inside its transaction. `students._random_pin()` uses
  `secrets.randbelow(10_000)`.
- [ ] **Step 5: Run** the same command. Expected: PASS. Then the full suite, zero warnings.
- [ ] **Step 6: Commit** `feat: classes, rosters and PINs`.

---

### Task 4: Student sign-in

**Files:**
- Create: `app/api/signin.py`, `src/features/signin/SignInPage.tsx`, `src/styles/student.css`
- Modify: `app/services/students.py` (add `sign_in`), `app/api/deps.py` (`get_student`),
  `app/main.py` (router), `src/lib/api.ts` (`api.signin`), `src/App.tsx`
- Test: `tests/test_signin_api.py`, `src/features/signin/SignInPage.test.tsx`

**Interfaces:**
- Consumes: `classes.by_code`, `students`, `sessions.issue`.
- Produces:
  - `students.sign_in(code: str, student_id: int, pin: str) -> SignedIn | BadPin | Locked |
    NotFound` where `SignedIn(token, student_id, name, class_name)`, `BadPin(tries_left: int)`,
    `Locked(until: str)`
  - `POST /api/signin/class {code}` → `{class_name, students: [{id, name}]}` (404 "No class has
    that code"); `POST /api/signin {code, student_id, pin}` → 200 `{token, student: {id, name},
    class_name}`, 401 `{detail: "That PIN isn't right", tries_left}`, 423 `{detail: "Too many
    tries. Ask your teacher to unlock you, or wait 5 minutes.", until}`, 404 for a student not in
    that class
  - `deps.get_student -> Student(id: int, class_id: int, name: str)` (401 for a deleted student)
  - `api.signin.lookup(code)`, `api.signin.signIn(code, studentId, pin)`

- [ ] **Step 1: Write the failing tests.**

```python
def test_fifth_wrong_pin_locks_for_five_minutes(client, roster_class, clock_at):
    code, sid = roster_class.code, roster_class.ids[0]
    db.set_clock(lambda: clock_at(timedelta(0)))
    for left in (4, 3, 2, 1):
        r = client.post("/api/signin", json={"code": code, "student_id": sid, "pin": "0000x"})
        assert r.status_code == 401 and r.json()["tries_left"] == left
    r = client.post("/api/signin", json={"code": code, "student_id": sid, "pin": "0000x"})
    assert r.status_code == 423
    right = students.list_for(roster_class.id)[0]["pin"]
    assert client.post("/api/signin", json={"code": code, "student_id": sid, "pin": right}).status_code == 423
    db.set_clock(lambda: clock_at(timedelta(minutes=5, seconds=1)))
    assert client.post("/api/signin", json={"code": code, "student_id": sid, "pin": right}).status_code == 200
```

  Also: `test_right_pin_resets_the_count`, `test_teacher_unlock_clears_lock`,
  `test_code_is_normalised` (`" ab-c d2 3 "` finds `ABCD23`), `test_student_of_other_class_is_404`,
  `test_student_token_is_not_a_teacher_token` (`GET /api/teacher/me` with it → 401). A PIN that
  is not 4 digits counts as wrong (the test above relies on it).
  `SignInPage.test.tsx`: code → the class's names as buttons → tapping one shows a 4-digit PIN
  pad → a right PIN stores `tlp.student.token` and navigates to `/learn`; a 401 shows "That PIN
  isn't right" and the tries left; a 423 shows the lock message.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_signin_api.py -q` and
  `npx vitest run src/features/signin`. Expected: FAIL.
- [ ] **Step 3: Implement.** `sign_in` reads and updates the student in one transaction; the
  lock check comes before the PIN check; a right PIN sets `failed_pins = 0`.
- [ ] **Step 4: Run** both. Expected: PASS. Commit `feat: student sign-in with class code, name and PIN`.

---

### Task 5: Classes in the console, and the PIN sheet

**Files:**
- Create: `src/features/teacher/ClassesPage.tsx`, `ClassPage.tsx`, `PinSheet.tsx`
- Modify: `src/features/teacher/index.tsx` (routes `classes`, `classes/:cid`, `classes/:cid/pins`),
  `src/lib/api.ts` (`api.teacher.classes.*`), `src/lib/types.ts`
- Test: `src/features/teacher/ClassPage.test.tsx`, `PinSheet.test.tsx`

**Interfaces:**
- Consumes: Task 3's routes.
- Produces: `api.teacher.classes.{list, create, get, rename, remove, importRoster, addStudent,
  removeStudent, resetPin, unlock}`; the PIN sheet route `/teacher/classes/:cid/pins` (printable:
  class name, class code, one row per student with name and PIN, `print.css` hides the console).

- [ ] **Step 1: Write the failing tests.** `ClassPage.test.tsx`: pasting a roster and pressing
  Import shows the new students; a 422 lists each `problems` line and keeps the pasted text;
  "Reset PIN" asks for confirmation then shows the new PIN; a locked student shows "Locked" and
  an Unlock button. `PinSheet.test.tsx`: renders the code once and every student's name and PIN.
- [ ] **Step 2: Run** `npx vitest run src/features/teacher`. Expected: FAIL.
- [ ] **Step 3: Implement** the pages with the copied console styles; `ConfirmDialog` for reset
  and delete.
- [ ] **Step 4: Run** the tests, typecheck and lint. Expected: PASS. Commit `feat: class pages and PIN sheet`.

---

### Task 6: File store and conversion jobs

**Files:**
- Create: `app/services/files.py`, `app/services/jobs.py`, `app/api/files.py`; add `files` and
  `jobs` tables to `app/migrations/0003_lessons.sql` (created here, extended in Task 8; no
  migration in this plan has shipped, so extending it is allowed until the first deploy)
- Modify: `app/main.py` (router; `jobs.fail_orphans()` in the lifespan)
- Test: `tests/test_files.py`, `tests/test_jobs.py`; `tests/conftest.py` installs
  `InlineExecutor` (copied from the workshop's `tests/fakes.py`) for jobs

**Interfaces:**
- Produces:
  - `files.put(data: bytes, mime: str) -> str` (SHA-256 hex; writes
    `{files_dir}/{sha[:2]}/{sha}` via a temp file and `os.replace`; inserts the `files` row only
    if new), `files.path_of(sha: str) -> Path`, `files.url(sha: str) -> str` (`/api/files/{sha}`)
  - `GET /api/files/{sha}`: no token (slides are shown in `<img>`, which cannot send a header; the
    64-hex content hash is the capability, as the workshop's picture tokens are); `Cache-Control:
    public, max-age=31536000, immutable`; `X-Content-Type-Options: nosniff`; 404 for an unknown
    or malformed hash
  - `jobs.start(kind: Literal["deck"], subject_id: int, work: Callable[[int], None]) -> int`
    (`Busy` when one of that kind and subject is queued or running), `jobs.set_executor(ex |
    None)`, `jobs.fail_orphans() -> int` (marks queued/running rows failed: "The server
    restarted during the conversion"), `jobs.status(job_id) -> dict`; pool size
    `settings.convert_max_concurrent`

- [ ] **Step 1: Write the failing tests:** `test_put_is_idempotent_and_content_addressed`
  (same bytes twice → same hash, one row, file bytes equal), `test_file_route_headers`,
  `test_malformed_hash_is_404` (`../etc/passwd`, `ABC`, 63 hex chars), `test_busy_when_running`,
  `test_orphans_fail_on_start`, `test_work_exception_marks_failed_with_message`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** The job runner marks `running` in a transaction, calls `work(job_id)`
  outside any transaction, and marks `done` or `failed` (the exception's message for a
  `ConvertError`, "The conversion failed unexpectedly" otherwise, logged with the traceback).
- [ ] **Step 4: Run** them, then the full suite. Expected: PASS. Commit `feat: file store and background jobs`.

---

### Task 7: PowerPoint conversion

**Files:**
- Create: `app/services/convert.py`, `tests/fixtures/make_pptx.py`
- Test: `tests/test_convert.py`

**Interfaces:**
- Produces:
  - `convert.ConvertedSlide(png: bytes, thumb: bytes, notes: str)` (frozen dataclass)
  - `convert.ConvertError(message: str)`
  - `convert.convert_pptx(path: Path, workdir: Path) -> list[ConvertedSlide]` (real)
  - `convert.fake_converter(path: Path, workdir: Path) -> list[ConvertedSlide]` (counts the
    visible slides and reads their notes with python-pptx; draws a 1920 × 1080 PNG per slide with
    Pillow showing "Slide n")
  - `convert.set_converter(fn | None)`, `convert.current() -> Converter` (the fake when
    `settings.fake_converter`, else the real), `convert.kind() -> Literal["libreoffice","fake"]`
  - `make_pptx.build(path: Path, slides: list[tuple[str, str]], hidden: set[int] = set())`
    (title text, notes text; 1-based indices to hide)

- [ ] **Step 1: Write the failing tests.**

```python
def test_notes_stay_with_their_slide_when_one_is_hidden(tmp_path):
    src = tmp_path / "d.pptx"
    make_pptx.build(src, [("A", "note A"), ("B", "note B"), ("C", "note C")], hidden={2})
    out = convert.fake_converter(src, tmp_path / "w")
    assert [s.notes for s in out] == ["note A", "note C"]

def test_each_conversion_gets_its_own_libreoffice_profile(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(convert, "_run", lambda args, timeout: calls.append(args) or _fake_pdf(args))
    convert.convert_pptx(_deck(tmp_path), tmp_path / "w1")
    convert.convert_pptx(_deck(tmp_path), tmp_path / "w2")
    profiles = [a for c in calls for a in c if a.startswith("-env:UserInstallation=")]
    assert len(profiles) == 2 and profiles[0] != profiles[1]

def test_hung_conversion_fails_readably(tmp_path, monkeypatch):
    def hang(args, timeout): raise subprocess.TimeoutExpired(args, timeout)
    monkeypatch.setattr(convert, "_run", hang)
    with pytest.raises(ConvertError, match="took too long"):
        convert.convert_pptx(_deck(tmp_path), tmp_path / "w")
```

  Also: `test_page_count_mismatch_is_an_error` (the PDF has a different number of pages than
  visible slides → `ConvertError("The slides and their notes did not line up…")`),
  `test_not_a_pptx_is_an_error` (a renamed `.docx` → "That file isn't a PowerPoint deck"),
  `test_thumbnail_is_320_wide`, and `test_real_libreoffice_converts_three_slides`, marked
  `skipif(shutil.which(settings.soffice_path) is None or shutil.which(settings.pdftoppm_path) is None)`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_convert.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `convert_pptx`:** open with python-pptx (failure →
  `ConvertError`); a slide is hidden when its `show` attribute is `"0"`; run
  `[soffice, "--headless", f"-env:UserInstallation=file://{workdir}/profile", "--convert-to",
  "pdf", "--outdir", workdir, path]` then `[pdftoppm, "-png", "-scale-to-x", "1920",
  "-scale-to-y", "-1", pdf, f"{workdir}/p"]` through `_run(args, timeout)` (a
  `subprocess.run(..., timeout=settings.convert_timeout_seconds, check=True)` wrapper); pair page
  *n* with the *n*th visible slide's notes; thumbnails with Pillow.
- [ ] **Step 4: Run** the tests. Expected: PASS (the real test skips without LibreOffice; on a
  machine with it, `brew install --cask libreoffice` with the teacher's OK, it must pass). Commit
  `feat: PowerPoint to slide images, with speaker notes`.

---

### Task 8: Lessons, steps and the module registry

**Files:**
- Create: `app/services/decks.py`, `app/services/lessons.py`, `app/modules/__init__.py`,
  `app/modules/slides.py`, `app/api/teacher/lessons.py`; extend `0003_lessons.sql`
- Test: `tests/test_modules.py`, `tests/test_lessons.py`, `tests/test_decks.py`,
  `tests/test_lessons_api.py`

**Interfaces:**
- Consumes: `files`, `jobs.start("deck", …)`, `convert.current()`.
- Produces:
  - Tables: `lessons (id, teacher_id CASCADE, title, created_at, updated_at)`; `decks (id,
    lesson_id UNIQUE CASCADE, source_sha, status CHECK IN ('converting','ready','failed'), error,
    slide_count INTEGER NOT NULL DEFAULT 0, created_at)`; `slides (deck_id CASCADE, position,
    image_sha, thumb_sha, notes, PRIMARY KEY (deck_id, position))`; `steps (id, lesson_id
    CASCADE, position, type, title, settings_json, created_at, UNIQUE (lesson_id, position))`
  - `modules.Module` (Protocol): `type: str`, `label: str`, `tracks_activity: bool`,
    `validate(settings: dict, ctx: LessonContext) -> dict` (ValueError with a readable
    message), `summary(statuses: list[str], students: int) -> dict`;
    `modules.LessonContext(slide_count: int | None)`; `modules.REGISTRY: dict[str, Module]`;
    `modules.get(type: str) -> Module` (ValueError "Unknown step type")
  - `slides.SlidesModule`: `type="slides"`, `label="Slides"`, `tracks_activity=False`; settings
    `{"first": int, "last": int}`, 1-based and inclusive, `1 <= first <= last <= slide_count`;
    no deck or a deck not ready → ValueError "Upload the slides first"; summary `{"viewed": n,
    "of": students}`
  - `decks.begin(teacher_id, lesson_id, source: Path) -> int` (stores the original in `files`,
    sets status `converting`, starts the job; Task 10 adds the live-run refusal, since the
    `runs` table is created there), `decks.view(lesson_id) -> dict | None`
    (`status, error, slide_count, slides: [{position, image, thumb, notes}]`, URLs from
    `files.url`)
  - `lessons.create(teacher_id, title) -> int`, `lessons.list_for(teacher_id)`,
    `lessons.get_owned(teacher_id, lesson_id) -> sqlite3.Row` (LookupError → 404),
    `lessons.rename`, `lessons.delete`, `lessons.steps(lesson_id) -> list[dict]` (`id, position,
    type, title, settings`), `lessons.replace_steps(teacher_id, lesson_id, steps: list[dict]) ->
    list[dict]` (each item `{id?: int, type, title, settings}`; validates every item before
    writing; keeps ids for items that carry one; Task 10 adds the live-run refusal),
    `lessons.problems(lesson_id) -> list[str]`
  - Routes under `/api/teacher/lessons`: `GET`, `POST {title}`, `GET /{lid}` (lesson, deck view,
    steps, problems, module types `[{type, label}]`), `PATCH /{lid}`, `DELETE /{lid}`,
    `PUT /{lid}/deck` (multipart `file`, 202; 413 above 50 MB, read in chunks into a temp file;
    415 for anything not ending `.pptx`), `PUT /{lid}/steps` (200 with steps and problems; 422
    `{detail: {step: index, message}}`)

- [ ] **Step 1: Write the failing tests.**

```python
def test_slides_range_validated_against_deck():
    m = modules.get("slides")
    assert m.validate({"first": 2, "last": 4}, LessonContext(slide_count=10)) == {"first": 2, "last": 4}
    with pytest.raises(ValueError, match="Upload the slides first"):
        m.validate({"first": 1, "last": 1}, LessonContext(slide_count=None))
    with pytest.raises(ValueError):
        m.validate({"first": 5, "last": 4}, LessonContext(slide_count=10))

def test_reupload_with_fewer_slides_reports_problem(teacher_lesson_with_deck):
    t, lid = teacher_lesson_with_deck            # deck of 10; steps [slides 1–8, slides 9–10]
    reupload(lid, slides=8)                      # inline executor: converted on return
    assert lessons.problems(lid) == ["Step 2 shows slides 9–10, but the deck has 8"]
```

  Step numbers in messages are 1-based, as the teacher sees them. Also:
  `test_replace_steps_keeps_ids_and_order`, `test_replace_steps_rejects_unknown_type`,
  `test_upload_too_big_is_413`, `test_non_pptx_is_415`,
  `test_conversion_failure_shows_error` (a converter raising `ConvertError("x")` → `status
  "failed"`, `error "x"`), `test_other_teachers_lesson_is_404`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** The deck job: convert into a `tempfile.TemporaryDirectory`, put every
  PNG through `files.put` outside any transaction, then one transaction replaces the deck's
  `slides` rows, sets `ready` and `slide_count`.
- [ ] **Step 4: Run** them, then the suite. Expected: PASS. Commit `feat: lessons, steps, module registry and slides from PowerPoint`.

---

### Task 9: The lesson editor

**Files:**
- Create: `src/modules/types.ts`, `src/modules/registry.ts`, `src/modules/slides/SettingsEditor.tsx`,
  `src/features/teacher/LessonsPage.tsx`, `LessonEditor.tsx`, `DeckPanel.tsx`, `StepsEditor.tsx`
- Modify: `src/features/teacher/index.tsx` (routes `lessons`, `lessons/:lid`), `src/lib/api.ts`
  (`api.teacher.lessons.*`), `src/lib/types.ts`
- Test: `src/features/teacher/LessonEditor.test.tsx`, `src/modules/registry.test.ts`

**Interfaces:**
- Consumes: Task 8's routes.
- Produces:
  - `type StepType = 'slides'`; `interface ModuleUI { label: string; StudentView: FC<StudentViewProps>;
    SettingsEditor: FC<SettingsEditorProps>; ProjectorView: FC<ProjectorViewProps> }`;
    `MODULES: Record<StepType, ModuleUI>` (StudentView and ProjectorView come in Tasks 12–13;
    this task registers placeholders that render the step title)
  - `SettingsEditorProps { settings: unknown; onChange(next: unknown): void; deck: DeckView | null }`
- [ ] **Step 1: Write the failing tests.** `registry.test.ts`: every `StepType` the backend's
  `GET /api/teacher/lessons/{lid}` lists in `module_types` has an entry (the test reads the
  fixture `lessonDetail` in `src/test/fixtures.ts`). `LessonEditor.test.tsx`: uploading a file
  shows "Converting…" until the polled deck view says `ready`, then the thumbnails with slide
  numbers and each slide's notes; adding a slides step with first 1 and last 3 and saving sends
  `PUT /steps` with `[{type: 'slides', title, settings: {first: 1, last: 3}}]`; a 422 shows its
  message beside step `index`; `problems` render as a warning band; a failed deck shows its
  `error` and the upload button again; the upload panel always shows the line "Click
  animations show as the finished slide, and videos don't play."
- [ ] **Step 2: Run** `npx vitest run src/features/teacher/LessonEditor.test.tsx src/modules`. Expected: FAIL.
- [ ] **Step 3: Implement.** The editor polls `GET /lessons/{lid}` every 2 s while the deck is
  `converting`, and not otherwise. Steps reorder with Up / Down buttons (no drag in plan 1).
- [ ] **Step 4: Run** tests, typecheck, lint. Expected: PASS. Commit `feat: lesson editor with slide upload and steps`.

---

### Task 10: Runs and pacing

**Files:**
- Create: `app/migrations/0004_runs.sql`, `app/services/runs.py`, `app/services/timers.py` (from
  the workshop's, re-pointed at runs), `app/services/snapshot.py` (the workshop's
  revision-cache pattern, re-keyed by run), `app/api/teacher/runs.py`
- Modify: `app/services/decks.py` and `app/services/lessons.py` (the live-run refusals)
- Test: `tests/test_runs.py`, `tests/test_timers.py`, `tests/test_runs_api.py`; the deferred
  `test_upload_refused_while_live` and `test_steps_refused_while_live` from Task 8

**Interfaces:**
- Consumes: `lessons.steps`, `lessons.problems`, `classes.get_owned`, `decks.view`.
- Produces:
  - Table `runs (id, lesson_id CASCADE, class_id CASCADE, status CHECK IN ('live','ended'),
    current_step INTEGER NOT NULL DEFAULT 0, current_slide INTEGER NOT NULL DEFAULT 0,
    stretch_first INTEGER, stretch_last INTEGER, timer_ends_at, timer_label, rev INTEGER NOT NULL
    DEFAULT 0, started_at, ended_at)` with `CREATE UNIQUE INDEX one_live_run_per_class ON
    runs(class_id) WHERE status = 'live'`. Positions are 0-based step positions; `current_slide`
    is the 0-based index into the deck.
  - Refusals are `errors.Blocked(reason)` (409). `decks.begin` gains "End the live lesson
    before changing its slides" and `lessons.replace_steps` "End the live lesson before
    changing its steps", each checked inside its writing transaction.
  - `snapshot.run(run_id) -> dict`, cached by `runs.rev`: `{id, rev, status, title,
    current_step, current_slide, stretch: {first, last} | None, timer: {ends_at, label} | None,
    steps: [{id, position, type, title, settings}], slides: [{image, thumb}]}` (no speaker
    notes: they are teacher-only); `snapshot.clear_cache()` for the tests' autouse fixture
  - `runs.start(teacher_id, lesson_id, class_id) -> int` (Blocked: "3A already has a live
    lesson", "Add a step first", or the first of `lessons.problems`); starts on step 0 and, for a
    slides step, its `first - 1`
  - `runs.get_owned(teacher_id, run_id) -> sqlite3.Row`, `runs.live_for_class(class_id) ->
    sqlite3.Row | None`, `runs.end(run_id)`, `runs.reopen(run_id)` (Blocked when the class has
    another live run)
  - `runs.move(run_id, direction: Literal["next","back"], expected: tuple[int, int]) -> None`
    (`expected` is `(current_step, current_slide)` as the console showed it; a mismatch is
    Blocked "The lesson has already moved on"; at the ends, Blocked "This is the last step" /
    "This is the first step")
  - `runs.go_to(run_id, step: int, slide: int | None) -> None` (slide defaults to the step's
    first slide; a slide outside a slides step's range is ValueError)
  - `runs.open_stretch(run_id, first: int, last: int) -> None` (ValueError outside `0..len-1` or
    `first > last`), `runs.close_stretch(run_id, to: int | None) -> None` (default `last + 1`,
    clamped to the last step; Blocked "No stretch is open"); member positions are kept
  - `runs.access(run: Mapping, position: int) -> Literal["open","review","locked"]`,
    `runs.view_position(run: Mapping, member_position: int | None) -> int`
  - `timers.set_for_run(run_id, seconds) -> str`, `timers.extend(run_id, seconds) -> str`,
    `timers.clear(run_id)`, `MIN_SECONDS = 10`, `MAX_SECONDS = 7200`, default label `"Timer"`
  - Every write above bumps `runs.rev` exactly once in its own transaction.
  - Routes under `/api/teacher/runs`: `POST {lesson_id, class_id}` → `{id}`; `GET ?live=1`;
    `POST /{rid}/move {direction, expected_step, expected_slide}`; `POST /{rid}/goto {step,
    slide?}`; `POST /{rid}/stretch {first, last}`; `POST /{rid}/stretch/close {to?}`;
    `POST /{rid}/timer {seconds}`; `POST /{rid}/timer/extend {seconds}`; `DELETE /{rid}/timer`;
    `POST /{rid}/end`; `POST /{rid}/reopen`. Each write answers `{"run": snapshot.run(rid)}` so
    the console can apply it at once; the speaker notes travel separately, in `GET
    /{rid}/notes` → `[{position, notes}]`, read once by the console.

- [ ] **Step 1: Write the failing tests.** With a lesson of steps `[slides 1–3, slides 4–5]`:

```python
def test_next_walks_slides_then_steps(run_id):
    seen = []
    for _ in range(4):
        r = runs_row(run_id); seen.append((r["current_step"], r["current_slide"]))
        runs.move(run_id, "next", expected=(r["current_step"], r["current_slide"]))
    assert seen == [(0, 0), (0, 1), (0, 2), (1, 3)]
    with pytest.raises(errors.Blocked, match="last step"):
        runs.move(run_id, "next", expected=(1, 4))  # the loop ended on (1, 4): the last slide

def test_back_from_a_step_lands_on_previous_range_end(run_id):
    runs.go_to(run_id, 1, None)
    runs.move(run_id, "back", expected=(1, 3))
    assert pos(run_id) == (0, 2)

def test_stale_double_press_is_refused(run_id):
    runs.move(run_id, "next", expected=(0, 0))
    with pytest.raises(errors.Blocked, match="already moved on"):
        runs.move(run_id, "next", expected=(0, 0))
    assert pos(run_id) == (0, 1)

def test_access_rules():
    following = {"status": "live", "current_step": 2, "stretch_first": None, "stretch_last": None}
    assert [runs.access(following, p) for p in range(4)] == ["review", "review", "open", "locked"]
    stretch = {**following, "stretch_first": 1, "stretch_last": 2}
    assert [runs.access(stretch, p) for p in range(4)] == ["review", "open", "open", "locked"]
    assert runs.access({**following, "status": "ended"}, 3) == "review"
    assert runs.view_position(stretch, None) == 1 and runs.view_position(stretch, 3) == 3
```

  Also: `test_one_live_run_per_class`, `test_start_refused_with_lesson_problem` (Review Focus 4:
  the message from `lessons.problems`), `test_close_stretch_defaults_to_step_after`,
  `test_reopening_a_stretch_keeps_positions` (a member position set before close is still there
  after reopening), `test_every_write_bumps_rev_once`, `test_timer_end_locks_nothing`,
  `test_upload_refused_while_live`, `test_steps_refused_while_live`,
  `test_other_teachers_run_is_404`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_runs.py tests/test_timers.py tests/test_runs_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `view_position`: following → `current_step`; stretch →
  `member_position` if it is within `first..last+1`, else `first` (`last + 1` means "done").
  `move` reads the steps and the run inside its transaction.
- [ ] **Step 4: Run** them, then the suite. Expected: PASS. Commit `feat: runs, teacher-led pacing and stretches`.

---

### Task 11: The student's poll

**Files:**
- Create: `app/services/members.py`, `app/api/student.py`; add `run_members` to `0004_runs.sql`
- Test: `tests/test_members.py`, `tests/test_snapshot.py`, `tests/test_student_api.py`

**Interfaces:**
- Consumes: `runs.*`, `snapshot.run`, `deps.get_student`.
- Produces:
  - Table `run_members (run_id CASCADE, student_id CASCADE, position INTEGER, opened_json TEXT
    NOT NULL DEFAULT '[]', rev INTEGER NOT NULL DEFAULT 0, joined_at, last_seen_at,
    last_activity_at, PRIMARY KEY (run_id, student_id))`
  - `members.touch(run_id, student_id) -> None` (inserts the row on first sight; rewrites
    `last_seen_at` at most once per 5 s), `members.move_self(run_id, student_id, position) ->
    None` (Blocked "Your teacher is leading right now" when no stretch is open; ValueError
    outside `first..last+1`), `members.opened(run_id, student_id, step_id) -> None` (idempotent),
    `members.snapshot(run_id, student_id) -> dict` (`rev, position, opened`)
  - `GET /api/student/state?run=-1&me=-1` → `{server_time, class_name, run_id: int | None,
    run?: …, me?: …}` (`run` only when its rev moved, `me` likewise; `run_id: null` means no live
    lesson); `POST /api/student/move {position}` → `{me}`; `POST /api/student/opened {step_id}` →
    204 (404 for a step not in the live run's lesson)

- [ ] **Step 1: Write the failing tests:** `test_state_without_live_run_is_null_run_id`,
  `test_state_sends_run_only_when_rev_moved`, `test_snapshot_has_no_speaker_notes`,
  `test_heartbeat_writes_at_most_every_five_seconds` (pinned clock),
  `test_move_self_outside_stretch_is_409`, `test_move_self_to_done`
  (`position == last + 1` allowed), `test_opened_rejects_step_of_another_lesson`,
  `test_student_route_takes_no_ids` (the workshop's `test_deps.py` path-parameter guard,
  re-pointed: no route under `/api/student` declares a path parameter).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** `members.move_self` and `opened` bump the member's `rev` and set
  `last_activity_at`.
- [ ] **Step 4: Run** them, then the suite. Expected: PASS. Commit `feat: the student's state poll and stretch moves`.

---

### Task 12: The student app

**Files:**
- Create: `src/lib/studentPoll.ts` (from the workshop's `poll.ts`), `src/features/student/StudentApp.tsx`,
  `StepBar.tsx`, `DoneScreen.tsx`, `WaitingScreen.tsx`, `src/modules/slides/StudentView.tsx`
- Modify: `src/modules/registry.ts`, `src/App.tsx` (`/learn` behind `RequireAuth scope="student"`),
  `src/lib/api.ts` (`api.student.{state, move, opened}`)
- Test: `src/lib/studentPoll.test.ts`, `src/features/student/StudentApp.test.tsx`,
  `src/modules/slides/StudentView.test.tsx`

**Interfaces:**
- Consumes: Task 11's routes; `MODULES`.
- Produces: `useStudentPoll(): { run: RunSnapshot | null; me: MemberSnapshot | null; runId:
  number | null; className: string; serverOffsetMs: number; offline: boolean; apply(partial):
  void }`; `StudentViewProps { step: Step; run: RunSnapshot; following: boolean; access: Access }`.

- [ ] **Step 1: Write the failing tests.** `StudentApp.test.tsx`: no live run shows "Waiting for
  your teacher to start the lesson"; a run that disappears after being seen shows "The lesson has
  ended"; following, the view is the run's current step and the step bar marks earlier steps
  done, later ones locked; a stretch shows Next / Back, Next posts `/move` with the next
  position, and Next on the last stretch step shows the Done screen ("Done. Wait for the
  class.") with links to review the stretch's steps; a locked step in the bar is not clickable;
  displaying a step posts `/opened` once. `StudentView.test.tsx`: following, the image is
  `slides[current_slide]`; in a stretch the student pages the step's own range with arrow
  buttons, starting at its first slide; the image has `alt="Slide n"`.
- [ ] **Step 2: Run** `npx vitest run src/features/student src/modules/slides src/lib/studentPoll.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.** Access per step is computed client-side with the same rules as
  `runs.access` (`src/features/student/access.ts`, with its own table test mirroring Task 10's).
- [ ] **Step 4: Run** tests, typecheck, lint; check the participant entry chunk stays under 200 KB
  gzip (`npm run build` prints it). Expected: PASS. Commit `feat: the student app with the step bar and slides`.

---

### Task 13: The run console and presenter view

**Files:**
- Create: `src/lib/runPoll.ts` (from the workshop's `facilitatorPoll.ts`),
  `src/features/teacher/RunPage.tsx`, `ControlBar.tsx`, `StretchPanel.tsx`, `TimerPanel.tsx`
  (copied, re-pointed), `PresenterPage.tsx`, `src/modules/slides/ProjectorView.tsx`
- Modify: `src/features/teacher/index.tsx` (routes `runs/:rid` inside the console frame,
  `runs/:rid/present` outside it), `LessonEditor.tsx` and `ClassPage.tsx` ("Start with a class"
  and "Live lesson" links), `src/lib/api.ts` (`api.teacher.runs.*`)
- Test: `src/features/teacher/RunPage.test.tsx`, `PresenterPage.test.tsx`

**Interfaces:**
- Consumes: Task 10's routes, Task 14's `GET /api/teacher/runs/{rid}/live` (build against the
  MSW fixture until Task 14 lands).
- Produces: `useRunPoll(runId): { run: RunSnapshot | null; dashboard: Dashboard | null;
  serverOffsetMs: number; offline: boolean; apply(partial): void }`.

- [ ] **Step 1: Write the failing tests.** `RunPage.test.tsx`: Next posts `/move` with
  `expected_step` and `expected_slide` from the shown run; a 409 shows its message and the next
  poll's position; the speaker notes of the current slide show beside it; "Open a stretch" picks
  first and last steps and posts `/stretch`; while open, the bar shows "Students are working
  through steps 2–4" and a "Bring everyone back" button whose step picker defaults to the step
  after the stretch; "End lesson" confirms first. `PresenterPage.test.tsx`: shows only the
  current step's projector view, full-screen, with no controls; arrow keys and a click move like
  Next / Back.
- [ ] **Step 2: Run** `npx vitest run src/features/teacher/RunPage.test.tsx src/features/teacher/PresenterPage.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement.** The presenter page polls with `useRunPoll` too, so a second window
  on the projector follows the console.
- [ ] **Step 4: Run** tests, typecheck, lint. Expected: PASS. Commit `feat: run console, stretches and presenter view`.

---

### Task 14: The live dashboard

**Files:**
- Create: `app/services/dashboard.py`, `src/features/teacher/Dashboard.tsx`
- Modify: `app/api/teacher/runs.py` (`GET /{rid}/live`), `src/features/teacher/RunPage.tsx`
- Test: `tests/test_dashboard.py`, `src/features/teacher/Dashboard.test.tsx`

**Interfaces:**
- Consumes: `run_members`, `students.list_for`, `modules.REGISTRY`, `runs.view_position`.
- Produces: `dashboard.live(run_id) -> dict`: `{students: [{id, name, online, view_step,
  done: bool, stuck: bool, steps: {step_id: "not_started" | "opened"}}], steps: [{id, position,
  type, title, summary}], online: int, of: int}` (every student on the roster, joined or not);
  `GET /api/teacher/runs/{rid}/live?rev=-1` → `{server_time, run?: snapshot (when rev moved),
  dashboard}` (the dashboard every time: online status changes with the clock, not with a rev).

- [ ] **Step 1: Write the failing tests:** `test_roster_student_who_never_joined_is_listed_offline`,
  `test_online_window_is_30_seconds` (pinned clock), `test_view_step_follows_stretch_position`,
  `test_slides_summary_counts_viewed`, `test_stuck_needs_an_activity_tracking_module` (with a
  test-only module registered with `tracks_activity=True`: online, on that step, last activity 5
  min 1 s ago → stuck; 4 min 59 s → not; on a slides step → never). `Dashboard.test.tsx`: one row
  per student with an online dot, name and current step; a column per step with each cell's
  status; the header reads "24 of 31 online"; stuck rows are flagged with the word "Stuck".
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** with one query per table, not per student.
- [ ] **Step 4: Run** them, the full backend suite and the front-end checks. Expected: PASS.
  Commit `feat: live dashboard`.

---

### Task 15: Container and the end-to-end lesson

**Files:**
- Create: `backend/Dockerfile` (from the workshop's, plus LibreOffice), `frontend/e2e/lesson.spec.ts`,
  `frontend/e2e/fixtures/three-slides.pptx` (made by `tests/fixtures/make_pptx.py`)
- Modify: `frontend/e2e/fixtures/backend.ts` (starts uvicorn on :8999 with `TLP_FAKE_CONVERTER=1`
  and a throwaway database and files dir; helpers `createClass(name, roster)`,
  `createLesson(title)`, `uploadDeck(lid, fixture)`, `setSteps(lid, steps)`, `startRun(lid, cid)`)
- Test: the e2e spec; a container smoke check

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Dockerfile.** `python:3.12-slim`; `apt-get install --no-install-recommends
  libreoffice-impress poppler-utils fonts-crosextra-carlito fonts-crosextra-caladea
  fonts-liberation2 fonts-dejavu-core`; `TLP_SOFFICE_PATH=soffice`; one uvicorn worker.
- [ ] **Step 2: Verify the image.** Run `docker build -t tlp-backend backend && docker run --rm
  tlp-backend soffice --version` (expected: a LibreOffice version line), then `docker run --rm
  -v "$PWD/backend/tests:/t" tlp-backend python -m pytest /t/test_convert.py -q` (expected: the
  real-LibreOffice test **runs** and passes; it must not skip here).
- [ ] **Step 3: Write the e2e spec** (`lesson.spec.ts`, Chromium and WebKit): the teacher creates
  a class by pasting two names and opens its PIN sheet; creates a lesson, uploads
  `three-slides.pptx`, sees three thumbnails, adds steps `slides 1–2` and `slides 3–3`, starts it
  with the class; in a second browser context a student signs in with the class code, their name
  and the PIN read from the sheet, and sees "Slide 1"; the teacher presses Next and the student
  sees "Slide 2" within 2 s; the teacher opens a stretch over both steps; the student pages to
  step 2 and presses Next to reach "Done. Wait for the class."; the dashboard shows the student
  online and done; "Bring everyone back" returns the student to the teacher's step.
- [ ] **Step 4: Run** `cd frontend && npm run e2e`. Expected: PASS in both browsers.
- [ ] **Step 5: Try the real samples.** If `samples/` holds the teacher's decks, upload each in
  a local run with LibreOffice installed and record slide count, conversion time and anything
  that looks wrong in `docs/verification/2026-12-plan-1-samples.md`. If it is empty, say so in
  that file; the check moves to plan 2.
- [ ] **Step 6: Commit** `test: container with LibreOffice and the end-to-end lesson`.
