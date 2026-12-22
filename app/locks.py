"""Two chats at once share one set of files. Two helpers keep them from tripping on each other.

`held` - one lock file per shared thing, locked by the operating system while a command writes, so
a second chat waits a moment and goes on. The system frees the lock when its run ends, is killed or
crashes: no age rule decides, and a slow run or a computer asleep never lets a second writer in.

`write_atomic` - whole file or old file, never half: a chat reading the resume while another
rewrites it gets one of the two, not an empty page.
"""
import contextlib
import os
import sys
import time
from pathlib import Path

POLL_S = 0.2


def _try_lock(fd: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _acquire(path: Path) -> int | None:
    """An open, locked handle on the file `path` names now, or None when another run holds it."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR)
    except PermissionError:
        return None  # Windows: the last holder is deleting it
    if _try_lock(fd):
        try:
            # a holder that ended deleted the file after this run opened it => this lock guards nothing
            if os.fstat(fd).st_ino == os.stat(path).st_ino:
                return fd
        except FileNotFoundError:
            pass
    os.close(fd)
    return None


def _release(path: Path, fd: int) -> None:
    if sys.platform == "win32":
        os.close(fd)  # Windows deletes no open file; a run that waits keeps it, and the delete fails
        with contextlib.suppress(OSError):
            path.unlink()
    else:
        with contextlib.suppress(OSError):
            path.unlink()  # still locked: a run that waits sees the name gone and opens a new file
        os.close(fd)


@contextlib.contextmanager
def held(path: Path, busy: str, wait_s: float = 60):
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_s
    while (fd := _acquire(path)) is None:
        if time.monotonic() > deadline:
            raise SystemExit(busy) from None
        time.sleep(POLL_S)
    try:
        yield
    finally:
        _release(path, fd)


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    # Windows refuses the swap while another process has the file open to read => brief retry
    for _ in range(20):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1)
    os.replace(tmp, path)
