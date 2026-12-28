// Setup steps of CEZ Job Finder, ported from app/install/install-windows.ps1 + install-mac.sh.
// Pure of `vscode`: every step takes fs, download and exec as parameters (tests pass fakes).
// Tests: node --test app/vscode/test/*.test.js
const path = require("node:path");
const crypto = require("node:crypto");

const UV_VERSION = "0.14.0";
// sha256 of each release asset, from the release's own asset digests (gh release view --repo astral-sh/uv)
const UV_ASSETS = {
  "win32-x64": { name: "uv-x86_64-pc-windows-msvc.zip", sha256: "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f" },
  "win32-arm64": { name: "uv-aarch64-pc-windows-msvc.zip", sha256: "8499027486706f43a068b484e8ff22cc2eafe84d9207da46de848832544ff404" },
  "darwin-x64": { name: "uv-x86_64-apple-darwin.tar.gz", sha256: "07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45" },
  "darwin-arm64": { name: "uv-aarch64-apple-darwin.tar.gz", sha256: "9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1" },
};
const UV_URL = `https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/`;
const UV_PROGRAMS = ["uv", "uvx", "uvw"];
const EXECUTABLE_MODE = 0o755;
const STEP_TIMEOUT_MS = 5 * 60 * 1000;
// the uv archives of the pinned release are under 18 MB
const MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024;

const AI_WORDS = ["claude", "chatgpt", "copilot"];
const AI_EXTENSIONS = { claude: "anthropic.claude-code", chatgpt: "openai.chatgpt", copilot: "" };
const PDF_VIEWER = "tomoki1207.pdf";
// never copied over: the user's own files + what the program makes itself
const PRIVATE = ["My Resume", "My Jobs", "My Settings", ".data", ".venv"];
// what marks a Job Finder folder: .venv alone is made by any Python project
const FOLDER_MARKS = PRIVATE.filter((entry) => entry !== ".venv");
// files an operating system puts into a folder by itself
const OS_LITTER = [".DS_Store", "Thumbs.db", "desktop.ini"];
const START_SCRIPT = {
  win32: path.join("app", "install", "start-windows.bat"),
  darwin: path.join("app", "install", "start-mac.sh"),
};
const PROGRAM_ENTRY = path.join("app", "jobs.py");
const PROGRAM_LAST = "app";
const STAGING_FOLDER = path.join(".data", "program-new");
const STAGING_LOCK = path.join(".data", "program-new.lock");
const STAGING_MARK = ".complete-";
// there from the first program file until the last step ended: a folder that holds it is not set up yet
const SETUP_RUNS = path.join(".data", "setup-running");
// app/update.py DIGEST: the program that the folder holds
const PROGRAM_DIGEST = path.join(".data", "program-digest");
const REPLACED_PREFIX = "replaced-";
// app/vscode_ext.py writes it beside the program folder: the relative path of each program file
const PROGRAM_LIST = "program-files.json";
const LOCK_TRIES = 3;
const PID_NAME = /^\d+$/;
const PATH_SEPARATOR = /[\\/]/;
// a root or a drive, by Windows rules
const PATH_ANCHOR = /^([\\/]|.:)/;
// the user's own copies of these survive a replaced entry, as app/update.py KEEP does
const KEEP_FILES = [path.join(".claude", "settings.local.json"), path.join(".vscode", "settings.json")];
const DEFAULT_FOLDER_NAME = "jobs";

