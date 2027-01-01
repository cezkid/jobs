import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

import autorun
import cfg
import notify

CLAUDE_EXTENSION = "anthropic.claude-code"
WINDOWS_LAUNCHER = cfg.APP / "install" / "start-windows.bat"
MAC_ICON_MAKER = cfg.APP / "install" / "make-icon-mac.sh"
MAC_ICON = cfg.APP / "install" / "icon.icns"
WINDOWS_ICON = cfg.APP / "install" / "icon.ico"
WINDOWS_ICON_DONE = cfg.DATA / "desktop-icon-refreshed"
# set => every VS Code call starts a separate VS Code w/ its data + extensions under this dir,
# and the Desktop icon lands there too: tests + live looks never touch the owner's own
SCRATCH_ENV = "JOBS_VSCODE_DIR"


class VSCodePaths(NamedTuple):
    home: Path  # Desktop icon maker's $HOME
    data: Path  # VS Code user data dir (User/ inside)
    extensions: Path
    desktop: Path
    shared: Path  # VS Code's app-wide store shared by its windows (1.140: trusted folders)


def scratch_dir() -> Path | None:
    value = os.environ.get(SCRATCH_ENV, "").strip()
    return Path(value).resolve() if value else None


def vscode_paths() -> VSCodePaths:
    """Every machine-wide file the launcher reads or writes; read per call, never at import."""
    scratch = scratch_dir()
    if scratch:
        home, data, extensions = scratch, scratch / "data", scratch / "ext"
    else:
        home = Path.home()
        if sys.platform == "win32":
            data = Path(os.environ.get("APPDATA", home)) / "Code"
        elif sys.platform == "darwin":
            data = home / "Library" / "Application Support" / "Code"
        else:
            data = home / ".config" / "Code"
        extensions = home / ".vscode" / "extensions"
    # VS Code's appSharedDataHome: ~/.vscode-shared (product.json sharedDataFolderName), every OS
    shared = scratch / "shared" if scratch else home / ".vscode-shared"
    return VSCodePaths(home, data, extensions, home / "Desktop", shared)


def scratch_args() -> list[str]:
    """Added to every code call: without them the call drives the VS Code already running."""
    if not scratch_dir():
        return []
    paths = vscode_paths()
    # w/o --shared-data-dir a scratch VS Code reads + writes the owner's ~/.vscode-shared
    return ["--user-data-dir", str(paths.data), "--extensions-dir", str(paths.extensions),
            "--shared-data-dir", str(paths.shared)]


def has_extension(name: str, extensions: Path | None = None) -> bool:
    return name.lower() in installed(extensions)


EXTENSION_FOLDER = re.compile(r"^(.+?)-\d")
# a list entry's absolute path is a file URI path: on Windows a "/" stands before the drive letter
DRIVE_URI_SLASH = re.compile(r"^/(?=[A-Za-z]:)")


def installed(extensions: Path | None = None, listing: Path | None = None) -> dict[str, Path]:
    """id (lower case) -> folder of each extension in VS Code's default profile (`listing`: of another one).

    The extensions dir holds every profile's => a viewer from another profile read as present and resumes
    showed as binary. So the list file decides; folder names only without one.
    """
    extensions = extensions or vscode_paths().extensions
    listing = listing or extensions / "extensions.json"
    try:
        entries = json.loads(listing.read_text(encoding="utf-8"))
    except FileNotFoundError:
        found = {}
        for folder in extensions.glob("*-*"):
            match = EXTENSION_FOLDER.match(folder.name)
            if match and folder.is_dir():
                found[match.group(1).lower()] = folder
        return found
    except (OSError, ValueError):
        return {}
    found = {}
    for entry in entries if isinstance(entries, list) else []:
        try:
            relative = entry.get("relativeLocation")  # older lists: absolute path only
            folder = extensions / relative if relative else Path(DRIVE_URI_SLASH.sub("", entry["location"]["path"]))
            found[entry["identifier"]["id"].lower()] = folder
        except (KeyError, TypeError, AttributeError):
            continue
    return found


def storage_file(paths: VSCodePaths | None = None) -> Path:
    return (paths or vscode_paths()).data / "User" / "globalStorage" / "storage.json"


