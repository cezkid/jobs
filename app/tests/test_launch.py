import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import unquote

import pytest

import autorun
import cfg
import launch
import shortcut
import vscode_ext
import notify
from conftest import use_private

FIXTURES = Path(__file__).parent / "fixtures"
DONE = type("Done", (), {"returncode": 0})  # subprocess.run result of a code call that worked


def test_launch_creates_private_folders_on_fresh_install(tmp_path, monkeypatch):
    # fresh install ships none of them => START HERE.md promised a file list the user never saw
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "has_claude", lambda: False)
    monkeypatch.setattr(launch, "chosen_ai", lambda: None)
    monkeypatch.setattr(launch, "write_workspace", lambda choice: None)
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: True)
    monkeypatch.setattr(launch, "ensure_yaml_checker", lambda: None)
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    monkeypatch.setattr(launch, "ensure_mac_icon", lambda: None)
    monkeypatch.setattr(launch, "ensure_profile", lambda: True)
    monkeypatch.setattr(launch, "code", lambda args, quiet=False: None)
    monkeypatch.setattr(launch.time, "sleep", lambda s: None)
    monkeypatch.setattr(launch, "first_page", lambda: launch.START_PAGE)
    launch.main()
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.startswith(".")) == ["My Jobs", "My Resume", "My Settings"]
    launch.main()  # second launch leaves what is already there alone


def launch_calls(tmp_path, monkeypatch, running: bool) -> list:
    calls = []
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "has_claude", lambda: True)
    monkeypatch.setattr(launch, "ensure_claude_trust", lambda: None)
    monkeypatch.setattr(launch, "ensure_chat_sidebar", lambda: None)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch, "write_workspace", lambda choice: calls.append(("workspace", choice)))
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: True)
    monkeypatch.setattr(launch, "ensure_yaml_checker", lambda: None)
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    monkeypatch.setattr(launch, "ensure_mac_icon", lambda: None)
    monkeypatch.setattr(launch, "ensure_profile", lambda: True)
    monkeypatch.setattr(launch, "ensure_folder_trusted", lambda: None)
    monkeypatch.setattr(launch, "ensure_sign_in_sites_trusted", lambda: None)
    monkeypatch.setattr(launch, "vscode_running", lambda: running)
    monkeypatch.setattr(launch, "code", lambda args, quiet=False: calls.append(args))
    monkeypatch.setattr(launch.time, "sleep", lambda s: calls.append(("sleep", s)))
    monkeypatch.setattr(launch, "first_page", lambda: tmp_path / "Today.md")
    launch.main()
    return calls


def ready_after_launch(tmp_path, monkeypatch, running=False, current=True, code=lambda args, quiet=False: 0) -> bool:
    """main() w/ every machine step stubbed; True = the launcher wrote the splash's ready signal."""
    for name in ("ensure_claude_trust", "ensure_chat_sidebar", "ensure_yaml_checker", "ensure_mac_icon",
                 "ensure_folder_trusted", "ensure_sign_in_sites_trusted", "ensure_quiet_vscode",
                 "ensure_schedule"):
        monkeypatch.setattr(launch, name, lambda: None)
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "has_claude", lambda: True)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch, "write_workspace", lambda choice: None)
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: True)
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    monkeypatch.setattr(launch, "ensure_profile", lambda: True)
    monkeypatch.setattr(launch, "vscode_running", lambda: running)
    monkeypatch.setattr(launch, "window_extension_current", lambda: current)
    monkeypatch.setattr(launch, "code", code)
    monkeypatch.setattr(launch, "first_page", lambda: tmp_path / "Today.md")
    launch.main()
    return (tmp_path / ".data" / launch.READY_MARKER).exists()


def test_cold_launch_leaves_the_ready_signal_to_the_window(tmp_path, monkeypatch):
    # a cold start returns as VS Code starts: written here, the loading splash would close seconds
    # before the window is up => blank screen again
    assert not ready_after_launch(tmp_path, monkeypatch)


def test_launch_with_window_open_signals_ready_after_both_calls(tmp_path, monkeypatch):
    # extension already started => it writes nothing more; w/o this the splash sits over the open
    # window until its cap
    seen = []

    def code(args, quiet=False):
        seen.append((len(args), (tmp_path / ".data" / launch.READY_MARKER).exists()))
        return 0
    assert ready_after_launch(tmp_path, monkeypatch, running=True, code=code)
    assert seen == [(2, False), (3, False)]  # folder, then folder + page: signal only after both


def test_cold_launch_signals_ready_when_the_window_lacks_this_release(tmp_path, monkeypatch):
    # install failed or an older copy stayed => nothing in the window writes the signal
    assert ready_after_launch(tmp_path, monkeypatch, current=False)


def test_cold_launch_signals_ready_when_vscode_fails_to_open(tmp_path, monkeypatch):
    assert ready_after_launch(tmp_path, monkeypatch, code=lambda args, quiet=False: 1)


@pytest.mark.parametrize("error", [RuntimeError("boom"), SystemExit("VS Code not found"), KeyboardInterrupt()])
def test_failed_launch_signals_ready_and_still_fails(tmp_path, monkeypatch, error):
    # VS Code not found is a SystemExit: caught as Exception only, the splash would stay 45 s
    # over the error the user has to read
    def code(args, quiet=False):
        raise error
    with pytest.raises(type(error)):
        ready_after_launch(tmp_path, monkeypatch, code=code)
    assert (tmp_path / ".data" / launch.READY_MARKER).exists()


def test_ready_signal_never_written_on_every_exit():
    # a `finally` would cover the cold start too (see test_cold_launch_leaves_the_ready_signal_to_the_window)
    source = Path(launch.__file__).read_text(encoding="utf-8")
    assert not re.search(r"finally:\s*(#[^\n]*\s*)*mark_ready", source)
    assert source.count("mark_ready()") == 3  # failed launch, no window / old extension, window already open


def test_window_extension_current_reads_the_profiles_copy(monkeypatch):
    version = vscode_ext.manifest()["version"]
    monkeypatch.setattr(launch, "installed_version", lambda name: version)
    assert launch.window_extension_current()
    monkeypatch.setattr(launch, "installed_version", lambda name: "0.0.1")
    assert not launch.window_extension_current()
    monkeypatch.setattr(launch, "installed_version", lambda name: None)
    assert not launch.window_extension_current()


def test_cold_launch_opens_folder_once_and_leaves_the_page_to_the_window(tmp_path, monkeypatch):
    # page named w/ the folder on a cold start opened as plain text; the old fix waited 6 s first.
    # No vscode://...claude link either: it opens chat as a tab over START HERE
    calls = launch_calls(tmp_path, monkeypatch, running=False)
    window = ["--disable-workspace-trust", str(tmp_path)]
    assert calls == [("workspace", "claude"), window]
    assert (tmp_path / ".data" / launch.START_MARKER).read_text(encoding="utf-8") == "Today.md\n"
    assert (tmp_path / ".data" / launch.LAUNCH_STAMP).exists()


def test_launch_with_window_open_brings_the_page_forward_at_once(tmp_path, monkeypatch):
    # double-click on the Desktop icon w/ the window open must still show Today, w/o a 6 s wait;
    # a marker left over would open the page again at the next cold start
    (tmp_path / ".data").mkdir()
    (tmp_path / ".data" / launch.START_MARKER).write_text("START HERE.md\n", encoding="utf-8")
    calls = launch_calls(tmp_path, monkeypatch, running=True)
    window = ["--disable-workspace-trust", str(tmp_path)]
    assert calls == [("workspace", "claude"), window, [*window, str(tmp_path / "Today.md")]]
    assert not (tmp_path / ".data" / launch.START_MARKER).exists()
    assert (tmp_path / ".data" / launch.LAUNCH_STAMP).exists()


def test_launcher_has_no_fixed_wait_for_the_page():
    # the 6 s pause before the page came back => every launch slow again
    assert "sleep" not in Path(launch.__file__).read_text(encoding="utf-8")
    assert not hasattr(launch, "START_PAGE_DELAY_S")


def test_launcher_and_window_rebuild_today_through_one_entry(tmp_path, monkeypatch):
    # two different rebuilds => job folders filed by one, not the other, or both on today.lock
    settings, page = tmp_path / "Search settings.yml", tmp_path / "Today.md"
    settings.write_text("", encoding="utf-8")
    monkeypatch.setattr(launch.cfg, "load", lambda path: {})
    import today
    monkeypatch.setattr(today, "refresh", lambda config, to: (to.write_text("# Today\n", encoding="utf-8"), to)[1])
    assert launch.first_page(settings, page) == page
    js = (cfg.APP / "vscode" / "extension.js").read_text(encoding="utf-8")
    assert '["run", "app/jobs.py", "today", "--refresh"]' in js


def test_first_run_opens_start_here_then_today(tmp_path, monkeypatch):
    # returning users landed on "type set me up" every launch, weeks after setting up
    settings, page = tmp_path / "Search settings.yml", tmp_path / "Today.md"
    written = []

    def write(config, to):
        written.append(to)
        to.write_text("# Today\n", encoding="utf-8")
        return to
    monkeypatch.setattr(launch.cfg, "load", lambda path: {})
    import today
    monkeypatch.setattr(today, "write", write)
    assert launch.first_page(settings, page) == launch.START_PAGE and written == []
    settings.write_text("", encoding="utf-8")
    # rebuilt at launch => never last week's page
    assert launch.first_page(settings, page) == page and written == [page]


def test_launch_files_job_folders_before_building_today(tmp_path, monkeypatch):
    # a folder moved by hand, or one a file kept from moving last time, is back in its stage
    # before the page that points at it is written
    settings, page = tmp_path / "Search settings.yml", tmp_path / "Today.md"
    settings.write_text("", encoding="utf-8")
    calls = []
    monkeypatch.setattr(launch.cfg, "load", lambda path: {})
    import status
    import today
    monkeypatch.setattr(status, "sort_jobs", lambda config: calls.append("sort"))
    monkeypatch.setattr(today, "write", lambda config, to: calls.append("today") or to)
    assert launch.first_page(settings, page) == page and calls == ["sort", "today"]


def test_job_folders_that_fail_to_file_never_stop_the_page(tmp_path, monkeypatch):
    settings, page = tmp_path / "Search settings.yml", tmp_path / "Today.md"
    settings.write_text("", encoding="utf-8")
    monkeypatch.setattr(launch.cfg, "load", lambda path: {})
    import status
    import today
    for failure in (OSError("file in use"), SystemExit("another chat is moving job folders")):
        def broken(config, failure=failure):
            raise failure
        monkeypatch.setattr(status, "sort_jobs", broken)
        monkeypatch.setattr(today, "write", lambda config, to: to)
        assert launch.first_page(settings, page) == page


def test_today_page_that_fails_never_stops_the_launch(tmp_path, monkeypatch):
    settings, page = tmp_path / "Search settings.yml", tmp_path / "Today.md"
    settings.write_text("", encoding="utf-8")

    def broken(config, to):
        raise SystemExit("another chat is updating the Today page - try again in a minute")
    monkeypatch.setattr(launch.cfg, "load", lambda path: {})
    import today
    monkeypatch.setattr(today, "write", broken)
    assert launch.first_page(settings, page) == launch.START_PAGE  # no page yet => setup steps
    page.write_text("# Today\n", encoding="utf-8")
    assert launch.first_page(settings, page) == page  # last page beats setup steps


def test_start_here_content_still_reachable_from_today():
    # START HERE trimmed to first-run steps: what it said moved to guides the Today page links
    import today
    start = (cfg.ROOT / "START HERE.md").read_text(encoding="utf-8")
    guides = {unquote(link) for _, link in today.GUIDES}
    assert {"Guides/What you can ask.md", "Guides/Who sees what.md"} <= guides
    for guide in guides:
        assert (cfg.ROOT / guide).exists()
    moved = "".join((cfg.ROOT / g).read_text(encoding="utf-8") for g in guides)
    for said in ("Why is job 3 on my list?", "freehire.me", "Resume details.yml", "Only you - this computer",
                 "Keep your chats out of AI training", "Only the repaired program code is sent"):
        assert said in moved
    assert "set me up" in start and "## Who sees what" not in start


def test_claude_detected_by_extension_folder(tmp_path):
    assert not launch.has_claude(tmp_path)
    (tmp_path / "anthropic.claude-code-2.1.278-win32-x64").mkdir()
    assert launch.has_claude(tmp_path)


def test_toast_escapes_text_and_opens_job_finder():
    script = notify.windows_script("3 new <jobs> & O'Brien's", notify.HINT)
    assert "&lt;jobs&gt; &amp; O''Brien''s" in script
    assert f'launch="{notify.PROTOCOL}:open"' in script


def test_toast_switched_off_fails_instead_of_vanishing(monkeypatch):
    # measured 2026-09-28: account notifications off => Show() rc 0, toast in no history
    script = notify.windows_script("t", "b")
    assert script.index("$s -ne 'Enabled'") < script.index("$n.Show(")
    failed = type("R", (), {"returncode": 3, "stderr": f"{notify.OFF_REASON} (DisabledForUser)\n"})
    monkeypatch.setattr(notify.sys, "platform", "win32")
    monkeypatch.setattr(notify.autorun, "powershell", lambda script: failed)
    with pytest.raises(RuntimeError, match="Settings > System > Notifications"):
        notify.notify("t", "b")


def pdf_extension(extensions, name="tomoki1207.pdf-1.2.2", pattern="*.pdf"):
    folder = extensions / name
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps(
        {"contributes": {"customEditors": [{"selector": [{"filenamePattern": pattern}]}]}}),
        encoding="utf-8")


def test_pdf_viewer_detected_whoever_provides_it(tmp_path):
    # without one, clicking a resume in the file list shows "binary file" instead of the page
    assert not launch.has_pdf_viewer(tmp_path)
    (tmp_path / "some.extension-1.0.0").mkdir()
    (tmp_path / "some.extension-1.0.0" / "package.json").write_text("not json", encoding="utf-8")
    pdf_extension(tmp_path, "markdown.viewer-2.0.0", "*.md")
    assert not launch.has_pdf_viewer(tmp_path)
    pdf_extension(tmp_path, "someone.elses-pdf-viewer-3.0.0")
    assert launch.has_pdf_viewer(tmp_path)


