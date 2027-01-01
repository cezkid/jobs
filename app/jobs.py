import errno
import importlib
import json
import os
import sys
import time
import uuid
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

# no VS Code viewer at all: a tab would show "binary file" => always the computer's own app (Word, Pages)
SYSTEM_APP_SUFFIXES = {".docx", ".docm", ".doc", ".rtf", ".odt", ".pages"}
PDF_SUFFIX = ".pdf"
COMMANDS = {
    "find": (None, "check for new jobs, then list ranked matches (rank args pass through)"),
    "poll": ("ingest.freehire", "check for new jobs only"),
    "rank": ("rank", "list ranked matches + why; --limit N, --best (Today order), --suspects, --would-hide PHRASE, --would-hide-kind KIND"),
    "probe": ("ingest.probe", "count jobs a candidate search would match"),
    "coverage": ("ingest.coverage", "which employer job links freehire lacks + board link to submit for each (developers): FILE | --link LINK"),
    "check-settings": (None, "validate search settings"),
    "email": ("alert", "email unseen matches; --dry-run prints instead"),
    "daily": ("daily", "poll + notify (or email if set up), as the daily schedule runs it"),
    "autorun": ("autorun", "daily schedule on | off | status"),
    "resume-import": ("resume.import_pdf", "resume PDF or Word file -> resume details: prepare [--file F] | finish | guess (search answers it gives)"),
    "resume-tidy": ("resume.tidy", "rewrite resume details as plain facts, notes out of sight"),
    "resume-render": ("resume.render", "render untailored resume PDF + checks"),
    "resume-lint": ("resume.lint", "wording + honesty lint on untailored resume"),
    "resume-feedback": ("resume.feedback", "plain-words feedback on the user's resume -> My Resume/Resume feedback.md"),
    "resume-gaps": ("resume.gaps", "ask the user for numbers + leadership their lines leave out: prepare | finish"),
    "resume-fit": ("resume.fit", "does this wording fit a line? candidates, or every bullet"),
    "job-fit": ("resume.jobfit", "what one job asks vs what the resume shows, before any resume work: posting | prepare | check JOB"),
    "tailor": ("resume.tailor", "tailored resume for one job: posting | prepare | check"),
    "letter": ("resume.letter", "cover letter for one job, checked like the resume: prepare | check JOB"),
    "today": ("today", "write Today.md: waiting on you, follow up, new since last check, not finished"),
    "status": ("status", "where each job stands: list | show JOB | set JOB STATE (or --company --title) | followed-up JOB | undo JOB --from STATE | sort"),
    "follow-up": ("followup", "draft a follow-up email for one job into its folder - the user sends it: JOB [--name NAME]"),
    "interview": ("interview", "interview practice or debrief for one job: requirements, backing lines, pay: JOB"),
    "apply": ("apply.profile", "application answers -> script the Chrome extension runs on a Workday form (fallback: apply-form fills Workday)"),
    "about": ("about", "what Job Finder knows about the user + their notes beyond the resume: show | list | read KIND | add KIND WORDS | forget KIND N"),
    "answers": ("apply.answers", "the user's saved answers from application forms: list | forget N"),
    "apply-form": ("apply.form", "fill a job application in Chrome (Workday too), stops before Submit: prepare | fill; measure | try LINK, workday-fixture FILE (developers)"),
    "attribution": ("attribution", "Claude credit on fixes sent upstream: status | off | on | strip FILE | hook"),
    "ai": ("ai", "which AI the user chats with: prints it; ai claude | chatgpt | copilot saves it"),
    "update": ("update", "get latest Job Finder program; never touches My folders"),
    "launch": ("launch", "show the side bar in the VS Code window the user has (Desktop icon)"),
    "open": (None, "open file or link for user, as a tab in the VS Code window of this chat; the computer's own app or browser when no window takes it; --outside: browser always; several (resume + posting): files first, links last - the page stays in front"),
    "remove-extension": (None, "take the CEZ Job Finder extension out of VS Code (each VS Code profile that lists it) and its Claude skill out of ~/.claude/skills - before removing the app"),
    "window-setup": (None, "installer step: the AI chat and Job Finder's side bar into VS Code, plain progress lines"),
    "desktop-icon": (None, "installer step: the CEZ Job Finder icon on the Desktop (Windows shortcut, Mac app), plain line"),
    "window-update": (None, "after an update: Desktop icon, notices and daily schedule brought up to this program"),
    "doctor": ("doctor", "read-only offline self-check in plain words: morning check, window, AI, settings, resume, fonts, email; --json"),
    "tui": ("tui", "terminal job browser (developers)"),
}


def run_module(module: str, args: list[str]) -> None:
    sys.argv = [module, *args]
    importlib.import_module(module).main()


