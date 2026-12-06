"""Load test for the two polls: every student of every live class polls `GET /api/student/state`
once a second with the revisions it holds, and the teacher's console polls
`GET /api/teacher/runs/{id}/live` once a second per run.

    TLP_SEED_PASSWORD=... .venv/bin/python scripts/loadtest_poll.py --seconds 120 [--typing]

Seed first with `scripts/seed_demo.py` (same `TLP_SEED_PASSWORD`; the teacher is `loadtest`). It
signs in as the teacher, reads each class's names and PINs from the teacher's API, signs every
student in, then polls. The password and the PINs are never printed. With `--typing` each
student also saves one handout answer every 2 s (`POST /api/student/handout/answers`).

Reports p50, p95 and p99 of server time (the `X-Process-Time` header) and of wall time for each
poll. Exit code 1 on any non-200, or when either poll's server-time p95 is 20 ms or more.
Needs `httpx` (the dev extra); adds nothing to the runtime dependencies.
"""

import argparse
import asyncio
import os
import sys
import time

import httpx

P95_BUDGET_MS = 20.0
SIGNIN_CONCURRENCY = 4  # sign-in verifies nothing slow, but the burst is not what is measured
TYPING_INTERVAL_S = 2.0


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile; 0.0 for no data."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * p // 100))  # ceil(n * p / 100)
    return ordered[int(rank) - 1]


class Series:
    """What one kind of request measured."""

    def __init__(self) -> None:
        self.server_ms: list[float] = []
        self.wall_ms: list[float] = []
        self.statuses: list[int] = []
        self.errors: dict[str, int] = {}

    def record(self, r: httpx.Response, t0: float) -> None:
        self.wall_ms.append((time.perf_counter() - t0) * 1000)
        self.statuses.append(r.status_code)
        if r.status_code == 200 and "x-process-time" in r.headers:
            self.server_ms.append(float(r.headers["x-process-time"]))

    def failed(self, e: Exception) -> None:
        self.statuses.append(0)
        self.errors[type(e).__name__] = self.errors.get(type(e).__name__, 0) + 1

    @property
    def bad(self) -> int:
        return sum(1 for s in self.statuses if s != 200)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def student_loop(base: str, token: str, begin: float, seconds: float, interval: float,
                       out: Series) -> None:
    """One simulated device. Its first poll (full snapshots) is not measured; every later poll
    sends the revisions it holds."""
    run_rev = me_rev = -1
    tick = 0
    async with httpx.AsyncClient(base_url=base, timeout=30.0, headers=auth(token)) as http:
        while True:
            due = begin + tick * interval
            if due - begin >= seconds:
                return
            await asyncio.sleep(max(0.0, due - time.perf_counter()))
            tick += 1
            t0 = time.perf_counter()
            try:
                r = await http.get("/api/student/state",
                                   params={"run_rev": run_rev, "me_rev": me_rev})
            except httpx.HTTPError as e:
                out.failed(e)
                continue
            if tick == 1:
                if r.status_code != 200:
                    out.statuses.append(r.status_code)
            else:
                out.record(r, t0)
            if r.status_code == 200:
                body = r.json()
                if "run" in body:
                    run_rev = body["run"]["rev"]
                if "me" in body:
                    me_rev = body["me"]["rev"]


async def typing_loop(base: str, token: str, begin: float, seconds: float, out: Series) -> None:
    """Save one handout answer every `TYPING_INTERVAL_S`, a new value each time."""
    async with httpx.AsyncClient(base_url=base, timeout=30.0, headers=auth(token)) as http:
        h = await http.get("/api/student/handout")
        h.raise_for_status()
        blanks = [b["id"] for b in h.json()["blanks"]]
        client = "loadtest-" + token[:12].replace("=", "-")
        seq = 0
        while True:
            due = begin + seq * TYPING_INTERVAL_S
            if due - begin >= seconds:
                return
            await asyncio.sleep(max(0.0, due - time.perf_counter()))
            seq += 1
            body = {"client": client, "answers": [
                {"blank_id": blanks[seq % len(blanks)], "value": f"answer {seq}", "seq": seq}]}
            t0 = time.perf_counter()
            try:
                r = await http.post("/api/student/handout/answers", json=body)
            except httpx.HTTPError as e:
                out.failed(e)
                continue
            out.record(r, t0)


async def teacher_loop(base: str, token: str, run_id: int, begin: float, seconds: float,
                       interval: float, out: Series) -> None:
    rev = -1
    tick = 0
    async with httpx.AsyncClient(base_url=base, timeout=30.0, headers=auth(token)) as http:
        while True:
            due = begin + tick * interval
            if due - begin >= seconds:
                return
            await asyncio.sleep(max(0.0, due - time.perf_counter()))
            tick += 1
            t0 = time.perf_counter()
            try:
                r = await http.get(f"/api/teacher/runs/{run_id}/live", params={"rev": rev})
            except httpx.HTTPError as e:
                out.failed(e)
                continue
            if tick == 1:
                if r.status_code != 200:
                    out.statuses.append(r.status_code)
            else:
                out.record(r, t0)
            if r.status_code == 200 and "run" in r.json():
                rev = r.json()["run"]["rev"]


