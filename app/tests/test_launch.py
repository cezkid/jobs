import json
import os
import subprocess
import sys
from pathlib import Path, PureWindowsPath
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
    use_private(monkeypatch, tmp_path)
    steps = []
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch, "missing_extensions", lambda choice: [])
    monkeypatch.setattr(launch, "ensure_extensions", lambda missing: None)
    monkeypatch.setattr(launch, "show_side_tab", lambda: steps.append("side bar"))
    for name in ("unlink_window_profile", "remove_generated_settings", "remove_retired_extension"):
        monkeypatch.setattr(launch, name, lambda name=name: steps.append(name))
    launch.main()
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.startswith(".")) == ["My Jobs", "My Resume", "My Settings"]
    launch.main()  # second launch leaves what is already there alone
    # each of the three needs VS Code closed, so before the side bar starts it; the older extension goes once the new one is in
    assert steps == ["unlink_window_profile", "remove_generated_settings", "remove_retired_extension", "side bar"] * 2


def fake_launch(monkeypatch, tmp_path, missing, show=lambda: None):
    """`launch.main` with its steps in a list; each says if the start's picture had ended."""
    use_private(monkeypatch, tmp_path)
    steps = []

    def mark(name):
        steps.append((name, (cfg.DATA / launch.START_DONE).exists()))

    for name in ("unlink_window_profile", "remove_generated_settings"):
        monkeypatch.setattr(launch, name, lambda: None)
    monkeypatch.setattr(launch, "remove_retired_extension", lambda: mark("retired"))
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch, "missing_extensions", lambda choice: missing)
    monkeypatch.setattr(launch, "ensure_extensions", lambda found: found and mark(tuple(one for one, _ in found)))
    monkeypatch.setattr(launch, "show_side_tab", lambda: (mark("side bar"), show()))
    monkeypatch.setattr(launch, "refresh_today", lambda: mark("today"))
    return steps


def test_only_what_the_side_tab_needs_runs_before_it(tmp_path, monkeypatch):
    # the AI panel is a Marketplace download that the side bar shows without
    missing = [(launch.CLAUDE_EXTENSION, "the Claude chat panel"), ("cez.job-finder", "the side bar")]
    steps = fake_launch(monkeypatch, tmp_path, missing)
    launch.main()
    # the retired extension goes once the new one is in, with VS Code still closed
    assert steps == [(("cez.job-finder",), False), ("retired", False), ("side bar", False),
                     ("today", True), ((launch.CLAUDE_EXTENSION,), True)]


def test_a_panel_that_cannot_be_added_does_not_fail_the_start(tmp_path, monkeypatch):
    # the side bar is up: "could not open VS Code" would be false
    steps = fake_launch(monkeypatch, tmp_path, [(launch.CLAUDE_EXTENSION, "the Claude chat panel")])
    monkeypatch.setattr(launch, "ensure_extensions", lambda found: sys.exit("VS Code not found") if found else True)
    launch.main()
    assert steps[-1] == ("today", True)  # the failure of the panel ends nothing


@pytest.mark.parametrize("failure", [SystemExit("no window"), OSError("disk")])
def test_the_starts_picture_ends_when_the_side_tab_does_not_show(tmp_path, monkeypatch, failure):
    # the picture is on top: it would cover the message that says where to click
    def fail():
        raise failure
    steps = fake_launch(monkeypatch, tmp_path, [(launch.CLAUDE_EXTENSION, "the Claude chat panel")], show=fail)
    with pytest.raises(type(failure)):
        launch.main()
    assert (cfg.DATA / launch.START_DONE).exists()
    assert steps[-1] == ("side bar", False)  # no download before the start script shows its message