def read_storage(paths: VSCodePaths | None = None) -> dict | None:
    """VS Code's own state file (plain JSON); {} before its first start, None if unreadable."""
    try:
        data = json.loads(storage_file(paths).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes  # os.kill(pid, 0) on Windows ends the process
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code_ = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code_))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code_.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # someone else's process: alive
    return True


def vscode_running(paths: VSCodePaths | None = None) -> bool:
    """VS Code holds this data dir: code.lock names its main process."""
    lock = (paths or vscode_paths()).data / "code.lock"
    try:
        text = lock.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return False
    except OSError:
        return True  # can't tell => as if running: change nothing
    try:
        return process_alive(int(text.split()[0]))
    except (ValueError, IndexError):
        return True


def register_protocol() -> None:
    # toast click -> jobfinder: URL -> Desktop launcher; per-user key, no admin
    import winreg
    key = rf"Software\Classes\{notify.PROTOCOL}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f"URL:{cfg.NAME}")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{key}\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'"{WINDOWS_LAUNCHER}"')


def ensure_mac_icon(old: Path | None = None, app: Path | None = None) -> None:
    # a .command icon keeps its Terminal window open, an app icon can show the generic script picture:
    # the maker replaces both in place, so the icon keeps its spot on the Desktop
    paths = vscode_paths()
    old = old or paths.desktop / f"{cfg.NAME}.command"
    app = app or paths.desktop / f"{cfg.NAME}.app"
    current = app / "Contents" / "Resources" / "applet.icns"
    stale = app.exists() and (not current.exists() or current.read_bytes() != MAC_ICON.read_bytes())
    if old.exists() or stale:
        # maker writes $HOME/Desktop => scratch run rebuilds a scratch icon, never the owner's
        subprocess.run(["bash", str(MAC_ICON_MAKER), str(app)], check=False, capture_output=True,
                       env={**os.environ, "HOME": str(paths.home)})


def ensure_schedule() -> None:
    """The daily check runs at the settings' times (autorun.ensure_current)."""
    try:
        autorun.ensure_current()
    except (Exception, SystemExit):
        pass


OLD_DESKTOP_NAME = "Job Finder"  # installs before 2026-09-26


def windows_shortcut_script(launcher: Path = WINDOWS_LAUNCHER, icon: Path = WINDOWS_ICON,
                            desktop: Path | None = None) -> str:
    import shortcut
    launcher, icon = (autorun.ps_single_quoted_body(v) for v in (launcher, icon))
    desk = "[Environment]::GetFolderPath('Desktop')" if desktop is None else f"'{autorun.ps_single_quoted_body(desktop)}'"
    # missing shortcut stays missing; one aimed elsewhere (another copy) is not ours. Old name:
    # renamed to ours, or deleted when ours also opens this install - one icon
    return f"""$ErrorActionPreference = 'Stop'
$desk = {desk}
$new = Join-Path $desk '{cfg.NAME}.lnk'
$shell = New-Object -ComObject WScript.Shell
foreach ($name in @('{cfg.NAME}.lnk', '{OLD_DESKTOP_NAME}.lnk')) {{
    $p = Join-Path $desk $name
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) {{ continue }}
    $l = $shell.CreateShortcut($p)
    if ($l.TargetPath -ne '{launcher}') {{ continue }}
    if ($p -ne $new -and (Test-Path -LiteralPath $new -PathType Leaf) -and $shell.CreateShortcut($new).TargetPath -eq '{launcher}') {{
        Remove-Item -LiteralPath $p -Force
        continue
    }}
    Set-ItemProperty -LiteralPath $p -Name IsReadOnly -Value $false
    $l.IconLocation = '{icon},0'
    $l.WindowStyle = {shortcut.SHOW_MINIMIZED}
    $l.Save()
    if ($p -ne $new -and -not (Test-Path -LiteralPath $new)) {{ Rename-Item -LiteralPath $p -NewName '{cfg.NAME}.lnk' }}
}}
"""


