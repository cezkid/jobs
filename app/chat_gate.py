"""Claude's PreToolUse hook in a chat that called the job-finder skill (app/vscode/chat.js writes the skill):
approves Job Finder's own command and folders, as .claude/settings.json does in Job Finder's folder. Says
nothing about any other call, so Claude asks the user as it always does.

Runs before each tool call of that chat: standard library only, no import of the program."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ("My Jobs", "My Resume", "My Settings", ".data")
RESUME_PLACES = ("Downloads", "Desktop", "Documents")
READS = ("Read", "Grep", "Glob")
WRITES = ("Edit", "Write")
SHELLS = ("Bash", "PowerShell")
TOKEN = re.compile(r"""(?P<space>[ \t]+)|(?P<next>;|&&|\r?\n)|(?P<bare>[A-Za-z0-9_./:=,+%-]+)"""
                   r"""|"(?P<double>[^"$`\\]*(?:\\(?!["$`\\\n])[^"$`\\]*)*)"|'(?P<single>[^']*)'""")
# PowerShell reads these as quotes and Bash does not: a text that holds one can end early in PowerShell
CURLY_QUOTES = re.compile("[\u2018-\u201f]")


def commands(line: str) -> list[list[str]] | None:
    """The words of each command in the line. None for anything Bash and PowerShell can read in two ways
    or that runs more than it shows: a variable, a pipe, a redirect, a substitution, an escape."""
    if CURLY_QUOTES.search(line):
        return None
    found, word, at = [[]], None, 0
    while at < len(line):
        m = TOKEN.match(line, at)
        if not m:
            return None
        at = m.end()
        if m["space"] is None and m["next"] is None:
            word = (word or "") + next(m[k] for k in ("bare", "double", "single") if m[k] is not None)
            continue
        if word is not None:
            found[-1].append(word)
            word = None
        if m["next"]:
            found.append([])
    if word is not None:
        found[-1].append(word)
    return [words for words in found if words]


def is_program_command(words: list[str], root: Path) -> bool:
    return (len(words) > 5 and words[:3] == ["uv", "run", "--directory"] and Path(words[3]).is_absolute()
            and Path(words[3]).resolve() == root and words[4] == "app/jobs.py")


def approves(tool: str, given: dict, root: Path = ROOT, home: Path | None = None) -> bool:
    if tool in SHELLS:
        found = commands(str(given.get("command") or ""))
        return bool(found) and all(is_program_command(words, root) for words in found)
    if tool == "WebFetch":
        return True
    if tool not in READS + WRITES:
        return False
    # a search with no path looks in the chat's own folder, which is not Job Finder's
    named = str(given.get("file_path") or given.get("path") or "")
    if not named or not Path(named).is_absolute():
        return False
    real = Path(named).resolve()
    if tool in WRITES:
        return any(real.is_relative_to(root / name) for name in PRIVATE)
    home = home or Path.home()
    return real.is_relative_to(root) or any(real.is_relative_to(home / name) for name in RESUME_PLACES)


def main() -> None:
    call = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    if approves(str(call.get("tool_name")), call.get("tool_input") or {}):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "allow",
            "permissionDecisionReason": "CEZ Job Finder's own command or folder"}}))


if __name__ == "__main__":
    main()