const SAY = {
  uvFound: "uv is ready.",
  uvInstalled: "uv is installed.",
  folderReady: (dir) => `CEZ Job Finder goes to ${dir}.`,
  programCopied: "CEZ Job Finder is on this computer.",
  programReplaced: (folder) => `CEZ Job Finder is on this computer. Your files with the same names are kept in ${folder}.`,
  programKept: "CEZ Job Finder is already on this computer. The next task you start from the side tab brings it up to date.",
  filesKept: (folder) => `Your files that had the same names as CEZ Job Finder's files are kept in ${folder}.`,
  environmentReady: "CEZ Job Finder is ready to run.",
  extensionsReady: "Your AI's chat is in VS Code.",
  iconDone: "The CEZ Job Finder icon is on your Desktop.",
  iconSkipped: "Your computer did not let CEZ Job Finder put an icon on your Desktop. Open it from VS Code next time.",
};
const FAIL = {
  ai: "Pick Claude, ChatGPT or GitHub Copilot, then try again.",
  system: "CEZ Job Finder runs on Windows and on a Mac only.",
  notFolder: (dir) => `${dir} is a file, not a folder. Move it, then try again.`,
  folderBusy: (dir) => `The folder ${dir} already has other files in it. Move them or pick an empty folder, then try again.`,
  folderCharacter: (dir, character) => `The folder ${dir} has ${character} in its path, and CEZ Job Finder cannot use it. Pick a folder without it, then try again.`,
  deadLink: (dir) => `${dir} is a link to something that is gone. Remove the link, then try again.`,
  otherDisk: (data) => `${data} is a link to a different disk, and CEZ Job Finder cannot use it. Remove the link, then try again.`,
  folderWrite: (dir) => `Could not make the folder ${dir}. Check that you can write there, then try again.`,
  uvDownload: "Could not download uv. Check your internet, then try again.",
  uvChecked: "The uv download did not match its check code, so it was not used. Try again later.",
  uvInstall: "Could not install uv. Try again.",
  program: "Could not copy CEZ Job Finder to its folder. Try again.",
  otherWindow: "Another VS Code window is setting it up now. Wait for it to finish, then try again.",
  ready: "Could not get CEZ Job Finder ready. Try again.",
  chat: "Could not add your AI's chat to VS Code. Check your internet, then try again. If VS Code asks whether you trust the chat's publisher, setup needs a yes.",
};

class SetupError extends Error {}

const REDIRECT_CODES = [301, 302, 303, 307, 308];
const MAX_REDIRECTS = 5;

// https only, also across redirects; one time limit for the whole download. `get` = https.get
function fetchBytes(get, url, { timeout, maxBytes = MAX_DOWNLOAD_BYTES }) {
  return new Promise((resolve, reject) => {
    let current = null;
    let finished = false;
    const done = (fn, value) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      fn(value);
    };
    const timer = setTimeout(() => {
      if (current) current.destroy();
      done(reject, new Error("download timed out"));
    }, timeout);
    const visit = (target, left) => {
      if (!target.startsWith("https://")) return done(reject, new Error("download is not https"));
      current = get(target, (res) => {
        if (REDIRECT_CODES.includes(res.statusCode) && res.headers.location) {
          res.resume();
          if (!left) return done(reject, new Error("too many redirects"));
          let next;
          try {
            next = new URL(res.headers.location, target).href;
          } catch (e) {
            return done(reject, e);
          }
          return visit(next, left - 1);
        }
        if (res.statusCode !== 200) {
          res.resume();
          return done(reject, new Error(`download answered ${res.statusCode}`));
        }
        if (Number(res.headers["content-length"]) > maxBytes) {
          res.resume();
          return done(reject, new Error("download is too big"));
        }
        const chunks = [];
        let size = 0;
        res.on("data", (chunk) => {
          size += chunk.length;
          if (size > maxBytes) {
            res.destroy();
            return done(reject, new Error("download is too big"));
          }
          chunks.push(chunk);
        });
        res.on("end", () => done(resolve, Buffer.concat(chunks)));
        res.on("error", (e) => done(reject, e));
      });
      current.on("error", (e) => done(reject, e));
    };
    visit(url, MAX_REDIRECTS);
  });
}

function aiWord(text) {
  const word = String(text || "").trim().toLowerCase();
  const byNumber = { 1: "claude", 2: "chatgpt", 3: "copilot" };
  return AI_WORDS.includes(word) ? word : byNumber[word] || null;
}

function jobsFolder({ env, home }) {
  return env.JOBS_DIR ? path.resolve(env.JOBS_DIR) : path.join(home, DEFAULT_FOLDER_NAME);
}

function isJobFinderFolder(fs, dir) {
  const isFolder = (entry) => { try { return fs.statSync(path.join(dir, entry)).isDirectory(); } catch (e) { return false; } };
  return fs.existsSync(path.join(dir, PROGRAM_ENTRY)) || FOLDER_MARKS.some(isFolder);
}

