// node --test app/vscode/test/*.test.js: extension.js against a fake `vscode`
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const childProcess = require("node:child_process");
const os = require("node:os");
const path = require("node:path");
const Module = require("node:module");
const start = require("../start");
const install = require("../install");
const today = require("../today");
const chat = require("../chat");
const views = require("../views");
const manifest = require("../package.json");

// a setup command that has not ended by now waits for a message nobody answers
const HELD_AFTER_MS = 2000;
const PDF_VIEWER = { packageJSON: { contributes: { customEditors: [{ viewType: "added.pdf", selector: [{ filenamePattern: "*.pdf" }] }] } } };
const quiet = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : quiet()), apply: () => quiet() });
const withFallback = (o) => new Proxy(o, { get: (t, k) => (k in t ? t[k] : quiet()) });
const seen = { commands: {}, views: [], contexts: [], messages: [], errors: [], bar: [], picks: [], fired: 0, shown: () => {}, trees: {}, focused: () => {}, providers: {}, ran: [], external: [], watchers: [], closed: [] };
let world = {};
const fake = withFallback({
  extensions: withFallback({
    getExtension: (id) => ((world.retiredListed && id === start.RETIRED_EXTENSION_ID) || (id === start.PREVIEW_EXTENSION && !world.pagesOff) ? { id }
      : id === today.CLAUDE_ID && world.claude ? { id, isActive: true, packageJSON: { version: world.claude } }
        : (world.added || []).includes(id) ? { id, isActive: true, packageJSON: { version: today.CLAUDE_TESTED.from.join(".") } } : undefined),
    onDidChange: () => ({ dispose() {} }),
    get all() { return world.viewers || [PDF_VIEWER]; },
  }),
  workspace: withFallback({
    get workspaceFolders() { return world.folders; },
    get isTrusted() { return world.trusted !== false; },
    onDidGrantWorkspaceTrust: (run) => { seen.trusts = run; return { dispose() {} }; },
    // a test fires the events itself: watcher.created(), watcher.changed()
    createFileSystemWatcher: (pattern) => {
      const watcher = withFallback({
        pattern, dispose() {},
        onDidCreate: (run) => { watcher.created = run; return { dispose() {} }; },
        onDidChange: (run) => { watcher.changed = run; return { dispose() {} }; },
        onDidDelete: () => ({ dispose() {} }),
      });
      seen.watchers.push(watcher);
      return watcher;
    },
  }),
  TreeItem: class { constructor(label, state) { Object.assign(this, { label, collapsibleState: state }); } },
  TreeItemCollapsibleState: { None: 0, Collapsed: 1 },
  ThemeIcon: class { constructor(id) { this.id = id; } },
  DataTransferItem: class { constructor(value) { this.value = value; } },
  EventEmitter: class { constructor() { this.fired = 0; this.event = () => ({ dispose() {} }); } fire() { this.fired += 1; seen.fired += 1; } dispose() {} },
  TabInputCustom: class { constructor(viewType) { this.viewType = viewType; } },
  RelativePattern: class { constructor(base, pattern) { Object.assign(this, { base, pattern }); } },
  commands: withFallback({
    registerCommand: (name, run) => { seen.commands[name] = run; return { dispose() {} }; },
    executeCommand: (name, ...args) => {
      if (name === "setContext") seen.contexts.push(args);
      else seen.ran.push([name, ...args]);
      if (name === "workbench.extensions.installExtension" && !world.refuses) world.added = [...(world.added || []), ...args];
      return Promise.resolve();
    },
  }),
  Uri: withFallback({ file: (fsPath) => ({ scheme: "file", fsPath, toString: () => `file:${fsPath}` }), joinPath: (base, ...parts) => ({ scheme: "file", fsPath: path.join(base.fsPath, ...parts) }) }),
  env: withFallback({ openExternal: (target) => { seen.external.push(target); return Promise.resolve(true); } }),
  window: withFallback({
    tabGroups: { get all() { return world.tabs || []; }, close: (tabs) => { seen.closed.push(...tabs); return Promise.resolve(true); } },
    get state() { return { focused: world.focused !== false }; },
    registerWebviewViewProvider: (id, provider) => { seen.providers[id] = provider; return { dispose() {} }; },
    onDidChangeWindowState: (run) => { seen.focused = run; return { dispose() {} }; },
    createTreeView: (id, options) => {
      seen.views.push(id);
      const tree = { visible: false, options, dispose() {}, onDidChangeVisibility: (run) => { tree.shown = run; return { dispose() {} }; } };
      seen.trees[id] = tree;
      if (id === start.HOME_VIEW) seen.shown = () => tree.shown({ visible: true });
      return tree;
    },
    setStatusBarMessage: (text) => { seen.bar.push(text); return { dispose() {} }; },
    showOpenDialog: () => Promise.resolve(world.file ? [{ fsPath: world.file }] : undefined),
    showInformationMessage: (text, ...rest) => { seen.messages.push([text, ...rest]); return world.answer(text); },
    showErrorMessage: (text, ...rest) => { seen.errors.push([text, ...rest]); return Promise.resolve(); },
    showQuickPick: (items, options) => {
      seen.picks.push([options && options.title, items.map((i) => i.label)]);
      return Promise.resolve(typeof world.pick === "function" ? world.pick(items) : world.pick);
    },
    withProgress: async (options, run) => run({ report() {} }),
  }),
});
const load = Module._load;
Module._load = function (request, ...rest) { return request === "vscode" ? fake : load.call(this, request, ...rest); };
const extension = require("../extension");

function activate(t, state) {
  world = state;
  Object.assign(seen, { trees: {}, bar: [], picks: [], fired: 0, commands: {}, views: [], contexts: [], messages: [], errors: [], providers: {}, ran: [], external: [], watchers: [], closed: [] });
  t.mock.method(start, "showSetupNotice", () => false);
  extension.activate(withFallback({ subscriptions: [], extension: { packageJSON: manifest }, extensionUri: { fsPath: "." }, globalState: { get: () => undefined, update: () => Promise.resolve() } }));
}

test("the palette shows the setup entry only where its command is registered", (t) => {
  const entry = manifest.contributes.menus.commandPalette.find((m) => m.command === start.SETUP_COMMAND) || {};
  assert.ok(entry.when && entry.when !== "false", "the manifest hides or shows the entry by a context key");
  activate(t, { retiredListed: true });
  assert.deepStrictEqual([seen.commands, seen.contexts], [{}, []]);
  activate(t, { retiredListed: false });
  assert.ok(start.SETUP_COMMAND in seen.commands);
  assert.ok(seen.contexts.some(([key, value]) => key === entry.when && value === true), JSON.stringify(seen.contexts));
});

function setUpGives(t, result) {
  t.mock.method(start, "setupSupported", () => true);
  t.mock.method(start, "setupAction", () => "setup");
  t.mock.method(install, "jobsFolder", () => path.join(os.tmpdir(), "no-job-finder-folder-here"));
  t.mock.method(install, "folderCharacterLine", () => null);
  t.mock.method(install, "isJobFinderFolder", () => false);
  t.mock.method(install, "codeBinDir", () => null);
  t.mock.method(install, "setUp", async () => result);
}

test("setup says in one message where it kept the user's files, and does not wait for it", async (t) => {
  const kept = install.SAY.filesKept("the kept folder");
  setUpGives(t, { ok: true, replaced: "the kept folder" });
  // the message is never answered: a person reads it later, or never
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: (text) => (text.startsWith(kept) ? new Promise(() => {}) : Promise.resolve()) });
  let limit;
  const held = new Promise((resolve) => { limit = setTimeout(resolve, HELD_AFTER_MS, "held"); });
  const outcome = await Promise.race([seen.commands[start.SETUP_COMMAND](), held]);
  clearTimeout(limit);
  assert.notStrictEqual(outcome, "held", "the setup command waits for an answer to the message");
  assert.deepStrictEqual([seen.messages, seen.errors], [[[kept]], []]);
});

test("a setup that fails says in one message what failed and where it kept the user's files", async (t) => {
  setUpGives(t, { ok: false, step: "environment", line: install.FAIL.ready, replaced: "the kept folder" });
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  await seen.commands[start.SETUP_COMMAND]();
  assert.deepStrictEqual([seen.messages, seen.errors], [[], [[`${install.FAIL.ready} ${install.SAY.filesKept("the kept folder")}`]]]);
});

// the value the window holds last for a context key, undefined when never set
const context = (key) => seen.contexts.filter(([name]) => name === key).map(([, value]) => value).pop();

