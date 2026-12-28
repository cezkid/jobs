// Start page: which page opens as the window starts, whether Today is rebuilt first, where uv is.
// Pure (no vscode, no disk): extension.js passes what it read. Tests: node --test app/vscode/test/*.test.js
const path = require("path");

const TODAY = "Today.md";
const START_HERE = "START HERE.md";
// launcher writes both (app/launch.py mark_start_page); marker = page name, deleted once opened
const MARKER = path.join(".data", "start-page");
const STAMP = path.join(".data", "launched");
// loading splash (launcher-started, outside VS Code) closes once this file is newer than its own
// start: written when the start page shows; app/launch.py mark_ready writes it where we never run
const READY = path.join(".data", "window-ready");
const SETTINGS = path.join("My Settings", "Search settings.yml");
// which AI the user picked (app/ai.py): claude | chatgpt | copilot
const AI_FILE = path.join(".data", "ai");
// launcher: VS Code was open, so Job Finder's own profile waits for one cold start (app/launch.py)
const PROFILE_PENDING = path.join(".data", "profile-pending");
const PROFILE_PENDING_LINE = {
  darwin: "One more step: quit VS Code (Code > Quit, or Cmd+Q), then open CEZ Job Finder again.",
  other: "One more step: close every VS Code window (File > Exit), then open CEZ Job Finder again.",
};
// update shipped a newer copy of this extension while the window ran: the window keeps the one it
// started with until it closes; the next window loads the new one (app/docs/app-window.md #u). We
// write RUNNING as we start; the launcher writes INSTALLED (one line, version) once the new copy
// is in the profile (app/launch.py RUNNING_RECORD, INSTALLED_RECORD). Same words: RESTART_LINE
const RUNNING = path.join(".data", "window-running.json");
const INSTALLED = path.join(".data", "window-installed");
const RESTART_LINE = "Restart CEZ Job Finder to finish the update: close its window, then open it again from the Desktop icon.";
// folder not trusted (Restricted Mode: opened w/o the Desktop icon before the launcher marked it):
// no program runs, AI panel + PDF viewer don't run; every click says this line (extension.js
// programUv). One line + one button, no VS Code words
const UNTRUSTED_LINE = "This window isn't allowed to run Job Finder yet, so it waits. Close it and open CEZ Job Finder from its Desktop icon - after that it runs however you open it.";
const UNTRUSTED_BUTTON = "Allow it here";
const OTHER_FOLDER_LINE = "This page belongs to another folder, so CEZ Job Finder does not run it here. Open CEZ Job Finder from its Desktop icon.";
// VS Code's own page for it (Trust button); never a setting change
const UNTRUSTED_COMMAND = "workbench.trust.manage";
// Today older than this, window opened w/o the launcher (Dock, recent folders) => rebuilt
const STALE_MS = 60 * 60 * 1000;
const PREVIEW_EDITOR = "vscode.markdown.preview.editor";
// `jobs.py open "<link>"` while this window runs (app/jobs.py send_to_window): one <id>.json per
// link, renamed in whole; whoever renames or deletes it first opens it, so never twice
const LINK_DIR = path.join(".data", "open-link");
const LINK_GLOB = "*.json";
// jobs.py takes a request back after ~2 s and opens the browser itself => older = a leftover
const LINK_MAX_AGE_MS = 10 * 1000;
// `jobs.py clear-signins`: same folder, {do: this} instead of a url; answered in <id>.done
const CLEAR_REQUEST = "clear-signins";
// `jobs.py open <file> <link>` (job-apply's handover): {do: this, files} - each file a tab here, in
// order, answered in <id>.done once the last one shows; jobs.py opens the link only then, so the
// page ends in front. `code <file>` returns before its tab exists: the link won the race and the
// file covered it, 3 of 3 (app/docs/app-window.md #x)
const SHOW_REQUEST = "show-files";
const SHOW_MAX_FILES = 8;
// `apply-form fill --in-window` (trial, app/apply/window.py): attach to the tab on jobs.py's own
// holding page - only that loopback page, never a site's tab - then let it go by its session id
const ATTACH_REQUEST = "attach-form";
const DETACH_REQUEST = "detach-form";
const HOLDING_PAGE = /^http:\/\/127\.0\.0\.1:\d{1,5}\/jf-[0-9a-f]{32}$/;
const SESSION_ID = /^[\w-]{1,64}$/;