def ensure_windows_icon(done: Path = WINDOWS_ICON_DONE, run=autorun.powershell) -> None:
    # older installs: VS Code's icon, console over the screen, old name. Fixed by hidden powershell;
    # the marker holds the script that ran, so a changed script runs once more. Never stops a launch
    script = windows_shortcut_script()
    try:
        if done.read_text(encoding="utf-8") == script:
            return
    except (OSError, ValueError):
        pass  # no marker, or one that can't be read: run again
    try:
        if run(script).returncode == 0:
            done.parent.mkdir(parents=True, exist_ok=True)
            done.write_text(script, encoding="utf-8")
    except (OSError, ValueError):
        pass


def windows_create_shortcut_script(launcher: Path = WINDOWS_LAUNCHER, icon: Path = WINDOWS_ICON,
                                   desktop: Path | None = None, folder: Path = cfg.ROOT) -> str:
    import shortcut
    launcher, icon, folder = (autorun.ps_single_quoted_body(v) for v in (launcher, icon, folder))
    desk = "[Environment]::GetFolderPath('Desktop')" if desktop is None else f"'{autorun.ps_single_quoted_body(desktop)}'"
    return f"""$ErrorActionPreference = 'Stop'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ({desk}) '{cfg.NAME}.lnk'))
$link.TargetPath = '{launcher}'
$link.WorkingDirectory = '{folder}'
$link.IconLocation = '{icon},0'
$link.WindowStyle = {shortcut.SHOW_MINIMIZED}
$link.Save()
"""


def create_desktop_icon() -> None:
    """Installer + setup step: the Desktop icon, made or made again. A scratch run (JOBS_VSCODE_DIR) writes
    under the scratch folder, never the owner's Desktop. Exit 1 w/ one plain line when it can't."""
    paths = vscode_paths()
    if sys.platform == "win32":
        desktop = paths.desktop if scratch_dir() else None
        if desktop:
            desktop.mkdir(parents=True, exist_ok=True)
        made = autorun.powershell(windows_create_shortcut_script(desktop=desktop)).returncode == 0
        target = desktop or "your Desktop"
    elif sys.platform == "darwin":
        app = paths.desktop / f"{cfg.NAME}.app"
        subprocess.run(["bash", str(MAC_ICON_MAKER), str(app)], check=False, capture_output=True,
                       env={**os.environ, "HOME": str(paths.home)})
        made = app.is_dir()
        target = paths.desktop if scratch_dir() else "your Desktop"
    else:
        sys.exit(f"{cfg.NAME} makes its icon only on Windows and on a Mac.")
    if not made:
        sys.exit(f"{cfg.NAME} could not put its icon on {target}.")
    print(f"The {cfg.NAME} icon is on {target}.")


def ensure_start_shortcut(path: Path | None = None) -> None:
    # Start Menu shortcut carrying our app id => morning toast says CEZ Job Finder w/ its icon,
    # not "Windows PowerShell". Bytes from Python (shortcut.py): no compiled code. Rewritten when
    # the install moved; any failure => no shortcut => toast keeps PowerShell's id
    import shortcut
    path = path or notify.start_shortcut()
    try:
        data = shortcut.build(str(WINDOWS_LAUNCHER), str(WINDOWS_ICON), str(WINDOWS_LAUNCHER.parent),
                              notify.APP_ID)
        if path.is_file() and path.read_bytes() == data:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except (OSError, ValueError):
        pass


def ensure_toast_wiring() -> None:
    # Windows holds one jobfinder: key and one Start Menu entry for each user, and vscode_paths
    # cannot redirect them. A scratch run (JOBS_VSCODE_DIR) leaves them on the owner's install.
    if scratch_dir():
        return
    register_protocol()
    ensure_start_shortcut()


def chosen_ai() -> str | None:
    import ai  # here, not on top: ai imports this module
    name = ai.current()
    # installs before the choice file (or a repaired one) => the AI found from its extension is
    # written down: the window extension reads only the file, and w/o it every button copied
    if name and not ai.CHOICE_FILE.is_file():
        try:
            ai.set(name)
        except (OSError, ValueError):
            pass
    return name


# what quotes cannot carry through cmd.exe: a quote, a line end, a last backslash (it eats the closing quote)
CMD_REFUSED = re.compile(r'["\r\n\0]|\\$')
CMD_VARIABLE = re.compile(r"(?=%([^%:]+)[^%]*%)")
# names that cmd.exe fills in w/o an environment variable of that name
CMD_DYNAMIC_VARIABLES = frozenset({"cd", "date", "time", "random", "errorlevel", "cmdextversion", "cmdcmdline",
                                   "highestnumanodenumber"})


