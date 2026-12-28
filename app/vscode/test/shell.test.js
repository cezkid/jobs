// node --test app/vscode/test/*.test.js: shell.js against a fake `vscode` and copies of a fake extension on disk
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const Module = require("node:module");
const selfupdate = require("../selfupdate");
const manifest = require("../package.json");

const ID = "cez.job-finder";
const HOUR_MS = 60 * 60 * 1000;
const SECOND_MS = 1000;
const TURNS = 50;
const HALF = 21;
const seen = { errors: [], watchers: [], focused: () => {} };
const fake = {
  Uri: { file: (fsPath) => ({ scheme: "file", fsPath }) },
  RelativePattern: class { constructor(base, pattern) { Object.assign(this, { base, pattern }); } },
  workspace: {
    createFileSystemWatcher: (pattern) => {
      const watcher = { pattern, dispose() { watcher.disposed = true; },
        onDidCreate: (run) => { watcher.created = run; return { dispose() {} }; },
        onDidChange: (run) => { watcher.changed = run; return { dispose() {} }; } };
      seen.watchers.push(watcher);
      return watcher;
    },
  },
  window: {
    onDidChangeWindowState: (run) => { seen.focused = run; return { dispose() {} }; },
    showErrorMessage: (text) => { seen.errors.push(text); },
  },
};
// VS Code gives its API to the folder that it started, once: a copy must get it from the shell
let apiGiven = false;
const load = Module._load;
Module._load = function (request, ...rest) {
  if (request !== "vscode") return load.call(this, request, ...rest);
  assert.ok(!apiGiven, "a copy asked Node for `vscode`");
  apiGiven = true;
  return fake;
};

// as VS Code's own: a child object cannot read its private fields
class Extension {
  #active = true;
  constructor(folder, version) { Object.assign(this, { id: ID, extensionPath: folder, packageJSON: { version } }); }
  get isActive() { return this.#active; }
}

// a copy of the extension as the shell meets it: an entry file that needs `vscode`, a module and a data file of its own folder
const COPY = `
const vscode = require("vscode");
const helper = require("./helper");
const data = require("./data.json");
const log = globalThis.shellTestLog;
let absent = 0;
for (const name of ["./absent.json", "./absent.json"]) { try { require(name); } catch { absent += 1; } }
function activate(context) {
  if (data.breaksOnStart) throw new Error("this copy does not start");
  log.push(["activate", data.name, context.extension.packageJSON.version, context.extensionPath, context.extensionUri.fsPath, context.extension.id,
    context.extension.isActive, typeof context.globalState.get, vscode === globalThis.shellTestVscode, helper.double(${HALF}), absent]);
  context.subscriptions.push({ dispose: () => log.push(["disposed", data.name]) });
  if (data.startsLate) return Promise.reject(new Error("this copy does not finish its start"));
}
module.exports = {
  activate,
  deactivate: async () => { log.push(["deactivate", data.name]); },
  swappable: () => globalThis.shellTestSwappable !== false,
  release: async () => { log.push(["release", data.name]); if (data.breaksOnRelease) throw new Error("release fails"); return data.keepsItsView !== true; },
};
`;
const NO_HAND_OVER = COPY.replace("swappable:", "mayStay:");
const started = (version, folder) => ["activate", `copy ${version}`, version, folder, folder, ID, true, "function", true, HALF + HALF, [1, 1].length];

function putCopy(extensionsDir, version, data = {}, { main = selfupdate.SHELL_MAIN, entry = COPY, more = {} } = {}) {
  const folder = path.join(extensionsDir, `${ID}-${version}`);
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, "package.json"), JSON.stringify({ name: "job-finder", publisher: "cez", version, main, ...more }));
  fs.writeFileSync(path.join(folder, "extension.js"), entry);
  fs.writeFileSync(path.join(folder, "helper.js"), "module.exports = { double: (n) => n * 2 };");
  fs.writeFileSync(path.join(folder, "data.json"), JSON.stringify({ name: `copy ${version}`, ...data }));
  return folder;
}

// each write gets a time of its own, as two installs do
let writes = 0;
function list(extensionsDir, version, location = `${ID}-${version}`) {
  const file = path.join(extensionsDir, selfupdate.MANIFEST);
  fs.writeFileSync(file, JSON.stringify([{ identifier: { id: ID }, version, relativeLocation: location, metadata: { pinned: false } }]));
  writes += 1;
  const at = new Date(Date.now() + writes * SECOND_MS);
  fs.utimesSync(file, at, at);
}

