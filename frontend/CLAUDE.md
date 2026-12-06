# frontend/CLAUDE.md

One Vite + React 19 + TypeScript SPA. Read the root `CLAUDE.md` first. Components never
hardcode a colour (`src/styles/tokens.css`); no emoji in chrome. iPad landscape
(1180 x 820) is the design size.

## Commands

From `frontend/`: `npx vitest run`, `npm run typecheck`, `npm run lint`, `npm run build`
(needs `VITE_API_BASE`, the API origin with no trailing slash; dev defaults to
`http://localhost:8000`) and `npm run e2e` (Playwright against a real uvicorn on :8999
started by `e2e/fixtures/backend.ts` from `backend/.venv`, with `TLP_FAKE_CONVERTER=1` and a
temporary database; ports 8999 and 5173 must be free, and it drives Chromium and WebKit through
one whole lesson: `e2e/lesson.spec.ts`, and one with a Word handout and an interactive:
`e2e/notes-and-interactive.spec.ts`, whose fixtures are `handout.docx`, built by
`backend/scripts/make_e2e_handout.py`, and `interactive.html`, which loads nothing from a CDN).
Both specs share one backend: pick your own class by name. The production image serves the
build with Caddy (`Caddyfile`): `index.html` and the fallback `no-cache`, `/assets/*`
`immutable` for a year, a missing asset 404 (`docs/deployment.md`, "Local image checks").

## Rules

- **Two `sessionStorage` tokens**, never `localStorage`: `tlp.student.token` and
  `tlp.teacher.token` (`src/lib/auth.ts`), plus `tlp.student.me`. A 401 on a scope clears that
  scope's token and fires `tlp:unauthorized` with `{scope}`; each `RequireAuth` reacts only to
  its own scope. The one `localStorage` key is `tlp.theme`.
- **Three namespaces in `src/lib/api.ts`:** `api.signin` (public, no bearer, may carry a
  student id), `api.student` (takes no class, run or student id: they come from the token;
  `api.test.ts` calls every function with stub arguments and fails on `class_id`, `run_id` or
  `student_id` in a path, query or body) and `api.teacher` (ids in the URL path).
- **Routes:** `/` sign-in, `/learn` student (`RequireAuth scope="student"`), `/teacher/*` the
  console, a lazy chunk so students never download it. Routes are objects under `createBrowserRouter`
  (`src/App.tsx`; the console's are `teacherRoutes` in `features/teacher/index.tsx`), so pages may
  use `useBlocker`; page tests mount through `renderRoute` (`src/test/router.tsx`).
- **Product name** is `PRODUCT_NAME` in `src/lib/product.ts` (also in `backend/app/config.py`).
- **Tests:** MSW with `onUnhandledRequest: "error"` (`src/test/msw.ts`; `recordAll()` answers
  any `/api/*` and records it). Every assertion must be able to fail.

## Step types: the module registry

`src/modules/registry.tsx` maps each step type to its UI: `StudentView`, `SettingsEditor`,
`ProjectorView`, `defaultSettings`, the dashboard's `summaryText` and, optionally, its own
dashboard `Cell` and `DetailPanel` (a "Details" button in the column header; `src/modules/types.ts`). Pages never switch on a type name: they look it up in
`MODULES` and guard with `isStepType`, so a step type the device does not know shows a message
instead of crashing. It mirrors `backend/app/modules` (`registry.test.ts` checks the two lists
agree). The registry is in the students' download, so a teacher-only editor of any size is
`lazy()` there (the interactive's is) and rendered inside a `Suspense` (`StepsEditor`).

**Interactives** (`modules/interactive/`): the page runs in `components/InteractiveFrame.tsx`
(sandbox exactly `allow-scripts allow-forms allow-modals`, never `allow-same-origin`). `bridge.ts`
checks every message again and answers every `save` and `load` (the page's runtime has no reply
timeout), even after a re-attach; `reporter.ts` sends reports about once a second, with time on
screen every 30 s. **A frame starts at most one save a second** (`saves.ts`: one in flight,
coalesced to the latest state, every call answered; a waiting save goes at once when the step
stops being live, the frame goes away, or the page is hidden or closed, without `keepalive`),
and a `load` waits until the saves the page already
made are answered, so it never reads the server before them. A frame is `live`, `review` or
`preview` (`FrameMode`).

## Handout (notes)

`features/handout/`: `useHandout` holds the student's blanks once for the lesson (the slides
view and the Notes panel share it through `HandoutContext`): drafts survive a reload, saves are
queued, and the status reads Saved, Saving or Not saved yet. A student's handout is read-only after
release or once the grace is over, and shows "Answer: ..." for a wrong blank. With a handout, a
slides step shows the notes and hides the slide behind "Show slide"; any other step has a Notes
button. The teacher's review screen is `features/teacher/HandoutReview.tsx`. Two highlighted
answers separated only by a space read as ONE blank (put punctuation or a word between them).
Blank saves and interactive reports never change the run's revision; release does, and so does
the teacher fixing a blank's key after release (the handout's version moves, so it is fetched
again with the new results).

## Polls

There is no WebSocket. Two hooks poll with one chained `setTimeout` each (1 s while the tab is
visible, 4 s hidden, an 8 s abort per request, "offline" after two failures, an immediate poll
when the tab returns):

- `useStudentPoll` (`lib/studentPoll.ts`) calls `api.student.state({run_rev, me_rev})` and
  holds `run`, `me`, the server clock offset and `ended`. `apply()` folds in a write's answer
  at once.
- `useRunPoll` (`lib/runPoll.ts`) calls `api.teacher.runs.live(rid, rev)` for the console and the
  presenter; its `apply()` takes a write's `{run}`.

Both accept a snapshot only when its `rev` is at or above the one held, so a slow poll that
was in flight during a write cannot roll the screen back. **When the run changes** (a new
`run_id`, or none) the student poll drops everything it holds and goes back to -1: a new run
starts at rev 0, and a device holding the old revs would be told "unchanged" and never get the
new snapshot. The teacher poll resets the same way when its `runId` changes.

## Writes

`api.ts` gives any request without a signal of its own (every write, but not a poll and not a
file upload) an 8 s timeout. A failed write shows the server's own reason when it answered
(`failureMessage`), else "Couldn't reach the server. Try again."; `useRunMove` and the console
release their in-flight guard when it settles, so Next never stays dead.

## Student view

`Lesson` (`features/student/StudentApp.tsx`) clears a "look back" and any error whenever the
class's view changes under the student: a stretch opens, closes or changes bounds, or, while
following, the teacher's step changes. A slide change within the same step does not.
