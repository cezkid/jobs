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
const seen = { ran: [], watchers: [], focused: () => {} };
let world = {};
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
    getConfiguration: (section) => ({ get: (key) => world.settings[`${section}.${key}`] }),
  },
  window: { onDidChangeWindowState: (run) => { seen.focused = run; return { dispose() {} }; } },
  commands: { executeCommand: (name, ...args) => { seen.ran.push([name, ...args]); return Promise.resolve(world.onCommand && world.onCommand(name, ...args)); } },
};
const load = Module._load;
Module._load = function (request, ...rest) { return request === "vscode" ? fake : load.call(this, request, ...rest); };

// a copy of the extension as the shell meets it: an entry file that needs `vscode`, a module and a data file of its own folder
const COPY = `
const vscode = require("vscode");
const helper = require("./helper");
const data = require("./data.json");
const log = globalThis.shellTestLog;
function activate(context) {
  if (data.breaksOnStart) throw new Error("this copy does not start");
  log.push(["activate", data.name, context.extension.packageJSON.version, context.extensionPath, context.extensionUri.fsPath,
    context.extension.id, typeof context.globalState.get, vscode === globalThis.shellTestVscode, helper.double(21)]);
  context.subscriptions.push({ dispose: () => log.push(["disposed", data.name]) });
}
module.exports = {
  activate,
  deactivate: () => { log.push(["deactivate", data.name]); return "saved"; },
  swappable: () => globalThis.shellTestSwappable !== false,
  release: async () => { log.push(["release", data.name]); if (data.breaksOnRelease) throw new Error("release fails"); },
};
`;

function putCopy(extensionsDir, version, data = {}, main = selfupdate.SHELL_MAIN, entry = COPY) {
  const folder = path.join(extensionsDir, `${ID}-${version}`);
  fs.mkdirSync(folder, { recursive: true });
  fs.writeFileSync(path.join(folder, "package.json"), JSON.stringify({ name: "job-finder", publisher: "cez", version, main }));
  fs.writeFileSync(path.join(folder, "extension.js"), entry);
  fs.writeFileSync(path.join(folder, "helper.js"), "module.exports = { double: (n) => n * 2 };");
  fs.writeFileSync(path.join(folder, "data.json"), JSON.stringify({ name: `copy ${version}`, ...data }));
  return folder;
}

function list(extensionsDir, version, metadata = { pinned: false }) {
  fs.writeFileSync(path.join(extensionsDir, "extensions.json"),
    JSON.stringify([{ identifier: { id: ID }, version, relativeLocation: `${ID}-${version}`, metadata }]));
}

// a window that started copy `version`, alone in the list of the default profile
function startShell(t, { version = "1.0.0", settings = {}, lastCheck } = {}) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "shell-test-"));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const extensionsDir = path.join(home, "extensions");
  const folder = putCopy(extensionsDir, version);
  list(extensionsDir, version);
  world = { settings: { "extensions.autoUpdate": true, "extensions.autoUpdateDelay": 12, ...settings } };
  Object.assign(seen, { ran: [], watchers: [], focused: () => {} });
  globalThis.shellTestLog = [];
  globalThis.shellTestVscode = fake;
  globalThis.shellTestSwappable = true;
  delete require.cache[require.resolve("../shell")];
  const shell = require("../shell");
  const stored = { [selfupdate.LAST_CHECK_KEY]: lastCheck };
  const context = Object.freeze({
    subscriptions: [], extensionPath: folder, extensionUri: fake.Uri.file(folder),
    globalStorageUri: fake.Uri.file(path.join(home, "User", "globalStorage", ID)),
    extension: Object.freeze({ id: ID, packageJSON: { version }, extensionPath: folder }),
    globalState: { get: (key) => stored[key], update: (key, value) => { stored[key] = value; return Promise.resolve(); } },
  });
  shell.activate(context);
  t.after(() => context.subscriptions.forEach((one) => one.dispose()));
  return { shell, context, extensionsDir, folder, stored, log: globalThis.shellTestLog };
}

test("the manifest starts the extension through the shell", () => {
  assert.equal(manifest.main, selfupdate.SHELL_MAIN);
  assert.ok(fs.existsSync(path.join(__dirname, "..", manifest.main)));
});

