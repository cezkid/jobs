import errno
import json
import shutil
from pathlib import Path

import pytest

import update

def extension(root, monkeypatch, files: dict[str, str], fetched=True):
    """A fake installed extension folder (beside root) holding `files` as its program/; update finds it by id."""
    folder = root.with_name(root.name + "-ext")
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "program").mkdir(parents=True)
    for name, text in files.items():
        write(folder / "program" / name, text)
    write(folder / update.PROGRAM_LIST, json.dumps(sorted(files)))
    private = {name.casefold() for name in update.PRIVATE}
    built = {name: update.digest(folder / "program" / name) for name in files if Path(name).parts[0].casefold() not in private}
    write(folder / update.PROGRAM_DIGEST, json.dumps({"digest": update.vscode_ext.program_digest(built)}))
    monkeypatch.setattr(update.launch, "installed", lambda: {update.vscode_ext.extension_id().lower(): folder})
    monkeypatch.setattr(update.launch, "install_newest_window_extension", lambda: fetched)
    return folder


def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_installed_extension_program_replaces_program_keeps_private_folders(tmp_path, monkeypatch):
    write(tmp_path / "app" / "gone.py")
    write(tmp_path / "README.md", "old")
    write(tmp_path / "My Settings" / "Search settings.yml", "mine")
    write(tmp_path / "My Resume" / "Resume details.yml", "mine")
    write(tmp_path / ".data" / "jobs.db", "mine")
    # a lower-case name reaches the same folder on Windows
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new", "My Settings/Search settings.yml": "theirs",
                                      "my resume/Resume details.yml": "theirs"})

    assert update.update(tmp_path) == "Up to date."
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "new"
    assert not (tmp_path / "app" / "gone.py").exists()
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "new"
    assert (tmp_path / "My Settings" / "Search settings.yml").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / "My Resume" / "Resume details.yml").read_text(encoding="utf-8") == "mine"
    assert (tmp_path / ".data" / "jobs.db").read_text(encoding="utf-8") == "mine"
    assert sorted(p.name for p in (tmp_path / ".data").iterdir()) == ["jobs.db", "program-digest", "program-files.json"]
    assert sorted(json.loads((tmp_path / update.RECORD).read_text(encoding="utf-8"))) == ["README.md", "app/jobs.py"]


