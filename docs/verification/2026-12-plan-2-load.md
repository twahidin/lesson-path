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

## Results (ms)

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

## Verdict

Both runs pass: every p95 is under 20 ms and there was not one non-200. No backend change was
needed, so the follow-up that cuts the unchanged student poll from about 7 database connections
to 1 or 2 was not made.

The margin with `--typing` is thin (student 18.8 ms, teacher 18.9 ms against 20): 7200 writes
over 120 s share the one writer lock with the polls' presence writes. Two things to watch: if a
later change adds work to either poll, or the real school machine is slower than an M2, this is
the first budget to fail, and the connection-count cut is then the known fix. The teacher's
p99 without typing (72 ms) is a few slow requests out of 357, not a trend.
