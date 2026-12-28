"""The hook that approves Job Finder's own calls in a chat of another folder (chat_gate.py): one wrong yes
runs a stranger's command on the user's computer without a question."""
import contextlib
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

import cfg
import chat_gate
import jobs


@pytest.fixture
def places(tmp_path):
    root, home = tmp_path / "my jobs", tmp_path / "home"
    for folder in (*chat_gate.PRIVATE, "app"):
        (root / folder).mkdir(parents=True)
    for folder in chat_gate.RESUME_PLACES:
        (home / folder).mkdir(parents=True)
    with contextlib.closing(sqlite3.connect(root / ".data" / "jobs.db")) as db:
        for table, column in (("jobs", "url"), ("applications", "url"), ("companies", "website")):
            db.execute(f"CREATE TABLE {table} ({column} TEXT)")
        db.execute("INSERT INTO jobs VALUES ('https://x.example/?a=1&b=2')")
        db.commit()
    return root.resolve(), home.resolve()


def shell(places, command, tool="Bash"):
    root, home = places
    return chat_gate.approves(tool, {"command": command.replace("ROOT", root.as_posix())}, root, home)


RUN = 'uv run --directory "ROOT" app/jobs.py'


@pytest.mark.parametrize("command", [
    f"{RUN} today --brief", f"{RUN} status set 12 applied", f"{RUN} open 'My Jobs/1 To apply/a.pdf' \"https://x.example/?a=1&b=2\"",
    f"{RUN} status ask; {RUN} find", f"{RUN} status ask && {RUN} find", f"{RUN} status ask\n{RUN} find",
])
def test_the_programs_own_command_needs_no_question(places, command):
    assert shell(places, command) and shell(places, command, "PowerShell")


def test_a_windows_path_with_single_backslashes_is_the_same_folder(places):
    root, home = places
    command = f'uv run --directory "{root}" app/jobs.py find'
    assert chat_gate.approves("Bash", {"command": command}, root, home)


@pytest.mark.parametrize("command", [
    "", "ls", "rm -rf x", "uv run app/jobs.py find",
    'uv run --directory "ROOT/app" app/jobs.py find', 'uv run --directory "ROOT/.." app/jobs.py find',
    'uv run --directory "ROOT/../my jobs" app/jobs.py find', 'uv run --directory "ROOT/" app/jobs.py find',
    'uv run --directory . app/jobs.py find', 'uv run --directory "ROOT" app/other.py find',
    'uv run --directory "ROOT" --with evil app/jobs.py find', 'uv run --directory "ROOT" python -c "x"',
    f"{RUN} find | sh", f"{RUN} find > x", f"{RUN} find & calc", f"{RUN} find || calc", f"{RUN} find; calc", f"{RUN} find\ncalc",
    f"{RUN} $(calc)", f"{RUN} `calc`", f'{RUN} "$(calc)"', f'{RUN} "$HOME"', f"{RUN} $x", f"{RUN} @(calc)", f"{RUN} (calc)",
    f'{RUN} "a`"; calc; `""', f"{RUN} \u201cfind\u201d; calc", f"{RUN} 'a\u2019; calc; \u2018b'", f"X=1 {RUN} find",
    # PowerShell 5.1 passes these as other words than Bash does
    """uv run --directory 'C:/x/e vil" "x.py" "/../..ROOT' app/jobs.py find""", 'uv run --directory "ROOT"" ""x.py" app/jobs.py find',
    "uv run --directory 'ROOT''x' app/jobs.py find", "uv run --directory 'ROOT\\' app/jobs.py find", 'uv run --directory "ROOT\\" app/jobs.py find',
    'uv run --directory "RO"OT app/jobs.py find', f"{RUN} status 'a\\' b", f'{RUN} find ""', f"{RUN} --% find", f"{RUN} find --% x",
    f"{RUN} 'a\nb'", f"{RUN}", f"{RUN} update", f"{RUN} remove-extension", f"{RUN} find; {RUN} clear-signins",
    f"{RUN} open https://x.example/?stolen=1", f"{RUN} tailor prepare HTTPS://other.example/", f"{RUN} find -a.b", f"{RUN} email",
    f"{RUN} apply-form try 12", f"{RUN} apply-form", f"{RUN} open //server/x.pdf", f"{RUN} open '//server/x.pdf'",
    f"{RUN} resume-import prepare --file C:/x.pdf", f"{RUN} resume-import prepare --file=C:/x.pdf",
    f'{RUN} "unclosed', f"{RUN} find # calc", f"{RUN} {{a,b}}", f"{RUN} *", f"{RUN} ~", f"{RUN} \\ find",
])
def test_every_other_command_is_left_to_the_user(places, command):
    assert not shell(places, command) and not shell(places, command, "PowerShell")