// the folder holds a program and the start script of this platform, and no setup that is still at work or stopped
function isStartable(fs, dir, platform) {
  const script = START_SCRIPT[platform];
  return !!script && fs.existsSync(path.join(dir, PROGRAM_ENTRY)) && fs.existsSync(path.join(dir, script))
    && !fs.existsSync(path.join(dir, SETUP_RUNS));
}

// existing Job Finder folder or empty/missing folder => usable; anything else refused
function checkFolder(fs, dir) {
  if (!fs.existsSync(dir)) return { fresh: true };
  if (!fs.statSync(dir).isDirectory()) throw new SetupError(FAIL.notFolder(dir));
  if (isJobFinderFolder(fs, dir)) {
    const data = path.join(dir, ".data");
    if (existsOrLink(fs, data)) {
      const target = fs.statSync(data, { throwIfNoEntry: false });
      if (!target) throw new SetupError(FAIL.deadLink(data));
      if (!target.isDirectory()) throw new SetupError(FAIL.notFolder(data));
      // a rename cannot go from one disk to another. A plain folder is never refused for its dev
      if (fs.lstatSync(data).isSymbolicLink() && target.dev !== fs.statSync(dir).dev) throw new SetupError(FAIL.otherDisk(data));
    }
    return { fresh: false };
  }
  if (fs.readdirSync(dir).some((name) => !OS_LITTER.includes(name))) throw new SetupError(FAIL.folderBusy(dir));
  return { fresh: true };
}

function uvAsset(platform, arch) {
  return UV_ASSETS[`${platform}-${arch}`] || null;
}

function binDir(home) {
  return path.join(home, ".local", "bin");
}

function uvFile(platform) {
  return platform === "win32" ? "uv.exe" : "uv";
}

function sha256(bytes) {
  return crypto.createHash("sha256").update(bytes).digest("hex");
}

function pathKey(env) {
  return Object.keys(env).find((k) => k.toLowerCase() === "path") || "PATH";
}

function envValue(env, name) {
  const key = Object.keys(env).find((k) => k.toLowerCase() === name.toLowerCase());
  return key ? env[key] : undefined;
}

// folder of the running VS Code's own command line program, from its `appRoot`: a Mac has it in
// <appRoot>/bin; Windows keeps it in <install>/bin, a parent of appRoot. null when none is found
const CODE_BIN_LEVELS_UP = 4;