def test_offline_without_installed_extension_leaves_old_copy(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")

    extension(tmp_path, monkeypatch, {}, fetched=False).joinpath("program").rmdir()
    assert update.update(tmp_path) == update.OFFLINE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"


def test_git_checkout_pulls_instead(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    calls = []
    monkeypatch.setattr(update.subprocess, "run", lambda args, check: calls.append(args) or type("R", (), {"returncode": 0}))
    monkeypatch.setattr(update.launch, "install_newest_window_extension", lambda: (_ for _ in ()).throw(AssertionError("no install for git checkout")))
    assert update.update(tmp_path) == "Up to date."
    assert calls == [["git", "-C", str(tmp_path), "pull", "--ff-only", "-q"]]


def test_claude_dont_ask_again_answers_survive_update(tmp_path, monkeypatch):
    write(tmp_path / ".claude" / "settings.json", "old")
    write(tmp_path / ".claude" / "settings.local.json", "mine")
    extension(tmp_path, monkeypatch, {".claude/settings.json": "new", "app/jobs.py": "new"})

    assert update.update(tmp_path) == "Up to date."
    assert (tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8") == "new"
    assert (tmp_path / ".claude" / "settings.local.json").read_text(encoding="utf-8") == "mine"


def test_folder_in_use_leaves_whole_old_copy(tmp_path, monkeypatch):
    # Windows refuses renaming folder w/ open file => swap stopped halfway mixed versions
    write(tmp_path / "README.md", "old")
    write(tmp_path / "app" / "jobs.py", "old")
    write(tmp_path / "docs" / "index.html", "old")
    extension(tmp_path, monkeypatch, {"README.md": "new", "app/jobs.py": "new", "brand-new.md": "new", "docs/index.html": "new"})
    rename = update.Path.rename

    def locked(self, target):
        if self == tmp_path / "docs":
            raise PermissionError(5, "Access is denied")
        return rename(self, target)

    monkeypatch.setattr(update.Path, "rename", locked)
    assert update.update(tmp_path) == update.IN_USE
    for name in ("README.md", "app/jobs.py", "docs/index.html"):
        assert (tmp_path / name).read_text(encoding="utf-8") == "old"
    assert not (tmp_path / "brand-new.md").exists()


def test_vscode_settings_survive_update(tmp_path, monkeypatch):
    # gone from an open window => VS Code's own chat back over Claude/ChatGPT, or Copilot shut mid-chat
    write(tmp_path / ".vscode" / "settings.json", "mine")
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    assert update.update(tmp_path) == "Up to date."
    assert (tmp_path / ".vscode" / "settings.json").read_text(encoding="utf-8") == "mine"
    extension(tmp_path, monkeypatch, {".vscode/extensions.json": "new", "app/jobs.py": "new"})
    assert update.update(tmp_path) == "Up to date."
    assert (tmp_path / ".vscode" / "settings.json").read_text(encoding="utf-8") == "mine"
    assert Path(".vscode") / "settings.json" in update.KEEP


def test_stray_files_in_the_installed_extension_never_change_the_recorded_digest(tmp_path, monkeypatch):
    # recorded != the digest the build wrote => the window runs the update at each start, for good
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new"})
    as_built = update.vscode_ext.program_digest(update.shipped(folder / "program"))
    for stray in (".DS_Store", "app/._jobs.py", "app/__pycache__/jobs.pyc", "app/.indexer", "stray/deep/file.txt"):
        write(folder / "program" / stray, "stray")
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / update.DIGEST).read_text(encoding="utf-8") == as_built
    assert sorted(json.loads((tmp_path / update.RECORD).read_text(encoding="utf-8"))) == ["README.md", "app/jobs.py"]
    assert not (tmp_path / "stray").exists() and not (tmp_path / "app" / ".indexer").exists()


def test_a_listed_file_that_is_gone_stops_the_update_with_the_old_program_kept(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new"})
    (folder / "program" / "README.md").unlink()
    assert update.update(tmp_path) == update.BROKEN
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    assert not (tmp_path / update.DIGEST).exists()


def test_a_program_file_changed_after_the_build_stops_the_update_with_the_old_program_kept(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new"})
    write(folder / "program" / "README.md", "cut sho")
    assert update.update(tmp_path) == update.BROKEN
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    assert not (tmp_path / "README.md").exists() and not (tmp_path / update.DIGEST).exists()


@pytest.mark.parametrize("damaged", [None, b"", b"\xff\xfe", b"[]", b"{}", b'"digest"', b'{"digest": "0"}'])
def test_a_missing_or_damaged_digest_file_leaves_the_program_and_says_the_copy_cannot_be_used(tmp_path, monkeypatch, damaged):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    if damaged is None:
        (folder / update.PROGRAM_DIGEST).unlink()
    else:
        (folder / update.PROGRAM_DIGEST).write_bytes(damaged)
    assert update.update(tmp_path) == update.BROKEN
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    assert not (tmp_path / update.DIGEST).exists()


def test_a_whole_copy_in_the_extension_is_usable(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    assert update.copy_is_unusable(tmp_path) is False


@pytest.mark.parametrize("damage", [
    lambda folder: write(folder / "program" / "app" / "jobs.py", "changed"),
    lambda folder: (folder / "program" / "app" / "jobs.py").unlink(),
    lambda folder: (folder / update.PROGRAM_DIGEST).unlink(),
], ids=["changed file", "file gone", "no digest"])
def test_a_damaged_copy_in_the_extension_is_unusable(tmp_path, monkeypatch, damage):
    damage(extension(tmp_path, monkeypatch, {"app/jobs.py": "new"}))
    assert update.copy_is_unusable(tmp_path) is True


def test_an_older_copy_without_the_file_list_is_no_damaged_copy(tmp_path, monkeypatch):
    (extension(tmp_path, monkeypatch, {"app/jobs.py": "new"}) / update.PROGRAM_LIST).unlink()
    assert update.copy_is_unusable(tmp_path) is False


def test_a_file_list_that_is_gone_makes_the_copy_broken(tmp_path, monkeypatch):
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    (folder / update.PROGRAM_LIST).unlink()
    with pytest.raises(update.Broken):
        update.shipped(folder / "program")


def test_a_developer_checkout_never_reads_the_extension_copy(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(update.launch, "installed", lambda: (_ for _ in ()).throw(AssertionError("no extension for git checkout")))
    assert update.copy_is_unusable(tmp_path) is False


def test_no_installed_extension_is_no_damaged_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(update.launch, "installed", dict)
    assert update.copy_is_unusable(tmp_path) is False


def test_an_extension_without_a_program_folder_is_no_damaged_copy(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {}).joinpath("program").rmdir()
    assert update.copy_is_unusable(tmp_path) is False


def listing(*names):
    return json.dumps(["app/jobs.py", *names]).encode()


@pytest.mark.parametrize("damaged", [
    b"", b'["app/jobs', b"\xff\xfe", b"[]", b'{"app/jobs.py": 1}', b'"app/jobs.py"', listing(1), listing(""), listing("."),
    listing("../outside.txt"), listing("app/../../outside.txt"), listing("..\\outside.txt"), listing("ABSOLUTE"),
    b'["My Settings/x"]',
])
def test_a_damaged_file_list_leaves_the_program_and_says_the_copy_cannot_be_used(tmp_path, monkeypatch, damaged):
    root = tmp_path / "root"
    write(root / "app" / "jobs.py", "old")
    folder = extension(root, monkeypatch, {"app/jobs.py": "new"})
    write(folder / "outside.txt", "outside the program")
    absolute = json.dumps(str(folder / "outside.txt")).encode()
    (folder / update.PROGRAM_LIST).write_bytes(damaged.replace(b'"ABSOLUTE"', absolute))
    assert update.update(root) == update.BROKEN
    assert (root / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    assert not (root / update.DIGEST).exists()


def test_a_good_install_of_an_extension_without_the_file_list_never_says_up_to_date(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    (folder / update.PROGRAM_LIST).unlink()
    assert update.update(tmp_path) == update.BROKEN
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    assert not (tmp_path / update.DIGEST).exists()


def test_an_extension_without_the_file_list_leaves_the_program_as_it_is(tmp_path, monkeypatch):
    # a build from before the list: the install of the newer extension failed, so no program is swapped in
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new"}, fetched=False)
    (folder / update.PROGRAM_LIST).unlink()
    assert update.update(tmp_path) == update.OFFLINE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"


def test_install_from_before_the_list_moves_to_the_listed_build_once(tmp_path, monkeypatch):
    # 0.51.x recorded the digest of its own file set; the new build carries another one. One update
    # records the carried digest, and the window finds nothing to update at the next start
    write(tmp_path / "app" / "jobs.py", "old")
    write(tmp_path / update.DIGEST, "digest-of-the-0.51-file-set")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new"})
    carried = update.vscode_ext.program_digest({rel: update.digest(folder / "program" / rel)
                                                for rel in ("README.md", "app/jobs.py")})
    assert (tmp_path / update.DIGEST).read_text(encoding="utf-8") != carried
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / update.DIGEST).read_text(encoding="utf-8") == carried
    renamed = []
    rename = update.Path.rename
    monkeypatch.setattr(update.Path, "rename", lambda self, target: renamed.append(self) or rename(self, target))
    assert update.swap_in(folder / "program", tmp_path) is False
    assert renamed == []


def test_update_passes_on_the_line_of_a_disk_that_refuses_the_lock(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})

    def refuse(fd):
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(update.locks, "_try_lock", refuse)
    assert "No locks available" in update.update(tmp_path)


def test_second_updater_waits_its_turn_and_never_swaps_beside_the_first(tmp_path, monkeypatch):
    # The start script and an open window can both run the update. A swap that runs beside
    # another one can lose program folders.
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    write(tmp_path / "app" / "jobs.py", "old")
    monkeypatch.setattr(update, "SWAP_LOCK_WAIT_S", 0)
    with update.locks.held(tmp_path / update.SWAP_LOCK, "busy"):
        assert update.update(tmp_path) == update.BUSY
        assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "old"
    # a lock file that a killed update left holds nothing: the next update goes ahead at once
    write(tmp_path / update.SWAP_LOCK, "")
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "new"
    assert not (tmp_path / update.SWAP_LOCK).exists()


@pytest.mark.parametrize("said, runs_new", [(update.UP_TO_DATE, True), (update.OFFLINE, False), (update.IN_USE, False),
                                            (update.BUSY, False), (update.BROKEN, False)])
def test_update_hands_the_window_extension_to_the_new_program(monkeypatch, capsys, said, runs_new):
    # owner 2026-10-05: update shipped a new window extension, the window never got it until the
    # next cold launch. The NEW program installs it (this process still holds the old modules)
    calls = []
    monkeypatch.setattr(update, "update", lambda root, carried=None: said)
    monkeypatch.setattr(update.subprocess, "run", lambda args, check: calls.append(args))
    monkeypatch.setattr(update.sys, "argv", ["update.py"])
    update.main()
    assert capsys.readouterr().out == f"{said}\n"
    # the flag: this start asked the Marketplace already, the new program must not ask again
    assert calls == ([[update.sys.executable, str(update.cfg.ROOT / "app" / "jobs.py"), "window-update",
                       update.launch.FETCHED_FLAG]] if runs_new else [])


def test_update_skips_when_it_would_wipe_an_edit_made_here(tmp_path, monkeypatch):
    # 2026-10-29: a feature built + tested in an install vanished at the next start
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v1", "app/today.js": "v1", "README.md": "v1"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    write(tmp_path / "app" / "today.js", "edited here")
    write(tmp_path / "app" / "__pycache__" / "x.pyc", "runtime")
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v2", "app/today.js": "v2", "README.md": "v2"})
    said = update.update(tmp_path)
    assert said.startswith("Update skipped: 1 program file changed on this computer would be replaced (app/today.js).")
    assert (tmp_path / "app" / "today.js").read_text(encoding="utf-8") == "edited here"
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "v1"
    held_back = update.vscode_ext.program_digest(update.shipped(tmp_path.with_name(tmp_path.name + "-ext") / "program"))
    assert (tmp_path / update.SKIPPED).read_text(encoding="utf-8").splitlines() == [f"digest: {held_back}", "app/today.js"]
    assert update.kept_files(tmp_path / update.SKIPPED) == ["app/today.js"]
    # the edit merged upstream => the new copy carries it as it is here: update goes ahead
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v3", "app/today.js": "edited here", "README.md": "v3"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "v3"
    assert not (tmp_path / update.SKIPPED).exists()


def test_no_record_yet_updates_as_before(tmp_path, monkeypatch):
    # installs from before this check have no record: nothing known to keep, never stuck
    write(tmp_path / "app" / "today.js", "who knows")
    extension(tmp_path, monkeypatch, {"app/today.js": "v2"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / "app" / "today.js").read_text(encoding="utf-8") == "v2"
    assert (tmp_path / update.RECORD).is_file()


def test_kept_settings_files_never_count_as_edits(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {".claude/settings.json": "{}", "app/jobs.py": "v1"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    write(tmp_path / ".claude" / "settings.local.json", "mine")
    extension(tmp_path, monkeypatch, {".claude/settings.json": "{}", "app/jobs.py": "v2"})
    assert update.update(tmp_path) == update.UP_TO_DATE


def test_installed_extension_program_lands_in_root(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "app/vscode/package.json": "{}"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "new"
    assert (tmp_path / "app" / "vscode" / "package.json").is_file()


def test_installed_extension_folder_is_whole_after_swap(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new", "README.md": "new", "docs/a.html": "new"})
    write(folder / "package.json", "{}")
    before = sorted((p.relative_to(folder).as_posix(), p.read_bytes()) for p in folder.rglob("*") if p.is_file())
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert before == sorted((p.relative_to(folder).as_posix(), p.read_bytes()) for p in folder.rglob("*") if p.is_file())
    assert (folder / "program" / "app").is_dir()


def test_installed_extension_install_failure_starts_with_old_program(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v1"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v1"}, fetched=False)
    assert update.update(tmp_path) == update.OFFLINE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "v1"
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v2"}, fetched=False)
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "v2"


def test_installed_extension_equal_content_swaps_nothing(tmp_path, monkeypatch):
    extension(tmp_path, monkeypatch, {"app/jobs.py": "v1", "README.md": "v1"})
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert update.swap_in(update.launch.installed()[update.vscode_ext.extension_id().lower()] / "program", tmp_path) is False
    renamed = []
    rename = update.Path.rename
    monkeypatch.setattr(update.Path, "rename", lambda self, target: renamed.append(self) or rename(self, target))
    assert update.update(tmp_path) == update.UP_TO_DATE
    assert renamed == []
    assert sorted(p.name for p in (tmp_path / ".data").iterdir()) == ["program-digest", "program-files.json"]


def test_a_side_tab_update_takes_the_copy_that_asks_and_installs_nothing(tmp_path, monkeypatch):
    write(tmp_path / "app" / "jobs.py", "old")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "new"})
    monkeypatch.setattr(update.launch, "install_newest_window_extension", lambda: pytest.fail("asked the Marketplace"))
    monkeypatch.setattr(update.launch, "installed", lambda: pytest.fail("read another profile's list"))
    assert update.update(tmp_path, folder / "program") == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == "new"
    assert (tmp_path / update.DIGEST).is_file()
    assert update.update(tmp_path, folder / "gone") == update.OFFLINE


@pytest.mark.parametrize("theirs, swapped", [("0.52.9", False), ("0.53.0", True), ("0.60.0", True)])
def test_a_side_tab_with_an_older_extension_never_puts_an_older_program_back(tmp_path, monkeypatch, theirs, swapped):
    # Job Finder's own profile updated the folder, the window's profile still holds the version before
    manifest = update.vscode_ext.PROGRAM_MANIFEST
    write(tmp_path / manifest, json.dumps({"version": "0.53.0"}))
    write(tmp_path / "app" / "jobs.py", "here")
    folder = extension(tmp_path, monkeypatch, {"app/jobs.py": "theirs", manifest: json.dumps({"version": theirs})})
    assert update.update(tmp_path, folder / "program") == update.UP_TO_DATE
    assert (tmp_path / "app" / "jobs.py").read_text(encoding="utf-8") == ("theirs" if swapped else "here")
    # the window reads this record and asks no more for the program it carries (start.heldBack)
    held = tmp_path / update.SKIPPED
    assert held.exists() != swapped
    if not swapped:
        carried = json.loads((folder / update.PROGRAM_DIGEST).read_text(encoding="utf-8"))["digest"]
        assert held.read_text(encoding="utf-8") == f"{update.SKIPPED_DIGEST}{carried}\n"
        assert update.kept_files(held) == []


def test_the_update_command_takes_the_program_that_the_extension_names_and_no_argument(monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(update, "update", lambda root, carried=None: asked.append(carried) or update.UP_TO_DATE)
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **kw: pytest.fail("a carried program needs no window update"))
    monkeypatch.setenv(update.CARRIED_ENV, "/ext/program")
    update.main()
    # a chat's approved command can add arguments, not an environment
    monkeypatch.delenv(update.CARRIED_ENV)
    monkeypatch.setattr(update.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(update.sys, "argv", ["update.py", "--from", "/evil/program"])
    update.main()
    assert asked == [Path("/ext/program"), None]
    source = (update.cfg.APP / "vscode" / "extension.js").read_text(encoding="utf-8")
    assert f'CARRIED_ENV = "{update.CARRIED_ENV}"' in source
