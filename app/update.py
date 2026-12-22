import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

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


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shipped(src: Path) -> dict[str, str]:
    """Hash of every file the swap would put in place, by its path in root."""
    return {p.relative_to(src).as_posix(): digest(p) for p in sorted(src.rglob("*"))
            if p.is_file() and p.relative_to(src).parts[0] not in PRIVATE}


def carried_digest(program: Path) -> str | None:
    """The digest the build wrote beside `program`: the window compares DIGEST with that one, so a
    stray file in the installed folder (.DS_Store) must not change what the swap records."""
    try:
        return str(json.loads((program.parent / Path(vscode_ext.DIGEST_FILE).name).read_text(encoding="utf-8"))["digest"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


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
    """The files SKIPPED names; OSError when no update is held back."""
    lines = skipped.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith(SKIPPED_DIGEST)]


def swap_in(program: Path, root: Path) -> bool:
    """Put `program` (a folder the swap only reads) into root. False when it already is the swapped copy."""
    files = shipped(program)
    digest_text = carried_digest(program) or vscode_ext.program_digest(files)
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
        shutil.copytree(program, src)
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
                if new.name in PRIVATE:
                    continue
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


def update(root: Path) -> str:
    if (root / ".git").exists():
        pulled = subprocess.run(["git", "-C", str(root), "pull", "--ff-only", "-q"], check=False)
        return UP_TO_DATE if pulled.returncode == 0 else OFFLINE
    fetched = launch.install_newest_window_extension()
    try:
        with locks.held(root / SWAP_LOCK, BUSY, SWAP_LOCK_WAIT_S):
            # read under the lock: another start's install can move the extension to a new folder
            folder = launch.installed().get(vscode_ext.extension_id().lower())
            swapped = folder is not None and (folder / "program").is_dir() and swap_in(folder / "program", root)
    except SystemExit:
        return BUSY
    except Kept as kept:
        (root / SKIPPED).write_text("\n".join([SKIPPED_DIGEST + kept.digest, *kept.files]) + "\n", encoding="utf-8")
        n = len(kept.files)
        return KEPT.format(n=n, files="file" if n == 1 else "files", first=", ".join(kept.files[:3]) + (" ..." if n > 3 else ""))
    except OSError:
        return IN_USE
    return UP_TO_DATE if fetched or swapped else OFFLINE


def main() -> None:
    said = update(cfg.ROOT)
    print(said)
    if said == UP_TO_DATE:
        # new window extension into the profile now, by the NEW program (this process still holds
        # the old modules); an open window on the old one gets a plain restart line
        subprocess.run([sys.executable, str(cfg.ROOT / "app" / "jobs.py"), "window-update", launch.FETCHED_FLAG], check=False)


if __name__ == "__main__":
    main()