class FakeVSCode:
    """`code` calls and the window that takes the request after the call number `takes_after` (None: no window does)."""

    def __init__(self, tmp_path, monkeypatch, is_open, takes_after):
        use_private(monkeypatch, tmp_path)
        cfg.DATA.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("JOBS_DIR", str(launch.cfg.ROOT))
        monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "vscode"))
        self.calls, self.takes_after, self.now = [], takes_after, 0.0
        monkeypatch.setattr(launch, "vscode_running", lambda paths=None: is_open)
        monkeypatch.setattr(launch, "code", self.code)
        monkeypatch.setattr(launch.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(launch.time, "sleep", self.sleep)

    @property
    def request(self):
        return cfg.DATA / launch.SHOW_SIDE

    def code(self, args):
        assert self.request.exists(), "a window that starts at once finds no request"
        self.calls.append(args)
        if len(self.calls) == self.takes_after:
            self.request.unlink()
        return 0

    def sleep(self, seconds):
        self.now += seconds


def test_launch_shows_the_side_tab_in_the_window_the_user_has(tmp_path, monkeypatch):
    fake = FakeVSCode(tmp_path, monkeypatch, is_open=True, takes_after=1)
    launch.show_side_tab()
    assert fake.calls == [["--reuse-window"]] and fake.now == 0


def test_launch_opens_a_window_when_none_takes_the_request(tmp_path, monkeypatch):
    # VS Code open on a profile without the extension
    fake = FakeVSCode(tmp_path, monkeypatch, is_open=True, takes_after=2)
    launch.show_side_tab()
    # without a name, VS Code gives the new window the profile of the window used last
    assert fake.calls == [["--reuse-window"], ["--profile", "Default", "--new-window"]]
    assert launch.SHOW_SIDE_WAIT <= fake.now < launch.SHOW_SIDE_COLD_WAIT


@pytest.mark.parametrize("is_open", [True, False])
def test_launch_that_shows_nothing_says_where_to_click_and_leaves_no_request(tmp_path, monkeypatch, is_open):
    # a request left behind would open the side bar in a window that starts much later
    fake = FakeVSCode(tmp_path, monkeypatch, is_open=is_open, takes_after=None)
    with pytest.raises(SystemExit, match="Click its icon on the left of VS Code"):
        launch.show_side_tab()
    assert not fake.request.exists()


def test_a_program_outside_the_default_folder_shows_in_a_window_on_its_own_folder(tmp_path, monkeypatch):
    # the side bar of any other window shows the default folder's jobs
    fake = FakeVSCode(tmp_path, monkeypatch, is_open=True, takes_after=1)
    monkeypatch.setenv("JOBS_DIR", str(tmp_path / "other"))
    launch.show_side_tab()
    # never `--reuse-window`: the folder would take the place of the user's project
    assert fake.calls == [["--profile", "Default", "--new-window", str(cfg.ROOT)]]


@pytest.mark.parametrize("packs, args", [(None, ["--profile", "Default"]), ("{}", ["--profile", "Default"]),
                                         ('{"de": {}}', []), ("not json", [])])
def test_the_default_profile_is_named_only_in_an_english_vs_code(tmp_path, monkeypatch, packs, args):
    # VS Code translates the default profile's name and makes a new profile for a name it does not find
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path))
    file = launch.vscode_paths().data / "languagepacks.json"
    file.parent.mkdir(parents=True)
    if packs is not None:
        file.write_text(packs, encoding="utf-8")
    assert launch.default_profile_args() == args


def old_window_storage():
    return {"theme": "vs", "userDataProfiles": [{"location": "cez-job-finder", "name": cfg.NAME}, {"location": "work", "name": "Work"}],
            "profileAssociations": {"workspaces": {"file:///jobs": "cez-job-finder", "file:///site": "work"},
                                    "emptyWindows": {"1": "cez-job-finder"}}}


@pytest.mark.parametrize("is_open", [True, False])
def test_the_old_windows_folder_opens_in_the_users_own_profile_again(tmp_path, monkeypatch, is_open):
    paths = launch.VSCodePaths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path)
    file = launch.storage_file(paths)
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps(old_window_storage()), encoding="utf-8")
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: is_open)
    launch.unlink_window_profile(paths)
    want = old_window_storage()
    if not is_open:  # VS Code writes this file over while it runs
        want["profileAssociations"] = {"workspaces": {"file:///site": "work"}, "emptyWindows": {}}
    assert json.loads(file.read_text(encoding="utf-8")) == want
    assert [f.name for f in file.parent.iterdir()] == [file.name]


@pytest.mark.parametrize("text", [None, "not json", "[]", "{}", '{"profileAssociations": {"workspaces": {"file:///a": "b"}}}'])
def test_vs_codes_state_without_the_old_window_stays_as_it_is(tmp_path, monkeypatch, text):
    paths = launch.VSCodePaths(tmp_path, tmp_path, tmp_path, tmp_path, tmp_path)
    file = launch.storage_file(paths)
    file.parent.mkdir(parents=True)
    if text is not None:
        file.write_text(text, encoding="utf-8")
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: False)
    launch.unlink_window_profile(paths)
    assert (file.read_text(encoding="utf-8") if file.exists() else None) == text