function codeBinDir({ appRoot, platform, exists }) {
  if (!appRoot) return null;
  const p = platform === "win32" ? path.win32 : path.posix;
  const script = platform === "win32" ? "code.cmd" : "code";
  if (platform !== "win32") {
    const bin = p.join(appRoot, "bin");
    return exists(p.join(bin, script)) ? bin : null;
  }
  let dir = appRoot;
  for (let i = 0; i <= CODE_BIN_LEVELS_UP; i++) {
    const bin = p.join(dir, "bin");
    if (exists(p.join(bin, script))) return bin;
    const parent = p.dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
  return null;
}

// PATH the child programs get: uv's folder, VS Code's `code`, the folders the Mac's bare PATH lacks
function childEnv({ env, home, platform, codeBin }) {
  const extra = [binDir(home)];
  if (codeBin) extra.push(codeBin);
  else if (platform === "win32" && env.LOCALAPPDATA) extra.push(path.join(env.LOCALAPPDATA, "Programs", "Microsoft VS Code", "bin"));
  if (platform === "darwin") extra.push("/opt/homebrew/bin", "/usr/local/bin");
  const key = pathKey(env);
  return { ...env, [key]: [...extra, env[key] || ""].filter(Boolean).join(path.delimiter) };
}

const CMD_REFUSED = /["%\r\n\0]/;
const CMD_REFUSED_AT_END = /[\\]$/;

// plain line when the folder path holds a character a Windows .cmd start cannot carry; null = fine
function folderCharacterLine(platform, dir) {
  const found = platform === "win32" ? CMD_REFUSED.exec(dir) : null;
  if (!found) return null;
  return FAIL.folderCharacter(dir, found[0] === "%" || found[0] === '"' ? `the character ${found[0]}` : "a hidden character");
}

// `/s` strips the outer quotes, so the line is wrapped once and each part quoted; verbatim stops Node's own quoting.
// Refused: a part that cannot be quoted safely, and a bare name (cmd.exe finds it, but its %~dp0 is the current folder).
function spawnPlan(platform, env, command, args) {
  if (platform !== "win32" || !/[.](cmd|bat)$/i.test(command)) return { command, args, options: {} };
  if (!path.win32.isAbsolute(command)) throw new Error("a .cmd start needs a full path");
  const parts = [command, ...args];
  if (parts.some((part) => CMD_REFUSED.test(part) || CMD_REFUSED_AT_END.test(part))) throw new Error("not a safe command line");
  return {
    command: envValue(env, "ComSpec") || "cmd.exe",
    args: ["/d", "/s", "/c", `"${parts.map((part) => `"${part}"`).join(" ")}"`],
    options: { windowsVerbatimArguments: true },
  };
}

// GNU tar (Git for Windows) cannot read a .zip: Windows uses its own tar.exe
function tarCommand(platform, env) {
  if (platform !== "win32") return "tar";
  return path.win32.join(envValue(env, "SystemRoot") || "C:\\Windows", "System32", "tar.exe");
}

async function runOut(ctx, command, args, cwd) {
  try {
    const plan = spawnPlan(ctx.platform, ctx.env, command, args);
    const result = await ctx.exec(plan.command, plan.args, { cwd, env: ctx.childEnv, timeout: STEP_TIMEOUT_MS, ...plan.options });
    return { code: result && typeof result.code === "number" ? result.code : 1, stdout: String((result && result.stdout) || "") };
  } catch (e) {
    return { code: 1, stdout: "" };
  }
}

async function run(ctx, command, args, cwd) {
  return (await runOut(ctx, command, args, cwd)).code;
}

async function uvWorks(ctx, command) {
  return (await run(ctx, command, ["--version"], ctx.home)) === 0;
}

function findFile(fs, dir, names, depth) {
  for (const entry of fs.readdirSync(dir)) {
    const full = path.join(dir, entry);
    if (names.includes(entry) && fs.statSync(full).isFile()) return full;
  }
  if (!depth) return null;
  for (const entry of fs.readdirSync(dir)) {
    const full = path.join(dir, entry);
    if (fs.statSync(full).isDirectory()) {
      const found = findFile(fs, full, names, depth - 1);
      if (found) return found;
    }
  }
  return null;
}

// step 3: uv from PATH or ~/.local/bin, else the pinned release, checked before anything is written
async function ensureUv(ctx) {
  const { fs, home, platform, arch } = ctx;
  if (await uvWorks(ctx, "uv")) {
    ctx.uv = "uv";
    return SAY.uvFound;
  }
  const bin = binDir(home);
  const local = path.join(bin, uvFile(platform));
  if (fs.existsSync(local) && (await uvWorks(ctx, local))) {
    ctx.uv = local;
    return SAY.uvFound;
  }
  const asset = uvAsset(platform, arch);
  if (!asset) throw new SetupError(FAIL.system);
  let bytes;
  try {
    bytes = await ctx.download(UV_URL + asset.name, { timeout: STEP_TIMEOUT_MS });
  } catch (e) {
    throw new SetupError(FAIL.uvDownload);
  }
  if (!bytes || sha256(bytes) !== asset.sha256) throw new SetupError(FAIL.uvChecked);
  const work = path.join(home, ".local", `uv-download-${process.pid}-${Date.now()}`);
  try {
    fs.mkdirSync(work, { recursive: true });
    const archive = path.join(work, asset.name);
    fs.writeFileSync(archive, bytes);
    const unpacked = path.join(work, "unpacked");
    fs.mkdirSync(unpacked);
    if ((await run(ctx, tarCommand(platform, ctx.env), ["-xf", archive, "-C", unpacked], work)) !== 0) throw new SetupError(FAIL.uvInstall);
    fs.mkdirSync(bin, { recursive: true });
    for (const name of UV_PROGRAMS) {
      const file = name + (platform === "win32" ? ".exe" : "");
      const found = findFile(fs, unpacked, [file], 1);
      if (!found) {
        if (name === "uv") throw new SetupError(FAIL.uvInstall);
        continue;
      }
      fs.copyFileSync(found, path.join(bin, file));
      if (platform !== "win32") fs.chmodSync(path.join(bin, file), EXECUTABLE_MODE);
    }
  } catch (e) {
    if (e instanceof SetupError) throw e;
    throw new SetupError(FAIL.uvInstall);
  } finally {
    fs.rmSync(work, { recursive: true, force: true });
  }
  if (!(await uvWorks(ctx, local))) throw new SetupError(FAIL.uvInstall);
  ctx.uv = local;
  return SAY.uvInstalled;
}

// step 4: `app/jobs.py` marks a finished copy, so `app` goes in last and a stopped setup resumes.
// Setup deletes nothing of the user's: a replaced entry moves into .data/replaced-<time>.
function layProgram(ctx) {
  const { fs, dir } = ctx;
  let placed = false;
  try {
    for (const name of FOLDER_MARKS) fs.mkdirSync(path.join(dir, name), { recursive: true });
    fs.writeFileSync(path.join(dir, SETUP_RUNS), "");
    const staging = path.join(dir, STAGING_FOLDER);
    const lock = path.join(dir, STAGING_LOCK);
    const isHere = () => fs.existsSync(path.join(dir, PROGRAM_ENTRY));
    removeDeadAsides(fs, lock);
    if (!isHere()) {
      takeLock(fs, lock);
      try {
        // another window can finish between the first test and the lock
        if (!isHere()) {
          placeProgram(ctx, staging);
          placed = true;
          if (ctx.programDigest) fs.writeFileSync(path.join(dir, PROGRAM_DIGEST), ctx.programDigest);
        }
      } finally {
        dropLock(fs, lock);
      }
    }
    if (!placed) clearStopped(ctx, staging, lock);
    fs.writeFileSync(path.join(dir, ".data", "ai"), ctx.ai + "\n");
  } catch (e) {
    throw e instanceof SetupError ? e : new SetupError(FAIL.program);
  }
  if (ctx.replaced) return SAY.programReplaced(ctx.replaced);
  return placed ? SAY.programCopied : SAY.programKept;
}

// the program is on the computer: what a stopped run left goes, and its kept folder is named
function clearStopped(ctx, staging, lock) {
  const { fs } = ctx;
  let left = readStagingMark(fs, staging);
  // a stop in the removal of the staging folder can take the mark first
  if (!left && fs.existsSync(staging)) left = newestKeptFolder(fs, path.dirname(staging), staging);
  if (left && fs.existsSync(left)) ctx.replaced = left;
  tryRemove(fs, staging);
  // a live owner is in its last steps: its lock stays, and this run needs none
  try { clearDeadLock(fs, lock); } catch (ignored) {}
}

// a stop before the rename leaves a lock folder aside, with the pid of its maker in its name
function removeDeadAsides(fs, lock) {
  const prefix = `${path.basename(lock)}-`;
  for (const name of fs.readdirSync(path.dirname(lock)).filter((name) => name.startsWith(prefix))) {
    const pid = name.slice(prefix.length);
    if (PID_NAME.test(pid) && !isAlive(Number(pid))) tryRemove(fs, path.join(path.dirname(lock), name));
  }
}

// one window at a time places the program: the lock folder holds a file named by the pid of its owner.
// The folder is made aside and renamed in, so a lock is never seen without that file
function takeLock(fs, lock) {
  const mine = `${lock}-${process.pid}`;
  fs.rmSync(mine, { recursive: true, force: true });
  fs.mkdirSync(mine);
  fs.writeFileSync(path.join(mine, String(process.pid)), "");
  try {
    for (let attempt = 0; attempt < LOCK_TRIES; attempt++) {
      try {
        fs.renameSync(mine, lock);
        return;
      } catch (e) {
        clearDeadLock(fs, lock);
      }
    }
    throw new Error("lock");
  } finally {
    tryRemove(fs, mine);
  }
}

// rmdir takes an empty folder only, so a lock that another window puts there in between stays
function clearDeadLock(fs, lock) {
  let names;
  try {
    names = fs.readdirSync(lock);
  } catch (e) {
    // no rename replaces a file on Linux or a Mac; unlink never removes a lock folder
    if (e.code === "ENOTDIR") {
      try { fs.unlinkSync(lock); } catch (ignored) {}
    }
    return;
  }
  const owner = names.find((name) => PID_NAME.test(name));
  if (owner && holdsLock(fs, lock, owner)) throw new SetupError(FAIL.otherWindow);
  for (const name of names.filter((name) => name === owner || !PID_NAME.test(name))) tryRemove(fs, path.join(lock, name));
  try { fs.rmdirSync(lock); } catch (ignored) {}
}

// this process holds no lock while it takes one; an old lock's pid can name another program by now
function holdsLock(fs, lock, owner) {
  const pid = Number(owner);
  if (pid === process.pid || !isAlive(pid)) return false;
  try {
    // a small step back of the clock keeps the lock, a time far in the future does not
    return Math.abs(Date.now() - fs.statSync(path.join(lock, owner)).mtimeMs) < STEP_TIMEOUT_MS;
  } catch (e) {
    return false;
  }
}

// a release that fails changes no result: the next setup takes the lock over
function dropLock(fs, lock) {
  tryRemove(fs, path.join(lock, String(process.pid)));
  try { fs.rmdirSync(lock); } catch (ignored) {}
}

function isAlive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (e) {
    return e.code === "EPERM";
  }
}

function existsOrLink(fs, target) {
  try {
    fs.lstatSync(target);
    return true;
  } catch (e) {
    return false;
  }
}

// a staging folder with a file `.complete-<name>` holds a whole copy; <name> is the folder of the user's files
function readStagingMark(fs, staging) {
  try {
    const mark = fs.readdirSync(staging).find((name) => name.startsWith(STAGING_MARK));
    return mark ? path.join(path.dirname(staging), mark.slice(STAGING_MARK.length)) : null;
  } catch (e) {
    return null;
  }
}

// a run makes its kept folder after its staging folder. The names sort by time
function newestKeptFolder(fs, data, staging) {
  const since = fs.statSync(staging).birthtimeMs;
  const madeSince = (name) => {
    const stats = fs.statSync(path.join(data, name), { throwIfNoEntry: false });
    return !!stats && stats.isDirectory() && stats.birthtimeMs >= since;
  };
  const newest = fs.readdirSync(data).filter((name) => name.startsWith(REPLACED_PREFIX)).sort().reverse().find(madeSince);
  return newest ? path.join(data, newest) : null;
}

// the kept copies of one entry, oldest first (<entry>, <entry>.2 ...), and the next free path
function keptCopies(fs, replaced, entry) {
  const copies = [];
  let next = path.join(replaced, entry);
  while (existsOrLink(fs, next)) {
    copies.push(next);
    next = path.join(replaced, `${entry}.${copies.length + 1}`);
  }
  return { copies, next };
}

function partsOf(name) {
  return name.split(PATH_SEPARATOR).filter((part) => part && part !== ".");
}

// the rule of app/update.py stays_inside: a relative path with no `..`, root or drive
function staysInside(name) {
  const parts = partsOf(name);
  return parts.length > 0 && !PATH_ANCHOR.test(name) && !parts.includes("..");
}

// the program files of a build. A list with a path out of the program folder is a broken copy
function programFiles(fs, programDir) {
  const list = JSON.parse(fs.readFileSync(path.join(path.dirname(programDir), PROGRAM_LIST), "utf8"));
  if (!list.every(staysInside)) throw new Error("the program list leaves its folder");
  const isPrivate = (file) => PRIVATE.some((name) => name.toLowerCase() === partsOf(file)[0].toLowerCase());
  return list.filter((file) => !isPrivate(file));
}

// a staged copy can be damaged or from an older build, so it is made again.
// An entry that is in the folder and not in staging is placed: it stays
function restage(fs, dir, programDir, staging) {
  const files = programFiles(fs, programDir);
  const staged = fs.readdirSync(staging).filter((entry) => !entry.startsWith(STAGING_MARK));
  for (const entry of staged) fs.rmSync(path.join(staging, entry), { recursive: true, force: true });
  for (const file of files) {
    const top = partsOf(file)[0];
    if (staged.includes(top) || !existsOrLink(fs, path.join(dir, top))) {
      fs.cpSync(path.join(programDir, file), path.join(staging, file), { recursive: true });
    }
  }
}

// a stopped run leaves a marked staging folder: the next run places what it still holds.
// ctx.replaced is the folder of the user's files, set also when the placement fails
function placeProgram(ctx, staging) {
  const { fs, dir, programDir } = ctx;
  let replaced = readStagingMark(fs, staging);
  if (replaced) restage(fs, dir, programDir, staging);
  else {
    fs.rmSync(staging, { recursive: true, force: true });
    for (const file of programFiles(fs, programDir)) {
      fs.cpSync(path.join(programDir, file), path.join(staging, file), { recursive: true });
    }
    replaced = path.join(dir, ".data", `${REPLACED_PREFIX}${new Date().toISOString().replace(/[-:.]/g, "")}`);
    fs.writeFileSync(path.join(staging, STAGING_MARK + path.basename(replaced)), "");
  }
  const entries = fs.readdirSync(staging).filter((entry) => !entry.startsWith(STAGING_MARK));
  const order = [...entries.filter((entry) => entry !== PROGRAM_LAST), ...entries.filter((entry) => entry === PROGRAM_LAST)];
  const movedOut = [];
  const movedIn = [];
  try {
    for (const entry of order) {
      const to = path.join(dir, entry);
      if (existsOrLink(fs, to)) {
        fs.mkdirSync(replaced, { recursive: true });
        const kept = keptCopies(fs, replaced, entry).next;
        fs.renameSync(to, kept);
        movedOut.push({ entry, kept });
      }
      // oldest first, so the user's newest copy wins
      for (const copy of keptCopies(fs, replaced, entry).copies) {
        for (const keep of KEEP_FILES.filter((file) => file.split(path.sep)[0] === entry)) {
          const mine = path.join(copy, path.relative(entry, keep));
          const target = path.join(staging, keep);
          if (fs.existsSync(mine) && fs.existsSync(path.dirname(target))) fs.copyFileSync(mine, target);
        }
      }
      fs.renameSync(path.join(staging, entry), to);
      movedIn.push(entry);
    }
  } catch (e) {
    const stayed = movedIn.reverse().filter((entry) => !tryRename(fs, path.join(dir, entry), path.join(staging, entry)));
    for (const { entry, kept } of movedOut.reverse()) {
      if (!stayed.includes(entry)) tryRename(fs, kept, path.join(dir, entry));
    }
    // a program entry that stayed leaves the staged copy short: with no mark, the next run copies again
    if (stayed.length) tryRemove(fs, path.join(staging, STAGING_MARK + path.basename(replaced)));
    try { fs.rmdirSync(replaced); } catch (ignored) {}
    throw e;
  } finally {
    if (fs.existsSync(replaced)) ctx.replaced = replaced;
  }
  tryRemove(fs, staging);
  if (!fs.existsSync(path.join(dir, PROGRAM_ENTRY))) throw new Error("no program in the staged copy");
}

// one failed rollback rename never stops the others: each entry stays in a folder the user can find
function tryRename(fs, from, to) {
  try {
    fs.renameSync(from, to);
    return true;
  } catch (e) {
    return false;
  }
}

function tryRemove(fs, target) {
  try {
    fs.rmSync(target, { recursive: true, force: true });
  } catch (ignored) {}
}

// step 5: Windows puts .venv on a signed Python before and after uv sync, as the installer does
async function prepareEnvironment(ctx) {
  const venv = () => run(ctx, "powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
    path.join(ctx.dir, "app", "install", "venv-windows.ps1"), ctx.dir], ctx.dir);
  if (ctx.platform === "win32") await venv();
  if ((await run(ctx, ctx.uv, ["sync", "--quiet"], ctx.dir)) !== 0) throw new SetupError(FAIL.ready);
  if (ctx.platform === "win32") await venv();
  return SAY.environmentReady;
}