// Job Finder's own folder: private folders the launcher makes; any other folder in this profile
// is left alone
function isJobFinder(exists) {
  return exists(".data") && exists("My Resume");
}

// the folder a page belongs to is the window's own first folder: file names alone (Today.md) map to the
// pages in every folder, so a page from another folder must start nothing. Real paths, compared as the
// file system does (Windows and Mac ignore case)
function isOwnFolder({ root, first, platform, realpath }) {
  if (!root || !first) return false;
  const norm = (p) => {
    let real;
    try {
      real = realpath(p);
    } catch {
      return null;
    }
    const clean = path.normalize(real).replace(/[\\/]+$/, "");
    return platform === "win32" || platform === "darwin" ? clean.toLowerCase() : clean;
  };
  const a = norm(root);
  return a !== null && a === norm(first);
}

// the one gate before any child process, write, link or tab attach: a stranger's folder may carry
// its own app/jobs.py, so all three must hold
function mayRunProgram({ trusted, jobFinder, own }) {
  return trusted === true && jobFinder === true && own === true;
}

// plain line for a click the gate refuses; null = allowed
function refusalLine({ trusted, jobFinder, own }) {
  if (mayRunProgram({ trusted, jobFinder, own })) return null;
  return own === true && jobFinder === true ? UNTRUSTED_LINE : OTHER_FOLDER_LINE;
}

// the folder's program is behind this extension's when the digest `update.swap_in` left in .data is not
// the one the vsix carries. No digest at all counts as behind; a .git folder (developer) never is
const PROGRAM_DIGEST = path.join(".data", "program-digest");

// The update writes this file when it keeps an edit made on this computer (update.SKIPPED): a first
// line `digest: <hex>` of the program it did not swap in, then the file names. An older file has no digest.
const UPDATE_SKIPPED = path.join(".data", "update-skipped");
const SKIPPED_DIGEST_PREFIX = "digest: ";

function skippedDigest(text) {
  const first = String(text || "").split(/\r?\n/, 1)[0];
  return first.startsWith(SKIPPED_DIGEST_PREFIX) ? first.slice(SKIPPED_DIGEST_PREFIX.length).trim() : "";
}

function skippedFiles(text) {
  return String(text || "").split(/\r?\n/).filter((line) => line && !line.startsWith(SKIPPED_DIGEST_PREFIX));
}

// A skip file with no digest line comes from a program that records no digest: with none recorded,
// it holds back the carried program. With one recorded, it is a leftover and holds back nothing.
function heldBack(text, carried, recorded) {
  const named = skippedDigest(text);
  if (named || !String(text || "").trim()) return named;
  return (recorded || "").trim() ? "" : (carried || "").trim();
}

// skipped = the program that the skip file holds back, "" when none: only the carried program stops the update
function programBehind({ hasGit, carried, recorded, skipped }) {
  const mine = (carried || "").trim();
  return !hasGit && mine !== "" && mine !== (skipped || "").trim() && mine !== (recorded || "").trim();
}

// marker = launcher's pick, already rebuilt; only our two pages, whatever else the file says
function choosePage({ marker, settingsExist, todayExists }) {
  const named = (marker || "").trim();
  if (named === TODAY || named === START_HERE) return named;
  return settingsExist && todayExists ? TODAY : START_HERE;
}

