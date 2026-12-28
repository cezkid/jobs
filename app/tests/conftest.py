import atexit
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# before any app module is imported: paths built from the home folder at import time land in a
# throwaway one, never the owner's ~/.claude.json, VS Code settings or Desktop icon
# xdist worker env already holds the throwaway home => real one via JOBS_TEST_REAL_<name>. A browser under the
# throwaway home fails: Chrome hangs (2026-10-09), Windows Edge quits at start w/o USERPROFILE (2026-12-10)
REAL_HOME = {}
for _name in ("HOME", "USERPROFILE"):
    if _value := os.environ.get(f"JOBS_TEST_REAL_{_name}") or os.environ.get(_name):
        REAL_HOME[_name] = os.environ[f"JOBS_TEST_REAL_{_name}"] = _value
FAKE_HOME = Path(tempfile.mkdtemp(prefix="jobs-test-home-"))
for _name in ("HOME", "USERPROFILE"):
    os.environ[_name] = str(FAKE_HOME)
os.environ["APPDATA"] = str(FAKE_HOME / "AppData" / "Roaming")
os.environ.pop("JOBS_VSCODE_DIR", None)
# cfg.PRIVATE: the checkout's own My Settings, My Resume, My Jobs, .data, Today.md never reached
PRIVATE_ROOT = os.environ["JOBS_PRIVATE_ROOT"] = tempfile.mkdtemp(prefix="jobs-test-private-")
atexit.register(shutil.rmtree, PRIVATE_ROOT, ignore_errors=True)

import pytest  # noqa: E402

import store  # noqa: E402
from apply import browser as _browser  # noqa: E402

try:
    from playwright.sync_api import BrowserType as _BrowserType
except ImportError:
    _BrowserType = None
if _BrowserType is not None:
    # Playwright's driver starts the browser w/ the env it is given, never through Popen; module-scoped
    # browser fixtures start before any per-test fixture => patched once, here
    _real_launch = _BrowserType.launch
    _BrowserType.launch = lambda self, *a, env=None, **kw: _real_launch(
        self, *a, env={**os.environ, **REAL_HOME} if env is None else env, **kw)

REAL_START_WATCH = _browser.start_watch
CODE_NAMES = {"code", "code.cmd", "code.exe"}
# Chrome under a made-up home hangs on its first page load (measured: 2 lab tests time out);
# the tests start it on its own throwaway profile, so the real home is safe to give it
BROWSER_NAMES = {"google chrome", "chromium", "google-chrome", "google-chrome-stable", "msedge", "chrome.exe", "msedge.exe",
                 "brave", "brave-browser", "brave browser", "brave.exe",
                 "microsoft edge", "microsoft-edge", "microsoft-edge-stable"}
_real_which = shutil.which
_real_popen_init = subprocess.Popen.__init__


def is_code(word) -> bool:
    return Path(str(word)).name.lower() in CODE_NAMES


def reaches_real_vscode(args) -> str | None:
    """Why this command would drive the owner's VS Code; None when it can't."""
    argv = shlex.split(args) if isinstance(args, str) else [str(a) for a in args]
    if any(a.startswith("vscode://") for a in argv):
        return "opens a vscode:// link (macOS hands it to the owner's VS Code)"
    if argv and is_code(argv[0]) and "--user-data-dir" not in argv:
        return "runs VS Code's code command without --user-data-dir (set JOBS_VSCODE_DIR)"
    return None


