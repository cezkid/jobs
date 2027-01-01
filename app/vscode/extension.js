// CEZ Job Finder's side bar. Plain JS, no build step, no npm deps.
// Never reads files from app/ at runtime: Windows locks them during an update. All it needs is
// inside the vsix (app/vscode_ext.py builds it).
const vscode = require("vscode");
const childProcess = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const https = require("https");
const install = require("./install");
const start = require("./start");
const today = require("./today");
const say = require("./say.json");
const setup = require("./setup");
const setupForm = require("./setup-form.json");
const chat = require("./chat");
const trees = require("./trees");

function activate(context) {
  if (vscode.extensions.getExtension(start.RETIRED_EXTENSION_ID)) return;
  followWindowFolder(context);
  closeOldPages();
  offerSetup(context);
  if (!sideFolder) return;
  // the user trusts the folder of a window that was open before that
  context.subscriptions.push(vscode.workspace.onDidGrantWorkspaceTrust(() => {
    followWindowFolder(context);
    setIconViewKeys();
    lists.refreshAll();
    watchShowRequest(context);
  }));
  watchShowRequest(context);
}

function followWindowFolder(context) {
  const first = (vscode.workspace.workspaceFolders || [])[0];
  const isOwnWindow = !!first && first.uri.scheme === "file" && vscode.workspace.isTrusted
    && start.isJobFinder((rel) => fs.existsSync(path.join(first.uri.fsPath, rel)));
  sideFolder = !setupIsSupported() ? null : isOwnWindow ? first.uri.fsPath : defaultFolder();
  // a chat that this window started before a newer copy of the extension took over still asks it for files and links
  if (isOwnWindow || process.env[chat.WINDOW_ENV] === String(process.pid)) readySideWindow(context);
}

// tabs that VS Code brings back from a window of before the side view: nothing draws them now
function closeOldPages() {
  const old = vscode.window.tabGroups.all.flatMap((group) => group.tabs)
    .filter((tab) => tab.input instanceof vscode.TabInputCustom && tab.input.viewType.startsWith(start.OLD_PAGES));
  if (old.length) vscode.window.tabGroups.close(old, true).then(undefined, () => {});
}

const SHOW_TURN_MS = 1500;
let watchedFolder = null;

// the Desktop icon's request (app/launch.py show_side_tab): the window in front takes it at once, another one
// after its turn. The window that deletes the file shows the view
function watchShowRequest(context) {
  if (!sideFolder || watchedFolder === sideFolder || !fs.existsSync(path.join(sideFolder, ".data"))) return;
  watchedFolder = sideFolder;
  const file = path.join(sideFolder, start.SHOW_SIDE);
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(path.dirname(file)), path.basename(file)));
  const take = () => takeShowRequest().catch(() => {});
  context.subscriptions.push(watcher, watcher.onDidCreate(take), watcher.onDidChange(take));
  take();
  const dir = path.join(sideFolder, start.LINK_DIR);
  try { fs.mkdirSync(dir, { recursive: true }); } catch { return; }
  const requests = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(dir), `*-${start.FRONT_WINDOW}.json`));
  const show = (uri) => takeFrontRequest(uri.fsPath).catch(() => {});
  context.subscriptions.push(requests, requests.onDidCreate(show), requests.onDidChange(show));
}

// `jobs.py open` of a chat that no window said it belongs to (jobs.py show_pages): .md files only, for one window
async function takeFrontRequest(file) {
  if (!start.isLinkFile(path.basename(file), start.FRONT_WINDOW) || !mayRun(sideFolder) || !(requestOf(file).files || [""]).every(isPage)) return;
  if (!vscode.window.state.focused) await new Promise((ok) => setTimeout(ok, SHOW_TURN_MS));
  if (!released) await takeRequest(file);
}

async function takeShowRequest() {
  const file = sideFolder && path.join(sideFolder, start.SHOW_SIDE);
  const at = file ? mtime(file) : null;
  // a window whose folder is not trusted has no side view to show
  if (at === null || released || !vscode.workspace.isTrusted || !setIconViewKeys()) return;
  if (!vscode.window.state.focused) await new Promise((ok) => setTimeout(ok, SHOW_TURN_MS));
  try { fs.unlinkSync(file); } catch { return; }
  if (Date.now() - at <= start.SHOW_MAX_AGE_MS) await showSideView();
}

// every limit under the 300 s ceiling; install.js asks for more per step, so the lower one wins
const SETUP_EXEC_LIMIT_MS = 280 * 1000;
const SETUP_DOWNLOAD_LIMIT_MS = 120 * 1000;

let settingUp = false;

function defaultFolder() {
  return install.jobsFolder({ env: process.env, home: os.homedir() });
}

// setup ended in the side view's folder once, and none is at work there now
function sideFolderIsReady() {
  const folder = sideFolder || defaultFolder();
  return install.isStartable(fs, folder, process.platform) && start.isJobFinder((rel) => fs.existsSync(path.join(folder, rel)));
}

function setupIsSupported() {
  return start.setupSupported({ platform: process.platform, remoteName: vscode.env.remoteName });
}

// the lists under Today (trees.js), and what they borrow from here
let lists = null;

function listDesk(context) {
  return {
    folder: () => sideFolder, refusal, ai: currentAi, keeper: keeperOf, openLink, redrawToday, showSide: showSideView, pickResume,
    open: openPath, place: placeOf, canShow,
    say: (root, words, ui) => sayFromSide(root, words, { ...ui, context }),
    run: (root, args) => {
      const uv = programUv(root);
      return uv ? start.runJobs({ execFile: childProcess.execFile, uv, root, args }) : Promise.reject(new Error("no uv"));
    },
    // no search settings yet: the setup form asks for the resume, and saves it with the answers
    formShows: (root) => !fs.existsSync(path.join(root, start.SETTINGS)),
    takeResume: async (root, from) => {
      try { return await takeResume(root, from, undefined, FROM_LIST); } catch { return { error: RESUME_NOT_COPIED }; }
    },
  };
}

// folder of this VS Code's own `code`: the child programs need it on PATH (a Mac after a drag install)
function codeBinFolder() {
  return install.codeBinDir({ appRoot: vscode.env.appRoot, platform: process.platform, exists: fs.existsSync });
}