// launcher rebuilt it moments ago (marker) => never a second rebuild fighting over today.lock
function needsRefresh({ marker, settingsExist, todayMtime, stampMtime, now }) {
  if (marker || !settingsExist) return false;
  if (todayMtime == null) return true;
  if (stampMtime != null && todayMtime < stampMtime) return true;
  return now - todayMtime > STALE_MS;
}

// ready signal: where + what to write. The splash reads only the file's time; the text is for a
// person looking into .data
function readyFile(root, now) {
  return { file: path.join(root, READY), text: `${new Date(now).toISOString()}\n` };
}

// what this window runs, for jobs.py (app/launch.py window_behind): pid = extension host, gone
// once the window closes
function runningRecord(root, { version, pid, now }) {
  return { file: path.join(root, RUNNING), text: `${JSON.stringify({ version, pid, at: new Date(now).toISOString() })}\n` };
}

// "0.25.1" => [0, 25, 1]; anything else => null
function versionParts(text) {
  const parts = String(text == null ? "" : text).trim().split(".");
  return parts.every((p) => /^\d+$/.test(p)) ? parts.map(Number) : null;
}

// newer copy installed than the one running => the line Today shows; else null (never a reload:
// it would cut off a chat mid-answer)
function restartLine({ own, installed }) {
  const a = versionParts(own);
  const b = versionParts(installed);
  if (!a || !b) return null;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    const d = (b[i] || 0) - (a[i] || 0);
    if (d) return d > 0 ? RESTART_LINE : null;
  }
  return null;
}

// request file jobs.py writes: <32 hex>-<window id>.json for one window (the one whose chat asked), or
// <32 hex>.json for Job Finder's own window
const REQUEST_NAME = /^[0-9a-f]{32}(?:-(\d+))?\.json$/;

function isLinkFile(name, { window = null, jobFinderWindow = true } = {}) {
  const found = typeof name === "string" ? REQUEST_NAME.exec(name) : null;
  if (!found) return false;
  return found[1] === undefined ? jobFinderWindow : found[1] === window;
}

// a request's text => {url} (a link to open), {clear: true} (empty the window's sign-ins),
// {files} (files to show as tabs, in order),
// {attach: holding page url} / {detach: session id} (the in-window fill trial), or null:
// unreadable, not http(s), unknown, or a leftover. The link goes on as the same string (a rebuilt
// link 404s)
function windowRequest(text, now) {
  let req;
  try {
    req = JSON.parse(text);
  } catch {
    return null;
  }
  if (!req || typeof req.t !== "number" || !(Math.abs(now - req.t) <= LINK_MAX_AGE_MS)) return null;
  if (req.do === CLEAR_REQUEST) return { clear: true };
  if (req.do === SHOW_REQUEST) return showFiles(req.files);
  if (req.do === ATTACH_REQUEST) return typeof req.url === "string" && HOLDING_PAGE.test(req.url) ? { attach: req.url } : null;
  if (req.do === DETACH_REQUEST) return typeof req.session === "string" && SESSION_ID.test(req.session) ? { detach: req.session } : null;
  if (req.do !== undefined || typeof req.url !== "string") return null;
  let scheme;
  try {
    scheme = new URL(req.url).protocol;
  } catch {
    return null;
  }
  return scheme === "https:" || scheme === "http:" ? { url: req.url } : null;
}

