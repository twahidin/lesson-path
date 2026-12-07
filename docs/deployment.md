# Deployment

How Lesson Path runs on Railway: two services from one GitHub repository, one volume.

**Every push to `main` deploys.** Both services build from the `main` branch, so what is live is
what `origin/main` holds. `git log origin/main..main` shows what a push would add.

**Download a backup before pushing a migration.** Sign in as the admin, open Teachers, press
"Download a backup" (`GET /api/teacher/backup`, admin only). The file is
`tlp-YYYYMMDD-HHMM.sqlite` (UTC), a consistent copy taken with SQLite's online backup while the
app runs. Check it with `sqlite3 <file> "PRAGMA integrity_check"` (answers `ok`).

## Where it is

First deployed 2026-12-07 at 09:53 UTC.

- **Repository:** `twahidin/lesson-path` (public; Railway's GitHub app could not see it while it
  was private), branch `main`.
- **Railway:** workspace "Joe Tay's Projects", project `lesson-path`, environment `production`,
  region `asia-southeast1-eqsg3a` (Singapore) for both services and the volume.
- **Backend:** `https://backend-production-565ba226.up.railway.app` (target port 8000), volume
  `backend-volume` (50 GB) at `/data`, health check `/api/health`.
- **Frontend:** `https://frontend-production-1a95713d.up.railway.app` (target port 8080).
- **First commit live:** `7016024`.
- **Checks at 09:54 UTC:**
  - `/api/health` answered `{"ok": true, "schema": 8, "converter": "libreoffice"}`;
  - the CORS preflight from the front end's origin answered 200 with that origin, and one from
    another origin answered 400;
  - `/` answered `Cache-Control: no-cache`, a `/assets/` file `immutable`, and a missing asset
    404;
  - the built bundle points at the backend's origin, and a teacher route without a token
    answers 401;
  - the log shows `admin account 'admin' created`.
- **Not yet checked:** the teacher's own sign-in, converting a real deck on Railway (time not
  recorded yet), and a student sign-in on a school device on school Wi-Fi.

## Shape

- **Two services**, `backend` and `frontend`, in one Railway project in the **Singapore**
  region (spec section 3). Each carries a `RAILWAY_DOCKERFILE_PATH` variable
  (`backend/Dockerfile`, `frontend/Dockerfile`) and has **no root directory**: the Dockerfiles are
  built from the repository root, so every `COPY` path starts there.
- **Backend:** one replica, one uvicorn worker. Never add `--workers` and never scale past one
  replica: job tables and caches live in the process. The Dockerfile `CMD` listens on `$PORT`
  (8000 when unset). Leave the start command alone.
- **Frontend:** Caddy serving the Vite build, with the single-page-app fallback
  (`frontend/Caddyfile`, listening on `{$PORT:8080}`). `index.html` and the fallback answer
  `Cache-Control: no-cache` (a browser checks it on every load, so a deploy is seen at once);
  `/assets/*` (content-hashed names) answer `public, max-age=31536000, immutable`; a missing
  `/assets/*` file is a 404, never `index.html`.
