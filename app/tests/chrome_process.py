"""Headless Chrome for tests: started on its own profile, its debug port read off stderr, stopped on exit."""
import contextlib
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import pytest
from apply import browser
from conftest import REAL_HOME

CHROME_START_S = 30
CHROME_QUIT_GRACE_S = 1
CHROME_STOP_S = 10
CHROME_POLL_S = 0.05
DEVTOOLS_ANSWER_S = 10
STDERR_LINES_SHOWN = 20
DEVTOOLS_LISTENING = re.compile(r"^DevTools listening on ws://[^/]+:(\d+)/")


def installed_chrome() -> str:
    try:
        return browser.chrome()
    except SystemExit:
        pytest.skip("Chrome not installed")


def debug_port(proc) -> tuple[int, threading.Thread]:
    """Port Chrome's stderr names + the thread that drains it to EOF. Never DevToolsActivePort: Windows refuses a read
    while Chrome writes it (PermissionError, 29 of 180 starts under 6 parallel workers, measured 2026-12-10)."""
    ports, said, done = [], [], threading.Event()

    def drain():  # to EOF: a full stderr pipe would block Chrome
        for line in proc.stderr:
            if len(said) < STDERR_LINES_SHOWN:
                said.append(line)
            if not ports and (m := DEVTOOLS_LISTENING.match(line)):
                ports.append(int(m[1]))
        done.set()

    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    deadline = time.monotonic() + CHROME_START_S
    while not ports and not done.is_set() and time.monotonic() < deadline:
        if proc.poll() is not None:  # a child can hold the pipe open after Chrome quits
            done.wait(CHROME_QUIT_GRACE_S)
            break
        done.wait(CHROME_POLL_S)
    if not ports:
        code = proc.poll()
        why = f"quit (exit code {code})" if code is not None else f"named no debug port in {CHROME_START_S} s"
        pytest.fail(f"Chrome {why}; it said: {''.join(said)!r}")
    return ports[0], thread


@contextlib.contextmanager
def headless_chrome(profile: Path, port: int = 0):
    """-> (process, debug port) of a headless Chrome on `profile`; port 0 = Chrome picks one."""
    # explicit env: a module fixture starts before conftest's per-test guard (REAL_HOME)
    proc = subprocess.Popen([installed_chrome(), "--headless=new", f"--remote-debugging-port={port}",
                             f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                            env={**os.environ, **REAL_HOME})
    thread = None
    try:
        port, thread = debug_port(proc)
        yield proc, port
    finally:
        proc.terminate()
        try:
            proc.wait(CHROME_STOP_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if thread:
            thread.join(CHROME_STOP_S)
        proc.stderr.close()
