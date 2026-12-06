# Plan 2 poll load test

Budget: server-time p95 under 20 ms for each poll (`X-Process-Time`), no non-200.

## Setup

- Machine: Apple M2, 8 cores, 16 GB RAM, macOS 26.4.1. Docker Desktop (engine 29.8.2) with 8 CPUs
  and 7.8 GiB for its VM. The load script ran on the same machine as the container, so wall times
  include the Docker port forward and the script's own CPU use.
- Server: the production image (`docker build -f backend/Dockerfile -t tlp .`), one uvicorn
  worker, `TLP_FAKE_CONVERTER=1`, serving `backend/loadtest-data` (gitignored) as `/data`.
- Seed (`backend/scripts/seed_demo.py --classes 3 --students 40`): one teacher, three classes of
  40 students, one lesson of three steps (slides 1-5, an interactive, slides 6-10) over a
  10-slide fake-converted deck, with the six-blank sample handout, and one live run per class.
  120 students, 3 live runs.
- Load (`backend/scripts/loadtest_poll.py --seconds 120`, then with `--typing`): every student
  polls `GET /api/student/state` once a second with the revisions it holds (offsets spread over
  the second); the teacher polls `GET /api/teacher/runs/{id}/live?rev=` once a second per run
  (3 pollers). With `--typing` each student also saves one handout answer every 2 s. The first
  poll of each device (full snapshots) is not counted. The password and PINs are never printed.

## Results before the connection change (ms)

Run 1, 120 s, no typing:

| Poll | Requests | non-200 | Server p50 / p95 / p99 | Wall p50 / p95 / p99 |
|---|---|---|---|---|
| student state | 14280 | 0 | 4.5 / 10.3 / 19.1 | 6.5 / 12.9 / 22.5 |
| teacher live | 357 | 0 | 4.6 / 13.4 / 72.2 | 6.9 / 16.1 / 74.0 |

Run 2, 120 s, `--typing`:

| Poll | Requests | non-200 | Server p50 / p95 / p99 | Wall p50 / p95 / p99 |
|---|---|---|---|---|
| student state | 14280 | 0 | 4.9 / 18.8 / 32.8 | 7.1 / 21.5 / 37.5 |
| teacher live | 357 | 0 | 6.1 / 18.9 / 44.4 | 9.4 / 21.8 / 46.9 |
| handout save (not budgeted) | 7200 | 0 | 7.3 / 18.6 / 36.4 | 10.5 / 21.8 / 44.3 |

## Verdict (before)

Both runs passed, but the margin with `--typing` was thin (student 18.8 ms, teacher 18.9 ms
against 20). Railway runs on shared vCPU and will be slower than this M2, so the cut below was
made anyway.

## The change: one connection per poll

An unchanged student poll opened 7 database connections (token, student, class name, live run,
heartbeat read, run snapshot, own snapshot) and the teacher's live poll 4. Each poll now reads
everything on one request-scoped connection (`api/deps.ReadConn`, opened on first use, closed
when the request ends; each service read takes an optional `conn`). A due heartbeat adds the
write's own connection. Tests count `db.connect` calls: the unchanged student poll, the same with
a heartbeat due, and the teacher's live poll each at most 2 (they were 7, 8 and 4). The
revision-keyed snapshot cache is untouched: a hit still returns the cached object.

## Results after (ms), fresh seed, rebuilt image

Run 1, 120 s, no typing:

| Poll | Requests | non-200 | Server p50 / p95 / p99 | Wall p50 / p95 / p99 |
|---|---|---|---|---|
| student state | 14280 | 0 | 3.2 / 7.4 / 14.4 | 5.5 / 11.1 / 19.2 |
| teacher live | 357 | 0 | 6.8 / 11.7 / 21.4 | 9.9 / 16.5 / 28.7 |

Run 2, 120 s, `--typing`:

| Poll | Requests | non-200 | Server p50 / p95 / p99 | Wall p50 / p95 / p99 |
|---|---|---|---|---|
| student state | 14280 | 0 | 2.9 / 6.9 / 12.1 | 5.1 / 10.6 / 16.7 |
| teacher live | 357 | 0 | 7.7 / 13.9 / 23.6 | 10.8 / 17.9 / 45.1 |
| handout save (not budgeted) | 7200 | 0 | 4.8 / 9.8 / 22.8 | 6.9 / 13.1 / 29.1 |

Student p95 with typing fell from 18.8 to 6.9 ms. The teacher's live poll (3 pollers, 357
requests) is noisy run to run; its p95 is 11.7 and 13.9 ms, against 13.4 and 18.9 before. The
teacher's p50 is not lower than before: its cost is building the dashboard for 40 students, not
connections.
