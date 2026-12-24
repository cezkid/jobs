import errno
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest

import locks

HOLD_FOREVER = """import sys, time
sys.path.insert(0, sys.argv[1])
import locks
from pathlib import Path
with locks.held(Path(sys.argv[2]), "busy"):
    print("held", flush=True)
    time.sleep(600)
"""
LONG_AGO_S = 86400
WRITERS = 6
ROUNDS = 5
INSIDE_S = 0.01
# a wait no test may spend: it ends at once or the lock comes free long before
LONG_WAIT_S = 30
PROMPT_S = 5
SHORT_WAIT_S = 0.3
HEAD_START_S = 0.5


def test_second_holder_waits_for_the_first(tmp_path):
    lock, order = tmp_path / "x.lock", []

    def second():
        with locks.held(lock, "busy", wait_s=PROMPT_S):
            order.append("second")

    with locks.held(lock, "busy"):
        other = threading.Thread(target=second)
        other.start()
        time.sleep(HEAD_START_S)
        order.append("first")
    other.join()
    assert order == ["first", "second"]
    assert not lock.exists()


def test_still_busy_after_the_wait_says_so_plainly(tmp_path):
    lock = tmp_path / "x.lock"
    with locks.held(lock, "another chat is saving your resume"):
        with pytest.raises(SystemExit, match="another chat is saving your resume"):
            with locks.held(lock, "another chat is saving your resume", wait_s=SHORT_WAIT_S):
                pass


def test_lock_file_left_by_a_killed_run_is_taken_at_once(tmp_path):
    lock = tmp_path / "x.lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLD_FOREVER, str(Path(locks.__file__).parent), str(lock)],
                              stdout=subprocess.PIPE, text=True, encoding="utf-8")
    assert holder.stdout.readline().strip() == "held"
    with pytest.raises(SystemExit):
        with locks.held(lock, "busy", wait_s=0):
            pass
    holder.kill()
    holder.wait()
    assert lock.exists()
    with locks.held(lock, "busy", wait_s=PROMPT_S):
        pass
    assert not lock.exists()


def test_old_lock_of_a_run_that_still_works_is_never_taken_over(tmp_path):
    lock = tmp_path / "x.lock"
    with locks.held(lock, "busy"):
        long_ago = time.time() - LONG_AGO_S
        os.utime(lock, (long_ago, long_ago))
        with pytest.raises(SystemExit, match="busy"):
            with locks.held(lock, "busy", wait_s=SHORT_WAIT_S):
                pass
        assert lock.exists()


