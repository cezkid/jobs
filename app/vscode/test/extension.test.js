// node --test app/vscode/test/*.test.js: extension.js against a fake `vscode`
const test = require("node:test");
const assert = require("node:assert");
const os = require("node:os");
const path = require("node:path");
const Module = require("node:module");
const start = require("../start");
const install = require("../install");
const manifest = require("../package.json");

// a setup command that has not ended by now waits for a message nobody answers
const HELD_AFTER_MS = 2000;
const quiet = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : quiet()), apply: () => quiet() });
const withFallback = (o) => new Proxy(o, { get: (t, k) => (k in t ? t[k] : quiet()) });
const seen = { commands: {}, contexts: [], messages: [], errors: [] };
let world = {};
const fake = withFallback({
  extensions: withFallback({ getExtension: (id) => (world.retiredListed && id === start.RETIRED_EXTENSION_ID ? { id } : undefined) }),
  workspace: withFallback({ workspaceFolders: undefined, isTrusted: true }),
  commands: withFallback({
    registerCommand: (name, run) => { seen.commands[name] = run; return { dispose() {} }; },
    executeCommand: (name, ...args) => { if (name === "setContext") seen.contexts.push(args); return Promise.resolve(); },
  }),
  window: withFallback({
    showInformationMessage: (text, ...rest) => { seen.messages.push([text, ...rest]); return world.answer(text); },
    showErrorMessage: (text, ...rest) => { seen.errors.push([text, ...rest]); return Promise.resolve(); },
    showQuickPick: () => Promise.resolve(world.pick),
    withProgress: (options, run) => run({ report() {} }),
  }),
});
const load = Module._load;
Module._load = function (request, ...rest) { return request === "vscode" ? fake : load.call(this, request, ...rest); };
const extension = require("../extension");

function activate(t, state) {
  world = state;
  Object.assign(seen, { commands: {}, contexts: [], messages: [], errors: [] });
  t.mock.method(start, "showSetupNotice", () => false);
  extension.activate({ subscriptions: [], extensionUri: { fsPath: "." }, globalState: { get: () => undefined, update: () => Promise.resolve() } });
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
  t.mock.method(start, "setupAction", () => "setup");
  t.mock.method(install, "jobsFolder", () => path.join(os.tmpdir(), "no-job-finder-folder-here"));
  t.mock.method(install, "folderCharacterLine", () => null);
  t.mock.method(install, "isJobFinderFolder", () => false);
  t.mock.method(install, "codeBinDir", () => null);
  t.mock.method(install, "setUp", async () => result);
}

test("setup says in one message where it kept the user's files and how to sign in, and does not wait for it", async (t) => {
  const kept = install.SAY.filesKept("the kept folder");
  setUpGives(t, { ok: true, replaced: "the kept folder" });
  // the message is never answered: a person reads it later, or never
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: (text) => (text.startsWith(kept) ? new Promise(() => {}) : Promise.resolve()) });
  let limit;
  const held = new Promise((resolve) => { limit = setTimeout(resolve, HELD_AFTER_MS, "held"); });
  const outcome = await Promise.race([seen.commands[start.SETUP_COMMAND](), held]);
  clearTimeout(limit);
  assert.notStrictEqual(outcome, "held", "the setup command waits for an answer to the message");
  assert.deepStrictEqual([seen.messages, seen.errors], [[[`${kept} ${start.signInLine("claude")}`]], []]);
});

test("a setup that fails says in one message what failed and where it kept the user's files", async (t) => {
  setUpGives(t, { ok: false, step: "environment", line: install.FAIL.ready, replaced: "the kept folder" });
  activate(t, { retiredListed: false, pick: { ai: "claude" }, answer: () => Promise.resolve() });
  await seen.commands[start.SETUP_COMMAND]();
  assert.deepStrictEqual([seen.messages, seen.errors], [[], [[`${install.FAIL.ready} ${install.SAY.filesKept("the kept folder")}`]]]);
});