def test_claude_trusts_this_folder_only(tmp_path):
    # untrusted folder => its permission list ignored, user asked before every step
    state = tmp_path / ".claude.json"
    root = tmp_path / "jobs"
    keys = launch.claude_project_keys(root)
    launch.ensure_claude_trust(root, state)
    assert all(json.loads(state.read_text(encoding="utf-8"))["projects"][k] == {"hasTrustDialogAccepted": True} for k in keys)
    state.write_text(json.dumps({"theme": "dark", "projects": {
        "/elsewhere": {"hasTrustDialogAccepted": False}, keys[0]: {"lastCost": 1}}}), encoding="utf-8")
    launch.ensure_claude_trust(root, state)
    written = json.loads(state.read_text(encoding="utf-8"))
    assert written["theme"] == "dark" and written["projects"]["/elsewhere"] == {"hasTrustDialogAccepted": False}
    assert written["projects"][keys[0]] == {"lastCost": 1, "hasTrustDialogAccepted": True}
    state.write_text("{broken", encoding="utf-8")
    launch.ensure_claude_trust(root, state)  # a file Claude is mid-way writing stays as it is
    assert state.read_text(encoding="utf-8") == "{broken"


def test_claude_trust_keys_match_claude_lookup():
    # backslash key or one drive case only => VS Code session untrusted, every step asks
    win = PureWindowsPath(r"C:\Users\x\jobs")
    assert launch.claude_project_keys(win) == ["c:/Users/x/jobs", "C:/Users/x/jobs"]
    assert launch.claude_project_keys(PurePosixPath("/Users/x/jobs")) == ["/Users/x/jobs"]


def test_launcher_never_changes_claude_for_other_projects():
    # auto mode is user-wide only => setting it changed Claude in the user's coding projects too
    source = (cfg.APP / "launch.py").read_text(encoding="utf-8")
    assert "defaultMode" not in source and '".claude" / "settings.json"' not in source


def test_workspace_lets_the_ai_write_only_job_finder_folders():
    allow = json.loads((cfg.ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    edits = {rule for rule in allow if rule.startswith(("Edit", "Write"))}
    assert edits == {"Edit(/My Jobs/**)", "Edit(/My Resume/**)", "Edit(/My Settings/**)", "Edit(/.data/**)"}


def test_workspace_never_sets_a_permission_mode_of_its_own():
    # this folder's own mode outranks the user's, and "auto" is ignored from here => every
    # mode named here is a mode that costs the user prompts
    settings = json.loads((cfg.ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "defaultMode" not in settings.get("permissions", {})


def test_open_runs_outside_claudes_sandbox():
    # macOS: Claude's command sandbox lets `open` / osascript exit 0 while no browser starts
    # (measured 2026-10-26: Chrome not running, 3 opens, none showed) => "opened in your browser" lied
    settings = json.loads((cfg.ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "uv run app/jobs.py open *" in settings["sandbox"]["excludedCommands"]


def test_pdf_opens_as_tab_with_viewer_system_viewer_without(tmp_path, monkeypatch):
    import jobs
    pdf, page = tmp_path / "Resume.pdf", tmp_path / "Job posting.md"
    pdf.write_bytes(b"%PDF")
    page.write_text("x", encoding="utf-8")
    viewer, tabs = [], []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
    monkeypatch.setattr(jobs.webbrowser, "open", viewer.append)
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: tabs.append(args[-1]))
    monkeypatch.setattr(launch, "has_pdf_viewer", lambda: True)
    monkeypatch.setattr(launch, "ensure_yaml_checker", lambda: None)
    jobs.open_for_user(str(pdf))
    jobs.open_for_user(str(page))
    assert (viewer, tabs) == ([], [str(pdf.resolve()), str(page.resolve())])
    monkeypatch.setattr(launch, "has_pdf_viewer", lambda: False)
    jobs.open_for_user(str(pdf))
    assert viewer == [pdf.resolve().as_uri()]


def test_word_resume_opens_in_the_computers_own_app_never_a_tab(tmp_path, monkeypatch, capsys):
    import jobs
    resume = tmp_path / "Original resume.docx"
    resume.write_bytes(b"PK\x03\x04")
    viewer, tabs = [], []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
    monkeypatch.setattr(jobs.webbrowser, "open", viewer.append)
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: tabs.append(args[-1]))
    jobs.open_for_user(str(resume))
    assert (viewer, tabs) == ([resume.resolve().as_uri()], [])
    assert "computer's own app" in capsys.readouterr().out


def test_vscode_started_on_its_own_hidden_console(monkeypatch):
    # shared launcher console => its terminal window stayed open while VS Code ran
    runs = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
    monkeypatch.setattr(launch.sys, "platform", "win32")
    monkeypatch.setattr(launch.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(kw["creationflags"]) or DONE)
    launch.code(["folder"])
    assert runs == [0x08000000]


def test_yaml_telemetry_answered_once(tmp_path, monkeypatch):
    # user is asked to decide about Red Hat telemetry on first activation otherwise, mid job search
    settings = tmp_path / "User" / "settings.json"
    launch.ensure_yaml_checker(settings)
    assert launch.TELEMETRY in settings.read_text(encoding="utf-8")
    launch.ensure_yaml_checker(settings)
    assert settings.read_text(encoding="utf-8").count("redhat.telemetry.enabled") == 1


def test_vscode_settings_keep_comments_and_trailing_commas():
    # developers' own settings files carry both; a JSON round-trip would silently delete them
    jsonc = '{\n  // mine\n  "editor.tabSize": 2,\n}\n'
    merged = launch.add_setting(jsonc, launch.TELEMETRY)
    assert "// mine" in merged and merged.count("\"editor.tabSize\": 2") == 1
    assert re.sub(r",(\s*})", r"\1", merged).strip().endswith(launch.TELEMETRY + "\n}")
    assert launch.add_setting("", launch.TELEMETRY) == "{\n  " + launch.TELEMETRY + "\n}\n"
    assert launch.add_setting("{}", launch.TELEMETRY) == "{\n  " + launch.TELEMETRY + "\n}"
    assert json.loads(launch.add_setting('{\n  "a": 1\n}\n', launch.TELEMETRY)) == {"a": 1, "redhat.telemetry.enabled": False}


QUIET_LINES = ['"update.showReleaseNotes": false', '"workbench.enableExperiments": false',
               '"telemetry.telemetryLevel": "off"', '"workbench.welcomePage.walkthroughs.openOnInstall": false']


# VS Code it installed: Release Notes tab over Today after each update, usage reports to Microsoft
def test_quiet_settings_added_when_installer_put_vscode_there(tmp_path, monkeypatch):
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    marker, settings = tmp_path / "vscode-ours", tmp_path / "User" / "settings.json"
    marker.touch()
    launch.ensure_quiet_vscode(settings, marker)
    text = settings.read_text(encoding="utf-8")
    assert all(line in text for line in QUIET_LINES) and "menuBarVisibility" not in text
    launch.ensure_quiet_vscode(settings, marker)
    assert settings.read_text(encoding="utf-8") == text


# a developer's VS Code (owner's own) changed app-wide = their editor stops behaving as they set it
def test_quiet_settings_never_touch_a_developers_vscode(tmp_path):
    settings = tmp_path / "settings.json"
    shutil.copy(FIXTURES / "vscode-dev-settings.jsonc", settings)
    before = settings.read_bytes()
    launch.ensure_quiet_vscode(settings, tmp_path / "no-marker")
    assert settings.read_bytes() == before
    assert len(launch.settings_keys(before.decode())) >= 20


# installs from before the marker: still quiet when only Job Finder ever wrote the file
@pytest.mark.parametrize("text", [None, "", "{}", '{\n  "redhat.telemetry.enabled": false\n}\n'])
def test_quiet_settings_on_old_installs_only_job_finder_wrote(tmp_path, text):
    settings = tmp_path / "settings.json"
    if text is not None:
        settings.write_text(text, encoding="utf-8")
    launch.ensure_quiet_vscode(settings, tmp_path / "no-marker")
    assert all(line in settings.read_text(encoding="utf-8") for line in QUIET_LINES)


# a user's own choice overwritten = their setting flips back at every launch
def test_quiet_settings_keep_the_users_value_and_comments(tmp_path):
    marker, settings = tmp_path / "vscode-ours", tmp_path / "settings.json"
    marker.touch()
    settings.write_text('{\n  // keep me\n  "telemetry.telemetryLevel": "error",\n}\n', encoding="utf-8")
    launch.ensure_quiet_vscode(settings, marker)
    text = settings.read_text(encoding="utf-8")
    assert "// keep me" in text and text.count("telemetry.telemetryLevel") == 1
    assert '"telemetry.telemetryLevel": "error"' in text and '"update.showReleaseNotes": false' in text
    assert launch.settings_keys(text) >= {"telemetry.telemetryLevel", "update.showReleaseNotes"}


# full File/Edit/.../Help bar is Windows-only; the key on a Mac is noise in their settings
@pytest.mark.parametrize("platform, menu", [("win32", True), ("darwin", False), ("linux", False)])
def test_quiet_menu_bar_only_on_windows(tmp_path, monkeypatch, platform, menu):
    monkeypatch.setattr(launch.sys, "platform", platform)
    settings = tmp_path / "settings.json"
    launch.ensure_quiet_vscode(settings, tmp_path / "no-marker")
    assert ('"window.menuBarVisibility": "compact"' in settings.read_text(encoding="utf-8")) is menu


def test_start_page_leads_with_the_first_step():
    # users read the whole page and still did not know what to do
    page = (cfg.ROOT / "START HERE.md").read_text(encoding="utf-8")
    assert page.split("\n## ")[1].startswith("Do this now") and "set me up" in page


def test_old_mac_icon_swapped_for_app_once(tmp_path, monkeypatch):
    # .command icon leaves a Terminal window open after every launch
    runs = []
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or DONE)
    old, app = tmp_path / "CEZ Job Finder.command", tmp_path / "CEZ Job Finder.app"
    launch.ensure_mac_icon(old, app)
    assert runs == []  # no old icon => nothing made, a deleted icon stays deleted
    old.write_text("", encoding="utf-8")
    launch.ensure_mac_icon(old, app)
    assert runs == [["bash", str(launch.MAC_ICON_MAKER), str(app)]]


def test_mac_app_icon_gets_brand_picture_once(tmp_path, monkeypatch):
    # app icons made before the brand icon kept the generic script picture on the Desktop
    runs = []
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or DONE)
    app = tmp_path / "CEZ Job Finder.app"
    icns = app / "Contents" / "Resources" / "applet.icns"
    icns.parent.mkdir(parents=True)
    icns.write_bytes(b"generic script icon")
    launch.ensure_mac_icon(tmp_path / "none.command", app)
    assert runs == [["bash", str(launch.MAC_ICON_MAKER), str(app)]]
    icns.write_bytes(launch.MAC_ICON.read_bytes())
    launch.ensure_mac_icon(tmp_path / "none.command", app)
    assert len(runs) == 1  # brand icon in place => left alone, no re-sign every launch


def test_mac_icon_is_an_app_not_a_terminal_script():
    maker = (launch.MAC_ICON_MAKER).read_text(encoding="utf-8")
    assert "osacompile" in maker and ".app" in maker
    installer = (cfg.APP / "install" / "install-mac.sh").read_text(encoding="utf-8")
    assert "make-icon-mac.sh" in installer and ".command\"" not in installer


def test_chat_sidebar_shown_again_after_user_closed_it(tmp_path):
    # VS Code remembers a closed sidebar per folder => next launch showed only START HERE
    import sqlite3
    root = tmp_path / "jobs folder"
    root.mkdir()
    other, mine = tmp_path / "ws" / "a", tmp_path / "ws" / "b"
    for folder, target in ((other, tmp_path / "elsewhere"), (mine, root)):
        folder.mkdir(parents=True)
        (folder / "workspace.json").write_text(json.dumps({"folder": target.as_uri()}), encoding="utf-8")
        with sqlite3.connect(folder / "state.vscdb") as db:
            db.execute("CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
            db.execute("INSERT INTO ItemTable VALUES ('workbench.auxiliaryBar.hidden', 'true')")
        db.close()
    launch.ensure_chat_sidebar(root, tmp_path / "ws")

    def hidden(folder):
        with sqlite3.connect(folder / "state.vscdb") as db:
            value = db.execute("SELECT value FROM ItemTable WHERE key = ?",
                               ("workbench.auxiliaryBar.hidden",)).fetchone()[0]
        db.close()
        return value
    assert hidden(mine) == "false"
    assert hidden(other) == "true"  # another folder's layout left alone


def test_chat_sidebar_first_window_left_to_setting(tmp_path):
    launch.ensure_chat_sidebar(tmp_path, tmp_path / "no-storage-yet")  # nothing to fix, no error


def test_mac_notification_says_how_to_open(monkeypatch):
    # click opens Script Editor (notification belongs to osascript) => the text carries the way in
    calls = []
    monkeypatch.setattr(notify.sys, "platform", "darwin")
    monkeypatch.setattr(notify.subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    notify.notify("3 new jobs", "Engineer; Designer")
    args, kw = calls[0]
    assert args[0] == "osascript" and kw["check"]
    assert args[-3:] == ["3 new jobs", "Engineer; Designer", notify.MAC_SUBTITLE]
    assert "subtitle (item 3 of argv)" in " ".join(args)
    assert "Desktop" in notify.MAC_SUBTITLE and notify.cfg.NAME in notify.MAC_SUBTITLE


def test_copilot_window_gets_its_chat_sidebar_without_claude(tmp_path, monkeypatch):
    # Copilot's chat lives in the same right-hand sidebar => closed once, it must come back too
    calls = []
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "has_claude", lambda: False)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "copilot")
    monkeypatch.setattr(launch, "write_workspace", lambda choice: calls.append(("workspace", choice)))
    monkeypatch.setattr(launch, "ensure_claude_trust", lambda: calls.append("trust"))
    monkeypatch.setattr(launch, "ensure_chat_sidebar", lambda: calls.append("sidebar"))
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: True)
    monkeypatch.setattr(launch, "ensure_yaml_checker", lambda: None)
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    monkeypatch.setattr(launch, "ensure_mac_icon", lambda: None)
    monkeypatch.setattr(launch, "ensure_profile", lambda: True)
    monkeypatch.setattr(launch, "code", lambda args, quiet=False: calls.append("code"))
    monkeypatch.setattr(launch.time, "sleep", lambda s: None)
    monkeypatch.setattr(launch, "first_page", lambda: launch.START_PAGE)
    launch.main()
    assert calls[:3] == [("workspace", "copilot"), "sidebar", "code"] and "trust" not in calls


def test_windows_shortcut_refresh_only_touches_this_installs_shortcut():
    # re-pointing a shortcut to another copy (or making a new one) would leave two icons / wrong app
    script = launch.windows_shortcut_script(launch.WINDOWS_LAUNCHER, launch.WINDOWS_ICON)
    guard = f"if ($l.TargetPath -ne '{launch.WINDOWS_LAUNCHER}') {{ continue }}"
    assert "if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { continue }" in script
    assert guard in script
    assert script.index("Test-Path") < script.index(guard) < script.index("IconLocation") < script.index("$l.Save()")
    assert script.index("$l.Save()") < script.index("Rename-Item")
    assert f"$l.IconLocation = '{launch.WINDOWS_ICON},0'" in script
    assert f"$l.WindowStyle = {shortcut.SHOW_MINIMIZED}" in script
    assert f"'{cfg.NAME}.lnk'" in script
    assert "TargetPath =" not in script and "CreateShortcut($p)" in script


def test_windows_shortcut_path_with_apostrophe_stays_quoted():
    # user folder "O'Brien" => unescaped quote breaks the script, icon never refreshed
    script = launch.windows_shortcut_script(PureWindowsPath(r"C:\Users\O'Brien\jobs\start.bat"),
                                            PureWindowsPath(r"C:\Users\O'Brien\jobs\icon.ico"))
    assert r"'C:\Users\O''Brien\jobs\start.bat'" in script
    assert r"'C:\Users\O''Brien\jobs\icon.ico,0'" in script
    curly = launch.windows_shortcut_script(PureWindowsPath("C:\\Users\\O\u2019Brien\\start.bat"), launch.WINDOWS_ICON)
    assert "'C:\\Users\\O\u2019\u2019Brien\\start.bat'" in curly


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell + WScript.Shell")
def test_ps_single_quoted_body_reads_back_unchanged_in_powershell():
    # PowerShell ends '...' at a typographic quote too: a typographic one in a job title broke the toast
    text = "O'Brien \u2018a\u2019 \u201ab\u201b"
    out = autorun.powershell(f"'{autorun.ps_single_quoted_body(text)}'")
    assert out.returncode == 0 and out.stdout.strip() == text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
def test_powershell_text_past_ascii_reads_back_on_any_code_page():
    # PowerShell wrote the console code page and Python read the ANSI one: text past ASCII came back garbled.
    # Python's UTF-8 mode hid half of it, so the helper runs in a child with that mode off
    probe = ("import sys; sys.path.insert(0, sys.argv[1]); import autorun; "
             "r = autorun.powershell(\"'caf' + [char]0xE9 + ' ' + [char]0x2019; [Console]::Error.WriteLine('err' + [char]0xE9)\"); "
             "print(ascii((r.stdout.strip(), r.stderr.strip())))")
    out = subprocess.run([sys.executable, "-X", "utf8=0", "-c", probe, str(cfg.APP)], capture_output=True, text=True, encoding="utf-8")
    assert out.stdout.strip() == ascii(("caf" + chr(0xE9) + " " + chr(0x2019), "err" + chr(0xE9))), out.stderr


def test_windows_icon_refreshed_once_retried_after_failure(tmp_path):
    # powershell every launch slows each start; a failed run must not be marked done
    runs = []
    result = type("R", (), {"returncode": 1})
    def run(script):
        runs.append(script)
        return result
    done = tmp_path / ".data" / "desktop-icon-refreshed"
    launch.ensure_windows_icon(done, run)
    assert not done.exists() and len(runs) == 1
    result.returncode = 0
    launch.ensure_windows_icon(done, run)
    launch.ensure_windows_icon(done, run)
    assert done.exists() and len(runs) == 2
    assert runs[0] == launch.windows_shortcut_script()


def test_windows_icon_reruns_when_script_changed(tmp_path):
    # marker from older script (no old-name pass) left "Job Finder" on VS Code's icon
    runs = []
    done = tmp_path / "desktop-icon-refreshed"
    done.write_text("", encoding="utf-8")
    launch.ensure_windows_icon(done, lambda s: runs.append(s) or type("R", (), {"returncode": 0}))
    assert len(runs) == 1 and done.read_text(encoding="utf-8") == runs[0]


def test_windows_icon_marker_unreadable_never_stops_the_launch(tmp_path):
    done = tmp_path / "desktop-icon-refreshed"
    done.write_bytes(b"\xff")
    launch.ensure_windows_icon(done, lambda s: type("R", (), {"returncode": 0}))
    assert done.read_text(encoding="utf-8") == launch.windows_shortcut_script()


def make_lnks(links):
    q = autorun.ps_single_quoted_body
    script = "$shell = New-Object -ComObject WScript.Shell\n"
    for path, target, read_only in links:
        script += f"$l = $shell.CreateShortcut('{q(path)}'); $l.TargetPath = '{q(target)}'; $l.Save()\n"
        if read_only:
            script += f"Set-ItemProperty -LiteralPath '{q(path)}' -Name IsReadOnly -Value $true\n"
    assert autorun.powershell(script).returncode == 0


def lnk_states(paths):
    q = autorun.ps_single_quoted_body
    script = "$shell = New-Object -ComObject WScript.Shell\n" + "".join(
        f"$l = $shell.CreateShortcut('{q(path)}'); \"$($l.TargetPath)|$($l.IconLocation)|$($l.WindowStyle)\"\n"
        for path in paths)
    return [line.split("|") for line in autorun.powershell(script).stdout.split("\n") if line.strip()]


@pytest.mark.gui
@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell + WScript.Shell")
def test_windows_shortcut_script_on_a_real_desktop(tmp_path):
    # installs before 2026-09-26 named it "Job Finder" and kept VS Code's logo; a reinstall added
    # "CEZ Job Finder" next to it => two icons
    ours, other = r"C:\jobs\start-windows.bat", r"C:\Windows\notepad.exe"
    cases = {"old only": [("Job Finder", ours, True)],
             "both ours": [("Job Finder", ours, False), (cfg.NAME, ours, False)],
             "new name other copy": [("Job Finder", ours, False), (cfg.NAME, other, False)],
             "old other copy": [("Job Finder", other, False)]}
    desks = {case: tmp_path / case.replace(" ", "-") / "O'Desk" for case in cases}
    for desk in desks.values():
        desk.mkdir(parents=True)
    make_lnks([(desks[case] / f"{name}.lnk", target, read_only)
               for case, links in cases.items() for name, target, read_only in links])
    run = autorun.powershell("".join(launch.windows_shortcut_script(PureWindowsPath(ours), launch.WINDOWS_ICON, desk)
                                     for desk in desks.values()))
    assert run.returncode == 0, run.stderr
    for case in "old only", "both ours":
        assert sorted(p.name for p in desks[case].iterdir()) == [f"{cfg.NAME}.lnk"], case
    mixed = desks["new name other copy"]
    assert sorted(p.name for p in mixed.iterdir()) == sorted([f"{cfg.NAME}.lnk", "Job Finder.lnk"])
    branded = [ours, f"{launch.WINDOWS_ICON},0", str(shortcut.SHOW_MINIMIZED)]
    old_only, mixed_old, mixed_new, other_old = lnk_states([
        desks["old only"] / f"{cfg.NAME}.lnk", mixed / "Job Finder.lnk", mixed / f"{cfg.NAME}.lnk",
        desks["old other copy"] / "Job Finder.lnk"])
    assert old_only == branded and mixed_old == branded and mixed_new[0] == other
    assert other_old == [other, ",0", "1"]


def test_desktop_icon_step_makes_the_shortcut_and_says_one_line(tmp_path, monkeypatch, capsys):
    # setup (app/vscode/install.js) + install-windows.ps1 call this; the script of the window start only repairs
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    monkeypatch.setattr(launch.sys, "platform", "win32")
    ran = []
    monkeypatch.setattr(launch.autorun, "powershell", lambda script: ran.append(script) or DONE)
    launch.create_desktop_icon()
    desk = launch.vscode_paths().desktop
    assert desk.is_dir() and str(desk) in ran[0] and f"{cfg.NAME}.lnk" in ran[0]
    assert f"WindowStyle = {shortcut.SHOW_MINIMIZED}" in ran[0] and "WorkingDirectory" in ran[0]
    assert capsys.readouterr().out == f"The {cfg.NAME} icon is on {desk}.\n"
    monkeypatch.setattr(launch.autorun, "powershell", lambda script: subprocess.CompletedProcess([], 1, "", ""))
    with pytest.raises(SystemExit, match="could not put its icon"):
        launch.create_desktop_icon()


def test_scratch_vscode_keeps_every_path_and_call_off_the_owners(tmp_path, monkeypatch):
    # live looks drove the owner's open VS Code and rewrote their Claude trust + Desktop icon
    scratch = tmp_path / "scratch"
    monkeypatch.setenv(launch.SCRATCH_ENV, str(scratch))
    paths = launch.vscode_paths()
    assert all(p.is_relative_to(scratch.resolve()) for p in paths)
    assert launch.vscode_settings() == paths.settings
    runs = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or DONE)
    launch.code(["--install-extension", launch.PDF_EXTENSION])
    assert runs == [["/bin/code", "--user-data-dir", str(paths.data), "--extensions-dir", str(paths.extensions),
                     "--shared-data-dir", str(paths.shared),
                     "--install-extension", launch.PDF_EXTENSION]]
    launch.ensure_claude_trust(tmp_path / "jobs")
    assert paths.claude_state.exists()
    (paths.extensions / "anthropic.claude-code-2.0.0").mkdir(parents=True)
    assert launch.has_claude()


