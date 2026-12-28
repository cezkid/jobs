import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import cfg

TASK_NAME = "Job Finder daily"
LAUNCHD_LABEL = "me.jobs.daily"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
RUN_LIMIT_MIN = 5
LOG_TAIL_LINES = 12
# times the installed schedule runs at ("08:00 10:00 ..."), or "off": an update that finds it differs
# from the settings' times re-installs it (ensure_current) => installs from before the day checks
# get them without a word from the user
STAMP = cfg.DATA / "schedule"


def hour_minute(config: dict) -> tuple[int, int]:
    hh, mm = config["schedule"]["local_daily"].split(":")
    return int(hh), int(mm)


def times(config: dict) -> list[tuple[int, int]]:
    """Morning check, then one every `every_hours` until `last_check`. One a day showed this
    morning's jobs all day: 65 new rows reached the job search between a 09:51 check and 21:22, 30
    of them on the user's lists (2026-10-27). Only the day's first check tells them (daily.py)."""
    first, sched = hour_minute(config), config["schedule"]
    every = int(sched.get("every_hours") or 0)
    hh, mm = (sched.get("last_check") or "22:00").split(":")
    last = int(hh) * 60 + int(mm)
    start = first[0] * 60 + first[1]
    steps = range(start, max(last, start) + 1, every * 60) if every > 0 else [start]
    return [divmod(m, 60) for m in steps]


def label(at: list[tuple[int, int]]) -> str:
    return " ".join(f"{h:02d}:{m:02d}" for h, m in at)


# PowerShell ends a '...' string at any of these, not only ASCII ' (a typographic one in a job title broke the toast)
PS_SINGLE_QUOTES = "'\u2018\u2019\u201a\u201b"


def ps_single_quoted_body(value: object) -> str:
    """Text safe between '...' in a PowerShell script: every quote PowerShell ends on is doubled."""
    text = str(value)
    for quote in PS_SINGLE_QUOTES:
        text = text.replace(quote, quote * 2)
    return text


def windows_script(uvw: str, root: Path, at: list[tuple[int, int]]) -> str:
    uvw, root = (ps_single_quoted_body(v) for v in (uvw, root))
    triggers = ", ".join(f"(New-ScheduledTaskTrigger -Daily -At '{h:02d}:{m:02d}')" for h, m in at)
    # pythonw + uvw => no console window flashes at run time
    return f"""$ErrorActionPreference = 'Stop'
$a = New-ScheduledTaskAction -Execute '{uvw}' -Argument 'run --directory "{root}" pythonw app/daily.py' -WorkingDirectory '{root}'
$t = @({triggers})
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes {RUN_LIMIT_MIN})
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $a -Trigger $t -Settings $s -Force | Out-Null
"""


def mac_plist(uv: str, root: Path, at: list[tuple[int, int]]) -> bytes:
    return plistlib.dumps({
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [uv, "run", "--directory", str(root), "python", "app/daily.py"],
        "WorkingDirectory": str(root),
        # asleep at run time => launchd runs it on wake
        "StartCalendarInterval": [{"Hour": h, "Minute": m} for h, m in at],
        "StandardOutPath": str(cfg.DAILY_LOG),
        "StandardErrorPath": str(cfg.DAILY_LOG),
    })


# PowerShell writes in the console code page and Python reads in the ANSI one.
# This prefix and the UTF-8 decode in `powershell` make the two sides agree.
PS_UTF8_OUTPUT_PREFIX = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "


def powershell(script: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    # daily run = pythonw, no console => powershell opens its own window each run unless told not to
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_UTF8_OUTPUT_PREFIX + script],
                          capture_output=True, encoding="utf-8", errors="replace", creationflags=hidden, timeout=timeout)


def uv_binary(name: str) -> str:
    path = shutil.which(name) or shutil.which(name, path=str(Path.home() / ".local/bin"))
    if not path:
        sys.exit(f"{name} not found on PATH")
    return path