// the icon's view follows the folder: "Set up" until setup ended there, then Job Finder's own page
function setIconViewKeys() {
  if (released) return false;
  const ready = sideFolderIsReady();
  vscode.commands.executeCommand("setContext", start.READY_KEY, ready);
  return ready;
}

// the palette shows the command once it is registered here (package.json `when`), so never beside the retired extension;
// the notice shows once per profile, in a trusted window
function offerSetup(context) {
  context.subscriptions.push(vscode.commands.registerCommand(start.SETUP_COMMAND, () => runSetupCommand(context)));
  context.subscriptions.push(vscode.commands.registerCommand(start.OPEN_COMMAND, () => runSetupCommand(context)));
  // a view with no provider shows an error line
  const home = vscode.window.createTreeView(start.HOME_VIEW, { treeDataProvider: { getChildren: () => [], getTreeItem: (row) => row } });
  // setup can run from another window while this one is open: read again when the view shows and when the
  // user comes back to this window
  context.subscriptions.push(home, home.onDidChangeVisibility(() => setIconViewKeys()),
    vscode.window.onDidChangeWindowState((state) => {
      if (!state.focused) return;
      setIconViewKeys();
      watchShowRequest(context);
      takeShowRequest().catch(() => {});
    }));
  const fontDir = vscode.Uri.joinPath(context.extensionUri, ...today.FONT_DIR);
  // kept while hidden: a status line and its Undo outlive a look at another view
  context.subscriptions.push(vscode.window.registerWebviewViewProvider(start.SIDE_VIEW, { resolveWebviewView: (view) => showSide(view, fontDir, context) },
    { webviewOptions: { retainContextWhenHidden: true } }));
  lists = trees.register(context, listDesk(context));
  vscode.commands.executeCommand("setContext", "cezJobFinder.setupReady", true);
  const ready = setIconViewKeys();
  // a Linux or remote window cannot run setup: no icon there
  vscode.commands.executeCommand("setContext", start.SHOW_ICON_KEY, setupIsSupported());
  const show = start.showSetupNotice({ supported: setupIsSupported(), trusted: vscode.workspace.isTrusted,
    ready, asked: context.globalState.get(start.SETUP_ASKED) === true });
  if (!show) return;
  context.globalState.update(start.SETUP_ASKED, true);
  vscode.window.showInformationMessage(start.SETUP_NOTICE, start.SETUP_BUTTON, start.SETUP_LATER)
    .then((pick) => { if (pick === start.SETUP_BUTTON) runSetupCommand(context); }, () => {});
}

// runs only from a click (the command or the notice button), never from activation itself
function setupExec(command, args, { cwd, env, timeout, windowsVerbatimArguments }) {
  return new Promise((resolve) => {
    const limit = Math.min(timeout || SETUP_EXEC_LIMIT_MS, SETUP_EXEC_LIMIT_MS);
    childProcess.execFile(command, args, { cwd, env, timeout: limit, windowsHide: true, windowsVerbatimArguments }, (err, stdout) => {
      resolve({ code: err ? (typeof err.code === "number" ? err.code : 1) : 0, stdout: String(stdout || "") });
    });
  });
}

async function runSetupCommand(context) {
  // a click on this copy's notice after a newer copy took its place: that copy has the command now
  if (released) return vscode.commands.executeCommand(start.SETUP_COMMAND).then(undefined, () => {});
  const action = start.setupAction({ supported: setupIsSupported(), trusted: vscode.workspace.isTrusted, ready: sideFolderIsReady() });
  if (action === "unsupported") {
    vscode.window.showInformationMessage(start.SETUP_UNSUPPORTED_LINE);
    return;
  }
  if (action === "hold") {
    vscode.window.showInformationMessage(start.SETUP_UNTRUSTED_LINE);
    return;
  }
  if (action === "show") return showSideView();
  if (settingUp) return;
  settingUp = true;
  let shows = false;
  try {
    const env = process.env;
    const home = os.homedir();
    const dir = install.jobsFolder({ env, home });
    const platform = process.platform;
    const characterLine = install.folderCharacterLine(platform, dir);
    if (characterLine) {
      vscode.window.showErrorMessage(characterLine);
      return;
    }
    const codeBin = codeBinFolder();
    if (install.isJobFinderFolder(fs, dir)) {
      const go = await vscode.window.showInformationMessage(start.repairNotice(dir), { modal: true }, start.SETUP_BUTTON);
      if (go !== start.SETUP_BUTTON) return;
    }
    const picks = start.setupPicks(dir);
    const pick = await vscode.window.showQuickPick(picks.items, { title: picks.title, placeHolder: picks.placeHolder, ignoreFocusOut: true });
    if (!pick) return;
    const result = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: start.SETUP_TITLE }, (progress) =>
      install.setUp({
        ai: pick.ai, env, home, fs, codeBin, exec: setupExec, addExtension,
        programDir: path.join(context.extensionUri.fsPath, start.PROGRAM_FOLDER), programDigest: carriedDigest(),
        download: (url, { timeout }) => install.fetchBytes(https.get, url, { timeout: Math.min(timeout || SETUP_DOWNLOAD_LIMIT_MS, SETUP_DOWNLOAD_LIMIT_MS) }),
        say: (line) => progress.report({ message: line }),
      }));
    // not awaited: a person reads it later, or never
    const kept = result.replaced ? [install.SAY.filesKept(result.replaced)] : [];
    if (!result.ok) vscode.window.showErrorMessage([result.line, ...kept].join(" "));
    else if (kept.length) vscode.window.showInformationMessage(kept[0]);
    shows = result.ok;
  } finally {
    settingUp = false;
    setIconViewKeys();
  }
  if (!shows) return;
  watchShowRequest(context);
  await showSideView();
}

function showSideView() {
  return vscode.commands.executeCommand(`${start.SIDE_VIEW}.focus`).then(undefined, () => vscode.window.showInformationMessage(start.CLICK_ICON_LINE));
}

const ADDED_WAIT_MS = 20 * 1000;