test("the shell starts the copy that VS Code started, with VS Code's own API and context", (t) => {
  const { log, folder, shell } = startShell(t);
  assert.deepEqual(log, [["activate", "copy 1.0.0", "1.0.0", folder, folder, ID, "function", true, 42]]);
  assert.equal(shell.deactivate(), "saved");
});

test("a newer copy in the profile's list takes the place of the one at work, with no restart", async (t) => {
  const { log, extensionsDir, shell, context } = startShell(t);
  const newer = putCopy(extensionsDir, "1.0.1");
  list(extensionsDir, "1.0.1");
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), true);
  assert.deepEqual(log, [["release", "copy 1.0.0"], ["disposed", "copy 1.0.0"],
    ["activate", "copy 1.0.1", "1.0.1", newer, newer, ID, "function", true, 42]]);
  assert.equal(shell.internals.runningNow().version, "1.0.1");
  // nothing newer is left: a second look changes nothing
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
});

test("the shell follows the list: a change of it, and the window coming back to the front", async (t) => {
  const { log, extensionsDir } = startShell(t);
  const [watcher] = seen.watchers;
  assert.equal(watcher.pattern.base.fsPath, extensionsDir);
  assert.equal(watcher.pattern.pattern, "extensions.json");
  putCopy(extensionsDir, "1.0.1");
  list(extensionsDir, "1.0.1");
  watcher.changed();
  await new Promise((ok) => setTimeout(ok, 50));
  assert.equal(log.at(-1)[1], "copy 1.0.1");
  putCopy(extensionsDir, "1.0.2");
  list(extensionsDir, "1.0.2");
  globalThis.shellTestSwappable = true;
  seen.focused({ focused: true });
  await new Promise((ok) => setTimeout(ok, 50));
  assert.equal(log.at(-1)[1], "copy 1.0.2");
});

test("a copy that must stay is not replaced", async (t) => {
  const { log, extensionsDir, shell, context } = startShell(t);
  putCopy(extensionsDir, "1.0.1");
  list(extensionsDir, "1.0.1");
  globalThis.shellTestSwappable = false;
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
  assert.equal(shell.internals.runningNow().version, "1.0.0");
});

test("a newer copy that cannot be read or has no shell leaves the copy at work untouched", async (t) => {
  for (const [version, main, entry] of [["1.0.1", "./extension.js", COPY], ["1.0.2", selfupdate.SHELL_MAIN, "this is not ( javascript"]]) {
    const { log, extensionsDir, shell, context } = startShell(t);
    putCopy(extensionsDir, version, {}, main, entry);
    list(extensionsDir, version);
    log.length = 0;
    assert.equal(await shell.internals.bringIn(context), false);
    assert.deepEqual(log, [], version);
    assert.equal(shell.internals.runningNow().version, "1.0.0");
  }
});

test("a newer copy that does not start gives the place back, and is not tried again in this window", async (t) => {
  const { log, extensionsDir, shell, context, folder } = startShell(t);
  putCopy(extensionsDir, "1.0.1", { breaksOnStart: true });
  list(extensionsDir, "1.0.1");
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, [["release", "copy 1.0.0"], ["disposed", "copy 1.0.0"],
    ["activate", "copy 1.0.0", "1.0.0", folder, folder, ID, "function", true, 42]]);
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), false);
  assert.deepEqual(log, []);
});

test("a copy whose release fails is still replaced", async (t) => {
  const { log, extensionsDir, shell, context, folder } = startShell(t);
  fs.writeFileSync(path.join(folder, "data.json"), JSON.stringify({ name: "copy 1.0.0", breaksOnRelease: true }));
  const first = putCopy(extensionsDir, "1.0.1", { breaksOnRelease: true });
  list(extensionsDir, "1.0.1");
  assert.equal(await shell.internals.bringIn(context), true);
  putCopy(extensionsDir, "1.0.2");
  list(extensionsDir, "1.0.2");
  log.length = 0;
  assert.equal(await shell.internals.bringIn(context), true, first);
  assert.deepEqual(log.map((line) => line.slice(0, 2)), [["release", "copy 1.0.1"], ["disposed", "copy 1.0.1"], ["activate", "copy 1.0.2"]]);
});

