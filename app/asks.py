"""One-by-one asks to the job search after a job check's fetch (links, company records, older jobs):
WORKERS at once, all under one Budget, so a 429, a run of timeouts or the deadline stops every later ask."""
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

WORKERS = 8
# counted from the start of the check: autorun.RUN_LIMIT_MIN must still hold an ask in flight (connect +
# read timeout), the alert and the Today rebuild after it
CHECK_ASKS_S = 120


class Budget:
    def __init__(self, seconds: float = CHECK_ASKS_S):
        self._until = time.monotonic() + seconds
        self._lock = threading.Lock()
        self._timeouts = 0
        self.stopped_by: str | None = None

    def stop(self, reason: str) -> None:
        with self._lock:
            self.stopped_by = self.stopped_by or reason

    def timed_out(self) -> None:
        """One slow answer is that row's; WORKERS of them in a row = the job search is down or slow."""
        with self._lock:
            self._timeouts += 1
            if self._timeouts >= WORKERS:
                self.stopped_by = self.stopped_by or "timeouts"

    def answered(self) -> None:
        with self._lock:
            self._timeouts = 0

    def spent(self) -> bool:
        if self.stopped_by is None and time.monotonic() >= self._until:
            self.stop("deadline")
        return self.stopped_by is not None


def ask_all(ask: Callable[[str], Any], items: Iterable[str], budget: Budget) -> list[Any]:
    """ask(item) per item, in order; None = no answer (asked again next check), also once spent."""
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(lambda item: None if budget.spent() else ask(item), items))