// a chat or a viewer goes into the profile of this window, by VS Code itself. VS Code asks about a publisher that
// is new to it, and a no leaves nothing behind: rejects unless the extension is there after
async function addExtension(id) {
  const isHere = () => !!vscode.extensions.getExtension(id);
  if (isHere()) return;
  let sub = null;
  const added = new Promise((ok) => { sub = vscode.extensions.onDidChange(() => { if (isHere()) ok(); }); });
  try {
    await within(vscode.commands.executeCommand("workbench.extensions.installExtension", id), SETUP_EXEC_LIMIT_MS);
    if (!isHere()) await within(added, ADDED_WAIT_MS);
  } finally {
    sub.dispose();
  }
  if (!isHere()) throw new Error(`${id} is not here`);
}

// resolves with the promise, or once the time is over
async function within(promise, ms) {
  let timer = null;
  try {
    return await Promise.race([promise, new Promise((ok) => { timer = setTimeout(ok, ms); })]);
  } finally {
    clearTimeout(timer);
  }
}

// an install from before the side bar has its chat in another profile
async function addChatWhenMissing(ai) {
  const id = install.AI_EXTENSIONS[ai];
  if (!id) return;
  try {
    await addExtension(id);
  } catch {}
}

// the folder the side view draws: this window's own where that is a trusted Job Finder folder, else the default
// one of this computer (home, JOBS_DIR). null = this computer cannot run it
let sideFolder = null;

function isSideFolder(root) {
  return start.isOwnFolder({ root, first: sideFolder, platform: process.platform, realpath: fs.realpathSync });
}

function gateState(root) {
  return { trusted: vscode.workspace.isTrusted, jobFinder: start.isJobFinder((rel) => fs.existsSync(path.join(root, rel))), own: isSideFolder(root) };
}

function mayRun(root) {
  return start.mayRunProgram(gateState(root));
}

// the plain line a refused click shows, null when the click may go on
function refusal(root) {
  return start.refusalLine(gateState(root));
}

// uv, only where the folder's program may run: every child process starts behind this
function programUv(root) {
  return mayRun(root) ? findUv() : null;
}

// uv sits in ~/.local/bin after a setup, and a VS Code that started before it has no such PATH entry:
// terminals and the AI extensions' child processes get it here
function putUvOnPath(context) {
  const dir = start.uvFolderToAdd({ platform: process.platform, home: os.homedir(), envPath: process.env.PATH, exists: fs.existsSync });
  const collection = context.environmentVariableCollection;
  collection.persistent = false;
  collection.clear();
  if (!dir) return;
  collection.append("PATH", path.delimiter + dir);
  process.env.PATH = [process.env.PATH, dir].filter(Boolean).join(path.delimiter);
}

// A window with the side view, ready for a chat that runs Job Finder from another folder: uv on PATH, this
// window's id for `jobs.py open`, and the watcher that takes those requests. Safe to call again
let sideReady = false;

function readySideWindow(context) {
  if (sideReady || !sideFolder || !mayRun(sideFolder)) return;
  sideReady = true;
  putUvOnPath(context);
  process.env[chat.WINDOW_ENV] = String(process.pid);
  // Copilot's commands run in VS Code's terminals, which take their environment from this list
  context.environmentVariableCollection.replace(chat.WINDOW_ENV, String(process.pid));
  watchLinks(context, sideFolder);
}

// the skill that Claude's words call, written at a click. false = the words name the rules file instead: also
// where the update before a task left a program that has no hook for the skill
function writeChatSkill(root) {
  const file = chat.skillFile({ home: os.homedir(), configDir: process.env.CLAUDE_CONFIG_DIR });
  const text = chat.skillText({ root, platform: process.platform });
  if (!fs.existsSync(chat.gateFile(root))) return false;
  try {
    const now = fs.existsSync(file) ? fs.readFileSync(file, "utf8") : null;
    if (now === text) return true;
    if (!chat.mayReplaceSkill(now)) return false;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(`${file}.tmp`, text);
    fs.renameSync(`${file}.tmp`, file);
    return true;
  } catch {
    return false;
  }
}

const CARRIED_ENV = "JOBS_CARRIED_PROGRAM";

// of the program that this copy brings; "" in a checkout, which brings none
function carriedDigest() {
  try { return require("./program-digest.json").digest; } catch { return ""; }
}

// The extension that VS Code updated carries the newer program: a side view brings it in before a task. A failure
// leaves the program there as it is. Resolves once it is over.
// carried = the program folder of this copy, for an update with no download. It goes by the environment: an
// argument would let a chat's own approved command name any folder as the program
function updateProgramWhenBehind(root, carried = null, starting = () => {}) {
  const ours = carriedDigest();
  let recorded = "";
  try { recorded = fs.readFileSync(path.join(root, start.PROGRAM_DIGEST), "utf8"); } catch {}
  let skippedText = "";
  try { skippedText = fs.readFileSync(path.join(root, start.UPDATE_SKIPPED), "utf8"); } catch {}
  const skippedAt = mtime(path.join(root, start.UPDATE_SKIPPED));
  const editedSince = start.skippedFiles(skippedText).some((rel) => {
    const at = mtime(path.join(root, rel));
    return at === null || at > skippedAt;
  });
  const behind = start.programBehind({
    hasGit: fs.existsSync(path.join(root, ".git")), carried: ours, recorded,
    skipped: editedSince ? "" : start.heldBack(skippedText, ours, recorded),
  });
  const uv = behind && !refreshing ? programUv(root) : null;
  if (!uv) return Promise.resolve();
  refreshing = true;  // a Today rebuild asked meanwhile waits: it must not hold app/ files open under the swap
  starting();
  const env = carried ? { ...process.env, [CARRIED_ENV]: carried } : process.env;
  return new Promise((over) => childProcess.execFile(uv, ["run", "app/jobs.py", "update"], { cwd: root, env, windowsHide: true, timeout: 240000 }, () => {
    refreshing = false;
    over();
    const asked = refreshNext;
    refreshNext = null;
    refreshToday(root, (e) => {
      if (asked) asked.forEach((d) => d(e));
      redrawToday();
    });
  }));
}

// closing the window: VS Code waits for this, so a job just removed is saved
function deactivate() {
  return Promise.all([...keepers.values()].map((k) => k.saved()));
}

