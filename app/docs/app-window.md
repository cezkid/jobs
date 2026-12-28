# App window

VS Code window the Desktop icon opens (`app/launch.py`, `app/workspace.py`): look, pages, layout.
Measure in a scratch VS Code only (`JOBS_VSCODE_DIR`, [README](README.md)), never
the owner's own.

## Measured

- Look (`app/window/brand.py`, one token set): `workbench.colorCustomizations` per theme
  (`[Light Modern]`, `[Dark Modern]`) + `window.autoDetectColorScheme` => light by default, dark
  follows the computer; user's own theme elsewhere untouched. Yellow background = something a click
  does (buttons), always under ink; owner 2026-10-03: yellow words that
  don't click read as broken buttons. Selected rows, badges, text selection = quiet grey. Contrast
  >= 4.5:1 per pair, tested.
- Pages: `markdown.styles: ["app/window/pages.css"]` - relative path joined to the first workspace
  folder (1.140 bundle read). Content sits in `.markdown-body`; body carries `vscode-light` /
  `vscode-dark` / `vscode-high-contrast`. Fonts via relative `url()` from inside the workspace
  load (preview CSP font-src = webview source); seen live w/ Caladea from `app/resume/fonts`, scratch window,
  2026-10-03; now Literata from `app/vscode/media/fonts` (same mechanism, same folder rule).
- Scratch dir path must stay short: VS Code's IPC socket `<data>/1.14-main.sock` over 103 chars
  => window never opens, launch still exits 0. Use `mktemp -d /tmp/jfv.XXXX`.

### Profile + local extension (phase 2 groundwork)

VS Code 1.140.0 darwin-x64, 2026-10-03, scratch `--user-data-dir` + `--extensions-dir`, CLI only,
no window, Code never running there (no `code.lock`). Raw outputs + scripts:
[app-window/measure/](app-window/measure/).

| # | What | Method | Result |
|---|---|---|---|
| 1 | Cold profile create + 3 installs | Fresh data dir: write `User/globalStorage/storage.json` (`userDataProfiles [{location, name, icon}]` + `profileAssociations.workspaces {"<folder uri>": "<location>"}`) + make `User/profiles/<location>/`; then `--profile "CEZ Job Finder" --install-extension` pdf, yaml, claude-code | All 3 install, exit 0. `--list-extensions --profile` = exactly those 3; default profile list empty. Files once in the shared extensions dir, profile's list in `User/profiles/<location>/extensions.json`. `storage.json` untouched by CLI. Unknown profile: `Profile 'Nope' not found.` exit 1. `location` = path relative to `User/profiles`, id = its basename (bundle). |
| 1w | Windows folder key | `URI.file()` from vscode-uri 3.2.0 (VS Code's URI class) + bundle (`E.parse(key)`, compared w/ `extUri.isEqual`) | `C:\Home\Your Name\jobs` -> `file:///c%3A/Home/Your%20Name/jobs` (drive lower-cased, `:` -> `%3A`, spaces `%20`, non-ASCII UTF-8 escaped). Key is parsed, so `file:///C:/...` matches too. owner: pending - live Windows check (no Windows here). |
| 2 | Timings | wall clock per CLI call | Profile create (file write) 0.2 s. Install not yet in shared dir: pdf 3.5 s, yaml 2.9 s, claude-code 8.9 s. Already in shared dir (2nd profile): claude-code 3.0 s, pdf 2.0 s - still a gallery query each. Already in that profile: 0.6 s, "already installed". One call w/ 4 `--install-extension` (3 gallery + vsix): 3.0 s total - batch them. |
| 3 | Local vsix metadata + auto-update | Python-built vsix (`mkvsix.py`: manifest, `[Content_Types].xml`, `extension/package.json` + `extension.js`), id `cez-job-finder.window`, installed into the profile; bundle `shouldAutoUpdateExtension` | 0.8 s. Profile list only, default untouched. Metadata `source: "vsix"`, `pinned: true`, `isApplicationScoped: false`, `isMachineScoped: false`, no uuid. Pinned => never auto-updated. Same id on the Marketplace shows a manual Update button that swaps in the Marketplace build + unpins. |
| 4 | Reinstall vsix | same id: changed content same version; `--force`; bumped version; older version | Same version, new content: replaced w/o `--force` (file content changed), exit 0. `--force`: same. 0.0.2: installs, old folder marked in `.obsolete` (VS Code deletes it later). Back to 0.0.1: refused "A newer version ... Use '--force'" - exit 0 anyway => read output or always bump version. |
| 5 | Settings Sync | bundle read (no sign-in in scratch) | Extensions sync per profile sends every installed extension w/ `pinned` + version; another machine installs that id from the Marketplace. Ours is a Marketplace id, so that is the listing itself. |
| 6 | Copilot model pick | bundle read (no Copilot sign-in in scratch) | Key `chat.currentLanguageModel.<location>[.<target>]` (location e.g. panel), storage scope PROFILE, target USER; an old APPLICATION-scope value migrates once into the current profile. Lives in `User/globalStorage/state.vscdb` (default) vs `User/profiles/<location>/globalStorage/state.vscdb` => new profile starts on Auto unless copied. |
| 7 | Launcher makes it (`launch.ensure_profile`) | scratch `jobs.py launch`, cold, then again w/ that VS Code running | Cold: profile `cez-job-finder` (name `CEZ Job Finder`, icon briefcase) + folder key -> it; kept after VS Code ran + rewrote the file. `<data>/code.lock` = main pid while running => skip. Folder opened in a running VS Code before the profile => VS Code itself adds the key -> `__default__profile__`; next cold start swaps it. Extension checks read the profile's `extensions.json` once it exists (shared dir holds every profile's). |
| 8 | Migration (`launch.migrate_profile`) | scratch default `state.vscdb` seeded w/ `chat.currentLanguageModel.panel` + `sync.enable: true`, default settings `window.zoomLevel: 1`; cold `jobs.py launch`, VS Code run, then quit | Profile's `state.vscdb` holds the key; profile settings get the zoom; `.data/profile-migrated` = `model: copied` (once; `not copied` => setup skill re-says the pick-Sonnet line, Copilot). |
| 9 | Version pin + gallery install over a local vsix (Windows) | VS Code 1.151.1 win32-x64, Windows 11 10.0.26300, 2026-12-21, scratch dir `C:/jfv`, profile `CEZ Job Finder`, CLI only. Public extensions `redhat.vscode-yaml`, `tomoki1207.pdf`. Script [measure/6-gallery-pin.sh](app-window/measure/6-gallery-pin.sh), output [probes/6-gallery-pin.txt](app-window/probes/6-gallery-pin.txt) | (1) `--install-extension redhat.vscode-yaml@1.14.0` installs 1.14.0 with `pinned: true`, `source: gallery` (2.8 s). Later `--install-extension redhat.vscode-yaml` w/o `--force` changes nothing: "already installed. Use '--force' to update", exit 0. (2) Local vsix w/ id `tomoki1207.pdf` 0.0.1: `pinned: true`, `source: vsix`, no uuid. After `isMachineScoped: true` set by hand, `--install-extension tomoki1207.pdf --force` updates it to 1.2.2 from the Marketplace (1.8 s): entry holds `version: 1.2.2`, `pinned: true` (kept from the vsix), `source: gallery`, `isMachineScoped: true` (kept), plus uuid and `isApplicationScoped`. Old folder `tomoki1207.pdf-0.0.1` stays in the extensions dir. => the pin does not stop a `--force` install of the newest; a Marketplace build over our vsix keeps the machine scope. (3) `--install-extension <id> --force`, newest already installed: 0.7 s each (3 runs); w/o `--force` 0.5 s (2 runs). |
| 10 | What runs after an install into an open window (Windows) | VS Code 1.151.1 win32-x64, Windows 11 10.0.26300, 2026-12-21. Fresh scratch dir `C:/jfb1`, `workbench.startupEditor: none`, window on a plain folder, then `code --install-extension <vsix>` while it runs. Two vsix from `vscode_ext.build(out, package=...)`, version 0.99.1: `startup` = `onStartupFinished` only; `walkthrough` = no activation events + `contributes.walkthroughs`. Read `exthost.log`, then closed the window and read its saved editor state. Script [measure/7-install-into-open-window.sh](app-window/measure/7-install-into-open-window.sh), output [probes/7-startup.txt](app-window/probes/7-startup.txt), [probes/7-walkthrough.txt](app-window/probes/7-walkthrough.txt) | `startup`: the install call ends in 0.7 s and the log holds `ExtensionService#_doActivateExtension cez-job-finder.window, startup: false, activationEvent: 'onStartupFinished'` => the event fires in the open window, no reload. `walkthrough`: no activation line for the extension (no event, so it does not run); no walkthrough tab and no tab at all in the saved editor state. Not measured: a click on Install in the Extensions view (no desktop in the run that added the setup command); a Marketplace install by the CLI (only a local vsix was installed here). |

### Window probes (local extension)

Job Finder's own extension: `app/vscode/` (plain JS, no build, no npm), packed by
`app/vscode_ext.py`. An installed copy gets it from the Marketplace by id (`jobs.py update`); a developer checkout
installs the vsix it builds into `.data/vscode/cez.job-finder-<version>.vsix`, never from `app/`. A release = each push to `main` that changes more than `docs/**`: CI builds with `--version <major>.<minor>.<run number>` (`package.json` holds `<major>.<minor>.0`), stamped into both manifests and the program digest, because the Marketplace refuses the same version twice. The vsix also carries the program under `extension/program/` (`git archive HEAD`; needs a git checkout). Measured 2026-12-22: vsix 5,758,998 bytes, build 0.6 s. Probe = same
extension w/ `JOBS_VSCODE_PROBE=<out.json>` set (cold scratch start passes env to the extension
host): after a settle delay writes tabs, theme, extensions, filtered commands, key settings, then
quits the window; `JOBS_VSCODE_PROBE_HOLD=<dir>` keeps it up first, serving a driver's requests (#r). VS Code 1.140.0 darwin-x64, Claude Code 2.1.288, ChatGPT 26.930.31730, 2026-10-03.
Scripts: [measure/5-*.sh](app-window/measure/); results: [probes/](app-window/probes/).