def test_an_old_loading_picture_ends(tmp_path):
    launch.end_old_splash(tmp_path)
    assert list(tmp_path.iterdir()) == []  # nothing waits for an answer
    (tmp_path / "splash-start").write_text("", encoding="utf-8")
    launch.end_old_splash(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [launch.SPLASH_DONE]


def test_the_old_windows_settings_go_with_vs_code_closed_and_the_users_own_stay(tmp_path, monkeypatch):
    settings, is_open = tmp_path / "settings.json", [True]
    monkeypatch.setattr(launch, "vscode_running", lambda paths=None: is_open[0])
    launch.remove_generated_settings(settings)
    settings.write_text(f"{launch.GENERATED_MARK}\n{{}}", encoding="utf-8")
    launch.remove_generated_settings(settings)
    assert settings.exists()  # an open window of the older program reads it
    is_open[0] = False
    launch.remove_generated_settings(settings)
    assert not settings.exists()
    settings.write_text('{"editor.fontSize": 14}', encoding="utf-8")
    launch.remove_generated_settings(settings)
    assert settings.exists()


def test_each_update_brings_the_computer_up_to_this_program(monkeypatch):
    # the Desktop icon may never be clicked: `jobs.py update` runs this, from the side bar too
    steps = []
    for name in ("end_old_splash", "ensure_toast_wiring", "ensure_windows_icon", "ensure_mac_icon", "ensure_schedule",
                 "watch_chrome"):
        monkeypatch.setattr(launch, name, lambda name=name: steps.append(name))
    monkeypatch.setattr(launch.cfg, "ensure_private_dirs", lambda: None)
    monkeypatch.setattr(launch.sys, "platform", "win32")
    launch.keep_up()
    assert steps == ["end_old_splash", "ensure_toast_wiring", "ensure_windows_icon", "ensure_schedule", "watch_chrome"]


def test_start_here_content_still_reachable_from_today():
    # START HERE holds the first steps alone: the rest is in guides the Today page links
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
    assert "## Who sees what" not in start


def test_extension_detected_by_its_folder_without_a_list(tmp_path):
    assert not launch.has_extension(launch.CLAUDE_EXTENSION, tmp_path)
    (tmp_path / "anthropic.claude-code-2.1.278-win32-x64").mkdir()
    assert launch.has_extension(launch.CLAUDE_EXTENSION, tmp_path)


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


def test_a_chat_that_no_window_named_opens_a_text_in_vs_code_and_a_resume_in_its_own_app(tmp_path, monkeypatch, capsys):
    import jobs
    monkeypatch.delenv(jobs.WINDOW_ENV, raising=False)
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    pdf, page, script = tmp_path / "Resume.pdf", tmp_path / "Job posting.md", tmp_path / "start-me.cmd"
    for file in (pdf, page, script):
        file.write_bytes(b"x")
    own_app, tabs = [], []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: tabs.append(args) or DONE)
    monkeypatch.setattr(jobs.webbrowser, "open", own_app.append)
    monkeypatch.setattr(launch, "vscode_running", lambda: True)
    monkeypatch.setattr(jobs, "SHOW_CLAIM_WAIT", 0.05)
    jobs.open_all([str(pdf), str(page), str(script)])
    assert own_app == [pdf.resolve().as_uri()]
    # no window took the page as a request: `code <file>` shows it, as source text
    assert tabs.pop(0)[-1] == "--reuse-window"
    # the owner's VS Code is never reached from a scratch run
    assert [args[1:3] for args in tabs] == [["--user-data-dir", str(launch.vscode_paths().data)]] * 2
    assert [args[-2:] for args in tabs] == [["--reuse-window", str(f.resolve())] for f in (page, script)]
    assert capsys.readouterr().out.splitlines() == [jobs.IN_COMPUTER_APP, jobs.IN_VSCODE, jobs.IN_VSCODE]


def test_a_page_asked_for_by_a_chat_that_no_window_named_opens_in_the_window_in_front(tmp_path, monkeypatch, capsys):
    import jobs
    monkeypatch.delenv(jobs.WINDOW_ENV, raising=False)
    page, notes = tmp_path / "Job posting.md", tmp_path / "notes.txt"
    for file in (page, notes):
        file.write_text("x", encoding="utf-8")
    asked, plain, raised = [], [], []
    monkeypatch.setattr(launch, "vscode_running", lambda: False)
    monkeypatch.setattr(launch, "code", lambda args, **kw: raised.append(args) or 0)
    monkeypatch.setattr(launch, "open_in_vscode", lambda file: plain.append(file) or True)
    # a VS Code that starts first misses the first request
    monkeypatch.setattr(jobs, "send_request", lambda request, root, window, wait: asked.append((request["files"], window)) or ("taken" if len(asked) > 1 else None))
    monkeypatch.setattr(jobs, "window_answer", lambda name, root, wait: {"shown": [str(page.resolve())]})
    jobs.open_all([str(page), str(notes)])
    assert asked == [([str(page.resolve())], jobs.FRONT_WINDOW)] * 2 and raised == [["--reuse-window"]]
    assert plain == [str(notes)] and capsys.readouterr().out.splitlines() == [jobs.IN_VSCODE] * 2
    monkeypatch.setenv(jobs.WINDOW_ENV, jobs.FRONT_WINDOW)
    assert jobs.chat_window() is None
    assert f'FRONT_WINDOW = "{jobs.FRONT_WINDOW}"' in (cfg.APP / "vscode" / "start.js").read_text(encoding="utf-8")