// The shell (shell.js) puts a newer copy in this one's place only while nothing hangs on this copy: a setup,
// answers half typed in the form, a task on its way, a click with its Undo, a question that a list asks
function swappable() {
  return sideFolder !== null && !released && !settingUp && !saying && formsOpen === 0 && gone.size === 0 && !(lists && lists.isBusy());
}

const sideViews = new Set();
let formsOpen = 0;
let released = false;
const RELEASE_WAIT_MS = 3000;
const RELEASE_POLL_MS = 20;

// VS Code closes the side view and the lists when their `when` key turns false, and opens them again through the
// provider registered by then (measured 1.151.1, 2026-12-28). Resolves true when this copy holds no view, else it stays at work.
async function release() {
  released = true;
  await deactivate();
  await vscode.commands.executeCommand("setContext", start.READY_KEY, false);
  const holdsView = () => sideViews.size > 0 || (lists !== null && lists.isShown());
  for (const end = Date.now() + RELEASE_WAIT_MS; holdsView() && Date.now() < end;) {
    await new Promise((ok) => setTimeout(ok, RELEASE_POLL_MS));
  }
  if (!holdsView()) return true;
  released = false;
  setIconViewKeys();
  return false;
}

function mtime(file) {
  try { return fs.statSync(file).mtimeMs; } catch { return null; }
}

// .data/today.json => today.model, files its buttons name checked; reason = why none (today.FALLBACK)
function readModel(root) {
  const at = (rel) => path.join(root, ...rel.split("/"));
  let m = null;
  let reason = "unreadable";
  try {
    if (start.isJobFinder((rel) => fs.existsSync(at(rel)))) {
      if (!fs.existsSync(at(today.DATA))) reason = "missing";
      else m = today.model(JSON.parse(fs.readFileSync(at(today.DATA), "utf8")), say);
    }
  } catch {}
  m = today.without(m, gone);
  if (refreshing) reason = "updating";
  // a file a button names may have moved since (job filed under another stage) => no button
  const cards = m ? [...m.sections.flatMap((s) => s.cards), ...(m.next && m.next.card ? [m.next.card] : [])] : [];
  for (const c of cards) {
    if (c.resume && !fs.existsSync(at(c.resume.path))) c.resume = null;
    if (c.folder && !fs.existsSync(at(c.folder.path))) c.folder = null;
  }
  return { m, reason };
}

// jobs acted on whose rebuilt list isn't in yet: off the page (today.statusKeeper, readModel)
const gone = new Set();
const keepers = new Map();
// a Today page's own status line, for each page that shows
const pageTells = new Set();

// status changes of one folder, from Today's buttons and from My Jobs alike: one queue, one Undo
// (today.statusKeeper), saved by `jobs.py status`. A change made in My Jobs is said in a message too, with its Undo
function keeperOf(root) {
  if (keepers.has(root)) return keepers.get(root);
  const keeper = today.statusKeeper({
    run: (args) => {
      const uv = programUv(root);
      return uv ? start.runJobs({ execFile: childProcess.execFile, uv, root, args }) : Promise.reject(new Error("no uv"));
    },
    refresh: (done) => refreshToday(root, (err) => { done(err); redrawToday(); }),
    tell: (text, how, inList) => {
      pageTells.forEach((tellPage) => tellPage(text, how));
      if (!inList) return;
      const { undo = false, leave = null, state = null } = how;
      vscode.window.showInformationMessage(text, ...(undo ? [UNDO_BUTTON] : [])).then((pick) => {
        if (pick === UNDO_BUTTON) keeper.undo(leave, state);
      }, () => {});
    },
    gone,
  });
  keepers.set(root, keeper);
  return keeper;
}

const UNDO_BUTTON = "Undo";

// the setup form until the chat wrote the search settings and the first job list, then Today. A button sends an
// index: what it does is looked up here, never taken from the page
function showSide(view, fontDir, context) {
  sideViews.add(view);
  const root = sideFolder;
  const fonts = pageFonts(view, fontDir);
  const has = (rel) => fs.existsSync(path.join(root, rel));
  let page = null;
  const draw = () => {
    // the chat still asks its questions between the two: the form stays until there is a list to show
    const isToday = has(start.SETTINGS) && (page === null || page.isToday || has(today.DATA));
    if (page && page.isToday === isToday) return;
    if (page) page.close();
    const closers = [];
    page = { isToday, close: () => closers.splice(0).forEach((run) => run()) };
    const panel = { webview: view.webview, onDidDispose: (run) => closers.push(run) };
    if (!isToday) {
      formsOpen += 1;
      closers.push(() => { formsOpen -= 1; });
      return drawWelcome(root, panel, fonts, context);
    }
    drawToday(root, panel, fonts, { page: vscode.Uri.file(path.join(root, start.TODAY)), context,
      whenShown: (shown) => view.onDidChangeVisibility(() => { if (view.visible) shown(); }) });
  };
  draw();
  // written after its data (app/today.py write)
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(root), start.TODAY));
  const subs = [watcher, watcher.onDidCreate(draw), watcher.onDidChange(draw), view.onDidChangeVisibility(() => {
    if (!view.visible) return;
    draw();
    setIconViewKeys();
  })];
  view.onDidDispose(() => {
    sideViews.delete(view);
    subs.forEach((sub) => sub.dispose());
    page.close();
  });
}

// panel = the view's webview + onDidDispose, for as long as this page is the one it shows
function drawToday(root, panel, fonts, { page, whenShown, context }) {
  let m = null;
  let closed = false;
  const draw = () => {
    if (closed) return;
    const nonce = crypto.randomBytes(16).toString("base64");
    let reason;
    ({ m, reason } = readModel(root));
    const ai = currentAi(root);
    panel.webview.html = m ? today.render(m, { mode: sayModeNow(root), ai, nonce, fonts,
      ready: chatWarm(ai), held: refusal(root) })
      : today.fallback({ nonce, reason, fonts });
  };
  // status buttons + the "..." menu: Undo in the page's status line
  const keeper = keeperOf(root);
  const tellPage = (text, how) => tell(panel, text, how);
  pageTells.add(tellPage);
  // fallback's Try again: rebuild the list (page redraws when it's rewritten), else just read it again
  const retry = () => {
    const refused = refusal(root);
    if (refused) return tell(panel, refused, { hold: true });
    const started = !refreshing && refreshToday(root, draw);
    draw();
    if (!started && !refreshing && !m) tell(panel, "Today's list is not ready. The next job check makes it again.");
  };
  draw();
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(root), start.TODAY));
  const subs = [
    watcher, watcher.onDidChange(draw), watcher.onDidCreate(draw),
    whenShown(draw),
    panel.webview.onDidReceiveMessage((msg) => act(root, page, m, msg, panel, retry, keeper, draw, context).catch(() => {})),
  ];
  todayDraws.add(draw);
  panel.onDidDispose(() => {
    closed = true;
    todayDraws.delete(draw);
    pageTells.delete(tellPage);
    subs.forEach((s) => s.dispose());
  });
}