// a window that started copy `version`; listed = what the list beside the copies names then, null for no list
function startShell(t, { version = "1.0.0", data = {}, copy = {}, listed = [version] } = {}) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "shell-test-"));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const extensionsDir = path.join(home, "extensions");
  const folder = putCopy(extensionsDir, version, data, copy);
  if (listed) list(extensionsDir, ...listed);
  Object.assign(seen, { errors: [], watchers: [], focused: () => {} });
  globalThis.shellTestLog = [];
  globalThis.shellTestVscode = fake;
  globalThis.shellTestSwappable = true;
  apiGiven = false;
  delete require.cache[require.resolve("../shell")];
  const shell = require("../shell");
  const context = Object.freeze({
    subscriptions: [], extensionPath: folder, extensionUri: fake.Uri.file(folder), extension: new Extension(folder, version),
    globalState: { get: () => undefined, update: () => Promise.resolve() },
  });
  shell.activate(context);
  t.after(() => context.subscriptions.forEach((one) => one.dispose()));
  const next = (newer, ...rest) => {
    const at = putCopy(extensionsDir, newer, ...rest);
    list(extensionsDir, newer);
    return at;
  };
  return { shell, context, extensionsDir, folder, next, log: globalThis.shellTestLog, at: () => shell.internals.runningNow().version };
}

const turn = () => new Promise((ok) => setImmediate(ok));
async function idle() {
  for (let n = 0; n < TURNS; n += 1) await turn();
}
async function until(holds, what) {
  for (let n = 0; n < TURNS && !holds(); n += 1) await turn();
  assert.ok(holds(), what);
}

test("the manifest starts the extension through the shell", () => {
  assert.equal(manifest.main, selfupdate.SHELL_MAIN);
  assert.ok(fs.existsSync(path.join(__dirname, "..", manifest.main)));
});

test("the shell starts the copy that VS Code started, with VS Code's own API and context, and ends it with the window", async (t) => {
  const { log, folder, shell } = startShell(t);
  assert.deepEqual(log, [started("1.0.0", folder)]);
  log.length = 0;
  await shell.deactivate();
  assert.deepEqual(log, [["deactivate", "copy 1.0.0"], ["disposed", "copy 1.0.0"]]);
});

test("a newer copy that the list names takes the place of the one at work, with no restart", async (t) => {
  const { log, next, shell, context, at } = startShell(t);
  const newer = next("1.0.1");
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), true);
  assert.deepEqual(log, [["release", "copy 1.0.0"], ["disposed", "copy 1.0.0"], started("1.0.1", newer)]);
  assert.equal(at(), "1.0.1");
  // nothing newer is left: a second look changes nothing
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
});

test("the shell follows the list: a change of it, a new list file, and the window coming back to the front", async (t) => {
  const { extensionsDir, next, context, at } = startShell(t);
  const [watcher] = seen.watchers;
  assert.deepEqual([watcher.pattern.base.fsPath, watcher.pattern.pattern], [extensionsDir, selfupdate.MANIFEST]);
  for (const [version, look] of [["1.0.1", () => watcher.changed()], ["1.0.2", () => watcher.created()], ["1.0.3", () => seen.focused({ focused: true })]]) {
    next(version);
    look();
    await until(() => at() === version, version);
  }
  next("1.0.4");
  seen.focused({ focused: false });
  await idle();
  assert.equal(at(), "1.0.3", "a window that went to the back changed its copy");
  context.subscriptions.forEach((one) => one.dispose());
  assert.equal(watcher.disposed, true);
});

test("a copy that had to stay is asked again each hour, and an unchanged list is not read again before", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval"] });
  const { extensionsDir, shell, context, at } = startShell(t);
  list(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), false, "the list names a copy that is not there");
  putCopy(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), false);
  t.mock.timers.tick(HOUR_MS);
  await until(() => at() === "1.0.1");
  context.subscriptions.forEach((one) => one.dispose());
  list(extensionsDir, "1.0.2");
  putCopy(extensionsDir, "1.0.2");
  t.mock.timers.tick(HOUR_MS);
  await idle();
  assert.equal(at(), "1.0.1", "a window that closed still looked");
});

