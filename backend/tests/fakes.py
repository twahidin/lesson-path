from collections.abc import Callable
from concurrent.futures import Future
from typing import Any


class InlineExecutor:
    """Runs the submitted function immediately on the calling thread and returns a done
    Future, so a job has finished by the time `jobs.start` returns."""

    def submit(self, fn: Callable[..., Any], *args: Any) -> Future:
        fut: Future = Future()
        try:
            fut.set_result(fn(*args))
        except BaseException as e:  # noqa: BLE001 - mirror a real Future: the error lives in it
            fut.set_exception(e)
        return fut


class NeverRunsExecutor:
    """`submit` returns a Future that is never resolved, leaving the job queued forever."""

    def submit(self, fn: Callable[..., Any], *args: Any) -> Future:
        return Future()