function onThisComputer(t, installed, folder = path.join(os.tmpdir(), "no-job-finder-folder-here")) {
  t.mock.method(start, "setupSupported", () => true);
  t.mock.method(install, "jobsFolder", () => folder);
  t.mock.method(install, "isStartable", () => installed.value);
  t.mock.method(install, "folderCharacterLine", () => null);
  t.mock.method(install, "isJobFinderFolder", () => false);
  t.mock.method(install, "codeBinDir", () => null);
  t.mock.method(install, "childEnv", () => ({}));
}

const SHOW_SIDE = `${start.SIDE_VIEW}.focus`;

test("the open and the setup command show the side view where setup ended before, with no question", async (t) => {
  onThisComputer(t, { value: true }, jobFinderFolder(t, { settings: false }).folder);
  const setUp = t.mock.method(install, "setUp", async () => ({ ok: true }));
  activate(t, { retiredListed: false, answer: () => Promise.resolve() });
  for (const command of [start.OPEN_COMMAND, start.SETUP_COMMAND]) {
    seen.ran = [];
    await seen.commands[command]();
    assert.deepStrictEqual([seen.ran, seen.messages, setUp.mock.callCount()], [[[SHOW_SIDE]], [], 0], command);
  }
});

test("setup ends in the side view of the window that ran it, with the chat and no other window", async (t) => {
  const installed = { value: false };
  onThisComputer(t, installed, jobFinderFolder(t, { settings: false }).folder);
  const setUp = t.mock.method(install, "setUp", async (opts) => {
    await opts.addExtension("example.chat");
    installed.value = true;
    return { ok: true };
  });
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  assert.strictEqual(context(start.READY_KEY), false);
  seen.ran = [];
  await seen.commands[start.OPEN_COMMAND]();
  assert.strictEqual(context(start.READY_KEY), true, "the view did not change after setup ended");
  assert.deepStrictEqual(seen.ran, [["workbench.extensions.installExtension", "example.chat"], [SHOW_SIDE]]);
});

test("the activity bar view shows in every window of a computer that can run setup", (t) => {
  onThisComputer(t, { value: true });
  activate(t, { retiredListed: false });
  assert.deepStrictEqual([seen.views, context(start.SHOW_ICON_KEY), context(start.READY_KEY)],
    [[start.HOME_VIEW, ...Object.values(views.VIEWS)], true, false], "a program with no private folders is a setup that did not end");
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "job-finder-"));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  for (const name of [".data", "My Resume"]) fs.mkdirSync(path.join(folder, name));
  activate(t, { retiredListed: false, trusted: false, folders: [{ uri: { scheme: "file", fsPath: folder } }] });
  assert.strictEqual(context(start.SHOW_ICON_KEY), true, "a window on the Job Finder folder has no icon");
  t.mock.method(start, "setupSupported", () => false);
  activate(t, { retiredListed: false });
  assert.strictEqual(context(start.SHOW_ICON_KEY), false, "a Linux or remote window shows the icon");
});

test("the manifest names the view, its keys and the open command as the code does", () => {
  const { views: shown, viewsWelcome, commands, menus } = manifest.contributes;
  const view = Object.values(shown).flat().find((v) => v.id === start.HOME_VIEW) || {};
  const keys = (when) => String(when).split(" && ");
  assert.ok(keys(view.when).includes(start.SHOW_ICON_KEY), view.when);
  assert.deepStrictEqual(viewsWelcome.filter((w) => w.contents.includes(`(command:${start.SETUP_COMMAND})`)).map((w) => w.view), [start.HOME_VIEW]);
  assert.ok(commands.some((c) => c.command === start.OPEN_COMMAND));
  const entry = menus.commandPalette.find((m) => m.command === start.OPEN_COMMAND) || {};
  assert.deepStrictEqual(keys(entry.when).sort(), [start.SHOW_ICON_KEY, start.READY_KEY].sort());
});

test("the side view takes the place of the setup offer after setup ran from another window", (t) => {
  const installed = { value: false };
  onThisComputer(t, installed, jobFinderFolder(t, { settings: false }).folder);
  activate(t, { retiredListed: false });
  assert.strictEqual(context(start.READY_KEY), false);
  installed.value = true;
  seen.shown();
  assert.strictEqual(context(start.READY_KEY), true);
});

test("the open command starts nothing in a window that is not trusted", async (t) => {
  onThisComputer(t, { value: false });
  const setUp = t.mock.method(install, "setUp", async () => ({ ok: true }));
  activate(t, { retiredListed: false, trusted: false, answer: () => Promise.resolve() });
  await seen.commands[start.OPEN_COMMAND]();
  assert.deepStrictEqual([setUp.mock.callCount(), seen.messages], [0, [[start.SETUP_UNTRUSTED_LINE]]]);
});

test("the open command asks before it sets up in a folder that holds Job Finder files", async (t) => {
  onThisComputer(t, { value: false });
  t.mock.method(install, "isJobFinderFolder", () => true);
  const setUp = t.mock.method(install, "setUp", async () => ({ ok: true }));
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  await seen.commands[start.OPEN_COMMAND]();
  assert.deepStrictEqual([setUp.mock.callCount(), seen.messages.map(([text]) => text)],
    [0, [start.repairNotice(install.jobsFolder())]]);
});

test("the view still offers setup after a setup that failed", async (t) => {
  onThisComputer(t, { value: false });
  t.mock.method(install, "setUp", async () => ({ ok: false, step: "environment", line: install.FAIL.ready }));
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  await seen.commands[start.OPEN_COMMAND]();
  assert.deepStrictEqual([seen.errors.length, context(start.READY_KEY)], [1, false]);
});

test("a chat that VS Code did not add is a failed setup, also where VS Code reports no error", async (t) => {
  onThisComputer(t, { value: false });
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let refused = null;
  t.mock.method(install, "setUp", async (opts) => {
    const adding = opts.addExtension("example.chat").catch((e) => { refused = e; });
    await turns(A_FEW);
    t.mock.timers.tick(60 * 1000);
    await adding;
    return { ok: false, step: "extensions", line: install.FAIL.chat };
  });
  activate(t, { retiredListed: false, refuses: true, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  await seen.commands[start.OPEN_COMMAND]();
  assert.match(String(refused), /example\.chat/);
});

test("a task adds the chat that this window has not, then types into it", async (t) => {
  const { folder } = jobFinderFolder(t, { ai: "claude" });
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => []);
  chatWindowIsLeftClean(t);
  freshCopy(t, { retiredListed: false });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  seen.ran = [];
  await applyIn(view);
  const names = seen.ran.map(([name]) => name);
  assert.deepStrictEqual(names.slice(0, 2), ["workbench.extensions.installExtension", today.CLAUDE_NEW_CHAT], JSON.stringify(seen.ran));
});

const say = require("../say.json");

const RESUME = "My Jobs/1 To apply/12 - Example Co/Your_Name_Resume.pdf";
const NOT_A_RESUME = "My Jobs/1 To apply/13 - Example Co/start-me.cmd";
const GUIDE = "Guides/Who sees what.md";
const LIST = {
  version: 1, date: "Tuesday, September 29", progress: "", tiles: [], todo: [], empty: null, examples: [],
  sections: [{ id: "waiting", title: "Waiting on you", note: null, more: null, guide: { title: "Who sees what", path: GUIDE }, cards: [{
    num: 12, title: "Financial Analyst", company: "Example Co", company_url: "https://example.com/", detail: "Ready to send", url: "https://jobs.example.com/a?x=1",
    resume: RESUME, folder: "My Jobs/1 To apply/12 - Example Co", say: ["apply to job 12", "I sent job 12"] }, {
    num: 13, title: "Budget Analyst", company: "Example Co", detail: "Ready to send", resume: NOT_A_RESUME, say: [] }] }],
};
const SETTINGS = "My Settings/Search settings.yml";

// a Job Finder folder with a list to draw; ai = whose chat its window fills
function jobFinderFolder(t, { settings = true, ai = "copilot" } = {}) {
  const folder = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "job-finder-")));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  const put = (rel, text = "") => {
    const file = path.join(folder, ...rel.split("/"));
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, text);
  };
  put("My Resume/Resume details.yml");
  put(".data/ai", ai);
  if (settings) put(".data/today.json", JSON.stringify(LIST));
  put("Today.md", "Today");
  put(RESUME);
  put(NOT_A_RESUME);
  put(GUIDE);
  if (settings) put(SETTINGS);
  return { folder, put };
}

