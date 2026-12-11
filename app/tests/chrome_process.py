"""Headless Chrome for tests: started on its own profile, its debug port read off stderr, stopped on exit."""
import collections
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.request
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
DEVTOOLS_BIND_FAILED = "Cannot start http server for devtools"


def installed_chrome() -> str:
    try:
        return browser.chrome()
    except SystemExit:
        pytest.skip("Chrome not installed")


class ChromeStderr:
    """Drains Chrome's stderr to EOF (a full pipe would block Chrome) and finds the debug port in it.
    Never DevToolsActivePort: Windows refuses a read while Chrome writes it (PermissionError, measured 2026-12-10)."""

    def __init__(self, proc):
        self.proc, self.ports, self.done, self.bind_failed = proc, [], threading.Event(), False
        self.last_lines = collections.deque(maxlen=STDERR_LINES_SHOWN)  # the fatal line comes last
        self.thread = threading.Thread(target=self._drain, daemon=True)
        self.thread.start()

    def _drain(self):
        for line in self.proc.stderr:
            self.last_lines.append(line)
            if not self.ports and (m := DEVTOOLS_LISTENING.match(line)):
                self.ports.append(int(m[1]))
            if DEVTOOLS_BIND_FAILED in line:
                self.bind_failed = True
                break
        self.done.set()

    def fail(self, why: str):
        pytest.fail(f"Chrome {why}; it said: {''.join(self.last_lines)!r}")

    def port(self) -> int:
        deadline = time.monotonic() + CHROME_START_S
        while not self.ports and not self.done.is_set() and time.monotonic() < deadline:
            if self.proc.poll() is not None:  # a child can hold the pipe open after Chrome quits
                self.done.wait(CHROME_QUIT_GRACE_S)
                break
            self.done.wait(CHROME_POLL_S)
        if self.bind_failed:
            self.fail("could not open its debug port")
        if not self.ports:
            code = self.proc.poll()
            self.fail(f"quit (exit code {code})" if code is not None else f"named no debug port in {CHROME_START_S} s")
        return self.ports[0]


def answers_as_chrome(port: int) -> bool:
    """Another process on a fixed port can take Chrome's place there (Windows lets both bind: measured 2026-12-11)."""
    try:
        version = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                                                    timeout=DEVTOOLS_ANSWER_S).read())
    except (OSError, ValueError):
        return False
    return f":{port}/" in version.get("webSocketDebuggerUrl", "")


def stop_tree(proc: subprocess.Popen):
    """Chrome + its helpers: a helper that outlives Chrome holds the stderr pipe open."""
    if sys.platform == "win32":
        if proc.poll() is None:  # a quit Chrome's pid can belong to another process now
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(CHROME_STOP_S)


@contextlib.contextmanager
def headless_chrome(profile: Path, asked_port: int = 0):
    """-> (process, debug port) of a headless Chrome on `profile`; port 0 = Chrome picks one."""
    # explicit env: a module fixture starts before conftest's per-test guard (REAL_HOME)
    proc = subprocess.Popen([installed_chrome(), "--headless=new", f"--remote-debugging-port={asked_port}",
                             f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                            env={**os.environ, **REAL_HOME}, start_new_session=sys.platform != "win32")
    stderr = ChromeStderr(proc)
    try:
        port = stderr.port()
        if not answers_as_chrome(port):
            stderr.fail(f"named port {port}, but its debug page did not answer there as Chrome")
        yield proc, port
    finally:
        stop_tree(proc)
        stderr.thread.join(CHROME_STOP_S)
        if not stderr.thread.is_alive():  # close() waits on a reader still blocked in the pipe
            proc.stderr.close()
