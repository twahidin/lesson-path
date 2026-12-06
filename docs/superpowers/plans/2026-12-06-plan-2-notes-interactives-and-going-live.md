# Plan 2: Notes, interactives and going live — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lesson Path runs on Railway. A teacher imports a highlighted Word teacher's copy as the
lesson's follow-along handout, reviews it, and links its sections to slides. Students fill it in
while the slides move, and nothing they type is lost. The teacher releases the answers.
Interactives a teacher uploads report progress, score, events and completion to a live dashboard,
which also shows the handout. This is round 1a of the spec, ready for the first lesson in
mid-to-late January 2027.

**Architecture:** Plan 1's app, extended along its own seams.
- **Deploy:** the first two tasks put plan 1 live as the workshop runs, as two Railway services:
  - the backend image, with a volume at `/data`;
  - the front end, served by Caddy.
- **Handout:** it belongs to the lesson, not a step. A Word reader turns the teacher's copy into a
  JSON block tree. Blanks are held apart from the text, so an answer never travels with the
  content. Students fetch the handout from its own route once per version. They save through a
  single-flight queue that never moves a revision.
- **Interactive:** a new module type. Its HTML file is served from its own route with a CSP
  header that sandboxes the page and blocks the network. An injected `window.lesson` runtime posts
  the page's calls to the student page, which sends them to the server about once a second.

**Tech Stack:**
- Plan 1's stack.
- Plus python-docx 1.2 for reading Word files.
- Plus Caddy 2 for the front-end image. Nothing new in the front end's packages.

**Spec:** `docs/superpowers/specs/2026-12-03-lesson-platform-design.md` (§8.2 notes, §8.3
interactive, §9 dashboard, §13 round 1a). Plan 1's leftovers are in
`docs/superpowers/plans/2026-12-03-plan-1-followups.md`. Where this plan and the spec disagree,
the spec wins and the plan is fixed.

**Not in this plan:**
- **Round 1b:**
  - the PDF download and the student's My notes page (answers are saved from day one, so the PDFs
    can be made later);
  - the interactive preview's call-listing panel (a plain "Try it" is in);
  - the one-student view and CSV export;
  - HTML decks.
- **Round 2:** AI suggestions on import.
- **Only if needed:** the platform's own library route. It is built only if the CDN check on
  school Wi-Fi (Task 18) finds a CDN blocked.
- **Deferred:** the follow-ups file's "Smaller items, deferred" stay deferred.

**Teacher gates.** A step marked **[Teacher]** needs the teacher (Joe Tay):
- a GitHub login (`gh auth login`, run by him);
- the names of the repository and of the Railway project;
- the admin password, which he sets in Railway's dashboard and never in chat;
- checks on a student device on school Wi-Fi;
- the real sample files.

The controller asks, carries on with the next task, and comes back to the gate. A gate never
blocks a later task unless that task says so.

## Global Constraints

Plan 1's constraints all hold (`CLAUDE.md`). They are restated where plan 2 touches them, and
plan 2's own are added.

- **Python 3.12**; one uvicorn worker, one replica; never `--workers`.
- **Settings:** every env var is `TLP_`-prefixed and read through `app/config.py`.
- **Ownership:** a teacher sees only their own classes, lessons and runs. An id that is not the
  caller's answers **404**, never 403. Admin-only routes answer 403 to a plain teacher, as
  `get_admin` does.
- **Student routes:** no class, run or student id comes from the path, the query or the body;
  those come from the token. Step and blank ids travel in the JSON body.
- **Polling, not WebSockets:**
  - 1 s while visible, 4 s while hidden;
  - always HTTP 200 for a poll;
  - every poll response carries `server_time`.
- **Revisions:** `runs.rev` and `run_members.rev` key the cached snapshot and the `me` payload.
  - Blank saves and interactive reports **never** bump either one.
  - Releasing answers **does** bump `runs.rev`.
- **Answer secrecy:** before the teacher releases a run's answers, no student response carries
  an accepted answer or a right/wrong. The run snapshot **never** carries one: it is shared,
  cached and sent to every device.
- **Late writes** (my call; Review Focus 3). A student's last save can land just after the gate
  it was typed under has closed. One rule covers all four gates:
  - **The class moved on, or was brought back:** an interactive's report, save and load are
    accepted for a step that is `open` **or `review`**, and refused (409) only for `locked`.
  - **The answers were released:** a handout save is accepted until **10 s** after
    `answers_released_at`.
  - **The run ended:** handout saves and interactive writes are accepted until **10 s** after
    `ended_at`. `runs.writable_for_class(class_id)` finds the live run, else the class's run that
    ended within those 10 s.
  - After that, the write answers 409. `lesson.save` rejects with `Error("Not saved: this step
    is closed")`, and the handout shows the server's copy. The student's own screen turns
    read-only the moment its poll sees the change, so the grace only lets through what was
    already typed.
- **An ignored save is never reported as saved.** Every save names its tab (`client`, a random
  id kept in `sessionStorage`) and a `seq` that rises within that tab.
  - **Same tab:** a save is kept only if its `seq` is higher than the stored one.
  - **Another tab or device:** the save that arrives last wins.
  - The response lists `saved` and `ignored` blank ids. A draft clears only for a `saved` blank
    whose draft still holds the value that was sent.
- **The handout:**
  - at most one per lesson, from a **`.docx` of at most 20 MB**, and at most **200 MB once
    unzipped** (both my calls);
  - every blank has **1 to 10 accepted answers of 1 to 200 characters**, or none until the
    teacher adds them;
  - a student's answer is **at most 200 characters** (my call).
- **Checking an answer:**
  - surrounding spaces are ignored, and repeated spaces count as one (spec);
  - case is ignored unless the blank is set to match case (spec);
  - curly quotes count as straight, and a non-breaking space counts as a space (my call;
    Review Focus 2).
- **Interactive limits:**
  - one `.html` / `.htm` file of at most **5 MB**, in UTF-8;
  - an event name is **1 to 64 characters**, and its data is **at most 2 KB** of JSON;
  - `save` takes **at most 64 KB** of JSON per student per step;
  - events beyond **10 a second per student** are dropped and counted.
- **Interactive network:** a page may load only from:
  - `https://cdnjs.cloudflare.com`, `https://cdn.jsdelivr.net` and `https://unpkg.com` (spec);
  - Google Fonts, `https://fonts.googleapis.com` and `https://fonts.gstatic.com` (my call).

  It may not fetch, open sockets or submit forms. It is told nothing about the student.
- **Lesson edits are strict (§6.1):**
  - Nothing that holds student work (a step, a blank, the handout) is ever deleted. The edit is
    refused with its reason (`Blocked`, 409).
  - While a run of the lesson is live, its structure cannot change: steps, a handout re-upload,
    making or removing a blank, slide ticks.
  - A blank's answers and match-case can change at any time. Correctness is worked out when it is
    read, so a fixed answer key fixes every run.
- **Files:** `/api/files/{sha}` serves only `image/png`, `image/jpeg`, `image/gif` and
  `image/webp`, each with `Content-Security-Policy: default-src 'none'; sandbox`. HTML is served
  only by `/api/interactives/{sha}` (Task 12).
- **Database:**
  - every write goes through `with db.transaction() as conn:`;
  - nothing slow happens inside one (Word reading and image storing come before it);
  - every timestamp comes from `db.now()`.
- **Migrations:** `main` has shipped 0001–0004, so never edit those. Plan 2 adds:
  - `0005_member_bounds.sql`;
  - `0006_handouts.sql`;
  - `0007_step_states.sql`.

  Foreign keys from student work to a step or a blank have no `ON DELETE` action. The service
  refuses first, and the key fails loudly if it ever doesn't. Work cascades away only with its
  run or its student.
- **Front end:**
  - no hardcoded colours (tokens in `src/styles/tokens.css`);
  - no emoji in chrome;
  - no `dangerouslySetInnerHTML`;
  - iPad landscape (1180 × 820) is the design size.
- **TDD:** a failing test comes first. The backend suite stays green with zero warnings, and
  every assertion must be able to fail.
- **Commits:** from the repository root, after every green task, ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Outward actions:**
  - never push, create a repository, or deploy without the teacher's word in chat;
  - never repeat a password or a student PIN in chat;
  - never modify `~/Developer/design-thinking-workshop`. Read from it with absolute paths.

## Review Focus

1. **Word splits one highlighted phrase across several runs.** A spell-check mark, a bold word
   or an unhighlighted space in the middle does it. Highlights also sit inside tables, lists,
   hyperlinks and text boxes. Each highlighted phrase must still be exactly one blank, with the
   whole phrase as its answer. Tests in Task 5.
2. **An iPad's smart punctuation and auto-capitals** turn `print("hi")` into `Print(“hi”)`. That
   must be marked right unless the blank matches case. Answer inputs turn off auto-capitalise,
   auto-correct and spell-check. Tests in Tasks 9 and 10.
3. **A student is typing when something happens:** the teacher releases the answers, brings the
   class back, or moves the slide, or the network drops for twenty seconds.
   - Nothing typed before the release is lost: the last save is accepted inside the 10 s grace.
   - A save that lands later is refused cleanly, and the screen shows the released handout.
   - A save delayed by a reload never overwrites a newer one.
   - A save from a second device is never dropped silently.

   Tests in Tasks 9 and 10.
4. **An interactive misbehaves:** it floods calls, sends oversized or non-JSON data, posts
   malformed messages, or declares its own `lesson` variable. The student page stays responsive,
   and the excess is dropped and counted. Nothing reaches the server unchecked, and the
   interactive keeps running. Tests in Tasks 12, 13 and 14.
5. **A handout is re-uploaded after students have answered it.**
   - A blank whose surrounding text still matches keeps its students' answers.
   - A re-upload that would lose an answered blank is refused, with the blank named, and nothing
     changes.

   Tests in Task 6.

## Formats shared across tasks

**Handout content** (Tasks 5 to 11): a section's `blocks` is a JSON list.