def test_one_writer_at_a_time_under_many_threads(tmp_path):
    lock, inside, most = tmp_path / "x.lock", [], []

    def work():
        for _ in range(ROUNDS):
            with locks.held(lock, "busy", wait_s=LONG_WAIT_S):
                inside.append(1)
                time.sleep(INSIDE_S)  # with no lock, two writers meet here
                most.append(len(inside))
                inside.pop()

    threads = [threading.Thread(target=work) for _ in range(WRITERS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert max(most) == 1 and len(most) == WRITERS * ROUNDS


@pytest.fixture(params=["win32", "linux"])
def platform(request):
    return request.param


def _platform(monkeypatch, name):
    """Run locks.py as on `name`; the returned function sets what the platform's lock call does."""
    monkeypatch.setattr(locks, "sys", types.SimpleNamespace(platform=name))

    def install(locking):
        if name == "win32":
            fake = types.SimpleNamespace(LK_NBLCK=1, locking=lambda fd, mode, size: locking())
            monkeypatch.setitem(sys.modules, "msvcrt", fake)
        else:
            fake = types.SimpleNamespace(LOCK_EX=1, LOCK_NB=0, flock=lambda fd, mode: locking())
            monkeypatch.setitem(sys.modules, "fcntl", fake)

    return install


def _raise(error):
    def raiser(*args, **kwargs):
        raise error
    return raiser


def test_disk_that_refuses_a_lock_says_so_at_once_and_leaks_no_handle(tmp_path, monkeypatch, platform):
    # "another chat is saving" after a full wait would be false: no other chat exists
    opened = []
    real_open, real_close = os.open, os.close
    monkeypatch.setattr(locks.os, "open", lambda *a, **k: opened.append(real_open(*a, **k)) or opened[-1])
    closed = []
    monkeypatch.setattr(locks.os, "close", lambda fd: closed.append(fd) or real_close(fd))
    _platform(monkeypatch, platform)(_raise(OSError(errno.ENOLCK, "No locks available")))
    started = time.monotonic()
    with pytest.raises(SystemExit, match="No locks available") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert str(tmp_path) in str(stop.value) and "busy" not in str(stop.value)
    assert not isinstance(stop.value, locks.Busy) and time.monotonic() - started < PROMPT_S
    assert opened and closed == opened


def test_a_lock_another_run_holds_is_waited_for_not_reported_as_a_disk_fault(tmp_path, monkeypatch, platform):
    held_error = PermissionError(errno.EACCES, "locked") if platform == "win32" else BlockingIOError(errno.EAGAIN, "again")
    _platform(monkeypatch, platform)(_raise(held_error))
    with pytest.raises(locks.Busy, match="another chat"):
        with locks.held(tmp_path / "x.lock", "another chat", wait_s=SHORT_WAIT_S):
            pass


def test_folder_with_no_write_right_ends_at_once_naming_the_folder(tmp_path, monkeypatch, platform):
    _platform(monkeypatch, platform)
    monkeypatch.setattr(locks.os, "open", _raise(PermissionError(errno.EACCES, "Permission denied")))
    started = time.monotonic()
    with pytest.raises(SystemExit, match="Permission denied") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert str(tmp_path) in str(stop.value) and "busy" not in str(stop.value)
    assert not isinstance(stop.value, locks.Busy) and time.monotonic() - started < PROMPT_S


def test_windows_file_its_last_holder_is_deleting_is_waited_for(tmp_path, monkeypatch):
    # measured 2026-12-24, Windows 11: a delete-pending file gives errno 13 and no winerror, as a refused folder does
    lock, real_open = tmp_path / "x.lock", os.open

    def open_but_the_lock(path, *args, **kwargs):
        if Path(path) == lock:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_open(path, *args, **kwargs)

    _platform(monkeypatch, "win32")
    monkeypatch.setattr(locks.os, "open", open_but_the_lock)
    with pytest.raises(locks.Busy, match="another chat"):
        with locks.held(lock, "another chat", wait_s=SHORT_WAIT_S):
            pass
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(sys.platform != "win32", reason="icacls is a Windows program")
def test_windows_folder_that_denies_a_new_file_ends_at_once_naming_the_folder(tmp_path):
    folder, who = tmp_path / ".data", os.environ["USERNAME"]
    folder.mkdir()
    subprocess.run(["icacls", str(folder), "/deny", f"{who}:(WD,AD)"], check=True, capture_output=True)
    try:
        started = time.monotonic()
        with pytest.raises(SystemExit, match="Permission denied") as stop:
            with locks.held(folder / "x.lock", "busy", wait_s=LONG_WAIT_S):
                pass
    finally:
        subprocess.run(["icacls", str(folder), "/remove:d", who], check=True, capture_output=True)
    assert str(folder) in str(stop.value) and "busy" not in str(stop.value)
    assert not isinstance(stop.value, locks.Busy) and time.monotonic() - started < PROMPT_S


def test_each_write_probe_of_a_folder_has_its_own_name_and_leaves_no_file(tmp_path, monkeypatch):
    real_open, names = os.open, []
    monkeypatch.setattr(locks.os, "open", lambda path, *args: names.append(Path(path).name) or real_open(path, *args))
    assert locks._takes_a_new_file(tmp_path) and locks._takes_a_new_file(tmp_path)
    first, second = names
    assert first != second and list(tmp_path.iterdir()) == []


def test_directory_at_the_lock_path_ends_at_once_naming_the_folder(tmp_path):
    (tmp_path / "x.lock").mkdir()
    with pytest.raises(SystemExit, match="has a folder named x.lock") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert str(tmp_path) in str(stop.value) and not isinstance(stop.value, locks.Busy)


def test_a_folder_at_the_lock_path_is_named_where_the_system_says_it_is_a_folder(tmp_path, monkeypatch):
    (tmp_path / "x.lock").mkdir()
    _platform(monkeypatch, "linux")
    monkeypatch.setattr(locks.os, "open", _raise(IsADirectoryError(errno.EISDIR, "Is a directory")))
    with pytest.raises(SystemExit, match="has a folder named x.lock") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert str(tmp_path) in str(stop.value) and not isinstance(stop.value, locks.Busy)


def test_lock_folder_that_cannot_be_made_ends_at_once_naming_the_folder(tmp_path):
    (tmp_path / ".data").write_text("a file where the folder goes", encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot write in") as stop:
        with locks.held(tmp_path / ".data" / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert str(tmp_path / ".data") in str(stop.value) and not isinstance(stop.value, locks.Busy)


def test_full_disk_says_so_and_does_not_tell_the_user_to_move_the_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(locks.os, "open", _raise(OSError(errno.ENOSPC, "No space left on device")))
    with pytest.raises(SystemExit, match="No space left on device") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=LONG_WAIT_S):
            pass
    assert "Move the folder" not in str(stop.value)


def test_atomic_write_replaces_whole_file_and_leaves_no_temp(tmp_path):
    path = tmp_path / "Resume details.yml"
    path.write_text("old", encoding="utf-8")
    locks.write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["Resume details.yml"]