@pytest.fixture(autouse=True)
def no_real_vscode(request, monkeypatch, tmp_path_factory):
    # a test that reached the real code command drove the owner's open VS Code window, and one
    # writing via the home folder rewrote their Claude trust, VS Code settings or Desktop icon
    home = tmp_path_factory.mktemp("home")
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.delenv("JOBS_VSCODE_DIR", raising=False)
    # a run started from the side tab's chat names its window: `open` in a test would reach it
    monkeypatch.delenv("JOBS_WINDOW", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    opted_in = request.node.get_closest_marker("real_vscode") is not None

    def which(cmd, *args, **kw):
        return _real_which(cmd, *args, **kw) if opted_in or not is_code(cmd) else None

    def popen_init(self, args, *rest, **kw):
        why = reaches_real_vscode(args)
        if why:
            pytest.fail(f"test guard: {why}: {args!r}", pytrace=False)
        argv0 = args if isinstance(args, str) else (args[0] if args else "")
        if Path(str(argv0)).name.lower() in BROWSER_NAMES and kw.get("env") is None and REAL_HOME:
            kw["env"] = {**os.environ, **REAL_HOME}
        _real_popen_init(self, args, *rest, **kw)

    monkeypatch.setattr(shutil, "which", which)
    monkeypatch.setattr(subprocess.Popen, "__init__", popen_init)


@pytest.fixture(autouse=True)
def no_real_schedule(monkeypatch, tmp_path):
    # a launch in a test re-installs the daily check when its stamp is missing (autorun.ensure_current)
    import autorun
    monkeypatch.setattr(autorun, "STAMP", tmp_path / ".schedule-stamp")
    # ... nor the computer's real schedule read: a test sees none installed
    monkeypatch.setattr(autorun, "PLIST", tmp_path / "no-launch-agent.plist")


def use_private(monkeypatch, root: Path) -> None:
    """The user's files under root, for this test and the processes it starts: every loaded app
    module's path under cfg.PRIVATE moves (cfg.DATA, about.FILE, ai.CHOICE_FILE ...)."""
    import cfg
    monkeypatch.setenv("JOBS_PRIVATE_ROOT", str(root))
    old = cfg.PRIVATE
    for module in [m for m in list(sys.modules.values()) if str(getattr(m, "__file__", None) or "").startswith(str(cfg.APP))]:
        for name, value in list(vars(module).items()):
            if isinstance(value, Path) and value.is_relative_to(old):
                monkeypatch.setattr(module, name, root / value.relative_to(old))


@pytest.fixture(autouse=True)
def no_real_workspace_file(monkeypatch, tmp_path):
    # VS Code reloads the open window on each write of the checkout's .vscode/settings.json (tailor writes it)
    import workspace
    monkeypatch.setattr(workspace, "SETTINGS_FILE", tmp_path / ".vscode" / "settings.json")


@pytest.fixture(autouse=True)
def no_chrome_watch(monkeypatch):
    # every page_at starts a watcher process that may quit a Job Finder Chrome: never from a test
    # (its own tests call REAL_START_WATCH)
    monkeypatch.setattr(_browser, "start_watch", lambda: None)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_vscode: test may find the real code command (still only w/ --user-data-dir)")
    config.addinivalue_line("markers", "live: test reaches the internet (job search API, job sites)")
    config.addinivalue_line("markers", "gui: test runs a macOS tool that needs the desktop (osascript render, textutil)")
    config.addinivalue_line("markers", "loopback: test serves on a local port")
    if config.getoption("--sandboxed"):
        # no Chrome starts in a sandbox (Chromium: ProcessSingleton, kill EPERM): every browser test finds Chrome here,
        # so it skips there; a test that fakes chrome() still runs
        from apply import browser

        def no_chrome() -> str:
            pytest.skip("--sandboxed: Chrome cannot start in a sandbox")

        browser.chrome = no_chrome


def pytest_addoption(parser):
    parser.addoption("--changed", nargs="?", const="HEAD", default=None, metavar="REF",
                     help="only test files a change since REF (default HEAD: uncommitted work) can reach; "
                          "affected.py says how. Full run before sending a fix")
    parser.addoption("--changed-depth", type=int, default=None, metavar="N",
                     help="import steps followed back from a change (default 2: its tests + its users' tests)")
    # flags, not --part <name>: a separate word is read as a test path before this file loads (option unknown)
    parser.addoption("--app", action="store_true", help="all but the website's tests (affected.SITE_TESTS)")
    parser.addoption("--site", action="store_true", help="only the website's tests (docs/, app/web/)")
    parser.addoption("--sandboxed", action="store_true",
                     help="only tests that run in an agent sandbox (no internet, no local port, no Chrome, no desktop): "
                          "live, loopback + gui tests left out, browser tests skipped. Checks still run the full suite")
    parser.addoption("--touched", action="store_true",
                     help="--app, --site or both: the parts this branch changed since main (affected.parts)")


# parallel (pyproject: --dist loadgroup): a file's tests share a worker, so its module browser starts once - but
# test_apply_in_window alone ran ~270 s, the whole run's floor: its tests go round 2 workers. Measured 2026-10-09,
# 6-core Mac, full suite: 1 worker 16:41; 8 workers 6:00; 8 + split in 3 7:34 (CPU-bound: each worker runs a
# Chrome, 3 s page waits ran out); 6 workers 5:33; 6 + split in 2 4:49
SPLIT = {"test_apply_in_window.py": 2}


def xdist_groups(items):
    seen = {}
    for item in items:
        name = item.path.name
        if name in SPLIT:
            seen[name] = seen.get(name, -1) + 1
            name = f"{name}#{seen[name] % SPLIT[name]}"
        item.add_marker(pytest.mark.xdist_group(name))


@pytest.hookimpl(tryfirst=True)  # before xdist's own, which reads the groups
def pytest_collection_modifyitems(config, items):
    import affected
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    chosen = {p for p in ("app", "site") if config.getoption(f"--{p}")}
    if config.getoption("--touched"):
        chosen |= affected.parts(affected.changed_files(affected.branch_base()))
    if chosen:
        dropped = [i for i in items if not any(affected.in_part(i.nodeid, p) for p in chosen)]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
            gone = set(dropped)
            items[:] = [i for i in items if i not in gone]
        reporter and reporter.write_line(f"parts: {' + '.join(sorted(chosen))}: {len(items)} tests")
    if config.getoption("--sandboxed"):
        out = [i for i in items if any(i.get_closest_marker(m) for m in ("live", "gui", "loopback"))]
        if out:
            config.hook.pytest_deselected(items=out)
            gone = set(out)
            items[:] = [i for i in items if i not in gone]
        reporter and reporter.write_line(f"--sandboxed: {len(out)} live/gui/loopback tests left out, browser tests skip")
    xdist_groups(items)
    ref = config.getoption("--changed")
    if ref is None:
        return
    changed = affected.changed_files(ref)
    keep, why = affected.select(changed, config.getoption("--changed-depth") or affected.DEPTH)
    if keep is None:
        reporter and reporter.write_line(f"--changed: {why[0]}: all {len(items)} tests")
        return
    picked = [i for i in items if i.path.name in keep]
    dropped = [i for i in items if i.path.name not in keep]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = picked
    if reporter:
        reporter.write_line(f"--changed {ref}: {len(changed)} files changed -> {len(keep)} test files, "
                            f"{len(picked)} of {len(picked) + len(dropped)} tests: {', '.join(sorted(keep)) or 'none'}")


def make_job(slug: str, **over) -> dict:
    job = {c: None for c in store.COLS}
    job.update(
        public_slug=slug,
        tier="remote",
        title=f"Senior Vue Engineer {slug}",
        company="Acme",
        company_slug="acme",
        url=f"https://boards.greenhouse.io/acme/jobs/{slug}",
        source="greenhouse",
        work_mode="remote",
        countries=["us"],
        cities=[],
        skills=["vue"],
        collections=[],
        employment_type="full_time",
        seniority="senior",
        category="frontend",
        posted_at="2026-09-15T10:00:00Z",
        enrichment={},
        reality={},
    )
    job.update(over)
    return job


@pytest.fixture
def conn():
    c = store.connect(":memory:")
    yield c
    c.close()
