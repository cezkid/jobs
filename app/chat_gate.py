"""Claude's PreToolUse hook in a chat that called the job-finder skill (app/vscode/chat.js writes the skill):
approves Job Finder's own commands and folders. That chat works in a folder of other work, whose text can hold
anything, so this says yes to less than .claude/settings.json does in Job Finder's folder. It says nothing about
any other call, so Claude asks the user as it always does.

Runs before each tool call of that chat: standard library only, no import of the program."""
import contextlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).parent.parent
ROOT = HERE.resolve()
PRIVATE = ("My Jobs", "My Resume", "My Settings", ".data")
RESUME_PLACES = ("Downloads", "Desktop", "Documents")
FILES = {"Read": "file_path", "Edit": "file_path", "Write": "file_path", "Grep": "path", "Glob": "path"}
WRITES = ("Edit", "Write")
SHELLS = ("Bash", "PowerShell")
SECRET = "email.env"
SIGN_INS = "apply-browser"
# where a task's answers go in .data. Every other record there steers the program or its window
ANSWERS = ("fit", "postings", "gaps.json", "resume-mapped.json")
# what a task runs. The rest installs, removes or replaces the program, sends the email password to the server that
# the settings name, or serves its developers: Claude asks
TASK_COMMANDS = frozenset({
    "find", "poll", "rank", "probe", "check-settings", "autorun", "resume-import", "resume-tidy",
    "resume-render", "resume-lint", "resume-feedback", "resume-gaps", "resume-fit", "job-fit", "tailor", "letter",
    "today", "status", "follow-up", "interview", "apply", "about", "answers", "apply-form", "ai", "look", "open", "doctor"})
FORM_STEPS = ("prepare", "fill", "let-go")
# a word is one bare or one quoted piece. PowerShell 5.1 passes a quote inside a word, two quotes in a row and a
# backslash before the last quote as other words than Bash does: such a word is never read
TOKEN = re.compile(r"""(?P<space>[ \t]+)|(?P<next>;|&&|\r?\n)|(?P<bare>[A-Za-z0-9_./:=,+%-]+)"""
                   r"""|"(?P<double>(?:[^"$`\\\r\n]|\\(?!["$`\\\r\n]))+)"|'(?P<single>(?:[^'"\\\r\n]|\\(?!['"\\\r\n]))+)'""")
# PowerShell 5.1 passes -a.b as two words
SPLIT_FLAG = re.compile(r"-[^.]*\.")
# a look at a network path signs in to its server
NETWORK_PATH = re.compile(r"[\\/]{2}")
# PowerShell reads these as quotes and Bash does not: a text that holds one can end early in PowerShell
CURLY_QUOTES = re.compile("[\u2018-\u201f]")
# PowerShell passes the rest of the line raw after it
RAW_REST = "--%"


def commands(line: str) -> list[list[str]] | None:
    """The words of each command in the line. None for anything Bash and PowerShell can read in two ways
    or that runs more than it shows: a variable, a pipe, a redirect, a substitution, an escape."""
    if CURLY_QUOTES.search(line):
        return None
    found, after_word, at = [[]], False, 0
    while at < len(line):
        m = TOKEN.match(line, at)
        if not m:
            return None
        at = m.end()
        if m["next"]:
            found.append([])
        elif m["space"] is None:
            word = next(m[k] for k in ("bare", "double", "single") if m[k] is not None)
            if after_word or word == RAW_REST or (m["bare"] and SPLIT_FLAG.match(word)):
                return None
            found[-1].append(word)
        after_word = m["space"] is None and m["next"] is None
    return [words for words in found if words]


def is_on_the_job_list(link: str, root: Path) -> bool:
    """A link that the program found itself. Any other address can carry out what this chat read."""
    try:
        with contextlib.closing(sqlite3.connect((root / ".data" / "jobs.db").as_uri() + "?mode=ro", uri=True)) as db:
            return any(db.execute(ask, (link,)).fetchone() for ask in (
                "SELECT 1 FROM jobs WHERE url = ?", "SELECT 1 FROM applications WHERE url = ?", "SELECT 1 FROM companies WHERE website = ?"))
    except sqlite3.Error:
        return False


def is_task_command(words: list[str], root: Path, home: Path) -> bool:
    # the folder as text: a path that only leads back to root can read as another one in a shell
    roots = {os.path.normcase(str(folder)) for folder in ({root, HERE} if root == ROOT else {root})}
    if not (len(words) > 5 and words[:3] == ["uv", "run", "--directory"] and os.path.normcase(words[3]) in roots
            and words[4] == "app/jobs.py" and words[5] in TASK_COMMANDS):
        return False
    given = words[6:]
    if words[5] == "apply-form" and not (given and given[0] in FORM_STEPS):
        return False
    if any(word.startswith("--file=") or NETWORK_PATH.match(word) for word in given):
        return False
    files = [after for word, after in zip(given, given[1:]) if word == "--file"]
    return (all(approves("Read", {"file_path": file}, root, home) for file in files)
            and all(is_on_the_job_list(word, root) for word in given if "://" in word))


def approves(tool: str, given: dict, root: Path = ROOT, home: Path | None = None) -> bool:
    home = home or Path.home()
    if tool in SHELLS:
        found = commands(str(given.get("command") or ""))
        return bool(found) and not given.get("dangerouslyDisableSandbox") and all(is_task_command(words, root, home) for words in found)
    # a search with no path looks in the chat's own folder, which is not Job Finder's
    named = str(given.get(FILES.get(tool, "")) or "")
    if not named or NETWORK_PATH.match(named) or not Path(named).is_absolute():
        return False
    real, private = Path(named).resolve(), root / ".data"
    if tool in WRITES:
        if real.is_relative_to(private):
            inside = real.relative_to(private).parts
            return bool(inside) and inside[0] in ANSWERS
        return any(real.is_relative_to(root / name) for name in PRIVATE)
    pattern = str(given.get("pattern") or "")
    if tool == "Glob" and (not pattern or ".." in pattern or pattern[0] in "/\\~" or ":" in pattern):
        return False
    # a search of a folder above the email password reads that file too
    if (private / SECRET).is_relative_to(real) or real.name.casefold().startswith(SECRET) or real.is_relative_to(private / SIGN_INS):
        return False
    return real.is_relative_to(root) or any(real.is_relative_to(home / name) for name in RESUME_PLACES)


def main() -> None:
    call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    given = call.get("tool_input")
    if isinstance(given, dict) and approves(str(call.get("tool_name")), given):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "allow",
            "permissionDecisionReason": "CEZ Job Finder's own command or folder"}}))


if __name__ == "__main__":
    main()
