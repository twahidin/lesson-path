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
- **Uploads:** `.pptx` only in plan 1, at most 50 MB. Slide images are PNG 1920 px wide;
  thumbnails 320 px wide.
- **Stuck:** a student is stuck when online, on a step whose module tracks activity, with no
  activity for 5 minutes.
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