```ts
type HRun =
  | { id: number; text: string; b?: true; i?: true; code?: true } // id: unique in the handout
  | { blank: number }  // Task 5's reader: blank key; once stored (Task 6): blanks.id
  | { br: true }
type HBlock =
  | { t: 'p'; runs: HRun[] }
  | { t: 'h'; runs: HRun[] }                                   // a sub-heading inside a section
  | { t: 'li'; ordered: boolean; level: number; runs: HRun[] } // flat; the renderer groups them
  | { t: 'code'; runs: HRun[] }
  | { t: 'table'; rows: HRun[][][] }                           // rows → cells → runs
  | { t: 'img'; src: string; alt: string }                     // reader: `image` key; stored: `/api/files/<sha>`
```

- A blank's answers are never in `blocks`. They live only in `blanks.answers_json`.
- **Context:** `before` and `after` are the block's text within 40 characters on either side of
  the blank. The text is case-folded, its whitespace collapsed, and other blanks in it shown as
  `_`.
- **Run snapshot additions** (Task 9): `handout: { version: number } | null` and
  `answers_released: boolean`.
- **Member snapshot** (Task 3): `{ rev, position, bounds: [first, last] | null, opened }`.
- **Dashboard cell** (Task 13 and on):

  ```ts
  { status: 'not_started' | 'opened' | 'in_progress' | 'done',
    progress: number | null, score: number | null, max: number | null, seconds: number }
  ```

  `seconds` is the time the step was on the student's screen, as reported (Task 13).

  In Python this is the `Cell` TypedDict in `app/modules/base.py`.

---

## Part A — Live on Railway

### Task 1: Production hardening of the backend

**Files:**
- Create: `backend/app/api/limits.py`
- Modify:
  - `backend/app/services/convert.py` (`_run`)
  - `backend/app/main.py`
  - `backend/app/config.py` (`max_body_mb: int = Field(default=51, ge=1)`)
  - `backend/app/api/files.py`
  - `backend/Dockerfile`
- Test: `tests/test_convert.py`, `tests/test_limits.py`, `tests/test_files.py`

**Interfaces:**
- Produces:
  - `BodyLimitMiddleware(app, max_bytes: int)`, a pure ASGI middleware. It answers 413
    `{"detail": "That upload is too large."}`. It is added right after GZip and before
    `cors.install`, so it runs before routing and authentication, and a 413 still carries CORS
    headers.
  - `files_api.SERVABLE: frozenset[str]`.

- [ ] **Step 1: Write the failing tests.**
  - `test_timeout_kills_the_whole_process_group`: `_run(["sh", "-c", f"sleep 60 & echo $! >
    {pidfile}; wait"], timeout=1)` raises `subprocess.TimeoutExpired`. Within 2 s,
    `os.kill(pid, 0)` raises `ProcessLookupError` for the pid in `pidfile`.
  - `test_failure_keeps_stderr`: `_run(["sh", "-c", "echo oops >&2; exit 3"], 5)` raises
    `CalledProcessError` with `returncode == 3` and `b"oops"` in `stderr`.
  - `test_body_over_the_cap_is_refused_before_the_route`: an **unauthenticated**
    `PUT /api/teacher/lessons/1/deck` with `Content-Length` one byte over the cap answers 413, not
    401.
  - `test_streamed_body_over_the_cap_is_refused`: a generator body with no `Content-Length`
    answers 413.
  - `test_body_under_the_cap_passes`.
  - `test_413_carries_cors_headers`: with an allowed `Origin`, the 413 has
    `access-control-allow-origin`.
  - `test_html_file_is_not_served`: after `files.put(b"<script>1</script>", "text/html")`,
    `GET /api/files/<sha>` answers 404.
  - `test_png_is_served_sandboxed`: the PNG answers 200. Its `Content-Security-Policy` is exactly
    `default-src 'none'; sandbox`, and `nosniff` and `immutable` are kept.
- [ ] **Step 2: Run** `cd backend && .venv/bin/python -m pytest tests/test_convert.py tests/test_limits.py tests/test_files.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `_run` starts `Popen(args, start_new_session=True, stdout=PIPE, stderr=PIPE)`.
    - On `TimeoutExpired`, it calls `os.killpg(proc.pid, signal.SIGKILL)` and `communicate()`,
      then re-raises.
    - A non-zero exit raises `CalledProcessError` with the output.
  - `Dockerfile`:
    - copy `pyproject.toml` and `constraints.txt` first and install the dependencies, read from
      `pyproject.toml` with `tomllib`, in their own layer;
    - then copy `app/` and run `pip install --no-deps .`;
    - set `CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]`;
    - keep the comment against `--workers`.
- [ ] **Step 4: Run.**
  - The full backend suite must pass with 0 warnings.
  - Run `docker build --target test -f backend/Dockerfile -t tlp-test . && docker run --rm tlp-test`.
    Expected: 0 skipped.
  - Run `docker build -f backend/Dockerfile -t tlp .`, then `docker run --rm -e PORT=9000 -p 9000:9000 tlp`.
    `curl localhost:9000/api/health` must answer `"ok": true`.
  - Touch `app/main.py` and rebuild. The dependency layer must say `CACHED`.
- [ ] **Step 5: Commit** `build: kill LibreOffice's process group, cap request bodies, serve only images, use $PORT`.

### Task 2: Front-end image, database backup, and the first deploy

**Files:**
- Create:
  - `frontend/Dockerfile` and `frontend/Caddyfile`, from the workshop's (absolute paths under
    `~/Developer/design-thinking-workshop/frontend/`); the SPA fallback and `{$PORT:8080}` are
    kept;
  - `backend/app/services/backup.py` and `backend/app/api/teacher/backup.py`;
  - `docs/deployment.md`.
- Modify:
  - `.dockerignore` (`frontend/node_modules`, `frontend/dist`, `frontend/test-results`);
  - `backend/app/main.py`;
  - `frontend/src/features/teacher/AccountsPage.tsx`;
  - `frontend/src/lib/api.ts`.
- Test: `tests/test_backup.py`, `src/features/teacher/AccountsPage.test.tsx`

**Interfaces:**
- Produces:
  - `backup.copy_to(dest: Path) -> None`, which uses `sqlite3.Connection.backup` from a read
    connection, never inside a write transaction.
  - `GET /api/teacher/backup`, admin only. It answers `application/vnd.sqlite3` with
    `Content-Disposition: attachment; filename="tlp-YYYYMMDD-HHMM.sqlite"`.
  - `api.teacher.backup(): Promise<Blob>`.

- [ ] **Step 1: Write the failing tests.**
  - `test_backup_is_a_consistent_copy`: after creating a class, the admin's download opens as
    SQLite. `PRAGMA integrity_check` answers `ok`, the class's row is in it, and the filename
    matches `tlp-\d{8}-\d{4}\.sqlite`.
  - `test_backup_is_admin_only`: a plain teacher gets 403.
  - `AccountsPage`: the "Download a backup" button fetches the backup and saves it, with
    `URL.createObjectURL` called with the blob. A failure shows "The backup could not be
    downloaded. Try again."
- [ ] **Step 2: Run** the two tests. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **Caddy:** the front-end image is the workshop's two-stage build. `VITE_API_BASE` is a build
    argument.
  - **`docs/deployment.md`** follows the workshop's `docs/deployment.md` and covers:
    - the two services, `backend` and `frontend`, each with a `RAILWAY_DOCKERFILE_PATH` and no
      root directory;
    - the volume `backend-volume` at `/data`;
    - one replica;
    - the region, Singapore (spec §3);
    - the health check path `/api/health`;
    - the backend variables: `TLP_ADMIN_USERNAME`, plus `TLP_ADMIN_PASSWORD`, which the teacher
      sets in the dashboard;
    - `TLP_ALLOWED_ORIGINS`, set to the front end's origin;
    - the front-end variable `VITE_API_BASE`, set before the first build;
    - "every push to `main` deploys";
    - "download a backup before pushing a migration";
    - how to roll back.

    Before writing the volume, port and health-check steps, check them against Railway's docs
    (the Railway MCP `search-docs`).
- [ ] **Step 4: Run** the backend suite and vitest.
  - Build the front-end image with `docker build -f frontend/Dockerfile --build-arg VITE_API_BASE=http://localhost:8000 -t tlp-web .`.
  - Run it with `-e PORT=8080`. `curl -s localhost:8080/teacher/lessons` must answer
    `index.html` (the SPA fallback).
  - Commit `build: front-end image, admin backup download, deployment notes`.
- [ ] **Step 5 [Teacher]: First deploy.** The controller asks the teacher, in one message:
  - whether he will run `gh auth login`;
  - the GitHub owner and repository name (the spec suggests a private repository under
    `ctss-joetay`);
  - the Railway workspace and project name;
  - whether to fast-forward `main` to this branch's two reviewed tasks and push it. Tag Task 2's
    commit `deploy-1` when it lands. The deploy is of that tag, even if it happens after later
    tasks.

  On his word:
  - fast-forward `main` to `deploy-1`, create the repository, push `main`, and create the project
    in Singapore;
  - create both services, the volume and the variables, all except the password;
  - he sets `TLP_ADMIN_PASSWORD`;
  - connect both services to `main`.

  Then check:
  - `/api/health` answers `{"ok": true, "schema": 4, "converter": "libreoffice"}`;
  - the CORS preflight from the front-end origin passes;
  - a real deck converts on Railway (record the time).

  **[Teacher]** He signs in a student on a school device on school Wi-Fi.

  Record what was done under "Where it is" in `docs/deployment.md` and commit
  `docs: first deploy`. If the teacher is not ready, go on to Task 3 and come back.

## Part B — Foundations

### Task 3: Server-side step access, and the stretch "done" marker

**Files:**
- Create: `backend/app/migrations/0005_member_bounds.sql`
- Modify:
  - `backend/app/services/runs.py`, `members.py`, `dashboard.py`
  - `backend/app/api/student.py`
  - `frontend/src/lib/types.ts`
  - `frontend/src/features/student/access.ts`, `StudentApp.tsx`
- Test:
  - `tests/test_runs.py`, `test_members.py`, `test_student_api.py`, `test_dashboard.py`,
    `test_db.py`
  - `src/features/student/access.test.ts`

