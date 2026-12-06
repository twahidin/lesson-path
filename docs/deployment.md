# Deployment

How Lesson Path runs on Railway: two services from one GitHub repository, one volume.

**Every push to `main` deploys.** Both services build from the `main` branch, so what is live is
what `origin/main` holds. `git log origin/main..main` shows what a push would add.

**Download a backup before pushing a migration.** Sign in as the admin, open Teachers, press
"Download a backup" (`GET /api/teacher/backup`, admin only). The file is
`tlp-YYYYMMDD-HHMM.sqlite` (UTC), a consistent copy taken with SQLite's online backup while the
app runs. Check it with `sqlite3 <file> "PRAGMA integrity_check"` (answers `ok`).

## Where it is

Not deployed yet. The first deploy fills this in: the Railway workspace and project, the two
public origins, the commit that is live, and the checks below with their times.

## Shape

- **Two services**, `backend` and `frontend`, in one Railway project in the **Singapore**
  region (spec section 3). Each carries a `RAILWAY_DOCKERFILE_PATH` variable
  (`backend/Dockerfile`, `frontend/Dockerfile`) and has **no root directory**: the Dockerfiles are
  built from the repository root, so every `COPY` path starts there.
- **Backend:** one replica, one uvicorn worker. Never add `--workers` and never scale past one
  replica: job tables and caches live in the process. The Dockerfile `CMD` listens on `$PORT`
  (8000 when unset). Leave the start command alone.
- **Frontend:** Caddy serving the Vite build, with the single-page-app fallback
  (`frontend/Caddyfile`, `{$PORT:8080}`).
- **Volume `backend-volume`** mounted at `/data` on the backend. The image sets
  `TLP_DATABASE_PATH=/data/tlp.sqlite` and `TLP_FILES_DIR=/data/files`. Without the volume every
  redeploy starts empty. Mount path and CLI: `railway volume add --mount-path /data`, with the
  backend service linked (confirmed in Railway's volume docs); check `railway volume list` says
  `backend`.
- **Health check path `/api/health`** (backend service, Settings, Deploy, Healthcheck Path).
  Railway counts a deploy healthy once it launches unless a path is set, so set it, or a boot
  failure looks like a live service (confirmed in Railway's deploy docs). It answers
  `{"ok": true, "schema": 4, "converter": "libreoffice"}` and opens the database, so a pass also
  means the volume is mounted.
- **Port:** Railway injects `PORT` and both images read it (check against Railway's docs at deploy
  time: the public domain's target port must match, `railway domain --service backend --port 8000`
  in the workshop's deploy).

## Variables

Backend (all `TLP_`-prefixed, read in `backend/app/config.py`; `backend/.env.example` lists them):

| Variable | Value | Notes |
| --- | --- | --- |
| `RAILWAY_DOCKERFILE_PATH` | `backend/Dockerfile` | Railway's own variable. |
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
| `VITE_API_BASE` | the backend's public origin, no trailing slash | **Set before the first build.** Railway passes service variables to the Dockerfile as build arguments; Vite inlines it and `vite.config.ts` refuses a production build without it. Changing it needs a rebuild. |

Because the front-end origin is needed for `TLP_ALLOWED_ORIGINS` and the backend origin for
`VITE_API_BASE`, generate both domains first, then set the variables.

## First deploy, in order

1. Create the project in Singapore; create `backend` and `frontend` from the GitHub repository,
   branch `main`.
2. Set `RAILWAY_DOCKERFILE_PATH` on each; no root directory.
3. Backend: add the volume at `/data`, set the health check path, generate the domain.
4. Frontend: generate the domain.
5. Set the backend variables (the teacher sets the password) and `VITE_API_BASE`, then deploy.
6. Check: `/api/health` answers as above; a CORS preflight from the front end's origin passes
   (`curl -i -X OPTIONS <backend>/api/teacher/login -H "Origin: <frontend>" -H
   "Access-Control-Request-Method: POST"`); a real deck converts (record the time); a student
   signs in on a school device on school Wi-Fi.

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
docker run --rm -e PORT=8080 -p 8080:8080 tlp-web   # /teacher/lessons answers index.html
docker build -f backend/Dockerfile -t tlp-backend .
```

## Sources

Volume mount path and the healthcheck setting were checked against Railway's docs
(docs.railway.com/volumes, /deployments/healthchecks). The service layout, `RAILWAY_DOCKERFILE_PATH`
with no root directory, build-argument handling, one replica and the rollback outline follow the
workshop's deployment notes, which ran this same shape on Railway.