| # | What | Method | Result |
|---|---|---|---|
| a | Folder opens in its profile | cold CEZ profile + association (#1), 4 extensions installed into it only; `code <folder>` w/o `--profile` | Window in the CEZ profile: our extension present + ran ([a](app-window/probes/a-profile-restricted.json)). Fresh folder = Restricted Mode: only extensions declaring `untrustedWorkspaces` run - Claude + pdf viewer did NOT. Ours declares it (`capabilities`) => start page works before the user trusts the folder; Claude needs the trust click (or launcher's trust step). Other probes ran w/ trust off in scratch. |
| b | Extension opens Today formatted, no 6 s wait | on activation (~2 s after start): `markdown.showPreview(uri)` vs `vscode.openWith(uri, 'vscode.markdown.preview.editor')`, fresh profile + folder each | Both formatted at once, no delay. showPreview: webview tab "Preview Today.md" ([b1](app-window/probes/b1-showPreview.json)). openWith: custom tab "Today.md", input = the file ([b2](app-window/probes/b2-openWith.json)). Next start w/o the call: each comes back formatted, same kind ([b1 next](app-window/probes/b1-showPreview-next-start.json), [b2 next](app-window/probes/b2-openWith-next-start.json)). => openWith: plain title, one tab per file. `START_PAGE_DELAY_S` not needed once the extension opens it. |
| c | Claude walkthrough on first start | 4 fresh profiles, Claude installed by CLI before first start: defaults; `workbench.welcomePage.walkthroughs.openOnInstall: false`; `claudeCode.hideOnboarding: true`; `workbench.startupEditor: none`; 10 s settle | No Claude walkthrough tab in any ([c1](app-window/probes/c1-defaults.json), [c2](app-window/probes/c2-walkthroughs-off.json), [c3](app-window/probes/c3-claude-hideOnboarding.json)). Only tab = VS Code's own Welcome (`startupEditor: welcomePage` default); `none` => no tab ([c4](app-window/probes/c4-startupEditor-none.json)). A CLI install before first start opens no walkthrough, whatever these settings say. |
| d | Claude open/fill commands | command list ([c1](app-window/probes/c1-defaults.json)) + bundle read ([5-d-e-bundle-reads.txt](app-window/measure/5-d-e-bundle-reads.txt)) | Present: `claude-vscode.editor.open(sessionId?, prompt?, viewColumn?, _, fullEditor?, {programmatic})`, `sidebar.open()`, `primaryEditor.open(sessionId?, prompt?)`, `focus()` (no args; adds the active editor's selection as an @-mention), `newConversation`, `window.open`. Fill: prompt w/o sessionId => webview `fresh_with_prompt` => `createSession` = new chat replacing the one shown - breaks "never open extra chats". W/ the current sessionId already open in sidebar: "Session is already open. Your prompt was not applied" - no fill either. Session id = Claude Code session UUID; no command reads the current one. => no fill-without-new-session path in 2.1.288. |
| e | ChatGPT view + fill | `openai.chatgpt` from Marketplace into scratch profile; window probe + package.json + bundle | View "Codex" in the secondary sidebar (`codexSecondaryViewContainer`; activity bar only on VS Code w/o one). Pulls in `openai.codex-audio`. Commands ([e](app-window/probes/e-chatgpt.json)): `openSidebar`, `newChat`, `addToThread` (no args: selection), `addFileToThread(uri)`, ... - none takes text => no fill. |
| f | Copilot chat open w/ text | command list | `workbench.action.chat.open` present in 1.140 ([c1](app-window/probes/c1-defaults.json)). Fill w/ `{query, isPartialQuery: true}`: owner: pending - needs a Copilot sign-in. |
| g | Custom editor for Today.md | scratch build (+`customEditors` `filenamePattern: "Today.md"`, priority default) + provider; `vscode.open` 4 files | Takes every `Today.md` in the window: folder root, a subfolder, and one outside the folder ([g](app-window/probes/g-custom-editor.json)); `Notes.md` stays text. `customEditors` has no `when` => scope = wherever the extension is installed (the CEZ profile). Narrower = priority `option` + `workbench.editorAssociations` in the folder's settings (not measured). |
| h | Start page w/o the 6 s wait (`app/vscode/start.js`) | scratch `jobs.py launch` on the demo folder: cold (launcher writes `.data/start-page`, ONE code call); cold again (tab restored); then `code <folder>` alone w/ Today 3 h old (Dock, no marker) | Cold: only tab = Today.md formatted (custom preview editor) ~2 s after start, no text tab, marker gone ([h1](app-window/probes/h1-start-page-cold.json)). Restored: still one tab ([h2](app-window/probes/h2-start-page-restored.json)). No marker: same one tab; extension found uv, `today --refresh` rewrote Today ([h3](app-window/probes/h3-start-page-no-launcher.json)). Launcher exit 6 s incl. profile + installs. Window already open: 2nd `code <folder> <page>`, no wait (unit-tested only). |
| i | Today as a dashboard (`app/vscode/today.js`, custom editor `cezJobFinder.today`) | demo folder (`app/tests/demo.py`), scratch cold `jobs.py launch`, probe 8 s settle | Only tab = Today.md, `type: custom`, `viewType: cezJobFinder.today`, extension 0.3.0 ([i](app-window/probes/i-today-dashboard.json)). Editor priority `option` + folder association `Today.md` => only this folder's page; no extension => VS Code drops the association, page opens as the formatted Markdown (#b). Data: `.data/today.json` written beside the page by `today.py` (same model as the page; tested). |
| j | Claude button: fresh sidebar chat (`today.sayMode` "new") | demo folder (ai = claude), scratch CEZ profile w/ Claude 2.1.289 (Marketplace latest, inside the gated range), trust off, `code <folder> --profile`, 12 s settle; probe runs the button's own path (`sayWords`, `JOBS_VSCODE_PROBE_SAY`), reads tabs 4 s later | Mode `new`, status "New chat ready - press Enter"; tabs before + after the same: one group, only tab Today.md (custom dashboard), still active => no Claude editor tab ([j](app-window/probes/j-claude-new-chat.json)). Bundle: `honor-preferred-location` + preferredLocation sidebar + no panel for the session => `target: sidebar` => `activateInSidebar(undefined, words)` => webview `fresh_with_prompt` (#d). Not sent: no transcript w/ the words under the folder's `~/.claude/projects/` key besides the probing session's own. Words visible in the sidebar box: owner: pending (scratch Claude not signed in; webview not readable from a probe). |
| k | Claude ready before the first click (`start.warmUpPlan`, `extension.warmUp`) | scratch CEZ profile w/ Claude 2.1.289 + 0.5.0, demo Today, ai = claude, trust off, Claude config in scratch (`CLAUDE_CONFIG_DIR`, not signed in); each run cold w/ window state cleared; warm = off / activate / view (`claude-vscode.sidebar.open` + `focusActiveEditorGroup`); button's own path 3 s after Today shows; Claude's log read after ([5-k-warm.sh](app-window/measure/5-k-warm.sh)) | Claude active 5.2-7.5 s after launch in every run, warm-up or not (`onStartupFinished`, before ours) => activate alone gains nothing. Its chat view loads only when shown: w/o view warm-up 0.8 s after the press; press -> new chat launched 1.0-1.5 s (first start of a profile 12 s). View warm-up: view loaded 7.2-8.6 s after launch, before any press; press -> chat 0.007-0.16 s (first start 0.16 s). Command itself resolves in <40 ms either way => feedback can't wait on it alone. Sidebar shown or hidden at start: same. Every run: one tab, Today.md active, no Claude tab ([k](app-window/probes/k-claude-warm-up.json)). Shipped: view warm-up for Claude; ChatGPT activate only (view not measured); Copilot nothing. Button: busy label "Starting Claude…" at once, "the first time takes a few seconds" line past 400 ms (node-tested). |
| l | Look switch (`.data/look`, `jobs.py look`, Today's Match my computer · Light · Dark) | scratch CEZ profile w/ 0.9.0, folder = program copy + demo Today, look auto, computer in dark mode; probe runs the switch's own path (`switchLook` -> `uv run app/jobs.py look WORD`) 4 s after start ([5-l-look.sh](app-window/measure/5-l-look.sh)) | dark: `workbench.colorTheme` Dark Modern, autoDetect off, page told 0.49 s after the click ([l](app-window/probes/l-look-switch.json)). light: theme kind dark -> light 0.73 s after the click, Light Modern, same window, no reload ([l light](app-window/probes/l-look-switch-light.json)). Settings file rewritten => VS Code applies it live. High contrast left to the computer. |
| m | Outline + Timeline hidden under the file list (`launch.hide_side_views`) | bundle read: no setting; `outline.removeView` / `timeline.removeView` act only while the Explorer is the shown sidebar (no-op otherwise), `toggleVisibility` flips; hidden views = profile state db key `workbench.explorer.views.state.hidden` (JSON list, `{id, isHidden}` or bare id = hidden). Scratch cold `jobs.py launch` on the demo folder, ai = claude, probe 8 s, list read after quit ([5-m-views.sh](app-window/measure/5-m-views.sh)) | Launcher writes `outline` + `timeline` hidden into the CEZ profile's db before the window, once (own row `cez-job-finder.views-hidden` => a view the user shows again stays shown). After the run VS Code re-saved its whole list: visible = `workbench.explorer.fileView` only; hidden = outline, timeline, openEditorsView (its default) ([m](app-window/probes/m-views-hidden.json)). Only tab Today.md dashboard. Profile-wide = only Job Finder's folder. |
| n | Opened w/o the Desktop icon (Dock, recent folders, File > Open) | bundle read: trusted folders = key `content.trust.model.key` (`{"uriTrustInfo": [{uri: {$mid 1, scheme, path}, trusted}]}`), storage scope -2 = app-wide shared store `~/.vscode-shared/sharedStorage/state.vscdb` (`--shared-data-dir`), falls back once to the default `User/globalStorage/state.vscdb` (key moved over on first read, listed in `__$__migratedStorageMarker`; listed => default copy ignored). Scratch cold `jobs.py launch` on the demo folder (ai = claude), then Today aged 3 h + `code <folder>` alone, 12 s settle ([5-n-trust.sh](app-window/measure/5-n-trust.sh)) | Before (launcher w/o trust step): Restricted Mode, only ours active, Claude off; ours shows the plain line ([n before](app-window/probes/n-before-untrusted.json)). After (`launch.ensure_folder_trusted`, cold start): folder trusted, Claude active, no line; key written to the default db, VS Code moved it to the shared store itself ([n after](app-window/probes/n-after-trusted.json)). Today rebuilt by ours only in the trusted run (stale > 1 h; the untrusted run starts no program since 0.43.0). Scratch runs before this one passed no `--shared-data-dir` => read the owner's `~/.vscode-shared`; `scratch_args` carries it now. |
| o | Jobs panel above the file list (`jobs.js` model, `extension.showJobs` / `openJobs`, `launch.place_jobs_view`) | contributed view `cezJobFinder.jobs` in `views.explorer`; launcher writes it `order -1` into `workbench.explorer.views.state.hidden` once (row `cez-job-finder.jobs-view-placed`). Scratch cold `jobs.py launch` on the demo folder, ai = claude, probe 8 s, list read after quit ([5-o-jobs-view.sh](app-window/measure/5-o-jobs-view.sh)) | Order kept: after quit VS Code's list has `cezJobFinder.jobs` order -1 above `fileView`. Run 1: view registered, groups drawn, but `visible` false - bundle `showCollapsed`: an extension view contributed into the Explorer starts collapsed whatever package.json says. Fix: ours runs `cezJobFinder.jobs.focus` once per folder (workspaceState `cez-job-finder.jobs-shown`), then `focusActiveEditorGroup`. Run 2: `visible` true, groups Next up / Waiting on you / Follow up / Best to apply next, only tab Today.md dashboard, still active ([o](app-window/probes/o-jobs-view.json)). User's later collapse holds (VS Code keeps it per folder). |
| p | Start earlier: `workspaceContains:app/jobs.py` added to `activationEvents` (plan-ejf.13.1) | two scratch builds of 0.18.0 (`vscode_ext.build(out, package=...)`): a = as shipped (`onStartupFinished`, `onCustomEditor`, `onView:cezJobFinder.jobs`), b = + `workspaceContains:app/jobs.py`; one scratch VS Code each, CEZ profile w/ Claude 2.1.289 + yaml + pdf, look-alike folder (demo Today, launcher's workspace settings, marker `.data/start-page`, trust off), 5 start cases x 3 runs, builds in turn. Ours active = `_doActivateExtension cez-job-finder.window` line in `exthost.log` (+ its event), page shown = `openStartPage` resolved (probe), tabs read 4 s later ([5-p-activation.sh](app-window/measure/5-p-activation.sh)). VS Code 1.140.0 darwin-x64, 2026-10-04 | Medians, ms from the `code` call, active / page shown, a vs b ([p](app-window/probes/p-activation.json)). Today restored active: 4583 / 5060 vs 4939 / 5953. Today restored behind `Resume details.yml`: 5420 / 6204 vs 5297 / 6218. START HERE restored (no search settings): 4640 / 5771 vs 4558 / 6593. First start of a fresh profile (START HERE): 6898 / 7874 vs 6504 / 7750. Today opened the first time after setup: 4439 / 4936 vs 4531 / 5133. Extension host itself up 3.9-7.1 s after the call, run to run => read from host start: every case but the fresh profile, both builds start on `onView:cezJobFinder.jobs` (Jobs panel drawn) 0.5 s after the host (1.1 s behind the yml tab), page 1.0-2.5 s after it - b no faster, differences inside the run-to-run spread; `onCustomEditor` never came first. Fresh profile (Jobs panel still collapsed): a `onStartupFinished` 1.2-1.6 s after the host, page 2.2-2.5 s; b `workspaceContains` 0.5-0.7 s, page 1.8-2.1 s => page ~0.3 s sooner (3 runs). All 30 runs: one Today / START HERE tab, active, no duplicate. Verdict: adopt `workspaceContains:app/jobs.py` - no harm measured, gains only where the Jobs panel isn't drawn at start (first start; panel collapsed or file list hidden: same path, not measured); the wait left is VS Code reaching its extension host => the splash. |
| q | Mac loading splash live (`app/install/splash-mac.js`, plan-ejf.13.4) | scratch root (`mktemp -d /tmp/jfv.XXXX`), started like `start-mac.sh` (`.data/splash-start` written, then `osascript -l JavaScript splash-mac.js <root>`), shown on the owner's screen; script's own clock via `--log=<json>` (started = after the ObjC import, shown = after `orderFrontRegardless`, closed, why). 5 runs w/ `.data/window-ready` written 1.5 s in; one run w/ a left click posted at its middle (CGEvent); one run w/ neither. Renders: `--render=<png>` - content view drawn by `cacheDisplayInRect:toBitmapImageRep:` over the window's background colour, window never shown, no screenshot ([5-q-splash.py](app-window/measure/5-q-splash.py)). macOS 26.4.1 x86_64, 2026-10-04 | On screen (`visible` true) after the `osascript` start: median 479 ms, max 485 (469-485; 282-291 of it after the ObjC import, the rest = osascript starting) => inside the ~1 s goal, before `update` has run. Ready file written -> window closed: median 34 ms, max 93 (24-93; poll 0.1 s), all 5 closed by `ready`. Neither: closed by `cap` 44.8 s after it showed = 45.1 s after its start. Click: NOT measured - a posted click needs the Accessibility permission, not granted to the terminal (`AXIsProcessTrusted` false) => never delivered, splash stayed up; owner: pending - click it by hand. Also owner: pending (no screenshot here): spinner turning, keyboard staying w/ the app in use. Renders: `/tmp/jfv-splash-renders/splash-light.png` + `splash-dark.png` (760 x 500 px = 380 x 250 pt @2x): icon, CEZ Job Finder, spinner, Opening..., hint line, all readable in both; spinner draws dim grey in the dark render (the off-screen draw may not carry the window's dark appearance to it - look at it live). Numbers: [q](app-window/probes/q-splash.json). |
| r | Links open as a tab in a scratch window (plan-29g.4) | scratch `mktemp -d /tmp/jfv.XXXX`, folder = program copy + demo (`app/tests/demo.py`), ai = claude, extension 0.22.0 w/ probe hold (`JOBS_VSCODE_PROBE_HOLD`: driver drops requests, extension runs a Today click's own path `doAction` + reads tabs). Local test site on 127.0.0.1 logs every request (path, cookie, user agent); each page titled "JF probe <uniq> <name>" => its tab told by label. Cold `jobs.py launch` (trust step + `--disable-workspace-trust`); window quit + `jobs.open_for_user` w/ `webbrowser.open` stubbed; `code <folder>` alone (Dock); same after the folder's trust entry removed. Other-program leg: scratch applet owning `cezprobe-r://` calls the site back = stand-in for `vscode://` (an escape there lands in the owner's own VS Code); ad-hoc signed under the checkout's ignored `.data/` (LaunchServices won't bind a scheme to an app under `/tmp`: kLSApplicationNotFoundErr), control `open cezprobe-r://control` reached it ([5-r-links.py](app-window/measure/5-r-links.py)). VS Code 1.140.0 (Electron 43.7.3, Chromium 150), Claude Code 2.1.289, macOS 26.4.1 x86_64, 2026-10-04 | Today click (company link: http as stored; posting links are https only) => tab labelled w/ the page title. `jobs.py open` => "opened in the Job Finder window" (0.7 s) + tab. Two `jobs.py open` at once: both "window", 2 tabs; one Today action w/ 2 links: 2 tabs. Each tab up within 0.9 s (poll 0.5 s). Tab `type` unknown: `tab.input` undefined => the tab API tells a browser tab by its label only, never its URL. Hostile page: `file://` img + fetch of files in the folder both miss; `file://` iframe, `window.open`, navigation never ran (0 beacons), page stayed - even under `--disable-workspace-trust` (bundle: every file trusted then => Chromium's own http -> file block is what holds). `cezprobe-r://` by iframe, `window.open`, link click, navigation: 0 reached the applet (`window.open` left an empty tab labelled "scheme-open"). Popups w/o a click: `window.open` + a scripted `target=_blank` click both opened as more tabs INSIDE the window (Code user agent), 0 in the system browser => bundle: new tabs always allowed, only a separate window needs a click within 1 s. Window closed: "opened in your browser", stub got the link, 0 site requests, no request file left. Dock (launcher's trust entry): trusted, 1-year cookie from `/signin` sent back. Trust entry removed: untrusted, cookie NOT sent (ephemeral). Browser storage: `<data>/User/workspaceStorage/<id>/browserStorage`. Screenshot of a posting-like page in the tab: `.data/probe-shots/r-posting-in-window.png` (window only, ignored; owner check plan-29g.5). Claude panel's "Browser connected" = Claude in Chrome on the owner's own Chrome, not this tab (#Links inside the window, plan-29g.11). Numbers: [r](app-window/probes/r-links.json). |
| s | Where a window tab's sign-ins live + how to remove them (plan-29g.10) | as #r (scratch, program copy + demo, ai = claude, extension 0.22.0 probe hold, local site logging the Cookie header). Cold `jobs.py launch` (profile CEZ Job Finder), `jobs.py open /signin` (1-year cookie) -> `/whoami`; every `browserStorage` dir under the scratch data + its `workspace.json`; command palette filtered to "Clear Storage" (screenshot, window only); `workbench.action.browser.clearWorkspaceStorage` w/ the sign-in tab still open -> `/whoami`; quit, `jobs.py launch` again -> `/whoami` ([5-s-clear.py](app-window/measure/5-s-clear.py)). VS Code 1.140.0, macOS 26.4.1 x86_64, 2026-10-05 | One dir: `<data>/User/workspaceStorage/<id>/browserStorage` - not under `User/profiles/` even w/ the profile; its `workspace.json` = `{"folder": "file:///<the folder>"}` => outside the folder, deleting the folder leaves it. Palette in the Job Finder window lists Browser: Clear Storage (Global) + (Workspace) (`.data/probe-shots/s-palette.png`, ignored). Before: cookie sent. Clear (Workspace): 0 errors, next `/whoami` sent no cookie; after a restart still none. Dir + 51 files (2 MB: cache, prefs) stay after it - `clearData` empties cookies + site storage, not the dir. Numbers: [s](app-window/probes/s-clear.json). |
| t | AI clears the window's sign-ins: `jobs.py clear-signins` (plan-29g.14) | as #s (scratch `mktemp -d /tmp/jfv.XXXX`, program copy + demo, ai = claude, extension 0.23.0 probe hold, local site logging the Cookie header, `BROWSER` stubbed). `jobs.py clear-signins` drops `{"do": "clear-signins"}` in the link folder; extension runs `workbench.action.browser.clearWorkspaceStorage`, answers `<name>.done`. Cold `jobs.py launch`, `/signin` -> `/whoami`, every tab closed, quit; `jobs.py launch` again w/ no tab restored -> clear before any page loads (server log) -> screenshot (window only) -> `/whoami`; `/signin` again -> clear w/ 2 tabs open -> `/whoami`; quit -> clear w/ the window closed; launch -> `/whoami` ([5-t-clear-cmd.py](app-window/measure/5-t-clear-cmd.py)). VS Code 1.140.0, macOS 26.4.1 x86_64, 2026-10-05 | No tab open, no page loaded since start (0 site requests, cookie row `jf_signin` on disk): "cleared", exit 0, 1.1 s => next `/whoami` sent no cookie, 0 cookie rows left. No dialog, no notice (`.data/probe-shots/t-cold-clear.png`, ignored). 2 tabs open (cookie sent before): "cleared", 1.6 s, cookie gone. Window closed: "not cleared: the Job Finder window isn't open", exit 1, 0.3 s. After a restart still none. Two earlier runs dropped: a cold window ~9 min late on a loaded Mac (nothing signed in to clear); a restored tab reloading before the clear. Run 1's first `/signin` fell back to the owner's own browser (cold window not taking links yet) => driver stubs `BROWSER`. Numbers: [t](app-window/probes/t-clear-cmd.json). |
| u | Update ships window extension N+1 while the window runs N: `jobs.py update` -> `window-update` (plan-29g.19) | as #t (scratch `mktemp -d /tmp/jfv.XXXX`, program copy + demo, ai = copilot, probe hold). Cold `jobs.py launch` on 0.25.0; copy's `app/vscode/package.json` -> 0.25.1; `jobs.py window-update` while it runs; Today's last draw read through the hold (`{"do": "today"}`); close the window only (VS Code left running) -> `window-update` again; `jobs.py launch` warm; quit; cold launch ([5-u-update-notice.py](app-window/measure/5-u-update-notice.py)). macOS 26.4.1 x86_64, 2026-10-05 | Window ran 0.25.0 (`.data/window-running.json`). `window-update` installed 0.25.1 (1.4 s, exit 0, `.data/window-installed` = 0.25.1) and printed the restart line; the open window kept running 0.25.0 and Today redrew with the line 0.2 s later, no reload. Window closed, VS Code still running: `window-update` said nothing (extension host gone). `jobs.py launch` on that VS Code: new window ran 0.25.1, no line => closing the window is enough, no full quit (the bead's "Quit, not the red button" was wrong; Windows not measured). Cold relaunch: 0.25.1, no line. Numbers: [u](app-window/probes/u-update-notice.json). |
| v | Job pages beside Today, one pane (owner 2026-10-13: "open similar to how emails open") | as #r (scratch, program copy + demo, ai = claude, extension 0.30.0 probe hold runs a Today click's own path); local pages titled per job; clicks job-1, job-2, job-2b; focus into the pane + back (as a click on its page does), job-3; pane closed (`closeEditorsInGroup`); job-4 ([5-v-pane.py](app-window/measure/5-v-pane.py)). VS Code 1.141.0, macOS, 2026-10-13 | job-1: Today group 1 (focused), page group 2. job-2, job-2b: each closes the one before, 2 groups, focus back on Today. First build (no settle): the loaded page took focus ~after the open returned => counted as touched; now focus put back for ~1.2 s while it settles. Touched job-2b kept, job-3 beside it. Pane closed: 1 group (Today full width); job-4 opens a fresh pane. `openToSide` locks the side group (bundle: `group.lock(true)`) => the user's files never open into it. Screenshot `.data/probe-shots/v-pane.png` (window only, ignored): Today reflows to the narrower column. Numbers: [v](app-window/probes/v-pane.json). |
| w | A link, then a file, both through `jobs.py open` (owner 2026-11-05: Built In posting "opened but then closed" at a job-apply handover) | as #r (scratch `mktemp -d /tmp/jfv.XXXX`, program copy + demo, ai = claude, extension 0.37.0 probe hold reads tabs w/ `isPreview`); local page titled per step; `jobs.py open <page>` then at once `jobs.py open <file>` (a `.yml`, a resume PDF in a job folder), then the other order, all editors closed between ([5-w-link-then-file.py](app-window/measure/5-w-link-then-file.py)). VS Code 1.145.0, macOS, 2026-11-05 | Link alone: its tab, in front, not a preview tab. Link then file: both tabs kept, the FILE in front - the posting's tab sits unseen behind it (what the user saw as "closed"); same w/ `--outside`: the file's `code` call raises the window over their browser. File then link: the page in front. => `jobs.py open <file> <link>` opens files first, links last, whatever order it's given. Numbers: [w](app-window/probes/w-link-then-file.json). |
| x | The handover as job-apply runs it: ONE call, `jobs.py open <resume pdf> <posting link>` (owner 2026-11-23: "browser windows don't open anymore" - the posting's tab was there, behind the resume) | as #w; first call right after the window starts (PDF viewer not yet running), then all closed + again, then a `.yml` + link ([5-x-file-link-one-call.py](app-window/measure/5-x-file-link-one-call.py)). VS Code 1.147.0, macOS, 2026-11-24 | Extension 0.37.0: the FILE in front 3 of 3 (cold PDF, warm PDF, plain text) - `code <file>` returns before its tab exists, so the link's request reached the window first. #w's "file then link: page in front" held only because its two calls were a `uv run` start apart. 0.38.0 (`show-files` request: the window opens the files itself, answers once the last tab is up, the link goes after that answer): page in front 11 of 12; the miss was a first call while the test suite ran on all cores - the window claimed neither request inside 2 s, so both fell back (file by `code`, link in the browser); the files' request now waits 6 s to be claimed. Numbers: [before](app-window/probes/x-file-link-one-call-before.json), [after](app-window/probes/x-file-link-one-call.json). |
| v | Start the chat by itself (no paste, no Enter) - owner 2026-10-08 | bundle read: Claude 2.1.292 extension.js + webview/index.js, VS Code 1.140 workbench.desktop.main.js; web: code.claude.com vs-code + deep-links + cli-reference, anthropics/claude-code #42000 (2026-04-01, open, no reply), learn.chatgpt.com commands, openai/codex session_flow.rs, microsoft/vscode chatActions.ts | Copilot: `workbench.action.chat.open` w/o `isPartialQuery` (or a plain string) = setInput + acceptInput = SENT, but waits for its default agent (60 s, then throws) => welcome uses fill (`isPartialQuery: true`) + `workbench.action.chat.submit` (`today.say` mode `send`; send failed => words stay, said as a fill). Claude: every prompt path (`editor.open`, `primaryEditor.open`, `sidebar.open`, `vscode://anthropic.claude-code/open?prompt=`) ends in the webview's `setInputText` - fill only, docs: "pre-filled but not submitted automatically"; our extension can't type into another's webview (`type` = focused code editor only). Only `claude-vscode.terminal.open(prompt, args, location)` (undocumented) or `claude "prompt"` runs at once - in the terminal UI, a new session. ChatGPT: no command takes text, `codex://` links fill only; `codex "prompt"` (terminal) runs at once. Picked: Copilot sends; Claude + ChatGPT keep their chat panel + fill (one familiar chat > a terminal UI for setup + the panel after) + a drawn guide on the page (diagram + arrow toward the chat; never screenshots - their panels change, carry their makers' marks). Re-check #42000 + Claude's changelog for a submit option (plan-dsu.4). Live: Copilot send signed in + signed out, owner: pending. |
| y | Taking the window extension out of VS Code: `jobs.py remove-extension` (`launch.uninstall_window_extension`) | scratch `JOBS_VSCODE_DIR`-style dirs (`--user-data-dir`, `--extensions-dir`, `--shared-data-dir` under one scratch folder), VS Code 1.151.1, 2026-12-22, a local vsix of `cez-job-finder.window` 0.50.0 installed into both Job Finder's profile and the default profile, CLI only (no window opened). | `code --uninstall-extension <id>` w/o `--profile` removes it from the default profile only; `--profile "CEZ Job Finder"` from that profile only; `--list-extensions` (same flag) shows the change at once. Both calls are needed, each 0.3 s, exit 0 and "successfully uninstalled". A call on an absent extension: exit 1, "is not installed" (also w/ `--profile`); an unknown profile name: exit 1, "Profile ... not found." The extension's folder stays in `--extensions-dir` after both calls (VS Code deletes it later). An uninstall while a window runs on the same data dir works (row z). Not measured: what Settings Sync does on another computer. |
| z | Release rehearsal: setup from the extension, a second cold start, a start with no network (`install.setUp`, `start-windows.bat`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22, vsix 0.50.0 built from HEAD and installed by CLI into a scratch VS Code. `measure/8-setup-rehearsal.js` runs `setUp` of the INSTALLED extension copy with real child processes: `JOBS_DIR` = scratch folder, `JOBS_VSCODE_DIR` = scratch dirs, scratch home, `PYTHONUTF8` unset. No listing exists yet, so `measure/8-code.cmd` + `8-code-shim.js` stand in for it: an install of `cez-job-finder.window` by id gets the local vsix, every other call goes to the real `code`. `measure/8-cold-start.js` runs the start script and waits for `.data/window-ready`; its `offline` mode sets a dead proxy (`HTTPS_PROXY=http://127.0.0.1:9`, `UV_OFFLINE=1`) and the shim passes the id to the real `code`. `measure/8-setup-command.js` runs inside the extension host of a scratch VS Code (`--extensionTestsPath`, no shim): it starts the real command `cezJobFinder.setup` and accepts the first pick-list item. | Setup, warm uv cache: 23.4 s, every step exit 0 (program copy 0.3 s, environment 1.9 s, `window-setup` 13.6 s, Desktop icon 0.8 s, start script 6.7 s). Setup, empty uv cache (`UV_CACHE_DIR` in scratch, 239 MB fetched): 28.6 s (environment 5.2 s, `window-setup` 15.0 s, start script 7.2 s). After setup: `.data/window-ready` + `window-running.json` (0.50.0) written by the window, Job Finder's profile holds the window extension 0.50.0 + the Claude extension, `.data/program-digest` equals the carried digest, the icon is on the scratch Desktop. Second cold start: script 5.0 s, window ready 4.9 s, "Up to date.". Dead proxy: `code --install-extension` fails in 0.5 s (`connect ECONNREFUSED`), start script 3.8 s, "Could not check for updates; continuing.", window ready 3.8 s. The owner's schedule, `jobfinder:` key and Desktop icon stayed on their install. The real command in a real window: registered by activation, pick list accepted at 4.1 s, setup ended at 26.7 s with `.data/ai` = claude; `appRoot` was `...\Microsoft VS Code\<commit>\resources\app` and `install.codeBinDir` found `bin\code.cmd` above it (a path with a space, started through `install.spawnPlan`); with no listing `window-setup` failed and the fallback installed the Claude extension; VS Code was open, so `.data/profile-pending` was written and the window came up in the default profile with the welcome page (`window-ready`). A second run of the command on that folder asked "CEZ Job Finder is already set up in this folder: <path> Open it from there?" (the test host refuses a modal, so no answer was given). Setup with no uv (`8-setup-rehearsal.js` with the uv folder off the child PATH and `USERPROFILE` = the scratch home): 33.7 s; the pinned uv 0.14.0 was downloaded, its sha256 matched, `System32\tar.exe` extracted it in 0.1 s, `uv.exe`, `uvx.exe`, `uvw.exe` went to the scratch `.local\bin`, and the environment (7.2 s), `window-setup`, the icon and the start script ran with that uv; the window wrote `window-ready`. First window after setup from an OPEN VS Code (scratch VS Code started with `JOBS_VSCODE_PROBE`, then the same setup): the launcher opened the folder in the running VS Code, default profile, `.data/profile-pending` written; the probe reported `trusted: true`, the Claude extension + the window extension active, and `START HERE.md` open in the `cezJobFinder.start` editor. Setup on a folder that held `.data/` plus the user's own `README.md` and `app/own.txt` (same names as program entries): 11.2 s; both files were in `.data/replaced-<time>/` byte for byte, `.data/cache.bin` stayed, nothing was deleted, and the result line named the folder. `remove-extension` on a scratch VS Code: "removed", then "nothing to remove" on the second run; one uninstall call takes the name out of that profile's `extensions.json`, which is what the command reads. Setup with no uv from an OPEN VS Code (the two cases above in one run, probe field `uv`): 35.6 s; in the first Job Finder window `trusted: true`, `uv.found` = the scratch `.local\bin\uv.exe`, `uv.folderOnHostPath: true`, and the look switch ran its program call in 0.4 s. `remove-extension` with the Job Finder window open: "removed" in 1.0 s, both lists lost the name. The real command again at commit 3c7129b with no uv (`8-setup-command.js`, uv folder off the PATH, scratch home): 30.8 s; uv was downloaded, and with no listing the fallback installed the Claude extension through `code.cmd` by its full path. `remove-extension` (each named profile + the default one) on a scratch VS Code with no named profile and on one with Job Finder's profile: "removed", then "nothing to remove". Not measured: a person's click on the setup notice and on the modal folder question; a computer with no signed Python (this one has one); a network that hangs (the 60 s cap of `launch.INSTALL_BY_ID_TIMEOUT` ends that call); a Mac. |
| aa | Extension id `cez.job-finder` (publisher `cez`) beside the retired id `cez-job-finder.window` of an install made before the listing (`launch.retired_extension_holders`, `start.RETIRED_EXTENSION_ID`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22, scratch dirs only. Old add-on = the 0.42.0 build of `origin/main`; new = 0.50.0. [9-two-ids-one-window.sh](app-window/measure/9-two-ids-one-window.sh): the new id installed into a window that runs the old one, on a build made before the two rules below. [9-old-install-moves.sh](app-window/measure/9-old-install-moves.sh): Job Finder's profile lists the old id only, then the start script runs with the new program, window closed or open (`8-code.cmd` stands in for the listing). | Both ids in one window, no rule: `Activating extension cez.job-finder failed`, and the renderer log holds "Command `cezJobFinder.jobs.run` already registered by ... (cez-job-finder.window)" and "A view with id `cezJobFinder.jobs` is already registered". Close + open with the old id uninstalled: the new one starts alone. => These rules. The program takes the old id out of a profile list only when that list also names the new id and the new id's folder has a readable `package.json` (`ensure_extensions`, after its install call), so a failed install never leaves a window without an add-on. It makes the call for a list only when no window is open on it: Job Finder's own list once Job Finder's window is closed, any other list once VS Code is not running; one try for each start (`remove_retired_extension`, time limit `RETIRED_REMOVAL_TIMEOUT` for each list). The new add-on registers nothing in a window that holds the old one, and the Command Palette hides its setup entry there. Window closed: start script 29.5 s, exit 0; the profile list names the new id only; `exthost.log` holds one `_doActivateExtension cez.job-finder` and no error. Window open on the old add-on, on a build that made the uninstall call there: start script 22.3 s, exit 0 (the update itself waits: "a program file is open"); the new id starts in the open window (`startup: false`) with no failed activation; the renderer log holds the two "already registered" lines, log only; after the uninstall VS Code restarts the extension host (scratch; row ab: not in the owner's window) and the new add-on starts alone; the next start takes 7.5 s. => The call waits until Job Finder's window is closed. A window on the default list keeps its extension host through an uninstall from Job Finder's list ([9-other-list-window.sh](app-window/measure/9-other-list-window.sh), 2026-12-23: one `Started local extension host` line, before and after). Window closed and no network (dead proxy): start script 6.4 s, exit 0, no uninstall call; the list keeps the old id alone and the old add-on starts. A list that names the old id without the new one keeps it (a default list beside Job Finder's profile). A computer with no old install: cold start 22.4 s. The real setup command with no uv on the new build: 30.0 s. `remove-extension` with both ids in one list: "removed", then "nothing to remove". The old add-on's folder stays in the extensions dir after its uninstall. Cost: VS Code keeps an add-on's stored values by id, so the setup notice (`SETUP_ASKED`) and the one-time open of the Jobs panel (`JOBS_SHOWN`) can occur once more. Not measured: what a person sees in the open window during the change, a Mac, Settings Sync. Rows before this one name the id of their date. |
| ab | The real listing `cez.job-finder` on the Visual Studio Marketplace: the first upload, install by id, the move of an old install, the publish workflow | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-22. Two uploads on the publisher page (0.50.0, 0.51.0), then the merge to `main` (workflow `publish-extension.yml`, 0.51.1). Install calls: `code --install-extension cez.job-finder --force`, fresh scratch dirs for each call. Gallery state: `extensionquery` with the query flags value 403, which lists each version with its own gallery flags. Scratch old install: [9-old-install-moves.sh](app-window/measure/9-old-install-moves.sh), case closed, with an empty folder as argument 5, so the real `code` ran and the listing answered; its folder holds the new program from the start. Then the owner's own install, which held the 0.42.0 program. | A vsix manifest with no `<GalleryFlags>Public</GalleryFlags>` passed the verification and was listed as Private: the listing page gave 404 and the gallery query gave no extension (0.50.0; fixed in `vscode_ext.GALLERY_FLAGS`). Verification, from upload to the gallery flag `validated`: 11.7 minutes (0.50.0), 11.2 (0.51.0), 11.1 (0.51.1). At the upload of 0.51.0, which has the flag, the publisher page said Public, the listing page gave 200 and the gallery query listed the extension with 0.51.0 not yet validated. The install by id said "Extension 'cez.job-finder' not found" until 0.51.0 was validated; after that it took 4 s. For 0.51.1, in the 5 minutes sampled of its verification, the gallery query listed 0.51.0 and 0.50.0 only, and each of 15 installs got 0.51.0. `https://www.vscode-unpkg.net/_gallery/cez/job-finder/latest` (VS Code's `extensionUrlTemplate`, asked first for the newest version) gave 404 during all of this, and the installs worked. Merge to `main`: the jobs `build` and `publish` passed, run time 69 s, "Published cez.job-finder v0.51.1" through trusted publishing. Scratch old install, window closed, two runs of the same case: start 22.4 s and 23.1 s, the profile list names `cez.job-finder` only, `.data/program-digest` equals the digest that the extension carries. Owner's own install (window open, chat idle): the first start skipped the update, because two program files differed from the hashes in `.data/program-files.json` (`.data/update-skipped` named them; they were copies of later upstream versions). After those two files were restored to the recorded versions, a real old install needed two starts. Start 1 (17.1 s): the 0.42.0 updater downloaded `main.zip` and put in the program of `main`; its launch step installed `cez.job-finder` 0.51.1 and removed the old id; no `.data/program-digest` yet. Start 2 (14.2 s): the new updater swapped in the program of 0.51.1 and wrote the digest. An old install reaches the listing only through that `main.zip` download. VS Code did not restart the extension host of the open window there (row aa: it did in scratch; cause not measured), so that window ran the old add-on until it closed. Not measured: the first start of the new add-on in the owner's profile, a Mac, Windows 10, how soon VS Code's own update check moves an installed copy to a new version. |
| ac | A damaged program copy in the installed add-on; the time of setup's program step; the time from a window's start to the add-on's activation | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24, `measure/10-damaged-copy.sh`: scratch VS Code dirs and scratch `USERPROFILE`, the real listing `cez.job-finder` 0.51.3 installed by id into Job Finder's profile, the program from `git archive HEAD` of the branch. `install.layProgram` of the installed copy into an empty folder, run in `node`. Then `jobs.py doctor` on the whole copy, `program-digest.json` overwritten, `update.py`, `jobs.py doctor`, `jobs.py remove-extension`, `update.py` again. Then the listing installed into the default list and a window opened on an empty folder. | Program step: 0.89 s, 0.88 s, 0.87 s (the file list is copied file by file; row z measured 0.3 s for the folder copy before the list), synchronous in the extension host. Whole copy of the listing: doctor says `ok Program updates`. Damaged digest: `update.py` prints the `BROKEN` line and swaps nothing; doctor says `PROBLEM Program updates`. After `remove-extension` the folder `cez.job-finder-0.51.3` stays on disk, the next install call takes that same folder, and the `BROKEN` line and the doctor row stay: a removal repairs nothing, a new version (a new folder name) does. Activation: extension host started 1.05 s after the first renderer log line, `_doActivateExtension cez.job-finder ... onStartupFinished` 0.61 s after that, 0.12 s after `Eager extensions activated` => the setup entry is absent from the palette for about 1.7 s of a window's start. |
| ad | The activity bar icon and its view in a window that is not a Job Finder window | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24: scratch `--user-data-dir` and `--extensions-dir`, the vsix built from the branch, a window with no folder. Once with a scratch `USERPROFILE` (no program), once with the real one (a startable program at the default folder). The rules for a hidden container: read in the 1.151.1 workbench bundle, not run. | The icon shows below the Extensions icon after activation. No program: the view says "Set up CEZ Job Finder", and the setup notice shows too. Startable program: the view says "Open CEZ Job Finder"; one click ran the start script with no question, and the Job Finder window came to the front on the listing's newest version. Bundle: an extension's container hides when no view of it passes its `when`; `onView` is implicit. Not measured: a Job Finder window, a remote window, Restricted Mode, the activity bar at the top, a Mac. |
| ae | The side view: Today in the side bar of a window that is not a Job Finder window | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-24: scratch `--user-data-dir` and `--extensions-dir`, the vsix built from the branch, the real home (a program and search settings at the default folder), a window on an empty folder. The page's wrap at 300 px: headless Chrome 2026-12-24, the page in a 300 px frame. | One click on the icon shows "CEZ Job Finder: Today" with the list on the side bar's own background, in Literata, with no second "Today" title, its job rows wrapped to the side bar with their Apply button and "..." menu; the title bar holds the Open button; no tab opened. Not measured: a theme other than Dark Modern, a side bar narrower than 300 px, a Mac. |
| af | A side view's task in the chat of its own window (`sayFromSide`, `chat.js`, `app/chat_gate.py`) | Windows 11 (10.0.26300), VS Code 1.151.1, Claude 2.1.358, 2026-12-28: scratch `--user-data-dir`, `--extensions-dir` and `--shared-data-dir`, the vsix built from the branch, `JOBS_VSCODE_DIR` = the scratch folder, the real `~/.claude`, `JOBS_DIR` = a scratch folder with sample jobs, whose program was an older one and whose path has a space; the window on another folder with its own `CLAUDE.md`. Clicks on the screen: the icon, Apply on a job, Send. Then `jobs.py open <resume> <page>` with the `JOBS_WINDOW` that the chat's process held. Prompts of a chat: Claude in print mode and a chat with three requests, 2026-12-28. | Apply: "/job-finder apply to job 4" in the box of a new Claude chat in the right side bar, the skill name marked as known, nothing sent, no tab opened, no file written in the window's folder or its settings. Before it, `jobs.py update` with the named folder brought a program that knows it up to date, 2 s to the words, no Marketplace call. A program from before that (0.51.10) did its full update instead (Marketplace, about 20 s) and got a program with no `app/chat_gate.py` => the words with the rules file's path, no skill. Sent: Claude read `AGENTS.md` and the skill files by full path and ran `uv run --directory "<root>" app/jobs.py ...`. `JOBS_WINDOW` = the extension host's process number in Claude's process. `jobs.py open`: both as tabs of that window in 0.8 s, the page in front. Two viewers for a PDF (VS Code's own `pdf-preview` and an add-on): `vscode.open` shows the notice "There are multiple default editors", which also covers the page tab => the viewer is named, and no notice shows. A missing hook file: Python ends with code 2, which Claude reads as "blocked" => the hook runs its file only when it is there. A chat with three requests: with the skill's `allowed-tools` alone 0, 2 and 2 permission questions; with its hook 0, 0 and 0 => the hook. Not measured: ChatGPT's approvals and Copilot's in such a window, a Mac, Windows without Git Bash. |
| ag | Setup and its form in the side view (`runSetupCommand`, `showSide`) | Windows 11 (10.0.26300), VS Code 1.151.1, 2026-12-28: a scratch VS Code (`JOBS_VSCODE_DIR`) with only the vsix built from the branch, `JOBS_DIR` = a folder that did not exist, uv on PATH, the window on another folder. Clicks on the screen: the icon, "Set up CEZ Job Finder", Claude, the form's button; then the demo search settings copied in. | One window all the time, no tab, nothing written in its folder. VS Code asks one question of its own, "Do you trust the publisher Anthropic?", the first time a profile gets that publisher's extension. After it: the program, the private folders and `.data/ai` in the new folder, the chat in the right side bar, the form in the side view. The button: `setup-form.json` saved, "/job-finder Set me up ..." in a new chat, nothing sent. Search settings and the first list written => the view shows Today. An extension test in the same VS Code: `getExtension` finds a new add-on 3 ms before the install command ends, and the command rejects where the publisher question is not answered with a yes. A setup that stopped leaves `.data/setup-running`, and the icon offers setup again. Not measured: a refused question on the screen, a Mac, a computer with no uv, ChatGPT and Copilot. |

### Today dashboard - what a click does

Buttons live inside the window only: no `vscode://` link handler (any web page or posting could
call one). Webview sends a button index, never words, links or paths; words come from
`.data/today.json`, each matched against `app/vscode/say.json` (shared w/ `today.py`, tested) or
the button is dropped. CSP `default-src 'none'`, nonce'd style + script, no remote loads. Yellow
only on buttons (owner rule).

| Button | Copilot | Claude | ChatGPT | AI unknown / not set |
|---|---|---|---|---|
| Say words ("Apply", "I sent it", ...) | `workbench.action.chat.open {query, isPartialQuery: true}`: words in the chat box, not sent | new chat in the sidebar, words typed in, not sent: `claude-vscode.editor.open(undefined, words, undefined, undefined, false, {programmatic: "honor-preferred-location"})`; chat shown before moves to Claude's session history; title "Opens a new chat with these words typed in - press Enter to start", then "New chat ready - press Enter" on the page + status bar (owner 2026-10-03, measured: [j](app-window/probes/j-claude-new-chat.json)). Pressed: button reads "Starting Claude…" (others "Opening the chat…"), greyed until done; still waiting after 400 ms => "Starting Claude - the first time takes a few seconds"; chat view opened at window start so it rarely shows (k). Only Claude 2.1.288 up to 2.2 w/ `claudeCode.preferredLocation: sidebar`; else copy words + `claude-vscode.sidebar.open` + line "Copied - click the chat box, paste (Cmd+V, or Ctrl+V off Mac), press Enter."; button reads "Copy: <words>" | copy + `chatgpt.openSidebar` + same line | copy + same line |
| I sent it / I heard back / It's closed; "..." menu on Waiting on you + Best jobs: Remove - no longer accepting applications / not interested (owner 2026-12-21; native popover) | no chat: `jobs.py status set N applied\|heard_back\|closed\|not_sending` run by the extension (user's click = their own record), folder moves. Job leaves the page + Jobs panel at the click (200 ms), save (~0.5 s) runs behind it, saves queue, no click refused; line "Job N marked as sent." + Undo for 10 s, last change only => row back, `status undo N --from STATE` (takes back only that state, log row dropped, folder back). List rebuilt once, 10 s after the last click (~7 s for ~800 jobs, measured 2026-12-21), never while they wait (owner 2026-12-21); save fails => row back, plain line + the chat words (owner 2026-10-04) | same | same | same |
| Job title (opens the posting) | one pane beside the page, mail-reader style (`today.readingPane`, #v): `workbench.action.browser.open` w/ `{url, openToSide}`, the stored link as is (http(s) only, no `reuseUrlFilter`); next click replaces the page shown unless the user focused it (form maybe started => kept); pane closed => Today full width; VS Code w/o that command (before 1.109) or the open fails => `vscode.env.openExternal` (system browser). [Links inside the window](#links-inside-the-window---what--why) | same | same | same |
| Company name | same as job title - http(s) website from the job search's company record (`app/companies.py`, cached 30 d); none on record => plain name, no link, no web search (owner 2026-10-03) | same | same | same |
| Open resume / Open folder | `vscode.open` / `revealInExplorer` - only paths under `My Jobs/`, `My Resume/`, `Guides/` that exist under the folder's real path | same | same | same |

Why a new chat for Claude, copy for ChatGPT: rows d, e (no command fills the chat shown w/o a new
one); owner 2026-10-03 picked a fresh Claude chat over copy-paste (row j).

Integrated Browser chat tools (`workbench.browser.enableChatTools`, plan-29g.1): left at VS Code's
default (on). Its own words (1.140): "chat agents can use browser tools to open and interact with
pages in the Integrated Browser". Reaches VS Code's own chat only = Copilot users (Claude +
ChatGPT windows run w/ `chat.disableAIFeatures` on). Kept on: the owner's pick (plan-29g.8) was to
fill applications inside the window, not to turn these off; turning them off stays the owner's call.
Copilot reads only tabs shared w/ it - what that sends is a privacy table row (plan-29g.13). Page
text stays data either way (AGENTS.md).

Owner checks by hand (scratch has no sign-ins):
- Copilot: click "Apply" => words sit in the chat box, nothing sent. owner: pending.
- Claude / ChatGPT: click => chat opens, the copied line shows, paste works, nothing sent; no new
  chat in the history list. owner: pending.
- "Never sent" by transcript count (no new file under `~/.claude/projects/<key>`,
  `~/.codex/sessions`, `workspaceStorage/*/chatSessions` after a click): owner: pending - needs a
  signed-in scratch.
- Look: tiles, cards in columns beside the chat, light + dark theme. owner: pending (preview).

## Phase 1 - what + why

Still stock VS Code, on the user's own install + subscriptions; only settings + page text change.

- Brand look: `workbench.colorCustomizations` per stock theme (`app/window/brand.py`), written to
  the workspace => only this folder's window changes, their own theme elsewhere untouched.
- Pages: `app/window/pages.css` (`markdown.styles`) - Literata (the site's face + weights: headings + bold
  600, quiet lines 500; the resume keeps Caladea), 68ch measure, list items as cards.
  Reads as one program's pages, not a code editor's Markdown preview. No remote loads.
- Today: job title = link to the posting, company = its website (none on record => plain name), "Open its
  resume" link text, never a bare 100-char URL; separate "Open the posting" dropped 2026-10-04
  (the title does it, less clutter); words to say as plain bold
  quoted words (code spans) - user reads + types them; real buttons + a dashboard Today = phase 2
  (owner 2026-10-03). "What you can say" list at the end, same words.
- START HERE leaves the file list once search settings exist (`files.exclude`, written at
  launch => gone from next launch, plan-ejf.1.18 for right after setup). First-run steps only.
- Documents, not code: `[yaml]` + `[markdown]` w/o line numbers, folding, guides, lightbulbs,
  minimap; terminal hidden on startup (Copilot's agent runs steps there). YAML schema underline
  + hover kept: a mistyped resume fact shows at once, not hours later at render.
- `jobs.py open`: `code <folder> <file>` like the launcher, no `-r` => opens in the Job Finder
  window, not the last-used one. Links: [Links inside the window](#links-inside-the-window---what--why).
- Employer text inert (`text.inert_md`): posting, Check before sending, Application answers,
  Follow-up, Today - no links, images or HTML from the employer. A hidden image can't tell them
  when the user looked; a link can't run a VS Code command. Our own posting link line kept.
- App-wide quiet keys (release notes, experiments, telemetry, walkthroughs; Windows: compact menu
  bar) in VS Code's user settings - only on a VS Code Job Finder installed (`.data/vscode-ours`,
  installers write it only when they download VS Code), or a settings file holding only Job
  Finder's own keys (installs before the marker). A developer's own VS Code stays byte for byte.

## Phase 2 - what + why

Owner pick 2026-10-03 (plan-ejf.1.10): own profile + local extension. Still stock VS Code on
the user's own install + subscriptions.

- Own profile "CEZ Job Finder" (`launch.ensure_profile`, #7): made on a cold start, folder tied
  to it => extensions installed there only (AI panel, pdf, yaml, ours), user's own VS Code
  elsewhere unchanged. Every `code` call carries `--profile`; what's missing goes in ONE batched
  install (#2: 3 s vs ~15 s one by one).
- Moving in (`launch.migrate_profile`, #8): Copilot model pick, zoom, text size copied once from
  the default profile; pick not found => `.data/profile-migrated` `model: not copied` =>
  `job-setup` re-says the pick-Sonnet line once (Copilot).
- Window extension from the Marketplace: outside a developer checkout `launch.missing_extensions` names its id and
  `launch.install_newest_window_extension` runs `code --install-extension <id> --force` (no pin, `INSTALL_BY_ID_TIMEOUT`;
  offline or failed => False, never raises; 0.7 s when current, #9; seconds offline: not measured). A developer
  checkout installs its own built vsix instead.
- Setup steps in JS (`app/vscode/install.js`, no `vscode` import: fs, download and exec come in as
  parameters): folder (`JOBS_DIR` or `~/jobs`; an empty or Job Finder folder, else refused), uv from
  PATH or `~/.local/bin` or the pinned release (sha256 checked before any file is written, system `tar`),
  the program copied from the extension's `program/` (an existing program stays, its next update
  swaps it) with the private folders and `.data/ai`, `uv sync`, the AI's chat extension (and a PDF viewer where
  `extension.pdfViewers` finds none) by VS Code itself into the profile of that window
  (`workbench.extensions.installExtension`; no chat stops setup, no viewer does not), `jobs.py desktop-icon`
  (`launch.create_desktop_icon`, also run by `install-windows.ps1`). The copy is JS, not `update.swap_in`:
  on Windows `venv-windows.ps1` must run before any Python, and it lives in the program.
- Setup starts in the extension, with no terminal step. Command `cezJobFinder.setup` ("CEZ Job Finder: Set up",
  in the palette) exists in every window where the add-on registers: not beside the retired add-on, where the palette hides it. In a window VS Code trusts (an empty one counts), outside a Job Finder
  folder, with no finished setup at the default folder (`install.jobsFolder`), the first activation in a VS Code
  profile shows one notice, "Set up CEZ Job Finder on this computer?" (Set up / Not now; `globalState`
  `start.SETUP_ASKED` is set before it shows, so never twice). The command: untrusted window => one plain line,
  nothing runs; setup finished before => the side view shows; else one
  pick list for the AI, its title the terms line of the install script, then `install.setUp` under
  `withProgress` (the plain line of each step), then the side view shows its form in the same window; a failure shows the failed step's `line`, and where setup kept their files when it moved some aside. Decisions are pure (`start.showSetupNotice`,
  `start.setupAction`, `start.setupPicks`), node-tested. Child processes: `execFile` capped at 280 s each
  (`SETUP_EXEC_LIMIT_MS`); the download is `https` only, follows redirects, 120 s for the whole file
  (`install.fetchBytes`, `SETUP_DOWNLOAD_LIMIT_MS`). A click on Install in the Extensions view is not measured
  (the run that built this had no desktop); a CLI install activates it (#10).
- Activity bar icon (`media/activity.svg`, one colour, because VS Code paints it as a mask; art:
  `desktop-icon.md`): its views show outside a Job Finder folder, on a computer that can run setup
  (`cezJobFinder.showIcon`), in a trusted window (`isWorkspaceTrusted`). A container with no shown view has no
  icon, so the Job Finder window, a Linux or remote window and an untrusted window show none (bundle read, row
  ad; a Job Finder window is not measured). One view shows at a time, by what the default folder holds
  (`setIconViewKeys`: read at activation, each time a view shows, each time the window gets the focus and after
  a run). No finished setup (a program, its environment and the private folders; `cezJobFinder.ready` off): the
  home view, a short text and the button "Set up CEZ Job Finder" (the setup command). Else the side view (owner
  2026-12-24: one click on the icon, no button before the list). Command `cezJobFinder.open` ("CEZ Job Finder:
  Open", palette) shows it too.
- Side view (`cezJobFinder.side`, a webview view kept while hidden, `showSide`): the setup form
  (`drawWelcome`) until the chat wrote the search settings, then the Today dashboard of the default folder, drawn by the same code as the page (`drawToday`) at the side bar's width (row ae). The
  folder's path comes from this computer (`install.jobsFolder`; home or `JOBS_DIR`), never from a page or a
  workspace. The click gate (`start.mayRunProgram`) takes that folder as the window's own (`ownFolder`); a page
  of it opened as an editor stays a page of another folder (`isWindowFolder`). The view is light or dark as its
  window, on the side bar's own background, with no look switch. It redraws when
  Today.md changes. A look at it starts no program: the list is as old as the last job check or start, and a
  program runs only from a click.
  - Status buttons save in place (`jobs.py status`, as on the page).
  - A job title or a company opens as a new tab in the editor area of the window that holds the view
    (`LINK_OVER`), and the side bar stays. That is VS Code's default place (`workbench.browser.newTabPlacement` =
    `activeGroup`; `sideGroup` or `window` sends it to a side group or a window of its own). It is a kept tab
    (VS Code: pinned), so it replaces no preview tab (bundle read VS Code 1.151.1). VS Code with no browser of
    its own (before 1.109) sends the link to the system browser.
  - That tab's sign-ins, site data and list of visited pages are not Job Finder's. With VS Code's default storage
    all local windows share them, and they stay after the add-on and Job Finder's folder are removed. `jobs.py
    clear-signins` does not reach them. The palette command "Browser: Clear Storage (Global)" removes them, for
    every page in that shared storage; with `workbench.browser.dataStorage` = `workspace` it is "Browser: Clear
    Storage (Workspace)" in that window. `status sent` reads no history of VS Code's browser.
  - That window's own chat can read the tab when the user shares it (VS Code's browser tools), without Job
    Finder's rules.
  - A site that does not work in a tab (Google sign-in): "Open in External Browser" in the "..." at the end of
    the page's address bar, or the command palette.
  - Not measured on screen: the tab's place, the side bar after the click, that menu item.
  - A resume and a guide open as tabs in the window that holds the view. "Folder" shows the job folder in the
    file manager.
  - A button with a task ("Apply") starts a chat in the window that holds the view, with the words typed in and not
    sent (`sayOnce`, `chat.chatWords`). "Ask Job Finder" does the same with no words. That chat's folder is the user's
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
    Job Finder's window.
  - The form's button works as a task button does: saved answers in `.data/setup-form.json`, words in the window's own
    chat. The form is drawn once, because a redraw empties it; a watcher on the search settings changes it to Today.
- Window extension `app/vscode/` (plain JS, no npm): public on the Marketplace, one version = extension + program.
  Not machine-local and not kept out of Settings Sync, so with Sync on VS Code can install it on the user's other
  computers (#5); there, outside a Job Finder folder, it shows its icon and offers setup one time. Each start asks the
  Marketplace for the newest build (Microsoft sees the extension name + VS Code's usual request headers, nothing of
  the user's); VS Code also checks on its own schedule, and an open side-view window changes to the copy that VS Code installed (#Own update). Declares
  `untrustedWorkspaces: limited` (#a): before trust it shows the pages as on disk + one plain line,
  and starts no child process, link watcher, pane watcher, link or tab attach (`start.mayRunProgram`,
  `extension.programUv`, `extension.refusal`); trust granted => they start (`onDidGrantWorkspaceTrust`). Before trust it
  still writes Job Finder's own notes in `.data` (`window-ready`, `window-running.json`, the welcome page's
  `setup-form.json`) and reads + deletes `.data/start-page`: they serve the start page, which works before trust.
  A page of another folder than the window's first one (`Today.md` / `START HERE.md` map by file name in every
  folder) shows one plain line and starts and writes nothing (`start.isOwnFolder`, `extension.showOtherFolder`).
  The default folder's pages are such pages in a window that shows the side view.
- Setup limits: the command says one plain line on Linux and in remote windows (`start.setupSupported`). A folder with other Job Finder files gets the repair question, then setup
  (it keeps the program there). `.venv` alone marks no Job Finder folder; OS litter alone is an
  empty folder. VS Code's own `code` is found from `vscode.env.appRoot` (`install.codeBinDir`), put on the child PATH,
  and linked into `~/.local/bin` on a Mac; a `.cmd` / `.bat` start needs a full path, because cmd.exe finds a bare name on the PATH but the script's own `%~dp0` is then the current folder, so it runs through `cmd.exe /d /s /c` with one quoted
  line (`install.spawnPlan`); Windows extracts with `System32/tar.exe`; a uv that answers `--version` is used as it is, as
  the install scripts do (no minimum version is measured; uv reads a lock file of a newer revision). The uv folder goes last on the PATH of the window's extension host and of its terminals (`extension.putUvOnPath`), so that a VS Code that was open before setup finds uv (row z). The `code.cmd` start by full path ran with the real `C:\Program Files\Microsoft VS Code\<commit>\resources\app\bin\code.cmd` (a path with a space, row z); a path with `&` or `(x86)` is measured only with a stand-in `.cmd` in such a folder.
- Start page (`start.js`, #h): launcher writes `.data/start-page`, extension opens that page as
  the window starts and deletes the marker - no 6 s wait, one `code` call. Opened from the Dock
  (no marker): extension runs `today --refresh` itself in a trusted folder, same as the launcher.
- Today = dashboard (`today.js`, #i): paper look like the install site (heading + rule, jobs split
  by rules; Next up removed, Waiting on you + Follow up folded until clicked - owner 2026-10-30), tiles, real buttons. Literata shipped in the vsix
  (`app/vscode/media/fonts`, OFL-literata.txt w/ it; `app/web/assets.py --only fonts` builds it): the site's face, so
  site and window read as one (owner 2026-10-08: "app font match the website", resume left in Caladea). Same
  optical size (18) + weight axis (400-700) as the site's file, its weights too (display bold, headings + controls
  600, quiet lines 500); wider Latin than the site's subset (names w/ ł č ş ệ; local, so no first-load budget,
  60 KB a file), italic w/ every weight (Guides set bold italic). `localResourceRoots` = that folder, CSP `font-src` =
  `cspSource` only, `@font-face` via `asWebviewUri` - w/o it the page fell back to Georgia. Data =
  `.data/today.json`, same model as `Today.md`; words from `say.json`, shared w/ the page. W/o
  the extension the folder's association drops => formatted `Today.md`, words to type.
- Opened w/o the Desktop icon (#n): launcher puts Job Finder's folder on VS Code's trusted list at
  each cold start (this folder only, never `security.workspace.trust.enabled` off; other entries
  kept; running VS Code => next cold start) => Dock, recent folders, File > Open come up with the AI
  panel + PDF viewer. Still untrusted (VS Code never cold-started by the launcher since): ours shows
  one plain line - open it from the Desktop icon - on Today (corner) + the welcome page (+ "Allow it here",
  VS Code's own trust page); a click runs nothing and says the same line.
  Today rebuilt when stale once the folder is trusted (#h3). A window opened without the launcher also updates the program when the extension carries a newer one (`extension.updateProgramWhenBehind`, trusted Job Finder folder only, one try per activation); the extension itself is updated by VS Code.
- No Outline + Timeline under the file list (#m): code-editor tells, hidden once in the profile's
  state at a cold start; the file list never hidden.
- Jobs panel above the file list (#o, owner 2026-10-04): same model + actions as Today (`jobs.js`
  over `today.model`, shared `doAction`), plus Applied from `My Jobs/2 Applied`. Opened once per
  folder (VS Code starts it collapsed); redraws on `.data/today.json` + `My Jobs/**` changes.
  Squeeze on the file list: owner visual check (plan-ejf.12.6).
- Loading splash (#p, #q, owner 2026-10-04): double-click showed nothing until Today drew - update +
  launch invisible, then VS Code's empty window until its extension host is up (3.9-7.1 s, #p).
  Nothing of ours paints inside VS Code before that => small native window outside it, started by
  the start script BEFORE update: Mac `app/install/splash-mac.js` (JXA via `osascript`, no deps; on
  screen in 0.5 s, #q), Windows `splash-windows.ps1` (PowerShell 5.1 + WinForms, run from a copy in
  `.data\` so update can swap `app\`). Icon, name, "Opening...", first-start hint, spinner; brand
  paper / desk colours by `.data/look`, else the computer's mode; floats above VS Code's window, no
  Dock / taskbar entry; Mac one never takes the keyboard (Windows: owner check). Closes on the
  ready signal `.data/window-ready`
  (newer than the splash's start): extension writes it once the start page is shown (or failed) +
  at Today's first draw; launcher only where the extension won't (VS Code already running, ours not
  installed at this version, `code` failed, any exception - never a `finally`: a cold launch returns
  before the window exists); start script when launch fails. Also closes on a click or after 45 s.
  No pid file / single instance: a reused pid would hide it for good. Extension also starts on
  `workspaceContains:app/jobs.py` (#p): page ~0.3 s sooner where the Jobs panel isn't drawn at start.
  `activate` registers the two page editors, the setup and open commands and the icon's views, then returns
  outside a Job Finder folder: no Jobs list (`cezJobFinder.inFolder`), file write or start page, at most the
  one setup notice, and no program without a click. A side view that shows watches the default folder's
  Today.md; its clicks write there (a status, a say request).
- Buttons put words in the chat, never send: Copilot fills its box; Claude + ChatGPT can't be
  filled w/o a new chat (#d, #e) => copy + open + one paste line. No `vscode://` handler.

- Welcome page (owner 2026-10-08, adversarial review of install -> first chat): START HERE
  read as a document - typing on it did nothing, a double-click opened the raw file
  (`markdown.preview.doubleClickToSwitchToEditor` now off), ChatGPT users were sent "left", setup
  then asked ~12 questions one by one. Now START HERE.md opens as `cezJobFinder.start` (custom
  editor, `today.welcome`), four steps: 1 sign in (their AI's line + Show me the chat + the AI-training
  question w/ its guide), 2 the resume - Choose my resume file or I don't have one yet (owner
  2026-10-08: "2 should be resume upload or no resume ... speed to get results"): the picked file
  goes straight to `resume-import prepare --file` (system picker; copied to My Resume/Original
  resume.<ext>, its text taken out here - a scan or Pages file said on the page, not minutes into
  setup; never read by the extension itself; resume details already made or no uv => plain copy),
  then the questions a resume answers (`from_resume`: job, career level, town, languages) read "You
  can skip this", 3 the rest of the form (`app/vscode/setup-form.json`, every field optional), 4 one
  yellow button named for what it does in their AI (`today.startLabel`: "Put my answers in Claude's chat", "Copy my answers for ChatGPT", "Send my answers to Copilot"; owner 2026-10-08) = answers to `.data/setup-form.json` + their answers in plain words
  into the chat by Today's say path ("Set me up with my answers: ..."; `setup.summary`, shown live
  above the button under "What goes in the chat" - owner 2026-10-08: a bare "Set me up" button +
  "set me up" in the chat box was "not clear or intuitive"); after, the page says where the words
  went + "Press Enter there to start". `job-setup` #0 reads the file, asks only what's missing, confirms the search in one
  question. Drawn once + `retainContextWhenHidden`: a redraw or a look at another tab wiped typed
  answers. Profile-pending + Restricted Mode lines on the page itself (corner pop-ups contradicted
  it); Today keeps the pop-up for profile-pending; its Restricted Mode line is a corner line on the page. Jobs panel before setup: one Start setup row opening this page (was
  "made at the next start"). W/o the extension: START HERE.md formatted, same steps in words.
- AI sign-in sites trusted (`launch.ensure_sign_in_sites_trusted`, cold start): VS Code's "Do you
  want Code to open the external website?" box asks for any link an add-on opens unless the site
  is on the app-wide list `http.linkProtectionTrustedDomains` (read in 1.140's
  workbench.desktop.main.js; product.json already trusts auth.openai.com + *.github.com; page links
  in a trusted folder never ask - `workbench.trustedDomains.promptInTrustedWorkspace` default off).
  Adds claude.ai, *.claude.ai, *.anthropic.com, chatgpt.com, *.chatgpt.com, *.openai.com,
  github.com, jobs.enrriquez.com; every entry kept; same store routing as folder trust (#n).

Owner checks still open (beyond the button checks above):
- Welcome page, each AI, signed out then signed in (plan-dsu.1): Start setup lands
  their answers in the chat (Claude new chat, Copilot box, ChatGPT copy + paste); Choose my resume
  file copies the file; Show me the chat reopens a closed panel; job-setup skips what the form
  answered. owner: pending.
- Claude sign-in after a cold start: no "open the external website?" box (plan-dsu.2). owner: pending.
- Windows: folder key + profile on a real Windows install (#1w). owner: pending.
- First cold launch on the live install: profile made, AI panel + sign-in carried over, Today
  dashboard opens. owner: pending (plan-ejf.1.17).
- ChatGPT: chat on the right at first start (#e: secondary sidebar) - START HERE + What you can
  ask still say "click its icon on the left". owner: pending.
- Windows loading splash (`app/install/splash-windows.ps1`, plan-ejf.13.5): written on a Mac, never
  run - source checks only (`test_splash_windows.py`). owner: pending (plan-ejf.13.8), on a real
  Windows install, VS Code closed first:
  1. Double-click the Desktop icon: splash on screen within ~1 s, in front, centred on the screen
     the pointer is on - icon, "CEZ Job Finder", moving bar, "Opening...", the hint line. Not
     minimized w/ the console (shortcut `WindowStyle` 7), no taskbar button of its own.
  2. It closes when Today / START HERE shows - not before the VS Code window, not seconds after.
  3. Start again w/ CEZ Job Finder already open: splash closes within a second or two.
  4. Click the splash while it waits: it closes; VS Code still opens.
  5. Look: `uv run app/jobs.py look dark`, start -> dark splash; `look light` -> paper; `look auto`
     -> follows Windows' app mode (Settings > Personalization > Colors).
  6. Cap: rename `uv.exe` away (launch fails) -> splash closes at once (the bat's ready signal);
     w/ VS Code never showing a page it closes itself after 45 s.
  7. Update day (a new `app/` comes down): start still works, no "file in use" - the splash runs
     from its copy `.data\splash-windows.ps1`.
  8. Installer's own PowerShell window (`install-windows.ps1` runs the bat at its end): window
     stays, nothing printed into it by the splash, prompt usable after.
  9. Console in the taskbar: gone once the splash closes (it shares the launcher's console).
  10. Smart App Control on (PowerShell in Constrained Language Mode): WinForms may be refused =>
      no splash, nothing printed, start unchanged. Say which.
  Also note: does the splash take the keyboard from the app in use (Mac one never does)?

## Window extension after an update - what + why

An open Job Finder window keeps the window extension it started with: a newly installed copy loads only in a
new window, and the Desktop icon on an open window only brings it forward. A window with the side view
changes to a newer copy by itself (#Own update). Owner 2026-10-05: 0.24
shipped, the window kept running 0.19 since the day before, links quietly opened in the browser.
- `jobs.py update` in a folder without `.git` installs the newest window extension by id, then swaps
  the `program/` folder of the installed extension into the folder (no `main.zip` download). The
  build lists the program files in `program-files.json` beside `program/`; `shipped(program)` hashes
  only those, so a stray file in `program/` neither changes the digest nor reaches the folder, and
  an extension without the list swaps nothing. The hashes must give the digest in `program-digest.json`:
  a copy with a changed or absent listed file, or with no digest file, swaps nothing, and `jobs.py doctor`
  names it (`update.copy_is_unusable`, read live, no state file; a copy with no list is an older build and
  is not named). The swap compares `shipped(program)` with `.data/program-files.json` in place and copies to `.data` staging
  only for a swap, so the installed extension stays whole. Install call failed => the installed
  extension's program still counts. A start with nothing to swap (measured 2026-12-22, 777 files
  from `git archive HEAD`, Windows): hash + compare 0.11 s, loading `launch` + `vscode_ext` 0.11 s,
  `launch.installed()` 0.001 s => 0.23 s after the install call. A `.git` folder pulls with git.
- A window opened w/o the Desktop icon (Dock, recent folders) runs no start script, and VS Code
  updates extensions by itself. `update.swap_in` writes `.data/program-digest` (sha256 of the swapped
  file set); the vsix carries the same digest of its `program/` as `program-digest.json`
  (`vscode_ext.build`). In a trusted Job Finder folder w/o `.git`, a digest that differs - or no
  digest file, an install from before it - makes the extension run `uv run app/jobs.py update` once
  (`start.programBehind`, behind `programUv`), then rebuild Today. One try per activation; a failure
  shows nothing and the window keeps the program that is there. A `.git` folder never does it.
- A window with the side view does the same at a task button, before the words go to the chat
  (`jobs.py update` with the extension's own program folder in `JOBS_CARRIED_PROGRAM`: no download, no install into Job Finder's
  profile). An extension that carries an older program than the folder has (`update.is_older`) changes nothing;
  its digest goes into `.data/update-skipped`, so that window does not ask again.
- `jobs.py update` runs the NEW program's `window-update` (the old process still holds the old
  modules): extensions into Job Finder's profile now, then one plain line when the open window is
  behind. No profile yet => nothing; the next launch makes it + installs there.
- The extension writes `.data/window-running.json` (version + extension host pid) as it starts; the
  launcher writes `.data/window-installed` once this release's copy is listed. `launch.window_behind`
  compares them (pid gone = window closed = not behind; no record = an extension before 0.25, behind
  only if a window came up this VS Code run). Can't tell => not behind: a wrong line costs more.
- Today shows the restart line under the date (quiet, never a button) and redraws when
  `window-installed` changes; never reloads itself - it would cut off a chat mid-answer.
- `jobs.py open` falling back to the browser, and `apply-form fill --in-window`, say the same line.
- Words: close its window, then open it again from the Desktop icon - measured enough (#u); no Quit
  menu needed.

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
  job just removed and turns the side view's key off, so VS Code closes the view. The shell disposes the old
  copy's subscriptions and activates the new copy, which turns the key on: VS Code opens the view through
  the new copy's provider (measured in a scratch window, 1.151.1, 2026-12-28). The shell looks when the
  list changes, when the window comes to the front, and at a fixed interval (`RETRY_EVERY_MS`).
- Only where the copy's `swappable()` holds: a window that shows the icon, with no setup running, no task
  on its way to the chat and no status click that still has its Undo. Job Finder's own window
  is excluded: its chat hand-off, its pane and an attached form hang on the copy that started.
- A window keeps the `contributes`, activation events and capabilities of the copy that it started. A newer
  copy that changes one of them (`selfupdate.WINDOW_KEEPS`) waits for a restart of the extensions.
- A newer copy that does not load leaves the old copy at work. A side view that does not close, or a copy
  that does not start, gives the place back, and that window does not try that version again.
- The shell itself changes only when the window restarts its extensions. A copy keeps this contract for the
  shells of older copies: entry file `extension.js`; exports `activate(context)` (may return a promise),
  `deactivate()`, `swappable()`, `release()` (resolves true when the copy holds no view); `package.json`
  `main` = `./shell.js`.
- The program in the Job Finder folder is not part of this. It updates at the start of the Job Finder
  window (#Window extension after an update).

## Links inside the window - what + why

Owner 2026-10-04 (plan-29g): "open browser within vscode instead of another window" => job links
open as a tab in the Job Finder window. Filling an application there: measured first (plan-29g.7),
owner decides (plan-29g.8).

VS Code's Integrated Browser (1.109+): any http(s) site, sign-ins, uploads. Bundle read, VS Code
1.140, adversarial review 2026-10-04; live probes #r (plan-29g.4), #s (plan-29g.10), #t (plan-29g.14).
- `workbench.action.browser.open` takes a url string or `{url, openToSide, reuseUrlFilter}`. Ours
  never passes `reuseUrlFilter`: a matching tab is re-navigated => a half-filled form wiped. Today /
  Jobs panel clicks pass `{url, openToSide}` (one pane beside the page, #v): the page shown is
  closed for the next only while the user never focused it - same reason. `jobs.py open` = a plain tab.
- Tab names (owner 2026-10-13: "the shorter the better"): job files as "12 resume" / "posting" /
  "check" / "letter" / "follow-up", "My resume" (no "Job": the kind word says it; own file icons
  dropped - resume + letter are both PDFs named after the person, an icon theme matches exact names only) (`workspace.tab_labels`: one rule per job number, VS
  Code's patterns can't read it from a folder name; rewritten when tailoring makes a folder). Web
  pages keep their title - nothing renames them - so every tab is a fixed 150-180 px, full name on
  hover; extra tabs scroll. Measured: unnamed, one resume tab took most of the row (folder path
  added to tell same-named files apart); a 50 / 130 px floor cut names to "Jo..." / "Job 2 res...".
- `workbench.action.browser.openExternal` sends the page shown to the system browser - an item in
  the tab toolbar's overflow menu (never call it a button).
- Only localhost links route there by themselves; `vscode.env.openExternal` still goes to the system
  browser => ours calls the command.
- `workbench.browser.dataStorage` default = `global` in a local window (partition `persist:vscode-browser`,
  shared by every VS Code window + profile, kept after uninstall), `workspace` in a remote one => `workspace` (window scope, so
  `app/workspace.py` COMMON): sign-ins + cookies for this folder only. Untrusted folder forces
  ephemeral (nothing kept; #r: cookie gone once the trust entry is removed). Kept at
  `<data>/User/workspaceStorage/<workspace id>/browserStorage`, profile or not (#s) - OUTSIDE the
  folder: deleting it leaves the sign-ins. `<data>` = `launch.vscode_paths`: Mac `~/Library/Application
  Support/Code`, Windows `%APPDATA%\Code` (Windows unmeasured). Removed by palette "Browser: Clear
  Storage (Workspace)" (`workbench.action.browser.clearWorkspaceStorage`; tab toolbar item hidden by
  default) - cookie gone, stays gone after a restart; dir + cache files stay (#s). The AI runs the
  same command through ours: `jobs.py clear-signins` (link folder, `{"do": "clear-signins"}`) - no
  dialog, works w/ no tab open; window closed => says so, exit 1 (#t). Removing the app = AGENTS.md
  "Remove CEZ Job Finder". Or delete
  `workspaceStorage/<id>` whose `workspace.json` names the folder. Site: privacy.html "Delete
  everything" + home "How do I remove it?". `workbench.browser.showInTitleBar:
  false`: its globe button is experiment-controlled.
- `file://` in a tab: VS Code serves files under trusted roots only (Copilot dirs, workspace folders
  when trusted) - but `--disable-workspace-trust` (launcher + `jobs.py` pass it) trusts every file.
  A web page still can't load, fetch or open one (#r): Chromium's http -> file block holds.
- Tab API: a browser tab's `input` is undefined => found by its label (page title), URL unreadable.
- Tabs sandboxed + context-isolated; links to other programs (`vscode://`) refused (permission
  `openExternal` has no category => false; #r: 0 of 4 ways reached a stand-in program). Chromium 150
  (Electron 43) vs Chrome 154; pages see `window.__vscode_helpers` + "Code/ Electron/" in the user
  agent (captcha scores may drop); a page can open more tabs in the window w/o a click (#r) - only a
  separate window needs a click within 1 s; `mailto:` does nothing.
  Navigation telemetry carries no URL.
- Google blocks Google-account sign-in in embedded browsers (since 2021) - untested here =>
  `jobs.py open --outside`.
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
    `/chrome`. Owner's is on => a scratch window's chat (owner's account) joins the owner's Chrome:
    probes never send a chat there.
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

How links get there:
- Today + Jobs panel (plan-29g.1): job title + company => `today.openLink` (`app/vscode/today.js`):
  http(s) only; command present => tab; missing or the open fails => system browser.
- `jobs.py open "<link>"` (plan-29g.2), how every AI shows a link: window running => one request
  `.data/open-link/<32 hex>.json` (`{url, t}`, written as `.tmp`, renamed in; `<32 hex>-<window id>.json` from a
  chat of a side view's window, which that window alone claims); extension's watcher
  claims it by rename (`.taken`) + opens a tab; jobs.py takes it back after 2 s + opens the system
  browser => whoever moves it first opens it, never twice. Requests over 10 s old deleted unseen,
  both sides. Prints "opened in the Job Finder window" / "opened in your browser" => the AI says
  where. `--outside` = system browser always. Not a file here + not http(s) => refused: a
  `vscode://` or script link from a posting's text never runs. No other local way in: VS Code's
  CLI server is remote-only, the start-page marker is read once, `vscode://` refused (+ any page
  could call it).
- `jobs.py open <file> <link>` (job-apply's handover): the files' tabs must be up before the link
  opens, or the file lands on top of the page (#w, #x). `code <file>` returns before its tab exists,
  so the window shows them itself: request `{do: "show-files", files, t}` (absolute paths, 8 at
  most), each opened in order (`vscode.open`, kept tab), answered in `<id>.done` once the last is
  up; only then the link goes (its own request, or the browser w/ `--outside`). Window from before
  0.38.0 (`window-running.json`), not claimed in 6 s, no answer in 15 s, or a file that goes to
  the computer's own app => `code` / that app as before.
- Workday stays in Chrome (Claude-in-Chrome extension); other fillers keep their own Chrome profile
  (`app/apply/browser.py`).
- Privacy: sign-ins + site data stay on this computer, in this folder's browser storage (AGENTS.md
  table, `Guides/Who sees what.md`); the site itself sees the visit, as in any browser.

Owner checks still open: a posting open inside the window looks + works right (plan-29g.5;
scratch screenshot from #r: `.data/probe-shots/r-posting-in-window.png`).

## Copilot's chat - pinned settings + what a dropped file becomes

Read 2026-10-06 in the VS Code docs + source (microsoft/vscode `a4a3dff`, main - stable can lag a
week; VS Code 1.140). Not measured in the window yet.

- **Harness.** VS Code chat runs a session on one of several harnesses: Local (built-in), Copilot
  (Agent Host, the Copilot CLI runtime), Claude, Codex. `chat.defaultToCopilotHarness` defaults
  to false and is experiment-controlled, so Microsoft can move a user to Copilot. The two read
  different instruction files (Local: `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md`;
  Copilot: `copilot-instructions.md` or `AGENTS.md`), and whether `chat.tools.terminal.autoApprove`
  applies under Copilot is undocumented. `app/workspace.py` pins Local (false). Microsoft says the
  Local agent "will be removed in a future release" - re-check each VS Code update.
- **Pause.** The agent asks "Continue?" once a turn reaches `chat.agent.maxRequests`: docs say 25,
  the source 50 or a per-plan experiment value (`chatAgentMaxRequestsFree` / `...Pro`). Pinned at
  150 (judgement: a whole tailoring or apply turn; a runaway still stops).
- **A file dragged into the chat (Local).** Every route - Finder / Explorer, VS Code's Explorer, Add
  Context - attaches a file reference. A text file arrives as its text; a PDF arrives whole as a
  document, to Claude and GPT-5+ models only (others drop it: "does not support PDF documents"),
  without its path; a Word file or any other binary arrives as a hex dump of its first ~128 bytes
  - no text, no path. Under the Copilot harness an attachment arrives as its absolute path. Hence
  `AGENTS.md` #User: drag it onto My Resume, not into the chat.
- **Autopilot** (a mode the user can pick) answers the ask-questions tool itself - it would invent a
  "Did you send it?" answer. The window opens chats in agent mode (`chat.newSession.defaultMode`) and never turns it on.

## Rejected

- Own Electron / Tauri shell: Claude, ChatGPT + Copilot chats exist only as VS Code extensions
  on the user's subscriptions - no shell can host them.
- `--user-data-dir` instance: every extension reinstalled, GitHub sign-in lost on Mac, every
  `code` call + sign-in callback must carry the flags, Dock still says "Code".
- VS Code Agents window (1.132): its extension allowlist excludes `anthropic.claude-code` +
  `openai.chatgpt`.
- Status bar hidden: Claude's item lives there.
- `workbench.editor.showTabs: none`: Claude's + ChatGPT's editor-title buttons go w/ the tabs.
- Zen mode: hides the chat.
- Activity bar hidden: ChatGPT's icon, Claude's sessions, + the only way back to the file list
  (resume drag onto My Resume).
- Problems / decorations off: loses the YAML red underline on a mistyped resume fact.
- `vscode://anthropic.claude-code/open` from a page: opens the chat as a tab over the page.
- `vscode://` handler for Today buttons: reachable from any web page or posting, not just ours.
- Filling Claude's / ChatGPT's chat from a button: only via a new chat (#d, #e) - breaks one chat.
- Opened w/o the icon: line only, no trust write (bead's first option): every Dock open would stay
  in Restricted Mode until the user clicked through VS Code's trust page - measured #n, trust write
  works on a cold start. Kept as the fallback when it hasn't run yet.
- `security.workspace.trust.enabled: false` (app-wide or in the folder's settings): trust off for
  every folder they open, not just Job Finder's; folder settings can't set it (1.140: application scope).
- Loading text inside VS Code before its extension host: every view that renders is an extension
  => nothing of ours can paint there. Splash lives outside VS Code instead.
- Notification at the double-click: fades after a few seconds, doesn't track loading.
- tkinter splash: Python's icon shows in the Dock next to ours.
- AppleScript applet progress window: frozen while the applet's `do shell script` blocks.
- Simple Browser (`simpleBrowser.show`) for job links: an iframe - sites that refuse framing (sign-in
  pages, many job sites) stay blank.
- `vscode://` handler for `jobs.py open`: any web page or posting could call it, not just the AI.
- Browser data `global` (VS Code's default): sign-ins shared w/ every VS Code window + profile, kept
  after uninstall. `workspace` instead.
- `reuseUrlFilter` on open: re-navigates a matching tab => a half-filled form wiped.
- Side view's task buttons handed to a Job Finder window: a second window for each task (owner 2026-12-28: "run from
  vscode side tab not open cez job finder custom window").
- Job Finder's folder added to the window, or to the AI's extra folders in its settings: a workspace folder shows in the
  Explorer, search and source control of the user's other work, and an AI setting holds for each chat they start.
- A Claude plugin or `permissions.allow` lines in `~/.claude/settings.json`: they hold in each chat of each folder. The
  skill's own hook holds only in a chat that called the skill (#af).
- The skill's `allowed-tools` line: Claude drops it after the first answer (#af).
- Rules for Codex (`~/.codex/rules`): a command that PowerShell wraps does not match them (#af).
- Side view's links in the user's own browser: the owner wants the page inside VS Code (2026-12-27).
- Side view's links in the reading pane (`LINK_BESIDE`): it splits the editor area of a window that holds the
  user's other work.
- Side view's list made again when it shows: a look at a panel would run the default folder's program, and the
  launcher's own rebuild would meet it at `today.lock`.
- Side view's resume through `openExternal`: the link VS Code builds from a file path breaks on a `#` in a
  folder name ("C# Developer"), and a file handed to the computer can start a program.
- `*` activation (start w/ every window): while the profile is pending ours lives in the default
  profile => would run in every folder they open. `workspaceContains:app/jobs.py` instead (#p); `onStartupFinished`
  stays (row 10 activates on it) and `activate` outside the folder only offers setup (no page, no list, no program).
