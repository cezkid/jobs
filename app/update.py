import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

import cfg
import launch
import locks
import vscode_ext

# gitignored => never in the program folder; swap must never touch them either
PRIVATE = {*cfg.PRIVATE_DIRS, ".data", ".venv"}
# user's own files inside program folder => carried into new copy: Claude's "don't ask again"
# answers; this user's VS Code settings (app/workspace.py) - gone from an open window, VS Code's
# own chat comes back over Claude/ChatGPT, or Copilot's shuts mid-chat
KEEP = (Path(".claude") / "settings.local.json", Path(".vscode") / "settings.json")
OFFLINE = "Could not check for updates; continuing."
IN_USE = "Could not update now (a program file is open); continuing with this version."
UP_TO_DATE = "Up to date."
BROKEN = "Could not update now (the downloaded copy cannot be used); continuing with this version."
KEPT = ("Update skipped: {n} program {files} changed on this computer would be replaced ({first}). "
        "Send the change to the maintainer, or ask your AI to undo it, and the next start updates.")
# each shipped file's hash as last swapped in: a file differing from it AND from the new copy = an edit made
# here that the swap would wipe (2026-10-29: a Today feature built + tested in an install vanished at the next
# start; AGENTS.md "leave fix local" lost the same way). Runtime files (not in the program) never count
RECORD = Path(".data") / "program-files.json"
# skipped => its files, one per line, for `jobs.py doctor` (the start script's own line goes unseen); gone once updated
SKIPPED = Path(".data") / "update-skipped"
# first line of SKIPPED: the program the update held back; the window tries that one no more (start.js)
SKIPPED_DIGEST = "digest: "
# digest of the file set as last swapped in: the window extension compares it with the one it carries
DIGEST = Path(".data") / "program-digest"
# The start script and an open window can both update. One swap runs at a time.
SWAP_LOCK = Path(".data") / "update.lock"
SWAP_LOCK_WAIT_S = 120
BUSY = "Another update is running; continuing."
# app/vscode/extension.js passes its own program folder after it
CARRIED_ENV = "JOBS_CARRIED_PROGRAM"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


PROGRAM_LIST = Path(vscode_ext.LIST_FILE).name
PROGRAM_DIGEST = Path(vscode_ext.DIGEST_FILE).name


def has_list(program: Path) -> bool:
    return (program.parent / PROGRAM_LIST).is_file()


class Broken(Exception):
    """The extension's copy of the program can't be swapped in: its file list, digest or a listed file."""


def stays_inside(name: object) -> bool:
    """A relative path that stays in its folder, by Windows rules (both separators, drive letters)."""
    if not isinstance(name, str):
        return False
    path = PureWindowsPath(name)
    return bool(path.parts) and not path.anchor and ".." not in path.parts