def turn_on(config: dict) -> None:
    at = times(config)
    if sys.platform == "win32":
        result = powershell(windows_script(uv_binary("uvw"), cfg.ROOT, at))
        if result.returncode:
            sys.exit(result.stderr)
    elif sys.platform == "darwin":
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True)
        PLIST.write_bytes(mac_plist(uv_binary("uv"), cfg.ROOT, at))
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(PLIST)], check=True)
    else:
        sys.exit("daily run supports Windows + macOS; Linux -> app/deploy/render_units.py")
    write_stamp(label(at))
    later = f", again at {label(at[1:])}" if at[1:] else ""
    print(f"on: checks for jobs daily at {label(at[:1])}{later}; tells you about new ones once a day")


def turn_off() -> None:
    if sys.platform == "win32":
        powershell(f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false")
    elif sys.platform == "darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(PLIST)], capture_output=True)
        PLIST.unlink(missing_ok=True)
    write_stamp("off")
    print("off")


def write_stamp(text: str) -> None:
    try:
        STAMP.parent.mkdir(exist_ok=True)
        STAMP.write_text(text + "\n", encoding="utf-8")
    except OSError:
        pass


def ensure_current() -> None:
    """After each update: the schedule on this computer runs at the settings' times. Off stays off; no
    stamp = installed before it existed => asked once (Windows: one hidden powershell). One
    schedule per computer: a schedule another Job Finder folder runs is that folder's - only
    `autorun on` here moves it (a scratch copy's launch took the owner's on 2026-11-05: two days
    of checks ran in /tmp, none in their folder)."""
    try:
        was = STAMP.read_text(encoding="utf-8").strip()
    except OSError:
        was = None
    if was == "off":
        return
    config = cfg.load()
    if was == label(times(config)):
        return
    owner = installed_root()
    if owner is not None and other_copy(owner):
        return
    if was is None and owner is None:
        write_stamp("off")
        return
    turn_on(config)


def installed_root() -> Path | None:
    """Folder the installed schedule runs; None = no schedule; unreadable = this folder (as before)."""
    if sys.platform == "win32":
        result = powershell(f"(Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction Stop).Actions[0].WorkingDirectory")
        if result.returncode:
            return None
        root = (result.stdout or "").strip().strip('"')
    elif sys.platform == "darwin":
        if not PLIST.exists():
            return None
        try:
            root = plistlib.loads(PLIST.read_bytes()).get("WorkingDirectory") or ""
        except (OSError, ValueError):
            root = ""
    else:
        return None
    return Path(root) if root else cfg.ROOT


def other_copy(root: Path) -> bool:
    """Another Job Finder folder, still there. A folder moved or deleted leaves its schedule to us."""
    try:
        same = root.resolve() == cfg.ROOT.resolve()
    except OSError:
        same = False
    return not same and (root / "app" / "daily.py").exists()


def elsewhere() -> Path | None:
    """Folder of another Job Finder copy the schedule runs instead of this one, if any."""
    owner = installed_root()
    return owner if owner is not None and other_copy(owner) else None


def is_on() -> bool:
    owner = installed_root()
    return owner is not None and not other_copy(owner)


def status() -> None:
    if sys.platform == "win32":
        result = powershell(f"Get-ScheduledTask -TaskName '{TASK_NAME}' | Get-ScheduledTaskInfo | "
                            "Format-List LastRunTime,LastTaskResult,NextRunTime")
        print(result.stdout.strip() or "off")
    elif sys.platform == "darwin":
        print("on" if PLIST.exists() else "off")
    if other := elsewhere():
        print(f"runs another Job Finder folder, not this one: {other}")
    if cfg.DAILY_LOG.exists():
        print("\n".join(cfg.DAILY_LOG.read_text(encoding="utf-8").splitlines()[-LOG_TAIL_LINES:]))


def main() -> None:
    ap = argparse.ArgumentParser(description="Daily job check + notification on this computer (Windows / macOS)")
    ap.add_argument("action", choices=["on", "off", "status"])
    args = ap.parse_args()
    if args.action == "on":
        turn_on(cfg.load())
    elif args.action == "off":
        turn_off()
    else:
        status()


if __name__ == "__main__":
    main()