// scripts on, fonts from the extension's media/fonts only => today.fontFaces input
function pageFonts(panel, fontDir) {
  panel.webview.options = { enableScripts: true, localResourceRoots: [fontDir] };
  const fonts = { source: panel.webview.cspSource, files: {} };
  for (const [style, file] of Object.entries(today.FONTS)) {
    fonts.files[style] = panel.webview.asWebviewUri(vscode.Uri.joinPath(fontDir, file)).toString();
  }
  return fonts;
}

// chat panel back on screen (closed once => VS Code keeps it closed). Never a new chat, never words
function showChat(root) {
  return today.showChat(currentAi(root), (command, ...args) => vscode.commands.executeCommand(command, ...args));
}

// answers saved earlier (.data/setup-form.json), {} when none or unreadable
function savedAnswers(root) {
  try {
    const raw = JSON.parse(fs.readFileSync(path.join(root, setup.ANSWERS), "utf8"));
    return raw && typeof raw === "object" ? raw : {};
  } catch {
    return {};
  }
}

// answers file rewritten whole: what the page sent (setup.clean) + the resume picked, if any
function saveAnswers(root, answers, resume) {
  const file = path.join(root, setup.ANSWERS);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(`${file}.tmp`, setup.answersFile(answers, { resume, now: Date.now() }));
  fs.renameSync(`${file}.tmp`, file);
}

// The picked resume goes to resume import's first step on this computer (app-window.md #The lists under Today),
// never read here or sent; no uv => copied into My Resume. {rel} = its path inside the folder
const RESUME_MAX_BYTES = 30 * 1024 * 1024;
const RESUME_NOT_COPIED = "CEZ Job Finder could not copy that file. Try again.";
const RESUME_UNREADABLE = "CEZ Job Finder could not read the text in that file. It is possibly a picture of a resume. Choose a PDF saved from Word or Google Docs";
// how each place that takes a resume says what to do next
const FROM_FORM = { choose: "choose that file here.", orElse: ", or click I do not have one yet. The chat can help." };
const FROM_LIST = { choose: "click + at the top of My Resume and choose it.", orElse: " with + at the top of My Resume." };

async function chooseResume(root, busy = () => {}) {
  const refused = refusal(root);
  if (refused) return { error: refused };
  const from = await pickResume();
  return from ? takeResume(root, from, busy, FROM_FORM) : { cancelled: true };
}

// path of the file the user picked, null when none
async function pickResume() {
  const picked = await vscode.window.showOpenDialog({
    canSelectMany: false, canSelectFolders: false, openLabel: "Use this resume", title: "Choose your resume",
    filters: { "Resume (PDF or Word)": setup.RESUME_KINDS },
  });
  return (picked && picked[0] && picked[0].fsPath) || null;
}

async function takeResume(root, from, busy = () => {}, place = FROM_FORM) {
  if (!setup.isResumeKind(from)) return { error: "That file is not a PDF or Word file. Choose a different file." };
  if (fs.statSync(from).size > RESUME_MAX_BYTES) return { error: "That file is too big for a resume. Choose a different PDF or Word file." };
  // the chat reads the newest file there, and a copy keeps the date of its source
  const asNewest = (rel) => {
    fs.utimesSync(path.join(root, ...rel.split("/")), new Date(), new Date());
    return { rel };
  };
  if (mayRun(root) && programUv(root)) {
    busy(true, "CEZ Job Finder reads your resume...");
    try {
      const got = await readResume(root, from, place);
      return got.rel ? asNewest(got.rel) : got;
    } finally {
      busy(false);
    }
  }
  const dir = path.join(root, setup.RESUME_DIR);
  fs.mkdirSync(dir, { recursive: true });
  if (path.dirname(path.resolve(from)) === path.resolve(dir)) return asNewest(`${setup.RESUME_DIR}/${path.basename(from)}`);
  const taken = new Set(fs.readdirSync(dir).map((n) => n.toLowerCase()));
  const name = setup.resumeName(path.basename(from), taken);
  fs.copyFileSync(from, path.join(dir, name), fs.constants.COPYFILE_EXCL);
  return asNewest(`${setup.RESUME_DIR}/${name}`);
}

// resume import's first step on the picked file; {rel} = where it put the copy (its own record), or
// {error} in plain words: its refusal line for a Pages / older Word file, else RESUME_UNREADABLE
function readResume(root, from, place) {
  return new Promise((done) => {
    const uv = programUv(root);
    const unreadable = { error: RESUME_UNREADABLE + place.orElse };
    if (!uv) return done(unreadable);
    // details on file = a re-import: `finish` asks before it changes them
    const again = fs.existsSync(path.join(root, setup.RESUME_DIR, setup.DETAILS)) ? ["--force"] : [];
    childProcess.execFile(uv, ["run", "app/jobs.py", "resume-import", "prepare", "--file", from, ...again],
      { cwd: root, windowsHide: true, timeout: 120000 }, (err, stdout, stderr) => {
        if (err) {
          const line = setup.readError(String(stderr || ""), path.basename(from), place.choose);
          return done(line ? { error: line } : unreadable);
        }
        try {
          const file = JSON.parse(fs.readFileSync(path.join(root, setup.SOURCE), "utf8")).file;
          const rel = path.relative(root, file).split(path.sep).join("/");
          if (!rel.startsWith(`${setup.RESUME_DIR}/`)) return done(unreadable);
          return done({ rel });
        } catch {
          return done(unreadable);
        }
      });
  });
}

