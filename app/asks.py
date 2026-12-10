"""One-by-one asks to the job search after a job check's fetch (links, company records, older jobs):
WORKERS at once, all under one Budget, so a 429, a timeout or the deadline stops every later ask."""
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

WORKERS = 8
# Windows stops the scheduled check at autorun.RUN_LIMIT_MIN; the fetch comes first, and an ask in
# flight at the deadline can still take the client timeout
AFTER_FETCH_S = 120


class Budget:
    def __init__(self, seconds: float = AFTER_FETCH_S):
        self._until = time.monotonic() + seconds
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def spent(self) -> bool:
        return self._stopped.is_set() or time.monotonic() > self._until


def ask_all(ask: Callable[[str], Any], items: Iterable[str], budget: Budget) -> list[Any]:
    """ask(item) per item, in order; None = no answer (asked again next check), also once spent."""
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(lambda item: None if budget.spent() else ask(item), items))