**Interfaces:**
- Produces:
  - **Migration 0005:** `run_members` gains `position_first INTEGER` and `position_last INTEGER`,
    the stretch's bounds when the position was saved.
  - `runs.Access = Literal["open", "review", "locked"]`.
  - `runs.view_position(run, position: int | None, bounds: tuple[int, int] | None) -> int`. The
    saved position is used only when `bounds == (stretch_first, stretch_last)` and the position
    lies in `first..last + 1`; otherwise the stretch's first step.
  - `members.snapshot` returns `bounds: [first, last] | None`.
  - `members.step_access(conn, run: sqlite3.Row, step_id: int) -> tuple[int, Access]`, giving the
    step's position and access. It raises `LookupError` for a step that is not in the run's
    lesson. Tasks 9 and 13 call it.
  - TypeScript: `viewPosition(run, me: Pick<MemberSnapshot, 'position' | 'bounds'>)`.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_place_saved_under_other_bounds_is_ignored`:
    - with a stretch of steps 4–6, the student moves to 5;
    - close it and open a stretch of steps 2–6;
    - `view_position` is 2, not 5.
  - `test_reopening_the_same_stretch_returns_the_saved_place`: with a stretch of 2–4, the student
    is at 3. Close it, open 2–4 again, and the position is 3.
  - `test_done_is_kept_for_the_same_stretch`.
  - `test_opened_refuses_a_locked_step`:
    - following at step 0, `/opened` for the step at position 2 answers 409 "That step isn't open
      yet";
    - for the step at position 0, it answers 204;
    - after a Next, the earlier step (review) answers 204.
  - `test_dashboard_uses_the_same_rule`: in the case above, `view_step` is 2.
  - In `test_db.py`, the pinned schema number is replaced by a count of the migration files.
  - `access.test.ts` mirrors the first three cases.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `move_self` stores the bounds with the position.
  - `opened` calls `step_access` and raises `Blocked("That step isn't open yet")` for
    `locked`.
  - The client already treats a 409 from `/opened` as nothing to act on.
- [ ] **Step 4: Run** the backend suite, vitest, typecheck and lint. Expected: PASS. Commit
  `fix: keep a stretch place only for the same stretch; check step access on the server`.

### Task 4: Console follow-ups: unsaved-steps guard, presenter, slide preload

**Files:**
- Create: `frontend/src/test/router.tsx`, `frontend/src/lib/preload.ts`
- Modify:
  - `src/main.tsx` and `src/App.tsx` (to `createBrowserRouter`)
  - `src/features/teacher/index.tsx`
  - `LessonEditor.tsx`, `PresenterPage.tsx`
  - `src/features/student/StudentApp.tsx`
  - every test that renders a `MemoryRouter` (11 files)
- Test: `LessonEditor.test.tsx`, `PresenterPage.test.tsx`, `src/lib/preload.test.ts`

**Interfaces:**
- Produces:
  - `renderRoute(ui: ReactElement, { path: string; url: string }): RenderResult`. It renders
    through `createMemoryRouter`, so every page test can use data-router hooks.
  - `usePreloadSlides(run: RunSnapshot | null): void`. It preloads, with `new Image().src`, the
    current slide and the next one once per `(run.id, current_slide)`.

- [ ] **Step 1: Write the failing tests.**
  - **`LessonEditor`, with unsaved steps:**
    - clicking the "Lessons" link opens a dialog: "You have unsaved changes to the steps. Leave
      without saving?";
    - "Stay" keeps the page; "Leave" goes to the lesson list;
    - with no unsaved edits, the link goes straight there.
  - **`PresenterPage`:**
    - a click within 500 ms after the window's `focus` event does not post `/move`;
    - a click 600 ms after does;
    - the key `f`, and the "Full screen" button, call `requestFullscreen` on the page;
    - while `document.fullscreenElement` is set, they call `document.exitFullscreen`.
  - **`preload`:**
    - with `current_slide` 3, images are made for `BASE + slides[3].image` and
      `BASE + slides[4].image`;
    - the same snapshot again makes none;
    - the last slide makes one.
- [ ] **Step 2: Run** `npx vitest run src/features/teacher src/lib/preload.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `useBlocker` guards the editor while it has unsaved steps (the existing `beforeunload` warning
    stays).
  - Move all routes to route objects.
  - Call `usePreloadSlides` in the student's `Lesson` and in `PresenterPage`.
- [ ] **Step 4: Run** the full vitest suite, typecheck, lint, build and e2e (`npx playwright test`).
  Expected: PASS. Commit `feat: guard unsaved steps, presenter focus and full screen, preload slides`.

## Part C — Follow-along notes

### Task 5: The Word reader

**Files:**
- Create:
  - `backend/app/services/docx_reader.py`
  - `backend/tests/docx_fixtures.py` (builds `.docx` bytes with python-docx, plus raw XML for
    shading, text boxes, hyperlinks, tracked changes, EMF pictures and equations)
  - `backend/tests/test_docx_reader.py`