# a request to a window's extension (app/vscode/start.js LINK_DIR): one file each, renamed in under *.json;
# whoever renames or deletes it first acts on it, so never twice
LINK_DIR = Path(".data") / "open-link"
# set by the extension for what its window's chat starts (app/vscode/chat.js WINDOW_ENV): the window's id.
# It goes in the request's name, and only that window looks for it
WINDOW_ENV = "JOBS_WINDOW"
# in place of an id: the window in front takes the request (app/vscode/start.js FRONT_WINDOW)
FRONT_WINDOW = "0"
# extension claims in well under this; past it the window is gone (or has no browser)
LINK_WAIT = 2.0
# requests older than this are leftovers (extension.js discards them unseen too: LINK_MAX_AGE_MS)
LINK_MAX_AGE = 10.0
# printed so the AI says where it opened
IN_THIS_WINDOW = "opened in the window of this chat"
IN_VSCODE = "opened in VS Code"
IN_BROWSER = "opened in your browser"
IN_COMPUTER_APP = "opened in the computer's own app for it"
NOT_SHOWN = "not opened: the window did not show {!r} - say where it is instead"
NOT_OPENED = "not opened: {!r} is not a file here or a web link (https://...)"


def chat_window() -> str | None:
    """Id of the VS Code window whose chat runs this program, None when no window said so."""
    window = os.environ.get(WINDOW_ENV, "")
    return window if window.isascii() and window.isdigit() and window != FRONT_WINDOW else None


def web_link(target: str) -> bool:
    parts = urlsplit(target)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def retry_busy(step, tries: int = 20, pause: float = 0.05):
    # Windows: a file another process has open (the extension, a virus scan) refuses a rename or
    # delete for a moment => brief retry; a missing file is an answer, raised at once
    for left in range(tries - 1, -1, -1):
        try:
            return step()
        except FileNotFoundError:
            raise
        except OSError as e:
            if left == 0 or not (isinstance(e, PermissionError) or e.errno == errno.EBUSY):
                raise
            time.sleep(pause)


def send_to_window(url: str, root: Path, window: str, wait: float | None = None) -> bool:
    """Hand the link to a window (send_request); True once its extension took it."""
    return send_request({"url": url}, root, window, wait) is not None


def send_request(request: dict, root: Path, window: str, wait: float | None = None) -> str | None:
    """Hand a request to one window by its id; its name once the extension took it, else None."""
    wait = LINK_WAIT if wait is None else wait
    folder = root / LINK_DIR
    name = f"{uuid.uuid4().hex}-{window}"
    temp, request_file = folder / f"{name}.tmp", folder / f"{name}.json"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stale = time.time() - LINK_MAX_AGE
        for old in folder.iterdir():
            try:
                if old.stat().st_mtime < stale:
                    old.unlink()
            except OSError:
                pass
        # whole file in place before the watcher sees the name
        temp.write_text(json.dumps({**request, "t": int(time.time() * 1000)}), encoding="utf-8")
        retry_busy(lambda: os.replace(temp, request_file))
    except OSError:
        temp.unlink(missing_ok=True)
        return None
    deadline = time.monotonic() + wait
    while request_file.exists():
        if time.monotonic() >= deadline:
            try:
                retry_busy(request_file.unlink)  # taken back: the extension's rename now finds nothing
            except FileNotFoundError:
                return name  # it took it in the same moment
            except OSError:
                pass  # still held after the retries: browser anyway - a missed link is worse than two
            return None
        time.sleep(0.05)
    return name