// The setup form (setup-form.json) + the resume file, then the yellow button (today.startLabel) = answers saved to
// .data/setup-form.json + in plain words (setup.summary) into the chat; job-setup reads the file and asks what is missing
function drawWelcome(root, panel, fonts, context) {
  const at = (rel) => path.join(root, ...rel.split("/"));
  const saved = savedAnswers(root);
  let resume = typeof saved.resume === "string" && fs.existsSync(at(saved.resume)) ? saved.resume : null;
  // drawn once: a redraw would wipe what they typed (the panel stays alive while hidden)
  const ai = currentAi(root);
  // Copilot: its start button sends (today.say "send"); Claude + ChatGPT fill only (app-window.md #v)
  const mode = () => (ai === "copilot" ? "send" : sayModeNow(root));
  panel.webview.html = today.welcome({ mode: mode(), ai, nonce: crypto.randomBytes(16).toString("base64"), fonts,
    ready: chatWarm(ai), platform: process.platform, form: setupForm,
    saved: setup.clean(saved, setupForm), resume: resume ? path.basename(resume) : "" });
  const ui = {
    tell: (text, how) => tell(panel, text, how),
    busy: (on, label) => panel.webview.postMessage({ type: "busy", on, label }),
    keeper: null, context,
  };
  const act = async (msg) => {
    if (msg && msg.form && typeof msg.form === "object") {
      const answers = setup.clean(msg.form, setupForm);
      try {
        saveAnswers(root, answers, resume);
      } catch {
        ui.busy(false);
        return ui.tell("CEZ Job Finder could not save your answers on this computer. Click the button again.", { hold: true });
      }
      // the words rebuilt here from what was cleaned + saved, never the page's own text
      const words = setup.summary(answers, setupForm, resume ? path.basename(resume) : "");
      const lines = (how) => today.setupReady(how, process.platform);
      // the chat may be added on the way: how the words go in is read after that
      const ran = await sayFromSide(root, words, ui, lines, mode);
      // what really ran (send / fill / new / copy) => the page shows that next step where the button was
      if (ran) panel.webview.postMessage({ type: "started", mode: ran });
      return ran;
    }
    const index = msg && Number.isInteger(msg.action) ? msg.action : null;
    if (index === today.SHOW_CHAT) return showChat(root);
    if (index === today.CHOOSE_RESUME) {
      let got;
      try {
        got = await chooseResume(root, ui.busy);
      } catch {
        got = { error: `${RESUME_NOT_COPIED.replace(/\.$/, "")}, or click I do not have one yet. The chat asks for it later.` };
      }
      if (got.error) return ui.tell(got.error, { hold: true });
      if (!got.rel) return;
      resume = got.rel;
      // on file at once: "set me up" typed by hand (no button) still finds it
      try { saveAnswers(root, setup.clean(savedAnswers(root), setupForm), resume); } catch {}
      panel.webview.postMessage({ type: "resume", name: path.basename(resume) });
      return ui.tell(`CEZ Job Finder has read ${path.basename(resume)}. The copy is in My Resume, on this computer only.`);
    }
    const guide = today.WELCOME_GUIDES.find((g) => g.action === index);
    if (guide) return doAction(root, { type: "open", path: guide.path, how: "file" }, ui);
  };
  const subs = [panel.webview.onDidReceiveMessage((msg) => act(msg).catch(() => ui.busy(false)))];
  panel.onDidDispose(() => subs.forEach((s) => s.dispose()));
}

function currentAi(root) {
  try {
    return fs.readFileSync(path.join(root, start.AI_FILE), "utf8").trim().toLowerCase();
  } catch {
    return null;
  }
}

const todayDraws = new Set();

function redrawToday() {
  todayDraws.forEach((draw) => { try { draw(); } catch {} });
}

// status line on the page: clears after today.CLEAR_MS unless hold; done = pressed button's label;
// undo = an Undo button beside it, both gone after today.UNDO_MS
// leave / back = number of the job to take off the page / put back
function tell(panel, text, { done = null, hold = false, undo = false, leave = null, back = null } = {}) {
  panel.webview.postMessage({ type: "status", text, done, hold, undo, leave, back });
}

async function act(root, page, m, msg, panel, retry, keeper, draw, context) {
  if (msg && msg.undo === true) return keeper.undo();
  if (msg && msg.redraw === true) return draw();
  const index = msg && Number.isInteger(msg.action) ? msg.action : null;
  if (index === today.SHOW_PAGE) return showFile(page.fsPath);
  if (index === today.TRY_AGAIN) return retry();
  const ui = {
    tell: (text, how) => tell(panel, text, how),
    busy: (on, label) => panel.webview.postMessage({ type: "busy", on, label }),
    keeper, context,
  };
  if (index === today.ASK) return sayFromSide(root, "", ui, today.askLines(process.platform));
  const action = m && index != null ? m.actions[index] : null;
  if (action) return doAction(root, action, ui);
}

// VS Code's Integrated Browser (1.109+): a url string, never { reuseUrlFilter } - a matching tab
// would be re-navigated, wiping a half-filled form (app/docs/app-window.md)
const BROWSER_OPEN = "workbench.action.browser.open";

async function hasBrowser() {
  return (await vscode.commands.getCommands(true)).includes(BROWSER_OPEN);
}

// posting / company link => a tab in this window, system browser when VS Code has no browser.
// A string, not a Uri: passed on exactly as written (a Uri re-encodes it; a rebuilt link 404s)
function openLink(url) {
  return today.openLink(url, {
    hasBrowser,
    inWindow: (link) => vscode.commands.executeCommand(BROWSER_OPEN, link),
    external: (link) => vscode.env.openExternal(link),
  });
}

// the file manager marks its target in the folder above it: a file of the job folder shows that folder itself
function fileToMarkIn(folder) {
  try {
    const name = fs.readdirSync(folder).find((entry) => !entry.startsWith("."));
    return name ? path.join(folder, name) : folder;
  } catch {
    return folder;
  }
}

