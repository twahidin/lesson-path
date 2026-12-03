# frontend/CLAUDE.md

One Vite + React 19 + TypeScript SPA. Read the root `CLAUDE.md` first. Components never
hardcode a colour (`src/styles/tokens.css`); no emoji in chrome. iPad landscape
(1180 x 820) is the design size.

## Commands

From `frontend/`: `npx vitest run`, `npm run typecheck`, `npm run lint`, `npm run build`
(needs `VITE_API_BASE`, the API origin with no trailing slash; dev defaults to
`http://localhost:8000`) and `npm run e2e` (Playwright against a real uvicorn on :8999
started by `e2e/fixtures/backend.ts` from `backend/.venv`).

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
  console, a lazy chunk so students never download it.
- **Product name** is `PRODUCT_NAME` in `src/lib/product.ts` (also in `backend/app/config.py`).
- **Tests:** MSW with `onUnhandledRequest: "error"` (`src/test/msw.ts`; `recordAll()` answers
  any `/api/*` and records it). Every assertion must be able to fail.