def test_word_resume_opens_in_the_computers_own_app_never_a_tab(tmp_path, monkeypatch, capsys):
    import jobs
    monkeypatch.delenv(jobs.WINDOW_ENV, raising=False)
    resume = tmp_path / "Original resume.docx"
    resume.write_bytes(b"PK\x03\x04")
    own_app = []
    monkeypatch.setattr(jobs.webbrowser, "open", own_app.append)
    monkeypatch.setattr(launch, "open_in_vscode", lambda file: pytest.fail("a Word file went to VS Code"))
    jobs.open_all([str(resume)])
    assert own_app == [resume.resolve().as_uri()]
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


QUIET_LINES = ['"update.showReleaseNotes": false', '"workbench.enableExperiments": false',
               '"telemetry.telemetryLevel": "off"', '"workbench.welcomePage.walkthroughs.openOnInstall": false']


# VS Code it installed: Release Notes tab over Today after each update, usage reports to Microsoft


# a developer's VS Code (owner's own) changed app-wide = their editor stops behaving as they set it


# installs from before the marker: still quiet when only Job Finder ever wrote the file


# a user's own choice overwritten = their setting flips back at every launch


def test_first_steps_page_leads_with_the_icon():
    # users read the whole page and still did not know what to do
    page = (cfg.ROOT / "START HERE.md").read_text(encoding="utf-8")
    first = next(line for line in page.splitlines() if line.startswith("1. "))
    assert first == "1. Open VS Code and click the CEZ Job Finder icon on its left."


def test_desktop_icon_makes_today_again_once_set_up(tmp_path, monkeypatch):
    import today
    made = []
    monkeypatch.setattr(today, "refresh", lambda settings: made.append(settings))
    monkeypatch.setattr(cfg, "load", lambda *a: {"rank": {}})
    monkeypatch.setattr(cfg, "SETTINGS", tmp_path / "Search settings.yml")
    launch.refresh_today()
    assert made == []
    cfg.SETTINGS.write_text("rank: {}", encoding="utf-8")
    launch.refresh_today()
    assert made == [{"rank": {}}]


@pytest.mark.parametrize("error", [ValueError("bad settings"), SystemExit("bad settings")])
def test_a_today_that_fails_never_fails_the_desktop_icon(tmp_path, monkeypatch, capsys, error):
    # a failed start shows "could not open VS Code", and the side bar is up by then
    settings = tmp_path / "Search settings.yml"
    settings.write_text("x", encoding="utf-8")
    monkeypatch.setattr(cfg, "SETTINGS", settings)

    def fail(*args):
        raise error
    monkeypatch.setattr(cfg, "load", fail)
    launch.refresh_today()
    assert "did not update the Today page" in capsys.readouterr().out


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
    runs = []
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or DONE)
    launch.code(["--install-extension", launch.CLAUDE_EXTENSION])
    assert runs == [["/bin/code", "--user-data-dir", str(paths.data), "--extensions-dir", str(paths.extensions),
                     "--shared-data-dir", str(paths.shared),
                     "--install-extension", launch.CLAUDE_EXTENSION]]
    (paths.extensions / "anthropic.claude-code-2.0.0").mkdir(parents=True)
    assert launch.has_extension(launch.CLAUDE_EXTENSION)


def test_without_scratch_paths_follow_the_home_folder(tmp_path, monkeypatch):
    # paths fixed at import => a home folder changed later (tests, another user) still hit the old one
    for name in ("HOME", "USERPROFILE"):  # Path.home() reads USERPROFILE on Windows
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setattr(launch.sys, "platform", "darwin")
    paths = launch.vscode_paths()
    assert paths.extensions == tmp_path / ".vscode" / "extensions"
    assert paths.data == tmp_path / "Library" / "Application Support" / "Code"
    assert launch.scratch_args() == []


def test_test_guard_stops_real_code_calls():
    # one unguarded test drove the owner's running VS Code window
    import conftest
    assert conftest.reaches_real_vscode(["/usr/local/bin/code", "--version"])
    assert conftest.reaches_real_vscode("code -r x")
    assert conftest.reaches_real_vscode(["open", "vscode://anthropic.claude-code/open"])
    assert not conftest.reaches_real_vscode(["code", "--user-data-dir", "/tmp/x", "--version"])
    assert not conftest.reaches_real_vscode(["bash", "-c", "code --list-extensions"])


# a loaded window claims late; stays under jobs.SHOW_CLAIM_WAIT
LATE_CLAIM_S = 0.5
# a window that never answers: no answer wait is needed
SILENT_WINDOW_WAIT_S = 0.0
POSTING = "https://boards.greenhouse.io/acme/jobs/123?gh_src=a%20b"