async def sign_in_all(http: httpx.AsyncClient, teacher: str) -> tuple[list[str], list[int]]:
    """The student tokens of every class that has a live run, and those runs' ids."""
    th = auth(teacher)
    live = (await http.get("/api/teacher/runs", params={"live": 1}, headers=th)).json()
    run_ids = [r["id"] for r in live]
    gate = asyncio.Semaphore(SIGNIN_CONCURRENCY)
    tokens: list[str] = []

    async def one(code: str, sid: int, pin: str) -> None:
        async with gate:
            r = await http.post("/api/signin", json={"code": code, "student_id": sid, "pin": pin})
        r.raise_for_status()
        tokens.append(r.json()["token"])

    jobs = []
    for run in live:
        cls = (await http.get(f"/api/teacher/classes/{run['class_id']}", headers=th)).json()
        jobs += [one(cls["code"], s["id"], s["pin"]) for s in cls["students"]]
    await asyncio.gather(*jobs)
    return tokens, run_ids


def report(name: str, s: Series) -> tuple[bool, float]:
    print(f"{name}: requests {len(s.statuses)}  non-200 {s.bad}  timed {len(s.server_ms)}")
    if s.errors:
        print(f"  transport errors: {s.errors}")
    print("            server ms   wall ms")
    for q in (50, 95, 99):
        print(f"  p{q:<2}     {percentile(s.server_ms, q):9.1f}   {percentile(s.wall_ms, q):7.1f}")
    return s.bad == 0 and bool(s.server_ms), percentile(s.server_ms, 95)


async def run(base: str, username: str, password: str, seconds: float, interval: float,
              typing: bool, budget_ms: float) -> int:
    limits = httpx.Limits(max_connections=20)
    async with httpx.AsyncClient(base_url=base, timeout=30.0, limits=limits) as http:
        r = await http.post("/api/teacher/login", json={"username": username, "password": password})
        r.raise_for_status()
        teacher = r.json()["token"]
        tokens, run_ids = await sign_in_all(http, teacher)
    print(f"signed in {len(tokens)} students across {len(run_ids)} live run(s); polling for "
          f"{seconds:g} s{' with typing' if typing else ''} ...", flush=True)

    student, live, saves = Series(), Series(), Series()
    begin = time.perf_counter() + 1.0
    tasks = []
    for i, t in enumerate(tokens):  # offsets spread the devices over one interval, as real ones are
        off = begin + (i / len(tokens)) * interval
        tasks.append(student_loop(base, t, off, seconds, interval, student))
        if typing:
            tasks.append(typing_loop(base, t, off + 0.3, seconds, saves))
    for i, rid in enumerate(run_ids):
        tasks.append(teacher_loop(base, teacher, rid, begin + (i / len(run_ids)) * interval,
                                  seconds, interval, live))
    await asyncio.gather(*tasks)

    ok_s, p95_s = report("student poll  GET /api/student/state", student)
    ok_t, p95_t = report("teacher poll  GET /api/teacher/runs/{id}/live", live)
    ok_w = True
    if typing:
        ok_w, p95_w = report("handout save  POST /api/student/handout/answers (not budgeted)", saves)
        ok_w = ok_w and saves.bad == 0
    ok = ok_s and ok_t and ok_w and p95_s < budget_ms and p95_t < budget_ms
    print(f"{'PASS' if ok else 'FAIL'}: server p95 student {p95_s:.1f} ms, teacher {p95_t:.1f} ms "
          f"(budget < {budget_ms:g}); non-200: student {student.bad}, teacher {live.bad}"
          + (f", save {saves.bad}" if typing else ""))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--username", default="loadtest")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--typing", action="store_true", help="each student also saves an answer every 2 s")
    ap.add_argument("--budget-ms", type=float, default=P95_BUDGET_MS,
                    help="fail if a poll's server-time p95 reaches this (default %(default)g)")
    a = ap.parse_args(argv)
    password = os.environ.get("TLP_SEED_PASSWORD", "")
    if not password:
        print("FAIL: set TLP_SEED_PASSWORD to the seed's password", file=sys.stderr)
        return 1
    try:
        return asyncio.run(run(a.base.rstrip("/"), a.username, password, a.seconds, a.interval,
                               a.typing, a.budget_ms))
    except httpx.HTTPError as e:
        print(f"FAIL: setup request failed: {type(e).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