// `jobs.py open "<link>"` (every AI shows a link with it) => a tab here; `jobs.py open <file> <link>` => the files as
// tabs first (showFiles). Only the requests that carry this window's id. Requests that already wait as the window
// starts: fresh ones opened, leftovers deleted unseen
function watchLinks(context, root) {
  const dir = path.join(root, start.LINK_DIR);
  try {
    fs.mkdirSync(dir, { recursive: true });
  } catch {
    return;
  }
  // plain pattern on the folder itself: a non-recursive watcher, never cut by files.watcherExclude
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(dir), start.LINK_GLOB));
  const take = (uri) => takeLink(uri.fsPath).catch(() => {});
  context.subscriptions.push(watcher, watcher.onDidCreate(take), watcher.onDidChange(take));
  let names = [];
  try {
    names = fs.readdirSync(dir);
  } catch {}
  for (const name of names) if (isOwnRequest(name)) takeLink(path.join(dir, name)).catch(() => {});
}

function isOwnRequest(name) {
  return start.isLinkFile(name, String(process.pid));
}

const CLAIM_TRIES = 5;
const CLAIM_RETRY_MS = 50;
// what Windows answers while a scanner or the writer still holds the new file
const CLAIM_HELD = ["EBUSY", "EPERM", "EACCES"];

// a request file is claimed by its rename: one taker only. false = gone, or held past the tries
async function claim(file, taken) {
  for (let tries = CLAIM_TRIES; ; tries--) {
    try {
      fs.renameSync(file, taken);
      return true;
    } catch (e) {
      if (!tries || !CLAIM_HELD.includes(e && e.code)) return false;
      await new Promise((ok) => setTimeout(ok, CLAIM_RETRY_MS));
    }
  }
}

function requestOf(file) {
  try { return start.windowRequest(fs.readFileSync(file, "utf8"), Date.now()) || {}; } catch { return {}; }
}

// claim by rename: jobs.py deletes the same name when its wait ends => only one side opens it
async function takeLink(file) {
  if (!isOwnRequest(path.basename(file)) || !mayRun(path.dirname(path.dirname(path.dirname(file))))) return;
  // a link with no browser in this VS Code (before 1.109) => left alone: jobs.py opens the system browser
  // after its wait and says so
  if (!(await hasBrowser().catch(() => false)) && !requestOf(file).files) return;
  await takeRequest(file);
}

async function takeRequest(file) {
  const taken = `${file}.taken`;
  // not claimed = jobs.py took it back, or another event of ours already has it
  if (!(await claim(file, taken))) return;
  const req = requestOf(taken);
  try {
    fs.unlinkSync(taken);
  } catch {}
  if (req.files) return answer(file, await showFiles(req.files));
  if (req.url) await openLink(req.url);
}

// the editors for a PDF, VS Code's own first; none in a VS Code before its own one, with no extension for it
function pdfViewers() {
  const own = (ext) => Boolean((ext.packageJSON || {}).isBuiltin);
  return [...vscode.extensions.all].sort((a, b) => own(b) - own(a))
    .flatMap((ext) => ((ext.packageJSON || {}).contributes || {}).customEditors || [])
    .filter((editor) => (editor.selector || []).some((s) => /pdf/i.test(String(s.filenamePattern))))
    .map((editor) => editor.viewType);
}

const isPdf = (file) => /\.pdf$/i.test(file);
const isPage = (file) => /\.md$/i.test(file);

// a tab shows these as unreadable characters (jobs.py SYSTEM_APP_SUFFIXES)
const isWordFile = (file) => /\.(docx|docm|doc|rtf|odt|pages)$/i.test(file);

// false = the computer's own app opens it
const canShow = (file) => !isWordFile(file) && (!isPdf(file) || pdfViewers().length > 0);

// the kinds that a pattern of workbench.editorAssociations covers whole: *.md, **/*.md, *.{md,txt}; README.md = none
const kindsOf = (glob) => [...glob.toLowerCase().matchAll(/\*\.(?:\{([^}]*)\}|(\w+))/g)].flatMap(([, many, one]) => (many || one).split(","));

// null = VS Code's own choice, or the user's. VS Code shows a .md file as source text, and with two PDF viewers it
// asks which one: an editor is named for these two kinds
function editorFor(file) {
  const chosen = vscode.workspace.getConfiguration("workbench").get("editorAssociations") || {};
  if (Object.keys(chosen).flatMap(kindsOf).includes(path.extname(file).slice(1).toLowerCase())) return null;
  if (isPage(file)) return vscode.extensions.getExtension(start.PREVIEW_EXTENSION) ? start.PREVIEW_EDITOR : null;
  const viewers = isPdf(file) ? pdfViewers() : [];
  return viewers.length > 1 ? viewers[0] : null;
}

// a kept tab
function showFile(file) {
  const uri = vscode.Uri.file(file);
  const editor = editorFor(file);
  return editor ? vscode.commands.executeCommand("vscode.openWith", uri, editor, { preview: false })
    : vscode.commands.executeCommand("vscode.open", uri, { preview: false });
}

// `jobs.py open <file> <link>`: each file a kept tab, one after another. The answer goes out once the last tab
// shows: jobs.py opens the link after it, so the page is in front (#x)
async function showFiles(files) {
  const shown = [];
  for (const file of files) {
    if (!canShow(file)) continue;
    try {
      await showFile(file);
      shown.push(file);
    } catch {}
  }
  return { ok: shown.length === files.length, shown };
}

// <id>.done written whole: jobs.py reads it the moment the name appears
function answer(file, result) {
  const { temp, done, text } = start.answerFor(file, result);
  try {
    fs.writeFileSync(temp, text);
    fs.renameSync(temp, done);
  } catch {}
}

// The place of a checked path of the side view's folder, or null: its real place is inside that top folder of the
// real folder, so no link leads out of it. ui = { tell(text, how), moved (own line) }
function placeOf(root, rel, ui) {
  const parts = rel.split("/");
  const file = path.join(root, ...parts);
  let real;
  let top;
  try {
    real = fs.realpathSync(file);
    top = path.join(fs.realpathSync(root), parts[0]);
  } catch {
    ui.tell(ui.moved || "That file moved. The page updates at the next check.");
    return null;
  }
  if (real === top || real.startsWith(top + path.sep)) return file;
  ui.tell(CANT_OPEN);
  return null;
}

const CANT_OPEN = "CEZ Job Finder cannot open that file here. Look for it in its folder.";