def test_without_scratch_paths_follow_the_home_folder(tmp_path, monkeypatch):
    # paths fixed at import => a home folder changed later (tests, another user) still hit the old one
    for name in ("HOME", "USERPROFILE"):  # Path.home() reads USERPROFILE on Windows
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    paths = launch.vscode_paths()
    assert paths.claude_state == tmp_path / ".claude.json" and paths.extensions == tmp_path / ".vscode" / "extensions"
    assert paths.settings == tmp_path / "Library" / "Application Support" / "Code" / "User" / "settings.json"
    assert launch.scratch_args() == []


def test_open_for_user_lands_in_the_scratch_vscode(tmp_path, monkeypatch):
    # jobs.py open during a live look put the file in the owner's window
    import jobs
    page = tmp_path / "Job posting.md"
    page.write_text("x", encoding="utf-8")
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    runs = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: runs.append(args))
    jobs.open_for_user(str(page))
    assert runs[0][1:3] == ["--user-data-dir", str(launch.vscode_paths().data)] and runs[0][-1] == str(page.resolve())


def test_test_guard_stops_real_code_calls():
    # one unguarded test drove the owner's running VS Code window
    import conftest
    assert conftest.reaches_real_vscode(["/usr/local/bin/code", "--version"])
    assert conftest.reaches_real_vscode("code -r x")
    assert conftest.reaches_real_vscode(["open", "vscode://anthropic.claude-code/open"])
    assert not conftest.reaches_real_vscode(["code", "--user-data-dir", "/tmp/x", "--version"])
    assert not conftest.reaches_real_vscode(["bash", "-c", "code --list-extensions"])


def test_open_names_job_finders_folder_with_the_file(tmp_path, monkeypatch):
    # code -r <file> alone landed in whichever VS Code window was used last
    import jobs
    page = tmp_path / "Job posting.md"
    page.write_text("x", encoding="utf-8")
    runs = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: runs.append(args))
    jobs.open_for_user(str(page))
    assert runs[0][-2:] == [str(cfg.ROOT), str(page.resolve())] and "-r" not in runs[0]


# a loaded window claims late; stays under jobs.SHOW_CLAIM_WAIT
LATE_CLAIM_S = 0.5
# a window that never answers: no answer wait is needed
SILENT_WINDOW_WAIT_S = 0.0
POSTING = "https://boards.greenhouse.io/acme/jobs/123?gh_src=a%20b"


class FakeWindow:
    """Job Finder's window as jobs.py sees it: claims each request by renaming it, as extension.js does."""

    def __init__(self, root, clear_answer=None, show_answer=None, claim_after_s=0.0):
        import jobs
        self.claim_after_s, self.error = claim_after_s, None
        self.show_answer = show_answer
        self.dir, self.opened, self.asked, self.cleared, self.done = root / jobs.LINK_DIR, [], [], 0, None
        self.clear_answer = {"ok": True} if clear_answer is None else clear_answer

    def watch(self):
        try:
            self.serve()
        except BaseException as e:  # raised in __exit__: a dead thread read as "the window claimed nothing"
            self.error = e

    def serve(self):
        import jobs
        self.done.wait(self.claim_after_s)
        while not self.done.is_set():
            for request in sorted(self.dir.glob("*.json")) if self.dir.exists() else []:
                taken = request.with_name(request.name + ".taken")
                try:
                    request.rename(taken)
                except OSError:
                    continue
                req = json.loads(jobs.retry_busy(lambda: taken.read_text(encoding="utf-8")))
                jobs.retry_busy(taken.unlink)
                if req.get("do") == "clear-signins":
                    self.cleared += 1
                    if self.clear_answer != "silent":
                        temp = request.with_suffix(".done.tmp")
                        temp.write_text(json.dumps(self.clear_answer), encoding="utf-8")
                        jobs.retry_busy(lambda: temp.rename(request.with_suffix(".done")))
                elif req.get("do") == "show-files":
                    self.opened.append(req["files"])
                    if self.show_answer != "silent":
                        temp = request.with_suffix(".done.tmp")
                        answer = {"ok": True, "shown": req["files"]} if self.show_answer is None else self.show_answer
                        temp.write_text(json.dumps(answer), encoding="utf-8")
                        jobs.retry_busy(lambda: temp.rename(request.with_suffix(".done")))
                else:
                    self.opened.append(req["url"])
                self.asked.append(request.name)
            self.done.wait(0.01)

    def __enter__(self):
        import threading
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.done.set()
        self.thread.join(5)
        assert not self.thread.is_alive(), "fake window still scanning after 5 s"
        if self.error:
            raise self.error


def link_setup(tmp_path, monkeypatch, running=True):
    # the fake extension watches tmp_path's .data
    import jobs
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: running)
    # a claim under suite load can pass the 2 s link wait; a window that claims costs no time
    monkeypatch.setattr(jobs, "LINK_WAIT", jobs.SHOW_CLAIM_WAIT)
    browser = []
    monkeypatch.setattr(jobs.webbrowser, "open", lambda url: browser.append(url) or True)
    return jobs, browser