def cmd_line(parts: list[str]) -> list[str] | str:
    """`code` on Windows is code.cmd, run by cmd.exe: w/o quotes around each part an `&` in a name (a profile
    `R&D`) ends the command and starts another. ValueError: a part quotes cannot carry (same rule: install.js spawnPlan)."""
    if sys.platform != "win32" or not parts[0].lower().endswith((".cmd", ".bat")):
        return parts
    variables = {name.lower() for name in os.environ} | CMD_DYNAMIC_VARIABLES
    for part in parts:
        if CMD_REFUSED.search(part) or any(found.lower() in variables for found in CMD_VARIABLE.findall(part)):
            raise ValueError(f"cmd.exe cannot carry {part!r}")
    quoted = " ".join(f'"{part}"' for part in parts)
    # `/s` strips the outer pair of quotes and reads the rest as it is; a string stops Python's own `\"` quoting
    return f'"{os.environ.get("ComSpec", "cmd.exe")}" /d /s /c "{quoted}"'


def code_command(args: list[str], profile: list[str] | None = None) -> list[str] | str | None:
    """The one place a code call is built; None w/o VS Code. `profile`: the flags of a named profile."""
    exe = shutil.which("code")
    if not exe:
        return None
    return cmd_line([exe, *scratch_args(), *(profile or []), *args])


def code(args: list[str], quiet: bool = False, timeout: float | None = None) -> int:
    try:
        command = code_command(args)
    except ValueError:
        sys.exit(f"{cfg.NAME} cannot start VS Code. A folder name or file name here has a quote mark or a %NAME% "
                 "that Windows cannot use. Change the name, then try again.")
    if not command:
        sys.exit(f"{cfg.NAME} could not find VS Code. Run its installer again.")
    # VS Code started cold inherits console => launcher's terminal window stays up until VS Code
    # quits, and closing it can take VS Code down (measured 2026-09-28, Windows Terminal)
    own_hidden_console = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    # A pipe stays open in the process that code.cmd starts, and the time limit then waits for it.
    unread = subprocess.DEVNULL if quiet else None
    return subprocess.run(command, check=False, stdout=unread, stderr=unread,
                          creationflags=own_hidden_console, timeout=timeout).returncode


def open_in_vscode(file: str) -> bool:
    """A file as a tab of the window that was last in use, for a chat that no window said it belongs to."""
    try:
        return code(["--reuse-window", str(Path(file).resolve())]) == 0
    except SystemExit:
        return False


# AI chat panel per choice; Copilot's chat is built into VS Code => nothing to add
AI_EXTENSIONS = {"claude": CLAUDE_EXTENSION, "chatgpt": "openai.chatgpt"}
AI_PANEL_NAMES = {"claude": "the Claude chat panel", "chatgpt": "the ChatGPT chat panel"}


def installed_version(name: str) -> str | None:
    folder = installed().get(name.lower())
    try:
        return str(json.loads((folder / "package.json").read_text(encoding="utf-8"))["version"])
    except (TypeError, OSError, ValueError, KeyError):
        return None


# the Marketplace call that fetches the newest window extension (offline: ends early or at this cap)
INSTALL_BY_ID_TIMEOUT = 60


def developer_checkout() -> bool:
    return (cfg.ROOT / ".git").exists()


def install_newest_window_extension() -> bool:
    """The newest Marketplace build of the window extension, by id, no version pin: it carries its own
    program, which `jobs.py update` swaps in. False when the call fails or the computer is offline."""
    import vscode_ext
    try:
        return code(["--install-extension", vscode_ext.extension_id(), "--force"], quiet=True,
                    timeout=INSTALL_BY_ID_TIMEOUT) == 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, SystemExit):
        return False


# one uninstall call took 0.3 s (app/docs/app-window.md #y); past this VS Code never answered
UNINSTALL_TIMEOUT = 30
# the downloads of a first start (AI panel, the side bar) on a slow line; past this the start goes on
EXTENSIONS_INSTALL_TIMEOUT = 300


# the window extension's id in an install made before the Marketplace listing (same id: app/vscode/start.js)
RETIRED_EXTENSION_ID = "cez-job-finder.window"


