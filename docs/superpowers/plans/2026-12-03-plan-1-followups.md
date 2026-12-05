# Plan 1 follow-ups

Plan 1 (foundation and slides) is complete on branch `plan-1`. Each of its 15 tasks was reviewed, a
whole-branch review found three issues that could affect a live class, and one fix wave closed them.
At `85d6afd`:

- backend: 325 passed, 1 skipped (the real-LibreOffice test, skipped on a machine without it)
- in the container test stage: 326 passed, 0 skipped
- front end: vitest 189 passed
- typecheck, lint and build: clean
- e2e: 4 passed (Chromium and WebKit)

This file is what was left for later, so plan 2 starts from it.

## Before the first deploy (plan 2's deployment work)

- **Volume:** mount a Railway volume at `/data`. The image sets `TLP_DATABASE_PATH=/data/tlp.sqlite` and
  `TLP_FILES_DIR=/data/files`. Without the volume, every redeploy loses classes, lessons and slides.
- **Port:** the image's CMD hard-codes port 8000. Use Railway's `$PORT` or set the service port to match.
- **Origins:** set `TLP_ALLOWED_ORIGINS` to the front end's origin.
- **Front-end hosting:** host the front end with a single-page-app fallback, so `/learn` and `/teacher/*` reload correctly.
- **LibreOffice timeouts:** on timeout, kill the soffice process group (start it with `start_new_session=True`). A wrapper's
  `soffice.bin` child can outlive the timeout.
- **Upload size:** cap the request body at the proxy or server. Today the 50 MB check runs only after the body has
  been spooled.
- **File types:** add a MIME allowlist to `files.put` and the file route before any HTML (interactives) is stored.
- **Backups:** copy the SQLite file and the files directory.

## Before the first class

- **Real decks:** put one or two real decks and their highlighted Word teacher's copies in `samples/`. Convert the decks in
  the container, then record conversion time and slide byte sizes. `docs/verification/2026-12-plan-1-samples.md` says the folder was empty for plan 1.
- **Preloading:** preload the current step's slide images when a snapshot arrives. Today every device fetches a
  1920 px PNG at the moment the teacher presses Next.
- **PIN sheet:** print one real PIN sheet and check the margins and that a class of 40 fits on two pages.
- **School devices:** test the CDNs that interactives will load from on a student device on school Wi-Fi (spec §3).

## Plan 2 must

- **Server-side access checks:** before storing any student answer or interactive state, check step access on the server. Today the
  locks are enforced on the client only. `runs.access` exists but nothing on the server calls it, and
  `/api/student/opened` accepts any step of the lesson.
- **The stretch's "done" marker:** a saved stretch position of `last + 1` ("done") can land on a real step
  of a later stretch, so a student skips a step. Store the stretch bounds with the position, or ignore
  a position saved under different bounds.
- **Unsaved-steps guard:** warn before in-app navigation with unsaved step edits (react-router `useBlocker`). This needs
  `main.tsx` moved to `createBrowserRouter` and the test harnesses moved to `createMemoryRouter`.
  "Start with a class" is already disabled while edits are unsaved, and reloading or closing the tab already warns.
- **Presenter window:** the click that focuses the projector window also advances the class. There is also no
  full-screen key; spec §6.3 asks for one.
- **Poll cost:** measure the poll under load (`loadtest_poll.py`, as in the workshop). An unchanged student poll
  opens 7 database connections. That is accepted for plan 1's scale (a few classes of 40), but unmeasured.
- **Ended runs:** an ended run's snapshot can go stale if its lesson is edited afterwards. Revisit this once
  ended runs show anything more than "This lesson has ended".

## Smaller items, deferred

Back end:
- `add_many` has no guard against a duplicate within one list. There is no size cap on roster text or `student_ref`.
- The roster delimiter is decided from the whole text, so one stray tab switches it to tab mode.
- `test_db.py` pins the schema number. Count the migration files instead, as `test_health` does.
- There are two near-identical `_clean_name` helpers, in `students.py` and `classes.py`.
- A job row can stay stuck if `executor.submit` raises or `_settle` fails. `Busy` is guaranteed only in code;
  there is no partial unique index for it.
- `files.put`:
  - rewrites files that already exist
  - doesn't fsync the directory
  - never sweeps `.tmp-*` files
  - creates files with mode 0600
- A step type that is no longer registered makes `GET` lesson answer 500. Return a problem instead.
- `replace_steps` checks ownership outside its transaction. A `ValueError` anywhere maps to 422, and a
  `LookupError` mid-action to 500.
- `lessons.rename` while a run is live doesn't bump the rev, so the snapshot title is stale. There is no rename UI yet.
- `/live` reads the run and the dashboard on separate connections.
- The Dockerfile copies the app before installing dependencies, so the dependency layer isn't cached.
  `constraints.txt` carries a few strays. `httpx2` has no version bound in the dev extra.

Front end:
- Sign-in PIN pad: when a button is disabled, focus drops. No physical-keyboard entry.
- `print.css` uses `#fff` and `#000` on purpose. Comment them.
- `NaN` route ids get a generic error. A write's 404 shows "Try again" instead of a "deleted" state.
- Lesson editor:
  - edits made during an in-flight save are dropped
  - a non-step 422 shows a generic message
  - the settings reader drops unknown keys and accepts negative numbers
- Move-step buttons fail "label in name": the visible "Move up" isn't in "Move step N up".
- Student app:
  - a `/move` response that lands after a run change could apply an old run's `me`
  - several tests use real-timer sleeps
- Console:
  - "Slide 1 of T" when `current_slide` is outside the step's range
  - the presenter has no loading, 404 or offline state
  - `busy` covers the whole page
- `AccountsPage` reports a failure when a write succeeds but the reload after it fails.
  `ClassPage` and `ClassesPage` already handle this.

Tests to strengthen:
- the PIN lock exactly at 5:00
- concurrent wrong PINs
- the start refusal order
- the snapshot cache-hit path
- the extras on an ended run
- back from step 0
- the student route guard: it checks path parameters only, not query or body names
- the poll interval, abort and rollback paths at hook level
