const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const selfupdate = require("./selfupdate");

const ENTRY = "extension.js";
const MODULE_ARGS = ["module", "exports", "require", "__filename", "__dirname"];
const RETRY_EVERY_MS = 60 * 60 * 1000;
const BROKEN_LINE = "CEZ Job Finder stopped during an update. Close VS Code and open it again.";

// { folder, version, copy, context, started }: the copy at work now
let running = null;
let swapping = false;
// true when the list names the copy that this window started: only then is the list this window's own
let follows = false;
// versions that did not start here: tried once in a window, never in a loop
const failed = new Set();
// the list as last looked at: an unchanged list is not read again
let settled = null;
// the package file of the copy that this window started: VS Code keeps its views and commands
let windowPackage = null;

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
    try {
      const text = fs.readFileSync(file, "utf8");
      if (path.extname(file) === ".json") {
        mod.exports = JSON.parse(text);
        return mod.exports;
      }
      const dir = path.dirname(file);
      const ask = (name) => (name === "vscode" ? vscode : name.startsWith(".") ? load(fileOf(dir, name)) : require(name));
      vm.compileFunction(text, MODULE_ARGS, { filename: file })(mod, mod.exports, ask, file, dir);
      return mod.exports;
    } catch (broken) {
      // as Node: a module that did not load is asked for again, not served half made
      loaded.delete(file);
      throw broken;
    }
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

// What a copy takes as its context: VS Code's own, with the copy's folder, version and its own list to
// dispose. `extension` is a plain object: VS Code's own keeps private fields, which a child object cannot read.
function copyContext(context, folder, pkg) {
  const own = context.extension;
  const extensionUri = vscode.Uri.file(folder);
  const extension = { id: own.id, extensionKind: own.extensionKind, extensionPath: folder, extensionUri, packageJSON: pkg,
    get isActive() { return own.isActive; }, get exports() { return own.exports; }, activate: () => own.activate() };
  return Object.create(context, {
    extensionPath: { value: folder }, extensionUri: { value: extensionUri }, subscriptions: { value: [] },
    extension: { value: extension }, asAbsolutePath: { value: (relative) => path.join(folder, relative) },
  });
}

function disposeAll(subscriptions) {
  for (const one of subscriptions.splice(0).reverse()) {
    try {
      one.dispose();
    } catch {}
  }
}

// started = what the copy's own activate gave back: a promise when the copy starts in steps
function startCopy(context, folder, copy = loadCopy(folder)) {
  const pkg = JSON.parse(fs.readFileSync(path.join(folder, selfupdate.PACKAGE), "utf8"));
  const own = copyContext(context, folder, pkg);
  try {
    return { folder, version: pkg.version, copy, context: own, started: copy.activate(own) };
  } catch (broken) {
    disposeAll(own.subscriptions);
    throw broken;
  }
}

function mayChange() {
  return follows && !!running && typeof running.copy.swappable === "function" && running.copy.swappable() === true;
}

function listed(context) {
  return selfupdate.installedCopy(readText(selfupdate.manifestPath(context.extensionPath)),
    { id: context.extension.id, extensionsDir: path.dirname(context.extensionPath) });
}

function listStamp(context) {
  try {
    const { mtimeMs, size } = fs.statSync(selfupdate.manifestPath(context.extensionPath));
    return `${mtimeMs}:${size}`;
  } catch {
    return null;
  }
}

// The copy that the list names, when it is newer than the one at work, takes its place. It is loaded
// first, so a copy that cannot load leaves the one at work alone. Resolves true when the newer copy is at work.
async function bringIn(context) {
  if (swapping || !mayChange()) return false;
  const stamp = listStamp(context);
  if (stamp !== null && stamp === settled) return false;
  settled = stamp;
  const target = selfupdate.swapTarget({ running: running.version, installed: listed(context), failed });
  if (!target || !selfupdate.fitsWindow(readText(path.join(target.folder, selfupdate.PACKAGE)), target.version, windowPackage)) return false;
  swapping = true;
  const from = running;
  let handedOver = false;
  try {
    const copy = loadCopy(target.folder);
    if ((await from.copy.release()) !== true) {
      failed.add(target.version);
      return false;
    }
    handedOver = true;
    disposeAll(from.context.subscriptions);
    try {
      running = startCopy(context, target.folder, copy);
      await running.started;
      return true;
    } catch {
      failed.add(target.version);
      if (running !== from) disposeAll(running.context.subscriptions);
      running = startCopy(context, from.folder);
      return false;
    }
  } catch {
    if (handedOver) vscode.window.showErrorMessage(BROKEN_LINE);
    return false;
  } finally {
    swapping = false;
  }
}

// VS Code, the start script or another window installs a newer copy: the list changes, and this window follows
function follow(context) {
  const manifest = selfupdate.manifestPath(context.extensionPath);
  const look = () => { bringIn(context).catch(() => {}); };
  const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(path.dirname(manifest)), path.basename(manifest)));
  // a copy that had to stay (setup, a click not saved yet) is asked again
  const again = setInterval(() => { settled = null; look(); }, RETRY_EVERY_MS);
  again.unref();
  context.subscriptions.push(watcher, watcher.onDidCreate(look), watcher.onDidChange(look),
    vscode.window.onDidChangeWindowState((state) => { if (state.focused) look(); }),
    { dispose: () => clearInterval(again) });
}

// contract between the shell and a copy: app/docs/app-window.md #Own update
function activate(context) {
  running = startCopy(context, context.extensionPath);
  windowPackage = running.context.extension.packageJSON;
  const named = listed(context);
  follows = !!named && named.version === running.version && selfupdate.sameFolder(named.folder, context.extensionPath, process.platform);
  if (follows) follow(context);
  return running.started;
}

async function deactivate() {
  if (!running) return;
  const { copy, context } = running;
  try {
    if (typeof copy.deactivate === "function") await copy.deactivate();
  } finally {
    disposeAll(context.subscriptions);
  }
}

const internals = { runningNow: () => running, bringIn };

module.exports = { activate, deactivate, internals };