def window_answer(name: str, root: Path, wait: float):
    """What the window answered request `name` in <name>.done (None: unreadable); TimeoutError when
    it took the request but said nothing in time."""
    done = root / LINK_DIR / f"{name}.done"
    deadline = time.monotonic() + wait
    while not done.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(name)
        time.sleep(0.05)
    try:
        answer = json.loads(done.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        answer = None
    done.unlink(missing_ok=True)
    return answer


def open_targets(args: list[str]) -> list[str]:
    """`open`'s words -> what to show, in order. Several, each a file here or a link: files first,
    links last - whatever opens last is in front, and a resume opened after the posting covered it
    (window tab and browser alike: app/docs/app-window.md #w). Else one target, words joined (a
    path with spaces given unquoted)."""
    if len(args) > 1 and all(web_link(a) or Path(a).exists() for a in args):
        return sorted(args, key=web_link)  # stable: files keep their order, then links
    return [" ".join(args)]


# `open <file> <link>`: the window shows the files itself and answers once their tabs are up; the
# link opens only then. `code <file>` returns before its tab exists, so the link reached the window
# first and the file covered the page - 3 of 3, PDF or text (app/docs/app-window.md #x; owner
# 2026-11-23 "browser windows don't open anymore": the posting sat behind the resume)
SHOW_REQUEST = "show-files"
# a cold PDF viewer took ~1 s; past this the window never answered
SHOW_WAIT = 15.0
# longer than a link's wait: under load (test suite on every core) a claim took over 2 s (#x)
SHOW_CLAIM_WAIT = 6.0


def show_files(files: list[str], window: str, wait: float | None = None, answer_wait: float | None = None) -> list[str]:
    """Asks a window to show the files as tabs; the full paths it says it showed."""
    import cfg
    name = send_request({"do": SHOW_REQUEST, "files": [str(Path(f).resolve()) for f in files]}, cfg.PRIVATE,
                        window, SHOW_CLAIM_WAIT if wait is None else wait)
    return shown_files(name, answer_wait) if name else []


def shown_files(name: str, answer_wait: float | None = None) -> list[str]:
    """The full paths that a window says it showed for request `name`."""
    import cfg
    try:
        answer = window_answer(name, cfg.PRIVATE, SHOW_WAIT if answer_wait is None else answer_wait)
    except TimeoutError:
        return []
    shown = answer.get("shown") if isinstance(answer, dict) else None
    return [f for f in shown if isinstance(f, str)] if isinstance(shown, list) else []


def show_pages(files: list[str]) -> list[str]:
    """`.md` files as pages, for a chat that no window said it belongs to: `code <file>` shows them as source text."""
    import cfg
    import launch
    pages = [f for f in files if Path(f).suffix.lower() == ".md"]
    if not pages:
        return []
    # a request goes stale in LINK_MAX_AGE, and a VS Code that starts first takes longer
    tries = 1 if launch.vscode_running() else int(launch.SHOW_SIDE_COLD_WAIT // SHOW_CLAIM_WAIT)
    try:
        if launch.code(["--reuse-window"], quiet=True) != 0:
            return []
    except SystemExit:
        return []
    request = {"do": SHOW_REQUEST, "files": [str(Path(f).resolve()) for f in pages]}
    # asked again only while no window took it: one that took it can have the tabs up already
    name = next(filter(None, (send_request(request, cfg.PRIVATE, FRONT_WINDOW, SHOW_CLAIM_WAIT) for _ in range(tries))), None)
    return shown_files(name) if name else []


def open_all(targets: list[str], outside: bool = False) -> None:
    """`open`'s targets in order: files as tabs of this chat's window (all up before a link opens, so the page stays
    in front), else in VS Code; links in that window, else the browser. Only a folder, a PDF and a word processor's
    file go to the computer's own program: Windows runs a script that is opened so."""
    import cfg
    import launch
    window = chat_window()
    files = [t for t in targets if Path(t).exists()]
    tabs = [] if outside else [f for f in files if Path(f).is_file() and Path(f).suffix.lower() not in SYSTEM_APP_SUFFIXES]
    shown = show_files(tabs, window) if tabs and window else show_pages(tabs)
    for file in files:
        if str(Path(file).resolve()) in shown:
            print(IN_THIS_WINDOW if window else IN_VSCODE)
        elif Path(file).is_dir() or Path(file).suffix.lower() in SYSTEM_APP_SUFFIXES | {PDF_SUFFIX}:
            webbrowser.open(Path(file).resolve().as_uri())
            print(IN_COMPUTER_APP)
        elif not window and launch.open_in_vscode(file):
            print(IN_VSCODE)
        else:
            print(NOT_SHOWN.format(file))
    for link in targets[len(files):]:
        if not web_link(link):
            sys.exit(NOT_OPENED.format(link))
        if window and not outside and send_to_window(link, cfg.PRIVATE, window):
            print(IN_THIS_WINDOW)
        else:
            webbrowser.open(link)
            print(IN_BROWSER)


def check_settings() -> None:
    import cfg
    config = cfg.load()
    wa = config.get("work_authorization") or {}
    if wa.get("authorized_us") and wa.get("needs_sponsorship"):
        # setup's old "allowed now, will need sponsorship later" option saved this pair; a CPT/OPT or
        # H-1B permit has limits, so "without restriction" forms now ask each time
        print("ask once: work permit says 'allowed without restriction' and 'needs sponsorship later' - "
              "CPT, OPT and H-1B work has limits. Ask the work-permit question again (job-setup)")
    from apply import browser
    if not config.get("application_browser") and len(have := browser.installed()) > 1:
        print(f"ask once: which browser should applications open in? On this computer: {', '.join(have)} -> "
              "application_browser in search settings (job-setup #0 `browser`)")
    print(f"ok: {cfg.SETTINGS}")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        width = max(map(len, COMMANDS))
        sys.exit("usage: uv run app/jobs.py <command> [args]\n\n" + "\n".join(
            f"  {name:{width}}  {desc}" for name, (_, desc) in COMMANDS.items()))
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    name, args = sys.argv[1], sys.argv[2:]
    if name == "find":
        run_module("ingest.freehire", [])
        import cfg
        import daily
        daily.refresh_today(cfg.load())
        run_module("rank", args)
    elif name == "check-settings":
        check_settings()
    elif name == "open":
        open_all(open_targets([a for a in args if a != "--outside"]), outside="--outside" in args)
    elif name == "remove-extension":
        import launch
        ok, line = launch.uninstall_window_extension()
        print(line)
        skill_gone = launch.remove_chat_skill()
        if not skill_gone:
            print(f"not removed: {launch.CHAT_SKILL} in the user's .claude folder - delete it w/ your file tools")
        sys.exit(0 if ok and skill_gone else 1)
    elif name == "window-setup":
        import launch
        launch.window_setup()
    elif name == "desktop-icon":
        import launch
        launch.create_desktop_icon()
    elif name == "window-update":
        import launch
        launch.keep_up()
    else:
        run_module(COMMANDS[name][0], args)


if __name__ == "__main__":
    main()
