"""An install from the last zip-updater release moves to the extension-carried program."""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import types
import zipfile
from pathlib import Path

import pytest

import cfg
import update
import vscode_ext

OLD_COMMIT = "8b353ed7fdbe15d62f621128d3296afecc51dac6"
WINDOW_ID = "cez.job-finder"
RETIRED_ID = "cez-job-finder.window"
PROFILE = "cez-job-finder"
CODE_LOG_ENV = "BRIDGE_CODE_LOG"
PROFILE_LIST_ENV = "BRIDGE_PROFILE_LIST"
NEW_ENTRY_ENV = "BRIDGE_NEW_ENTRY"
CHILD_TIMEOUT_S = 120
PRIVATE_MARKERS = {
    "My Resume/Resume details.yml": "my resume",
    "My Settings/Search settings.yml": "my search",
    "My Jobs/1 To apply/3 - Acme - Analyst/Check before sending.md": "my job",
    ".data/jobs.db": "my db",
}


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(cfg.ROOT), *args], capture_output=True, check=True).stdout


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tar_files(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def lay_out(base: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        target = base / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def load_old_updater() -> types.ModuleType:
    spec = importlib.util.spec_from_loader("old_update", loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(git("show", f"{OLD_COMMIT}:app/update.py").decode("utf-8"), "old_update.py", "exec"), module.__dict__)
    return module


RECORDER = """import json, os, sys
from pathlib import Path
args = sys.argv[1:]
open(os.environ["{log}"], "a", encoding="utf-8").write(json.dumps(args) + "\\n")
listing = Path(os.environ["{listing}"])
entries = json.loads(listing.read_text(encoding="utf-8"))
for flag, name in zip(args, args[1:]):
    if flag == "--install-extension" and name == "{window}" and not any(e["identifier"]["id"] == name for e in entries):
        entries.append(json.loads(os.environ["{entry}"]))
    if flag == "--uninstall-extension" and "--profile" in args:
        entries = [e for e in entries if e["identifier"]["id"] != name]
listing.write_text(json.dumps(entries), encoding="utf-8")
"""


def install_fake_code(bin_dir: Path) -> Path:
    """A `code` on PATH that appends its arguments, as JSON, one call per line, and keeps the profile's
    extension list as VS Code does: an install of the window id lists it, an uninstall takes its id out."""
    bin_dir.mkdir()
    recorder = bin_dir / "record.py"
    recorder.write_text(RECORDER.format(log=CODE_LOG_ENV, listing=PROFILE_LIST_ENV, window=WINDOW_ID, entry=NEW_ENTRY_ENV),
                        encoding="utf-8")
    if sys.platform == "win32":
        (bin_dir / "code.cmd").write_text(f'@"{sys.executable}" "{recorder}" %*\n', encoding="utf-8")
    else:
        launcher = bin_dir / "code"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{recorder}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    return bin_dir


def child_env(root: Path, scratch: Path, bin_dir: Path, log: Path, new_entry: dict) -> dict[str, str]:
    env = {**os.environ, "JOBS_VSCODE_DIR": str(scratch), CODE_LOG_ENV: str(log),
           PROFILE_LIST_ENV: str(scratch / "data" / "User" / "profiles" / PROFILE / "extensions.json"),
           NEW_ENTRY_ENV: json.dumps(new_entry), "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
    env.pop("JOBS_PRIVATE_ROOT", None)
    return env


def run_jobs(root: Path, env: dict[str, str], command: str) -> str:
    done = subprocess.run([sys.executable, str(root / "app" / "jobs.py"), command], cwd=root, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=CHILD_TIMEOUT_S)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def code_calls(log: Path) -> list[list[str]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def installs_by_id(log: Path) -> list[list[str]]:
    return [c for c in code_calls(log) if "--install-extension" in c and "--force" in c
            and c[c.index("--install-extension") + 1] == WINDOW_ID]


def uninstalls(log: Path) -> list[list[str]]:
    return [c for c in code_calls(log) if "--uninstall-extension" in c]


def listing_entry(folder: Path, version: str, extension: str = WINDOW_ID) -> dict:
    return {"identifier": {"id": extension}, "version": version, "relativeLocation": folder.name,
            "metadata": {"pinned": True, "isMachineScoped": True}}


def test_old_install_moves_to_the_extension_carried_program(tmp_path):
    try:
        git("cat-file", "-e", f"{OLD_COMMIT}^{{commit}}")
    except subprocess.CalledProcessError:
        pytest.skip(f"commit {OLD_COMMIT[:7]} (the last zip-updater release) is not in this clone")
    head_files = tar_files(git("archive", "--format=tar", "HEAD"))
    version = vscode_ext.manifest()["version"]

    root, scratch = tmp_path / "jobs", tmp_path / "scratch"
    lay_out(root, tar_files(git("archive", "--format=tar", OLD_COMMIT)))
    for rel, text in PRIVATE_MARKERS.items():
        write(root / rel, text)
    old = load_old_updater()
    (root / old.RECORD).write_text(json.dumps(old.shipped(root), sort_keys=True), encoding="utf-8")

    # VS Code state of an old install: the local vsix pinned in the profile, the old sync-ignore entry
    old_folder = scratch / "ext" / f"{RETIRED_ID}-0.1.0"
    write(old_folder / "package.json", json.dumps({"version": "0.1.0"}))
    profile_list = scratch / "data" / "User" / "profiles" / PROFILE / "extensions.json"
    write(profile_list, json.dumps([listing_entry(old_folder, "0.1.0", RETIRED_ID)]))
    write(scratch / "data" / "User" / "globalStorage" / "storage.json",
          json.dumps({"userDataProfiles": [{"name": cfg.NAME, "location": PROFILE}]}))
    settings = scratch / "data" / "User" / "settings.json"
    write(settings, json.dumps({"settingsSync.ignoredExtensions": [RETIRED_ID]}))
    settings_before = settings.read_bytes()

    # step 1: the old updater swaps in the new program from a main.zip-shaped download
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in head_files.items():
            z.writestr(f"jobs-main/{name}", data)
    old.swap_in(buffer.getvalue(), root)
    assert (root / "app" / "update.py").read_bytes() == head_files["app/update.py"]
    for rel, text in PRIVATE_MARKERS.items():
        assert (root / rel).read_text(encoding="utf-8") == text

    # step 2: the new program, in a child process, installs the window extension by id; the install lists
    # it beside the old add-on, so the old one leaves that profile after the install call
    new_folder = scratch / "ext" / f"{WINDOW_ID}-{version}"
    new_files = {**head_files, "app/bridge-next.txt": b"new in this release"}
    lay_out(new_folder / "program", new_files)
    write(new_folder / "package.json", json.dumps({"version": version}))
    write(new_folder / update.PROGRAM_LIST, json.dumps(sorted(new_files)))
    built = vscode_ext.program_digest({rel: update.digest(new_folder / "program" / rel) for rel in new_files})
    write(new_folder / update.PROGRAM_DIGEST, json.dumps({"digest": built}))
    log = tmp_path / "code-calls.jsonl"
    env = child_env(root, scratch, install_fake_code(tmp_path / "bin"), log, listing_entry(new_folder, version))
    run_jobs(root, env, "window-update")
    calls = code_calls(log)
    assert installs_by_id(log), calls
    assert all("--user-data-dir" in c and "--extensions-dir" in c for c in calls)
    assert [c[-4:] for c in uninstalls(log)] == [["--profile", cfg.NAME, "--uninstall-extension", RETIRED_ID]], calls
    assert calls.index(installs_by_id(log)[0]) < calls.index(uninstalls(log)[0])

    # step 3: the install is the extension at this version; its program is the one in the folder, plus one new
    # file. The old add-on is already gone from the list, so no second uninstall.
    log.unlink()
    out = run_jobs(root, env, "update")
    assert out.splitlines()[0] == update.UP_TO_DATE, out
    assert installs_by_id(log), code_calls(log)
    assert not uninstalls(log), code_calls(log)
    assert (root / "app" / "bridge-next.txt").read_bytes() == b"new in this release"
    for rel, text in PRIVATE_MARKERS.items():
        assert (root / rel).read_text(encoding="utf-8") == text
    record = json.loads((root / update.RECORD).read_text(encoding="utf-8"))
    assert record == update.shipped(new_folder / "program")
    assert all(update.digest(root / rel) == h for rel, h in record.items())
    assert not (root / update.SKIPPED).exists()
    assert settings.read_bytes() == settings_before