def profile_extension_lists() -> list[tuple[list[str], dict[str, Path]]]:
    """(the `code` profile flags, the extensions its list names) of every named profile and of the default one."""
    paths = vscode_paths()
    named = [p for p in (read_storage(paths) or {}).get("userDataProfiles") or []
             if isinstance(p, dict) and p.get("name") and p.get("location")]
    lists = [(["--profile", str(p["name"])], paths.data / "User" / "profiles" / str(p["location"]) / "extensions.json") for p in named]
    lists.append(([], paths.extensions / "extensions.json"))
    return [(flags, installed(paths.extensions, listing)) for flags, listing in lists if listing.exists()]


def window_extension_holders() -> list[tuple[list[str], str]]:
    """(profile flags, id) of each profile list that names the window extension, by its id or the retired
    one. An uninstall call takes one id out of one list (#y)."""
    import vscode_ext
    ids = (vscode_ext.extension_id().lower(), RETIRED_EXTENSION_ID)
    return [(flags, name) for flags, names in profile_extension_lists() for name in ids if name in names]


def retired_extension_holders() -> list[tuple[list[str], str]]:
    """Lists that name the retired id beside a current one that can start (readable `package.json`): both
    register the same commands, so the second fails (#aa)."""
    import vscode_ext
    try:
        current = vscode_ext.extension_id().lower()
    except (OSError, ValueError, KeyError):
        return []
    return [(flags, RETIRED_EXTENSION_ID) for flags, names in profile_extension_lists()
            if RETIRED_EXTENSION_ID in names and current in names and has_readable_manifest(names[current])]


