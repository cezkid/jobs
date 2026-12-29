"""The sign that a start runs (app/install/starting-*) + where the start scripts put it and the slow steps."""
import json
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
    assert before.startswith('(uv run python -c "" >nul 2>&1 || %VENV%) & ')
    assert before.count("%VENV%") == 1
    # and at every start before the update, launched or not: the morning check needs its own signed python
    assert line.count("%VENV% & uv run app/jobs.py update") == 2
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


@pytest.mark.parametrize("sign", [WINDOWS_SIGN, MAC_SIGN], ids=["windows", "mac"])
def test_the_sign_waits_for_the_file_the_launch_writes_and_stays_under_the_ceiling(sign):
    text = sign.read_text(encoding="utf-8")
    assert launch.START_DONE in text and ("$CapS = 45" in text or "CAP_S = 45" in text)
    assert text.isascii()  # Windows PowerShell 5.1 reads a file w/o BOM as ANSI


@pytest.mark.gui
@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell + WinForms")
def test_the_windows_sign_stays_until_the_launch_is_done(tmp_path):
    (tmp_path / ".data").mkdir()
    done = tmp_path / ".data" / launch.START_DONE
    done.write_text("", encoding="utf-8")  # the last start's file
    time.sleep(1.1)  # the sign compares whole seconds
    sign = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WINDOWS_SIGN), str(tmp_path)])
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            sign.wait(timeout=3)
        done.write_text("", encoding="utf-8")
        assert sign.wait(timeout=10) == 0
    finally:
        sign.kill()


@pytest.mark.gui
@pytest.mark.skipif(sys.platform != "darwin", reason="osascript")
def test_the_mac_sign_ends_on_the_done_file(tmp_path):
    def run():
        out = subprocess.run(["osascript", "-l", "JavaScript", str(MAC_SIGN), str(tmp_path), "--dry"],
                             capture_output=True, encoding="utf-8", timeout=30, check=True)
        return json.loads(out.stdout)

    assert run()["closed"] == "cap"
    (tmp_path / ".data").mkdir()
    subprocess.Popen(["sh", "-c", f'sleep 0.3; touch "{tmp_path}/.data/{launch.START_DONE}"'])
    assert run()["closed"] == "done"