class FakeWindow:
    """The window of a chat as jobs.py sees it: claims each request by renaming it, as extension.js does."""

    def __init__(self, root, show_answer=None, claim_after_s=0.0):
        import jobs
        self.claim_after_s, self.error = claim_after_s, None
        self.show_answer = show_answer
        self.dir, self.opened, self.asked, self.done = root / jobs.LINK_DIR, [], [], None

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
                if req.get("do") == "show-files":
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


CHAT_WINDOW = "4711"


def link_setup(tmp_path, monkeypatch, window=CHAT_WINDOW):
    # the fake extension watches tmp_path's .data
    import jobs
    use_private(monkeypatch, tmp_path)
    if window:
        monkeypatch.setenv(jobs.WINDOW_ENV, window)
    else:
        monkeypatch.delenv(jobs.WINDOW_ENV, raising=False)
    # a claim under suite load can pass the 2 s link wait; a window that claims costs no time
    monkeypatch.setattr(jobs, "LINK_WAIT", jobs.SHOW_CLAIM_WAIT)
    browser = []
    monkeypatch.setattr(jobs.webbrowser, "open", lambda url: browser.append(url) or True)
    return jobs, browser


def test_open_link_lands_in_the_window_never_also_the_browser(tmp_path, monkeypatch, capsys):
    # owner 2026-10-04: "open browser within vscode instead of another window"
    jobs, browser = link_setup(tmp_path, monkeypatch)
    with FakeWindow(tmp_path, claim_after_s=LATE_CLAIM_S) as window:
        jobs.open_all([POSTING])
    assert window.opened == [POSTING] and browser == []  # same string: a rebuilt link 404s
    assert capsys.readouterr().out == f"{jobs.IN_THIS_WINDOW}\n"
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_open_link_nobody_takes_opens_the_browser_once(tmp_path, monkeypatch, capsys):
    # the window is gone, or VS Code has no browser: the link still opens, once, and a late claim
    # finds nothing (taken back) => never a second tab later
    jobs, browser = link_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(jobs, "LINK_WAIT", 0)
    jobs.open_all([POSTING])
    assert browser == [POSTING] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"
    assert list((tmp_path / jobs.LINK_DIR).iterdir()) == []


def test_open_link_from_a_chat_that_no_window_named_goes_to_the_browser(tmp_path, monkeypatch, capsys):
    jobs, browser = link_setup(tmp_path, monkeypatch, window=None)
    with FakeWindow(tmp_path) as window:
        jobs.open_all([POSTING])
    assert browser == [POSTING] and window.opened == [] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"
    assert not (tmp_path / jobs.LINK_DIR).exists()


def test_open_two_links_at_once_both_reach_the_window(tmp_path, monkeypatch):
    # two chats side by side, each showing a link
    import threading
    jobs, browser = link_setup(tmp_path, monkeypatch)
    links = [POSTING, "https://jobs.ashbyhq.com/acme/9f1c"]
    results = {}
    with FakeWindow(tmp_path) as window:
        senders = [threading.Thread(target=lambda u=u: results.__setitem__(u, jobs.send_to_window(u, tmp_path, CHAT_WINDOW, wait=5)))
                   for u in links]
        for s in senders:
            s.start()
        for s in senders:
            s.join(10)
    assert results == {u: True for u in links} and sorted(window.opened) == sorted(links) and browser == []


def resume_and_posting(tmp_path, monkeypatch):
    jobs, browser = link_setup(tmp_path, monkeypatch)
    resume = tmp_path / "My Jobs" / "1 To apply" / "12 - Acme - Engineer" / "First_Last_Resume.pdf"
    resume.parent.mkdir(parents=True)
    resume.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(launch, "code", lambda *a, **k: pytest.fail("a chat's own window shows the file, no code call"))
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", POSTING, str(resume)])
    return jobs, browser, resume


@pytest.mark.parametrize("answer", ["silent", {"ok": False, "shown": []}])
def test_a_window_that_does_not_show_the_resume_leaves_it_to_the_computers_app_then_the_page(tmp_path, monkeypatch, answer):
    jobs, browser, resume = resume_and_posting(tmp_path, monkeypatch)
    if answer == "silent":
        monkeypatch.setattr(jobs, "SHOW_WAIT", SILENT_WINDOW_WAIT_S)
    with FakeWindow(tmp_path, show_answer=answer) as window:
        jobs.main()
    assert browser == [resume.resolve().as_uri()] and window.opened == [[str(resume.resolve())], POSTING]


def test_open_resume_and_posting_outside_shows_the_resume_first(tmp_path, monkeypatch):
    jobs, browser, resume = resume_and_posting(tmp_path, monkeypatch)
    monkeypatch.setattr(jobs.sys, "argv", ["jobs.py", "open", "--outside", POSTING, str(resume)])
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert browser == [resume.resolve().as_uri(), POSTING] and window.opened == []