def test_open_link_lands_in_the_window_never_also_the_browser(tmp_path, monkeypatch, capsys):
    # owner 2026-10-04: "open browser within vscode instead of another window"
    jobs, browser = link_setup(tmp_path, monkeypatch)
    with FakeWindow(tmp_path) as window:
        jobs.open_for_user(POSTING, wait=5)
    assert window.opened == [POSTING] and browser == []  # same string: a rebuilt link 404s
    assert capsys.readouterr().out == f"{jobs.IN_WINDOW}\n"
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_open_link_nobody_takes_opens_the_browser_once(tmp_path, monkeypatch, capsys):
    # VS Code open on another folder, or a window w/o its browser: the link still opens, once,
    # and a late claim finds nothing (taken back) => never a second tab later
    jobs, browser = link_setup(tmp_path, monkeypatch)
    jobs.open_for_user(POSTING, wait=0)
    assert browser == [POSTING] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_open_link_with_vscode_closed_goes_straight_to_the_browser(tmp_path, monkeypatch, capsys):
    jobs, browser = link_setup(tmp_path, monkeypatch, running=False)
    jobs.open_for_user(POSTING, wait=5)
    assert browser == [POSTING] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"
    assert not (tmp_path / jobs.LINK_DIR).exists()


def test_open_two_links_at_once_both_reach_the_window(tmp_path, monkeypatch):
    # two chats side by side, each showing a link
    import threading
    jobs, browser = link_setup(tmp_path, monkeypatch)
    links = [POSTING, "https://jobs.ashbyhq.com/acme/9f1c"]
    results = {}
    with FakeWindow(tmp_path) as window:
        senders = [threading.Thread(target=lambda u=u: results.__setitem__(u, jobs.send_to_window(u, tmp_path, wait=5)))
                   for u in links]
        for s in senders:
            s.start()
        for s in senders:
            s.join(10)
    assert results == {u: True for u in links} and sorted(window.opened) == sorted(links) and browser == []


def test_open_resume_and_posting_shows_the_posting_last(tmp_path, monkeypatch):
    # owner 2026-11-05: the posting "opened but then closed" - the resume opened after it covered
    # its tab (and VS Code covered the browser); one call, any order => the link last (#w)
    jobs, browser = link_setup(tmp_path, monkeypatch)
    resume = tmp_path / "My Jobs" / "1 To apply" / "12 - Acme - Engineer" / "First_Last_Resume.pdf"
    resume.parent.mkdir(parents=True)
    resume.write_bytes(b"%PDF-1.4")
    shown = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(jobs, "opens_as_tab", lambda path: True)
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: shown.append(args[-1]))
    monkeypatch.setattr(jobs, "send_to_window", lambda url, root, wait: shown.append(url) or True)
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", POSTING, str(resume)])
    jobs.main()
    assert shown == [str(resume.resolve()), POSTING] and browser == []


def resume_and_posting(tmp_path, monkeypatch, version="0.38.0"):
    jobs, browser = link_setup(tmp_path, monkeypatch)
    resume = tmp_path / "My Jobs" / "1 To apply" / "12 - Acme - Engineer" / "First_Last_Resume.pdf"
    resume.parent.mkdir(parents=True)
    resume.write_bytes(b"%PDF-1.4")
    (tmp_path / ".data").mkdir(exist_ok=True)
    if version:
        (tmp_path / ".data" / launch.RUNNING_RECORD).write_text(json.dumps({"version": version, "pid": os.getpid()}), encoding="utf-8")
    by_code = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(jobs, "opens_as_tab", lambda path: True)
    monkeypatch.setattr(jobs.subprocess, "run", lambda args, check: by_code.append(args[-1]))
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", POSTING, str(resume)])
    return jobs, browser, resume, by_code


def test_open_resume_and_posting_waits_for_the_resume_tab_before_the_page(tmp_path, monkeypatch, capsys):
    # owner 2026-11-23: "browser windows don't open anymore" - the posting's tab was there, behind
    # the resume: `code <file>` returns before its tab exists, the link reached the window first
    # (#x, 3 of 3). The window shows the files and answers; the link goes only after that answer
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch)
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert window.opened == [[str(resume.resolve())], POSTING] and by_code == [] and browser == []
    assert capsys.readouterr().out == f"{jobs.IN_WINDOW}\n"


def test_open_resume_and_posting_outside_still_shows_the_resume_first(tmp_path, monkeypatch):
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch)
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", "--outside", str(resume), POSTING])
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert window.opened == [[str(resume.resolve())]] and by_code == [] and browser == [POSTING]


@pytest.mark.parametrize("version, answer", [("0.37.0", None), (None, None), ("0.38.0", "silent"), ("0.38.0", {"ok": False, "shown": []})])
def test_open_resume_and_posting_falls_back_to_code_when_the_window_cannot_show_files(tmp_path, monkeypatch, version, answer):
    # a window still on the extension from before (takes the request, shows nothing), one that
    # never answers, or one that couldn't open the file: the resume still opens, once, then the page
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch, version)
    if answer == "silent":
        monkeypatch.setattr(jobs, "SHOW_WAIT", SILENT_WINDOW_WAIT_S)
    with FakeWindow(tmp_path, show_answer=answer) as window:
        jobs.main()
    assert by_code == [str(resume.resolve())] and window.opened[-1] == POSTING and browser == []
    assert window.opened[:-1] == ([] if version != "0.38.0" else [[str(resume.resolve())]])
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_window_that_claims_late_still_shows_the_files(tmp_path, monkeypatch):
    # under suite load a claim came past a cut 0.3 s claim wait: the files then opened by `code`
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch)
    with FakeWindow(tmp_path, claim_after_s=LATE_CLAIM_S) as window:
        assert jobs.show_in_window([str(resume)])
    assert window.opened == [[str(resume.resolve())]] and by_code == []


def test_one_file_or_one_link_opens_as_before(tmp_path, monkeypatch):
    # nothing to order => no request for files, no wait on the window
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch)
    with FakeWindow(tmp_path) as window:
        jobs.open_all([str(resume)])
        jobs.open_all([POSTING])
    assert by_code == [str(resume.resolve())] and window.opened == [POSTING]


CHAT_WINDOW = "4711"


def test_open_from_a_side_tab_chat_goes_to_that_window_and_never_runs_code(tmp_path, monkeypatch, capsys):
    # the chat of the user's own VS Code window asked: `code <file>` would open or raise Job Finder's window
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch, version=None)
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: pytest.fail("asked for Job Finder's own window"))
    monkeypatch.setenv(jobs.WINDOW_ENV, CHAT_WINDOW)
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert window.opened == [[str(resume.resolve())], POSTING] and by_code == [] and browser == []
    assert all(name.endswith(f"-{CHAT_WINDOW}.json") for name in window.asked) and len(window.asked) == 2
    assert capsys.readouterr().out == f"{jobs.IN_THIS_WINDOW}\n" * 2


def test_open_from_a_side_tab_chat_falls_back_to_the_computers_own_apps(tmp_path, monkeypatch, capsys):
    # no PDF viewer in the user's profile, a Word file, a folder, or the window is gone
    jobs, browser, resume, by_code = resume_and_posting(tmp_path, monkeypatch)
    monkeypatch.setenv(jobs.WINDOW_ENV, CHAT_WINDOW)
    word, folder, script = resume.with_suffix(".docx"), resume.parent, resume.with_suffix(".cmd")
    word.write_bytes(b"PK")
    script.write_bytes(b"calc")
    with FakeWindow(tmp_path, show_answer={"ok": False, "shown": []}) as window:
        jobs.open_all([str(resume), str(word), str(folder), str(script), POSTING])
    assert window.opened == [[str(resume.resolve()), str(script.resolve())], POSTING] and by_code == []
    assert browser == [p.resolve().as_uri() for p in (resume, word, folder)]
    assert capsys.readouterr().out.splitlines() == [*[jobs.IN_COMPUTER_APP] * 3, jobs.NOT_SHOWN.format(str(script)), jobs.IN_THIS_WINDOW]
    monkeypatch.setattr(jobs, "LINK_WAIT", 0)
    browser.clear()
    jobs.open_all([POSTING])
    assert browser == [POSTING] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"


def test_open_from_a_side_tab_chat_still_refuses_other_programs(tmp_path, monkeypatch):
    jobs, browser = link_setup(tmp_path, monkeypatch)
    monkeypatch.setenv(jobs.WINDOW_ENV, CHAT_WINDOW)
    for bad in ("vscode://anthropic.claude-code/open", "file:///etc/passwd", "My Jobs/no such file.md"):
        with pytest.raises(SystemExit, match="not opened: "):
            jobs.open_all([bad])
    assert browser == [] and not (tmp_path / jobs.LINK_DIR).exists()


def test_a_window_id_that_is_no_number_names_no_file(monkeypatch):
    import jobs
    for bad in ("", "../x", "12.json", "1 2"):
        monkeypatch.setenv(jobs.WINDOW_ENV, bad)
        assert jobs.chat_window() is None, bad


def test_open_words_of_one_unquoted_path_still_join(tmp_path):
    import jobs
    page = tmp_path / "Job posting.md"
    page.write_text("x", encoding="utf-8")
    words = str(page).split(" ")
    assert len(words) > 1 and jobs.open_targets(words) == [str(page)]
    assert jobs.open_targets([POSTING]) == [POSTING]


def test_open_refuses_what_is_not_a_file_or_web_link(tmp_path, monkeypatch):
    # a posting's hidden text can ask the AI to open a link to another program
    jobs, browser = link_setup(tmp_path, monkeypatch)
    for bad in ("javascript:alert(1)", "vscode://anthropic.claude-code/open", "file:///etc/passwd", "mailto:a@b.example",
                "ftp://example.com/x", "https://", "My Jobs/no such file.md"):
        with pytest.raises(SystemExit) as stop:
            jobs.open_for_user(bad, wait=5)
        assert str(stop.value).startswith("not opened: "), bad
    assert browser == [] and not (tmp_path / jobs.LINK_DIR).exists()


def test_open_outside_always_uses_the_browser(tmp_path, monkeypatch, capsys):
    # a site that fails inside the window (Google sign-in) => `open --outside`
    jobs, browser = link_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", "--outside", POSTING])
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert browser == [POSTING] and window.opened == [] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"
    assert not (tmp_path / jobs.LINK_DIR).exists()


def test_open_link_leftovers_cleared_and_busy_file_retried(tmp_path, monkeypatch):
    # a run killed mid-wait leaves its request; Windows refuses a rename while a scan holds the file
    import errno
    import os
    import time
    jobs, _ = link_setup(tmp_path, monkeypatch)
    folder = tmp_path / jobs.LINK_DIR
    folder.mkdir(parents=True)
    old, new = folder / f"{'a' * 32}.json", folder / f"{'b' * 32}.json"
    old.write_text("{}", encoding="utf-8")
    new.write_text("{}", encoding="utf-8")
    long_ago = time.time() - jobs.LINK_MAX_AGE - 5
    os.utime(old, (long_ago, long_ago))
    assert not jobs.send_to_window(POSTING, tmp_path, wait=0)
    assert sorted(folder.iterdir()) == [new]
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    calls = []

    def busy():
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(errno.EACCES, "in use") if len(calls) == 1 else OSError(errno.EBUSY, "busy")
        return "done"
    assert jobs.retry_busy(busy) == "done" and len(calls) == 3
    with pytest.raises(FileNotFoundError):
        jobs.retry_busy(lambda: calls.append(1) or (_ for _ in ()).throw(FileNotFoundError()))
    assert len(calls) == 4  # gone = an answer, never retried


def test_clear_signins_runs_in_the_window_and_says_so_only_once_done(tmp_path, monkeypatch, capsys):
    # removing the app: the window's sign-ins live outside the folder, only the window can empty
    # them (app-window.md #s, #t) => the AI runs it, never the palette
    jobs, browser = link_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "clear-signins"])
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert window.cleared == 1 and window.opened == [] and browser == []
    assert capsys.readouterr().out == f"{jobs.CLEARED}\n"
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


@pytest.mark.parametrize("running, answer, said", [
    (False, None, "not cleared: the Job Finder window isn't open"),
    (True, "silent", "not sure it cleared"),
    (True, {"error": "command 'workbench.action.browser.clearWorkspaceStorage' not found"},
     "not cleared: VS Code's clear failed (command 'workbench.action.browser.clearWorkspaceStorage' not found)"),
    (True, ["ok"], "not cleared: VS Code's clear failed (no reason given)"),
])
def test_clear_signins_never_claims_a_clear_that_did_not_happen(tmp_path, monkeypatch, capsys, running, answer, said):
    jobs, browser = link_setup(tmp_path, monkeypatch, running=running)
    with FakeWindow(tmp_path, clear_answer=answer) as window, pytest.raises(SystemExit) as stop:
        jobs.clear_signins(wait=5, answer_wait=SILENT_WINDOW_WAIT_S if answer == "silent" else jobs.CLEAR_WAIT)
    assert str(stop.value).startswith(said) and capsys.readouterr().out == "" and browser == []
    assert window.cleared == int(running)
    assert not (tmp_path / jobs.LINK_DIR).exists() or list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_clear_signins_window_without_its_browser_takes_nothing(tmp_path, monkeypatch):
    # VS Code before 1.109 leaves every request alone (extension.js takeLink) => taken back
    jobs, _ = link_setup(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as stop:
        jobs.clear_signins(wait=0)
    assert str(stop.value).startswith("not cleared: ") and list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def profile_paths(tmp_path, monkeypatch):
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    return launch.vscode_paths()


def write_storage(paths, data):
    target = launch.storage_file(paths)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data), encoding="utf-8")


def test_cold_start_creates_profile_and_opens_folder_in_it(tmp_path, monkeypatch):
    # without the profile the window ran the user's own extensions + settings, not Job Finder's
    paths, root = profile_paths(tmp_path, monkeypatch), tmp_path / "Your Name" / "jobs"
    assert launch.ensure_profile(root, paths)
    storage = json.loads(launch.storage_file(paths).read_text(encoding="utf-8"))
    assert storage["userDataProfiles"] == [{"location": "cez-job-finder", "name": cfg.NAME, "icon": "briefcase"}]
    assert storage["profileAssociations"]["workspaces"] == {launch.folder_uri(str(root)): "cez-job-finder"}
    settings = paths.data / "User" / "profiles" / "cez-job-finder" / "settings.json"
    assert json.loads(settings.read_text(encoding="utf-8"))["workbench.welcomePage.walkthroughs.openOnInstall"] is False
    before = launch.storage_file(paths).stat().st_mtime_ns
    assert launch.ensure_profile(root, paths)  # next launch: nothing to change, nothing written
    assert launch.storage_file(paths).stat().st_mtime_ns == before
    assert launch.profile_location(paths) == "cez-job-finder"