function sideView() {
  const view = {
    visible: true, posted: [], click: null, shown: null,
    webview: {
      html: "", cspSource: "", asWebviewUri: () => "font:x",
      postMessage: (msg) => { view.posted.push(msg); return Promise.resolve(true); },
      onDidReceiveMessage: (run) => { view.click = run; return { dispose() {} }; },
    },
    onDidChangeVisibility: (run) => { view.shown = run; return { dispose() {} }; },
    onDidDispose: () => ({ dispose() {} }),
  };
  return view;
}

test("the side view shows the setup form until the search settings are there, then Today", async (t) => {
  const { folder, put } = jobFinderFolder(t, { settings: false });
  const installed = { value: true };
  onThisComputer(t, installed, folder);
  t.mock.method(start, "uvCandidates", () => []);
  chatWindowIsLeftClean(t);
  const extensionCopy = freshCopy(t, { retiredListed: false });
  assert.strictEqual(context(start.READY_KEY), true);
  const view = sideView();
  const listeners = new Set();
  view.webview.onDidReceiveMessage = (run) => { listeners.add(run); return { dispose: () => listeners.delete(run) }; };
  const click = (msg) => Promise.all([...listeners].map((run) => run(msg)));
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  assert.match(view.webview.html, /Welcome to CEZ Job Finder/);
  const form = view.webview.html;
  // the form is drawn once: a look at another view keeps what the user typed
  view.shown();
  assert.strictEqual(view.webview.html, form);
  seen.ran = [];
  await click({ form: {} });
  const typed = seen.ran.filter(([name]) => name === "workbench.action.chat.open").map(([, arg]) => arg.query);
  assert.ok(typed.length === 1 && typed[0].includes(chat.rulesFile(folder)), JSON.stringify(seen.ran));
  assert.ok(view.posted.some((msg) => msg.type === "started"), JSON.stringify(view.posted));
  // the chat wrote the settings, and still asks its questions
  put(SETTINGS);
  view.shown();
  assert.strictEqual(view.webview.html, form, "a page with no list took the place of the form");
  assert.strictEqual(extensionCopy.swappable(), false, "a newer copy would empty the form");
  put(".data/today.json", JSON.stringify(LIST));
  seen.watchers.find((w) => w.pattern.pattern === start.TODAY).changed();
  assert.strictEqual(extensionCopy.swappable(), true);
  assert.match(view.webview.html, /Job 12/);
  assert.strictEqual(listeners.size, 1, "the form answered a click behind Today");
  installed.value = false;
  seen.shown();
  assert.strictEqual(context(start.READY_KEY), false, "a folder with no program has no list to trust");
  installed.value = true;
  fs.rmSync(path.join(folder, ".data"), { recursive: true });
  seen.shown();
  assert.strictEqual(context(start.READY_KEY), false, "a folder that is not Job Finder's got the side view");
});

test("the manifest shows the home view or the side view, never both, and names them as the code does", () => {
  const all = Object.values(manifest.contributes.views).flat();
  const keys = (id) => String((all.find((v) => v.id === id) || {}).when).split(" && ").sort();
  const shared = [start.SHOW_ICON_KEY, "isWorkspaceTrusted"];
  assert.deepStrictEqual(keys(start.HOME_VIEW), [...shared, `!${start.READY_KEY}`].sort());
  assert.deepStrictEqual(keys(start.SIDE_VIEW), [...shared, start.READY_KEY].sort());
  assert.strictEqual(all.find((v) => v.id === start.SIDE_VIEW).type, "webview");
});

const BROWSER_OPEN = "workbench.action.browser.open";
// what a program run of a test answers
const ranFine = (file, args, options, done) => { (done || options)(null, "", ""); return { on() {}, kill() {} }; };

test("a side view's clicks: links and files open as tabs of its window, a task goes into its own chat", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => []);
  chatWindowIsLeftClean(t);
  activate(t, { retiredListed: false });
  const commands = [BROWSER_OPEN];
  fake.commands.getCommands = async () => commands;
  t.after(() => delete fake.commands.getCommands);
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  assert.match(view.webview.html, /Job 12/);
  const m = today.model(LIST, say);
  const index = (pick) => m.actions.findIndex(pick);
  seen.ran = [];
  const posting = index((a) => a.type === "posting");
  await view.click({ action: posting });
  assert.deepStrictEqual([seen.external, seen.ran], [[], [[BROWSER_OPEN, "https://jobs.example.com/a?x=1"]]]);
  seen.ran = [];
  await view.click({ action: index((a) => a.type === "company") });
  assert.deepStrictEqual([seen.external, seen.ran], [[], [[BROWSER_OPEN, "https://example.com/"]]]);
  // a VS Code with no browser of its own: the computer's browser takes the link
  commands.length = 0;
  seen.ran = [];
  await view.click({ action: posting });
  assert.deepStrictEqual([seen.external, seen.ran], [["https://jobs.example.com/a?x=1"], []]);
  // files open as tabs: nothing of the folder is handed to a program of the computer
  const file = (rel) => index((a) => a.type === "open" && a.how === "file" && a.path === rel);
  await view.click({ action: file(RESUME) });
  await view.click({ action: file(NOT_A_RESUME) });
  await view.click({ action: index((a) => a.type === "open" && a.path.endsWith(".md")) });
  assert.deepStrictEqual(seen.ran.map(([name, uri]) => [name, path.basename(uri.fsPath)]),
    [["vscode.open", path.basename(RESUME)], ["vscode.open", path.basename(NOT_A_RESUME)], ["vscode.openWith", path.basename(GUIDE)]]);
  // the file manager marks a file of the job folder, so it shows that folder itself
  seen.ran = [];
  await view.click({ action: index((a) => a.type === "open" && a.how === "folder") });
  assert.deepStrictEqual(seen.ran.map(([name, uri]) => [name, path.basename(path.dirname(uri.fsPath))]), [["revealFileInOS", "12 - Example Co"]]);
  assert.strictEqual(seen.external.length, 1);
  seen.ran = [];
  const apply = index((a) => a.type === "say" && a.words === "apply to job 12");
  const lastLine = () => view.posted.filter((msg) => msg.type === "status").pop();
  assert.strictEqual(extension.swappable(), true);
  const applying = view.click({ action: apply });
  assert.strictEqual(extension.swappable(), false, "a copy was replaced while its task was on the way to the chat");
  await applying;
  assert.strictEqual(extension.swappable(), true);
  const typed = chat.chatWords({ ai: "copilot", root: folder, words: "apply to job 12", skill: false });
  assert.deepStrictEqual(seen.ran, [["workbench.action.chat.open", { query: typed, isPartialQuery: true }]]);
  assert.strictEqual(lastLine().text, today.readyLine("fill", "12", process.platform));
  // programs of that chat ask this window for files and links
  assert.strictEqual(process.env[chat.WINDOW_ENV], String(process.pid));
  seen.ran = [];
  await view.click({ action: today.ASK });
  assert.deepStrictEqual(seen.ran.map(([, arg]) => arg.query), [chat.chatWords({ ai: "copilot", root: folder, words: "", skill: false })]);
  // the Undo of a status click is this copy's own
  const saved = view.click({ action: index((a) => a.type === "status") });
  assert.strictEqual(extension.swappable(), false, "a copy was replaced under a status click that still had its Undo");
  await saved;
  assert.strictEqual(extension.swappable(), true);
});

const A_WEEK_MS = 7 * 24 * 60 * 60 * 1000;
const A_POLL_MS = 100;
const A_WAIT_IN_POLLS = 100;

// a look at the panel is not a yes: the program of the default folder runs on a click only
test("a side view runs no program until a click, with an old list too", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => [process.execPath]);
  const ran = t.mock.method(childProcess, "execFile", ranFine);
  const spawned = t.mock.method(childProcess, "spawn", () => { throw new Error("spawn"); });
  const old = new Date(Date.now() - A_WEEK_MS);
  fs.utimesSync(path.join(folder, start.TODAY), old, old);
  activate(t, { retiredListed: false });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  view.shown();
  view.visible = false;
  view.shown();
  view.visible = true;
  view.shown();
  seen.focused({ focused: true });
  assert.deepStrictEqual([ran.mock.callCount(), spawned.mock.callCount()], [0, 0]);
  await view.click({ action: today.TRY_AGAIN });
  assert.strictEqual(ran.mock.callCount(), 1, "a click reached no program: this test sees no run at all");
});

// the Desktop icon opens a folder that VS Code does not know: the view waits for the user's answer about trust
test("a window whose folder the user trusts shows that folder's own view and takes the icon's request", async (t) => {
  const { folder, put } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, path.join(folder, "none here"));
  chatWindowIsLeftClean(t);
  put(start.SHOW_SIDE.split(path.sep).join("/"), "");
  freshCopy(t, { retiredListed: false, trusted: false, folders: [{ uri: { scheme: "file", fsPath: folder } }] });
  world.trusted = true;
  seen.trusts();
  await until(() => seen.ran.some(([name]) => name === SHOW_SIDE));
  assert.ok(seen.ran.some(([name]) => name === SHOW_SIDE));
  assert.ok(!fs.existsSync(path.join(folder, start.SHOW_SIDE)));
});

