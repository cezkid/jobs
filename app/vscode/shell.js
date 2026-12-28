// The extension's entry. It runs the newest copy of the extension that this profile holds, and brings a
// newer copy in while the window stays open. Contract with a copy: app/docs/app-window.md "Own update".
const vscode = require("vscode");
const fs = require("fs");
const https = require("https");
const path = require("path");
const vm = require("vm");
const selfupdate = require("./selfupdate");

const ENTRY = "extension.js";
const MODULE_ARGS = ["module", "exports", "require", "__filename", "__dirname"];

// { folder, version, copy, context }: the copy at work now
let running = null;
let swapping = false;
let checking = false;
// versions that did not start here: tried once in a window, never in a loop
const failed = new Set();

// A copy's modules, read from its own folder. They get this extension's `vscode`: VS Code gives its
// API by the folder of the file that asks, and it knows only the folder that it started.
function loadCopy(folder) {
  const loaded = new Map();
  const fileOf = (dir, name) => {
    const at = path.join(dir, name);
    return path.extname(at) ? at : `${at}.js`;
  };
  const load = (file) => {
    if (loaded.has(file)) return loaded.get(file).exports;
    const mod = { exports: {} };
    loaded.set(file, mod);
    const text = fs.readFileSync(file, "utf8");
    if (path.extname(file) === ".json") {
      mod.exports = JSON.parse(text);
      return mod.exports;
    }
    const dir = path.dirname(file);
    const ask = (name) => (name === "vscode" ? vscode : name.startsWith(".") ? load(fileOf(dir, name)) : require(name));
    vm.compileFunction(text, MODULE_ARGS, { filename: file })(mod, mod.exports, ask, file, dir);
    return mod.exports;
  };
  return load(path.join(folder, ENTRY));
}

function readText(file) {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    return "";
  }
}

// what a copy takes as its context: VS Code's own, with the copy's folder, version and its own list to dispose
function copyContext(context, folder, pkg) {
  const at = { extensionPath: { value: folder }, extensionUri: { value: vscode.Uri.file(folder) } };
  return Object.create(context, {
    ...at, subscriptions: { value: [] },
    extension: { value: Object.create(context.extension, { ...at, packageJSON: { value: pkg } }) },
    asAbsolutePath: { value: (relative) => path.join(folder, relative) },
  });
}

function disposeAll(subscriptions) {
  for (const one of subscriptions.splice(0).reverse()) {
    try {
      one.dispose();
    } catch {}
  }
}

function startCopy(context, folder, copy = loadCopy(folder)) {
  const pkg = JSON.parse(fs.readFileSync(path.join(folder, selfupdate.PACKAGE), "utf8"));
  const own = copyContext(context, folder, pkg);
  try {
    copy.activate(own);
  } catch (broken) {
    disposeAll(own.subscriptions);
    throw broken;
  }
  return { folder, version: pkg.version, copy, context: own };
}

function mayChange() {
  return !!running && typeof running.copy.swappable === "function" && running.copy.swappable() === true;
}

function manifestOf(context) {
  return selfupdate.manifestPath({ copyFolder: context.extensionPath, globalStoragePath: context.globalStorageUri.fsPath });
}

function installedNow(context) {
  return selfupdate.installedCopy(readText(manifestOf(context)), { id: context.extension.id, extensionsDir: path.dirname(context.extensionPath) });
}

// the copy this profile's list names, when it is newer than the one at work: loaded first, so a copy
// that cannot load leaves the one at work alone. true = the newer copy is at work now
async function bringIn(context) {
  if (swapping || !mayChange()) return false;
  const target = selfupdate.swapTarget({ running: running.version, installed: installedNow(context), failed });
  if (!target) return false;
  swapping = true;
  const from = running;
  try {
    if (!selfupdate.isShellCopy(readText(path.join(target.folder, selfupdate.PACKAGE)), target.version)) throw new Error("not a copy for this shell");
    const copy = loadCopy(target.folder);
    await Promise.resolve().then(() => from.copy.release()).catch(() => {});
    disposeAll(from.context.subscriptions);
    try {
      running = startCopy(context, target.folder, copy);
      return true;
    } catch {
      failed.add(target.version);
      running = startCopy(context, from.folder);
      return false;
    }
  } catch {
    failed.add(target.version);
    return false;
  } finally {
    swapping = false;
  }
}

// The Marketplace is asked for this extension's newest version, and VS Code installs it, only as VS Code's
// own update settings allow: automatic updates on, this extension not pinned, the release delay over.
async function check(context) {
  if (checking || !mayChange()) return false;
  const now = Date.now();
  if (!selfupdate.checkDue({ last: context.globalState.get(selfupdate.LAST_CHECK_KEY), now })) return false;
  const settings = vscode.workspace.getConfiguration(selfupdate.SETTINGS);
  const installed = installedNow(context);
  if (!installed || !selfupdate.updatesAllowed({ autoUpdate: settings.get(selfupdate.AUTO_UPDATE), pinned: installed.pinned })) return false;
  checking = true;
  try {
    await context.globalState.update(selfupdate.LAST_CHECK_KEY, now);
    const newest = await internals.fetchNewest(context.extension.id);
    if (!selfupdate.installNow({ newest, installed: installed.version, delayHours: settings.get(selfupdate.AUTO_UPDATE_DELAY), now })) return false;
    await vscode.commands.executeCommand(selfupdate.INSTALL_COMMAND, context.extension.id);
    return await bringIn(context);
  } catch {
    return false;
  } finally {
    checking = false;
  }
}

// VS Code, the start script or another window can install a newer copy: the list changes, and this window follows
function follow(context) {
  const manifest = manifestOf(context);
  const look = () => { bringIn(context).catch(() => {}); };
  const ask = () => { check(context).catch(() => {}); };
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(path.dirname(manifest)), path.basename(manifest)));
  const first = setTimeout(ask, selfupdate.FIRST_CHECK_AFTER_MS);
  const every = setInterval(() => { look(); ask(); }, selfupdate.CHECK_EVERY_MS);
  first.unref();
  every.unref();
  context.subscriptions.push(watcher, watcher.onDidCreate(look), watcher.onDidChange(look),
    vscode.window.onDidChangeWindowState((state) => { if (state.focused) { look(); ask(); } }),
    { dispose: () => { clearTimeout(first); clearInterval(every); } });
}

function activate(context) {
  running = startCopy(context, context.extensionPath);
  follow(context);
}

function deactivate() {
  const copy = running && running.copy;
  return copy && typeof copy.deactivate === "function" ? copy.deactivate() : undefined;
}

// a test puts its own answer in place of the Marketplace
const internals = {
  fetchNewest: (id) => selfupdate.fetchNewest(https.request, id),
  runningNow: () => running,
  bringIn, check,
};

module.exports = { activate, deactivate, internals };
