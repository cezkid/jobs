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
import uuid
from pathlib import Path

POLL_S = 0.2
NO_LOCK = ("The disk of {folder} does not let one program hold a file while it writes ({reason}). "
           "Move the folder to this computer's own disk, then try again.")
NO_OPEN = ("Job Finder cannot write in {folder} ({reason}). "
           "Check that your account may write there and that the disk has free space, then try again.")
FOLDER_IN_THE_WAY = ("{folder} has a folder named {name} where Job Finder keeps a file of that name. "
                     "Move that folder out, then try again.")


class Busy(SystemExit):
    """Another run held the lock for the whole wait. Not the disk's fault: a watcher may look again."""


def _try_lock(fd: int) -> bool:
    """False when another run holds the lock. Any other OSError is the disk's own and goes to the caller."""
    try:
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    return True


def _reason(refused: OSError) -> str:
    return refused.strerror or type(refused).__name__


def _no_open(path: Path, refused: OSError) -> SystemExit:
    if path.is_dir():
        return SystemExit(FOLDER_IN_THE_WAY.format(folder=path.parent, name=path.name))
    return SystemExit(NO_OPEN.format(folder=path.parent, reason=_reason(refused)))


def _takes_a_new_file(folder: Path) -> bool:
    """False when the folder refuses a write. Each try makes a file under a new name."""
    probe = folder / f".{uuid.uuid4().hex}.try"
    try:
        # O_TEMPORARY: Windows deletes the file at the close, also when the run is killed
        os.close(os.open(probe, os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_TEMPORARY", 0)))
    except PermissionError:
        return False
    except OSError:
        return True
    with contextlib.suppress(OSError):
        probe.unlink()
    return True


def _acquire(path: Path) -> int | None:
    """An open, locked handle on the file `path` names now, or None when another run holds it.
    A refusal that no other run causes ends the command here, naming the folder."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR)
    except PermissionError as refused:
        # Windows gives this one error for a file its last holder deletes and for a folder that refuses the write
        if sys.platform == "win32" and not path.is_dir() and _takes_a_new_file(path.parent):
            return None
        raise _no_open(path, refused) from None
    except OSError as refused:
        raise _no_open(path, refused) from None
    try:
        # a holder that ended deleted the file after this run opened it => this lock guards nothing
        if _try_lock(fd) and os.fstat(fd).st_ino == os.stat(path).st_ino:
            locked, fd = fd, None
            return locked
    except FileNotFoundError:
        pass
    except OSError as refused:
        raise SystemExit(NO_LOCK.format(folder=path.parent, reason=_reason(refused))) from None
    finally:
        if fd is not None:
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
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as refused:
        raise _no_open(path, refused) from None
    deadline = time.monotonic() + wait_s
    while True:
        fd = _acquire(path)
        if fd is not None:
            break
        if time.monotonic() > deadline:
            raise Busy(busy) from None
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
