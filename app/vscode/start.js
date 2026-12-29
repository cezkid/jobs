// The side view's rules: which folder it may run, what a request may ask, where uv is.
// Pure (no vscode, no disk): extension.js passes what it read. Tests: node --test app/vscode/test/*.test.js
const path = require("path");

const TODAY = "Today.md";
const SETTINGS = path.join("My Settings", "Search settings.yml");
// which AI the user picked (app/ai.py): claude | chatgpt | copilot
const AI_FILE = path.join(".data", "ai");
// lines for a click that the gate refuses
const UNTRUSTED_LINE = "VS Code does not trust the folder of this window, so Job Finder waits. Open a new window (File > New Window) and click its icon there.";
const OTHER_FOLDER_LINE = "CEZ Job Finder is not in its folder any more. Close VS Code, open it again and click the icon on the left.";
// the Desktop icon's request for the side view (app/launch.py SHOW_SIDE). Older = a leftover of a start that failed
const SHOW_SIDE = path.join(".data", "show-side");
const SHOW_MAX_AGE_MS = 60 * 1000;
// view types of the pages that Job Finder's own window had
const OLD_PAGES = "cezJobFinder.";
const PREVIEW_EDITOR = "vscode.markdown.preview.editor";
// part of VS Code; a user can turn it off
const PREVIEW_EXTENSION = "vscode.markdown-language-features";
// `jobs.py open "<link>"` while this window runs (app/jobs.py send_to_window): one <id>.json per
// link, renamed in whole; whoever renames or deletes it first opens it, so never twice
const LINK_DIR = path.join(".data", "open-link");
const LINK_GLOB = "*.json";
// in place of a window's id, which is a process number (jobs.py FRONT_WINDOW)
const FRONT_WINDOW = "0";
// jobs.py takes a request back after ~2 s and opens the browser itself => older = a leftover
const LINK_MAX_AGE_MS = 10 * 1000;
// `jobs.py open <file> <link>` (job-apply's handover): {do: this, files} - each file a tab here, in
// order, answered in <id>.done once the last one shows; jobs.py opens the link only then, so the
// page ends in front. `code <file>` returns before its tab exists: the link won the race and the
// file covered it, 3 of 3 (app/docs/app-window.md #x)
const SHOW_REQUEST = "show-files";
const SHOW_MAX_FILES = 8;

// a Job Finder folder: private folders the launcher makes; any other folder is left alone
function isJobFinder(exists) {
  return exists(".data") && exists("My Resume");
}

// real paths, compared as the file system does (Windows and Mac ignore case)
function isOwnFolder({ root, first, platform, realpath }) {
  if (!root || !first) return false;
  const a = realName(root, platform, realpath);
  return a !== null && a.same === (realName(first, platform, realpath) || {}).same;
}

// the real path, and the form of it that two names of one place share on that disk
function realName(p, platform, realpath) {
  let real;
  try {
    real = realpath(p);
  } catch {
    return null;
  }
  const clean = path.normalize(real).replace(/[\\/]+$/, "");
  return { clean, same: platform === "win32" || platform === "darwin" ? clean.toLowerCase() : clean };
}

// a file's path from the folder, `/` between parts; null = not inside it
function relInside({ root, file, platform, realpath }) {
  const top = realName(root, platform, realpath);
  const inner = realName(file, platform, realpath);
  if (!top || !inner || !inner.same.startsWith(top.same + path.sep)) return null;
  return inner.clean.slice(top.clean.length + 1).split(path.sep).join("/");
}

// the one gate before any child process, write or link: a stranger's folder may carry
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

// request file jobs.py writes for the window whose chat asked: <32 hex>-<window id>.json
const REQUEST_NAME = /^[0-9a-f]{32}-(\d+)\.json$/;

function isLinkFile(name, window) {
  const found = typeof name === "string" ? REQUEST_NAME.exec(name) : null;
  return !!found && found[1] === window;
}