def test_running_vscode_leaves_its_state_alone(tmp_path, monkeypatch):
    # VS Code running holds storage.json in memory => a write now is lost or fights it
    paths = profile_paths(tmp_path, monkeypatch)
    write_storage(paths, {"theme": "dark"})
    (paths.data / "code.lock").write_text(str(launch.os.getpid()), encoding="utf-8")
    before = launch.storage_file(paths).read_bytes()
    assert not launch.ensure_profile(tmp_path / "jobs", paths)
    assert launch.storage_file(paths).read_bytes() == before
    assert not (paths.data / "User" / "profiles").exists()
    (paths.data / "code.lock").write_text("999999999", encoding="utf-8")  # crashed: stale lock
    assert launch.ensure_profile(tmp_path / "jobs", paths)


def test_users_other_profiles_and_folders_kept(tmp_path, monkeypatch):
    # dropping the user's own profiles or folder links would lose their setup in VS Code
    paths, root = profile_paths(tmp_path, monkeypatch), tmp_path / "jobs"
    theirs = {"location": "-5a1b2c", "name": "Work", "icon": "code"}
    other = launch.folder_uri(str(tmp_path / "work"))
    write_storage(paths, {"userDataProfiles": [theirs],
                          "profileAssociations": {"workspaces": {other: "-5a1b2c"}, "emptyWindows": {}},
                          "windowsState": {"lastActiveWindow": {"folder": other}}})
    assert launch.ensure_profile(root, paths)
    storage = json.loads(launch.storage_file(paths).read_text(encoding="utf-8"))
    assert storage["userDataProfiles"][0] == theirs and len(storage["userDataProfiles"]) == 2
    assert storage["profileAssociations"] == {"workspaces": {other: "-5a1b2c", launch.folder_uri(str(root)): "cez-job-finder"},
                                              "emptyWindows": {}}
    assert storage["windowsState"] == {"lastActiveWindow": {"folder": other}}


def test_unreadable_vscode_state_never_overwritten(tmp_path, monkeypatch):
    # rewriting a file we could not read would wipe every window + profile VS Code remembers
    paths = profile_paths(tmp_path, monkeypatch)
    launch.storage_file(paths).parent.mkdir(parents=True)
    launch.storage_file(paths).write_text("{half", encoding="utf-8")
    assert not launch.ensure_profile(tmp_path / "jobs", paths)
    assert launch.storage_file(paths).read_text(encoding="utf-8") == "{half"


def test_folder_key_matches_vscode_on_windows_and_mac():
    # key spelled differently from VS Code's => folder opens in the default profile
    assert launch.folder_uri("C:\\Home\\Your Name\\jobs", windows=True) == "file:///c%3A/Home/Your%20Name/jobs"
    assert launch.folder_uri("D:/Jobs \u00d1", windows=True) == "file:///d%3A/Jobs%20%C3%91"
    assert launch.folder_uri("/Users/Your Name/CEZ Job Finder", windows=False) == "file:///Users/Your%20Name/CEZ%20Job%20Finder"
    assert launch.same_folder("file:///C:/Home/Your%20Name/jobs", "C:\\Home\\Your Name\\jobs", windows=True)


def test_old_spelling_of_folder_key_replaced_not_doubled(tmp_path, monkeypatch):
    # two keys for one folder => VS Code picks either profile
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(launch.sys, "platform", "win32")
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: False)
    write_storage(paths, {"profileAssociations": {"workspaces": {"file:///C:/Home/jobs": "__default__profile__"}}})
    assert launch.ensure_profile(Path("C:\\Home\\jobs"), paths)
    storage = json.loads(launch.storage_file(paths).read_text(encoding="utf-8"))
    assert storage["profileAssociations"]["workspaces"] == {"file:///c%3A/Home/jobs": "cez-job-finder"}


def listed(ext_dir, *ids):
    entries = []
    for ident in ids:
        (ext_dir / f"{ident}-1.0.0").mkdir(parents=True, exist_ok=True)
        entries.append({"identifier": {"id": ident}, "version": "1.0.0", "relativeLocation": f"{ident}-1.0.0",
                        "location": {"$mid": 1, "path": str(ext_dir / f"{ident}-1.0.0"), "scheme": "file"}})
    return entries


def test_extension_in_another_profile_does_not_count(tmp_path, monkeypatch):
    # shared extensions folder holds every profile's => a PDF viewer from another profile read as
    # present, never installed into Job Finder's, and resumes showed as binary
    paths = profile_paths(tmp_path, monkeypatch)
    viewer = paths.extensions / "tomoki1207.pdf-1.0.0"
    viewer.mkdir(parents=True)
    (viewer / "package.json").write_text(json.dumps({"contributes": {"customEditors": [
        {"selector": [{"filenamePattern": "*.pdf"}]}]}}), encoding="utf-8")
    (paths.extensions / "extensions.json").write_text(json.dumps(
        listed(paths.extensions, "tomoki1207.pdf", "anthropic.claude-code")), encoding="utf-8")
    assert launch.has_pdf_viewer() and launch.has_claude()  # default profile: its own list
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    assert not launch.has_pdf_viewer() and not launch.has_claude()  # new profile: nothing in it yet
    own = paths.data / "User" / "profiles" / "cez-job-finder" / "extensions.json"
    own.write_text(json.dumps(listed(paths.extensions, "anthropic.claude-code")), encoding="utf-8")
    assert launch.has_claude() and not launch.has_pdf_viewer()
    import ai
    assert ai.current(tmp_path / "no-choice") == "claude"


def profile_extension(paths, ident, version="1.0.0", manifest=None):
    """List `ident` in Job Finder's profile w/ its package.json, as VS Code leaves it."""
    folder = paths.extensions / f"{ident}-{version}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "package.json").write_text(json.dumps({"version": version, **(manifest or {})}), encoding="utf-8")
    own = paths.data / "User" / "profiles" / "cez-job-finder" / "extensions.json"
    entries = json.loads(own.read_text(encoding="utf-8")) if own.exists() else []
    entries = [e for e in entries if e["identifier"]["id"] != ident]
    entries.append({"identifier": {"id": ident}, "version": version, "relativeLocation": folder.name})
    own.write_text(json.dumps(entries), encoding="utf-8")


PDF_MANIFEST = {"contributes": {"customEditors": [{"selector": [{"filenamePattern": "*.pdf"}]}]}}


@pytest.mark.parametrize("choice, ai_ext", [("claude", "anthropic.claude-code"), ("chatgpt", "openai.chatgpt"),
                                            ("copilot", None)])
def test_one_install_call_for_only_what_the_profile_lacks(tmp_path, monkeypatch, choice, ai_ext):
    # one call per extension = ~3 s each at every launch (one batched call: 3.0 s for all four);
    # one already listed reinstalled = slower launch for nothing; Copilot's chat is built in
    import vscode_ext
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    use_private(monkeypatch, tmp_path)  # INSTALLED_RECORD lands in a throwaway .data
    record = tmp_path / ".data" / launch.INSTALLED_RECORD
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    calls = []
    monkeypatch.setattr(launch, "code", lambda args, quiet=False, timeout=None: calls.append(args) or 0)
    assert launch.ensure_extensions(choice)
    assert not record.exists()  # not listed yet => the running window is told nothing
    ours, version = vscode_ext.extension_id(), vscode_ext.manifest()["version"]
    vsix = str(tmp_path / "vsix" / f"{ours}-{version}.vsix")
    wanted = [*([ai_ext] if ai_ext else []), launch.PDF_EXTENSION, launch.YAML_EXTENSION, vsix]
    assert calls == [[*(a for ext in wanted for a in ("--install-extension", ext)), "--force"]]
    assert Path(vsix).exists()
    if ai_ext:
        profile_extension(paths, ai_ext)
    profile_extension(paths, launch.PDF_EXTENSION, manifest=PDF_MANIFEST)
    profile_extension(paths, launch.YAML_EXTENSION)
    profile_extension(paths, ours, version)
    calls.clear()
    assert launch.ensure_extensions(choice) and calls == []  # all listed => no code call at all
    # this release's copy in the profile => the open window learns of it (Today's restart line)
    assert record.read_text(encoding="utf-8") == f"{version}\n"
    profile_extension(paths, ours, "0.0.1")  # last release's copy => this one, nothing else
    assert launch.ensure_extensions(choice) and calls == [["--install-extension", vsix, "--force"]]


def test_installed_folder_names_the_window_extension_by_id_and_never_builds(tmp_path, monkeypatch):
    # no .git => no vsix to build; the Marketplace copy is the one to install (by_id)
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    ours = vscode_ext.extension_id()
    assert (ours, f"{launch.cfg.NAME}'s window") in launch.missing_extensions(None)
    assert not (tmp_path / "vsix").exists()
    profile_extension(paths, ours, "0.0.1")  # any listed version stays: `jobs.py update` moves it on
    assert ours not in [ext for ext, _ in launch.missing_extensions(None)]


def test_developer_checkout_installs_its_built_vsix_not_the_id(tmp_path, monkeypatch):
    # a checkout's own edits would be replaced by the Marketplace copy (by_id)
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(launch, "developer_checkout", lambda: True)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    args = [ext for ext, _ in launch.missing_extensions(None)]
    assert str(tmp_path / "vsix") in " ".join(args) and vscode_ext.extension_id() not in args


def test_install_by_id_runs_the_newest_install_and_never_raises(monkeypatch):
    # offline or a slow Marketplace must not stop an update (by_id)
    import subprocess
    calls = []
    monkeypatch.setattr(launch, "code", lambda args, quiet=False, timeout=None: calls.append((args, quiet, timeout)) or 0)
    assert launch.install_newest_window_extension()
    assert calls == [(["--install-extension", vscode_ext.extension_id(), "--force"], True, launch.INSTALL_BY_ID_TIMEOUT)]
    monkeypatch.setattr(launch, "code", lambda args, quiet=False, timeout=None: 1)
    assert launch.install_newest_window_extension() is False

    def hung(args, quiet=False, timeout=None):
        raise subprocess.TimeoutExpired("code", timeout)
    monkeypatch.setattr(launch, "code", hung)
    assert launch.install_newest_window_extension() is False
    monkeypatch.setattr(launch, "code", lambda *a, **k: sys.exit("VS Code not found"))
    assert launch.install_newest_window_extension() is False


def test_window_update_installs_by_id_outside_a_checkout_only(monkeypatch):
    # by_id: the newest Marketplace build first, then the rest as before
    steps = []
    monkeypatch.setattr(launch, "profile_location", lambda *a, **k: "x")
    monkeypatch.setattr(launch, "code_command", lambda args: ["code"])
    monkeypatch.setattr(launch, "chosen_ai", lambda: None)
    monkeypatch.setattr(launch, "window_behind", lambda *a, **k: False)
    monkeypatch.setattr(launch, "install_newest_window_extension", lambda: steps.append("id"))
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: steps.append("rest"))
    monkeypatch.setattr(launch, "developer_checkout", lambda: False)
    launch.window_update()
    assert steps == ["id", "rest"]
    steps.clear()
    launch.window_update(fetch=False)  # update.main asked the Marketplace in this start already
    assert steps == ["rest"]
    steps.clear()
    monkeypatch.setattr(launch, "developer_checkout", lambda: True)
    launch.window_update()
    assert steps == ["rest"]


def test_quiet_code_call_holds_no_pipe_so_its_time_limit_holds(monkeypatch):
    # measured 2026-12-22 on Windows: with pipes, a 2 s limit returned after 8.1 s, because the
    # process that code.cmd starts keeps the pipes open after cmd.exe is killed
    import subprocess
    seen = {}
    monkeypatch.setattr(launch, "code_command", lambda args: ["code", *args])
    monkeypatch.setattr(launch.subprocess, "run", lambda command, **kw: seen.update(kw) or type("R", (), {"returncode": 0}))
    assert launch.code(["--version"], quiet=True, timeout=5) == 0
    assert seen["stdout"] is subprocess.DEVNULL and seen["stderr"] is subprocess.DEVNULL
    assert "capture_output" not in seen and seen["timeout"] == 5
    launch.code(["--version"])
    assert seen["stdout"] is None and seen["stderr"] is None


def test_users_own_pdf_viewer_in_the_profile_kept(tmp_path, monkeypatch):
    # two viewers claiming .pdf => VS Code asks which editor on every single click
    paths = profile_paths(tmp_path, monkeypatch)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    profile_extension(paths, "someone.elses-pdf-viewer", manifest=PDF_MANIFEST)
    assert launch.PDF_EXTENSION not in [ext for ext, _ in launch.missing_extensions(None)]


def test_every_code_call_lands_in_job_finders_profile_once_made(tmp_path, monkeypatch):
    # w/o --profile, installs went to the default profile (reinstalled at every launch, never
    # seen by the window) and an opened file could land in a default-profile window
    import jobs
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    scratch = ["/bin/code", "--user-data-dir", str(paths.data), "--extensions-dir", str(paths.extensions),
               "--shared-data-dir", str(paths.shared)]
    assert launch.code_command(["x"]) == [*scratch, "x"]  # not made yet: an unknown name fails the call
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    assert launch.code_command(["x"]) == [*scratch, "--profile", "CEZ Job Finder", "x"]
    runs = []
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or type("R", (), {"returncode": 0}))
    launch.code(["--install-extension", launch.YAML_EXTENSION])
    page = tmp_path / "Job posting.md"
    page.write_text("x", encoding="utf-8")
    jobs.open_for_user(str(page))
    assert [r[7:9] for r in runs] == [["--profile", "CEZ Job Finder"]] * 2


def test_code_calls_built_in_one_place():
    # a call site building its own command skipped --profile => installed into or opened in the
    # default profile; every call site named here so a new one is a deliberate choice
    import ast
    sites = {}
    for name in "jobs.py", "ai.py", "launch.py":
        tree = ast.parse((cfg.APP / name).read_text(encoding="utf-8"))
        for func in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
            for call in (c for c in ast.walk(func) if isinstance(c, ast.Call)):
                callee = ast.unparse(call.func)
                if callee in ("code", "launch.code", "code_command", "launch.code_command"):
                    sites.setdefault(name, set()).add(func.name)
                if callee == "shutil.which" and ast.unparse(call.args[0]) in ("'code'", '"code"'):
                    sites.setdefault(name, set()).add(f"which:{func.name}")
    assert sites == {"jobs.py": {"open_for_user"},
                     "launch.py": {"which:code_command", "code", "uninstall_from",
                                   "ensure_extensions", "install_newest_window_extension", "open_window",
                                   "window_update"}}


def as_cmd(monkeypatch):
    monkeypatch.setattr(launch.sys, "platform", "win32")
    monkeypatch.setenv("ComSpec", "C:/W/cmd.exe")
    monkeypatch.setenv("JOBS_TEST_SET", "x")
    monkeypatch.setattr(launch.subprocess, "CREATE_NO_WINDOW", 0, raising=False)