- **Volume `backend-volume`** mounted at `/data` on the backend. The image sets
  `TLP_DATABASE_PATH=/data/tlp.sqlite` and `TLP_FILES_DIR=/data/files`. Without the volume every
  redeploy starts empty. Mount path and CLI: `railway volume add --mount-path /data`, with the
  backend service linked (confirmed in Railway's volume docs); check `railway volume list` says
  `backend`.
- **Health check path `/api/health`** (backend service, Settings, Deploy, Healthcheck Path).
  Railway counts a deploy healthy once it launches unless a path is set, so set it, or a boot
  failure looks like a live service (confirmed in Railway's deploy docs). It answers
  `{"ok": true, "schema": 8, "converter": "libreoffice"}` (8 is the highest migration,
  `backend/app/migrations/0008_work_indexes.sql`; a later push raises it) and opens the database,
  so a pass also means the volume is mounted.
- **Ports:** both images listen on `PORT`: the backend's `CMD` runs uvicorn on `${PORT:-8000}`,
  the front end's Caddy on `{$PORT:8080}`. Railway injects `PORT` and, for a domain generated
  after a deploy, detects the port the app listens on; the domains here are generated before the
  first build, so set `PORT` yourself (`8000` on `backend`, `8080` on `frontend`) and give each
  public domain that same target port (Railway's monorepo guide offers exactly this instead of
  detection). A domain whose target port differs from
  the listening port answers "Application failed to respond".

## Variables

Backend (all `TLP_`-prefixed, read in `backend/app/config.py`; `backend/.env.example` lists them):

| Variable | Value | Notes |
| --- | --- | --- |
| `RAILWAY_DOCKERFILE_PATH` | `backend/Dockerfile` | Railway's own variable. |
| `PORT` | `8000` | The domain's target port must be the same number. |
| `TLP_ADMIN_USERNAME` | the admin's sign-in name | Seeded at every start. |
| `TLP_ADMIN_PASSWORD` | **the teacher sets this in the dashboard** | Never commit or paste it in chat. Empty means no admin is seeded. |
| `TLP_ALLOWED_ORIGINS` | the front end's origin | No trailing slash, no path: the browser's `Origin` has neither. Comma-separated for more than one. |

Everything else keeps its default: the database and files paths and the LibreOffice path come from
the image, the conversion limits and `TLP_MAX_BODY_MB` from `config.py`. Never set
`TLP_FAKE_CONVERTER` in production.

Frontend:

| Variable | Value | Notes |
| --- | --- | --- |
| `RAILWAY_DOCKERFILE_PATH` | `frontend/Dockerfile` | |
| `PORT` | `8080` | The domain's target port must be the same number. |
| `VITE_API_BASE` | the backend's public origin, no trailing slash | **Set before the first build.** Railway passes service variables to the Dockerfile as build arguments; Vite inlines it and `vite.config.ts` refuses a production build without it. Changing it needs a rebuild. |

Because the front-end origin is needed for `TLP_ALLOWED_ORIGINS` and the backend origin for
`VITE_API_BASE`, generate both domains first, then set the variables.

## First deploy, in order

A service created from the repository builds at once, before `RAILWAY_DOCKERFILE_PATH`,
`VITE_API_BASE` or the volume exist, and that first build fails (no Dockerfile at the root; a
front end without its API origin). So create both services **empty**, configure them, and connect
the repository last: connecting is what starts the first build.

1. Create the project in Singapore. Create two **empty** services (New, Empty Service; or
   `railway add --service backend` and `railway add --service frontend`), named `backend` and
   `frontend`. Do not connect the repository yet.
2. On each: set `RAILWAY_DOCKERFILE_PATH` and `PORT` (tables above); leave the root directory
   empty.
3. Backend: add the volume at `/data`, set the health check path `/api/health`.
4. Generate both public domains, each with its target port: `8000` for `backend`, `8080` for
   `frontend` (Settings, Networking, Generate Domain; or `railway domain --service backend --port
   8000`). Whether Railway generates a domain for a service with no deployment yet: check against
   Railway's docs at deploy time. If it will not, connect the backend first (it builds without
   an origin), generate its domain once it is up, set `VITE_API_BASE`, then connect the front
   end, generate its domain and set `TLP_ALLOWED_ORIGINS` on the backend (which redeploys it).
5. Set the backend variables (`TLP_ADMIN_USERNAME`; the teacher sets `TLP_ADMIN_PASSWORD`;
   `TLP_ALLOWED_ORIGINS` = the front end's origin) and the front end's `VITE_API_BASE` = the
   backend's origin. `VITE_API_BASE` must be set before the front end's first build: Vite inlines
   it, and the build fails without it.
6. Connect the repository to each service last (Settings, Source, Connect Repo; branch `main`).
   Each builds and deploys with everything above in place.
7. Check: `/api/health` answers as above; a CORS preflight from the front end's origin passes
   (`curl -i -X OPTIONS <backend>/api/teacher/login -H "Origin: <frontend>" -H
   "Access-Control-Request-Method: POST"`); the front end's `/` answers `Cache-Control: no-cache`
   and a `/assets/` file `immutable`; a real deck converts (record the time); a student signs in
   on a school device on school Wi-Fi.

## Updating

A push to `main` rebuilds both services. A migration runs by itself at start-up (`schema` in
`/api/health` shows the highest applied). Take the backup first. A restart drops requests for
under a minute, and a deploy must not happen during a lesson.

## Rolling back

- **Code only (no migration in the push):** Railway dashboard, the service, Deployments, pick the
  previous good deployment, Redeploy. Or revert on `main` and push.
- **A push that added a migration:** older code does not know the new schema. If the migration
  only added a column or table, older code ignores it and a code rollback is enough. Otherwise
  roll the code back and restore the backup taken before the push: stop writes, replace
  `/data/tlp.sqlite` on the volume with the backup (`railway ssh` or `railway volume` tooling;
  delete any `tlp.sqlite-wal` and `tlp.sqlite-shm` beside it), then redeploy. Everything
  written since the backup is lost.

## Local image checks

```
docker build -f frontend/Dockerfile --build-arg VITE_API_BASE=http://localhost:8000 -t tlp-web .
docker run --rm -e PORT=8080 -p 8080:8080 tlp-web
curl -sI localhost:8080/teacher/lessons     # 200 text/html, Cache-Control: no-cache
curl -sI localhost:8080/assets/missing.js   # 404
docker build -f backend/Dockerfile -t tlp-backend .
```

## Sources

Volume mount path and the healthcheck setting were checked against Railway's docs
(docs.railway.com/volumes, /deployments/healthchecks); the empty service with its source connected
later (/services, "Service source"), `RAILWAY_DOCKERFILE_PATH` (/builds/dockerfiles), service
variables reaching the Dockerfile only through `ARG` (/builds/dockerfiles, "Using variables at
build time"), the injected `PORT` and a `PORT` of your own with the domain pointed at it
(/deployments/monorepo, /networking/domains/working-with-domains) were checked there too. The service layout, `RAILWAY_DOCKERFILE_PATH`
with no root directory, build-argument handling, one replica and the rollback outline follow the
workshop's deployment notes, which ran this same shape on Railway.
