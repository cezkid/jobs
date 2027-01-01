"""Self-check: what is broken, in plain words, and what the AI does about it.

Read-only + offline: reads files and local program state, writes nothing, opens no connection
(email: only whether the settings are filled in - never signs in, never prints the password).
Each check returns a Result; the AI runs `jobs.py doctor` first when anything seems wrong."""
import argparse
import json
import plistlib
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import cfg

STALE_AFTER = timedelta(hours=48)


@dataclass
class Result:
    name: str
    ok: bool
    say: str
    fix: str = ""
    detail: str = ""  # raw cause for --json only; never in the sentence the user reads


@dataclass
class Env:
    """Everything a check reads, so tests can swap each piece for a fake."""
    data: Path = field(default_factory=lambda: cfg.DATA)
    now: Callable[[], datetime] = datetime.now
    autorun_on: Callable[[], bool] = lambda: __import__("autorun").is_on()
    schedule_elsewhere: Callable[[], Path | None] = lambda: __import__("autorun").elsewhere()
    scheduled_program: Callable[[], str | None] = lambda: scheduled_program()
    add_on_listed: Callable[[], bool] = lambda: add_on_listed()
    retired_add_on_listed: Callable[[], bool] = lambda: bool(__import__("launch").retired_extension_holders())
    ai_extension: Callable[[str], bool] = lambda name: ai_extension_installed(name)
    settings_path: Callable[[], Path] = lambda: cfg.SETTINGS
    resume_path: Path = field(default_factory=lambda: cfg.PRIVATE / "My Resume" / "Resume details.yml")
    fonts_installed: Callable[[], list[str]] = lambda: __import__("resume.typeface", fromlist=["x"]).installed()
    email_env: Path = field(default_factory=lambda: cfg.EMAIL_ENV)
    chosen_font: Callable[[], str] = lambda: chosen_font_name()
    copy_is_unusable: Callable[[], bool] = lambda: __import__("update").copy_is_unusable(cfg.ROOT)


def windows_program(run: Callable[[str], object] | None = None) -> str | None:
    """Program the Windows scheduled task starts, read the way autorun reads it (read-only);
    None = no such task, "" = task there but its program can't be read."""
    import autorun
    run = run or autorun.powershell
    result = run(f"(Get-ScheduledTask -TaskName '{autorun.TASK_NAME}' -ErrorAction Stop).Actions[0].Execute")
    if getattr(result, "returncode", 1):
        return None
    return (getattr(result, "stdout", "") or "").strip().strip('"')


def add_on_listed() -> bool:
    import launch
    return any(name != launch.RETIRED_EXTENSION_ID for _, name in launch.window_extension_holders())


def chosen_font_name() -> str:
    try:
        return cfg.resume_font(cfg.load_or_defaults())
    except (Exception, SystemExit):
        return cfg.resume_font(cfg.defaults())


def scheduled_program() -> str | None:
    """Program the daily schedule starts; None = not readable here / no schedule."""
    import autorun
    if sys.platform == "win32":
        return windows_program()
    if sys.platform != "darwin" or not autorun.PLIST.exists():
        return None
    try:
        return plistlib.loads(autorun.PLIST.read_bytes())["ProgramArguments"][0]
    except (OSError, ValueError, KeyError, IndexError):
        return ""


def ai_extension_installed(name: str) -> bool:
    import ai
    import launch
    extension = ai.EXTENSIONS.get(name)
    return extension is None or launch.has_extension(extension)