def test_a_cmd_start_quotes_every_part(monkeypatch):
    # code.cmd runs through cmd.exe: a profile `R&D` unquoted ran `code --profile R`, then the program `D`
    as_cmd(monkeypatch)
    line = launch.cmd_line(["C:/VS Code/bin/code.cmd", "--profile", "R&D", "--uninstall-extension", "a.b"])
    assert line == '"C:/W/cmd.exe" /d /s /c ""C:/VS Code/bin/code.cmd" "--profile" "R&D" "--uninstall-extension" "a.b""'
    assert launch.cmd_line(["C:/VS Code/Code.exe", "R&D"]) == ["C:/VS Code/Code.exe", "R&D"]  # no cmd.exe: Python's own quoting
    # a lone % and a pair that names no variable stay as they are in cmd.exe: a job folder "50% travel - 100% remote" opens
    assert "50% travel - 100% remote" in launch.cmd_line(["code.cmd", "50% travel - 100% remote"])


@pytest.mark.parametrize("part", ['say "hi"', "a\nb", "C:\\", "%JOBS_TEST_SET%", "x%jobs_test_set:~0,1%", "%CD%", "50%JOBS_TEST_SET%"])
def test_a_cmd_start_refuses_what_quotes_cannot_carry(monkeypatch, part):
    as_cmd(monkeypatch)
    with pytest.raises(ValueError):
        launch.cmd_line(["code.cmd", "--profile", part])


def test_a_cmd_start_is_only_for_windows(monkeypatch):
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    assert launch.cmd_line(["/bin/code.cmd", 'a"b&c']) == ["/bin/code.cmd", 'a"b&c']


def test_window_setup_says_what_it_does_and_falls_back_while_vscode_runs(tmp_path, monkeypatch, capsys):
    # installer terminal is the only place an install failure shows (launcher output goes nowhere)
    import vscode_ext
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(vscode_ext, "program_files", lambda: {})  # subprocess.run is stubbed below: no git archive
    monkeypatch.setattr(launch.cfg, "ensure_private_dirs", lambda: None)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: True)
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    runs = []
    result = type("R", (), {"returncode": 0})
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or result)
    launch.window_setup()  # VS Code open => default profile, as installers did before
    out = capsys.readouterr().out
    assert "next time it starts" in out and "the Claude chat panel" in out and "VS Code is ready." in out
    assert "--profile" not in runs[0] and "anthropic.claude-code" in runs[0]
    for jargon in "profile", "extension", "vsix", "yaml":
        assert jargon not in out.lower(), jargon
    result.returncode = 1
    with pytest.raises(SystemExit):  # installer then installs the AI panel the old way
        launch.window_setup()
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: False)
    monkeypatch.setattr(launch, "PROFILE_MIGRATED", tmp_path / "profile-migrated")
    result.returncode = 0
    runs.clear()
    launch.window_setup()
    assert "own space" in capsys.readouterr().out and runs[0][7:9] == ["--profile", "CEZ Job Finder"]


def state_db(path, rows):
    """VS Code's state.vscdb, same table as VS Code makes it."""
    import sqlite3
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    with db:
        db.execute(launch.ITEM_TABLE)
        db.executemany("INSERT INTO ItemTable (key, value) VALUES (?, ?)", rows)
    db.close()


def state_rows(path):
    import sqlite3
    db = sqlite3.connect(path)
    try:
        return dict(db.execute("SELECT key, value FROM ItemTable").fetchall())
    finally:
        db.close()


MODEL = "chat.currentLanguageModel.panel"


def test_model_pick_zoom_and_text_size_follow_into_the_profile_once(tmp_path, monkeypatch):
    # new profile starts on Copilot's automatic model (fails tailored resumes) and at default zoom
    paths, marker = profile_paths(tmp_path, monkeypatch), tmp_path / "data" / "profile-migrated"
    state_db(paths.global_storage / "state.vscdb", [(MODEL, "copilot/claude-sonnet"), (f"{MODEL}.isDefault", "false"),
                                                     ("sync.enable", "true"), ("other.key", "x")])
    paths.settings.write_text('{\n  // mine\n  "window.zoomLevel": 1.5,\n  "editor.fontSize": 16,\n  "editor.tabSize": 8,\n}\n',
                              encoding="utf-8")
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    launch.migrate_profile(paths, marker)
    profile = paths.data / "User" / "profiles" / "cez-job-finder"
    assert state_rows(profile / "globalStorage" / "state.vscdb") == {MODEL: "copilot/claude-sonnet", f"{MODEL}.isDefault": "false"}
    settings = launch.settings_values((profile / "settings.json").read_text(encoding="utf-8"))
    assert settings["window.zoomLevel"] == 1.5 and settings["editor.fontSize"] == 16 and "editor.tabSize" not in settings
    assert marker.read_text(encoding="utf-8") == "model: copied\n"
    # run once: a pick changed later in the default profile never overwrites the profile's
    state_db(paths.global_storage / "state.vscdb", [(MODEL, "copilot/gpt-auto")])
    launch.migrate_profile(paths, marker)
    assert state_rows(profile / "globalStorage" / "state.vscdb")[MODEL] == "copilot/claude-sonnet"


def test_pick_already_made_in_the_profile_kept(tmp_path, monkeypatch):
    # the user's choice inside Job Finder overwritten by an older one from their other work
    paths = profile_paths(tmp_path, monkeypatch)
    state_db(paths.global_storage / "state.vscdb", [(MODEL, "copilot/gpt-auto")])
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    own = paths.data / "User" / "profiles" / "cez-job-finder" / "globalStorage" / "state.vscdb"
    state_db(own, [(MODEL, "copilot/claude-sonnet")])
    settings = paths.data / "User" / "profiles" / "cez-job-finder" / "settings.json"
    settings.write_text('{"editor.fontSize": 20}', encoding="utf-8")
    paths.settings.write_text('{"editor.fontSize": 12}', encoding="utf-8")
    launch.migrate_profile(paths, tmp_path / "marker")
    assert state_rows(own)[MODEL] == "copilot/claude-sonnet"
    assert launch.settings_values(settings.read_text(encoding="utf-8")) == {"editor.fontSize": 20}


def test_nothing_to_copy_or_unreadable_state_is_no_error(tmp_path, monkeypatch):
    # a launch that stops on a broken VS Code state file never opens the window at all
    paths, marker = profile_paths(tmp_path, monkeypatch), tmp_path / "marker"
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    launch.migrate_profile(paths, marker)  # fresh VS Code: no state db, no settings
    assert marker.read_text(encoding="utf-8") == "model: not copied\n"
    marker.unlink()
    paths.global_storage.joinpath("state.vscdb").write_bytes(b"not a database")
    launch.migrate_profile(paths, marker)
    assert marker.read_text(encoding="utf-8") == "model: not copied\n"
    assert not (paths.data / "User" / "profiles" / "cez-job-finder" / "globalStorage").exists()


def test_running_vscode_profile_state_untouched(tmp_path, monkeypatch):
    # VS Code running holds the state db open => our write lost or the user's pick clobbered
    paths, marker = profile_paths(tmp_path, monkeypatch), tmp_path / "marker"
    state_db(paths.global_storage / "state.vscdb", [(MODEL, "copilot/claude-sonnet"), ("sync.enable", "true")])
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    (paths.data / "code.lock").write_text(str(launch.os.getpid()), encoding="utf-8")
    launch.migrate_profile(paths, marker)
    assert not marker.exists() and not (paths.data / "User" / "profiles" / "cez-job-finder" / "globalStorage").exists()
    assert not paths.settings.exists()


def test_ai_found_from_its_extension_is_written_down(tmp_path, monkeypatch):
    # installs before the choice file: the window extension saw no AI and every Today button copied
    import ai
    choice = tmp_path / "ai"
    monkeypatch.setattr(ai, "CHOICE_FILE", choice)
    monkeypatch.setattr(ai, "current", lambda: "claude")
    assert launch.chosen_ai() == "claude"
    assert choice.read_text(encoding="utf-8").strip() == "claude"


def test_profile_waiting_on_a_cold_start_is_flagged_for_the_window(tmp_path):
    # VS Code left open => no profile, and nothing told the user to quit it once
    flag = tmp_path / "profile-pending"
    launch.mark_profile_pending(flag)
    assert "quit VS Code" in flag.read_text(encoding="utf-8")


def views_state(paths):
    return paths.data / "User" / "profiles" / "cez-job-finder" / "globalStorage" / "state.vscdb"


def test_outline_and_timeline_hidden_under_the_file_list_once(tmp_path, monkeypatch):
    # Outline + Timeline under the file list made the window read as a code editor
    paths = profile_paths(tmp_path, monkeypatch)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    launch.hide_side_views(paths)
    views = json.loads(state_rows(views_state(paths))[launch.VIEWS_KEY])
    assert views == [{"id": "outline", "isHidden": True}, {"id": "timeline", "isHidden": True}]
    assert "workbench.explorer.fileView" not in str(views)  # file list never hidden
    # user shows Outline again later => next cold start leaves it shown
    state_db(views_state(paths), [(launch.VIEWS_KEY, '[{"id":"outline","isHidden":false}]')])
    launch.hide_side_views(paths)
    assert json.loads(state_rows(views_state(paths))[launch.VIEWS_KEY]) == [{"id": "outline", "isHidden": False}]


def test_hiding_views_keeps_what_vscode_wrote(tmp_path, monkeypatch):
    # rewriting VS Code's own list lost the file list's place or another view the user hid
    paths = profile_paths(tmp_path, monkeypatch)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    written = [{"id": "workbench.explorer.fileView", "isHidden": False, "order": 0},
               {"id": "outline", "isHidden": False, "order": 2}, "npm"]
    state_db(views_state(paths), [(launch.VIEWS_KEY, json.dumps(written)), (MODEL, "copilot/claude-sonnet")])
    launch.hide_side_views(paths)
    rows = state_rows(views_state(paths))
    assert json.loads(rows[launch.VIEWS_KEY]) == [written[0], "npm", {"id": "outline", "isHidden": True, "order": 2},
                                                  {"id": "timeline", "isHidden": True}]
    assert rows[MODEL] == "copilot/claude-sonnet"


def test_jobs_panel_placed_above_the_file_list_once(tmp_path, monkeypatch):
    # an extension's view lands under the file list + Outline, out of sight; moved by the user => stays
    paths = profile_paths(tmp_path, monkeypatch)
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    launch.hide_side_views(paths)
    launch.place_jobs_view(paths)
    views = json.loads(state_rows(views_state(paths))[launch.VIEWS_KEY])
    assert views[-1] == {"id": "cezJobFinder.jobs", "isHidden": False, "order": -1}
    assert {"id": "outline", "isHidden": True} in views  # the other step's change kept
    moved = [{"id": "cezJobFinder.jobs", "isHidden": True, "order": 3}]
    state_db(views_state(paths), [(launch.VIEWS_KEY, json.dumps(moved))])
    launch.place_jobs_view(paths)
    assert json.loads(state_rows(views_state(paths))[launch.VIEWS_KEY]) == moved
    # id the extension contributes (package.json) = the one placed
    assert launch.JOBS_VIEW == vscode_ext.manifest()["contributes"]["views"]["explorer"][0]["id"]


def test_hiding_views_never_touches_a_running_or_unreadable_state(tmp_path, monkeypatch):
    # VS Code running holds the db open; a value it wrote we can't read must never be replaced
    paths = profile_paths(tmp_path, monkeypatch)
    launch.hide_side_views(paths)  # no profile yet: nothing, no error
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    state_db(views_state(paths), [(launch.VIEWS_KEY, "not json")])
    launch.hide_side_views(paths)
    assert state_rows(views_state(paths)) == {launch.VIEWS_KEY: "not json"}
    views_state(paths).unlink()
    (paths.data / "code.lock").write_text(str(launch.os.getpid()), encoding="utf-8")
    launch.hide_side_views(paths)
    assert not views_state(paths).exists()
    views_state(paths).write_bytes(b"not a database")
    (paths.data / "code.lock").unlink()
    launch.hide_side_views(paths)  # broken db: launch carries on


def trust_list(state):
    return json.loads(state_rows(state)[launch.TRUST_KEY])["uriTrustInfo"]


def shared_state(paths):
    return paths.shared / "sharedStorage" / "state.vscdb"


def test_folder_trusted_so_a_dock_open_still_runs_the_ai_panel(tmp_path, monkeypatch):
    # opened from the Dock / recent folders => Restricted Mode: Claude + PDF viewer never ran
    paths = profile_paths(tmp_path, monkeypatch)
    root = tmp_path / "jobs"
    launch.ensure_folder_trusted(root, paths)
    # VS Code never started: default db, VS Code moves it to its shared store on first read
    default = paths.global_storage / "state.vscdb"
    assert trust_list(default) == [{"uri": launch.trust_uri(root), "trusted": True}]
    launch.ensure_folder_trusted(root, paths)  # once only
    assert len(trust_list(default)) == 1
    # VS Code already moved the key into the shared store => written there, other folders kept
    other = {"uri": {"$mid": 1, "path": "/Users/Your Name/code", "scheme": "file"}, "trusted": True}
    state_db(shared_state(paths), [(launch.MIGRATED_KEY, json.dumps([launch.TRUST_KEY])),
                                   (launch.TRUST_KEY, json.dumps({"uriTrustInfo": [other]}))])
    launch.ensure_folder_trusted(root, paths)
    assert trust_list(shared_state(paths)) == [other, {"uri": launch.trust_uri(root), "trusted": True}]


def test_trust_written_where_vscode_reads_it(tmp_path, monkeypatch):
    # written to the default db after VS Code moved the key => ignored, folder stayed untrusted
    paths = profile_paths(tmp_path, monkeypatch)
    root = tmp_path / "jobs"
    state_db(shared_state(paths), [(launch.MIGRATED_KEY, json.dumps([launch.TRUST_KEY]))])
    launch.ensure_folder_trusted(root, paths)
    assert trust_list(shared_state(paths))[0]["uri"] == launch.trust_uri(root)
    assert not (paths.global_storage / "state.vscdb").exists()
    # shared store there but key not moved yet => default db, so the folders it holds move together
    shared_state(paths).unlink()
    state_db(shared_state(paths), [(launch.MIGRATED_KEY, "[]")])
    launch.ensure_folder_trusted(root, paths)
    assert launch.TRUST_KEY not in state_rows(shared_state(paths))
    assert trust_list(paths.global_storage / "state.vscdb")[0]["uri"] == launch.trust_uri(root)