def test_reads_and_writes_stay_in_the_job_finder_folder(places):
    root, home = places

    def ok(tool, **given):
        return chat_gate.approves(tool, {k: str(v) for k, v in given.items()}, root, home)

    assert ok("Read", file_path=root / "AGENTS.md") and ok("Grep", path=root / "app", pattern="x")
    assert ok("Read", file_path=home / "Downloads" / "resume.pdf")
    assert ok("Edit", file_path=root / "My Settings" / "Search settings.yml") and ok("Write", file_path=root / ".data" / "gaps.json")
    for tool, path in [("Read", home / ".ssh" / "id"), ("Read", root / ".." / "other" / "x"), ("Read", "AGENTS.md"),
                       ("Read", str(root) + "-other/x"), ("Write", root / "app" / "jobs.py"), ("Edit", root / "AGENTS.md"),
                       ("Write", root / ".data" / ".." / "app" / "chat_gate.py"), ("Write", home / "Downloads" / "x")]:
        assert not ok(tool, file_path=path), (tool, path)
    assert not ok("Grep", pattern="x") and not ok("Glob", pattern="**")
    assert not ok("Grep", pattern="x", file_path=root) and not ok("Write", path=root / "My Jobs" / "x")
    assert ok("Glob", path=root, pattern="My Jobs/**") is False and ok("Glob", path=root / "My Jobs", pattern="**")
    assert not any(ok("Glob", path=root / "app", pattern=p) for p in ("../../**", "/Users/**", "C:/**", "~/**", ""))
    assert not ok("WebFetch", url="https://x.example")
    assert not ok("Task", prompt="x") and not ok("mcp__x__y")


def test_a_link_that_leads_out_of_the_private_folder_is_followed_first(places):
    root, home = places
    try:
        (root / "My Jobs" / "out").symlink_to(home, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    assert not chat_gate.approves("Write", {"file_path": str(root / "My Jobs" / "out" / ".bashrc")}, root, home)


def test_as_claude_runs_it_yes_or_silence():
    def ask(call):
        done = subprocess.run([sys.executable, "-I", str(cfg.APP / "chat_gate.py")], input=json.dumps(call).encode("utf-8"),
                              capture_output=True, timeout=60)
        assert done.returncode == 0, done.stderr
        return done.stdout.decode("utf-8").strip()
    yes = json.loads(ask({"tool_name": "Read", "tool_input": {"file_path": str(cfg.APP.parent / "AGENTS.md")}}))
    assert yes["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert ask({"tool_name": "Bash", "tool_input": {"command": "calc"}}) == ""


def test_the_folders_are_those_that_the_projects_own_settings_allow():
    allowed = json.loads((cfg.APP.parent / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert {f"Edit(/{name}/**)" for name in chat_gate.PRIVATE} == {a for a in allowed if a.startswith("Edit(")}
    assert {f"Read(~/{name}/**)" for name in chat_gate.RESUME_PLACES} == {a for a in allowed if a.startswith("Read(")}


def test_the_email_password_and_what_steers_the_program_stay_behind_a_question(places):
    root, home = places

    def ok(tool, key, path):
        return chat_gate.approves(tool, {key: str(path)}, root, home)

    for name in (".data/email.env", ".data/EMAIL.ENV", ".data/open-link/a-1.json", ".data/program-files.json", ".data/jobs.db", ".data"):
        assert not ok("Write", "file_path", root / name), name
    for name in ("email.env", "apply-browser/Default/Cookies"):
        assert not ok("Read", "file_path", root / ".data" / name), name
    assert not ok("Read", "file_path", "//server/share/x") and not ok("Read", "file_path", r"\\server\share\x")
    downloads = home / "Downloads" / "resume.pdf"
    assert shell(places, f"{RUN} resume-import prepare --file '{downloads.as_posix()}'")
    assert not ok("Grep", "path", root) and not ok("Grep", "path", root / ".data") and ok("Grep", "path", root / ".data" / "fit")


def test_each_command_is_a_tasks_own_or_left_to_a_question():
    asked = {"update", "launch", "clear-signins", "remove-extension", "window-setup", "window-update", "desktop-icon",
             "attribution", "coverage", "tui", "email", "daily"}
    assert chat_gate.TASK_COMMANDS | asked == set(jobs.COMMANDS) and not chat_gate.TASK_COMMANDS & asked


def test_the_skills_hook_says_nothing_when_the_program_is_not_there(tmp_path):
    # an update swaps app/ while the chat runs: Claude reads exit code 2 as "blocked"
    source = (Path(chat_gate.__file__).parent / "vscode" / "chat.js").read_text(encoding="utf-8")
    code = re.search(r'RUN_IF_THERE = "([^"]+)"', source)[1]
    root = chat_gate.ROOT
    call = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(root / "AGENTS.md")}})
    for gate, says in ((root / "app" / "chat_gate.py", "allow"), (tmp_path / "gone.py", "")):
        ran = subprocess.run([sys.executable, "-I", "-c", code, str(gate)], input=call, capture_output=True, encoding="utf-8", check=False)
        assert ran.returncode == 0 and says in ran.stdout and bool(ran.stdout) == bool(says), ran.stderr
