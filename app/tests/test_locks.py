import errno
import os
import subprocess
import sys
import threading
import time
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


def test_second_holder_waits_for_the_first(tmp_path):
    lock, order = tmp_path / "x.lock", []

    def second():
        with locks.held(lock, "busy", wait_s=5):
            order.append("second")

    with locks.held(lock, "busy"):
        other = threading.Thread(target=second)
        other.start()
        time.sleep(0.5)
        order.append("first")
    other.join()
    assert order == ["first", "second"]
    assert not lock.exists()


def test_still_busy_after_the_wait_says_so_plainly(tmp_path):
    lock = tmp_path / "x.lock"
    with locks.held(lock, "another chat is saving your resume"):
        with pytest.raises(SystemExit, match="another chat is saving your resume"):
            with locks.held(lock, "another chat is saving your resume", wait_s=0.3):
                pass


def test_lock_file_left_by_a_killed_run_is_taken_at_once(tmp_path):
    lock = tmp_path / "x.lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLD_FOREVER, str(Path(locks.__file__).parent), str(lock)],
                              stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "held"
    with pytest.raises(SystemExit):
        with locks.held(lock, "busy", wait_s=0):
            pass
    holder.kill()
    holder.wait()
    assert lock.exists()
    with locks.held(lock, "busy", wait_s=5):
        pass
    assert not lock.exists()


def test_old_lock_of_a_run_that_still_works_is_never_taken_over(tmp_path):
    lock = tmp_path / "x.lock"
    with locks.held(lock, "busy"):
        long_ago = time.time() - LONG_AGO_S
        os.utime(lock, (long_ago, long_ago))
        with pytest.raises(SystemExit, match="busy"):
            with locks.held(lock, "busy", wait_s=0.3):
                pass
        assert lock.exists()


def test_one_writer_at_a_time_under_many_threads(tmp_path):
    lock, inside, most = tmp_path / "x.lock", [], []

    def work():
        for _ in range(ROUNDS):
            with locks.held(lock, "busy", wait_s=30):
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


def test_disk_that_refuses_a_lock_says_so_at_once_and_leaks_no_handle(tmp_path, monkeypatch):
    # "another chat is saving" after a full wait would be false: no other chat exists
    opened = []
    real_open, real_close = os.open, os.close
    monkeypatch.setattr(locks.os, "open", lambda *a, **k: opened.append(real_open(*a, **k)) or opened[-1])
    closed = []
    monkeypatch.setattr(locks.os, "close", lambda fd: closed.append(fd) or real_close(fd))

    def refuse(fd):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(locks, "_try_lock", refuse)
    started = time.monotonic()
    with pytest.raises(SystemExit, match="No locks available") as stop:
        with locks.held(tmp_path / "x.lock", "busy", wait_s=30):
            pass
    assert "busy" not in str(stop.value) and time.monotonic() - started < 5
    assert opened and closed == opened


def test_atomic_write_replaces_whole_file_and_leaves_no_temp(tmp_path):
    path = tmp_path / "Resume details.yml"
    path.write_text("old", encoding="utf-8")
    locks.write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["Resume details.yml"]