// the Desktop icon only writes a file: with no window that takes it, a click on the icon shows nothing
test("the Desktop icon's request shows the side view in one window, once", async (t) => {
  const { folder, put } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  const file = path.join(folder, start.SHOW_SIDE);
  const ask = () => put(start.SHOW_SIDE.split(path.sep).join("/"), "");
  const shows = () => seen.ran.filter(([name]) => name === SHOW_SIDE).length;
  ask();
  freshCopy(t, { retiredListed: false });
  await until(() => shows() > 0);
  assert.deepStrictEqual([shows(), fs.existsSync(file)], [1, false], "a request from before the window started");
  const watcher = seen.watchers.find((w) => w.pattern.pattern === path.basename(start.SHOW_SIDE));
  ask();
  watcher.created();
  watcher.changed();
  await until(() => shows() > 1);
  assert.deepStrictEqual([shows(), fs.existsSync(file)], [2, false], "one request, one show");
  // a window behind the others leaves the request to the one in front for a moment
  world.focused = false;
  ask();
  watcher.created();
  await until(() => !fs.existsSync(file), QUIET_TRIES);
  assert.ok(fs.existsSync(file), "a window behind the others took the request at once");
  fs.unlinkSync(file);
  world.focused = true;
  // left by a start that failed
  ask();
  const old = new Date(Date.now() - 2 * start.SHOW_MAX_AGE_MS);
  fs.utimesSync(file, old, old);
  watcher.created();
  await until(() => !fs.existsSync(file));
  assert.deepStrictEqual([shows(), fs.existsSync(file)], [2, false]);
  // not trusted: no side view there, so the request stays for another window
  ask();
  freshCopy(t, { retiredListed: false, trusted: false });
  await until(() => !fs.existsSync(file), QUIET_TRIES);
  assert.deepStrictEqual([shows(), fs.existsSync(file)], [0, true]);
});

test("the pages of the window that Job Finder had are closed, the user's own tabs stay", (t) => {
  onThisComputer(t, { value: true });
  const tab = (viewType) => ({ input: new fake.TabInputCustom(viewType) });
  const old = tab(`${start.OLD_PAGES}today`);
  activate(t, { retiredListed: false, tabs: [{ tabs: [old, tab("pdf.preview"), { input: undefined }] }] });
  assert.deepStrictEqual(seen.closed, [old]);
});

const applyIn = (view) => {
  const m = today.model(LIST, say);
  return view.click({ action: m.actions.findIndex((a) => a.type === "say" && a.words === "apply to job 12") });
};

function chatWindowIsLeftClean(t, claudeFolder = undefined) {
  const before = { [chat.WINDOW_ENV]: process.env[chat.WINDOW_ENV], CLAUDE_CONFIG_DIR: process.env.CLAUDE_CONFIG_DIR };
  if (claudeFolder) process.env.CLAUDE_CONFIG_DIR = claudeFolder;
  t.after(() => {
    for (const [name, value] of Object.entries(before)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  });
}

test("a task for Claude writes the skill at the click, never at a look, and never over the user's own", async (t) => {
  const { folder, put } = jobFinderFolder(t, { ai: "claude" });
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => []);
  const claudeFolder = path.join(folder, ".data", "claude");
  chatWindowIsLeftClean(t, claudeFolder);
  const skill = chat.skillFile({ home: os.homedir(), configDir: claudeFolder });
  activate(t, { retiredListed: false, claude: today.CLAUDE_TESTED.from.join(".") });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  assert.ok(!fs.existsSync(skill), "a look at the side view wrote into the user's Claude folder");
  const typed = () => seen.ran.filter(([name]) => name === today.CLAUDE_NEW_CHAT).map(([, arg]) => arg);
  seen.ran = [];
  await applyIn(view);
  // the update before the task can fail, and the program from before the hook stays
  const wordsAlone = [{ prompt: chat.chatWords({ ai: "claude", root: folder, words: "apply to job 12", skill: false }) }];
  assert.deepStrictEqual([typed(), fs.existsSync(skill)], [wordsAlone, false]);
  put("app/chat_gate.py");
  seen.ran = [];
  await applyIn(view);
  assert.deepStrictEqual(typed(), [{ prompt: `/${chat.SKILL_NAME} apply to job 12` }]);
  assert.strictEqual(fs.readFileSync(skill, "utf8"), chat.skillText({ root: folder, platform: process.platform }));
  fs.writeFileSync(skill, "my own skill");
  seen.ran = [];
  await applyIn(view);
  assert.strictEqual(fs.readFileSync(skill, "utf8"), "my own skill");
  assert.deepStrictEqual(typed(), wordsAlone);
});

test("a side view brings a newer program in before the words go to the chat", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => [process.execPath]);
  t.mock.method(start, "programBehind", () => true);
  chatWindowIsLeftClean(t);
  let updated;
  const ran = t.mock.method(childProcess, "execFile", (file, args, options, done) => {
    if (args.includes("update")) updated = done;
    else done(null, "", "");
    return { on() {}, kill() {} };
  });
  activate(t, { retiredListed: false });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  assert.strictEqual(ran.mock.callCount(), 0, "a look at the side view updated the program");
  seen.ran = [];
  const applying = applyIn(view);
  await until(() => updated);
  const [, args, { env }] = ran.mock.calls[0].arguments;
  assert.deepStrictEqual([args, env.JOBS_CARRIED_PROGRAM], [["run", "app/jobs.py", "update"], path.join(".", start.PROGRAM_FOLDER)]);
  assert.deepStrictEqual(seen.ran, [], "the chat got its words while the program was half new");
  assert.ok(view.posted.some((msg) => msg.type === "status" && msg.text === today.UPDATING_LINE), JSON.stringify(view.posted));
  updated(null, "", "");
  await applying;
  assert.strictEqual(seen.ran.filter(([name]) => name === "workbench.action.chat.open").length, 1);
});

// a developer checkout, or a folder from before the side bar: its own jobs, not those of the default folder
test("a window on a trusted Job Finder folder shows that folder, any other window the default one", (t) => {
  const own = jobFinderFolder(t).folder;
  const other = jobFinderFolder(t).folder;
  onThisComputer(t, { value: true }, other);
  t.mock.method(start, "uvCandidates", () => []);
  chatWindowIsLeftClean(t);
  const watched = () => seen.watchers.filter((w) => w.pattern.pattern === start.TODAY).map((w) => w.pattern.base.fsPath);
  for (const [trusted, folder] of [[true, own], [false, other]]) {
    freshCopy(t, { retiredListed: false, trusted, folders: [{ uri: { scheme: "file", fsPath: own } }] });
    seen.watchers = [];
    seen.providers[start.SIDE_VIEW].resolveWebviewView(sideView());
    assert.deepStrictEqual([...new Set(watched())], [folder]);
  }
});

const POLL_MS = 20;
const TRIES = 100;
// long enough for words on their way to reach the fake chat
const QUIET_TRIES = 10;
const until = async (done, tries = TRIES) => {
  while (!done() && tries-- > 0) await new Promise((ok) => setTimeout(ok, POLL_MS));
};

const REQUEST = "0123456789abcdef0123456789abcdef";