def last_failed(data: Path) -> tuple[datetime | None, str] | None:
    """Newest failed line: (when, raw text); when None if its stamp can't be read."""
    try:
        lines = (data / "daily.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if line.startswith("failed "):
            raw = line[len("failed "):].strip()
            try:
                when = datetime.fromisoformat(raw.split()[0].replace("Z", "+00:00")).astimezone()
            except (ValueError, IndexError):
                when = None
            return when, raw
    return None


def day_word(when: datetime) -> str:
    return f"{when:%A} {when.day} {when:%B}"


def morning_check(env: Env) -> Result:
    name = "Morning check"
    if other := env.schedule_elsewhere():
        # checked first: is_on is False then, which would read as "switched off"
        return Result(name, False, "The daily check runs a different copy of Job Finder, so no new jobs come to this copy.",
                      "From this folder, set the daily check to on again: `uv run app/jobs.py autorun on`.", str(other))
    if not env.autorun_on():
        return Result(name, True, "The daily check is off. You asked for no daily check, or it was never set up.")
    import daily
    ran = daily.last_ok(env.data)  # timezone-aware UTC
    now = env.now().astimezone()  # naive = local time
    if ran:
        ran = ran.astimezone()
    if ran and now - ran <= STALE_AFTER:
        return Result(name, True, f"The last check was on {day_word(ran)}, and it worked.")
    since = f"The morning check did not run after {day_word(ran)}." if ran else "The morning check did not run yet."
    say = f"{since} Possibly your computer was off, or the check did not work."
    detail = ""
    if failed := last_failed(env.data):
        when, raw = failed
        if when is None:
            say += " Its last try also failed."
            detail = raw
        elif not ran or when > ran:
            say += f" It also failed on {day_word(when)}."
            detail = raw
    return Result(name, False, say, "Run the job check now. If it fails, fix the cause. Then set the daily check to off, then to on again.", detail)


def schedule_program(env: Env) -> Result:
    name = "Daily schedule"
    program = env.scheduled_program()
    if program is None:
        return Result(name, True, "There is no schedule to check here.")
    if program and Path(program).exists():
        return Result(name, True, "The program that the schedule starts is there.")
    return Result(name, False, "The daily schedule points to a program that is not there, so the morning check cannot start.",
                  "Set the daily check to off, then to on again. It then points to the installed program.")


def window_extension(env: Env) -> Result:
    name = "Job Finder in VS Code"
    if env.retired_add_on_listed():
        # both ids in one list: the new extension stands down
        return Result(name, False, "VS Code still has the older Job Finder extension and the new one, so the new one stays off.",
                      "Tell the user to close each VS Code window. Then the user opens CEZ Job Finder from the Desktop icon. "
                      "That start removes the older extension. If it stays, run `uv run app/jobs.py remove-extension`. If the command "
                      "says that it cannot confirm the removal, the user removes the two CEZ Job Finder extensions in the VS Code Extensions list. "
                      "Then the user uses the Desktop icon again. That start adds the new extension.")
    if not env.add_on_listed():
        return Result(name, False, "The Job Finder extension is not in VS Code, so its icon on the left is not there.",
                      "Tell the user to open CEZ Job Finder from the Desktop icon. That start adds it.")
    return Result(name, True, "VS Code has one extension, the current one.")


def updates(env: Env) -> Result:
    """app/update.py skips an update that would wipe edited program files, or whose copy is damaged."""
    import update
    name = "Program updates"
    try:
        files = update.kept_files(env.data / update.SKIPPED.name)
    except OSError:
        files = []
    if files:
        return Result(name, False, "Updates are on hold. Program files changed on this computer, and an update would replace them.",
                      "Send the fix to the maintainer (Framework defects). Or, if the user agrees, undo the change. The next update then works.",
                      ", ".join(files))
    if env.copy_is_unusable():
        return Result(name, False, "VS Code downloaded a damaged copy of the program, so this computer keeps its current version.",
                      "No repair is necessary. The next version of the extension comes as a new copy. The start after it "
                      "does the update. Tell the user that updates wait until then, and that no date is known. "
                      "`remove-extension` does not repair it.")
    return Result(name, True, "No update is on hold.")


def chosen_ai(env: Env) -> Result:
    import ai
    name = "Your AI"
    word = ai.current(env.data / "ai") if (env.data / "ai").is_file() else None
    if word is None:
        return Result(name, False, "This program has no record of your AI.",
                      "Ask the user which AI they chat with (Claude, ChatGPT or GitHub Copilot). Save it with the ai command.")
    if not env.ai_extension(word):
        return Result(name, False, f"Your AI is {ai.NAMES[word]}, but its chat extension is not in VS Code.",
                      "Run `uv run app/jobs.py window-setup` to add it.")
    return Result(name, True, f"Your AI is {ai.NAMES[word]}.")


def loads(name: str, path: Path, missing: str, load: Callable[[Path], object]) -> Result:
    if not path.exists():
        return Result(name, False, missing, "Start the setup (job-setup skill).")
    try:
        load(path)
    except (Exception, SystemExit) as exc:
        reason = " ".join(str(exc).split())[:300] or type(exc).__name__
        return Result(name, False, "Job Finder cannot read it. Something in the file is wrong.",
                      "Tell the user in plain words what is wrong. If the user agrees, fix it.", reason)
    return Result(name, True, "Job Finder can read it.")


def search_settings(env: Env) -> Result:
    return loads("Search settings", env.settings_path(), "There are no search settings yet.", cfg.load)


def resume_details(env: Env) -> Result:
    def load(path: Path) -> object:
        from resume import schema
        return schema.load(path)
    return loads("Resume details", env.resume_path, "There are no resume details yet.", load)


def fonts(env: Env) -> Result:
    name = "Resume fonts"
    have = env.fonts_installed()
    want = env.chosen_font()
    if not have:
        return Result(name, False, "No resume font files are installed.", "Run an update to restore the fonts of the program.")
    if want not in have:
        return Result(name, False, f"Your resume font, {want}, is not installed.",
                      f"Run an update to restore it, or ask the user to choose one of these: {', '.join(have)}.")
    return Result(name, True, f"{want} is installed.")


def email(env: Env) -> Result:
    name = "Email"
    values = {}
    try:
        lines = env.email_env.read_text(encoding="utf-8").splitlines()
    except OSError:
        return Result(name, True, "Email is not on.")
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#"):
            values[key.strip()] = value.strip().strip("\"'")
    missing = [k for k in ("SMTP_USER", "SMTP_PASSWORD") if not values.get(k)]
    if missing:
        what = " and ".join("the email address" if k == "SMTP_USER" else "the app password" for k in missing)
        return Result(name, False, f"Email is on, but {what} {'are' if len(missing) > 1 else 'is'} not there.", "Ask the user for it and save it. Never write the password in the chat.")
    return Result(name, True, "The email settings are complete. This check is offline, thus it does not sign in.")


CHECKS = (morning_check, schedule_program, window_extension, updates, chosen_ai, search_settings, resume_details, fonts, email)


def run(env: Env | None = None) -> list[Result]:
    env = env or Env()
    out = []
    for check in CHECKS:
        try:
            out.append(check(env))
        except (Exception, SystemExit) as exc:
            out.append(Result(check.__name__, False, f"This check could not run: {type(exc).__name__}.", "Examine it before you do other work."))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="doctor", description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable results")
    args = parser.parse_args()
    results = run()
    if args.json:
        print(json.dumps([asdict(r) for r in results], indent=2))
        return
    for r in results:
        print(f"{'ok     ' if r.ok else 'PROBLEM'} {r.name}: {r.say}")
        if not r.ok and r.fix:
            print(f"        AI does: {r.fix}")
    bad = sum(not r.ok for r in results)
    print("Everything checks out." if not bad else f"{bad} thing{'s' if bad > 1 else ''} to fix.")


if __name__ == "__main__":
    main()