def has_readable_manifest(extension_folder: Path) -> bool:
    try:
        return isinstance(json.loads((extension_folder / "package.json").read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return False


def remove_retired_extension() -> None:
    """The retired extension out of each list, with VS Code closed only: the call restarts the extensions of a window
    that is open on that list, and a chat there stops (#aa)."""
    if not vscode_running():
        uninstall_from(retired_extension_holders())


def uninstall_from(holders: list[tuple[list[str], str]]) -> None:
    """One call for each holder; a call that fails, or a profile name cmd.exe cannot carry, leaves its list
    as it is - `doctor` names a retired id that stays."""
    for profile, name in holders:
        try:
            command = code_command(["--uninstall-extension", name], profile=profile)
            if not command:
                return
            # no pipes: one stays open in the process that code.cmd starts, and the time limit waits for it
            subprocess.run(command, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=UNINSTALL_TIMEOUT,
                           creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def uninstall_window_extension() -> tuple[bool, str]:
    """The window extension out of each profile that lists it, one call each: a call removes it from
    one profile only. (ok, plain line) from the lists after the calls; never raises. Scratch run: scratch dirs only."""
    holders = window_extension_holders()
    if not holders:
        return True, f"There is nothing to remove. The {cfg.NAME} extension is not in VS Code."
    uninstall_from(holders)
    if window_extension_holders():
        return False, (f"Job Finder cannot confirm that the {cfg.NAME} extension is removed from VS Code. Close VS Code, then run this again. "
                       "Or remove the extension in the VS Code Extensions list.")
    return True, f"The {cfg.NAME} extension is removed from VS Code."


# app/vscode/chat.js SKILL_NAME + SKILL_MARK: the extension writes the file, a file without the mark is the user's own
CHAT_SKILL = Path("skills") / "job-finder" / "SKILL.md"
CHAT_SKILL_MARK = "Written by CEZ Job Finder."


def remove_chat_skill() -> bool:
    """The Claude skill that the side bar's buttons call, out of the user's home folder. False: still there."""
    skill = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / CHAT_SKILL
    try:
        if CHAT_SKILL_MARK in skill.read_text(encoding="utf-8"):
            skill.unlink()
            skill.parent.rmdir()
    except FileNotFoundError:
        return True
    except (OSError, UnicodeDecodeError):
        return not skill.exists()
    return True


def missing_extensions(choice: str | None) -> list[tuple[str, str]]:
    """(install arg, plain name) of each one that VS Code lacks; read off its list, no code call."""
    import vscode_ext
    missing = []
    if choice in AI_EXTENSIONS and not has_extension(AI_EXTENSIONS[choice]):
        missing.append((AI_EXTENSIONS[choice], AI_PANEL_NAMES[choice]))
    try:
        if not developer_checkout():
            # installed folder: by id from the Marketplace, never built; a listed copy of any
            # version stays, `jobs.py update` moves it on
            if installed_version(vscode_ext.extension_id()) is None:
                missing.append((vscode_ext.extension_id(), f"{cfg.NAME}'s side bar"))
        # developer checkout: other version listed (older or newer) => this checkout's build; VS Code
        # refuses an older one w/o --force yet exits 0 (app/docs/app-window.md #4)
        elif installed_version(vscode_ext.extension_id()) != vscode_ext.manifest()["version"]:
            missing.append((str(vscode_ext.build()), f"{cfg.NAME}'s side bar"))
    except (OSError, ValueError, KeyError, RuntimeError):
        pass  # a checkout that cannot build it: VS Code keeps the copy it has
    return missing


def ensure_extensions(missing: list[tuple[str, str]], quiet: bool = True) -> bool:
    """All of `missing` in ONE code call: as long as one install (measured)."""
    ok = True
    if missing:
        if not quiet:
            print("Adding " + ", ".join(name for _, name in missing) + "...")
        args = [a for ext, _ in missing for a in ("--install-extension", ext)]
        try:
            ok = code([*args, "--force"], quiet=True, timeout=EXTENSIONS_INSTALL_TIMEOUT) == 0
        except subprocess.TimeoutExpired:
            ok = False  # the next start tries again
    return ok


def version_tuple(text: object) -> tuple[int, ...] | None:
    try:
        return tuple(int(part) for part in str(text).strip().split("."))
    except ValueError:
        return None


# the settings file that a program from before the side bar made in its own folder for its own window
GENERATED_SETTINGS = cfg.ROOT / ".vscode" / "settings.json"
GENERATED_MARK = "// generated by app/workspace.py"
# a start script from before the side bar shows a picture until window-ready is new
SPLASH_LEFTOVERS, SPLASH_DONE = ("splash-start", "splash-windows.ps1"), "window-ready"


def end_old_splash(data: Path | None = None) -> None:
    data = data or cfg.DATA
    with contextlib.suppress(OSError):
        if any((data / name).exists() for name in SPLASH_LEFTOVERS):
            (data / SPLASH_DONE).write_text("", encoding="utf-8")
            for name in SPLASH_LEFTOVERS:
                (data / name).unlink(missing_ok=True)


def remove_generated_settings(settings: Path = GENERATED_SETTINGS) -> None:
    """With VS Code closed only: a window that is open on the folder reads the file, and its chat panel changes."""
    if vscode_running():
        return
    with contextlib.suppress(OSError, UnicodeDecodeError):
        if settings.read_text(encoding="utf-8").startswith(GENERATED_MARK):
            settings.unlink()


def unlink_window_profile(paths: VSCodePaths | None = None) -> None:
    """A program from before the side bar made a VS Code profile for its window and opened its folder in it. The folder
    opens in the user's own profile again; the profile stays. VS Code reads this file at its start: closed only."""
    paths = paths or vscode_paths()
    storage = None if vscode_running(paths) else read_storage(paths)
    links = (storage or {}).get("profileAssociations")
    if not isinstance(links, dict):
        return
    made = {p.get("location") for p in storage.get("userDataProfiles") or [] if isinstance(p, dict) and p.get("name") == cfg.NAME}
    kept = {kind: {k: v for k, v in named.items() if v not in made} if isinstance(named, dict) else named for kind, named in links.items()}
    if kept == links:
        return
    target = storage_file(paths)
    temp = target.with_name(target.name + ".jobfinder")
    with contextlib.suppress(OSError):
        temp.write_text(json.dumps({**storage, "profileAssociations": kept}, indent=4), encoding="utf-8")
        os.replace(temp, target)


def keep_up() -> None:
    """What this computer holds for Job Finder outside VS Code, brought up to this program: after each `jobs.py update`,
    so at each click on the Desktop icon and each update that the side bar runs."""
    end_old_splash()
    if sys.platform == "win32":
        ensure_toast_wiring()
        ensure_windows_icon()
    if sys.platform == "darwin":
        ensure_mac_icon()
    cfg.ensure_private_dirs()
    ensure_schedule()
    watch_chrome()


def window_setup() -> None:
    """Installer step: the extensions into VS Code, w/ plain progress lines."""
    cfg.ensure_private_dirs()
    if not ensure_extensions(missing_extensions(chosen_ai()), quiet=False):
        sys.exit("Job Finder could not add all of its parts to VS Code.")
    print("VS Code is ready.")


def watch_chrome() -> None:
    """Mac: Job Finder's Chrome with no window keeps the user's own Chrome from opening (apply/browser.py watch). Its
    watcher starts with each tab handed out; one left from before a restart has none, so this starts it too."""
    try:
        from apply import browser
        browser.start_watch()
    except Exception:
        pass


# the side bar's window takes this file and shows the tab (app/vscode/start.js SHOW_SIDE)
SHOW_SIDE = "show-side"
# s for a window that is open to take it, and for a VS Code that starts first
SHOW_SIDE_WAIT, SHOW_SIDE_COLD_WAIT = 6.0, 45.0


def ask_for_side_tab(call: list[str], wait: float) -> bool:
    """True once a window took the request. Written new for each call: a window leaves an old one alone."""
    request = cfg.DATA / SHOW_SIDE
    request.write_text("", encoding="utf-8")
    code(call)
    deadline = time.monotonic() + wait
    while request.exists():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)
    return True


def own_folder_args() -> list[str]:
    """The side bar shows the default folder of this computer; a program elsewhere shows in a window on its own folder."""
    default = Path(os.environ.get("JOBS_DIR") or Path.home() / "jobs")
    return [] if default.resolve() == cfg.ROOT.resolve() else [str(cfg.ROOT)]


def default_profile_args() -> list[str]:
    """A new window takes the profile of the window used last. VS Code finds the default one by its translated name,
    and makes a profile for a name it does not find: named only where no language pack is installed."""
    try:
        packs = json.loads((vscode_paths().data / "languagepacks.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        packs = {}
    except (OSError, ValueError):
        return []
    return [] if packs else ["--profile", "Default"]


def show_side_tab() -> None:
    """VS Code to the front, in the window the user has, with the side bar open. A window of a profile without the
    extension takes no request: a new window on the default profile does."""
    folder = own_folder_args()
    # `--reuse-window <folder>` puts the folder in the place of the project that the window holds
    if not folder and ask_for_side_tab(["--reuse-window"], SHOW_SIDE_WAIT if vscode_running() else SHOW_SIDE_COLD_WAIT):
        return
    if not ask_for_side_tab([*default_profile_args(), "--new-window", *folder], SHOW_SIDE_COLD_WAIT):
        (cfg.DATA / SHOW_SIDE).unlink(missing_ok=True)
        sys.exit(f"VS Code did not show {cfg.NAME}. Click its icon on the left of VS Code.")


# the picture that the start scripts show (app/install/starting-*) closes once this file is new
START_DONE = "start-done"


def end_starting_sign() -> None:
    with contextlib.suppress(OSError):
        cfg.DATA.mkdir(parents=True, exist_ok=True)
        (cfg.DATA / START_DONE).write_text("", encoding="utf-8")


def main() -> None:
    """The side bar first: only what it can't show without runs before it."""
    try:
        cfg.ensure_private_dirs()
        unlink_window_profile()
        remove_generated_settings()
        missing = missing_extensions(chosen_ai())
        panels = [one for one in missing if one[0] in AI_EXTENSIONS.values()]
        ensure_extensions([one for one in missing if one not in panels])
        remove_retired_extension()
        show_side_tab()
    finally:
        # a start that failed ends here: the start script's message waits for no download
        end_starting_sign()
    refresh_today()
    # a failure here is not that the start failed
    with contextlib.suppress(OSError, SystemExit):
        ensure_extensions(panels)


def refresh_today() -> None:
    """As a status click does: job folders filed, the list made again. The side bar shows either way."""
    if not cfg.SETTINGS.exists():
        return
    try:
        import today
        today.refresh(cfg.load())
    except (Exception, SystemExit) as exc:
        print(f"Job Finder did not update the Today page: {exc}")


if __name__ == "__main__":
    main()