test("a window with the side view takes the requests of its own chat, and no others", async (t) => {
  const { folder, put } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => []);
  chatWindowIsLeftClean(t);
  fake.commands.getCommands = async () => [BROWSER_OPEN];
  t.after(() => delete fake.commands.getCommands);
  const url = "https://jobs.example.com/a?x=1";
  const drop = (name, request = { url }) => {
    const rel = path.join(start.LINK_DIR, name).split(path.sep).join("/");
    put(rel, JSON.stringify({ ...request, t: Date.now() }));
    return path.join(folder, start.LINK_DIR, name);
  };
  const others = [drop(`${REQUEST}.json`), drop(`${REQUEST}-${process.pid + 1}.json`)];
  // a chat that an older copy started here: this copy answers it with no click
  const mine = drop(`${REQUEST}-${process.pid}.json`);
  const opened = () => seen.ran.filter(([name]) => name === BROWSER_OPEN).map(([, link]) => link);
  freshCopy(t, { retiredListed: false });
  await until(() => opened().length > 0, QUIET_TRIES);
  assert.deepStrictEqual([opened(), seen.watchers.filter((w) => w.pattern.pattern === start.LINK_GLOB).length], [[], 0], "a window where no task ran took a request");
  process.env[chat.WINDOW_ENV] = String(process.pid);
  freshCopy(t, { retiredListed: false });
  await until(() => opened().length > 0);
  assert.deepStrictEqual([opened(), fs.existsSync(mine)], [[url], false]);
  assert.ok(seen.ran.every(([name]) => name === BROWSER_OPEN), JSON.stringify(seen.ran));
  const watcher = seen.watchers.find((w) => w.pattern.pattern === start.LINK_GLOB);
  assert.ok(watcher && watcher.pattern.base.fsPath === path.join(folder, start.LINK_DIR), "no watcher on the requests");
  for (const file of others) watcher.created({ fsPath: file });
  await until(() => opened().length > 1, QUIET_TRIES);
  assert.deepStrictEqual([opened().length, others.map((file) => fs.existsSync(file))], [1, [true, true]]);
  // not trusted: the request stays for jobs.py, which opens the computer's browser
  drop(`${REQUEST}-${process.pid}.json`);
  freshCopy(t, { retiredListed: false, trusted: false });
  await until(() => opened().length > 0, QUIET_TRIES);
  assert.deepStrictEqual([opened(), fs.existsSync(mine)], [[], true]);
});

test("a resume opens in VS Code's own viewer where the window has two, with no question", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  const own = { packageJSON: { isBuiltin: true, contributes: { customEditors: [{ viewType: "own.pdf", selector: [{ filenamePattern: "*.pdf" }] }] } } };
  activate(t, { retiredListed: false, viewers: [PDF_VIEWER, own] });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  seen.ran = [];
  const m = today.model(LIST, say);
  await view.click({ action: m.actions.findIndex((a) => a.type === "open" && a.how === "file" && a.path === RESUME) });
  assert.deepStrictEqual(seen.ran.map(([name, , viewer]) => [name, viewer]), [["vscode.openWith", "own.pdf"]]);
});

test("a resume opens in the computer's app where no extension of the window draws a PDF", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  t.mock.method(start, "uvCandidates", () => [process.execPath]);
  const ran = t.mock.method(childProcess, "execFile", ranFine);
  activate(t, { retiredListed: false, viewers: [] });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  seen.ran = [];
  const m = today.model(LIST, say);
  await view.click({ action: m.actions.findIndex((a) => a.type === "open" && a.how === "file" && a.path === RESUME) });
  assert.deepStrictEqual(seen.ran, []);
  assert.deepStrictEqual(ran.mock.calls.map((call) => call.arguments[1].slice(0, 4)), [["run", "app/jobs.py", "open", "--outside"]]);
});

const JOB_12 = "My Jobs/1 To apply/12 - Example Co - Financial Analyst";

function withLists(t, state = {}, options = {}) {
  const made = jobFinderFolder(t, options);
  made.put(`${JOB_12}/.data/jd.json`, JSON.stringify({ company: "Example Co", title: "Financial Analyst", url: "https://jobs.example.com/a?x=1" }));
  made.put(`${JOB_12}/Your_Name_Resume.pdf`);
  made.put(`${JOB_12}/Job posting.md`);
  onThisComputer(t, { value: true }, made.folder);
  t.mock.method(start, "uvCandidates", () => [process.execPath]);
  chatWindowIsLeftClean(t);
  const ran = t.mock.method(childProcess, "execFile", ranFine);
  const copy = freshCopy(t, { retiredListed: false, answer: () => Promise.resolve(), ...state });
  seen.ran = [];
  const provider = (id) => seen.trees[id].options.treeDataProvider;
  const programs = () => ran.mock.calls.map((call) => call.arguments[1].slice(2).join(" "));
  return { ...made, copy, provider, programs };
}

test("a look at the lists draws them from the folders, and starts no program", async (t) => {
  const { provider, programs, folder, put } = withLists(t);
  assert.ok(!seen.watchers.some((w) => w.pattern.pattern === "**"), "a window that never showed the list must watch no folder");
  const jobs = provider(views.VIEWS.jobs);
  const stages = await jobs.getChildren();
  assert.deepStrictEqual(stages.map((s) => jobs.getTreeItem(s)).map((i) => [i.label, i.description]), [["To apply", "1"], ["Applied", "0"], ["Heard back", "0"], ["Closed", "0"]]);
  const [row] = await jobs.getChildren(stages[0]);
  const item = jobs.getTreeItem(row);
  assert.deepStrictEqual([item.label, item.command, item.collapsibleState], ["Job 12 - Example Co - Financial Analyst", undefined, 1]);
  const file = jobs.getTreeItem((await jobs.getChildren(row))[0]);
  assert.deepStrictEqual([file.label, file.description, file.command.command], ["Resume", "Your_Name_Resume.pdf", "cezJobFinder.openRow"]);
  for (const id of Object.values(views.VIEWS)) {
    const rows = await provider(id).getChildren();
    assert.ok(rows.length > 0, id);
    seen.trees[id].shown({ visible: true });
    const ids = rows.map((one) => provider(id).getTreeItem(one).id);
    assert.strictEqual(new Set(ids).size, ids.length, "VS Code draws no list with one id twice");
  }
  assert.deepStrictEqual(seen.watchers.filter((w) => w.pattern.pattern === "**").map((w) => w.pattern.base.fsPath), [path.join(folder, "My Jobs")]);
  await seen.commands["cezJobFinder.refresh"]();
  assert.deepStrictEqual([programs(), seen.ran], [[], []]);
  // the words for an empty list wait for a load that found no row
  const isEmpty = (id) => seen.contexts.filter(([key]) => key === `${id}.empty`).map(([, value]) => value).pop();
  assert.deepStrictEqual(Object.values(views.VIEWS).map(isEmpty), [false, false, false, false]);
  fs.rmSync(path.join(folder, "My Jobs"), { recursive: true, force: true });
  assert.deepStrictEqual([await jobs.getChildren(), isEmpty(views.VIEWS.jobs)], [[], true]);
  const welcome = Object.fromEntries(manifest.contributes.viewsWelcome.map((w) => [w.view, w.when]));
  for (const id of [views.VIEWS.jobs, views.VIEWS.resume, views.VIEWS.guides]) assert.strictEqual(welcome[id], `${id}.empty`);
  // a list that the gate refuses shows its words and its button: a click says why
  put(`${JOB_12}/Job posting.md`);
  assert.strictEqual((await jobs.getChildren()).length > 0 && isEmpty(views.VIEWS.jobs), false);
  world.trusted = false;
  assert.deepStrictEqual([await jobs.getChildren(), isEmpty(views.VIEWS.jobs)], [[], true], "a window that is not trusted must show no job");
});

test("each click of a list passes the gate, and opens only what is inside its own folders", async (t) => {
  const { put, folder } = withLists(t);
  fake.commands.getCommands = async () => [];
  t.after(() => delete fake.commands.getCommands);
  const row = { rel: JOB_12 };
  await seen.commands["cezJobFinder.job.openResume"](row);
  await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel: `${JOB_12}/Job posting.md` });
  await seen.commands["cezJobFinder.job.openPosting"](row);
  await seen.commands["cezJobFinder.job.showFolder"](row);
  assert.deepStrictEqual(seen.ran.map(([name, target]) => [name, target.fsPath || target]), [["vscode.open", path.join(folder, JOB_12, "Your_Name_Resume.pdf")],
    ["vscode.openWith", path.join(folder, JOB_12, "Job posting.md")], ["revealFileInOS", path.join(folder, JOB_12, "Job posting.md")]]);
  assert.deepStrictEqual(seen.external, ["https://jobs.example.com/a?x=1"]);
  seen.ran = [];
  put("app/secret.md");
  put(".data/email.env");
  for (const rel of ["app/secret.md", ".data/email.env", "My Jobs/../app/secret.md", `${JOB_12}/.data/jd.json`, undefined, 7]) await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel });
  assert.deepStrictEqual(seen.ran, []);
  fs.symlinkSync(path.join(folder, "app"), path.join(folder, JOB_12, "link"), "junction");
  await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel: `${JOB_12}/link/secret.md` });
  assert.deepStrictEqual(seen.ran, [], "a link that points out of My Jobs must open nothing");
  seen.messages = [];
  await seen.commands["cezJobFinder.job.openResume"]({ rel: "My Jobs/2 Applied/12 - gone" });
  await seen.commands["cezJobFinder.job.followUp"](row);
  assert.deepStrictEqual([seen.ran, seen.messages.length], [[], 2], "a row that moved, or an action that its stage does not offer");
  world.trusted = false;
  seen.messages = [];
  seen.external = [];
  const clicks = Object.keys(seen.commands).filter((name) => ![start.OPEN_COMMAND, start.SETUP_COMMAND].includes(name));
  for (const name of clicks) await seen.commands[name](row);
  await seen.trees[views.VIEWS.resume].options.dragAndDropController.handleDrop(null, dataTransfer(droppedFile(path.join(folder, JOB_12, "Your_Name_Resume.pdf"))));
  assert.ok(!fs.existsSync(path.join(folder, "My Resume", "Your_Name_Resume.pdf")), "a drop passes the gate too");
  assert.deepStrictEqual(seen.messages.pop(), [start.UNTRUSTED_LINE]);
  assert.deepStrictEqual([seen.ran, seen.external, seen.picks], [[], [], []]);
  assert.ok(clicks.length > views.ACTIONS.length && seen.messages.length === clicks.length && seen.messages.every(([text]) => text === start.UNTRUSTED_LINE));
});