def test_trust_never_touches_a_running_or_unreadable_store(tmp_path, monkeypatch):
    # VS Code running writes its own copy back on quit; a value we can't read must never be replaced
    paths = profile_paths(tmp_path, monkeypatch)
    root = tmp_path / "jobs"
    state_db(shared_state(paths), [(launch.TRUST_KEY, "not json")])
    launch.ensure_folder_trusted(root, paths)
    assert state_rows(shared_state(paths)) == {launch.TRUST_KEY: "not json"}
    shared_state(paths).unlink()
    paths.data.mkdir(parents=True, exist_ok=True)
    (paths.data / "code.lock").write_text(str(launch.os.getpid()), encoding="utf-8")
    launch.ensure_folder_trusted(root, paths)
    assert not (paths.global_storage / "state.vscdb").exists()
    (paths.data / "code.lock").unlink()
    shared_state(paths).write_bytes(b"not a database")
    launch.ensure_folder_trusted(root, paths)  # broken store: launch carries on


def test_trust_uri_matches_vscode_on_windows():
    # backslash path never matched the open folder => untrusted on Windows
    assert launch.trust_uri("C:\\Users\\Your Name\\jobs", windows=True) == {
        "$mid": 1, "path": "/C:/Users/Your Name/jobs", "scheme": "file"}
    assert launch.trust_uri("/Users/Your Name/jobs/", windows=False)["path"] == "/Users/Your Name/jobs"


def test_start_shortcut_reads_back_target_icon_and_app_id():
    # wrong bytes => Windows ignores the shortcut => toast still says "Windows PowerShell"
    import shortcut
    target = r"C:\Users\Your Name\jobs\app\install\start-windows.bat"
    data = shortcut.build(target, r"C:\Users\Your Name\jobs\app\install\icon.ico",
                          r"C:\Users\Your Name\jobs\app\install", notify.APP_ID)
    back = shortcut.parse(data)
    assert back["target"] == target
    assert back["icon"].endswith(r"\icon.ico")
    assert back["working_dir"].endswith(r"\install")
    assert back["app_id"] == "CEZ.JobFinder"
    assert back["show"] == shortcut.SHOW_MINIMIZED
    assert data[:4] == b"\x4c\0\0\0" and data[-4:] == b"\0\0\0\0"


def test_start_shortcut_written_once_and_rewritten_when_moved(tmp_path, monkeypatch):
    # stale target after the folder moved => Start Menu entry + toast id point at nothing
    import shortcut
    link = tmp_path / "Programs" / "CEZ Job Finder.lnk"
    launch.ensure_start_shortcut(link)
    assert shortcut.parse(link.read_bytes())["target"] == str(launch.WINDOWS_LAUNCHER)
    link.write_bytes(b"old")
    launch.ensure_start_shortcut(link)
    assert shortcut.parse(link.read_bytes())["app_id"] == notify.APP_ID


def test_scratch_run_leaves_the_owners_toast_click_and_start_menu_entry(tmp_path, monkeypatch):
    # Windows holds one of each for a user. A scratch launch that writes them aims the owner's
    # morning toast and Start Menu entry at the scratch copy.
    wired = []
    monkeypatch.setattr(launch, "register_protocol", lambda: wired.append("protocol"))
    monkeypatch.setattr(launch, "ensure_start_shortcut", lambda: wired.append("start menu"))
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    launch.ensure_toast_wiring()
    assert wired == []
    monkeypatch.delenv(launch.SCRATCH_ENV)
    launch.ensure_toast_wiring()
    assert wired == ["protocol", "start menu"]


def test_toast_uses_our_name_only_when_shortcut_exists(tmp_path):
    # our id w/o its shortcut => Windows has no such app => no notification at all
    link = tmp_path / "CEZ Job Finder.lnk"
    assert notify.app_id(link) == notify.POWERSHELL_APP_ID
    link.write_bytes(b"x")
    assert notify.app_id(link) == notify.APP_ID


def test_toast_first_under_our_name_is_not_read_as_switched_off():
    # measured 2026-12-10: get_Setting threw 'Element not found' for our id until one toast showed; the
    # property form swallowed it => '' => every first toast refused as off
    script = notify.windows_script("t", "b", notify.APP_ID)
    ours = script.index(f"CreateToastNotifier('{notify.APP_ID}')")
    assert ours < script.index(f"catch {{ $s = [string]$m::CreateToastNotifier('{notify.POWERSHELL_APP_ID}').get_Setting()")
    assert "$n.Setting" not in script


def test_ai_still_found_when_the_new_profile_has_no_extensions_yet(tmp_path, monkeypatch):
    # first cold start into the CEZ profile: its list is empty, the user's Claude lives in the
    # default profile => no AI found, none installed, window without its chat
    import ai
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "s"))
    paths = launch.vscode_paths()
    paths.extensions.mkdir(parents=True)
    (paths.extensions / "extensions.json").write_text(
        '[{"identifier": {"id": "anthropic.claude-code"}, "version": "2.1.289", '
        '"relativeLocation": "anthropic.claude-code-2.1.289"}]', encoding="utf-8")
    (paths.extensions / "anthropic.claude-code-2.1.289").mkdir()
    monkeypatch.setattr(launch, "profile_location", lambda p=None: "cez-job-finder")
    assert ai.current(tmp_path / "no-choice-file") == "claude"


def behind_setup(tmp_path, monkeypatch, installed="0.25.1"):
    import vscode_ext
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: False)  # profile made at a cold start
    assert launch.ensure_profile(tmp_path / "jobs", paths)
    if installed:
        profile_extension(paths, vscode_ext.extension_id(), installed)
    data = tmp_path / ".data"
    data.mkdir()
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: True)
    return paths, data


def running_record(data, version, pid=None):
    record = {"version": version, "pid": os.getpid() if pid is None else pid, "at": "2026-10-05T12:00:00Z"}
    (data / launch.RUNNING_RECORD).write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("running, alive, expected", [
    ("0.25.0", True, True),   # update installed 0.25.1 while the window ran 0.25.0 (owner 2026-10-05)
    ("0.24.9", True, True),
    ("0.25.1", True, False),  # restarted since
    ("0.26.0", True, False),
    ("0.25.0", False, False),  # window closed (Mac: VS Code stays up) => the next one loads 0.25.1
    ("x", True, False),
])
def test_window_behind_compares_the_running_window_with_the_installed_copy(tmp_path, monkeypatch, running, alive, expected):
    paths, data = behind_setup(tmp_path, monkeypatch)
    running_record(data, running)
    monkeypatch.setattr(launch, "process_alive", lambda pid: alive)
    assert launch.window_behind(data, paths) is expected


def test_window_behind_says_no_when_it_cant_tell(tmp_path, monkeypatch):
    # a wrong "restart" line costs more than a missing one
    paths, data = behind_setup(tmp_path, monkeypatch)
    running_record(data, "0.25.0")
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: False)
    assert not launch.window_behind(data, paths)  # VS Code not running
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: True)
    (data / launch.RUNNING_RECORD).write_text("{half", encoding="utf-8")
    assert not launch.window_behind(data, paths)
    paths, data = behind_setup(tmp_path / "none", monkeypatch, installed=None)
    running_record(data, "0.25.0")
    assert not launch.window_behind(data, paths)  # ours not listed in the profile


def test_window_behind_without_a_record_only_when_a_window_came_up_this_run(tmp_path, monkeypatch):
    # extensions before 0.25 write no record: a window that signalled ready since VS Code started
    # runs one of them; ready from an earlier run says nothing about this one
    paths, data = behind_setup(tmp_path, monkeypatch)
    paths.data.mkdir(parents=True, exist_ok=True)
    lock, ready = paths.data / "code.lock", data / launch.READY_MARKER
    lock.write_text(f"{os.getpid()}\n", encoding="utf-8")
    assert not launch.window_behind(data, paths)  # no ready signal at all
    ready.write_text("x\n", encoding="utf-8")
    os.utime(lock, (1000, 1000))
    os.utime(ready, (2000, 2000))
    assert launch.window_behind(data, paths)
    os.utime(ready, (500, 500))
    assert not launch.window_behind(data, paths)


def test_window_update_installs_now_and_says_how_to_finish(tmp_path, monkeypatch, capsys):
    # owner 2026-10-05: 0.24 shipped, the open window kept running 0.19 and links quietly went to
    # the browser - nobody said a restart was needed
    installs = []
    use_private(monkeypatch, tmp_path)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "copilot")
    monkeypatch.setattr(launch, "ensure_extensions", lambda choice: installs.append(choice) or True)
    monkeypatch.setattr(launch, "code_command", lambda args: ["/bin/code", *args])
    monkeypatch.setattr(launch, "profile_location", lambda: None)
    launch.window_update()  # no profile yet => the next launch makes it + installs there
    assert installs == [] and capsys.readouterr().out == ""
    monkeypatch.setattr(launch, "profile_location", lambda: "cez-job-finder")
    monkeypatch.setattr(launch, "window_behind", lambda: False)
    launch.window_update()
    assert installs == ["copilot"] and capsys.readouterr().out == ""
    monkeypatch.setattr(launch, "window_behind", lambda: True)
    launch.window_update()
    assert capsys.readouterr().out == launch.RESTART_LINE + "\n"


def test_restart_line_plain_words():
    # closing the window is enough, VS Code left running or not (app-window.md #u): no Quit menu
    assert "close its window" in launch.RESTART_LINE and "Desktop icon" in launch.RESTART_LINE
    for line in launch.RESTART_LINE, launch.BEHIND:
        for jargon in "extension", "profile", "version 0", "reload":
            assert jargon not in line.lower(), jargon


def test_open_link_says_restart_when_the_window_runs_the_old_extension(tmp_path, monkeypatch, capsys):
    # the old window has no link watcher => the browser, then why + how to finish the update
    jobs, browser = link_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(launch, "window_behind", lambda: True)
    jobs.open_for_user(POSTING, wait=0)
    assert browser == [POSTING]
    assert capsys.readouterr().out == f"{jobs.IN_BROWSER}\n{launch.BEHIND}. {launch.RESTART_LINE}\n"
    jobs.open_for_user(POSTING, outside=True, wait=0)  # asked for the browser => nothing to explain
    assert capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"


def test_sign_in_sites_trusted_so_no_open_website_box(tmp_path, monkeypatch):
    # VS Code's "Do you want Code to open the external website?" box stopped people at sign-in
    paths = profile_paths(tmp_path, monkeypatch)
    default = paths.global_storage / "state.vscdb"
    launch.ensure_sign_in_sites_trusted(paths)
    assert json.loads(state_rows(default)[launch.LINK_TRUST_KEY]) == list(launch.SIGN_IN_SITES)
    launch.ensure_sign_in_sites_trusted(paths)  # once: nothing added twice
    assert json.loads(state_rows(default)[launch.LINK_TRUST_KEY]) == list(launch.SIGN_IN_SITES)
    # key moved to the shared store => written there, their own entries kept first
    state_db(shared_state(paths), [(launch.MIGRATED_KEY, json.dumps([launch.LINK_TRUST_KEY])),
                                   (launch.LINK_TRUST_KEY, json.dumps(["https://example.org", "https://claude.ai"]))])
    launch.ensure_sign_in_sites_trusted(paths)
    got = json.loads(state_rows(shared_state(paths))[launch.LINK_TRUST_KEY])
    assert got[:2] == ["https://example.org", "https://claude.ai"] and set(got) == {"https://example.org", *launch.SIGN_IN_SITES}
    # only AI sign-in sites + this app's site: never a wildcard for everything
    assert all(s.startswith("https://") and s != "https://*" and "*" not in s.split("//")[1][1:] for s in launch.SIGN_IN_SITES)


def test_sign_in_sites_never_touch_a_running_or_unreadable_store(tmp_path, monkeypatch):
    paths = profile_paths(tmp_path, monkeypatch)
    state_db(shared_state(paths), [(launch.MIGRATED_KEY, json.dumps([launch.LINK_TRUST_KEY])),
                                   (launch.LINK_TRUST_KEY, "not json")])
    launch.ensure_sign_in_sites_trusted(paths)
    assert state_rows(shared_state(paths))[launch.LINK_TRUST_KEY] == "not json"
    shared_state(paths).unlink()
    paths.data.mkdir(parents=True, exist_ok=True)
    (paths.data / "code.lock").write_text(str(launch.os.getpid()), encoding="utf-8")
    launch.ensure_sign_in_sites_trusted(paths)
    assert not (paths.global_storage / "state.vscdb").exists()


def test_window_start_and_job_check_give_a_windowless_chrome_its_watcher(monkeypatch):
    # a Chrome left with no window before this start has no watcher until a tab is handed out:
    # the user's own Chrome could not open meanwhile (2026-11-23)
    import inspect
    import daily
    from apply import browser
    started = []
    monkeypatch.setattr(browser, "start_watch", lambda: started.append(True))
    launch.watch_chrome()
    assert started == [True]
    # a watcher that can't start never stops the window from opening
    monkeypatch.setattr(browser, "start_watch", lambda: 1 / 0)
    launch.watch_chrome()
    assert "watch_chrome()" in inspect.getsource(launch.open_window)
    assert "launch.watch_chrome()" in inspect.getsource(daily.main)


class FakeUninstall:
    """Stands in for `code --uninstall-extension`: a call that works takes the name out of its
    profile's extension list, as VS Code does; a call given an Exception raises it."""

    def __init__(self, monkeypatch, paths, fails=()):
        self.calls, self.paths, self.fails = [], paths, dict(fails)
        monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
        monkeypatch.setattr(launch.subprocess, "run", self)

    def __call__(self, command, **kw):
        self.calls.append((command, kw))
        own = "--profile" in command
        answer = self.fails.get(own)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            listing(self.paths, own).write_text("[]", encoding="utf-8")
        return type("R", (), {"returncode": answer or 0})


def listing(paths, own):
    return paths.data / "User" / "profiles" / "cez-job-finder" / "extensions.json" if own else paths.extensions / "extensions.json"


def uninstall_setup(tmp_path, monkeypatch, with_profile=True, listed=(True, False)):
    """`listed`: which of these two extension lists name the window extension (True = Job Finder's profile, False = the
    default one). A test of another named profile writes that profile's list itself."""
    paths = profile_paths(tmp_path, monkeypatch)
    if with_profile:
        write_storage(paths, {"userDataProfiles": [{"location": "cez-job-finder", "name": cfg.NAME}]})
    name = vscode_ext.extension_id()
    for own in (True, False) if with_profile else (False,):
        entries = [{"identifier": {"id": name}, "relativeLocation": f"{name}-0.50.0"}] if own in listed else []
        listing(paths, own).parent.mkdir(parents=True, exist_ok=True)
        listing(paths, own).write_text(json.dumps(entries), encoding="utf-8")
    return paths


