# Job Finder in VS Code

Job Finder runs from its icon on the left of any VS Code window (`app/vscode/`). It has no window, profile or
settings of its own. The Desktop icon (`app/launch.py`) shows the same side bar.
Measure in a scratch VS Code only (`JOBS_VSCODE_DIR`, [README](README.md)), never the owner's own.

## What runs where

| Part | Where | What it changes in the user's VS Code |
|---|---|---|
| Icon, setup form, Today, the lists under it, status buttons, task buttons | the side bar of the window that the user has open | nothing: no folder added, no setting written, no tab moved |
| Task ("Apply", "Ask Job Finder") | the AI chat of that window | one new chat, its words typed in, not sent |
| Resume, guide, job page, company page | a tab in that window | one tab for each click |
| Application form | Job Finder's own Chrome (`app/apply/browser.py`) | nothing |
| Extension (the AI's chat) | the VS Code profile of the window that ran setup | the extension |

Owner 2026-12-28: "i want everything to run from vscode side bar not open cez job finder custom window".

## The icon and the side view

- Activity bar icon (`media/activity.svg`, one colour, because VS Code paints it as a mask; art: `desktop-icon.md`).
  Its views show in a trusted window (`isWorkspaceTrusted`) on a computer that can run setup
  (`cezJobFinder.showIcon`). A container with no shown view has no icon, so a Linux or remote window and an
  untrusted window show none (#ad).
- Setup or Today shows, never both (`setIconViewKeys`: read at activation, each time a view shows, each time the window
  gets the focus and after a run). No finished setup (`cezJobFinder.ready` off): a short text and the button "Set up
  CEZ Job Finder". Else the side view with the lists under it (owner 2026-12-24: one click on the icon, no button before the list). Command
  `cezJobFinder.open` ("CEZ Job Finder: Open", palette) shows it too.
- Its folder (`sideFolder`): a trusted window whose first folder is a Job Finder folder shows that one, so a developer
  checkout shows its own jobs. Every other window shows the default folder (`install.jobsFolder`; home or
  `JOBS_DIR`). A page never names the folder.
- The side view (`cezJobFinder.side`, a webview view kept while hidden, `showSide`) draws the setup form
  (`drawWelcome`) until the chat wrote the search settings, then the Today dashboard (`drawToday`), light or
  dark as its window, on the side bar's own background (#ae). The form is drawn once, because a redraw empties
  it; a watcher on Today.md changes it to Today and draws Today again.
- A look at the view starts no program: the list is as old as the last job check, status click or start from the
  Desktop icon. A program runs only from a click. Every click asks the gate first (`start.mayRunProgram`,
  `extension.programUv`, `extension.refusal`): a trusted window, a Job Finder folder, the side view's own folder.
- Look: paper as the install site (heading + rule, jobs split by rules, Waiting on you + Follow up folded until clicked).
  Literata ships in the vsix (`app/vscode/media/fonts`, with OFL-literata.txt; `app/web/assets.py --only fonts`
  builds it), with the site's optical size and weights and a wider Latin set. `localResourceRoots` = that folder, CSP
  `font-src` = `cspSource` only.
- Pages that a window from before the side bar brings back (`cezJobFinder.*` editor tabs) are closed at activation.
- `untrustedWorkspaces: limited`: an untrusted window shows no icon, starts no program and opens no link.

## The lists under Today

Tree views in the same container, folded until the user opens one (`views.js` says what they show,
`trees.js` wires them to VS Code). The shape is GitLens's side bar: icons on a row, the rest on right-click and
in the "..." list, buttons in the title, folded secondary views, a welcome text when a list is empty.

| List | Shows | A click opens |
|---|---|---|
| My Jobs | one group for each stage folder with its count; a job as "Job N - Company - Title", its files in it | the file as a tab, a `.md` file as a page |
| My Resume | the files in plain names | the file as a tab |
| Guides | the guides | the guide as a page |
| Settings | the search settings, the notes about them, what Job Finder knows, which AI | the file; `about show`, then its page; a pick, then `ai` |

- They show where the side view shows (`cezJobFinder.ready`), under the setup form too. A look reads folders and starts
  no program. My Jobs, My Resume and Settings read again when their folder changes; the watch starts at the first look
  and does not hold a folder that a status click moves (#ah). A list that the gate refuses shows its welcome text. The welcome text of a list waits for the key `<view id>.empty`, which each root load sets: no words before the rows.
- A click on a row and a Today button follow one path rule (`today.cleanPath`): under `My Jobs/`, `My Resume/`,
  `My Settings/` or `Guides/`, with no hidden part. The real place must be inside that folder of the real Job Finder
  folder (`extension.placeOf`), so a link or a junction that leads out opens nothing and the click says so. A program
  file shows in no list. The page of what Job Finder knows is the one file outside them: its path is fixed in `views.js`.
- A job's status goes through Today's own keeper (`extension.keeperOf`): one queue and one Undo for each folder. The
  message holds the Undo, because a list has no place for it, and Today shows the same line. The message's button stays
  in the notification list after the Undo time ends.
- A job's number counts only while its folder name matches the company and title in `.data/jd.json`. A renamed folder
  still opens its files, and offers no status and no task, so a click cannot file another job. A folder whose number
  alone changed still counts: the job file holds no number. The list groups a job by its folder, not its status, until
  the program files the folder back.
- Apply, follow-up and interview practice go to the chat as a Today button does, with words from `say.json` only.
- Text of a posting or an employer is a label or a tooltip in plain text, never a command, a link or markup.
- "Add or replace the resume" and a file dropped on My Resume take the same way as the form's pick
  (`extension.takeResume`): `resume-import prepare --file` (`--force` where resume details exist) copies the file to
  `Original resume.<ext>` once its text came out, so My Resume gets no second copy and a file that can't be read
  replaces nothing; with no uv the file is copied there as it is. Then
  "import my resume" goes to the chat, which reads the newest file there and asks what to keep; the import keeps the
  old resume file and details in `.data` (`carry.backup`). A resume that Job Finder made is refused. A dropped link
  that names another computer is refused. An empty list takes no drop (VS Code shows its button in place of the tree),
  so user texts name the button.
- While the setup form shows, a resume and each task of a list go to the form, not to the chat.
- Each action is a palette command as "CEZ Job Finder: ...". With no row, a job command asks which job.
- A file's row can be shown in the file manager and its path copied (right-click), and dragged: a chat takes it as that
  file by its `resourceUri` (#ai). The editor area and its tab bar open a dragged tree row only from what the list's
  `handleDrag` gives (`text/uri-list`, #aj). A dragged `.md` file opens there as source text, not as a page, and a Word
  file gives no link, because a tab shows it as unreadable characters. Because the list declares `text/uri-list`, VS Code
  empties the browser's own `text/uri-list` and `ResourceURLs` types of the drag (read in the 1.151.1 bundle): VS Code's
  chat and editors use its other types. No row renames or deletes ([job folders](jobs/job-folders.md)).
  The copied path is plain text: a folder name can hold `$(...)` or backticks, which a terminal would run.
- What Job Finder knows and About me are open tabs that Copilot can take with its next message: a status line says so.
  A drag of `About me.yml` into a chat sends every kind of note in it.
- `contributes.yamlValidation` names the schema of `My Resume/Resume details.yml`: a user who has the YAML extension sees
  a mistyped fact underlined there, and in no file of another folder name (#ai). Nobody is asked to add it, and no setting is written.

## What a click does

No `vscode://` link handler: any web page or posting could call one. The page sends a button's index, never words,
links or paths. Words come from `.data/today.json`, each matched against `app/vscode/say.json` (shared with
`today.py`, tested), or the button is dropped. CSP `default-src 'none'`, style and script with a nonce, no remote
loads. Yellow only on buttons (owner rule).

| Button | Copilot | Claude | ChatGPT |
|---|---|---|---|
| Task ("Apply", "Make resume") | `workbench.action.chat.open {query, isPartialQuery: true}`: words in the chat box, not sent | `/job-finder <words>` in a new chat in the sidebar, not sent (#j, #af); only for the measured versions (`today.CLAUDE_TESTED`), else the words are copied and the chat opens | words copied, `chatgpt.openSidebar`, one line that says paste |

- Status buttons and the "..." menu (Remove: applications are closed, not interested): `jobs.py status set`
  run by the extension, no chat. The job leaves the page at the click, the save runs behind it, saves queue. Undo for 10 s,
  the last change only (`status undo N --from STATE`). The list is made again 10 s after the last click. A save that
  fails puts the row back with a plain line and the words for the chat.
- A job title or a company opens as a kept tab in the editor area, in VS Code's default place
  (`workbench.browser.newTabPlacement`), and the side bar stays. A VS Code with no browser of its own (before 1.109)
  sends the link to the system browser. No website on record = a plain name.
- A file opens as a kept tab, a `.md` file as a page, not as its source text (`extension.editorFor`): from Today, the
  lists and `jobs.py open`. An editor that the user chose for that kind of file stays. "Folder" shows the job folder in
  the file manager. #The lists under Today says which paths open.
  - A button with a task ("Apply") starts a chat in the window that holds the view, with the words typed in and not
    sent (`sayFromSide`, `chat.chatWords`). "Ask Job Finder" does the same with no words. That chat's folder is the user's
    other work, so the words carry the way to Job Finder's rules:
    - Claude: `/job-finder <words>`. A click writes that personal skill (`chat.skillText`, `~/.claude/skills`): it names
      `AGENTS.md` by its full path. No model starts it (`disable-model-invocation`), so a coding chat never does. A skill
      of that name without `SKILL_MARK` is the user's own: it stays, and the words go the way of the other AIs.
    - The skill's `PreToolUse` hook (`app/chat_gate.py`) says yes to Job Finder's own commands and folders for the rest of
      that chat. It says nothing about any other call: Claude asks. The chat's own folder can hold a stranger's text,
      so the hook allows less than `.claude/settings.json` does in Job Finder's folder: no web fetch, no
      link that is not on the job list (an address can carry out what the chat read), no command that installs, removes
      or replaces the program or sends the email (`TASK_COMMANDS`), no read of the email password or the application
      browser's sign-ins, no write in `.data` other than a task's answers (`ANSWERS`), no network path.
    - The hook reads a command strictly: a pipe, a variable, a redirect or a second program is never approved. Bash and
      PowerShell 5.1 split a word with a quote inside it, or a backslash before the last quote, in different ways
      (measured 2026-12-28: a stranger's script ran under a word that led back to the folder), so such a word is never
      read, and the folder is compared as text.
    - ChatGPT, Copilot, a Claude version not measured: the words, then the full path of `AGENTS.md`. These AIs ask the
      user for each step outside the window's folder as their own settings say.
    - `AGENTS.md` "Chat in another folder" gives the command and path forms for such a chat.
  - `jobs.py open` from such a chat answers to the same window: the extension puts its window's id in `JOBS_WINDOW`
    for the programs that its window starts, and the request's file name carries it. A file that the window does not
    show opens in the computer's own app when it is a PDF, a word processor's file or a folder, never a script; `code <file>` does not run, because it can open
    another window.
  - The setup form's button works as a task button does: answers in `.data/setup-form.json`, words in the window's own
    chat. The picked resume goes straight to `resume-import prepare --file` (`--force` where resume details exist), so a scan or a Pages file is said on the
    page. `job-setup` #0 reads the file and asks only what is missing.
- Not measured: a task in the chat of Copilot or ChatGPT on screen, a Mac.

## Setup

- Setup steps in JS (`app/vscode/install.js`, no `vscode` import: fs, download and exec come in as
  parameters): folder (`JOBS_DIR` or `~/jobs`; an empty or Job Finder folder, else refused), uv from
  PATH or `~/.local/bin` or the pinned release (sha256 checked before any file is written, system `tar`),
  the program copied from the extension's `program/` (an existing program stays, its next update
  swaps it) with the private folders and `.data/ai`, `uv sync`, the AI's chat extension by VS Code itself into the profile of that window
  (`workbench.extensions.installExtension`; no chat stops setup), `jobs.py desktop-icon`
  (`launch.create_desktop_icon`, also run by `install-windows.ps1`). The copy is JS, not `update.swap_in`:
  on Windows `venv-windows.ps1` must run before any Python, and it lives in the program.
- Setup starts in the extension, with no terminal step. Command `cezJobFinder.setup` ("CEZ Job Finder: Set up",
  in the palette) exists in every window where the extension registers: not beside the retired extension, where the palette hides it. In a window VS Code trusts (an empty one counts),
  with no finished setup at Job Finder's folder (`install.jobsFolder`), the first activation in a VS Code
  profile shows one notice, "Set up CEZ Job Finder on this computer?" (Set up / Not now; `globalState`
  `start.SETUP_ASKED` is set before it shows, so never twice). The command: untrusted window => one plain line,
  nothing runs; setup finished before => the side view shows; else one
  pick list for the AI, its title the terms line of the install script, then `install.setUp` under
  `withProgress` (the plain line of each step), then the side view shows its form in the same window; a failure shows the failed step's `line`, and where setup kept their files when it moved some aside. Decisions are pure (`start.showSetupNotice`,
  `start.setupAction`, `start.setupPicks`), node-tested. Child processes: `execFile` capped at 280 s each
  (`SETUP_EXEC_LIMIT_MS`); the download is `https` only, follows redirects, 120 s for the whole file
  (`install.fetchBytes`, `SETUP_DOWNLOAD_LIMIT_MS`). A click on Install in the Extensions view is not measured
  (the run that built this had no desktop); a CLI install activates it (#10).
- Setup limits: the command says one plain line on Linux and in remote windows (`start.setupSupported`). A folder with other Job Finder files gets the repair question, then setup
  (it keeps the program there). `.venv` alone marks no Job Finder folder; OS litter alone is an
  empty folder. VS Code's own `code` is found from `vscode.env.appRoot` (`install.codeBinDir`), put on the child PATH,
  and linked into `~/.local/bin` on a Mac; a `.cmd` / `.bat` start needs a full path, because cmd.exe finds a bare name on the PATH but the script's own `%~dp0` is then the current folder, so it runs through `cmd.exe /d /s /c` with one quoted
  line (`install.spawnPlan`); Windows extracts with `System32/tar.exe`; a uv that answers `--version` is used as it is, as
  the install scripts do (no minimum version is measured; uv reads a lock file of a newer revision). The uv folder goes last on the PATH of the window's extension host and of its terminals (`extension.putUvOnPath`), so that a VS Code that was open before setup finds uv (row z). The `code.cmd` start by full path ran with the real `C:\Program Files\Microsoft VS Code\<commit>\resources\app\bin\code.cmd` (a path with a space, row z); a path with `&` or `(x86)` is measured only with a stand-in `.cmd` in such a folder.

## The Desktop icon

`start-windows.bat` / `start-mac.sh` show the start's picture, run `jobs.py launch`, then `jobs.py update`, then the
message of a launch that failed: it waits for a click, and an update can repair the next start. The order is the
side bar first, all other work after it.

- `launch`: private folders, then the side bar's extension if VS Code's default profile lacks it
  (`launch.missing_extensions`), then the side bar (`launch.show_side_tab`). A missing AI chat panel is added after the
  side bar shows and Today is made again: the tab does not need it, and the install is a Marketplace download. A start
  that fails adds none, so that its message waits for nothing; the first task adds it (`addChatWhenMissing`). It
  writes `.data/show-side` and runs `code --reuse-window`.
  The first window that has the side view deletes the file and shows the view (`extension.takeShowRequest`): the window
  in front at once, another one after `SHOW_TURN_MS`. A file older than `start.SHOW_MAX_AGE_MS` is deleted unseen.
  Each window that has the side view makes `.data/open-link` for that watch, with no gate; no program starts.
  A program outside the default folder opens a new window on its own folder: `--reuse-window <folder>` would replace
  the user's project.
- No window takes it in time (an untrusted window, a profile without the extension): `code --new-window` and one more wait.
  Still none: the start script shows one plain message that names the icon. VS Code gives a new window the profile of the
  window used last, so the call names the default profile (`launch.default_profile_args`; bundle read, 1.151.1).
- The window from before the side bar had a VS Code profile, CEZ Job Finder, linked to Job Finder's folder. With VS Code
  closed, a click takes the link out (`launch.unlink_window_profile`), so the folder opens in the user's own profile. The
  profile itself stays for the user to delete. VS Code closed too: the settings file that the older program made in Job
  Finder's folder goes (`launch.remove_generated_settings`), and the extension from before the listing (#aa).
- Then Today is made again (`launch.refresh_today`), as a status click does.
- Windows and Mac only. The icon opens no window of its own when VS Code is open.
- The start's picture (`app/install/starting-windows.ps1`, `starting-mac.js`): a small window on top, "Opening CEZ Job
  Finder...". It is not a window of Job Finder's own that stays: it closes when `.data/start-done` is new
  (`launch.end_starting_sign`, once the side bar shows or the launch failed), after 60 s, or on a click. The 60 s cover
  only the wait for the window: an extension install or a first `.venv` build before it can outlast the picture. Both start
  scripts write that file too when the launch fails, so the picture never covers the message. It never takes the
  keyboard (`ShowActivated="False"`, a Mac `orderFrontRegardless`): a window that did could keep VS Code behind it.
- `venv-windows.ps1` checks file signatures (slow). It runs before the launch only when `uv run python` does not
  start, and after the launch at each start (the morning check's `pythonw.exe` needs it too). On a first start that
  check can rebuild `.venv` while the side bar is up: a button clicked in those seconds can fail once.
- After each update `jobs.py window-update` runs the NEW program's `launch.keep_up`: the Desktop and Start icons, the
  schedule, the Mac's Chrome watcher, and the end of an older program's loading picture (`launch.end_old_splash`). The side bar's own update runs it too, so a user who never clicks the
  Desktop icon gets it.

### Start times

Measured 2026-12-28 on Windows 11, VS Code 1.151.1, a scratch VS Code (`JOBS_VSCODE_DIR`) and a test install with
8 placeholder jobs, the start script run as the shortcut runs it. Seconds from the start; "side bar" is when a
window takes `.data/show-side`, the tab's drawing comes after it.

| Case | Before: on screen | Before: side bar | After: on screen | After: side bar |
|---|---|---|---|---|
| VS Code open | nothing until VS Code comes forward | 1.35 to 1.58 | picture at 0.67 to 0.74 | 0.69 to 0.77 |
| VS Code closed | VS Code window at 1.3 to 3.2 | 3.4 to 6.7 | picture at 0.65 to 0.70 | 2.8 to 4.1 |

Each step of one start (before the change, same setup):

| Step | Seconds | When |
|---|---|---|
| `venv-windows.ps1` | 0.52 (1.65 on the first run) | before the side bar; now after it |
| `uv run` + Python start + `import launch` | 0.23 to 0.32 | before |
| `unlink_window_profile`, `remove_generated_settings`, `missing_extensions`, `remove_retired_extension` | 0.03 together | before |
| `code --install-extension` of the side bar, only when it is missing | 2.5 | before |
| `code --reuse-window` returns | 1.13 to 1.15 | the window takes the request about 0.4 s (open) or 2.4 to 4 s (closed) after the call starts |
| `refresh_today` | 1.85 to 2.34 | after |
| `jobs.py update` | 2.1 to 2.25 | after |

- Closed: most of the time is VS Code's own start, then the extension's (`onStartupFinished`). The start's picture
  covers it. `Code.exe` run directly instead of `code.cmd` was not faster (2.3 to 2.6 s against 2.4 s).
- Not measured: a Mac (its path, `starting-mac.js` included, is covered by tests only); a double-click while another program has the keyboard,
  where a window that is not in front waits `SHOW_TURN_MS` before it takes the request, and where Windows decides
  which program gets the keyboard; a computer whose disk cache is cold; Smart App Control, which can show its
  notice once when the start tries Python before `venv-windows.ps1` repaired it.

## Program update

- `jobs.py update` in a folder without `.git` installs the newest extension by id (`INSTALL_BY_ID_TIMEOUT`; offline or
  failed: the installed one counts), then swaps the `program/` folder of the installed extension into the folder (no
  `main.zip` download). A `.git` folder pulls with git.
- The build lists the program files in `program-files.json` beside `program/`; `shipped(program)` hashes only those, so
  a stray file neither changes the digest nor reaches the folder. The hashes must give the digest in
  `program-digest.json`: a copy with a changed or absent file, or with no digest file, swaps nothing, and `jobs.py
  doctor` names it (`update.copy_is_unusable`; a copy with no list is an older build and is not named). A start
  with nothing to swap takes 0.23 s after the install call (measured 2026-12-22, Windows).
- `update.swap_in` writes `.data/program-digest`; the vsix carries the same digest (`vscode_ext.build`). A task button
  compares them before the words go to the chat (`start.programBehind`) and runs `jobs.py update` with the extension's
  own program folder in `JOBS_CARRIED_PROGRAM`: no download, no install. An extension that carries an older program than
  the folder has (`update.is_older`) changes nothing; its digest goes into `.data/update-skipped`, so that window does not
  ask again.
- A developer checkout installs its own built vsix, not the listing's.
- Settings Sync can install the extension on the user's other computers (#5). There it shows its icon and offers setup
  one time.

## Own update - what + why

A VS Code window with the side view changes to a newer copy of the extension by itself, with no restart.
Without this, a fix on the Marketplace reaches such a window only after a click on "Restart Extensions"
(owner 2026-12-28).

- Measured (bundle read, VS Code 1.151.1, 2026-12-28): VS Code asks the Marketplace for extension updates when
  a window starts, then every 12 h (`UpdatesCheckInterval`; only with `extensions.autoCheckUpdates` on). It
  installs an update by itself only `extensions.autoUpdateDelay` hours after the release (default 12;
  publishers on VS Code's own trusted list are exempt): "helps avoid installing potentially problematic
  updates immediately after release". An active extension keeps its old copy until "Restart Extensions"
  (`canRemoveExtension` is false once activation started). `extensions.autoRestart` restarts every extension
  of the window, which stops a chat mid-answer. `workbench.extensions.action.checkForUpdates` opens the
  Extensions view or a dialog.
- VS Code alone decides an install. The extension asks the Marketplace for nothing and installs nothing.
  Rejected 2026-12-28: an own check that ran `workbench.extensions.installExtension`. An extension cannot
  see the "Auto Update" switch of one extension (storage key `extensions.donotAutoUpdate`), the window's
  profile or the metered-connection result, so that check installed over a user's choice.
- `shell.js` is the extension's `main`. It loads `extension.js` of a copy and that copy's modules from the copy's
  folder with its own loader and gives them its own `vscode`: VS Code hands out the API by the folder of the
  file that asks, and knows only the folder that it started. The copy gets VS Code's context with the copy's
  folder, version and its own `subscriptions`.
- The shell follows `extensions.json` in the extensions folder, the default profile's list of installed
  extensions. VS Code gives an extension no path of a named profile (`globalStorageUri` is the default
  profile's in every profile). A window follows the list only when the list names the copy that the window
  started: a window of a named profile that holds another version, and a developer checkout, change
  nothing. Limit: a window of a named profile that holds the same version follows the default profile's
  list, so a version pinned in that profile alone holds there only from the next restart.
- A newer copy that the list names takes the place of the copy at work. The old copy's `release()` saves a
  job just removed and turns the side view's key off, so VS Code closes the view and the lists. The shell disposes the old
  copy's subscriptions and activates the new copy, which turns the key on: VS Code opens them through
  the new copy's providers (#ah). The shell looks when the
  list changes, when the window comes to the front, and at a fixed interval (`RETRY_EVERY_MS`).
- Only where the copy's `swappable()` holds: a window that shows the icon, with no setup running, no form
  that is half filled in, no task on its way to the chat, no list action at work and no status click that still has its Undo.
- A window keeps the `contributes`, activation events and capabilities of the copy that it started. A newer
  copy that changes one of them (`selfupdate.WINDOW_KEEPS`) waits for a restart of the extensions.
- A newer copy that does not load leaves the old copy at work. A side view that does not close, or a copy
  that does not start, gives the place back, and that window does not try that version again.
- The shell itself changes only when the window restarts its extensions. A copy keeps this contract for the
  shells of older copies: entry file `extension.js`; exports `activate(context)` (may return a promise),
  `deactivate()`, `swappable()`, `release()` (resolves true when the copy holds no view); `package.json`
  `main` = `./shell.js`.
- The program in the Job Finder folder is not part of this. #Program update says when it changes.

## Links and tabs

VS Code's Integrated Browser (1.109+): any http(s) site, sign-ins, uploads. Bundle read, VS Code 1.140 and 1.151.1;
live probes #r, #s.

- `workbench.action.browser.open` takes a url string or an object. Ours passes the string, never `reuseUrlFilter`: a
  matching tab is re-navigated, which empties a half-filled form.
- Sign-ins, site data and the list of visited pages of such a tab are not Job Finder's. With VS Code's default storage
  (`workbench.browser.dataStorage` = `global`) all local windows share them, and they stay after the extension and Job
  Finder's folder are removed. The palette command "Browser: Clear Storage (Global)" removes them, for
  every page in that shared storage; with `workspace` it is "Browser: Clear Storage (Workspace)" in that window.
  `status sent` reads no history of VS Code's browser.
- The window that Job Finder had before the side bar kept its sign-ins apart, in the storage of Job Finder's folder
  (#s): `<data>/User/workspaceStorage/<id>/browserStorage`, `<data>` = `launch.vscode_paths`. "Browser: Clear Storage
  (Workspace)" in a window on that folder empties them where that storage is set; else delete the folder whose
  `workspace.json` names Job Finder's folder.
- `workbench.action.browser.openExternal` sends the page shown to the system browser: "Open in External Browser" in
  the "..." at the end of the page's address bar.
- Only localhost links route there by themselves; `vscode.env.openExternal` goes to the system browser, so ours calls the
  command.
- A web page in a tab cannot load, fetch or open a `file://` page (#r: Chromium's http to file block holds).
- Tab API: a browser tab's `input` is undefined, its URL is unreadable.
- Tabs are sandboxed; links to other programs (`vscode://`) are refused (#r: 0 of 4 ways reached a stand-in
  program). Pages see `window.__vscode_helpers` and "Code/ Electron/" in the user agent, so captcha scores can drop.
  `mailto:` does nothing.
- Google blocks Google-account sign-in in embedded browsers (since 2021), untested here: `jobs.py open --outside`.
- Claude's chat vs the window's tabs (bundle read: Claude Code extension 2.1.289 + its CLI, VS Code
  1.140; plan-29g.11). "Browser connected" over Claude's chat box = Claude in Chrome (Anthropic's
  Chrome extension) joined to that chat: it drives the user's own Google Chrome, never a tab here.
  Shows once its server is added to the chat, before Chrome answers; its x = "Disconnect browser".
  - Window tabs never reach Claude: the extension has no code for VS Code's browser (0 refs to
    `workbench.action.browser*`; tab `input` undefined anyway), its IDE tools = diagnostics only
    (+ Jupyter when connected), `@browser` lists Chrome's tabs (`tabs_context_mcp`).
  - Connects at chat start when Claude in Chrome "Enabled by default" is on
    (`claudeInChromeDefaultEnabled` in `~/.claude.json`, CLI default off; per computer user = every
    window, scratch included) + claude.ai subscription sign-in; or when the user types `@browser` /
    `/chrome`.
  - Page data reaches the AI account only when Claude calls a Claude in Chrome tool (page text,
    screenshots, tab list, console): the result enters the chat. Joined at start: each tool asks
    first; after `@browser`: no asking for the rest of that chat. `@browser` itself sends the tab's
    address + title + a one-time instructions block, no page text. Workday filling (`job-apply`)
    is this route.
  - VS Code's own chat (Copilot) is the one that can read window tabs: `workbench.browser.enableChatTools`
    (default on) gives its agent `read_page`, `list_browser_pages` + page actions ("open and interact
    with pages") => page text to the GitHub account when it uses them; off => VS Code's open tool
    tells the agent it can't see the page. Only tabs shared w/ the agent (bundle read 1.140): a page
    it opens itself (`open_browser_page`: "Open Browser Page? ... The agent will be able to read and
    interact with its contents", auto-approvable; new tab, `session: {scope: "agent"}`) or a tab the
    user opened (Today links, `jobs.py open`) once they pick it in the chat's "Share Browser Tab"
    question + allow VS Code's "Share with Agent?" ("read and modify browser content and saved data,
    including cookies"; Allow / Deny / Don't ask again). Tools then: `read_page` (snapshot),
    `screenshot_page`, click / type / hover / drag, `navigate_page`. Privacy table names Claude in
    Chrome page text (plan-29g.12) + Copilot's window pages (plan-29g.13).

How `jobs.py open` gets there:
- The extension puts its window's id in `JOBS_WINDOW` for the programs that its window starts. `jobs.py open "<link>"`
  from such a chat writes one request `.data/open-link/<32 hex>-<window id>.json` (`{url, t}`, written as `.tmp`, renamed
  in). That window alone claims it by rename (`.taken`) and opens a tab. `jobs.py` takes it back after 2 s and
  opens the system browser, so whoever moves it first opens it, never twice. Requests over 10 s old are deleted unseen
  on both sides. It prints where the link opened. No window id: the system browser.
- A `.md` file with no window id: VS Code comes to the front, and the window in front takes the request `<32 hex>-0.json`,
  another window after its turn (`jobs.show_pages`, `extension.takeFrontRequest`; `.md` files only). No window with the
  extension takes it in 6 s (42 s where VS Code starts first): `code <file>`, which shows its source text.
- Not a file here and not http(s): refused, so a `vscode://` or script link from a posting's text never runs.
- `jobs.py open <file> <link>` (job-apply's handover): the files' tabs must be up before the link opens, or the file
  lands on top of the page (#w, #x). The window shows them itself: request `{do: "show-files", files, t}` (absolute
  paths, 8 at most), each opened in order, answered in `<id>.done` once the last is up; only then the link goes. Not claimed
  or not answered in time, or a file that a tab cannot show: the computer's own app.
- Workday stays in Chrome (Claude in Chrome); the other fillers keep Job Finder's own Chrome profile.

## Copilot's chat - what a dropped file becomes

Read 2026-10-06 in the VS Code docs + source (microsoft/vscode `a4a3dff`, main - stable can lag a
week; VS Code 1.140). Not measured on screen.

- **Harness.** VS Code chat runs a session on one of several harnesses: Local (built-in), Copilot
  (Agent Host, the Copilot CLI runtime), Claude, Codex. The two read different instruction files (Local:
  `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md`; Copilot: `copilot-instructions.md` or
  `AGENTS.md`). Job Finder writes no setting into the user's VS Code, so the harness is the user's own. The words
  of a task name `AGENTS.md` by its full path, so they do not hang on a harness.
- **Pause.** The agent asks "Continue?" once a turn reaches `chat.agent.maxRequests`: docs say 25,
  the source 50 or a per-plan experiment value. A long task can stop there one time or more.
- **A file dragged into the chat (Local).** Every route - Finder / Explorer, VS Code's Explorer, Add
  Context - attaches a file reference. A text file arrives as its text; a PDF arrives whole as a
  document, to Claude and GPT-5+ models only (others drop it: "does not support PDF documents"),
  without its path; a Word file or any other binary arrives as a hex dump of its first ~128 bytes
  - no text, no path. Under the Copilot harness an attachment arrives as its absolute path. Hence
  `AGENTS.md` #User: drag it onto My Resume, not into the chat.
- **Autopilot** (a mode the user can pick) answers the ask-questions tool itself - it would invent a
  "Did you send it?" answer. Job Finder never turns it on.

## Measured

VS Code 1.140.0 on a Mac from 2026-10-03, 1.151.1 on Windows from 2026-12-21, scratch `--user-data-dir` and
`--extensions-dir`. Raw outputs and scripts: [app-window/](app-window/). A row that names Job Finder's window or
profile measured the app from before the side bar; what it says about VS Code or an AI's extension holds.
Scratch dir path must stay short: VS Code's IPC socket `<data>/1.14-main.sock` over 103 chars means that the window
never opens, and `code` still exits 0. Use `mktemp -d /tmp/jfv.XXXX`.

| # | What | Method | Result |
|---|---|---|---|
| 4 | Reinstall vsix | same id: changed content same version; `--force`; bumped version; older version | Same version, new content: replaced w/o `--force` (file content changed), exit 0. `--force`: same. 0.0.2: installs, old folder marked in `.obsolete` (VS Code deletes it later). Back to 0.0.1: refused "A newer version ... Use '--force'" - exit 0 anyway => read output or always bump version. |
| 5 | Settings Sync | bundle read (no sign-in in scratch) | Extensions sync per profile sends every installed extension w/ `pinned` + version; another machine installs that id from the Marketplace. Ours is a Marketplace id, so that is the listing itself. |
| 9 | Version pin + gallery install over a local vsix (Windows) | VS Code 1.151.1 win32-x64, Windows 11 10.0.26300, 2026-12-21, scratch dir `C:/jfv`, profile `CEZ Job Finder`, CLI only. Public extensions `redhat.vscode-yaml`, `tomoki1207.pdf`. Script [measure/6-gallery-pin.sh](app-window/measure/6-gallery-pin.sh), output [probes/6-gallery-pin.txt](app-window/probes/6-gallery-pin.txt) | (1) `--install-extension redhat.vscode-yaml@1.14.0` installs 1.14.0 with `pinned: true`, `source: gallery` (2.8 s). Later `--install-extension redhat.vscode-yaml` w/o `--force` changes nothing: "already installed. Use '--force' to update", exit 0. (2) Local vsix w/ id `tomoki1207.pdf` 0.0.1: `pinned: true`, `source: vsix`, no uuid. After `isMachineScoped: true` set by hand, `--install-extension tomoki1207.pdf --force` updates it to 1.2.2 from the Marketplace (1.8 s): entry holds `version: 1.2.2`, `pinned: true` (kept from the vsix), `source: gallery`, `isMachineScoped: true` (kept), plus uuid and `isApplicationScoped`. Old folder `tomoki1207.pdf-0.0.1` stays in the extensions dir. => the pin does not stop a `--force` install of the newest; a Marketplace build over our vsix keeps the machine scope. (3) `--install-extension <id> --force`, newest already installed: 0.7 s each (3 runs); w/o `--force` 0.5 s (2 runs). |
| 10 | What runs after an install into an open window (Windows) | VS Code 1.151.1 win32-x64, Windows 11 10.0.26300, 2026-12-21. Fresh scratch dir `C:/jfb1`, `workbench.startupEditor: none`, window on a plain folder, then `code --install-extension <vsix>` while it runs. Two vsix from `vscode_ext.build(out, package=...)`, version 0.99.1: `startup` = `onStartupFinished` only; `walkthrough` = no activation events + `contributes.walkthroughs`. Read `exthost.log`, then closed the window and read its saved editor state. Script [measure/7-install-into-open-window.sh](app-window/measure/7-install-into-open-window.sh), output [probes/7-startup.txt](app-window/probes/7-startup.txt), [probes/7-walkthrough.txt](app-window/probes/7-walkthrough.txt) | `startup`: the install call ends in 0.7 s and the log holds `ExtensionService#_doActivateExtension cez-job-finder.window, startup: false, activationEvent: 'onStartupFinished'` => the event fires in the open window, no reload. `walkthrough`: no activation line for the extension (no event, so it does not run); no walkthrough tab and no tab at all in the saved editor state. Not measured: a click on Install in the Extensions view (no desktop in the run that added the setup command); a Marketplace install by the CLI (only a local vsix was installed here). |
| d | Claude open/fill commands | command list ([c1](app-window/probes/c1-defaults.json)) + bundle read ([5-d-e-bundle-reads.txt](app-window/measure/5-d-e-bundle-reads.txt)) | Present: `claude-vscode.editor.open(sessionId?, prompt?, viewColumn?, _, fullEditor?, {programmatic})`, `sidebar.open()`, `primaryEditor.open(sessionId?, prompt?)`, `focus()` (no args; adds the active editor's selection as an @-mention), `newConversation`, `window.open`. Fill: prompt w/o sessionId => webview `fresh_with_prompt` => `createSession` = new chat replacing the one shown - breaks "never open extra chats". W/ the current sessionId already open in sidebar: "Session is already open. Your prompt was not applied" - no fill either. Session id = Claude Code session UUID; no command reads the current one. => no fill-without-new-session path in 2.1.288. |
| e | ChatGPT view + fill | `openai.chatgpt` from Marketplace into scratch profile; window probe + package.json + bundle | View "Codex" in the secondary sidebar (`codexSecondaryViewContainer`; activity bar only on VS Code w/o one). Pulls in `openai.codex-audio`. Commands ([e](app-window/probes/e-chatgpt.json)): `openSidebar`, `newChat`, `addToThread` (no args: selection), `addFileToThread(uri)`, ... - none takes text => no fill. |
| f | Copilot chat open w/ text | command list | `workbench.action.chat.open` present in 1.140 ([c1](app-window/probes/c1-defaults.json)). Fill w/ `{query, isPartialQuery: true}`: owner: pending - needs a Copilot sign-in. |
| j | Claude button: fresh sidebar chat (`today.sayMode` "new") | demo folder (ai = claude), scratch CEZ profile w/ Claude 2.1.289 (Marketplace latest, inside the gated range), trust off, `code <folder> --profile`, 12 s settle; probe runs the button's own path (`sayWords`, `JOBS_VSCODE_PROBE_SAY`), reads tabs 4 s later | Mode `new`, status "New chat ready - press Enter"; tabs before + after the same: one group, only tab Today.md (custom dashboard), still active => no Claude editor tab ([j](app-window/probes/j-claude-new-chat.json)). Bundle: `honor-preferred-location` + preferredLocation sidebar + no panel for the session => `target: sidebar` => `activateInSidebar(undefined, words)` => webview `fresh_with_prompt` (#d). Not sent: no transcript w/ the words under the folder's `~/.claude/projects/` key besides the probing session's own. Words visible in the sidebar box: owner: pending (scratch Claude not signed in; webview not readable from a probe). |
| r | Links open as a tab in a scratch window (plan-29g.4) | scratch `mktemp -d /tmp/jfv.XXXX`, folder = program copy + demo (`app/tests/demo.py`), ai = claude, extension 0.22.0 w/ probe hold (`JOBS_VSCODE_PROBE_HOLD`: driver drops requests, extension runs a Today click's own path `doAction` + reads tabs). Local test site on 127.0.0.1 logs every request (path, cookie, user agent); each page titled "JF probe <uniq> <name>" => its tab told by label. Cold `jobs.py launch` (trust step + `--disable-workspace-trust`); window quit + `jobs.open_for_user` w/ `webbrowser.open` stubbed; `code <folder>` alone (Dock); same after the folder's trust entry removed. Other-program leg: scratch applet owning `cezprobe-r://` calls the site back = stand-in for `vscode://` (an escape there lands in the owner's own VS Code); ad-hoc signed under the checkout's ignored `.data/` (LaunchServices won't bind a scheme to an app under `/tmp`: kLSApplicationNotFoundErr), control `open cezprobe-r://control` reached it ([5-r-links.py](app-window/measure/5-r-links.py)). VS Code 1.140.0 (Electron 43.7.3, Chromium 150), Claude Code 2.1.289, macOS 26.4.1 x86_64, 2026-10-04 | Today click (company link: http as stored; posting links are https only) => tab labelled w/ the page title. `jobs.py open` => "opened in the Job Finder window" (0.7 s) + tab. Two `jobs.py open` at once: both "window", 2 tabs; one Today action w/ 2 links: 2 tabs. Each tab up within 0.9 s (poll 0.5 s). Tab `type` unknown: `tab.input` undefined => the tab API tells a browser tab by its label only, never its URL. Hostile page: `file://` img + fetch of files in the folder both miss; `file://` iframe, `window.open`, navigation never ran (0 beacons), page stayed - even under `--disable-workspace-trust` (bundle: every file trusted then => Chromium's own http -> file block is what holds). `cezprobe-r://` by iframe, `window.open`, link click, navigation: 0 reached the applet (`window.open` left an empty tab labelled "scheme-open"). Popups w/o a click: `window.open` + a scripted `target=_blank` click both opened as more tabs INSIDE the window (Code user agent), 0 in the system browser => bundle: new tabs always allowed, only a separate window needs a click within 1 s. Window closed: "opened in your browser", stub got the link, 0 site requests, no request file left. Dock (launcher's trust entry): trusted, 1-year cookie from `/signin` sent back. Trust entry removed: untrusted, cookie NOT sent (ephemeral). Browser storage: `<data>/User/workspaceStorage/<id>/browserStorage`. Screenshot of a posting-like page in the tab: `.data/probe-shots/r-posting-in-window.png` (window only, ignored; owner check plan-29g.5). Claude panel's "Browser connected" = Claude in Chrome on the owner's own Chrome, not this tab (#Links inside the window, plan-29g.11). Numbers: [r](app-window/probes/r-links.json). |
| s | Where a window tab's sign-ins live + how to remove them (plan-29g.10) | as #r (scratch, program copy + demo, ai = claude, extension 0.22.0 probe hold, local site logging the Cookie header). Cold `jobs.py launch` (profile CEZ Job Finder), `jobs.py open /signin` (1-year cookie) -> `/whoami`; every `browserStorage` dir under the scratch data + its `workspace.json`; command palette filtered to "Clear Storage" (screenshot, window only); `workbench.action.browser.clearWorkspaceStorage` w/ the sign-in tab still open -> `/whoami`; quit, `jobs.py launch` again -> `/whoami` ([5-s-clear.py](app-window/measure/5-s-clear.py)). VS Code 1.140.0, macOS 26.4.1 x86_64, 2026-10-05 | One dir: `<data>/User/workspaceStorage/<id>/browserStorage` - not under `User/profiles/` even w/ the profile; its `workspace.json` = `{"folder": "file:///<the folder>"}` => outside the folder, deleting the folder leaves it. Palette in the Job Finder window lists Browser: Clear Storage (Global) + (Workspace) (`.data/probe-shots/s-palette.png`, ignored). Before: cookie sent. Clear (Workspace): 0 errors, next `/whoami` sent no cookie; after a restart still none. Dir + 51 files (2 MB: cache, prefs) stay after it - `clearData` empties cookies + site storage, not the dir. Numbers: [s](app-window/probes/s-clear.json). |
| v | Start the chat by itself (no paste, no Enter) - owner 2026-10-08 | bundle read: Claude 2.1.292 extension.js + webview/index.js, VS Code 1.140 workbench.desktop.main.js; web: code.claude.com vs-code + deep-links + cli-reference, anthropics/claude-code #42000 (2026-04-01, open, no reply), learn.chatgpt.com commands, openai/codex session_flow.rs, microsoft/vscode chatActions.ts | Copilot: `workbench.action.chat.open` w/o `isPartialQuery` (or a plain string) = setInput + acceptInput = SENT, but waits for its default agent (60 s, then throws) => welcome uses fill (`isPartialQuery: true`) + `workbench.action.chat.submit` (`today.say` mode `send`; send failed => words stay, said as a fill). Claude: every prompt path (`editor.open`, `primaryEditor.open`, `sidebar.open`, `vscode://anthropic.claude-code/open?prompt=`) ends in the webview's `setInputText` - fill only, docs: "pre-filled but not submitted automatically"; our extension can't type into another's webview (`type` = focused code editor only). Only `claude-vscode.terminal.open(prompt, args, location)` (undocumented) or `claude "prompt"` runs at once - in the terminal UI, a new session. ChatGPT: no command takes text, `codex://` links fill only; `codex "prompt"` (terminal) runs at once. Picked: Copilot sends; Claude + ChatGPT keep their chat panel + fill (one familiar chat > a terminal UI for setup + the panel after) + a drawn guide on the page (diagram + arrow toward the chat; never screenshots - their panels change, carry their makers' marks). Re-check #42000 + Claude's changelog for a submit option (plan-dsu.4). Live: Copilot send signed in + signed out, owner: pending. |
| w | A link, then a file, both through `jobs.py open` (owner 2026-11-05: Built In posting "opened but then closed" at a job-apply handover) | as #r (scratch `mktemp -d /tmp/jfv.XXXX`, program copy + demo, ai = claude, extension 0.37.0 probe hold reads tabs w/ `isPreview`); local page titled per step; `jobs.py open <page>` then at once `jobs.py open <file>` (a `.yml`, a resume PDF in a job folder), then the other order, all editors closed between ([5-w-link-then-file.py](app-window/measure/5-w-link-then-file.py)). VS Code 1.145.0, macOS, 2026-11-05 | Link alone: its tab, in front, not a preview tab. Link then file: both tabs kept, the FILE in front - the posting's tab sits unseen behind it (what the user saw as "closed"); same w/ `--outside`: the file's `code` call raises the window over their browser. File then link: the page in front. => `jobs.py open <file> <link>` opens files first, links last, whatever order it's given. Numbers: [w](app-window/probes/w-link-then-file.json). |
| x | The handover as job-apply runs it: ONE call, `jobs.py open <resume pdf> <posting link>` (owner 2026-11-23: "browser windows don't open anymore" - the posting's tab was there, behind the resume) | as #w; first call right after the window starts (PDF viewer not yet running), then all closed + again, then a `.yml` + link ([5-x-file-link-one-call.py](app-window/measure/5-x-file-link-one-call.py)). VS Code 1.147.0, macOS, 2026-11-24 | Extension 0.37.0: the FILE in front 3 of 3 (cold PDF, warm PDF, plain text) - `code <file>` returns before its tab exists, so the link's request reached the window first. #w's "file then link: page in front" held only because its two calls were a `uv run` start apart. 0.38.0 (`show-files` request: the window opens the files itself, answers once the last tab is up, the link goes after that answer): page in front 11 of 12; the miss was a first call while the test suite ran on all cores - the window claimed neither request inside 2 s, so both fell back (file by `code`, link in the browser); the files' request now waits 6 s to be claimed. Numbers: [before](app-window/probes/x-file-link-one-call-before.json), [after](app-window/probes/x-file-link-one-call.json). |
| y | Taking the window extension out of VS Code: `jobs.py remove-extension` (`launch.uninstall_window_extension`) | scratch `JOBS_VSCODE_DIR`-style dirs (`--user-data-dir`, `--extensions-dir`, `--shared-data-dir` under one scratch folder), VS Code 1.151.1, 2026-12-22, a local vsix of `cez-job-finder.window` 0.50.0 installed into both Job Finder's profile and the default profile, CLI only (no window opened). | `code --uninstall-extension <id>` w/o `--profile` removes it from the default profile only; `--profile "CEZ Job Finder"` from that profile only; `--list-extensions` (same flag) shows the change at once. Both calls are needed, each 0.3 s, exit 0 and "successfully uninstalled". A call on an absent extension: exit 1, "is not installed" (also w/ `--profile`); an unknown profile name: exit 1, "Profile ... not found." The extension's folder stays in `--extensions-dir` after both calls (VS Code deletes it later). An uninstall while a window runs on the same data dir works (row z). Not measured: what Settings Sync does on another computer. |
| z | Release rehearsal: setup from the extension, a second cold start, a start with no network (`install.setUp`, `start-windows.bat`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22, vsix 0.50.0 built from HEAD and installed by CLI into a scratch VS Code. `measure/8-setup-rehearsal.js` runs `setUp` of the INSTALLED extension copy with real child processes: `JOBS_DIR` = scratch folder, `JOBS_VSCODE_DIR` = scratch dirs, scratch home, `PYTHONUTF8` unset. No listing exists yet, so `measure/8-code.cmd` + `8-code-shim.js` stand in for it: an install of `cez-job-finder.window` by id gets the local vsix, every other call goes to the real `code`. `measure/8-cold-start.js` runs the start script and waits for `.data/window-ready`; its `offline` mode sets a dead proxy (`HTTPS_PROXY=http://127.0.0.1:9`, `UV_OFFLINE=1`) and the shim passes the id to the real `code`. `measure/8-setup-command.js` runs inside the extension host of a scratch VS Code (`--extensionTestsPath`, no shim): it starts the real command `cezJobFinder.setup` and accepts the first pick-list item. | Setup, warm uv cache: 23.4 s, every step exit 0 (program copy 0.3 s, environment 1.9 s, `window-setup` 13.6 s, Desktop icon 0.8 s, start script 6.7 s). Setup, empty uv cache (`UV_CACHE_DIR` in scratch, 239 MB fetched): 28.6 s (environment 5.2 s, `window-setup` 15.0 s, start script 7.2 s). After setup: `.data/window-ready` + `window-running.json` (0.50.0) written by the window, Job Finder's profile holds the window extension 0.50.0 + the Claude extension, `.data/program-digest` equals the carried digest, the icon is on the scratch Desktop. Second cold start: script 5.0 s, window ready 4.9 s, "Up to date.". Dead proxy: `code --install-extension` fails in 0.5 s (`connect ECONNREFUSED`), start script 3.8 s, "Could not check for updates; continuing.", window ready 3.8 s. The owner's schedule, `jobfinder:` key and Desktop icon stayed on their install. The real command in a real window: registered by activation, pick list accepted at 4.1 s, setup ended at 26.7 s with `.data/ai` = claude; `appRoot` was `...\Microsoft VS Code\<commit>\resources\app` and `install.codeBinDir` found `bin\code.cmd` above it (a path with a space, started through `install.spawnPlan`); with no listing `window-setup` failed and the fallback installed the Claude extension; VS Code was open, so `.data/profile-pending` was written and the window came up in the default profile with the welcome page (`window-ready`). A second run of the command on that folder asked "CEZ Job Finder is already set up in this folder: <path> Open it from there?" (the test host refuses a modal, so no answer was given). Setup with no uv (`8-setup-rehearsal.js` with the uv folder off the child PATH and `USERPROFILE` = the scratch home): 33.7 s; the pinned uv 0.14.0 was downloaded, its sha256 matched, `System32\tar.exe` extracted it in 0.1 s, `uv.exe`, `uvx.exe`, `uvw.exe` went to the scratch `.local\bin`, and the environment (7.2 s), `window-setup`, the icon and the start script ran with that uv; the window wrote `window-ready`. First window after setup from an OPEN VS Code (scratch VS Code started with `JOBS_VSCODE_PROBE`, then the same setup): the launcher opened the folder in the running VS Code, default profile, `.data/profile-pending` written; the probe reported `trusted: true`, the Claude extension + the window extension active, and `START HERE.md` open in the `cezJobFinder.start` editor. Setup on a folder that held `.data/` plus the user's own `README.md` and `app/own.txt` (same names as program entries): 11.2 s; both files were in `.data/replaced-<time>/` byte for byte, `.data/cache.bin` stayed, nothing was deleted, and the result line named the folder. `remove-extension` on a scratch VS Code: "removed", then "nothing to remove" on the second run; one uninstall call takes the name out of that profile's `extensions.json`, which is what the command reads. Setup with no uv from an OPEN VS Code (the two cases above in one run, probe field `uv`): 35.6 s; in the first Job Finder window `trusted: true`, `uv.found` = the scratch `.local\bin\uv.exe`, `uv.folderOnHostPath: true`, and the look switch ran its program call in 0.4 s. `remove-extension` with the Job Finder window open: "removed" in 1.0 s, both lists lost the name. The real command again at commit 3c7129b with no uv (`8-setup-command.js`, uv folder off the PATH, scratch home): 30.8 s; uv was downloaded, and with no listing the fallback installed the Claude extension through `code.cmd` by its full path. `remove-extension` (each named profile + the default one) on a scratch VS Code with no named profile and on one with Job Finder's profile: "removed", then "nothing to remove". Not measured: a person's click on the setup notice and on the modal folder question; a computer with no signed Python (this one has one); a network that hangs (the 60 s cap of `launch.INSTALL_BY_ID_TIMEOUT` ends that call); a Mac. |
| aa | Extension id `cez.job-finder` (publisher `cez`) beside the retired id `cez-job-finder.window` of an install made before the listing (`launch.retired_extension_holders`, `start.RETIRED_EXTENSION_ID`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22, scratch dirs only. Old extension = the 0.42.0 build of `origin/main`; new = 0.50.0. [9-two-ids-one-window.sh](app-window/measure/9-two-ids-one-window.sh): the new id installed into a window that runs the old one, on a build made before the two rules below. [9-old-install-moves.sh](app-window/measure/9-old-install-moves.sh): Job Finder's profile lists the old id only, then the start script runs with the new program, window closed or open (`8-code.cmd` stands in for the listing). | Both ids in one window, no rule: `Activating extension cez.job-finder failed`, and the renderer log holds "Command `cezJobFinder.jobs.run` already registered by ... (cez-job-finder.window)" and "A view with id `cezJobFinder.jobs` is already registered". Close + open with the old id uninstalled: the new one starts alone. => These rules. The program takes the old id out of a profile list only when that list also names the new id and the new id's folder has a readable `package.json` (`ensure_extensions`, after its install call), so a failed install never leaves a window without an extension. It makes the call for a list only when no window is open on it: Job Finder's own list once Job Finder's window is closed, any other list once VS Code is not running; one try for each start (`remove_retired_extension`, time limit `RETIRED_REMOVAL_TIMEOUT` for each list). The new extension registers nothing in a window that holds the old one, and the Command Palette hides its setup entry there. Window closed: start script 29.5 s, exit 0; the profile list names the new id only; `exthost.log` holds one `_doActivateExtension cez.job-finder` and no error. Window open on the old extension, on a build that made the uninstall call there: start script 22.3 s, exit 0 (the update itself waits: "a program file is open"); the new id starts in the open window (`startup: false`) with no failed activation; the renderer log holds the two "already registered" lines, log only; after the uninstall VS Code restarts the extension host (scratch; row ab: not in the owner's window) and the new extension starts alone; the next start takes 7.5 s. => The call waits until Job Finder's window is closed. A window on the default list keeps its extension host through an uninstall from Job Finder's list ([9-other-list-window.sh](app-window/measure/9-other-list-window.sh), 2026-12-23: one `Started local extension host` line, before and after). Window closed and no network (dead proxy): start script 6.4 s, exit 0, no uninstall call; the list keeps the old id alone and the old extension starts. A list that names the old id without the new one keeps it (a default list beside Job Finder's profile). A computer with no old install: cold start 22.4 s. The real setup command with no uv on the new build: 30.0 s. `remove-extension` with both ids in one list: "removed", then "nothing to remove". The old extension's folder stays in the extensions dir after its uninstall. Cost: VS Code keeps an extension's stored values by id, so the setup notice (`SETUP_ASKED`) and the one-time open of the Jobs panel (`JOBS_SHOWN`) can occur once more. Not measured: what a person sees in the open window during the change, a Mac, Settings Sync. Rows before this one name the id of their date. |
| ab | The real listing `cez.job-finder` on the Visual Studio Marketplace: the first upload, install by id, the move of an old install, the publish workflow | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22. Two uploads on the publisher page (0.50.0, 0.51.0), then the merge to `main` (workflow `publish-extension.yml`, 0.51.1). Install calls: `code --install-extension cez.job-finder --force`, fresh scratch dirs for each call. Gallery state: `extensionquery` with the query flags value 403, which lists each version with its own gallery flags. Scratch old install: [9-old-install-moves.sh](app-window/measure/9-old-install-moves.sh), case closed, with an empty folder as argument 5, so the real `code` ran and the listing answered; its folder holds the new program from the start. Then the owner's own install, which held the 0.42.0 program. | A vsix manifest with no `<GalleryFlags>Public</GalleryFlags>` passed the verification and was listed as Private: the listing page gave 404 and the gallery query gave no extension (0.50.0; fixed in `vscode_ext.GALLERY_FLAGS`). Verification, from upload to the gallery flag `validated`: 11.7 minutes (0.50.0), 11.2 (0.51.0), 11.1 (0.51.1). At the upload of 0.51.0, which has the flag, the publisher page said Public, the listing page gave 200 and the gallery query listed the extension with 0.51.0 not yet validated. The install by id said "Extension 'cez.job-finder' not found" until 0.51.0 was validated; after that it took 4 s. For 0.51.1, in the 5 minutes sampled of its verification, the gallery query listed 0.51.0 and 0.50.0 only, and each of 15 installs got 0.51.0. `https://www.vscode-unpkg.net/_gallery/cez/job-finder/latest` (VS Code's `extensionUrlTemplate`, asked first for the newest version) gave 404 during all of this, and the installs worked. Merge to `main`: the jobs `build` and `publish` passed, run time 69 s, "Published cez.job-finder v0.51.1" through trusted publishing. Scratch old install, window closed, two runs of the same case: start 22.4 s and 23.1 s, the profile list names `cez.job-finder` only, `.data/program-digest` equals the digest that the extension carries. Owner's own install (window open, chat idle): the first start skipped the update, because two program files differed from the hashes in `.data/program-files.json` (`.data/update-skipped` named them; they were copies of later upstream versions). After those two files were restored to the recorded versions, a real old install needed two starts. Start 1 (17.1 s): the 0.42.0 updater downloaded `main.zip` and put in the program of `main`; its launch step installed `cez.job-finder` 0.51.1 and removed the old id; no `.data/program-digest` yet. Start 2 (14.2 s): the new updater swapped in the program of 0.51.1 and wrote the digest. An old install reaches the listing only through that `main.zip` download. VS Code did not restart the extension host of the open window there (row aa: it did in scratch; cause not measured), so that window ran the old extension until it closed. Not measured: the first start of the new extension in the owner's profile, a Mac, Windows 10, how soon VS Code's own update check moves an installed copy to a new version. |
| ac | A damaged program copy in the installed extension; the time of setup's program step; the time from a window's start to the extension's activation | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24, `measure/10-damaged-copy.sh`: scratch VS Code dirs and scratch `USERPROFILE`, the real listing `cez.job-finder` 0.51.3 installed by id into Job Finder's profile, the program from `git archive HEAD` of the branch. `install.layProgram` of the installed copy into an empty folder, run in `node`. Then `jobs.py doctor` on the whole copy, `program-digest.json` overwritten, `update.py`, `jobs.py doctor`, `jobs.py remove-extension`, `update.py` again. Then the listing installed into the default list and a window opened on an empty folder. | Program step: 0.89 s, 0.88 s, 0.87 s (the file list is copied file by file; row z measured 0.3 s for the folder copy before the list), synchronous in the extension host. Whole copy of the listing: doctor says `ok Program updates`. Damaged digest: `update.py` prints the `BROKEN` line and swaps nothing; doctor says `PROBLEM Program updates`. After `remove-extension` the folder `cez.job-finder-0.51.3` stays on disk, the next install call takes that same folder, and the `BROKEN` line and the doctor row stay: a removal repairs nothing, a new version (a new folder name) does. Activation: extension host started 1.05 s after the first renderer log line, `_doActivateExtension cez.job-finder ... onStartupFinished` 0.61 s after that, 0.12 s after `Eager extensions activated` => the setup entry is absent from the palette for about 1.7 s of a window's start. |
| ad | The activity bar icon and its view in a window that is not a Job Finder window | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24: scratch `--user-data-dir` and `--extensions-dir`, the vsix built from the branch, a window with no folder. Once with a scratch `USERPROFILE` (no program), once with the real one (a startable program at the default folder). The rules for a hidden container: read in the 1.151.1 workbench bundle, not run. | The icon shows below the Extensions icon after activation. No program: the view says "Set up CEZ Job Finder", and the setup notice shows too. Startable program: the view says "Open CEZ Job Finder"; one click ran the start script with no question, and the Job Finder window came to the front on the listing's newest version. Bundle: an extension's container hides when no view of it passes its `when`; `onView` is implicit. Not measured: a Job Finder window, a remote window, Restricted Mode, the activity bar at the top, a Mac. |
| ae | The side view: Today in the side bar of a window that is not a Job Finder window | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24: scratch `--user-data-dir` and `--extensions-dir`, the vsix built from the branch, the real home (a program and search settings at the default folder), a window on an empty folder. The page's wrap at 300 px: headless Chrome 2026-12-24, the page in a 300 px frame. | One click on the icon shows "CEZ Job Finder: Today" with the list on the side bar's own background, in Literata, with no second "Today" title, its job rows wrapped to the side bar with their Apply button and "..." menu; the title bar holds the Open button; no tab opened. Not measured: a theme other than Dark Modern, a side bar narrower than 300 px, a Mac. |
| af | A side view's task in the chat of its own window (`sayFromSide`, `chat.js`, `app/chat_gate.py`) | Windows 11 (10.0.26300), VS Code 1.151.1, Claude 2.1.358, 2026-12-28: scratch `--user-data-dir`, `--extensions-dir` and `--shared-data-dir`, the vsix built from the branch, `JOBS_VSCODE_DIR` = the scratch folder, the real `~/.claude`, `JOBS_DIR` = a scratch folder with sample jobs, whose program was an older one and whose path has a space; the window on another folder with its own `CLAUDE.md`. Clicks on the screen: the icon, Apply on a job, Send. Then `jobs.py open <resume> <page>` with the `JOBS_WINDOW` that the chat's process held. Prompts of a chat: Claude in print mode and a chat with three requests, 2026-12-28. | Apply: "/job-finder apply to job 4" in the box of a new Claude chat in the right side bar, the skill name marked as known, nothing sent, no tab opened, no file written in the window's folder or its settings. Before it, `jobs.py update` with the named folder brought a program that knows it up to date, 2 s to the words, no Marketplace call. A program from before that (0.51.10) did its full update instead (Marketplace, about 20 s) and got a program with no `app/chat_gate.py` => the words with the rules file's path, no skill. Sent: Claude read `AGENTS.md` and the skill files by full path and ran `uv run --directory "<root>" app/jobs.py ...`. `JOBS_WINDOW` = the extension host's process number in Claude's process. `jobs.py open`: both as tabs of that window in 0.8 s, the page in front. Two viewers for a PDF (VS Code's own `pdf-preview` and an extension): `vscode.open` shows the notice "There are multiple default editors", which also covers the page tab => the viewer is named, and no notice shows. A missing hook file: Python ends with code 2, which Claude reads as "blocked" => the hook runs its file only when it is there. A chat with three requests: with the skill's `allowed-tools` alone 0, 2 and 2 permission questions; with its hook 0, 0 and 0 => the hook. Not measured: ChatGPT's approvals and Copilot's in such a window, a Mac, Windows without Git Bash. |
| ag | Setup and its form in the side view (`runSetupCommand`, `showSide`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-28: a scratch VS Code (`JOBS_VSCODE_DIR`) with only the vsix built from the branch, `JOBS_DIR` = a folder that did not exist, uv on PATH, the window on another folder. Clicks on the screen: the icon, "Set up CEZ Job Finder", Claude, the form's button; then the demo search settings copied in. | One window all the time, no tab, nothing written in its folder. VS Code asks one question of its own, "Do you trust the publisher Anthropic?", the first time a profile gets that publisher's extension. After it: the program, the private folders and `.data/ai` in the new folder, the chat in the right side bar, the form in the side view. The button: `setup-form.json` saved, "/job-finder Set me up ..." in a new chat, nothing sent. Search settings and the first list written => the view shows Today. An extension test in the same VS Code: `getExtension` finds a new extension 3 ms before the install command ends, and the command rejects where the publisher question is not answered with a yes. A setup that stopped leaves `.data/setup-running`, and the icon offers setup again. Not measured: a refused question on the screen, a Mac, a computer with no uv, ChatGPT and Copilot. |
| ah | The lists under Today (`views.js`, `trees.js`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-28: a scratch VS Code (`JOBS_VSCODE_DIR`) with the vsix built from the branch, `JOBS_DIR` = a scratch folder with sample jobs that status clicks moved to each stage, the window on another folder. Clicks, keys and drags sent through VS Code's debug port. | One click on the icon: Today, and the lists folded under it; no tab, no message. A resume and a posting open as tabs. "I have an interview": the message at once, the folder moved in 1.7 s, the list right in 2.2 s; Undo brought it back. The watch on My Jobs holds no folder: with the list open, each folder could be renamed. An open tab of a file holds the stage folder (VS Code's own watch), and the job's folder still moves. Apply: the words in Copilot's chat box, not sent. A PDF dropped on My Resume: `asFile().uri` gives its path, the file is copied and "import my resume" is in the chat box; a text file gets a plain line; a drop on the empty list does nothing. A job named `$(trash) [click](command:x) <b>x</b>` shows as that text in the list and in the pick. A side bar 172 px wide: the icons cover most of the name of the row under the pointer, so a row has three and its tooltip gives the full name. A newer copy with the lists open: they are back in 0.5 s, their groups folded, tabs unchanged. Not measured: a drag from the real file manager (the drag came from the debug port), ChatGPT and Claude, a Mac. |
| ai | A `.md` file as a page, file rows in the chat, the schema of the resume details (`extension.editorFor`, `jobs.show_pages`, `trees.itemOf`, `contributes.yamlValidation`) | Windows 11 (10.0.26300), VS Code 1.151.1, YAML extension (`redhat.vscode-yaml`) 2.0.0, 2026-12-28: the scratch VS Code of #ah, the window on another folder, input through the debug port. | `jobs.py open "<posting>.md"` with no `JOBS_WINDOW`, the Explorer in front in the window: the page, formatted, in 1.5 to 2.2 s, the side bar unchanged. A file row dragged to Copilot's chat: attached by its name (resume, resume details). With no `resourceUri` the chat offered "Attach Folder" and attached nothing. The same row dropped on the Explorer of the user's own folder: no file moved or copied. A line `not_a_fact: 1` in `My Resume/Resume details.yml`: underlined, and the status bar names the schema "Resume details"; a file of that name in the user's own folder: "No JSON Schema". The extension compares the encoded path, so a pattern with a space alone matched nothing; its source on GitHub compares the plain path, so the manifest gives both. Not measured: a drag to Claude's or ChatGPT's chat, two windows that both take a request, a VS Code that starts for the request, a Mac. |
| aj | Each row, command and drag of the lists, by clicks on the screen | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-29: a scratch VS Code (own `--user-data-dir`, `--extensions-dir`, `--shared-data-dir`, `USERPROFILE`, `CLAUDE_CONFIG_DIR`), the vsix built from the branch, `JOBS_DIR` = a scratch folder with invented jobs in each stage, AI = Copilot, signed out. Playwright `connectOverCDP` on `--remote-debugging-port`. Its `page.screenshot` closes an open context menu: capture with CDP `Page.captureScreenshot`. | Each list opens and closes. Job row: resume and posting open as tabs; "Show the folder" opens the file manager on that folder; each status in "Where it stands" moves the job and the message's Undo moves it back (from the click on the item: message 0.1 s, list 2.5 s). While the message covers an open job page, VS Code pauses that page ("Paused due to Notification"); the page works again when the message goes, about 10 s after the click; the "..." list matches the job's stage; Apply, follow-up and practice put their words in Copilot's chat box, not sent. `.md` opens as a page, `.yml` as text, `.pdf` in VS Code's viewer. A `.docx` goes to the computer's default app: the call ended with no error, and what that app showed was not seen. "Show the file in its folder" marks the file, "Copy the file location" puts its full path on the clipboard. + with `files.simpleDialog.enable`: the file is copied to `Original resume.pdf`, "import my resume" is in the chat box, and both old and new "The resume you gave" show (no import was run to its end). Drag: the chat input attaches the file. The editor area opened nothing with no `handleDrag`, while an Explorer row opened (1.151.1 workbench bundle: for a tree row the drop reads only the transfer of `handleDrag`); with it the editor area and the tab bar open the file (a `.md` file as source text; a Word row opens nothing), the chat still attaches it, and a drop on the Explorer of the user's own folder copies nothing. A `My Settings/About me.yml` line typed by hand stopped "What Job Finder knows about you" (`about.load` reads it as a note). Not measured: the native file dialog, a status change from the "..." list, a drag to Claude's or ChatGPT's chat (no sign-in), a Mac. |
| ak | Install on new computers: the install scripts from start to end, setup from the Marketplace listing and from a vsix of the branch | GitHub runners, 2026-12-29: Windows Server 2025 (10.0.26100, x64) and macOS 26.7.3 (arm64), VS Code 1.151.1, uv 0.14.0, `cez.job-finder` 0.51.15. Workflow `.github/workflows/clean-install.yml` with `.github/clean-install/`. No runner had uv or VS Code. On Windows it takes the registered Pythons and Python's PATH entries away and sets the execution policy to Restricted; on a Mac uv takes no Python of the runner. Script leg: the branch's `install-windows.ps1` / `install-mac.sh` by its raw URL with `JOBS_AI=claude` and `JOBS_NO_LAUNCH=1` (the program they download is `main`), then the start script as its own step (a start that fails waits for a click), then `jobs.py launch`. Extension leg: `code --install-extension`, `8-setup-command.js` in the real window (Copilot), `8-setup-rehearsal.js` (Claude, the chat by the `code` command). Run [52687325174](https://github.com/cezkid/jobs/actions/runs/52687325174). Run [52680977680](https://github.com/cezkid/jobs/actions/runs/52680977680) ran both lines from the site (`irm https://jobs.enrriquez.com/win \| iex`, `curl -fsSL https://jobs.enrriquez.com/mac \| bash`) | Both systems: each install script ended, no program file was missing, Claude's chat and the extension were in VS Code, the Desktop icon was there, a window took the start. `jobs.py doctor` on a new install: only Search settings and Resume details are PROBLEM. `.venv` used python.org's Python 3.13 on Windows (the script installs it) and uv's own 3.15 on the Mac. Setup command: Windows 93 s (listing) and 82 s (branch), Mac 32 s and 14 s. A new VS Code covers its window with "Welcome to VS Code", a sign-in for GitHub Copilot, over the side bar (screenshots of both systems) => the scripts' last lines name the button. Run 52678890339, Windows: an empty folder opened by path is not trusted and the setup command then does nothing; an empty window is trusted. Not measured: a person's clicks (the publisher trust question for Claude's chat, the welcome box's buttons, sign-in), a user who is not an administrator, a Mac with an Intel processor, Windows 10 and 11, a Mac that refuses the Desktop, Smart App Control, a locked execution policy. |

## Rejected

- A VS Code window, profile and settings of Job Finder's own: a second window for each task, and a jump away from
  the user's work (owner 2026-12-28).
- The lists inside the Today page: a page needs its own keys, menus, search and screen reader support, and a tree
  view has VS Code's.
- The lists open from the start: they take the height of Today, which is what the user came for.
- Own Electron / Tauri shell: Claude, ChatGPT + Copilot chats exist only as VS Code extensions on the user's
  subscriptions, and no shell can host them.
- VS Code Agents window (1.132): its extension allowlist excludes `anthropic.claude-code` + `openai.chatgpt`.
- `vscode://anthropic.claude-code/open`: opens the chat as a tab over the page.
- `vscode://` handler for buttons or `jobs.py open`: any web page or posting could call it, not only ours.
- Filling Claude's / ChatGPT's chat box that shows: only via a new chat (#d, #e).
- Job Finder's folder added to the window, or to the AI's extra folders in its settings: a workspace folder shows in the
  Explorer, search and source control of the user's other work, and an AI setting holds for each chat they start.
- A Claude plugin or `permissions.allow` lines in `~/.claude/settings.json`: they hold in each chat of each folder. The
  skill's own hook holds only in a chat that called the skill (#af).
- The skill's `allowed-tools` line: Claude drops it after the first answer (#af).
- Rules for Codex (`~/.codex/rules`): a command that PowerShell wraps does not match them (#af).
- Links in the user's own browser: the owner wants the page inside VS Code (2026-12-27).
- An application form filled in a VS Code tab: Workable's Submit failed 2 of 2 there and went through in Chrome (1 of
  1, the same job, 2026-10-07), SmartRecruiters drew a device check in place of the form (2 of 2), and the tab is held
  through VS Code's debugger, which shows its own bars in the user's window. Forms are filled in Job Finder's Chrome.
- Links in a pane beside the page: it splits the editor area of a window that holds the user's other work.
- Simple Browser (`simpleBrowser.show`) for job links: an iframe, so sites that refuse framing stay blank.
- The list made again when the view shows: a look at a panel would run a program.
- A PDF viewer extension: VS Code 1.151.1 has a viewer of its own, and with two it asks which one for each PDF of the
  user's other work. With no viewer, a resume opens in the computer's own app (`extension.canShow`).
- A resume through `openExternal`: the link VS Code builds from a file path breaks on a `#` in a folder name ("C#
  Developer"), and a file handed to the computer can start a program.
- `*` activation: it runs before VS Code has started. `onStartupFinished` is enough for the icon.
- The Desktop icon through a `vscode://` link: it needs a link handler. Through the `code` command line: it runs no
  command of an extension. So a file asks (`.data/show-side`).