const NOW = Date.parse("2026-12-28T12:00:00Z");

function withMarketplace(t, shell, newest) {
  const asked = [];
  shell.internals.fetchNewest = (id) => { asked.push(id); return Promise.resolve(newest); };
  t.mock.method(Date, "now", () => NOW);
  return asked;
}

test("a version past VS Code's release delay is installed by VS Code and brought in", async (t) => {
  const { log, extensionsDir, shell, context, stored } = startShell(t);
  const asked = withMarketplace(t, shell, { version: "1.0.1", lastUpdated: NOW - 12 * HOUR_MS });
  world.onCommand = (name, id) => {
    assert.deepEqual([name, id], [selfupdate.INSTALL_COMMAND, ID]);
    putCopy(extensionsDir, "1.0.1");
    list(extensionsDir, "1.0.1");
  };
  assert.equal(await shell.internals.check(context), true);
  assert.deepEqual(asked, [ID]);
  assert.deepEqual(seen.ran, [[selfupdate.INSTALL_COMMAND, ID]]);
  assert.equal(log.at(-1)[1], "copy 1.0.1");
  assert.equal(stored[selfupdate.LAST_CHECK_KEY], NOW);
  // the next look in the same check period asks nobody
  assert.equal(await shell.internals.check(context), false);
  assert.deepEqual(asked, [ID]);
});

test("a version inside VS Code's release delay is not installed", async (t) => {
  const { shell, context } = startShell(t);
  const asked = withMarketplace(t, shell, { version: "1.0.1", lastUpdated: NOW - 12 * HOUR_MS + 1 });
  assert.equal(await shell.internals.check(context), false);
  assert.deepEqual(asked, [ID]);
  assert.deepEqual(seen.ran, []);
});

test("with the delay set to none, a version installs as soon as it is out", async (t) => {
  const { shell, context } = startShell(t, { settings: { "extensions.autoUpdateDelay": 0 } });
  withMarketplace(t, shell, { version: "1.0.1", lastUpdated: NOW });
  await shell.internals.check(context);
  assert.deepEqual(seen.ran, [[selfupdate.INSTALL_COMMAND, ID]]);
});

test("automatic updates switched off, a pinned version or a copy that must stay: the Marketplace is not asked", async (t) => {
  for (const [settings, metadata, swappable] of [[{ "extensions.autoUpdate": false }, { pinned: false }, true],
    [{ "extensions.autoUpdate": "onlySelectedExtensions" }, { pinned: false }, true], [{}, { pinned: true }, true], [{}, { pinned: false }, false]]) {
    const { shell, context, extensionsDir } = startShell(t, { settings });
    list(extensionsDir, "1.0.0", metadata);
    globalThis.shellTestSwappable = swappable;
    const asked = withMarketplace(t, shell, { version: "1.0.1", lastUpdated: 0 });
    assert.equal(await shell.internals.check(context), false);
    assert.deepEqual(asked, []);
    assert.deepEqual(seen.ran, []);
    t.mock.restoreAll();
  }
});

test("the Marketplace is not asked again inside the check period, also after a restart of the window", async (t) => {
  const { shell, context } = startShell(t, { lastCheck: NOW - selfupdate.CHECK_EVERY_MS + 1 });
  const asked = withMarketplace(t, shell, { version: "1.0.1", lastUpdated: 0 });
  assert.equal(await shell.internals.check(context), false);
  assert.deepEqual(asked, []);
});

test("no answer from the Marketplace, or a failed install, changes nothing", async (t) => {
  const { shell, context, log } = startShell(t);
  withMarketplace(t, shell, null);
  log.length = 0;
  assert.equal(await shell.internals.check(context), false);
  assert.deepEqual(seen.ran, []);
  const again = startShell(t);
  withMarketplace(t, again.shell, { version: "1.0.1", lastUpdated: 0 });
  world.onCommand = () => { throw new Error("install failed"); };
  again.log.length = 0;
  assert.equal(await again.shell.internals.check(again.context), false);
  assert.deepEqual(again.log, []);
  assert.equal(again.shell.internals.runningNow().version, "1.0.0");
});