// how: folder = the file manager with that folder open, mark = with that file marked, else a tab
function openPath(root, rel, how, ui) {
  const file = placeOf(root, rel, ui);
  if (!file) return undefined;
  // the window holds another folder: its Explorer has no row to reveal
  if (how === "folder") return vscode.commands.executeCommand("revealFileInOS", vscode.Uri.file(fileToMarkIn(file)));
  if (how === "mark") return vscode.commands.executeCommand("revealFileInOS", vscode.Uri.file(file));
  return canShow(file) ? showFile(file) : openOutside(root, file, ui);
}

// one action of today.model's list: the only place a click opens a link or file, records a status or puts
// words in the chat. ui = { tell(text, how), busy(on, label), keeper (today.statusKeeper), context }
async function doAction(root, action, ui) {
  if (action.type === "posting" || action.type === "company" || action.type === "open") {
    const refused = refusal(root);
    if (refused) return ui.tell(refused, { hold: true });
  }
  if (action.type === "posting") {
    const url = today.cleanUrl(action.url);
    if (url) await openLink(url);
    return;
  }
  if (action.type === "company") {
    const url = today.cleanSite(action.url);
    if (url) await openLink(url);
    return;
  }
  if (action.type === "open") {
    const rel = today.cleanPath(action.path);
    return rel ? openPath(root, rel, action.how, ui) : undefined;
  }
  if (action.type === "status") {
    const refused = refusal(root);
    if (refused) return ui.tell(refused, { hold: true });
    return ui.keeper.set(action.num, action.id, action.words);
  }
  if (action.type === "say") {
    if (!today.templateFor(action.words, today.templates(say))) return;
    return sayFromSide(root, action.words, ui);
  }
}

// a side view's task button: the chat of this window works in another folder, so its words bring the way to
// Job Finder's rules (chat.chatWords)
async function sayFromSide(root, words, ui, lines = null, mode = null) {
  const busy = saying || settingUp;
  const refused = busy ? today.STILL_OPENING : refusal(root);
  if (refused) {
    ui.busy(false);
    return ui.tell(refused, { hold: !busy });
  }
  saying = true;
  try {
    // the update can swap the program: a status click's save ends first
    if (ui.keeper) await ui.keeper.saved();
    const carried = path.join(ui.context.extensionUri.fsPath, start.PROGRAM_FOLDER);
    while (refreshing) await new Promise((ok) => setTimeout(ok, REFRESH_POLL_MS));
    await updateProgramWhenBehind(root, carried, () => {
      ui.busy(true, today.UPDATING);
      ui.tell(today.UPDATING_LINE, { hold: true });
    });
    readySideWindow(ui.context);
    const ai = currentAi(root);
    await addChatWhenMissing(ai);
    const typed = chat.chatWords({ ai, root, words, skill: ai === "claude" && writeChatSkill(root) });
    return await sayWords(root, words, ui.tell, ui.busy, lines, mode && mode(), typed);
  } catch {
    ui.tell(today.NOT_STARTED, { hold: true });
    return null;
  } finally {
    saying = false;
    ui.busy(false);
  }
}

const REFRESH_POLL_MS = 100;

// a file this window cannot show, in the computer's own app: `jobs.py open` builds a link that holds for every
// folder name
function openOutside(root, file, ui) {
  const uv = programUv(root);
  if (!uv) return ui.tell(refusal(root) || OPEN_FAILED, { hold: true });
  const env = { ...process.env, [chat.WINDOW_ENV]: String(process.pid) };
  childProcess.execFile(uv, ["run", "app/jobs.py", "open", "--outside", file], { cwd: root, env, windowsHide: true, timeout: 60000 },
    (err) => { if (err) ui.tell(OPEN_FAILED); });
}

const OPEN_FAILED = "CEZ Job Finder could not open that file. Look for it in its folder.";

function sayModeNow(root) {
  const claude = vscode.extensions.getExtension(today.CLAUDE_ID);
  return today.sayMode(currentAi(root), claude ? claude.packageJSON.version : null);
}

let saying = false;

// chat extension already running => "The chat opens", not "Claude starts"; Copilot's chat is built in.
// Not installed => the copy path, nothing starts
function chatWarm(ai) {
  const id = install.AI_EXTENSIONS[ai];
  if (!id) return true;
  const ext = vscode.extensions.getExtension(id);
  return !ext || ext.isActive;
}

// words into the chat, never sent (today.say); returns the mode that ran
async function sayWords(root, words, status, busy = () => {}, lines = null, how = null, typed = words) {
  const ai = currentAi(root);
  const mode = await today.say({
    ai, mode: how || sayModeNow(root), words, typed, platform: process.platform, status, busy, warm: chatWarm(ai), lines,
    exec: (command, ...args) => vscode.commands.executeCommand(command, ...args),
    copy: (text) => vscode.env.clipboard.writeText(text),
  });
  if (mode === "new") vscode.window.setStatusBarMessage(lines ? lines(mode).text : today.readyLine(mode, today.jobOf(words)), today.CLEAR_MS);
  return mode;
}

// true while a rebuild runs: the fallback says "being updated", not "couldn't be read"
let refreshing = false;
let refreshNext = null;  // asked for while one runs: that one may have read the list before the change

// rebuilds Today in the background; done() once it ends. false = couldn't start (no uv)
function findUv() {
  return start.uvCandidates({
    platform: process.platform, home: os.homedir(), userProfile: process.env.USERPROFILE, envPath: process.env.PATH,
  }).find((file) => fs.existsSync(file)) || null;
}

function refreshToday(root, done = () => {}) {
  const uv = programUv(root);
  if (!uv) {
    done(new Error("no uv"));
    return false;  // last page stays: still better than none
  }
  if (refreshing) {
    refreshNext = [...(refreshNext || []), done];
    return true;
  }
  refreshing = true;
  childProcess.execFile(uv, ["run", "app/jobs.py", "today", "--refresh"],
    { cwd: root, windowsHide: true, timeout: 120000 }, (err) => {
      refreshing = false;
      done(err);
      const asked = refreshNext;
      refreshNext = null;
      if (asked) refreshToday(root, (e) => asked.forEach((d) => d(e)));
    });
  return true;
}

module.exports = { activate, deactivate, swappable, release };