// step 6: the AI's chat, and a PDF viewer where this VS Code has none, by VS Code itself into the profile of this window. No PDF viewer =>
// a resume opens in the computer's own app, so only the chat stops setup
async function addExtensions(ctx) {
  const chat = AI_EXTENSIONS[ctx.ai];
  try {
    if (chat) await ctx.addExtension(chat);
  } catch {
    throw new SetupError(FAIL.chat);
  }
  if (ctx.needsPdfViewer) await Promise.resolve().then(() => ctx.addExtension(PDF_VIEWER)).catch(() => {});
  return SAY.extensionsReady;
}

// step 7: the Python code makes the icon (launch.create_desktop_icon); a Mac may refuse the Desktop,
// which never stops setup
async function desktopIcon(ctx) {
  linkCode(ctx);
  const code = await run(ctx, ctx.uv, ["run", "app/jobs.py", "desktop-icon"], ctx.dir);
  return code === 0 ? SAY.iconDone : SAY.iconSkipped;
}

// a Mac that dragged VS Code in has no `code` on PATH: the start script finds it in ~/.local/bin
function linkCode(ctx) {
  if (ctx.platform !== "darwin" || !ctx.codeBin) return;
  const link = path.join(binDir(ctx.home), "code");
  if (ctx.fs.existsSync(link)) return;
  try {
    ctx.fs.unlinkSync(link);
  } catch (e) {}
  try {
    ctx.fs.mkdirSync(binDir(ctx.home), { recursive: true });
    ctx.fs.symlinkSync(path.join(ctx.codeBin, "code"), link);
  } catch (e) {}
}