def listed(program: Path) -> list[str]:
    """The paths the build put in `program`, private ones left out; a stray file beside them is no program file."""
    try:
        names = json.loads((program.parent / PROGRAM_LIST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as damaged:
        raise Broken from damaged
    if not (isinstance(names, list) and all(map(stays_inside, names))):
        raise Broken
    private = {folder.casefold() for folder in PRIVATE}
    program_files = [name for name in names if PureWindowsPath(name).parts[0].casefold() not in private]
    if not program_files:
        raise Broken
    return program_files


def shipped(program: Path) -> dict[str, str]:
    """Hash of every file the swap puts in place, by its path in root.
    Broken when a listed file is gone or the files do not give the digest the build wrote."""
    files = sorted(listed(program))
    if not all((program / rel).is_file() for rel in files):
        raise Broken
    hashes = {rel: digest(program / rel) for rel in files}
    try:
        built = json.loads((program.parent / PROGRAM_DIGEST).read_text(encoding="utf-8"))["digest"]
    except (OSError, ValueError, KeyError, TypeError) as damaged:
        raise Broken from damaged
    if built != vscode_ext.program_digest(hashes):
        raise Broken
    return hashes


def copy_is_unusable(root: Path) -> bool:
    """True when the installed extension's copy of the program can't be swapped in. It only reads."""
    if (root / ".git").exists():
        return False
    folder = launch.installed().get(vscode_ext.extension_id().lower())
    if folder is None or not (folder / "program").is_dir():
        return False
    if not has_list(folder / "program"):
        return False  # an older build carries no list: that copy is old, not damaged
    try:
        shipped(folder / "program")
    except Broken:
        return True
    return False


def local_edits(root: Path, new: dict[str, str]) -> list[str]:
    """Files changed here since the last swap that the new copy doesn't carry as they are now. No record
    (first update w/ this check) => none known."""
    try:
        was = json.loads((root / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for rel, h in was.items():
        here = root / rel
        if here.is_file() and Path(rel) not in KEEP:
            now = digest(here)
            if now != h and now != new.get(rel):
                out.append(rel)
    return out


class Kept(Exception):
    def __init__(self, files: list[str], digest: str):
        self.files, self.digest = files, digest


def kept_files(skipped: Path) -> list[str]:
    """The changed files SKIPPED names, none when it holds back an older program; OSError when there is no such file."""
    lines = skipped.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith(SKIPPED_DIGEST)]


def swap_in(program: Path, root: Path) -> bool:
    """Put `program` (a folder the swap only reads) into root. False when it already is the swapped copy."""
    files = shipped(program)
    digest_text = vscode_ext.program_digest(files)
    try:
        if json.loads((root / RECORD).read_text(encoding="utf-8")) == files:
            (root / DIGEST).write_text(digest_text, encoding="utf-8")
            return False
    except (OSError, ValueError):
        pass
    edits = local_edits(root, files)
    if edits:
        raise Kept(edits, digest_text)
    # staged copy => the swap renames entries of it, the installed extension stays whole
    staging = root / ".data"
    staging.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging, ignore_cleanup_errors=True) as tmp:
        src = Path(tmp) / "new"
        for rel in files:
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(program / rel, src / rel)
        for keep in KEEP:
            # folder absent from the program (.vscode is never shipped) => swap leaves it alone, file and all
            if (root / keep).is_file() and (src / keep.parent).is_dir():
                shutil.copy2(root / keep, src / keep)
        trash = Path(tmp) / "old"
        trash.mkdir()
        moved_out, moved_in = [], []
        try:
            # whole top-level entries replaced => files deleted upstream vanish here too
            for new in sorted(src.iterdir()):
                old = root / new.name
                if old.exists():
                    old.rename(trash / new.name)
                    moved_out.append(new.name)
                new.rename(old)
                moved_in.append(new.name)
        except OSError:
            # Windows refuses renaming folder w/ open file (antivirus scan, editor) => half-swapped
            # copy mixes versions or loses app/ => every entry goes back
            for name in reversed(moved_in):
                (root / name).rename(src / name)
            for name in reversed(moved_out):
                (trash / name).rename(root / name)
            raise
    (root / RECORD).write_text(json.dumps(files, indent=0, sort_keys=True), encoding="utf-8")
    (root / DIGEST).write_text(digest_text, encoding="utf-8")
    (root / SKIPPED).unlink(missing_ok=True)
    return True


def is_older(program: Path, root: Path) -> bool:
    """True when `program` is a build from before the one in root: another VS Code profile can hold an older
    extension than the one that updated root last."""
    def version(folder: Path) -> tuple[int, ...] | None:
        try:
            return launch.version_tuple(json.loads((folder / vscode_ext.PROGRAM_MANIFEST).read_text(encoding="utf-8")).get("version"))
        except (OSError, ValueError, AttributeError):
            return None
    theirs, mine = version(program), version(root)
    return bool(theirs and mine and theirs < mine)


def hold_back(digest_text: str, root: Path) -> None:
    """The window asks no more for this program; a record that names changed files stays."""
    try:
        if kept_files(root / SKIPPED):
            return
    except OSError:
        pass
    (root / SKIPPED).write_text(SKIPPED_DIGEST + digest_text + "\n", encoding="utf-8")


def update(root: Path, carried: Path | None = None) -> str:
    """The newest program into root. carried = the program folder inside the extension copy that asks: that one is
    taken as it is, with no download and no install."""
    if (root / ".git").exists():
        pulled = subprocess.run(["git", "-C", str(root), "pull", "--ff-only", "-q"], check=False)
        return UP_TO_DATE if pulled.returncode == 0 else OFFLINE
    fetched = launch.install_newest_window_extension() if carried is None else carried.is_dir()
    try:
        with locks.held(root / SWAP_LOCK, BUSY, SWAP_LOCK_WAIT_S):
            # read under the lock: another start's install can move the extension to a new folder
            folder = launch.installed().get(vscode_ext.extension_id().lower()) if carried is None else carried.parent
            swapped = False
            if carried is not None and is_older(carried, root):
                hold_back(vscode_ext.program_digest(shipped(carried)), root)
                return UP_TO_DATE
            if folder is not None and (folder / "program").is_dir():
                if has_list(folder / "program"):
                    swapped = swap_in(folder / "program", root)
                elif fetched:
                    raise Broken
    except SystemExit as stop:
        return str(stop.code)
    except Kept as kept:
        (root / SKIPPED).write_text("\n".join([SKIPPED_DIGEST + kept.digest, *kept.files]) + "\n", encoding="utf-8")
        n = len(kept.files)
        return KEPT.format(n=n, files="file" if n == 1 else "files", first=", ".join(kept.files[:3]) + (" ..." if n > 3 else ""))
    except Broken:
        return BROKEN
    except OSError:
        return IN_USE
    return UP_TO_DATE if fetched or swapped else OFFLINE


def main() -> None:
    named = os.environ.get(CARRIED_ENV)
    carried = Path(named) if named else None
    said = update(cfg.ROOT, carried)
    print(said)
    if said == UP_TO_DATE and carried is None:
        # new window extension into the profile now, by the NEW program (this process still holds
        # the old modules); an open window on the old one gets a plain restart line
        subprocess.run([sys.executable, str(cfg.ROOT / "app" / "jobs.py"), "window-update", launch.FETCHED_FLAG], check=False)


if __name__ == "__main__":
    main()