def test_uninstall_window_extension_calls_both_profiles_and_says_removed(tmp_path, monkeypatch):
    # a call w/o --profile reaches the default profile only, one with it Job Finder's only (app-window.md #y)
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch))
    assert launch.uninstall_window_extension() == (True, f"removed: the {cfg.NAME} add-on from VS Code")
    extension = vscode_ext.extension_id()
    first, second = (c for c, _ in fake.calls)
    assert first[-4:] == ["--profile", cfg.NAME, "--uninstall-extension", extension]
    assert second[-2:] == ["--uninstall-extension", extension]
    assert "--profile" not in fake.calls[1][0]
    assert all(kw["timeout"] == launch.UNINSTALL_TIMEOUT for _, kw in fake.calls)


def test_chat_skill_goes_with_the_extension_and_a_skill_of_the_users_own_stays(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    skill = tmp_path / launch.CHAT_SKILL
    assert launch.remove_chat_skill() is True  # none there
    skill.parent.mkdir(parents=True)
    skill.write_text("my own job-finder skill", encoding="utf-8")
    assert launch.remove_chat_skill() is True and skill.exists()
    skill.write_text(f"---\n---\n{launch.CHAT_SKILL_MARK}", encoding="utf-8")
    assert launch.remove_chat_skill() is True and not skill.parent.exists()


def test_chat_skill_name_and_mark_match_the_extension():
    chat = (cfg.APP / "vscode" / "chat.js").read_text(encoding="utf-8")
    assert f'SKILL_MARK = "{launch.CHAT_SKILL_MARK}"' in chat and f'SKILL_NAME = "{launch.CHAT_SKILL.parent.name}"' in chat


def test_uninstall_window_extension_holds_no_pipe_so_the_time_limit_holds(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch))
    launch.uninstall_window_extension()
    for _, kw in fake.calls:
        assert kw["stdout"] == kw["stderr"] == subprocess.DEVNULL
        assert not kw.get("capture_output") and not kw.get("text")


def test_uninstall_window_extension_calls_only_a_profile_that_lists_it(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch, listed=(False,)))
    assert launch.uninstall_window_extension()[0] is True
    assert len(fake.calls) == 1 and "--profile" not in fake.calls[0][0]


def test_uninstall_window_extension_reaches_a_profile_the_user_made(tmp_path, monkeypatch):
    paths = uninstall_setup(tmp_path, monkeypatch, listed=())
    write_storage(paths, {"userDataProfiles": [{"location": "cez-job-finder", "name": cfg.NAME},
                                               {"location": "abc123", "name": "Work"}]})
    name = vscode_ext.extension_id()
    theirs = paths.data / "User" / "profiles" / "abc123" / "extensions.json"
    theirs.parent.mkdir(parents=True)
    theirs.write_text(json.dumps([{"identifier": {"id": name}, "relativeLocation": f"{name}-0.50.0"}]), encoding="utf-8")
    calls = []

    def run(command, **kw):
        calls.append(command)
        theirs.write_text("[]", encoding="utf-8")
        return type("R", (), {"returncode": 0})

    monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
    monkeypatch.setattr(launch.subprocess, "run", run)
    assert launch.uninstall_window_extension() == (True, f"removed: the {cfg.NAME} add-on from VS Code")
    assert len(calls) == 1 and calls[0][-4:] == ["--profile", "Work", "--uninstall-extension", name]


def test_uninstall_window_extension_without_a_made_profile_calls_the_default_only(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch, with_profile=False))
    assert launch.uninstall_window_extension()[0] is True
    assert len(fake.calls) == 1 and "--profile" not in fake.calls[0][0]


def test_uninstall_window_extension_absent_is_nothing_to_remove_and_runs_nothing(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch, listed=()))
    assert launch.uninstall_window_extension() == (True, f"nothing to remove: the {cfg.NAME} add-on is not in VS Code")
    assert fake.calls == []


@pytest.mark.parametrize("answer", [1, subprocess.TimeoutExpired("code", 1), OSError("no")])
def test_uninstall_window_extension_never_claims_a_removal_that_failed(tmp_path, monkeypatch, answer):
    # the result comes from the lists after the calls, not from an exit code or from words VS Code prints
    FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch), fails={True: answer})
    ok, line = launch.uninstall_window_extension()
    assert ok is False and line.startswith("not sure the CEZ Job Finder add-on is removed")


def test_uninstall_window_extension_listed_but_no_code_command_never_says_removed(tmp_path, monkeypatch):
    uninstall_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(launch.shutil, "which", lambda name: None)
    monkeypatch.setattr(launch.subprocess, "run", lambda *a, **k: 1 / 0)
    ok, line = launch.uninstall_window_extension()
    assert ok is False and "Extensions list" in line


def test_uninstall_window_extension_scratch_run_touches_only_the_scratch_folders(tmp_path, monkeypatch):
    paths = uninstall_setup(tmp_path, monkeypatch)
    fake = FakeUninstall(monkeypatch, paths)
    launch.uninstall_window_extension()
    for command, _ in fake.calls:
        assert command[1:7] == ["--user-data-dir", str(paths.data), "--extensions-dir", str(paths.extensions),
                                "--shared-data-dir", str(paths.shared)]


def test_uninstall_remove_extension_command_prints_the_line_and_exits_by_it(tmp_path, monkeypatch, capsys):
    jobs, _ = link_setup(tmp_path, monkeypatch)
    for ok, code_ in ((True, 0), (False, 1)):
        monkeypatch.setattr(launch, "uninstall_window_extension", lambda ok=ok: (ok, "plain line"))
        monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "remove-extension"])
        with pytest.raises(SystemExit) as stop:
            jobs.main()
        assert stop.value.code == code_ and capsys.readouterr().out == "plain line\n"


def manifest_of(paths, name):
    return paths.extensions / f"{name}-0.50.0" / "package.json"


def retired_setup(tmp_path, monkeypatch, own, default):
    """Job Finder's profile list and the default list, each w/ the ids given; both add-ons' folders can start."""
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(cfg, "DATA", tmp_path / "data")
    for name in (vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID):
        manifest_of(paths, name).parent.mkdir(parents=True, exist_ok=True)
        manifest_of(paths, name).write_text("{}", encoding="utf-8")
    write_storage(paths, {"userDataProfiles": [{"location": "cez-job-finder", "name": cfg.NAME}]})
    for is_own, ids in ((True, own), (False, default)):
        listing(paths, is_own).parent.mkdir(parents=True, exist_ok=True)
        listing(paths, is_own).write_text(json.dumps([{"identifier": {"id": name}, "relativeLocation": f"{name}-0.50.0"}
                                                       for name in ids]), encoding="utf-8")
    calls = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "code")
    monkeypatch.setattr(launch.subprocess, "run", lambda command, **kw: calls.append(command) or type("R", (), {"returncode": 0}))
    monkeypatch.setattr(launch, "missing_extensions", lambda choice: [])
    monkeypatch.setattr(launch, "record_window_installed", lambda: None)
    return calls


def test_the_window_extension_has_the_marketplace_id():
    # the publisher `cez` and the name `job-finder` cannot change after the first publish
    assert vscode_ext.extension_id() == "cez.job-finder" != launch.RETIRED_EXTENSION_ID


def test_retired_add_on_leaves_a_profile_that_lists_the_current_one(tmp_path, monkeypatch):
    # both in one window: the second fails to start, "command already registered" (app-window.md #aa)
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    assert launch.ensure_extensions(None) is True
    assert [c[-4:] for c in calls] == [["--profile", cfg.NAME, "--uninstall-extension", retired]]


def test_retired_add_on_leaves_only_after_the_install_that_adds_the_current_one(tmp_path, monkeypatch):
    # uninstall first => the install then fails (offline) and the window has no add-on at all
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired], default=[])
    paths = launch.vscode_paths()
    monkeypatch.setattr(launch, "missing_extensions", lambda choice: [(current, "the window")])

    def install(args, quiet=False, timeout=None):
        calls.append(["install", *args])
        listing(paths, True).write_text(json.dumps([{"identifier": {"id": name}, "relativeLocation": f"{name}-0.50.0"}
                                                    for name in (retired, current)]), encoding="utf-8")
        return 0
    monkeypatch.setattr(launch, "code", install)
    assert launch.ensure_extensions(None) is True
    assert [c[0] if c[0] == "install" else c[-2] for c in calls] == ["install", "--uninstall-extension"]


def test_a_profile_name_cmd_cannot_carry_is_left_alone(tmp_path, monkeypatch):
    # no call at all for it; the other holders still get theirs, and doctor names the id that stays
    retired = launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[], default=[])
    as_cmd(monkeypatch)
    monkeypatch.setattr(launch.shutil, "which", lambda name: "C:/VS/bin/code.cmd")
    launch.uninstall_from([(["--profile", 'my "own"'], retired), (["--profile", "R&D"], retired)])
    assert len(calls) == 1 and calls[0].endswith('"--profile" "R&D" "--uninstall-extension" "cez-job-finder.window""')


def test_an_install_that_never_ends_does_not_hold_the_start(tmp_path, monkeypatch):
    retired_setup(tmp_path, monkeypatch, own=[], default=[])
    monkeypatch.setattr(launch, "missing_extensions", lambda choice: [("some.extension", "it")])
    seen = {}

    def never_ends(args, quiet=False, timeout=None):
        seen["timeout"] = timeout
        raise launch.subprocess.TimeoutExpired("code", timeout)
    monkeypatch.setattr(launch, "code", never_ends)
    assert launch.ensure_extensions(None) is False and seen["timeout"] == launch.EXTENSIONS_INSTALL_TIMEOUT


def test_retired_add_on_stays_where_the_current_one_is_absent(tmp_path, monkeypatch):
    # an install by id that did not land (offline, no listing) leaves the window its only add-on
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired], default=[retired])
    assert launch.ensure_extensions(None) is True
    assert calls == []
    calls = retired_setup(tmp_path, monkeypatch, own=[current], default=[retired])
    launch.ensure_extensions(None)
    assert calls == []


def test_retired_add_on_gets_one_removal_try_for_each_start(tmp_path, monkeypatch):
    # update, then launch, call this in one start: a call that hangs costs its time limit one time only
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    limits, run = [], launch.subprocess.run
    monkeypatch.setattr(launch.subprocess, "run", lambda command, **kw: limits.append(kw["timeout"]) or run(command, **kw))
    launch.ensure_extensions(None)
    launch.ensure_extensions(None)
    assert len(calls) == 1
    (cfg.DATA / launch.LAUNCH_STAMP).write_text("the next start", encoding="utf-8")
    launch.ensure_extensions(None)
    launch.ensure_extensions(None)
    assert len(calls) == 2
    # the retired id left the list: the record of the try goes too
    listing(launch.vscode_paths(), True).write_text(json.dumps([{"identifier": {"id": current}, "relativeLocation": f"{current}-0.50.0"}]),
                                                    encoding="utf-8")
    launch.ensure_extensions(None)
    assert len(calls) == 2 and not (cfg.DATA / launch.RETIRED_REMOVAL_TRIED).exists()
    assert limits == [launch.RETIRED_REMOVAL_TIMEOUT, launch.RETIRED_REMOVAL_TIMEOUT] != [launch.UNINSTALL_TIMEOUT] * 2


def test_a_try_record_that_cannot_be_deleted_does_not_stop_the_start(tmp_path, monkeypatch):
    retired_setup(tmp_path, monkeypatch, own=[vscode_ext.extension_id()], default=[])
    (cfg.DATA / launch.RETIRED_REMOVAL_TRIED).mkdir(parents=True)  # unlink of a folder raises on every system
    assert launch.ensure_extensions(None) is True


def test_a_list_entry_with_an_absolute_path_names_its_folder(tmp_path):
    # older lists carry no relativeLocation; the path is a file URI path, "/" before a Windows drive letter
    folder = tmp_path / "ext" / "some.extension-1.0.0"
    as_uri_path = folder.as_posix() if folder.as_posix().startswith("/") else "/" + folder.as_posix()
    listing_file = tmp_path / "ext" / "extensions.json"
    listing_file.parent.mkdir(parents=True)
    listing_file.write_text(json.dumps([{"identifier": {"id": "some.extension"}, "location": {"path": as_uri_path}}]), encoding="utf-8")
    assert launch.installed(tmp_path / "ext", listing_file) == {"some.extension": folder}


@pytest.mark.parametrize("folder", ["missing", "unreadable"])
def test_retired_add_on_stays_beside_a_current_one_that_cannot_start(tmp_path, monkeypatch, folder):
    # the list names the current id, its folder is gone or broken: the retired add-on is the window's only one
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    manifest = manifest_of(launch.vscode_paths(), current)
    if folder == "missing":
        manifest.unlink()
        manifest.parent.rmdir()
    else:
        manifest.write_text("{ not json", encoding="utf-8")
    assert launch.ensure_extensions(None) is True
    assert calls == [] and launch.retired_extension_holders() == []


def vs_code_runs(paths):
    lock = paths.data / "code.lock"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    return lock


def test_retired_add_on_stays_while_the_job_finder_window_is_open(tmp_path, monkeypatch):
    # the uninstall call restarts the extension host of an open window (app-window.md #aa)
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    vs_code_runs(launch.vscode_paths())
    cfg.DATA.mkdir(parents=True, exist_ok=True)
    running = cfg.DATA / launch.RUNNING_RECORD
    running.write_text(json.dumps({"version": "0.50.0", "pid": os.getpid()}), encoding="utf-8")
    launch.ensure_extensions(None)
    assert calls == []
    # the window closed, VS Code runs on (a Mac, or another VS Code window): the open window used no try
    running.unlink()
    launch.ensure_extensions(None)
    assert [c[-4:] for c in calls] == [["--profile", cfg.NAME, "--uninstall-extension", retired]]


def test_retired_add_on_stays_in_another_list_while_vs_code_runs(tmp_path, monkeypatch):
    # a window may be open on the default list, and nothing here can tell
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[], default=[retired, current])
    lock = vs_code_runs(launch.vscode_paths())
    launch.ensure_extensions(None)
    assert calls == []
    lock.unlink()
    launch.ensure_extensions(None)
    assert len(calls) == 1 and "--profile" not in calls[0]


def test_uninstall_window_extension_takes_out_the_retired_id_too(tmp_path, monkeypatch):
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[current], default=[retired])
    launch.uninstall_window_extension()
    assert calls[0][-4:] == ["--profile", cfg.NAME, "--uninstall-extension", current]
    assert calls[1][-2:] == ["--uninstall-extension", retired] and "--profile" not in calls[1]