const STEPS = [
  ["uv", ensureUv],
  ["program", layProgram],
  ["environment", prepareEnvironment],
  ["extensions", addExtensions],
  ["icon", desktopIcon],
];

// in the result only when setup moved files of the user's: the window shows where they are
function keptFiles(ctx) {
  return ctx.replaced ? { replaced: ctx.replaced } : {};
}

// opts: ai, programDir (<extension folder>/program), programDigest (of that folder), fs, exec(command, args, {cwd, env, timeout,
// windowsVerbatimArguments}) => Promise<{code, stdout}>, download(url, {timeout}) => Promise<Buffer>,
// addExtension(id) => Promise (rejects when VS Code cannot add it), needsPdfViewer,
// say(line), env, home, platform, arch, codeBin (folder of VS Code's own `code`, or null).
// Returns {ok: true, folder} or {ok: false, line, step}; a failed step stops the ones after it.
async function setUp(opts) {
  const say = opts.say || (() => {});
  const ctx = { ...opts, platform: opts.platform || process.platform, arch: opts.arch || process.arch, env: opts.env || process.env };
  try {
    ctx.ai = aiWord(opts.ai);
    if (!ctx.ai) throw new SetupError(FAIL.ai);
    if (!["win32", "darwin"].includes(ctx.platform)) throw new SetupError(FAIL.system);
    ctx.dir = jobsFolder(ctx);
    ctx.childEnv = childEnv(ctx);
    const characterLine = folderCharacterLine(ctx.platform, ctx.dir);
    if (characterLine) throw new SetupError(characterLine);
    checkFolder(ctx.fs, ctx.dir);
    say(SAY.folderReady(ctx.dir));
  } catch (e) {
    return { ok: false, step: "folder", line: e instanceof SetupError ? e.message : FAIL.folderWrite(ctx.dir || "") };
  }
  for (const [name, step] of STEPS) {
    try {
      say(await step(ctx));
    } catch (e) {
      return { ok: false, step: name, line: e instanceof SetupError ? e.message : FAIL.ready, ...keptFiles(ctx) };
    }
  }
  tryRemove(ctx.fs, path.join(ctx.dir, SETUP_RUNS));
  return { ok: true, folder: ctx.dir, ...keptFiles(ctx) };
}

module.exports = {
  AI_EXTENSIONS, SETUP_RUNS, PROGRAM_DIGEST, UV_VERSION, MAX_DOWNLOAD_BYTES, OS_LITTER, START_SCRIPT, UV_ASSETS, UV_URL, STEP_NAMES: STEPS.map(([name]) => name), PRIVATE, FAIL, SAY,
  fetchBytes, MAX_REDIRECTS, aiWord, jobsFolder, isJobFinderFolder, isStartable, checkFolder, folderCharacterLine, codeBinDir, spawnPlan, tarCommand, linkCode, uvAsset, ensureUv, layProgram, prepareEnvironment, addExtensions, desktopIcon, childEnv, setUp,
};