// the two Undo buttons, on Today and in the message, are one Undo
test("a status from My Jobs is saved as Today's own: one queue, one Undo, and the job leaves Today", async (t) => {
  let answers;
  const { copy, programs } = withLists(t, { answer: (text) => (text === "Job 12 is marked as an interview." ? new Promise((ok) => { answers = ok; }) : Promise.resolve()) });
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  await seen.commands["cezJobFinder.job.interview"]({ rel: JOB_12 });
  assert.deepStrictEqual(programs(), ["status set 12 interview"]);
  assert.deepStrictEqual(seen.messages, [["Job 12 is marked as an interview.", "Undo"]]);
  assert.ok(view.posted.some((msg) => msg.leave === 12 && msg.undo), JSON.stringify(view.posted));
  assert.strictEqual(copy.swappable(), false, "a newer copy would take the Undo away");
  answers("Undo");
  await until(() => programs().length > 1);
  assert.deepStrictEqual(programs(), ["status set 12 interview", "status undo 12 --from interview"]);
  await view.click({ undo: true });
  assert.strictEqual(programs().length, 2, "Today took back a change that was taken back already");
});

test("the ... list and the palette do what the right-click menu does", async (t) => {
  const pickOf = (label) => (items) => items.find((i) => i.label === label);
  const { programs } = withLists(t, { pick: pickOf("I sent it") });
  await seen.commands["cezJobFinder.job.more"]({ rel: JOB_12 });
  assert.deepStrictEqual(programs(), ["status set 12 applied"]);
  assert.ok(seen.picks[0][1].includes("Apply") && !seen.picks[0][1].includes("Write a follow-up"), JSON.stringify(seen.picks));
  world.pick = (items) => items[0];
  seen.ran = [];
  await seen.commands["cezJobFinder.job.apply"]();
  const typed = seen.ran.filter(([name]) => name === "workbench.action.chat.open").map(([, arg]) => arg.query);
  assert.ok(typed.length === 1 && typed[0].startsWith("apply to job 12 "), JSON.stringify(seen.ran));
  assert.deepStrictEqual(seen.picks[1], ["Apply", ["Job 12 - Example Co - Financial Analyst"]]);
});

const dataTransfer = (...items) => ({ get: (mime) => (items.find(([m]) => m === mime) || [])[1], forEach: (run) => items.forEach(([mime, item]) => run(item, mime)) });
const droppedFile = (fsPath) => ["files", { asFile: () => ({ uri: { scheme: "file", fsPath } }), asString: async () => "" }];

// `resume-import prepare` as the program does it: the copy as Original resume.<ext> + its record
const importRuns = (folder, calls, stderr = null) => (file, args, options, done) => {
  calls.push(args.slice(2));
  if (args[2] === "resume-import") {
    if (stderr) done(new Error("exit 1"), "", stderr);
    else {
      const from = args[args.indexOf("--file") + 1];
      const to = path.join(folder, "My Resume", `Original resume${path.extname(from)}`);
      fs.copyFileSync(from, to);
      fs.writeFileSync(path.join(folder, ".data", "resume-source.json"), JSON.stringify({ file: to }));
      done(null, "", "");
    }
  } else (done || options)(null, "", "");
  return { on() {}, kill() {} };
};

test("a resume by the button or by a drop: the import takes it, one file in My Resume, then the words in the chat", async (t) => {
  const { folder, put, copy } = withLists(t);
  const calls = [];
  t.mock.method(childProcess, "execFile", importRuns(folder, calls));
  put("elsewhere/cv.pdf", "one");
  put("elsewhere/notes.txt", "two");
  const typed = () => seen.ran.filter(([name]) => name === "workbench.action.chat.open").map(([, arg]) => arg.query.split(" (")[0]);
  const drop = (...files) => seen.trees[views.VIEWS.resume].options.dragAndDropController.handleDrop(undefined, dataTransfer(...files.map((f) => droppedFile(path.join(folder, "elsewhere", f)))));
  await seen.commands["cezJobFinder.resume.add"]();
  assert.deepStrictEqual(typed(), [], "no file picked");
  world.file = path.join(folder, "elsewhere", "cv.pdf");
  const adding = seen.commands["cezJobFinder.resume.add"]();
  assert.strictEqual(copy.swappable(), false);
  await adding;
  assert.deepStrictEqual([typed(), fs.readFileSync(path.join(folder, "My Resume", "Original resume.pdf"), "utf8")], [["import my resume"], "one"]);
  assert.ok(!fs.existsSync(path.join(folder, "My Resume", "cv.pdf")), "a second copy of the same file");
  assert.deepStrictEqual(calls[0], ["resume-import", "prepare", "--file", world.file, "--force"]);
  await drop("cv.pdf");
  assert.strictEqual(typed().length, 2);
  await drop("notes.txt");
  await drop("cv.pdf", "notes.txt");
  await drop();
  assert.deepStrictEqual([typed().length, seen.messages.length], [2, 3]);
  assert.ok(!fs.existsSync(path.join(folder, "My Resume", "notes.txt")));
});

// the form keeps the resume it was given: one that came in beside it would be lost at its button
test("while the setup form shows, a resume goes through the form", async (t) => {
  const { programs } = withLists(t, {}, { settings: false });
  await seen.commands["cezJobFinder.resume.add"]();
  assert.deepStrictEqual([seen.ran, programs(), seen.messages.length], [[[SHOW_SIDE]], [], 1]);
});

test("Settings: the page of what Job Finder knows is made at the click, and the AI is changed by the program", async (t) => {
  const { put, folder, programs } = withLists(t, { pick: (items) => items.find((i) => i.ai === "claude") });
  put(views.KNOWS_PAGE);
  await seen.commands["cezJobFinder.openRow"]({ kind: "knows" });
  assert.deepStrictEqual(seen.ran.map(([name, target]) => [name, target.fsPath]), [["vscode.openWith", path.join(folder, ...views.KNOWS_PAGE.split("/"))]]);
  await seen.commands["cezJobFinder.openRow"]({ kind: "ai" });
  assert.deepStrictEqual(programs(), ["about show", "ai claude"]);
});