test("a window whose list does not name the copy that it started follows nothing", async (t) => {
  // another profile's version, a developer checkout with no list, one version in another folder
  for (const listed of [["0.9.0"], null, ["1.0.0", `${ID}-1.0.0-win32-x64`]]) {
    const { next, shell, context, log } = startShell(t, { listed });
    assert.equal(seen.watchers.length, 0, String(listed));
    next("1.0.1");
    log.length = 0;
    assert.equal(await shell.internals.bringIn(context), false);
    seen.focused({ focused: true });
    await idle();
    assert.deepEqual(log, [], String(listed));
  }
});

test("a copy that must stay is not replaced", async (t) => {
  const { log, next, shell, context, at } = startShell(t);
  next("1.0.1");
  globalThis.shellTestSwappable = false;
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
  globalThis.shellTestSwappable = true;
  assert.equal(await shell.internals.bringIn(context), true);
  assert.equal(at(), "1.0.1");
  const old = startShell(t, { copy: { entry: NO_HAND_OVER } });
  old.next("1.0.1");
  assert.equal(await old.shell.internals.bringIn(old.context), false, "a copy with no hand-over of its own was replaced");
});

test("a newer copy that cannot be read, has no shell or changes what the window keeps leaves the copy at work untouched", async (t) => {
  const { log, extensionsDir, next, shell, context, at } = startShell(t);
  log.length = 0;
  list(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), false);
  next("1.0.2", {}, { main: "./extension.js" });
  assert.equal(await shell.internals.bringIn(context), false);
  next("1.0.3", {}, { more: { contributes: { commands: [{ command: "new.one" }] } } });
  assert.equal(await shell.internals.bringIn(context), false);
  next("1.0.4", {}, { entry: "this is not a program (" });
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual([log, at(), seen.errors], [[], "1.0.0", []]);
  next("1.0.5");
  assert.equal(await shell.internals.bringIn(context), true);
});

test("a newer copy that does not start gives the place back, and is not tried again in this window", async (t) => {
  const { log, folder, extensionsDir, next, shell, context, at } = startShell(t);
  next("1.0.1", { breaksOnStart: true });
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, [["release", "copy 1.0.0"], ["disposed", "copy 1.0.0"], started("1.0.0", folder)]);
  log.length = 0;
  list(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
  // a start in steps that fails counts too, and what that copy registered goes with it
  const late = next("1.0.2", { startsLate: true });
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, [["release", "copy 1.0.0"], ["disposed", "copy 1.0.0"], started("1.0.2", late), ["disposed", "copy 1.0.2"], started("1.0.0", folder)]);
  assert.deepEqual([at(), seen.errors], ["1.0.0", []]);
});

test("a copy whose side view does not close, or whose release fails, stays at work", async (t) => {
  for (const data of [{ keepsItsView: true }, { breaksOnRelease: true }]) {
    const { log, next, shell, context, at } = startShell(t, { data });
    next("1.0.1");
    log.length = 0;
    assert.equal(await shell.internals.bringIn(context), false);
    assert.deepEqual([log, at(), seen.errors], [[["release", "copy 1.0.0"]], "1.0.0", []], JSON.stringify(data));
  }
  // a view that stays open is not asked to close at each look
  const { log, extensionsDir, next, shell, context } = startShell(t, { data: { keepsItsView: true } });
  next("1.0.1");
  await shell.internals.bringIn(context);
  log.length = 0;
  list(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
});

test("two looks at one time make one hand-over", async (t) => {
  const { log, next, shell, context } = startShell(t);
  next("1.0.1");
  log.length = 0;
  assert.deepEqual(await Promise.all([shell.internals.bringIn(context), shell.internals.bringIn(context)]), [true, false]);
  assert.equal(log.filter(([what]) => what === "release").length, 1);
});

test("a window that lost both copies says so", async (t) => {
  const { folder, next, shell, context } = startShell(t);
  next("1.0.1", { breaksOnStart: true });
  fs.rmSync(path.join(folder, "extension.js"));
  assert.equal(await shell.internals.bringIn(context), false);
  assert.equal(seen.errors.length, 1);
  assert.match(seen.errors[0], /open it again/);
});