- Modify:
  - `backend/pyproject.toml` (`python-docx>=1.2,<2`)
  - `backend/constraints.txt` (regenerate it from a fresh venv, as plan 1's Task 15 did)

**Interfaces:**
- Produces:

```python
class DocxError(UserFacingError): ...
MONO_FONTS: frozenset[str]   # Consolas, Courier New, Courier, Lucida Console, Menlo, Monaco,
                             # Source Code Pro, Cascadia Code, Cascadia Mono, JetBrains Mono,
                             # Fira Code, Fira Mono, Inconsolata, DejaVu Sans Mono, Roboto Mono,
                             # Ubuntu Mono, SF Mono, Andale Mono (compared case-insensitively)
@dataclass(frozen=True)
class ReadBlank:
    key: int                    # 1-based, in reading order
    answers: tuple[str, ...]    # () for a ____ blank
    code: bool
    before: str
    after: str
@dataclass(frozen=True)
class ReadSection:
    heading: str                # "" for what comes before the first heading
    blocks: list[dict]          # "Formats shared across tasks"; blank runs carry `key`
@dataclass(frozen=True)
class ReadImage:
    data: bytes
    mime: str
@dataclass(frozen=True)
class ReadHandout:
    sections: list[ReadSection]
    blanks: list[ReadBlank]
    images: dict[str, ReadImage]  # an img block's `image` key -> bytes
    warnings: list[str]           # sentences fit to show the teacher
def read_docx(data: bytes) -> ReadHandout: ...
```

**What the library gives** (checked on 2026-12-06 with python-docx 1.2.0, on generated files):
- `Document.iter_inner_content()` exists.
- `run.font.highlight_color` reads `w:highlight`.
- Run-level shading is `rPr/w:shd/@w:fill`.
- `run.font.name` reads the font.
- Paragraphs styled "List Bullet" or "List Number" carry their `numPr` **on the style**, not the
  paragraph.
- A picture is `a:blip/@r:embed`, read through `part.related_parts[rId]` (`.blob`,
  `.content_type`).

**The rules** (each has a test, named after it):
1. **Order.** Walk the body's `w:p`, `w:tbl` and `w:sdt` (into `w:sdtContent`) in order.
   - A paragraph's runs are its `w:r` descendants in order, skipping those under `w:del`,
     `mc:Fallback` and `w:txbxContent`.
   - Text comes from `w:t`. `w:tab` gives a space, and `w:br` / `w:cr` give a `br` run.
   - So hyperlink text, fields, content controls and tracked insertions read as plain text, and
     tracked deletions vanish.
2. **Text boxes.** The paragraphs of a `w:txbxContent` (under `mc:Choice` or `w:pict`, never
   `mc:Fallback`) become blocks right after the paragraph that anchors them, once.
3. **Sections.** A paragraph styled Title or Heading 1–2 (style name, following `base_style`)
   starts a section, with its text as the heading. Heading 3 and below become `h` blocks.
   - A document with no such paragraph starts a section at each paragraph that is wholly bold,
     at most 80 characters, and outside a table or list.
   - Anything before the first section is a section with heading `""`.
4. **Highlight.** A run is highlighted when:
   - its `w:highlight` value is not `none`; or
   - its run-level `w:shd` fill is not `""`, `auto` or `FFFFFF` (Google Docs exports highlights
     as shading).

   Highlighted runs that touch within one paragraph merge into **one** blank. They merge across
   formatting changes, and across unhighlighted runs that are only whitespace. The blank's
   leading and trailing spaces stay outside it as text.
5. **Alternatives.** A blank's text is split on `" / "` (a slash with a space on both sides) into
   answers, trimmed, with empties dropped and duplicates removed. A **code** blank is never split,
   because `a / b` is Python.
6. **Student copies.** A run of three or more underscores in unhighlighted text becomes a blank
   with no answers. A highlighted stretch made only of underscores does too.
7. **Code.** A run is code when:
   - its font (`w:rFonts` ascii or hAnsi, directly or through its character style) is in
     `MONO_FONTS`; or
   - its run or paragraph style name contains `code`, case-insensitively, or is "HTML
     Preformatted".

   A paragraph whose non-empty runs are all code is a `code` block. Code paragraphs next to each
   other merge into one block, joined by `br` runs.
8. **Lists.** A paragraph with `numPr` on itself or on its style chain is an `li`.
   - It is ordered unless that level's `numFmt` in the numbering part is `bullet` or `none`.
   - `level` is `ilvl`, 0 by default.
   - If the lookup fails, the list is unordered.
9. **Tables.** Each cell's paragraphs are joined with `br`. A nested table's text is flattened
   into its cell. A merged cell (`gridSpan`, or a `vMerge` continuation) is read once.
10. **Pictures and equations.**
    - PNG, JPEG and GIF become `img` blocks, with `alt` taken from `wp:docPr/@descr` (else `""`).
    - Any other type (EMF, WMF, TIFF, SVG) becomes the text `[picture not shown]`, with the
      warning `A picture in "<heading>" is a <TYPE> drawing, which browsers can't show. Save it
      as a PNG in Word and upload again.`
    - An equation (`m:oMath`) becomes `[equation]`, with the warning `An equation in
      "<heading>" can't be shown. Type it as text, or paste it as a picture.`
11. **Bold and italic** come from the run, then its character style.
12. **Refusals**, each a `DocxError`:
    - a file that is not a zip, or has no `word/document.xml`: "That file couldn't be read as a
      Word document (.docx).";
    - an old `.doc` (OLE header `D0 CF 11 E0`): "That is an old Word file (.doc). Save it as
      .docx in Word and upload it again.";
    - more than 200 MB once unzipped (summed from the zip's `file_size` before parsing): "That
      Word file is too large to read."
13. **Warnings.** No blanks at all gives the warning "No answers were found. Highlight each
    answer in Word, then upload again."

- [ ] **Step 1: Write the failing tests.** There is one test per rule, plus:
  - `test_split_highlight_is_one_blank`: "for" (yellow), " " (none) and "loop" (green) give one
    blank with answers `("for loop",)`.
  - `test_highlight_by_shading_counts`.
  - `test_code_blank_is_never_split`: "a / b" in Consolas gives `("a / b",)`.
  - `test_list_styles_are_lists`: "List Bullet" is unordered and "List Number" is ordered, with
    the numbering on the style.
  - `test_text_box_text_follows_its_paragraph_once`: with both `mc:Choice` and `mc:Fallback`,
    the text appears once.
  - `test_answers_never_appear_in_blocks`: answers like "zebracorn" appear nowhere in
    `json.dumps(section.blocks)`.
  - `test_context_is_the_text_around_the_blank`.
  - `test_run_ids_are_unique`.
  - `test_zip_bomb_is_refused`: a zip whose `word/document.xml` unzips to 300 MB.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_docx_reader.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `read_docx`. It does no database or file-store work, and it runs in
  under a second for a 2 MB handout.
- [ ] **Step 4: Run** the backend suite (PASS, 0 warnings). Commit
  `feat: read a highlighted Word teacher's copy into sections and blanks`.
- [ ] **Step 5 [Teacher]: Real samples.**
  - If `samples/*.docx` exist, run `read_docx` over each. Write
    `docs/verification/2026-12-plan-2-word-samples.md`, listing per file the sections, blanks
    and warnings, and anything misread when compared with the file opened in Word.
  - Fix what a rule missed, with a test built from the case.
  - If there are none, record that, and remind the teacher in the next report.
  - Commit `docs: Word samples`.

### Task 6: Handout storage, import and re-upload

**Files:**
- Create:
  - `backend/app/migrations/0006_handouts.sql`
  - `backend/app/services/handouts.py`
  - `backend/app/api/teacher/handouts.py`
- Modify:
  - `backend/app/main.py`
  - `backend/app/api/teacher/lessons.py` (`_detail` gains `handout`)
- Test: `tests/test_handouts.py`, `tests/test_handouts_api.py`

**Schema (0006):**

```sql
CREATE TABLE handouts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id   INTEGER NOT NULL UNIQUE REFERENCES lessons(id) ON DELETE CASCADE,
    source_sha  TEXT NOT NULL REFERENCES files(sha),
    filename    TEXT NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1,
    next_run_id INTEGER NOT NULL,
    report_json TEXT NOT NULL DEFAULT '[]',
    updated_at  TEXT NOT NULL
);
CREATE TABLE handout_sections (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    handout_id  INTEGER NOT NULL REFERENCES handouts(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    heading     TEXT NOT NULL,
    blocks_json TEXT NOT NULL,
    slides_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (handout_id, position)
);
CREATE TABLE blanks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    handout_id   INTEGER NOT NULL REFERENCES handouts(id) ON DELETE CASCADE,
    section_id   INTEGER NOT NULL REFERENCES handout_sections(id) ON DELETE CASCADE,
    answers_json TEXT NOT NULL DEFAULT '[]',
    match_case   INTEGER NOT NULL DEFAULT 0,
    code         INTEGER NOT NULL DEFAULT 0,
    before_text  TEXT NOT NULL DEFAULT '',
    after_text   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE blank_answers (   -- no ON DELETE on blank_id: an answered blank is never deleted
    run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    blank_id   INTEGER NOT NULL REFERENCES blanks(id),
    value      TEXT NOT NULL,
    client     TEXT NOT NULL,       -- the tab that wrote it; `seq` is compared only within one tab
    seq        INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, student_id, blank_id)
);
CREATE INDEX blank_answers_blank ON blank_answers(blank_id);
ALTER TABLE runs ADD COLUMN answers_released_at TEXT;
```

**Interfaces:**
- Consumes: Task 5's `read_docx`; `files.put`.
- Produces:
  - `handouts.import_docx(teacher_id, lesson_id, data: bytes, filename: str) -> dict`. It reads
    the file and stores the images before its one transaction. It raises `Blocked("End the live
    lesson before changing its handout")` during a live run.
  - `handouts.teacher_view(lesson_id) -> dict | None`, shaped:

    ```
    {version, filename, report: [str],
     sections: [{id, position, heading, slides: [int], blocks}],
     blanks: [{id, section_id, number, answers: [str], match_case, code, answered: int}]}
    ```

    `number` is 1-based in reading order. `answered` counts the non-empty student answers across
    every run.
  - `handouts.summary(lesson_id) -> {"version", "sections", "blanks"} | None`.
  - `handouts.remove(teacher_id, lesson_id) -> None`.
  - **Routes:**
    - `PUT /api/teacher/lessons/{lid}/handout` takes a multipart `.docx`. It answers 415 for
      another type and 413 over 20 MB, and gives the teacher view.
    - `GET /api/teacher/lessons/{lid}/handout` answers 404 when there is no handout.
    - `DELETE /api/teacher/lessons/{lid}/handout` answers 204.
  - Stored blocks reference `blanks.id`, and `img` blocks carry `src: "/api/files/<sha>"`.

**Re-upload (an existing handout), in one transaction after reading:**
1. **Sections.** A new section matches the old one with the same case-folded heading. When
   several share a heading, they match k-th to k-th. A matched section keeps its slide ticks.
2. **Blanks, for each new blank in reading order.** Look for one unused old blank that has the
   same `before` **and** `after`, within the matched section, then anywhere in the handout. If
   there is none, look for a unique unused old blank with the same `before` **or** the same
   `after`, in the same order of places. A match keeps the old row's id (and so its students'
   answers) and its `match_case`.
   - Its answers are the new file's, followed by any old answers not already among them (compared
     by Task 9's `normalise`).
   - The row's `section_id`, `code`, `before_text` and `after_text` move to the new values.
3. **Unmatched old blanks.**
   - If any has a student answer, refuse the whole re-upload:
     `Blocked("Students have answered blanks this file no longer has: “…<before> ___ <after>…”")`,
     naming up to three. Nothing changes.
   - Otherwise delete them, and add "A blank near “…” could not be carried over" to the report.
4. **Unmatched old sections with slide ticks** add "Slide links for “<heading>” could not be
   carried over" to the report.
5. Park the old sections on negative positions (`position = -id`, as `replace_steps` does),
   so the inserts cannot trip `UNIQUE (handout_id, position)`. Then insert the new sections,
   re-point the matched blanks, and delete the old sections. Store
   `report = warnings + carry-over notes` and bump `version`.

- [ ] **Step 1: Write the failing tests.**
  - `test_import_stores_sections_blanks_and_pictures`: a PNG becomes `src: "/api/files/<sha>"`,
    and the `files` row is `image/png`.
  - `test_import_is_refused_during_a_live_run`.
  - `test_reupload_keeps_slide_ticks_and_answers_where_text_matches`:
    - the old blank id is kept, so a `blank_answers` row inserted under it survives;
    - an alternative added earlier is kept after the file's answer;
    - `match_case` is kept.
  - `test_reupload_reports_what_it_could_not_carry`.
  - `test_reupload_refuses_to_drop_an_answered_blank`: the message carries the blank's context,
    and `version` is unchanged.
  - `test_reupload_matches_repeated_headings_in_order`.
  - `test_removing_an_answered_handout_is_refused`.
  - `test_deleting_a_lesson_with_answers_succeeds`: the cascade through runs satisfies the
    no-action key at the end of the statement.
  - API: 415, 413, another teacher's lesson 404, and the lesson detail's
    `handout: {version, sections, blanks}`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the backend suite. Expected: PASS. Commit
  `feat: import, store and re-upload a lesson's handout`.

### Task 7: Review edits

**Files:**
- Modify: `backend/app/services/handouts.py`, `backend/app/api/teacher/handouts.py`
- Test: `tests/test_handout_edits.py`

**Interfaces:**
- Produces (each returns the teacher view; an id outside the caller's lesson is 404):
  - **Slide ticks.** `set_slides(teacher_id, lesson_id, section_id, slides: list[int])` and
    `PUT /api/teacher/lessons/{lid}/handout/sections/{sid}/slides {slides}`.
    - It raises `ValueError` ("Choose slides from 1 to N") outside the deck, and "Upload the
      slides first" without a ready deck.
    - It is refused during a live run.
    - It bumps `version`.
  - **Answers and match case.** `edit_blank(teacher_id, lesson_id, blank_id, *, answers: list[str]
    | None, match_case: bool | None)` and
    `PATCH /api/teacher/lessons/{lid}/handout/blanks/{bid} {answers?, match_case?}`.
    - Answers are trimmed, with empties dropped and duplicates removed by `normalise`.
    - It raises `ValueError` above 10 answers, or for one over 200 characters.
    - It is **allowed during a live run**, and the version is unchanged.
  - **Make a blank.** `make_blank(teacher_id, lesson_id, section_id, run_id: int, start: int, end:
    int)` and `POST /api/teacher/lessons/{lid}/handout/blanks {section_id, run_id, start, end}`.
    - `start` and `end` are **code-point** offsets into that text run.
    - The selection is trimmed of whitespace; an empty one raises `ValueError("Select a word
      first")`.
    - The selected text becomes the blank's one answer, and `code` is the run's.
    - The run splits into a run that keeps its id, the blank, and a run with the next id from
      `next_run_id`.
    - The context is worked out again.
    - It is refused during a live run, and it bumps `version`.
  - **Remove a blank.** `unblank(teacher_id, lesson_id, blank_id)` and
    `DELETE /api/teacher/lessons/{lid}/handout/blanks/{bid}`.
    - The blank becomes a text run of its first answer, or `_____` when it has none.
    - It is refused when a student answered it: `Blocked("Students have answered this blank in an
      earlier lesson, so it stays a blank")`.
    - It is refused during a live run, and it bumps `version`.

- [ ] **Step 1: Write the failing tests.** Each function has its own path and each of its
  refusals, plus:
  - `test_make_blank_counts_code_points` ("π = 3.14", selecting `3.14`);
  - `test_answers_can_be_edited_during_a_live_run`;
  - `test_section_of_another_lesson_is_404`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the backend suite (PASS). Commit `feat: review edits for the handout`.

### Task 8: The review screen

**Files:**
- Create:
  - `frontend/src/features/handout/types.ts` (`HRun`, `HBlock`, `TeacherHandout`)
  - `HandoutBlocks.tsx`
  - `src/features/teacher/HandoutPanel.tsx`, `HandoutReview.tsx`, `BlankEditor.tsx`
  - `src/styles/handout.css`
- Modify:
  - `LessonEditor.tsx` (the panel, under the deck panel)
  - `src/features/teacher/index.tsx` (route `lessons/:lid/handout`)
  - `src/lib/api.ts` (`api.teacher.lessons.{uploadHandout, handout, removeHandout, setSlides,
    editBlank, makeBlank, unblank}`)
  - `src/lib/types.ts` (`LessonDetail.handout`)
- Test: `HandoutBlocks.test.tsx`, `HandoutReview.test.tsx`, `HandoutPanel.test.tsx`

**Interfaces:**
- Produces: `HandoutBlocks({ blocks: HBlock[]; renderBlank(blankId: number): ReactNode;
  markRuns?: boolean })`.
  - It renders `p`, `h`, `code` (`<pre><code>`), `table`, `img` and `br`. Consecutive `li` blocks
    are grouped into `ol` / `ul` nested by `level`.
  - With `markRuns`, each text run is a `<span data-run={id}>`.
  - Text is always rendered as text.

- [ ] **Step 1: Write the failing tests.**
  - **`HandoutBlocks`:**
    - an ordered and an unordered list, with a level-1 item nested;
    - a table cell holding a blank;
    - a text run `<b>x</b>` shows literally;
    - `img` has its `alt`.
  - **`HandoutPanel`:**
    - uploading a `.docx` sends the multipart PUT;
    - 413 shows "That file is over 20 MB.";
    - the summary reads "12 blanks in 5 sections", with a "Review the handout" link.
  - **`HandoutReview`:**
    - **Report:** its lines show.
    - **Slide ticks:**
      - a section shows the deck's thumbnails as toggle buttons (`aria-pressed`, name "Slide 2
        for <heading>");
      - toggling one sends `setSlides` with the new list;
      - a 409 shows its reason, and the toggle reverts.
    - **A blank:**
      - it is a button named "Blank 3: for loop" ("Blank 3: no answer yet" when empty);
      - opening it shows `BlankEditor`, with answers one per line and "Match case";
      - Save sends `editBlank` with the lines;
      - "Turn back into text" sends `unblank`.
    - **Make a blank:** selecting "loop" inside one run shows "Make a blank", which sends
      `makeBlank` with code-point offsets. A selection across two runs shows nothing.
    - **Re-upload:** "Upload a new version" re-uploads.
- [ ] **Step 2: Run** `npx vitest run src/features/handout src/features/teacher`. Expected: FAIL.
- [ ] **Step 3: Implement.** The review screen is not a text editor: the spec sends typos, tables
  and code back to Word.
- [ ] **Step 4: Run** vitest, typecheck, lint and build (PASS). Commit `feat: the handout review screen`.

### Task 9: Students' answers, release and secrecy (backend)

**Files:**
- Create: `backend/app/services/answers.py`
- Modify:
  - `backend/app/services/snapshot.py`
  - `backend/app/api/student.py`
  - `backend/app/api/teacher/runs.py`
- Test:
  - `tests/test_answers.py`
  - `tests/test_student_api.py`
  - `tests/test_secrecy.py`
  - `tests/test_snapshot.py`

**Interfaces:**
- Consumes: Task 6's tables. Not `members.step_access`: step locks do not apply to the handout
  (§8.2).
- Produces:
  - `answers.normalise(value: str, match_case: bool) -> str`:
    - Unicode NFC;
    - `‘ ’ ‚ ‛ ′` become `'`, and `“ ” „ ‟ ″` become `"`;
    - any Unicode space becomes a space;
    - strip, and collapse runs of whitespace to one space;
    - `casefold()` unless `match_case`.
  - `answers.is_correct(value: str, accepted: Sequence[str], match_case: bool) -> bool`. An empty
    value, or no accepted answers, is never correct.
  - `runs.writable_for_class(class_id) -> sqlite3.Row | None`, with `GRACE_S = 10`. It is also
    used by Task 13's routes.
  - `answers.save(run_id, student_id, client: str, items: list[tuple[int, str, int]]) ->
    dict`, where each item is `(blank_id, value, seq)`. It returns
    `{"saved": [blank_id], "ignored": [blank_id]}`.
    - It raises `Blocked(runs.ENDED)` more than `GRACE_S` after the run ended.
    - It raises `Blocked(RELEASED)` more than `GRACE_S` after release, where `RELEASED = "Your
      teacher has released the answers"`.
    - It raises `ValueError` for a blank not in the lesson's handout, or a value over 200
      characters.
    - For a row from the same `client`, it upserts only where `seq` is higher than the stored
      one. A row from another client is overwritten, so the last to arrive wins. Every item not
      written is listed in `ignored`.
    - It sets `run_members.last_activity_at`, joining the student if needed.
    - It never bumps a revision.
  - `answers.student_view(run_id, student_id) -> dict`, shaped:

    ```
    {version, sections: [{id, heading, slides, blocks}], blanks: [{id, code}],
     answers: {"<blank id>": value}, released: bool,
     results?: {"<blank id>": {correct: bool, accepted: [str]}}}
    ```

    `results` is present only once released.
  - `answers.release(run_id) -> None`. It sets `answers_released_at` the first time, bumps the
    rev, and works on an ended run.
  - **Snapshot:** `handout: {version} | None` and `answers_released: bool`.
  - **Routes:**
    - `GET /api/student/handout`. It answers 409 "There's no live lesson right now", or 404 "This
      lesson has no handout".
    - `POST /api/student/handout/answers {client, answers: [{blank_id, value, seq}]}`, with
      `client` 8 to 64 URL-safe characters and at most 100 items, answers
      `{saved, ignored}`.
    - `POST /api/teacher/runs/{rid}/release` answers `{run}`.

- [ ] **Step 1: Write the failing tests.**
  - **`normalise`, as a table:**
    - `("  Print(“hi”) ", False)` gives `'print("hi")'`;
    - `"a   b"` gives `"a b"`;
    - match case keeps `Print`.
  - **Saving:**
    - `test_save_keeps_the_newest_by_seq`: from one client, seq 5 then seq 3 keeps the value of
      5, and the second response lists the blank in `ignored`, not `saved`;
    - `test_a_second_device_with_a_lower_seq_still_saves`: client B's seq 1 after client A's
      seq 9 is saved, and listed in `saved`;
    - `test_save_does_not_bump_revisions`: neither `runs.rev` nor the member's rev moves;
    - `test_save_just_after_release_is_kept`: at +9 s it is saved, and at +11 s it is 409 with
      `RELEASED` (fake clock);
    - `test_save_just_after_the_run_ends_is_kept`: the same at +9 s and +11 s after `end`;
    - `test_blank_of_another_lesson_is_422`.
  - **Release:**
    - `test_release_bumps_the_rev_once`: a second release is a no-op, with no bump;
    - `test_release_works_on_an_ended_run`.
  - **`test_answers_stay_secret_until_release`** (`tests/test_secrecy.py`):
    - set up a handout whose answers are "zebracorn" and "quokkaline", and a live run;
    - the student polls `/state`, GETs the handout, saves "wrong", moves and opens a step, and
      the teacher polls `/live`;
    - neither string appears in any of those response bodies;
    - after release, the handout's `results` carry both.
  - **Route guard:** strengthen `test_student_route_takes_no_ids` so it also fails on a query
    parameter or a body model field named `class_id`, `run_id` or `student_id`, with a
    can-fail twin as for paths.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the backend suite (PASS). Commit `feat: save students' answers, release them, keep them secret until then`.

### Task 10: The student's handout

**Files:**
- Create:
  - `frontend/src/lib/drafts.ts`
  - `src/features/handout/useHandout.ts`, `StudentHandout.tsx`, `HandoutContext.ts`
  - `src/features/student/NotesPanel.tsx`
- Modify:
  - `src/modules/slides/StudentView.tsx`
  - `src/features/student/StudentApp.tsx`
  - `src/lib/api.ts` (`api.student.handout()`, `api.student.saveAnswers(items, init?)`)
  - `src/lib/types.ts`
  - `src/styles/student.css`, `handout.css`
- Test:
  - `drafts.test.ts`, `useHandout.test.tsx`, `StudentHandout.test.tsx`
  - `src/modules/slides/StudentView.test.tsx`, `StudentApp.test.tsx`

**Interfaces:**
- Consumes: Task 9's routes and snapshot fields; Task 8's `HandoutBlocks`.
- Produces:
  - **Drafts** (in `sessionStorage`, never `localStorage`):
    - `readDraft(runId, blankId): string | null`;
    - `writeDraft(runId, blankId, value)`;
    - `clearDraft(runId, blankId, value)`, which clears only if the draft still equals `value`;
    - keys `tlp.draft.<runId>.<blankId>`;
    - `clientId(): string` is a random id made once per tab and kept as `tlp.client`;
    - `nextSeq(): number` is `max(Date.now(), last + 1)`, persisted as `tlp.seq`.
  - `useHandout(run: RunSnapshot | null)` returns:

    ```
    { data: StudentHandoutData | null; values: Record<number, string>;
      setValue(blankId: number, value: string): void; status: 'saved' | 'saving' | 'offline' }
    ```

    - It fetches again when `run.handout?.version` or `run.answers_released` changes.
    - At load, a draft wins over the server's value and is queued.
    - The queue is single-flight. It sends at most once per 1000 ms, carrying every changed blank
      with its latest value and `nextSeq()`.
    - A network failure retries after 2, 4, 8, then every 15 s.
    - A 409 (the grace is over) stops the queue, clears the drafts, and fetches again.
    - It flushes with `fetch(..., { keepalive: true })` on `pagehide` and when the page is hidden.
    - A blank's draft clears only when the response lists it in `saved` and the draft still holds
      the value that was sent.
  - `StudentHandout({ data, values, onChange, currentSlide: number | null })`. `currentSlide` is
    1-based: it is the slide the student's slides view shows (the teacher's while following,
    their own while paging a stretch), and `null` on other steps.
    - **Sections:** those tagged with `currentSlide` get `is-current` and `aria-current="true"`.
    - **Following the slide:** a change of `currentSlide` scrolls the first tagged section into
      view, unless an input in the handout has focus, or the student scrolled or touched the
      handout in the last 5000 ms.
    - **Blanks before release:** each is an `<input>` with `aria-label="Blank n"`,
      `maxLength={200}`, `autoCapitalize="off"`, `autoCorrect="off"` and `spellCheck={false}`.
    - **After release** (read-only):
      - a right answer shows its value, with "Right" for screen readers;
      - a wrong one shows its value struck through, with "Answer: <accepted[0]>" beside it;
      - an empty one shows "No answer · Answer: …".
  - **Slides `StudentView`:** with `run.handout`, it shows `StudentHandout` and a "Show slide"
    toggle (`aria-expanded`) that shows the current slide. Without one, it shows the slide as
    before.
  - **`StudentApp`:** while the shown step is not a slides step and the run has a handout, a
    "Notes" button in the header opens `NotesPanel` (role `complementary`, with a close button).
    The handout state is held once, in `Lesson`, via `HandoutContext`.

- [ ] **Step 1: Write the failing tests.**
  - **`drafts`:** `nextSeq` rises even when the clock stands still; a draft survives a remount.
  - **`useHandout`** (MSW, fake timers):
    - three changes within a second send one POST with the last value;
    - a change while a POST is in flight goes in the next one;
    - a network error retries after 2 s;
    - a 409 stops sending and fetches the handout again;
    - `pagehide` sends with `keepalive: true`;
    - a draft present at mount is shown and sent;
    - a blank listed in `ignored` keeps its draft;
    - every request carries the same `client`, and a rising `seq`.
  - **`StudentHandout`:**
    - the section for slide 3 has `aria-current`, and `scrollIntoView` is called on a slide
      change;
    - not while an input has focus;
    - not within 5 s of a scroll;
    - after release, "Answer: for" shows for a wrong value;
    - the inputs carry the four attributes.
  - **Slides `StudentView`:** with a handout, it shows the notes and "Show slide"; without one,
    the image.
  - **`StudentApp`:** on a non-slides step with a handout there is a "Notes" button that opens
    the panel; with no handout there is none.
- [ ] **Step 2: Run** `npx vitest run src/lib src/features/handout src/features/student src/modules`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** vitest, typecheck, lint and build. The student entry chunk must stay under
  200 KB gzip. Expected: PASS. Commit `feat: the student's running handout, saved as they type`.

### Task 11: Notes on the teacher's console

**Files:**
- Modify:
  - `backend/app/services/dashboard.py`, `answers.py`
  - `backend/app/api/teacher/runs.py`
  - `frontend/src/features/teacher/Dashboard.tsx`, `RunPage.tsx`
  - `src/lib/api.ts`, `types.ts`
- Create: `frontend/src/features/teacher/NotesDetail.tsx`
- Test:
  - `tests/test_dashboard.py`, `tests/test_answers.py`, `tests/test_runs_api.py`
  - `Dashboard.test.tsx`, `NotesDetail.test.tsx`, `RunPage.test.tsx`

**Interfaces:**
- Produces:
  - **`dashboard.live`** adds:
    - per student, `notes: {filled: int, correct: int} | None`;
    - top level, `notes: {blanks: int, filled_pct: int, right_pct: int} | None`, where
      `right_pct` is right answers over filled ones, rounded, and 0 when nothing is filled.

    Both are `None` without a handout. The notes are worked out with two queries, the blanks and
    the run's answers.
  - `answers.teacher_detail(run_id) -> dict`, shaped:

    ```
    {released: bool,
     blanks: [{id, number, section, answers, filled, correct, right_pct,
               top_wrong: {value, names: [str]} | null}]}
    ```

    `top_wrong` is the most common wrong value after `normalise` (ties broken alphabetically),
    shown as its first-written raw value, with the names of the students who wrote it.
  - `GET /api/teacher/runs/{rid}/handout`.
  - **Release on the console:** "Release answers", shown while the run has a handout and the
    answers are not released, opens a confirm dialog: "Release the answers? Students will see
    which answers are right, and their notes become read-only." Then it shows the status
    "Answers released".
  - **Notes column:** the Dashboard gains a "Notes" column. A cell reads "8 of 12 · 6 right",
    and the header reads "Notes: 70% filled, 82% right", with a "Details" button that opens
    `NotesDetail`. The detail polls every 5 s while it is open.

- [ ] **Step 1: Write the failing tests.**
  - **Backend:**
    - the counts for two students with right, wrong and empty answers;
    - `top_wrong` picks the commoner wrong answer and names its writers;
    - another teacher's run answers 404.
  - **Front end:**
    - the Notes cell and header text;
    - Release goes through the confirm dialog, posts, and shows "Answers released";
    - the detail lists "Blank 3 · 40% right · most common wrong: "while" (Ana, Ben)" and polls.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** both suites, typecheck and lint (PASS). Commit `feat: notes on the dashboard, and releasing answers`.

## Part D — Uploaded interactives

### Task 12: Interactive files: upload, serving, and the `lesson` runtime

**Files:**
- Create:
  - `backend/app/services/lesson_runtime.py` (the placement logic of `inject` comes from the
    workshop's `backend/app/services/runtime.py`)
  - `backend/app/services/interactives.py`
  - `backend/app/api/interactives.py`
- Modify: `backend/app/api/teacher/lessons.py` (upload route), `backend/app/main.py`
- Test:
  - `tests/test_lesson_runtime.py`
  - `tests/test_lesson_runtime_js.py` (runs the script under Node, as the workshop's
    `test_runtime_js.py` does; skipped when `node` is absent, with a reason)
  - `tests/test_interactives_api.py`

**Interfaces:**
- Produces:
  - `lesson_runtime.SCRIPT`, `TAG = '<script id="tlp-runtime">' + SCRIPT + "</script>"` and
    `inject(html: str) -> str`, with the workshop's placement: after the head's charset meta,
    else `<head>`, else `<html>`, else the doctype, else the start.
  - **The page sees `window.lesson`**, set by plain assignment (a configurable property, so a
    page's own `let lesson` cannot throw), frozen:
    - `version: 1`;
    - `progress(f)` sends a finite number clamped to 0..1;
    - `score(points, max)` needs finite numbers with `max > 0` and `0 <= points <= max`;
    - `event(name, data?)` needs a name of 1 to 64 characters, and data that is JSON of at most
      2048 bytes (UTF-8);
    - `complete()`;
    - `save(state): Promise<void>` rejects `Error("save takes JSON up to 64 KB")`;
    - `load(): Promise<unknown | null>`.

    An invalid argument to the first four calls `console.warn` and is ignored, never thrown.
    Messages to the parent are `{tlp: 1, id?, call, ...}` posted to `'*'`. Replies are accepted
    only from `window.parent` with `tlp === 1` and a pending id, whose prefix is a nonce for each
    document. With no parent (the file opened alone), the calls do nothing, `save` resolves and
    `load` resolves `null`.
  - `interactives.store(teacher_id, lesson_id, data: bytes, filename: str) -> {"file", "name",
    "size"}`:
    - the file must be `.html` or `.htm` (415 otherwise);
    - at most 5 MB (413);
    - UTF-8, with a BOM allowed (otherwise `UserFacingError` → 422, "Save the file as UTF-8 and
      upload it again");
    - it is stored with mime `text/html`;
    - it is not refused during a live run, because nothing changes until the steps are saved.
  - `POST /api/teacher/lessons/{lid}/interactives` (multipart).
  - **`GET /api/interactives/{sha}`** needs no token: the hash is the capability, as for files.
    - It answers 404 unless the file's mime is `text/html`.
    - The body is `inject(html)`, with `text/html; charset=utf-8`.
    - The headers are `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`,
      `Referrer-Policy: no-referrer`, and `Content-Security-Policy: POLICY`, where:

```python
CDNS = "https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://unpkg.com"
POLICY = (
    "sandbox allow-scripts allow-forms allow-modals; default-src 'none'; "
    f"script-src 'unsafe-inline' 'unsafe-eval' {CDNS}; "
    f"style-src 'unsafe-inline' {CDNS} https://fonts.googleapis.com; "
    f"font-src data: {CDNS} https://fonts.gstatic.com; img-src data: blob: {CDNS}; "
    "media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; "
    "frame-src 'none'"
)
```

  The header's `sandbox` gives the page an opaque origin even when its URL is opened on its own.
  The header can't be removed from inside the page. `allow-forms` lets a page's JavaScript form
  handlers run; `form-action 'none'` still stops a submission.

- [ ] **Step 1: Write the failing tests.**
  - **Serving:**
    - `test_interactive_is_served_sandboxed_and_offline`: the CSP equals `POLICY`, it has no
      `allow-same-origin`, and it has `connect-src 'none'`;
    - `test_runtime_comes_before_the_pages_own_scripts`: it comes after the charset meta and
      before the page's first `<script>`;
    - `test_only_html_is_served_here`: a PNG's sha answers 404.
  - **Upload:** 415, 413, 422 for non-UTF-8, and 404 for another teacher's lesson.
  - **Under Node** (a stubbed `window`, `parent` and `postMessage`):
    - `let lesson = 1;` run after the script does not throw;
    - `progress(2)` posts `value: 1`;
    - `event("x", <3 KB>)` warns and posts nothing;
    - `save` resolves when `parent` answers `{tlp: 1, id, ok: true}`, and ignores the same answer
      from another source;
    - a 70 KB `save` rejects;
    - with no parent, `load()` resolves `null`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the backend suite (PASS; the Node test runs on the Mac).
  - The `Dockerfile`'s **test stage** (only that stage) installs Debian's `nodejs`, so the Node
    test runs in the container too, and the container's "0 skipped" holds.
  - Rebuild and run the test stage.
  - Commit `feat: upload and serve interactives, sandboxed and offline, with the lesson runtime`.

### Task 13: The interactive step on the server

**Files:**
- Create:
  - `backend/app/migrations/0007_step_states.sql`
  - `backend/app/modules/interactive.py`
  - `backend/app/services/step_states.py`
- Modify:
  - `backend/app/modules/base.py`, `__init__.py`, `slides.py`
  - `backend/app/services/lessons.py`, `dashboard.py`
  - `backend/app/api/student.py`
- Test:
  - `tests/test_modules.py`, `tests/test_step_states.py`, `tests/test_student_api.py`
  - `tests/test_lessons.py`, `tests/test_dashboard.py`

**Schema (0007):**

```sql
CREATE TABLE step_states (       -- no ON DELETE on step_id: a step with work is never deleted
    run_id         INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id     INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    step_id        INTEGER NOT NULL REFERENCES steps(id),
    state_json     TEXT,
    progress       REAL,
    score          REAL,
    max_score      REAL,
    completed_at   TEXT,
    events         INTEGER NOT NULL DEFAULT 0,
    dropped_events INTEGER NOT NULL DEFAULT 0,
    seconds        INTEGER NOT NULL DEFAULT 0,  -- time on screen, so a call-less page shows time spent
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (run_id, student_id, step_id)
);
CREATE TABLE interactive_events (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    step_id    INTEGER NOT NULL REFERENCES steps(id),
    name       TEXT NOT NULL,
    data_json  TEXT NOT NULL,
    at         TEXT NOT NULL
);
CREATE INDEX interactive_events_step ON interactive_events(run_id, step_id, student_id, id);
```

**Interfaces:**
- Consumes: Task 3's `members.step_access`; Task 12's files.
- Produces:
  - `LessonContext(slide_count: int | None, file_mime: Callable[[str], str | None] = lambda _: None)`.
    `lessons._context` passes `files.mime_of`.
  - `Module.summary(cells: list[Cell], students: int) -> dict`, replacing `statuses`:
    - slides answer `{viewed, of}`, as before;
    - an interactive answers `{done, of, mean_score_pct: int | None}`.
  - `InteractiveModule`:
    - `type = "interactive"`, `label = "Interactive"`, `tracks_activity = True`;
    - settings `{file: <64-hex>, name: <1–120 chars>}`;
    - `validate` raises "Upload the interactive's HTML file" unless `ctx.file_mime(file) ==
      "text/html"`;
    - `problem` reports "Step n's interactive file is missing" when its row is gone.
  - **Late writes:** every write below accepts a step that is `open` or `review`, refuses
    `locked` with `Blocked("That step isn't open right now")`, and finds its run with
    `runs.writable_for_class` (Global Constraints, "Late writes").
  - `step_states.report(run_id, student_id, step_id, *, progress: float | None, score:
    tuple[float, float] | None, completed: bool, events: list[tuple[str, Any]], dropped: int,
    seconds: int) -> None`:
    - `seconds` (0 to 120 per report) adds to the step's time on screen. A report carrying only
      `seconds` does **not** count as activity: it never clears the stuck flag;
    - `progress` and `score` are last-wins, and `completed` sets `completed_at` once and
      `progress` to 1;
    - each event is checked again (name 1–64 characters, data JSON of at most 2048 bytes), and a
      bad one is dropped and counted;
    - at most 10 events per rolling second per `(run, student)` are kept, using an in-process
      deque of `_clock()` times (`_clock = time.monotonic`, replaceable in tests); the rest are
      dropped and counted, together with the client's own `dropped`;
    - it sets `last_activity_at` (except for a time-only report), and does it all in one
      transaction, with no revision bump.
  - `step_states.save(run_id, student_id, step_id, state: Any) -> None` raises
    `ValueError("Saved state is over 64 KB")`.
  - `step_states.load(run_id, student_id, step_id) -> Any | None`.
  - **Routes** (the step id is in the body):
    - `POST /api/student/steps/report {step_id, progress?, score?: {points, max}, completed?,
      events?: [{name, data}] (≤ 50), dropped?: int, seconds?: int}` answers 204;
    - `POST /api/student/steps/save {step_id, state}` answers 204;
    - `POST /api/student/steps/load {step_id}` answers `{state}`.
  - **`replace_steps` refuses:**
    - removing a step that has `step_states` or `interactive_events` rows: `Blocked("Step n has
      students' work from an earlier lesson, so it can't be removed")`;
    - changing such a step's type.

    Changing its file is allowed, so the teacher can fix an interactive.
  - **`dashboard.live` cells:** a student's `steps` value becomes a `Cell`:
    - `done` when completed;
    - `in_progress` when there is progress above 0, a score, saved state or any event;
    - `opened` when it has been opened;
    - else `not_started`.

    The cells are worked out with one extra query over `step_states`.
  - **Keeping the console working until Task 14:** this task also changes
    `DashboardStudent.steps` in `frontend/src/lib/types.ts` to `Record<string, DashboardCell>`,
    and makes `Dashboard.tsx` read `cell.status`. Task 14 makes the cells module-driven.

- [ ] **Step 1: Write the failing tests.**
  - **`validate`:** no file, a PNG's sha, and an HTML sha.
  - **Reporting:**
    - progress last-wins;
    - `completed` sets progress to 1;
    - events are stored;
    - an 11th event inside one second is dropped and `dropped_events` is 1 (fake clock);
    - a 65-character name or 3 KB of data is dropped and counted;
    - a locked step answers 409;
    - after the teacher's Next, a report and a save for the step just left (now `review`) are
      accepted;
    - after `end`, a save at +9 s is accepted, and at +11 s answers 409 (fake clock);
    - no rev moves, and `last_activity_at` does;
    - a report of only `seconds: 30` adds 30 and leaves `last_activity_at` alone, and 500 is
      refused with 422.
  - **Saving:** over 64 KB answers 422; `load` before any save is `null`.
  - **Steps:** `replace_steps` refuses to remove a step with work, and deleting the lesson still
    succeeds.
  - **Dashboard:** a stuck student on an interactive after 5 idle minutes (fake clock); the cell
    statuses; the interactive summary.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the backend suite (PASS). Commit `feat: the interactive step: state, reports, events and their limits`.

### Task 14: The interactive step in the browser, and module-driven dashboard cells

**Files:**
- Create:
  - `frontend/src/modules/interactive/{bridge.ts, reporter.ts, authoring.ts, settings.ts,
    StudentView.tsx, SettingsEditor.tsx, ProjectorView.tsx, Cell.tsx}`
  - `frontend/src/components/InteractiveFrame.tsx`
- Modify:
  - `src/modules/types.ts` (`StepType` adds `'interactive'`; `ModuleUI` gains
    `summaryText(summary): string` and `Cell?: FC<{ cell: DashboardCell }>`)
  - `src/modules/registry.tsx`
  - `src/features/teacher/Dashboard.tsx`
  - `src/lib/api.ts` (`api.student.{report, save, load}`,
    `api.teacher.lessons.uploadInteractive`)
  - `src/lib/types.ts`
- Test:
  - `bridge.test.ts`, `reporter.test.ts`
  - `StudentView.test.tsx`, `SettingsEditor.test.tsx`
  - `Dashboard.test.tsx`, `registry.test.ts`

**Interfaces:**
- Consumes: Task 12's route and runtime messages; Task 13's routes and `Cell`.
- Produces:
  - `attachLessonBridge(frame: HTMLIFrameElement, h: LessonHandlers): () => void`.
    - It takes only messages with `event.source === frame.contentWindow`, `data.tlp === 1` and a
      known `call`, and checks every field again, because the page is untrusted.
    - It answers `save` and `load` with `{tlp: 1, id, ok, value | error}` posted to the frame's
      window with `'*'`.
  - `LessonHandlers { progress(v): void; score(p, m): void; event(name, data): void; complete():
    void; save(state): Promise<void>; load(): Promise<unknown> }`.
  - `createReporter(stepId: number, send = api.student.report): Reporter & { flush(keepalive?:
    boolean): void; dispose(): void }`:
    - it holds the last progress, the last score, `completed`, and up to 100 events (any more are
      dropped and counted into `dropped`);
    - it sends at most once per 1000 ms, with one request in flight and at most 50 events each;
    - `complete()` sends at once;
    - it counts whole seconds while the frame is shown and the page is visible, and sends them
      at least every 30 s, even when the page makes no calls (spec: "opened and time spent");
    - it flushes with `keepalive` on `pagehide` and on `dispose`;
    - a failed send keeps what it held for the next send.
  - **Modes:**
    - `live` (step `open` and run live): everything is sent. A 409 makes `save` reject with
      `Error("Not saved: this step is closed")`, and the reporter drops what it held;
    - `review`: `load` reads the server, and writes resolve unsaved. A frame that turns from
      `live` to `review` first flushes what it held, which the server accepts (Global
      Constraints, "Late writes");
    - `preview` (the teacher's Try it, and the projector): save and load go to memory, and the
      rest is dropped.
  - `InteractiveFrame({ file, title, mode, stepId })`:
    - `src = BASE + "/api/interactives/" + file`;
    - `sandbox="allow-scripts allow-forms allow-modals"` exactly;
    - it fills the step area, and re-attaches the bridge on each `load` event.
  - **`SettingsEditor`:**
    - a file input (`.html,.htm`) uploads and sets `{file, name}`, and shows the name and size;
    - "Try it" shows a preview frame;
    - "How to write one" shows `AI_PARAGRAPH` with a Copy button, and "Download the starter
      file" saves `STARTER_HTML` as `interactive-starter.html`.
  - **`authoring.ts`:**
    - `AI_PARAGRAPH` is the text below.
    - `STARTER_HTML` is a page of under 80 lines that uses every call: a slider for `progress`,
      a three-question check for `score` and `event`, `save` / `load` of the answers, and a
      Finish button for `complete`.

> Write this interactive as one self-contained HTML file. You may load libraries only from
> cdnjs.cloudflare.com, cdn.jsdelivr.net or unpkg.com, and fonts from Google Fonts; it cannot
> fetch anything or send data anywhere. The lesson platform gives the page a `lesson` object.
> Report what the student does with it: `lesson.progress(f)` with a fraction from 0 to 1;
> `lesson.score(points, max)`; `lesson.event(name, data)` for a notable action (a name up to 64
> characters, data a small JSON object under 2 KB, at most 10 a second); `lesson.complete()` when
> the student finishes. `await lesson.save(state)` keeps a JSON object up to 64 KB for this
> student, and `await lesson.load()` gives it back (`null` the first time), so the student can
> come back to their work. Never ask for the student's name. The page must still work if
> `lesson` calls do nothing (opened on its own). Do not declare your own variable called `lesson`.

  - **`Dashboard`:**
    - a column's summary is `MODULES[type].summaryText(summary)`, so slides still read "3 of 5
      viewed";
    - a cell uses `MODULES[type].Cell` when there is one, else "—", "Opened", "In progress" or
      "Done";
    - the interactive `Cell` shows a `<progress>` named "Progress", "7/10", "Done" and the time
      spent ("4 min").

- [ ] **Step 1: Write the failing tests.**
  - **`bridge`:**
    - a message from another window is ignored;
    - a wrong `tlp` or a missing `call` is ignored;
    - `progress(5)` reaches the handler as 1;
    - an event with 3 KB of data is not forwarded;
    - `save` is answered `ok`;
    - 500 messages in a burst neither throw nor call `save`.
  - **`reporter`** (fake timers):
    - 30 progress calls within a second send one request, with the last value;
    - `complete()` sends at once;
    - 120 events send 50, then 50, with `dropped: 20`;
    - `pagehide` sends with `keepalive: true`;
    - a failed send is retried with the held data;
    - a page that makes no calls still sends `seconds: 30` after 30 visible seconds, and none
      while hidden.
  - **`StudentView`:**
    - the iframe's `src` and `sandbox` are exact, with no `allow-same-origin`;
    - in review, `save` resolves with no request.
  - **`SettingsEditor`:** upload, starter download, and Try it.
  - **`Dashboard`:** the slides text is unchanged, and the interactive cell is shown.
  - **`registry.test`** still requires an entry for every backend type.
- [ ] **Step 2: Run** `npx vitest run src/modules src/components src/features/teacher`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** vitest, typecheck, lint and build (PASS). Commit `feat: the interactive step on student devices, in the editor and on the projector`.

### Task 15: The interactive detail panel

**Files:**
- Modify:
  - `backend/app/modules/base.py` (an optional `detail`), `interactive.py`
  - `backend/app/services/step_states.py`
  - `backend/app/api/teacher/runs.py`
  - `frontend/src/modules/types.ts` (`DetailPanel?: FC<{ runId: number; step: DashboardStep }>`)
  - `Dashboard.tsx`
- Create: `frontend/src/modules/interactive/DetailPanel.tsx`
- Test: `tests/test_step_states.py`, `tests/test_runs_api.py`, `DetailPanel.test.tsx`, `Dashboard.test.tsx`

**Interfaces:**
- Produces:
  - `GET /api/teacher/runs/{rid}/steps/{sid}` answers `{type, detail}`. For an interactive,
    `detail` is shaped:

    ```
    {students: [{id, name, progress, score, max, completed, seconds,
                 last_event: {name, at} | null, dropped}],
     done, of, mean_score_pct, events_by_name: [{name, count}]}
    ```

    `events_by_name` is sorted by count, highest first. A step type with no detail answers 404.
  - `GET /api/teacher/runs/{rid}/steps/{sid}/students/{stid}/events` answers
    `{events: [{name, data, at}]}`, newest first, at most 200.
  - The step's column header gets a "Details" button only when its module has a `DetailPanel`.
    The panel polls every 5 s while it is open. A student's "Events" button lists their events.

- [ ] **Step 1: Write the failing tests.**
  - The detail's numbers for three students.
  - Events come newest first, capped at 200.
  - Another teacher's run answers 404.
  - The panel renders, polls (fake timers), and shows a student's events.
  - A slides column has no "Details" button.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** both suites (PASS). Commit `feat: the interactive's detail panel on the dashboard`.

## Part E — Prove it

### Task 16: Poll load test

**Files:**
- Create:
  - `backend/scripts/seed_demo.py`. It uses the services directly on `TLP_DATABASE_PATH`.
    `--classes 3 --students 40` makes:
    - a teacher, with its password read from `TLP_SEED_PASSWORD`;
    - the classes;
    - a lesson with a fake-converted deck, a handout built with `tests/docx_fixtures.py`'s
      builder, and an interactive step;
    - a live run per class.

    It prints the class ids.
  - `backend/scripts/loadtest_poll.py`, from the workshop's, adapted. It:
    - signs in as the teacher and reads each class's names and PINs;
    - signs every student in;
    - then, for `--seconds`, polls `/api/student/state` once a second with the revisions it holds,
      and the teacher's `/live` once a second per run;
    - with `--typing`, each student also saves one answer every 2 s.

    It reports p50, p95 and p99 of server time (`X-Process-Time`) and of wall time, and exits 1
    on any non-200, or on a server-time p95 of 20 ms or more for either poll.
  - `docs/verification/2026-12-plan-2-load.md`.

- [ ] **Step 1: Seed on the host, then serve from the image.** The production image holds only
  `app/`, so the scripts run from the host's backend venv.
  1. Seed: `TLP_DATABASE_PATH=$PWD/loadtest-data/tlp.sqlite TLP_FILES_DIR=$PWD/loadtest-data/files TLP_FAKE_CONVERTER=1 .venv/bin/python scripts/seed_demo.py --classes 3 --students 40`.
     The directory is gitignored.
  2. Serve that directory from the production image, with no server running while seeding:
     `docker run --rm -p 8000:8000 -v $PWD/loadtest-data:/data tlp`.
  3. From the host, run `loadtest_poll.py --seconds 120`, then the same with `--typing`.
- [ ] **Step 2: Record** the numbers and the machine in the verification file.
- [ ] **Step 3: If the budget fails**, the known cost is the 7 connections per unchanged student
  poll (follow-ups). Read the poll on one connection: pass `conn` into `runs.live_for_class`,
  `members.touch`'s read, `snapshot.run` and `members.snapshot`. Prove it with a test that counts
  `db.connect` calls (at most 2). Then measure again.
- [ ] **Step 4: Commit** `test: poll load test for three classes of forty`.

### Task 17: End-to-end lesson with notes and an interactive

**Files:**
- Create:
  - `frontend/e2e/notes-and-interactive.spec.ts`
  - `frontend/e2e/fixtures/handout.docx`, built once by
    `backend/scripts/make_e2e_handout.py` (committed, with the builder)
  - `frontend/e2e/fixtures/interactive.html`
- Modify:
  - `frontend/e2e/fixtures/backend.ts`, if it needs the new routes
  - `CLAUDE.md`, `backend/CLAUDE.md`, `frontend/CLAUDE.md`

- [ ] **Step 1: Write the journey** (Chromium and WebKit).
  1. **The teacher builds the lesson:**
     - uploads the deck and the handout;
     - ticks slide 1 for section 1, and sets one blank's answers;
     - adds an interactive step with `interactive.html`, whose Finish button calls
       `lesson.score(1, 1)` and `lesson.complete()`;
     - starts the run.
  2. **The student signs in:**
     - sees section 1 marked current;
     - types an answer;
     - reloads, and the answer is still there.
  3. **The dashboard** shows "1 of 2 · 0 right" (or the fixture's numbers).
  4. **The interactive:** the teacher presses Next to the interactive step, the student presses
     Finish inside the frame, and the dashboard's cell shows "1/1" and "Done".
  5. **Release:** the teacher releases, and the student's handout shows "Answer: …" and becomes
     read-only.
- [ ] **Step 2: Run** `npx playwright test`. Expected: PASS on both browsers, with the existing
  spec still passing.
- [ ] **Step 3: Update the three `CLAUDE.md` files.** Add:
  - the handout's format and the secrecy rule;
  - the revision rule for saves and reports;
  - the interactive's route, CSP and runtime;
  - `step_states`;
  - the strict-edit rule;
  - the seed and load-test scripts;
  - `docs/deployment.md`.
- [ ] **Step 4: Commit** `test: the whole lesson with notes and an interactive, end to end`.

### Task 18: Release to Railway, and the dry run

- [ ] **Step 1: Verify everything.**
  - the backend suite;
  - the container test stage (0 skipped);
  - vitest, typecheck, lint and build;
  - e2e on both browsers;
  - no `console.log`, and no secrets.

  Then run the whole-branch review (subagent-driven-development's final review) and its fix wave.
- [ ] **Step 2 [Teacher]: Merge and deploy.** With the teacher's word:
  - download a backup from the live site (Task 2's button);
  - merge into `main` and push, which deploys;
  - check that `/api/health` answers `"schema": 7`.
- [ ] **Step 3 [Teacher]: Dry run on Railway, with the teacher present.**
  - **The lesson:** the teacher builds one real lesson from his own deck and highlighted Word
    copy.
  - **Students:** two or three student devices on school Wi-Fi sign in. They follow slides,
    fill blanks, use one interactive, and see the release.
  - **The CDN check:** a student device loads a test interactive that pulls a library from each
    of cdnjs, jsDelivr, unpkg and Google Fonts.
    - Record which load.
    - Any CDN that is blocked becomes a follow-up: the platform's own library route, as the
      workshop's `/api/lib/`.
  - **PIN sheet:** print one real sheet and check that a class of 40 fits on two pages.
  - **Record** the dry run in `docs/verification/2026-12-plan-2-dry-run.md`.
- [ ] **Step 4: Close the follow-ups.**
  - Tick what plan 2 closed in `docs/superpowers/plans/2026-12-03-plan-1-followups.md`.
  - Write `docs/superpowers/plans/2026-12-plan-2-followups.md` with what is left for round 1b
    (PDF, My notes, the preview call panel, the one-student view, CSV, HTML decks).
  - Commit `docs: plan 2 dry run and follow-ups`.