test("a file row: shown in the file manager, its path copied, dragged as the file; a job and a link out give none", async (t) => {
  const { folder, put, provider } = withLists(t);
  const copied = [];
  fake.env.clipboard = { writeText: async (text) => { copied.push(text); } };
  t.after(() => delete fake.env.clipboard);
  put("app/secret.md");
  fs.symlinkSync(path.join(folder, "app"), path.join(folder, JOB_12, "link"), "junction");
  const rel = `${JOB_12}/Your_Name_Resume.pdf`;
  const file = path.join(folder, ...rel.split("/"));
  await seen.commands["cezJobFinder.file.showInFolder"]({ kind: "file", rel });
  assert.deepStrictEqual(seen.ran.map(([name, target]) => [name, target.fsPath]), [["revealFileInOS", file]]);
  for (const one of [rel, `${JOB_12}/link/secret.md`, ".data/ai", undefined]) await seen.commands["cezJobFinder.file.copyPath"]({ kind: "file", rel: one });
  assert.deepStrictEqual(copied, [file]);
  const jobs = provider(views.VIEWS.jobs);
  const fileOf = (row) => (jobs.getTreeItem(row).resourceUri || {}).fsPath;
  const [stage] = await jobs.getChildren();
  const [job] = await jobs.getChildren(stage);
  assert.deepStrictEqual([fileOf(stage), fileOf(job)], [undefined, undefined]);
  assert.deepStrictEqual((await jobs.getChildren(job)).map(fileOf), [file, path.join(folder, ...JOB_12.split("/"), "Job posting.md")], "a link in a job folder is no row");
  // the editor area opens what handleDrag puts here, and nothing without it
  const dragged = (rows) => {
    const data = new Map();
    const { dragMimeTypes, handleDrag } = seen.trees[views.VIEWS.jobs].options.dragAndDropController;
    handleDrag(rows, data);
    assert.ok([...data.keys()].every((mime) => dragMimeTypes.includes(mime)), "a type the list does not declare");
    return [...data].map(([mime, item]) => [mime, item.value]);
  };
  const [resume] = await jobs.getChildren(job);
  assert.deepStrictEqual(dragged([resume]), [["text/uri-list", jobs.getTreeItem(resume).resourceUri.toString()]]);
  assert.deepStrictEqual([dragged([stage]), dragged([job])], [[], []], "a group or a job is no file");
  assert.deepStrictEqual(dragged([{ kind: "file", rel: "My Resume/Original resume.docx" }]), [], "a tab shows a Word file as unreadable characters");
  seen.bar = [];
  fs.writeFileSync(path.join(folder, ".data", "ai"), "copilot");
  dragged([{ kind: "file", rel: "My Settings/About me.yml" }]);
  assert.ok(seen.bar.some((line) => /Copilot can read an open tab/.test(line)), "the notes opened by a drag with no word about Copilot");
  seen.messages = [];
  await seen.trees[views.VIEWS.resume].options.dragAndDropController.handleDrop(null, dataTransfer(droppedFile(file)));
  assert.ok(seen.messages.length === 1 && /Job Finder made/.test(seen.messages[0][0]) && !fs.existsSync(path.join(folder, "My Resume", "Your_Name_Resume.pdf")), "a job's own resume became the user's resume");
});

test("a .md file opens as a page from each place, except where the user chose an editor for it", async (t) => {
  const { folder, put } = withLists(t);
  const page = path.join(folder, JOB_12, "Job posting.md");
  const show = async () => {
    seen.ran = [];
    const request = path.join(start.LINK_DIR, `${REQUEST}-${start.FRONT_WINDOW}.json`).split(path.sep).join("/");
    put(request, JSON.stringify({ do: start.SHOW_REQUEST, files: [page], t: Date.now() }));
    const watcher = seen.watchers.find((w) => w.pattern.pattern === `*-${start.FRONT_WINDOW}.json`);
    watcher.created({ fsPath: path.join(folder, ...request.split("/")) });
    await until(() => seen.ran.length > 0);
    await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel: `${JOB_12}/Job posting.md` });
    return seen.ran.map(([name, target, editor]) => [name, target.fsPath, typeof editor === "string" ? editor : null]);
  };
  assert.deepStrictEqual(await show(), Array(2).fill(["vscode.openWith", page, start.PREVIEW_EDITOR]));
  t.after(() => delete fake.workspace.getConfiguration);
  const choose = (glob) => { fake.workspace.getConfiguration = () => ({ get: (key) => (key === "editorAssociations" ? { [glob]: "default" } : undefined) }); };
  for (const glob of ["*.md", "**/*.MD", "*.{txt,md}", "{*.txt,*.md}"]) {
    choose(glob);
    assert.deepStrictEqual(await show(), Array(2).fill(["vscode.open", page, null]), glob);
  }
  choose("README.md");
  assert.strictEqual((await show())[0][0], "vscode.openWith", "a choice for one file is none for the kind");
  world.pagesOff = true;
  assert.strictEqual((await show())[0][0], "vscode.open", "VS Code's Markdown part is off");
  world.trusted = false;
  assert.deepStrictEqual(await show(), [], "a window that is not trusted");
});

test("a request for the window in front opens .md files only", async (t) => {
  const { folder, put } = withLists(t);
  const rel = path.join(start.LINK_DIR, `${REQUEST}-${start.FRONT_WINDOW}.json`).split(path.sep).join("/");
  const file = path.join(folder, ...JOB_12.split("/"), "Your_Name_Resume.pdf");
  for (const request of [{ url: "https://jobs.example.com/a" }, { do: start.SHOW_REQUEST, files: [file] }]) {
    put(rel, JSON.stringify({ ...request, t: Date.now() }));
    seen.watchers.find((w) => w.pattern.pattern === `*-${start.FRONT_WINDOW}.json`).created({ fsPath: path.join(folder, ...rel.split("/")) });
    await until(() => seen.ran.length > 0, QUIET_TRIES);
    assert.deepStrictEqual([seen.ran, fs.existsSync(path.join(folder, ...rel.split("/")))], [[], true]);
  }
});

test("a released copy waits for its lists too", async (t) => {
  const { copy } = withLists(t);
  seen.trees[views.VIEWS.jobs].visible = true;
  let done = null;
  const released = copy.release().then((result) => { done = result; });
  await turns(A_FEW);
  assert.strictEqual(done, null, "the next copy would register a list that this one still shows");
  seen.trees[views.VIEWS.jobs].visible = false;
  await released;
  assert.strictEqual(done, true);
});

function freshCopy(t, state) {
  world = state;
  Object.assign(seen, { trees: {}, bar: [], picks: [], fired: 0, commands: {}, views: [], contexts: [], messages: [], errors: [], providers: {}, ran: [], external: [], watchers: [], closed: [] });
  t.mock.method(start, "showSetupNotice", () => false);
  delete require.cache[require.resolve("../extension")];
  const copy = require("../extension");
  copy.activate(withFallback({ subscriptions: [], extension: { packageJSON: manifest }, extensionUri: { fsPath: "." }, globalState: { get: () => undefined, update: () => Promise.resolve() } }));
  return copy;
}

test("the shell may replace a copy only where the icon shows, and never while setup runs", async (t) => {
  onThisComputer(t, { value: false });
  let started;
  t.mock.method(install, "setUp", () => new Promise((ok) => { started = () => ok({ ok: true }); }));
  const copy = freshCopy(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  assert.strictEqual(copy.swappable(), true);
  const opening = seen.commands[start.OPEN_COMMAND]();
  await new Promise((ok) => setImmediate(ok));
  assert.strictEqual(copy.swappable(), false, "a copy was replaced under a running setup");
  started();
  await opening;
  assert.strictEqual(copy.swappable(), true);
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "job-finder-"));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  for (const name of [".data", "My Resume"]) fs.mkdirSync(path.join(folder, name));
  const own = freshCopy(t, { retiredListed: false, trusted: false, folders: [{ uri: { scheme: "file", fsPath: folder } }] });
  assert.strictEqual(own.swappable(), true, "a window on the Job Finder folder kept an old copy");
  t.mock.method(start, "setupSupported", () => false);
  assert.strictEqual(freshCopy(t, { retiredListed: false }).swappable(), false, "a window with no icon has no side view to hand over");
  assert.strictEqual(freshCopy(t, { retiredListed: true }).swappable(), false, "a copy that stood down has nothing to hand over");
});

const turns = async (count) => { for (let n = 0; n < count; n += 1) await new Promise((ok) => setImmediate(ok)); };
const A_FEW = 10;

test("a released copy closes its side view, waits for it, and leaves the view's key alone after", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  const copy = freshCopy(t, { retiredListed: false });
  const view = sideView();
  const closers = [];
  view.onDidDispose = (run) => { closers.push(run); return { dispose() {} }; };
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  assert.strictEqual(context(start.READY_KEY), true);
  let done = null;
  const released = copy.release().then((result) => { done = result; });
  await turns(A_FEW);
  assert.deepStrictEqual([context(start.READY_KEY), done], [false, null], "the next copy would start beside a view that this one still draws");
  // VS Code closes the view when its key turns false
  closers.forEach((run) => run());
  await released;
  assert.strictEqual(done, true);
  seen.focused({ focused: true });
  seen.shown();
  assert.strictEqual(context(start.READY_KEY), false, "a released copy opened its own view again");
  assert.strictEqual(copy.swappable(), false);
  // a click on this copy's setup notice goes to the copy that has the command now
  seen.ran = [];
  await seen.commands[start.SETUP_COMMAND]();
  assert.deepStrictEqual(seen.ran, [[start.SETUP_COMMAND]]);
});

test("a copy whose side view does not close stays at work", async (t) => {
  const { folder } = jobFinderFolder(t);
  onThisComputer(t, { value: true }, folder);
  const copy = freshCopy(t, { retiredListed: false });
  seen.providers[start.SIDE_VIEW].resolveWebviewView(sideView());
  t.mock.timers.enable({ apis: ["setTimeout", "Date"] });
  let done = null;
  copy.release().then((result) => { done = result; });
  for (let n = 0; done === null && n < A_WAIT_IN_POLLS; n += 1) {
    await turns(1);
    t.mock.timers.tick(A_POLL_MS);
  }
  await turns(A_FEW);
  assert.deepStrictEqual([done, context(start.READY_KEY), copy.swappable()], [false, true, true]);
});