def test_open_from_a_side_tab_chat_goes_to_that_window_and_never_runs_code(tmp_path, monkeypatch, capsys):
    # owner 2026-11-23: the posting's tab was there, behind the resume. The window shows the files and
    # answers; the link goes only after that answer (app-window.md #x)
    jobs, browser, resume = resume_and_posting(tmp_path, monkeypatch)
    with FakeWindow(tmp_path) as window:
        jobs.main()
    assert window.opened == [[str(resume.resolve())], POSTING] and browser == []
    assert all(name.endswith(f"-{CHAT_WINDOW}.json") for name in window.asked) and len(window.asked) == 2
    assert capsys.readouterr().out == f"{jobs.IN_THIS_WINDOW}\n" * 2


def test_open_from_a_side_tab_chat_falls_back_to_the_computers_own_apps(tmp_path, monkeypatch, capsys):
    # no PDF viewer in the user's profile, a Word file, a folder, or the window is gone
    jobs, browser, resume = resume_and_posting(tmp_path, monkeypatch)
    word, folder, script = resume.with_suffix(".docx"), resume.parent, resume.with_suffix(".cmd")
    word.write_bytes(b"PK")
    script.write_bytes(b"calc")
    with FakeWindow(tmp_path, show_answer={"ok": False, "shown": []}) as window:
        jobs.open_all([str(resume), str(word), str(folder), str(script), POSTING])
    assert window.opened == [[str(resume.resolve()), str(script.resolve())], POSTING]
    assert browser == [p.resolve().as_uri() for p in (resume, word, folder)]
    assert capsys.readouterr().out.splitlines() == [*[jobs.IN_COMPUTER_APP] * 3, jobs.NOT_SHOWN.format(str(script)), jobs.IN_THIS_WINDOW]
    monkeypatch.setattr(jobs, "LINK_WAIT", 0)
    browser.clear()
    jobs.open_all([POSTING])
    assert browser == [POSTING] and capsys.readouterr().out == f"{jobs.IN_BROWSER}\n"


def test_open_from_a_side_tab_chat_still_refuses_other_programs(tmp_path, monkeypatch):
    jobs, browser = link_setup(tmp_path, monkeypatch)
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
            jobs.open_all([bad])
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
    assert not jobs.send_to_window(POSTING, tmp_path, CHAT_WINDOW, wait=0)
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


def profile_paths(tmp_path, monkeypatch):
    monkeypatch.setenv(launch.SCRATCH_ENV, str(tmp_path / "scratch"))
    return launch.vscode_paths()


def write_storage(paths, data):
    target = launch.storage_file(paths)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data), encoding="utf-8")


def listed(ext_dir, *ids):
    entries = []
    for ident in ids:
        (ext_dir / f"{ident}-1.0.0").mkdir(parents=True, exist_ok=True)
        entries.append({"identifier": {"id": ident}, "version": "1.0.0", "relativeLocation": f"{ident}-1.0.0",
                        "location": {"$mid": 1, "path": str(ext_dir / f"{ident}-1.0.0"), "scheme": "file"}})
    return entries


def test_extension_in_another_profile_does_not_count(tmp_path, monkeypatch):
    # the extensions folder holds every profile's: a chat from another one would read as present here
    import ai
    paths = profile_paths(tmp_path, monkeypatch)
    paths.extensions.mkdir(parents=True, exist_ok=True)
    (paths.extensions / "extensions.json").write_text("[]", encoding="utf-8")
    write_storage(paths, {"userDataProfiles": [{"location": "cez-job-finder", "name": cfg.NAME}]})
    own = listing(paths, True)
    own.parent.mkdir(parents=True)
    own.write_text(json.dumps(listed(paths.extensions, "anthropic.claude-code")), encoding="utf-8")
    assert not launch.has_extension(launch.CLAUDE_EXTENSION)
    # which AI the user has is read from every profile: an older install kept its chat in its own one
    assert ai.current(tmp_path / "no-choice") == "claude"


def list_extension(paths, ident, version="1.0.0", manifest=None):
    """List `ident` in the default profile w/ its package.json, as VS Code leaves it."""
    folder = paths.extensions / f"{ident}-{version}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "package.json").write_text(json.dumps({"version": version, **(manifest or {})}), encoding="utf-8")
    own = listing(paths, False)
    entries = json.loads(own.read_text(encoding="utf-8")) if own.exists() else []
    entries = [e for e in entries if e["identifier"]["id"] != ident]
    entries.append({"identifier": {"id": ident}, "version": version, "relativeLocation": folder.name})
    own.write_text(json.dumps(entries), encoding="utf-8")


@pytest.mark.parametrize("choice, ai_ext", [("claude", "anthropic.claude-code"), ("chatgpt", "openai.chatgpt"),
                                            ("copilot", None)])
