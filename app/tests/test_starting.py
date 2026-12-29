"""The sign that a start runs (app/install/starting-*) + where the start scripts put it and the slow steps."""
import json
import os
import subprocess
import sys
import time

import pytest

import cfg
import launch

INSTALL = cfg.APP / "install"
WINDOWS_SIGN, MAC_SIGN = INSTALL / "starting-windows.ps1", INSTALL / "starting-mac.js"


def commands(name: str) -> list[str]:
    lines = (INSTALL / name).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line.strip() and not line.startswith(("::", "#", "@"))]


def test_windows_start_shows_the_sign_before_any_step_that_takes_time():
    run = commands("start-windows.bat")
    sign = next(i for i, line in enumerate(run) if WINDOWS_SIGN.name in line)
    assert run[sign].startswith('start "" /b ')  # beside the start, never in its way
    assert all("uv " not in line and "venv-windows" not in line for line in run[:sign])
    # update swaps this file while it runs: every step after it is on the one line cmd already holds
    assert "jobs.py update" in run[-1] and "jobs.py launch" in run[-1]
    assert all("uv " not in line for line in run[:-1])


def test_windows_start_checks_signatures_before_the_side_tab_only_when_python_does_not_start():
    line = commands("start-windows.bat")[-1]
    before = line[:line.index("jobs.py launch")]
    assert before.startswith('(uv run python -c "" >nul 2>&1 || %JOBS_VENV_CHECK%) & ')
    assert before.count("%JOBS_VENV_CHECK%") == 1
    # and at every start before the update, launched or not: the morning check needs its own signed python
    assert line.count("%JOBS_VENV_CHECK% & uv run app/jobs.py update") == 2
    # a start that failed ends the sign before the message: the sign is on top of it
    assert line.index(f"data\\{launch.START_DONE}") < line.index("Popup(")


def test_mac_start_shows_the_sign_before_the_launch_and_ends_it_when_the_launch_fails():
    run = commands("start-mac.sh")
    sign = next(i for i, line in enumerate(run) if MAC_SIGN.name in line)
    start = run.index("uv run app/jobs.py launch")
    assert sign < start and run[sign].endswith("&")
    ends = next(i for i, line in enumerate(run) if f".data/{launch.START_DONE}" in line)
    alert = next(i for i, line in enumerate(run) if "display alert" in line)
    assert start < ends < alert


FAKE = """@echo off
echo %TAG% %*>>"%~dp0calls.txt"
if "%~2"=="python" exit /b %PROBE%
if "%~3"=="launch" exit /b %LAUNCH%
exit /b 0
"""


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe")
@pytest.mark.parametrize("probe, launched, calls", [
    (0, 0, ["probe", "launch", "venv", "update"]),
    (1, 0, ["probe", "venv", "launch", "venv", "update"]),
    (0, 1, ["probe", "launch", "venv", "update", "popup"]),
], ids=["ok", "python-blocked", "launch-failed"])
def test_the_windows_start_script_through_cmd(tmp_path, probe, launched, calls):
    # one long line of `&`, `&&`, `||`: a lost bracket or `exit /b 0` shows the failure message on every start
    bat = (INSTALL / "start-windows.bat").read_text(encoding="utf-8")
    bat = "\n".join(line for line in bat.splitlines() if not line.startswith('start "" /b '))
    bat = bat.replace("uv run", "call .\\uv.cmd run").replace("powershell", "call .\\ps.cmd")
    install = tmp_path / "app" / "install"
    install.mkdir(parents=True)
    (install / "start.bat").write_text(bat, encoding="utf-8", newline="\r\n")
    for name in ("uv", "ps"):
        (tmp_path / f"{name}.cmd").write_text(FAKE.replace("%TAG%", name), encoding="utf-8", newline="\r\n")
    env = {**os.environ, "PROBE": str(probe), "LAUNCH": str(launched)}
    subprocess.run(["cmd", "/d", "/c", str(install / "start.bat")], env=env, check=True, timeout=60, capture_output=True)

    def kind(line):
        for word, name in (("python", "probe"), ("jobs.py launch", "launch"), ("jobs.py update", "update"),
                           ("venv-windows", "venv"), ("Popup", "popup")):
            if word in line:
                return name

    assert [kind(line) for line in (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()] == calls
    assert (tmp_path / ".data" / launch.START_DONE).exists() == bool(launched)


def code_lines(path) -> str:
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith(("#", "//")))


@pytest.mark.parametrize("sign, cap", [(WINDOWS_SIGN, "$CapS = 60"), (MAC_SIGN, "CAP_S = 60")], ids=["windows", "mac"])
def test_the_sign_waits_for_the_file_the_launch_writes(sign, cap):
    assert launch.START_DONE in code_lines(sign) and cap in code_lines(sign)
    assert sign.read_text(encoding="utf-8").isascii()  # Windows PowerShell 5.1 reads a file w/o BOM as ANSI
    # the cap outlasts a launch that waits for two windows
    assert launch.SHOW_SIDE_WAIT + launch.SHOW_SIDE_COLD_WAIT < 60


def test_the_windows_sign_never_takes_the_keyboard():
    # VS Code must come to the front: a window that activates holds it back
    assert 'ShowActivated="False"' in code_lines(WINDOWS_SIGN)


def done_file(root, age: float):
    (root / ".data").mkdir(exist_ok=True)
    done = root / ".data" / launch.START_DONE
    done.write_text("", encoding="utf-8")
    os.utime(done, (time.time() - age,) * 2)


@pytest.mark.gui
@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell + WPF")
def test_the_windows_sign_stays_until_the_launch_is_done(tmp_path):
    done_file(tmp_path, age=60)  # the last start's file
    info = subprocess.STARTUPINFO()
    info.dwFlags, info.wShowWindow = subprocess.STARTF_USESHOWWINDOW, 7  # as the Desktop shortcut starts it
    sign = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WINDOWS_SIGN), str(tmp_path)],
                            startupinfo=info)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            sign.wait(timeout=3)
        done_file(tmp_path, age=0)
        assert sign.wait(timeout=10) == 0
    finally:
        sign.kill()


@pytest.mark.gui
@pytest.mark.skipif(sys.platform != "darwin", reason="osascript")
def test_the_mac_sign_ends_on_the_done_file(tmp_path):
    def run():
        out = subprocess.run(["osascript", "-l", "JavaScript", str(MAC_SIGN), str(tmp_path), "--dry"],
                             capture_output=True, encoding="utf-8", timeout=30, check=True)
        return json.loads(out.stdout)["closed"]

    done_file(tmp_path, age=60)
    assert run() == "cap"
    done_file(tmp_path, age=-60)  # newer than the start to come
    assert run() == "done"