const typedWords = () => seen.ran.filter(([name]) => name === "workbench.action.chat.open").map(([, arg]) => arg.query.split(" (")[0]);
const dropOf = (...items) => seen.trees[views.VIEWS.resume].options.dragAndDropController.handleDrop(undefined, dataTransfer(...items));
const said = () => seen.messages.map(([text]) => text);

test("a notification draws no link from a dropped file's name", async (t) => {
  assert.doesNotMatch(views.inert("[Open your resume](command:workbench.action.quit).doc is old."), /\]\(/);
  const { folder, put } = withLists(t);
  const name = "[a](b).doc";
  put(`elsewhere/${name}`, "old");
  t.mock.method(childProcess, "execFile", importRuns(folder, [], `${name} is an older Word file. Save a copy as .docx, then drag that onto My Resume.\n`));
  await dropOf(droppedFile(path.join(folder, "elsewhere", name)));
  assert.strictEqual(said().length, 1);
  assert.doesNotMatch(said()[0], /\]\(/);
  assert.match(said()[0], /click \+ at the top of My Resume/);
});

test("a resume the list cannot read gets a line that names no button of the form", async (t) => {
  const { folder, put } = withLists(t);
  put("elsewhere/scan.pdf", "x");
  t.mock.method(childProcess, "execFile", importRuns(folder, [], "boom\n"));
  world.file = path.join(folder, "elsewhere", "scan.pdf");
  await seen.commands["cezJobFinder.resume.add"]();
  assert.match(said()[0], /picture of a resume.*\+ at the top of My Resume/);
  assert.doesNotMatch(said()[0], /have one yet/);
});

test("a dropped link names a file of this computer only", async (t) => {
  const { folder, put } = withLists(t);
  const calls = [];
  t.mock.method(childProcess, "execFile", importRuns(folder, calls));
  put("elsewhere/cv.pdf", "one");
  const local = path.join(folder, "elsewhere", "cv.pdf");
  // a real local file behind the host name: nothing here goes to the network
  fake.Uri.parse = (line) => ({ scheme: "file", authority: line.startsWith("file://host/") ? "host" : "", fsPath: local });
  t.after(() => delete fake.Uri.parse);
  const links = (text) => ["text/uri-list", { asFile: () => undefined, asString: async () => text }];
  await dropOf(links("file://host/share/cv.pdf"));
  assert.deepStrictEqual([calls, typedWords()], [[], []], "Windows would contact that host");
  assert.strictEqual(said().length, 1);
  await dropOf(links("# a comment\r\nfile:///cv.pdf\r\n"));
  assert.deepStrictEqual(typedWords(), ["import my resume"]);
});

test("the resume Job Finder made is not taken for the user's own", async (t) => {
  const { folder, put } = withLists(t);
  const calls = [];
  t.mock.method(childProcess, "execFile", importRuns(folder, calls));
  fs.rmSync(path.join(folder, "My Resume", "Your_Name_Resume.pdf"), { force: true });
  put("My Resume/Ana_Cruz_Resume.pdf", "made");
  for (const file of [path.join(folder, "My Resume", "Ana_Cruz_Resume.pdf"), path.join(folder, ...JOB_12.split("/"), "Your_Name_Resume.pdf")]) {
    seen.messages = [];
    world.file = file;
    await seen.commands["cezJobFinder.resume.add"]();
    assert.deepStrictEqual([calls, typedWords(), said().length], [[], [], 1], file);
    assert.match(said()[0], /Job Finder made/);
  }
});

test("a top folder that is a link to another place opens nothing, from a list or from Today", async (t) => {
  const { folder } = withLists(t);
  const elsewhere = fs.mkdtempSync(path.join(os.tmpdir(), "not-job-finder-"));
  t.after(() => fs.rmSync(elsewhere, { recursive: true, force: true }));
  fs.writeFileSync(path.join(elsewhere, path.basename(GUIDE)), "x");
  fs.rmSync(path.join(folder, "Guides"), { recursive: true, force: true });
  fs.symlinkSync(elsewhere, path.join(folder, "Guides"), "junction");
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  seen.ran = [];
  await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel: GUIDE });
  const m = today.model(LIST, say);
  await view.click({ action: m.actions.findIndex((a) => a.type === "open" && a.path === GUIDE) });
  assert.deepStrictEqual(seen.ran, []);
  assert.strictEqual(said().length, 1, "the list says it can't");
});

test("a file a click cannot open says so", async (t) => {
  withLists(t);
  const rel = `${JOB_12}/notes\\2024.md`;
  await seen.commands["cezJobFinder.openRow"]({ kind: "file", rel });
  await seen.commands["cezJobFinder.file.copyPath"]({ kind: "file", rel });
  assert.strictEqual(said().length, 2);
  assert.match(said()[0], /cannot open that file/i);
});

test("Today opens a file only where the lists would, and only past the gate", async (t) => {
  const { put } = withLists(t);
  put("My Jobs/x/.data/task.md");
  const list = JSON.parse(JSON.stringify(LIST));
  list.sections[0].guide.path = "My Jobs/x/.data/task.md";
  put(".data/today.json", JSON.stringify(list));
  const view = sideView();
  seen.providers[start.SIDE_VIEW].resolveWebviewView(view);
  seen.ran = [];
  const m = today.model(list, say);
  const opens = m.actions.map((a, i) => [a, i]).filter(([a]) => a.type === "open");
  for (const [a, i] of opens) if (a.path.includes(".data")) await view.click({ action: i });
  assert.deepStrictEqual(seen.ran, [], "a hidden part");
  world.trusted = false;
  for (const [, i] of opens) await view.click({ action: i });
  assert.deepStrictEqual(seen.ran, [], "not trusted");
});

test("while the setup form shows, a task of a list goes to the form, not the chat", async (t) => {
  withLists(t, {}, { settings: false });
  for (const name of ["cezJobFinder.jobs.find", "cezJobFinder.settings.changeSearch", "cezJobFinder.job.apply"]) {
    seen.ran = [];
    seen.messages = [];
    await seen.commands[name]({ rel: JOB_12 });
    assert.deepStrictEqual([seen.ran, said().length], [[[SHOW_SIDE]], 1], name);
  }
});

test("a job row says Saving while its status is on the way", async (t) => {
  const { provider } = withLists(t);
  let save;
  t.mock.method(childProcess, "execFile", (file, args, options, done) => { save = done; return { on() {}, kill() {} }; });
  const jobs = provider(views.VIEWS.jobs);
  const [stage] = await jobs.getChildren();
  const [row] = await jobs.getChildren(stage);
  const saved = seen.commands["cezJobFinder.job.interview"]({ rel: JOB_12 });
  await until(() => !!save);
  assert.deepStrictEqual([jobs.getTreeItem(row).description, jobs.getTreeItem(row).contextValue], ["Save in progress...", "cezJobFinder:saving"]);
  save(null, "", "");
  await saved;
  assert.notStrictEqual(jobs.getTreeItem(row).contextValue, "cezJobFinder:saving");
});

test("a status from My Jobs that cannot be saved is said, and the row is as before", async (t) => {
  const { provider } = withLists(t);
  t.mock.method(childProcess, "execFile", (file, args, options, done) => {
    if (args[2] === "status") done(new Error("exit 1"), "", "boom"); else (done || options)(null, "", "");
    return { on() {}, kill() {} };
  });
  await seen.commands["cezJobFinder.job.interview"]({ rel: JOB_12 });
  assert.match(said().at(-1), /could ?n[o'\u2019]t|not saved/i);
  const jobs = provider(views.VIEWS.jobs);
  const [stage] = await jobs.getChildren();
  const [row] = await jobs.getChildren(stage);
  assert.match(jobs.getTreeItem(row).contextValue, /^cezJobFinder:job/);
});

test("the manifest names each command that is registered, and no other", (t) => {
  onThisComputer(t, { value: true }, jobFinderFolder(t).folder);
  activate(t, { retiredListed: false });
  assert.deepStrictEqual(Object.keys(seen.commands).sort(), manifest.contributes.commands.map((c) => c.command).sort());
});

test("Copilot can read an open tab: a private page from Settings says so", async (t) => {
  const { put } = withLists(t);
  put(views.KNOWS_PAGE);
  await seen.commands["cezJobFinder.openRow"]({ kind: "knows" });
  assert.match(seen.bar.join(), /Copilot/);
});