def test_one_install_call_for_only_what_vs_code_lacks(tmp_path, monkeypatch, choice, ai_ext):
    # one call per extension = ~3 s each at every launch (one batched call: 3.0 s);
    # one already listed reinstalled = slower launch for nothing; Copilot's chat is built in
    import vscode_ext
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(launch, "developer_checkout", lambda: True)
    calls = []
    monkeypatch.setattr(launch, "code", lambda args, quiet=False, timeout=None: calls.append(args) or 0)
    assert launch.ensure_extensions(launch.missing_extensions(choice))
    ours, version = vscode_ext.extension_id(), vscode_ext.manifest()["version"]
    vsix = str(tmp_path / "vsix" / f"{ours}-{version}.vsix")
    wanted = [*([ai_ext] if ai_ext else []), vsix]
    assert calls == [[*(a for ext in wanted for a in ("--install-extension", ext)), "--force"]]
    assert Path(vsix).exists()
    if ai_ext:
        list_extension(paths, ai_ext)
    list_extension(paths, ours, version)
    calls.clear()
    assert launch.ensure_extensions(launch.missing_extensions(choice)) and calls == []  # all listed => no code call at all
    list_extension(paths, ours, "0.0.1")  # last release's copy => this one, nothing else
    assert launch.ensure_extensions(launch.missing_extensions(choice)) and calls == [["--install-extension", vsix, "--force"]]


def test_installed_folder_names_the_window_extension_by_id_and_never_builds(tmp_path, monkeypatch):
    # no .git => no vsix to build; the Marketplace copy is the one to install (by_id)
    paths = profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(launch.cfg, "ROOT", tmp_path)
    ours = vscode_ext.extension_id()
    assert (ours, f"{launch.cfg.NAME}'s side bar") in launch.missing_extensions(None)
    assert not (tmp_path / "vsix").exists()
    list_extension(paths, ours, "0.0.1")  # any listed version stays: `jobs.py update` moves it on
    assert ours not in [ext for ext, _ in launch.missing_extensions(None)]


def test_developer_checkout_installs_its_built_vsix_not_the_id(tmp_path, monkeypatch):
    # a checkout's own edits would be replaced by the Marketplace copy (by_id)
    profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(launch, "developer_checkout", lambda: True)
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


def test_code_calls_built_in_one_place():
    # a call site building its own command skips the scratch folders => a test or a live look drives the
    # owner's VS Code; every call site named here so a new one is a deliberate choice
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
    assert sites == {"launch.py": {"which:code_command", "code", "uninstall_from", "open_in_vscode",
                                   "ensure_extensions", "install_newest_window_extension", "ask_for_side_tab"},
                     "jobs.py": {"show_pages"}}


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


def test_window_setup_says_what_it_does_and_a_failed_install_stops_it(tmp_path, monkeypatch, capsys):
    # installer terminal is the only place an install failure shows (launcher output goes nowhere)
    import vscode_ext
    profile_paths(tmp_path, monkeypatch)
    monkeypatch.setattr(vscode_ext, "OUT", tmp_path / "vsix")
    monkeypatch.setattr(vscode_ext, "program_files", lambda: {})  # subprocess.run is stubbed below: no git archive
    monkeypatch.setattr(launch.cfg, "ensure_private_dirs", lambda: None)
    monkeypatch.setattr(launch, "chosen_ai", lambda: "claude")
    monkeypatch.setattr(launch.shutil, "which", lambda name: "/bin/code")
    runs = []
    result = type("R", (), {"returncode": 0})
    monkeypatch.setattr(launch.subprocess, "run", lambda args, **kw: runs.append(args) or result)
    launch.window_setup()
    out = capsys.readouterr().out
    assert "the Claude chat panel" in out and "side bar" in out and "VS Code is ready." in out
    assert len(runs) == 1 and "--profile" not in runs[0] and "anthropic.claude-code" in runs[0]
    for jargon in "profile", "extension", "vsix":
        assert jargon not in out.lower(), jargon
    result.returncode = 1
    with pytest.raises(SystemExit):  # the installer then installs the AI panel alone
        launch.window_setup()


def test_ai_found_from_its_extension_is_written_down(tmp_path, monkeypatch):
    # installs before the choice file: the window extension saw no AI and every Today button copied
    import ai
    choice = tmp_path / "ai"
    monkeypatch.setattr(ai, "CHOICE_FILE", choice)
    monkeypatch.setattr(ai, "current", lambda: "claude")
    assert launch.chosen_ai() == "claude"
    assert choice.read_text(encoding="utf-8").strip() == "claude"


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


