# CLAUDE.md

**Lesson Path** (a working name; `PRODUCT_NAME` in `backend/app/config.py` and
`frontend/src/lib/product.ts`): a teacher-led lesson platform. A teacher builds a lesson from
ordered steps (plan 1: slides from an uploaded PowerPoint) and leads it live; student devices
follow the teacher's slide, and a dashboard shows who is online and where.

Spec: `docs/superpowers/specs/2026-12-03-lesson-platform-design.md`. Plans: `docs/superpowers/plans/`.
Where a plan and the spec disagree, the spec wins. `backend/CLAUDE.md` has the backend's commands,
layering and traps.

The backend started as a selective copy of the workshop tool
(`~/Developer/design-thinking-workshop` at `e867822`). That repository is read-only from here.

## Global constraints

- **Python 3.12** (nothing 3.13-only); one uvicorn worker, one replica; never `--workers`.
- **Settings:** every env var is `TLP_`-prefixed, read through `app/config.py`; `.env` is
  gitignored, `backend/.env.example` is the only one committed.
- **Tokens:** 32 random bytes URL-safe base64, stored as SHA-256 hex; in `sessionStorage` as
  `tlp.student.token` and `tlp.teacher.token`, never `localStorage`. Student and teacher
  sessions last 12 h.
- **Class codes:** 6 characters from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`; input upper-cased and
  stripped of anything else (`app/core/codes.py`).
- **Names:** trimmed, inner whitespace collapsed, 1 to 40 characters, unique per class
  case-insensitively.
- **PINs:** 4 digits, generated with `secrets`, stored as plain text (a 4-digit hash protects
  nothing offline, and the PIN sheet must print them); compared with `secrets.compare_digest`.
  Five wrong PINs lock the student for 5 minutes; the teacher can unlock.
- **Ownership:** a teacher sees only their own classes, lessons and runs (the admin too). An id
  that is not the caller's answers 404, never 403.
- **Student routes** take no class, run or student id from the path, query or body: those come
  from the token. Step ids and positions travel in the JSON body.
- **Polling, not WebSockets:** 1 s while visible, 4 s hidden; always HTTP 200 for a poll; every
  poll response carries `server_time`; clients count down from the server offset.
- **Presence:** the student poll is the heartbeat; it writes `last_seen_at` at most once per 5 s;
  online means seen within 30 s.
- **Uploads:** `.pptx` (at most 50 MB), a `.docx` handout, and one `.html` interactive (5 MB). Slide images are PNG 1920 px wide;
  thumbnails 320 px wide.
- **Stuck:** a student is stuck when online, on a step whose module tracks activity, with no
  activity for 5 minutes. On an interactive, only once its page has reported something besides
  time on screen for that student in this run (a page that makes no calls is never stuck).
- **Timer:** one per run, 10 s to 2 h, presets 5, 10, 15 min, "+2", clear; when it ends nothing
  locks (a cue only).
- **Database:** every write through `with db.transaction() as conn:`; nothing slow inside one
  (no subprocess, no file conversion). Every timestamp from `db.now()`. New schema is a new
  numbered file in `app/migrations/`.
- **Front end:** components never hardcode a colour (tokens in `src/styles/tokens.css`); no emoji
  in chrome. iPad landscape (1180 x 820) is the design size.
- **TDD:** failing test first; the backend suite stays green with zero warnings
  (`filterwarnings = ["error"]`); every assertion must be able to fail.
- **Commits:** from the repository root, after every green task, ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Notes (the handout) and interactives

- **Handout:** the teacher highlights answers in a Word file (`.docx`); each highlighted run is a
  blank, split into sections by heading. Two highlighted answers separated only by a space
  ("ROM RAM") read as ONE blank: put punctuation or a word between them. The teacher ties slides
  to sections and edits each blank's answers on the review screen; a new upload carries blanks
  and slides over (four matching stages, shared answer first; a blank with no context carries
  only by a shared answer).
- **Secrecy:** answers are never in `blocks` and never in the run snapshot; they reach a student
  only in the release. `tests/test_secrecy.py` pins it.
- **Revisions:** blank saves and interactive reports never bump `runs.rev` or
  `run_members.rev` (so they cannot wake every poll); release does, and so does one other write:
  a blank's answers or match case changed while a live run of the lesson has released its
  answers (the handout's version and every live run's rev move together).
- **Late writes:** 10 s of grace after release or end. Interactive writes accept an `open` or
  `review` step, refuse `locked`, and only interactive steps take reports.
- **Strict edits:** nothing holding student work is deleted (a step with a kept event or a
  `step_states` row that is work, a blank with saved answers); the foreign keys from work to steps
  and blanks have no `ON DELETE`. Time on screen alone is no one's work: those rows go with a
  removed or retyped step.
- **Interactives:** uploaded `.html`, served at `GET /api/interactives/{sha}` with a CSP that
  sandboxes it (no network, scripts only from three CDNs) and a `window.lesson` runtime injected;
  per-student state is in `step_states`. Details in `backend/CLAUDE.md` and `frontend/CLAUDE.md`.
- **Going live and load:** `docs/deployment.md` (Railway, one replica; the front end's Caddy
  serves `index.html` `no-cache` and `/assets/*` immutable, a missing asset 404). `backend/scripts/seed_demo.py`
  seeds classes of students with a live run; `loadtest_poll.py` polls them; the numbers are in
  `docs/verification/2026-12-plan-2-load.md`.