// files of a show-files request: 1-8 absolute paths, nothing else (a link is never a file here)
function showFiles(files) {
  const ok = Array.isArray(files) && files.length >= 1 && files.length <= SHOW_MAX_FILES
    && files.every((f) => typeof f === "string" && !f.includes("\0") && (path.posix.isAbsolute(f) || path.win32.isAbsolute(f)) && !/^[a-z][\w+.-]+:\/\//i.test(f));
  return ok ? { files: [...files] } : null;
}

// <id>.json => where the window answers a request: <id>.done, written whole
function answerFor(file, answer) {
  const done = file.replace(/\.json$/, ".done");
  return { temp: `${done}.tmp`, done, text: JSON.stringify(answer) };
}

// the request and the name a window claims it under
function sayRequestPaths(root) {
  const file = path.join(root, SAY_REQUEST);
  return { file, taken: `${file}.taken` };
}

// what the side view writes for a say button; written whole (temp, then renamed). pid keeps the temp
// name of two windows apart
function sayRequestFile(root, words, now, pid) {
  const { file } = sayRequestPaths(root);
  return { file, temp: `${file}.${pid}.tmp`, text: JSON.stringify({ t: now, words }) };
}

// true once the file is gone (a window took it), false when it is still there after limit ms
async function gone(file, { exists, limit, every = SAY_POLL_MS, wait = (ms) => new Promise((ok) => setTimeout(ok, ms)) }) {
  for (let waited = 0; exists(file); waited += every) {
    if (waited >= limit) return false;
    await wait(every);
  }
  return true;
}

// a say request's text => its words, or null: unreadable, a leftover, not short plain words
function sayRequest(text, now) {
  let req;
  try {
    req = JSON.parse(text);
  } catch {
    return null;
  }
  if (!req || typeof req.t !== "number" || !(Math.abs(now - req.t) <= SAY_MAX_AGE_MS)) return null;
  return typeof req.words === "string" && req.words.length > 0 && req.words.length <= SAY_MAX_CHARS ? req.words : null;
}

// Setup from the extension (app/vscode/install.js runs the steps). A click starts it: nothing here
// starts a program by itself. The notice shows once per VS Code profile (globalState SETUP_ASKED).
const SETUP_COMMAND = "cezJobFinder.setup";
const OPEN_COMMAND = "cezJobFinder.open";
// the activity bar icon's views and their context keys, as package.json names them
const HOME_VIEW = "cezJobFinder.home";
const SHOW_ICON_KEY = "cezJobFinder.showIcon";
const STARTABLE_KEY = "cezJobFinder.startable";
// the side view: Today in the side bar of a window that is not Job Finder's own. Its key is set while the
// default folder is Job Finder's, with a program and search settings; the home view steps aside then
const SIDE_VIEW = "cezJobFinder.side";
const HAS_TODAY_KEY = "cezJobFinder.hasToday";
// a say button of the side view: {t, words} for the chat of the Job Finder window. That window's cold
// start takes longer than a link request lives
const SAY_REQUEST = path.join(".data", "say-request.json");
const SAY_MAX_AGE_MS = 2 * 60 * 1000;
const SAY_MAX_CHARS = 400;
// how long the side view waits to see a window take the request, and how often it looks
const SAY_TAKE_WAIT_MS = 15 * 1000;
const SAY_POLL_MS = 100;
// this add-on's id in an install made before the Marketplace listing (launch.py RETIRED_EXTENSION_ID).
// A window that runs that copy holds the same commands and pages: this one registers nothing there
const RETIRED_EXTENSION_ID = "cez-job-finder.window";
const SETUP_ASKED = "cez-job-finder.setup-asked";
const SETUP_NOTICE = "Set up CEZ Job Finder on this computer?";
const SETUP_BUTTON = "Set up";
const SETUP_LATER = "Not now";
const OPEN_BUTTON = "Open CEZ Job Finder";
const SETUP_UNSUPPORTED_LINE = "CEZ Job Finder runs on Windows and Mac computers. Open VS Code on your own Windows or Mac computer, not in a remote or Linux window, then run CEZ Job Finder: Set up there.";

// the question before "open": names the folder whose program starts
function openNotice(dir) {
  return `CEZ Job Finder is already set up in this folder:\n${dir}\nOpen it from there?`;
}

// the question before setup into a folder that holds a Job Finder program or files already
function repairNotice(dir) {
  return `This folder already holds CEZ Job Finder files:\n${dir}\nSet up CEZ Job Finder there? Your private folders stay as they are. A file of yours with the same name as a program file moves to a safe folder, and setup tells you where.`;
}
const SETUP_TITLE = "Setting up CEZ Job Finder";
const OPEN_TITLE = "Opening CEZ Job Finder";
const SETUP_UNTRUSTED_LINE = "This window is not allowed to run programs, so CEZ Job Finder cannot be set up here. Open a new window (File > New Window), then run CEZ Job Finder: Set up there.";
const PROGRAM_FOLDER = "program";
const SETUP_TERMS = "Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html";
const SETUP_AI_PROMPT = "Which AI do you use?";
const SETUP_AIS = [
  { ai: "claude", label: "Claude (Pro or Max)", signIn: "In the chat on the right, click Sign in and use your Claude Pro or Max account." },
  { ai: "chatgpt", label: "ChatGPT (Plus or Pro)", signIn: "In the chat on the right, click Sign in and use your ChatGPT Plus or Pro account." },
  { ai: "copilot", label: "GitHub Copilot Pro ($10 a month)", signIn: "In the chat on the right, click Sign in, then pick Claude Sonnet in the model list under the chat box. No GitHub account? Make one with your Google or Apple account." },
];

// setup runs on Windows and Mac, in a window on the user's own computer
function setupSupported({ platform, remoteName }) {
  return (platform === "win32" || platform === "darwin") && !remoteName;
}

// the notice: a supported window VS Code trusts (an empty one counts), outside a Job Finder folder,
// on a computer whose default folder holds no startable program, never shown before in this profile
function showSetupNotice({ supported, trusted, inFolder, defaultStartable, asked }) {
  return supported === true && trusted === true && !inFolder && !defaultStartable && !asked;
}

// what the command does: unsupported (one line), hold (folder not trusted: one line, nothing runs),
// open (the default folder holds a program and its start script: that script) or setup
function setupAction({ supported, trusted, defaultStartable }) {
  if (supported !== true) return "unsupported";
  if (trusted !== true) return "hold";
  return defaultStartable ? "open" : "setup";
}

// the AI pick list: the terms line as its title, one item per AI, the folder named in full
function setupPicks(dir) {
  const where = dir ? ` CEZ Job Finder goes to ${dir}.` : "";
  return { title: SETUP_TERMS, placeHolder: SETUP_AI_PROMPT + where, items: SETUP_AIS.map(({ ai, label }) => ({ label, ai })) };
}

// Windows and Mac: uv's own folder is no part of the PATH a VS Code that started earlier has. The folder
// to put in front when uv is missing from PATH but sits in ~/.local/bin, else null
function uvFolderToAdd({ platform, home, envPath, exists }) {
  const win = platform === "win32";
  const join = win ? path.win32.join : path.posix.join;
  const exe = win ? "uv.exe" : "uv";
  const dir = join(home, ".local", "bin");
  const onPath = (envPath || "").split(win ? ";" : ":").filter(Boolean);
  const norm = (p) => (win ? p.toLowerCase() : p);
  if (onPath.some((d) => exists(join(d, exe)))) return null;
  if (onPath.some((d) => norm(d.replace(/[\\/]+$/, "")) === norm(dir))) return null;
  return exists(join(dir, exe)) ? dir : null;
}

function signInLine(ai) {
  const found = SETUP_AIS.find((a) => a.ai === ai);
  return found ? found.signIn : null;
}

// Desktop icon + Dock carry a short PATH => uv's install spots first, PATH last
function uvCandidates({ platform, home, userProfile, envPath }) {
  const win = platform === "win32";
  const join = win ? path.win32.join : path.posix.join;
  const exe = win ? "uv.exe" : "uv";
  const spots = win
    ? [userProfile || home].filter(Boolean).map((h) => join(h, ".local", "bin"))
    : [join(home, ".local", "bin"), "/opt/homebrew/bin", "/usr/local/bin"];
  const onPath = (envPath || "").split(win ? ";" : ":").filter(Boolean);
  return [...new Set([...spots, ...onPath].map((dir) => join(dir, exe)))];
}

// `uv run app/jobs.py ...args` in the Job Finder folder => Promise of its output; rejects on a
// non-zero exit or timeout. execFile = child_process.execFile (passed in: this file stays pure)
function runJobs({ execFile, uv, root, args, timeout = 60000, env = undefined }) {
  return new Promise((ok, no) => {
    execFile(uv, ["run", "app/jobs.py", ...args], { cwd: root, windowsHide: true, timeout, env },
      (err, stdout) => (err ? no(err) : ok(String(stdout || ""))));
  });
}

function samePath(a, b, platform) {
  const norm = (p) => (platform === "win32" ? path.win32.normalize(p).toLowerCase() : path.posix.normalize(p));
  return norm(a) === norm(b);
}

// tabs: [{kind: text|custom|webview, fsPath?, viewType?, label}] => the page's formatted tab, if
// one came back from last time (reveal it, never a second), and its plain-text tabs (closed)
function pageTabs(tabs, pagePath, platform) {
  const name = (platform === "win32" ? path.win32 : path.posix).basename(pagePath);
  const mine = (t) => t.fsPath && samePath(t.fsPath, pagePath, platform);
  const formatted = tabs.find((t) => (t.kind === "custom" && mine(t))
    || (t.kind === "webview" && t.label === `Preview ${name}`)) || null;
  return { formatted, text: tabs.filter((t) => t.kind === "text" && mine(t)) };
}

// chat extension started in the background once the page shows => first Today button doesn't wait
// for it (owner 2026-10-03). view = its chat view's open command, run only if activation alone
// leaves the view unloaded (app-window.md k). Copilot's chat is built in: nothing to start.
const WARM = {
  claude: { id: "anthropic.claude-code", view: true },
  chatgpt: { id: "openai.chatgpt", view: false },
};

function warmUpPlan(ai) {
  return WARM[ai] || null;
}

module.exports = {
  RUNNING, INSTALLED, RESTART_LINE, runningRecord, versionParts, restartLine,
  PROFILE_PENDING, PROFILE_PENDING_LINE, UNTRUSTED_LINE, UNTRUSTED_BUTTON, UNTRUSTED_COMMAND, OTHER_FOLDER_LINE, mayRunProgram,
  isOwnFolder, refusalLine, setupSupported, uvFolderToAdd, openNotice, repairNotice, SETUP_UNSUPPORTED_LINE,
  PROGRAM_DIGEST, UPDATE_SKIPPED, SKIPPED_DIGEST_PREFIX, skippedDigest, skippedFiles, heldBack, programBehind,
  TODAY, START_HERE, MARKER, STAMP, READY, SETTINGS, AI_FILE, STALE_MS, PREVIEW_EDITOR, WARM,
  LINK_DIR, LINK_GLOB, LINK_MAX_AGE_MS, CLEAR_REQUEST, SHOW_REQUEST, SHOW_MAX_FILES, ATTACH_REQUEST, DETACH_REQUEST,
  isJobFinder, choosePage, needsRefresh, readyFile, isLinkFile, windowRequest, answerFor, uvCandidates, runJobs, pageTabs,
  warmUpPlan,
  RETIRED_EXTENSION_ID, SETUP_COMMAND, OPEN_COMMAND, HOME_VIEW, SHOW_ICON_KEY, STARTABLE_KEY, SETUP_ASKED, SETUP_NOTICE, SETUP_BUTTON, SETUP_LATER, OPEN_BUTTON, SETUP_TITLE, OPEN_TITLE, SETUP_UNTRUSTED_LINE,
  PROGRAM_FOLDER, SETUP_TERMS, SETUP_AIS, showSetupNotice, setupAction, setupPicks, signInLine,
  SIDE_VIEW, HAS_TODAY_KEY, SAY_REQUEST, SAY_MAX_AGE_MS, SAY_MAX_CHARS, SAY_TAKE_WAIT_MS, SAY_POLL_MS,
  sayRequestPaths, sayRequestFile, sayRequest, gone,
};