def test_update_and_job_check_give_a_windowless_chrome_its_watcher(monkeypatch):
    # a Chrome left with no window before this start has no watcher until a tab is handed out:
    # the user's own Chrome could not open meanwhile (2026-11-23)
    import inspect
    import daily
    from apply import browser
    started = []
    monkeypatch.setattr(browser, "start_watch", lambda: started.append(True))
    launch.watch_chrome()
    assert started == [True]
    # a watcher that can't start never stops the rest
    monkeypatch.setattr(browser, "start_watch", lambda: 1 / 0)
    launch.watch_chrome()
    assert "watch_chrome()" in inspect.getsource(launch.keep_up)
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
    assert launch.uninstall_window_extension() == (True, f"The {cfg.NAME} extension is removed from VS Code.")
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
    assert launch.uninstall_window_extension() == (True, f"The {cfg.NAME} extension is removed from VS Code.")
    assert len(calls) == 1 and calls[0][-4:] == ["--profile", "Work", "--uninstall-extension", name]


def test_uninstall_window_extension_without_a_made_profile_calls_the_default_only(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch, with_profile=False))
    assert launch.uninstall_window_extension()[0] is True
    assert len(fake.calls) == 1 and "--profile" not in fake.calls[0][0]


def test_uninstall_window_extension_absent_is_nothing_to_remove_and_runs_nothing(tmp_path, monkeypatch):
    fake = FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch, listed=()))
    assert launch.uninstall_window_extension() == (True, f"There is nothing to remove. The {cfg.NAME} extension is not in VS Code.")
    assert fake.calls == []


@pytest.mark.parametrize("answer", [1, subprocess.TimeoutExpired("code", 1), OSError("no")])
def test_uninstall_window_extension_never_claims_a_removal_that_failed(tmp_path, monkeypatch, answer):
    # the result comes from the lists after the calls, not from an exit code or from words VS Code prints
    FakeUninstall(monkeypatch, uninstall_setup(tmp_path, monkeypatch), fails={True: answer})
    ok, line = launch.uninstall_window_extension()
    assert ok is False and line.startswith("Job Finder cannot confirm that the CEZ Job Finder extension is removed")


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
    """Job Finder's profile list and the default list, each w/ the ids given; both extensions' folders can start."""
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
    return calls


def test_the_window_extension_has_the_marketplace_id():
    # the publisher `cez` and the name `job-finder` cannot change after the first publish
    assert vscode_ext.extension_id() == "cez.job-finder" != launch.RETIRED_EXTENSION_ID


def test_retired_add_on_leaves_a_profile_that_lists_the_current_one(tmp_path, monkeypatch):
    # both in one window: the second fails to start, "command already registered" (app-window.md #aa)
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    launch.remove_retired_extension()
    assert [c[-4:] for c in calls] == [["--profile", cfg.NAME, "--uninstall-extension", retired]]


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
    seen = {}

    def never_ends(args, quiet=False, timeout=None):
        seen["timeout"] = timeout
        raise launch.subprocess.TimeoutExpired("code", timeout)
    monkeypatch.setattr(launch, "code", never_ends)
    assert launch.ensure_extensions([("some.extension", "it")]) is False and seen["timeout"] == launch.EXTENSIONS_INSTALL_TIMEOUT


def test_retired_add_on_stays_where_the_current_one_is_absent(tmp_path, monkeypatch):
    # an install by id that did not land (offline, no listing) leaves the window its only extension
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired], default=[retired])
    launch.remove_retired_extension()
    assert calls == []
    calls = retired_setup(tmp_path, monkeypatch, own=[current], default=[retired])
    launch.remove_retired_extension()
    assert calls == []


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
    # the list names the current id, its folder is gone or broken: the retired extension is the window's only one
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[retired, current], default=[])
    manifest = manifest_of(launch.vscode_paths(), current)
    if folder == "missing":
        manifest.unlink()
        manifest.parent.rmdir()
    else:
        manifest.write_text("{ not json", encoding="utf-8")
    launch.remove_retired_extension()
    assert calls == [] and launch.retired_extension_holders() == []


def vs_code_runs(paths):
    lock = paths.data / "code.lock"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    return lock


def test_retired_add_on_stays_while_vs_code_runs(tmp_path, monkeypatch):
    # the uninstall call restarts the extensions of an open window, and a chat there stops (app-window.md #aa)
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[], default=[retired, current])
    lock = vs_code_runs(launch.vscode_paths())
    launch.remove_retired_extension()
    assert calls == []
    lock.unlink()
    launch.remove_retired_extension()
    assert len(calls) == 1 and "--profile" not in calls[0]


def test_uninstall_window_extension_takes_out_the_retired_id_too(tmp_path, monkeypatch):
    current, retired = vscode_ext.extension_id(), launch.RETIRED_EXTENSION_ID
    calls = retired_setup(tmp_path, monkeypatch, own=[current], default=[retired])
    launch.uninstall_window_extension()
    assert calls[0][-4:] == ["--profile", cfg.NAME, "--uninstall-extension", current]
    assert calls[1][-2:] == ["--uninstall-extension", retired] and "--profile" not in calls[1]