// a request's text => {url} (a link to open), {files} (files to show as tabs, in order), or null: unreadable, not
// http(s), unknown, or a leftover. The link goes on as the same string (a rebuilt link 404s)
function windowRequest(text, now) {
  let req;
  try {
    req = JSON.parse(text);
  } catch {
    return null;
  }
  if (!req || typeof req.t !== "number" || !(Math.abs(now - req.t) <= LINK_MAX_AGE_MS)) return null;
  if (req.do === SHOW_REQUEST) return showFiles(req.files);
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

// Setup from the extension (app/vscode/install.js runs the steps). A click starts it: nothing here
// starts a program by itself. The notice shows once per VS Code profile (globalState SETUP_ASKED).
const SETUP_COMMAND = "cezJobFinder.setup";
const OPEN_COMMAND = "cezJobFinder.open";
// the activity bar icon's views and their context keys, as package.json names them
const HOME_VIEW = "cezJobFinder.home";
const SHOW_ICON_KEY = "cezJobFinder.showIcon";
// the side view: the setup form, then Today. Its key is set while the folder holds a Job Finder that setup
// finished; the home view steps aside then
const SIDE_VIEW = "cezJobFinder.side";
const READY_KEY = "cezJobFinder.ready";
// this add-on's id in an install made before the Marketplace listing (launch.py RETIRED_EXTENSION_ID).
// A window that runs that copy holds the same commands and pages: this one registers nothing there
const RETIRED_EXTENSION_ID = "cez-job-finder.window";
const SETUP_ASKED = "cez-job-finder.setup-asked";
const SETUP_NOTICE = "Set up CEZ Job Finder on this computer?";
const SETUP_BUTTON = "Set up";
const SETUP_LATER = "Not now";
const CLICK_ICON_LINE = "CEZ Job Finder is ready: click its icon on the left of VS Code.";
const SETUP_UNSUPPORTED_LINE = "CEZ Job Finder runs on Windows and Mac computers. Open VS Code on your own Windows or Mac computer, not in a remote or Linux window, then run CEZ Job Finder: Set up there.";

// the question before setup into a folder that holds a Job Finder program or files already
function repairNotice(dir) {
  return `This folder already holds CEZ Job Finder files:\n${dir}\nSet up CEZ Job Finder there? Your private folders stay as they are. A file of yours with the same name as a program file moves to a safe folder, and setup tells you where.`;
}
const SETUP_TITLE = "Setting up CEZ Job Finder";
const SETUP_UNTRUSTED_LINE = "This window is not allowed to run programs, so CEZ Job Finder cannot be set up here. Open a new window (File > New Window), then run CEZ Job Finder: Set up there.";
const PROGRAM_FOLDER = "program";
const SETUP_TERMS = "Free and open source, provided as is, with no warranty. Installing means you accept the terms: https://jobs.enrriquez.com/terms.html";
const SETUP_AI_PROMPT = "Which AI do you use?";
const SETUP_AIS = [
  { ai: "claude", label: "Claude (Pro or Max)" },
  { ai: "chatgpt", label: "ChatGPT (Plus or Pro)" },
  { ai: "copilot", label: "GitHub Copilot Pro ($10 a month)" },
];

// setup runs on Windows and Mac, in a window on the user's own computer
function setupSupported({ platform, remoteName }) {
  return (platform === "win32" || platform === "darwin") && !remoteName;
}

// the notice: a supported window VS Code trusts (an empty one counts), on a computer with no Job Finder that
// setup finished, never shown before in this profile
function showSetupNotice({ supported, trusted, ready, asked }) {
  return supported === true && trusted === true && !ready && !asked;
}

// what the command does: unsupported (one line), hold (folder not trusted: one line, nothing runs),
// show (setup ended in the default folder: its side view) or setup
function setupAction({ supported, trusted, ready }) {
  if (supported !== true) return "unsupported";
  if (trusted !== true) return "hold";
  return ready ? "show" : "setup";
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

module.exports = {
  UNTRUSTED_LINE, OTHER_FOLDER_LINE, mayRunProgram, isOwnFolder, relInside, refusalLine, setupSupported, uvFolderToAdd, repairNotice, SETUP_UNSUPPORTED_LINE,
  PROGRAM_DIGEST, UPDATE_SKIPPED, SKIPPED_DIGEST_PREFIX, skippedDigest, skippedFiles, heldBack, programBehind,
  TODAY, SETTINGS, AI_FILE, PREVIEW_EDITOR, PREVIEW_EXTENSION, SHOW_SIDE, SHOW_MAX_AGE_MS, OLD_PAGES,
  LINK_DIR, LINK_GLOB, FRONT_WINDOW, LINK_MAX_AGE_MS, SHOW_REQUEST, SHOW_MAX_FILES,
  isJobFinder, isLinkFile, windowRequest, answerFor, uvCandidates, runJobs,
  RETIRED_EXTENSION_ID, SETUP_COMMAND, OPEN_COMMAND, HOME_VIEW, SHOW_ICON_KEY, SIDE_VIEW, READY_KEY, SETUP_ASKED, SETUP_NOTICE, SETUP_BUTTON,
  SETUP_LATER, CLICK_ICON_LINE, SETUP_TITLE, SETUP_UNTRUSTED_LINE, PROGRAM_FOLDER, SETUP_TERMS, SETUP_AIS, showSetupNotice, setupAction, setupPicks,
};
