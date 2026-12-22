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

const AI_WORDS = ["claude", "chatgpt", "copilot"];
const AI_EXTENSIONS = { claude: "anthropic.claude-code", chatgpt: "openai.chatgpt", copilot: "" };
// never copied over, never written: the user's own files + what the program makes itself
const PRIVATE = ["My Resume", "My Jobs", "My Settings", ".data", ".venv"];
const PROGRAM_ENTRY = path.join("app", "jobs.py");
const DEFAULT_FOLDER_NAME = "jobs";

const SAY = {
  uvFound: "uv is ready.",
  uvInstalled: "uv is installed.",
  folderReady: (dir) => `CEZ Job Finder goes to ${dir}.`,
  programCopied: "CEZ Job Finder is on this computer.",
  programKept: "CEZ Job Finder is already on this computer. Its next start brings it up to date.",
  environmentReady: "CEZ Job Finder is ready to run.",
  windowReady: "VS Code is ready.",
  iconDone: "The CEZ Job Finder icon is on your Desktop.",
  iconSkipped: "Your computer did not let CEZ Job Finder put an icon on your Desktop. Open it from VS Code next time.",
  opening: "Opening CEZ Job Finder. Keep VS Code open until it appears.",
};
const FAIL = {
  ai: "Pick Claude, ChatGPT or GitHub Copilot, then try again.",
  system: "CEZ Job Finder runs on Windows and on a Mac only.",
  notFolder: (dir) => `${dir} is a file, not a folder. Move it, then try again.`,
  folderBusy: (dir) => `The folder ${dir} already has other files in it. Move them or pick an empty folder, then try again.`,
  folderWrite: (dir) => `Could not make the folder ${dir}. Check that you can write there, then try again.`,
  uvDownload: "Could not download uv. Check your internet, then try again.",
  uvChecked: "The uv download did not match its check code, so it was not used. Try again later.",
  uvInstall: "Could not install uv. Try again.",
  program: "Could not copy CEZ Job Finder to its folder. Try again.",
  ready: "Could not get CEZ Job Finder ready. Try again.",
  window: "Could not add the AI panel to VS Code.",
  start: "Could not open CEZ Job Finder. Try again.",
};

class SetupError extends Error {}

const REDIRECT_CODES = [301, 302, 303, 307, 308];
const MAX_REDIRECTS = 5;

// https only, also across redirects; one time limit for the whole download. `get` = https.get
function fetchBytes(get, url, { timeout }) {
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
          return visit(new URL(res.headers.location, target).href, left - 1);
        }
        if (res.statusCode !== 200) {
          res.resume();
          return done(reject, new Error(`download answered ${res.statusCode}`));
        }
        const chunks = [];
        res.on("data", (chunk) => chunks.push(chunk));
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
  return [PROGRAM_ENTRY, ...PRIVATE].some((entry) => fs.existsSync(path.join(dir, entry)));
}

// existing Job Finder folder or empty/missing folder => usable; anything else refused
function checkFolder(fs, dir) {
  if (!fs.existsSync(dir)) return { fresh: true };
  if (!fs.statSync(dir).isDirectory()) throw new SetupError(FAIL.notFolder(dir));
  if (isJobFinderFolder(fs, dir)) return { fresh: false };
  if (fs.readdirSync(dir).length) throw new SetupError(FAIL.folderBusy(dir));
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

// PATH the child programs get: uv's folder, VS Code's `code`, the folders the Mac's bare PATH lacks
function childEnv({ env, home, platform }) {
  const extra = [binDir(home)];
  if (platform === "win32" && env.LOCALAPPDATA) extra.push(path.join(env.LOCALAPPDATA, "Programs", "Microsoft VS Code", "bin"));
  if (platform === "darwin") extra.push("/opt/homebrew/bin", "/usr/local/bin");
  const key = pathKey(env);
  return { ...env, [key]: [...extra, env[key] || ""].filter(Boolean).join(path.delimiter) };
}

async function run(ctx, command, args, cwd) {
  try {
    const result = await ctx.exec(command, args, { cwd, env: ctx.childEnv, timeout: STEP_TIMEOUT_MS });
    return result && typeof result.code === "number" ? result.code : 1;
  } catch (e) {
    return 1;
  }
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
  if ((await run(ctx, "uv", ["--version"], home)) === 0) {
    ctx.uv = "uv";
    return SAY.uvFound;
  }
  const bin = binDir(home);
  const local = path.join(bin, uvFile(platform));
  if (fs.existsSync(local) && (await run(ctx, local, ["--version"], home)) === 0) {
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
    if ((await run(ctx, "tar", ["-xf", archive, "-C", unpacked], work)) !== 0) throw new SetupError(FAIL.uvInstall);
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
  if ((await run(ctx, local, ["--version"], home)) !== 0) throw new SetupError(FAIL.uvInstall);
  ctx.uv = local;
  return SAY.uvInstalled;
}

// step 4: the bundled program into the folder, never over a private entry; an existing program stays
// for its next start's update (its guard keeps local edits). `.data/ai` is the one private file written.
function layProgram(ctx) {
  const { fs, dir, programDir } = ctx;
  let line = SAY.programKept;
  try {
    if (!fs.existsSync(path.join(dir, PROGRAM_ENTRY))) {
      fs.mkdirSync(dir, { recursive: true });
      for (const entry of fs.readdirSync(programDir)) {
        if (PRIVATE.includes(entry)) continue;
        const to = path.join(dir, entry);
        fs.rmSync(to, { recursive: true, force: true });
        fs.cpSync(path.join(programDir, entry), to, { recursive: true });
      }
      line = SAY.programCopied;
    }
    fs.mkdirSync(path.join(dir, ".data"), { recursive: true });
    fs.writeFileSync(path.join(dir, ".data", "ai"), ctx.ai + "\n");
  } catch (e) {
    throw new SetupError(FAIL.program);
  }
  return line;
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

// step 6: profile + extensions by the Python code; it fails => the AI panel the plain way
async function windowSetup(ctx) {
  if ((await run(ctx, ctx.uv, ["run", "app/jobs.py", "window-setup"], ctx.dir)) !== 0) {
    const extension = AI_EXTENSIONS[ctx.ai];
    if (extension && (await run(ctx, "code", ["--install-extension", extension, "--force"], ctx.dir)) !== 0) {
      throw new SetupError(FAIL.window);
    }
  }
  return SAY.windowReady;
}

// step 7: the Python code makes the icon (launch.create_desktop_icon); a Mac may refuse the Desktop,
// which never stops the start
async function desktopIcon(ctx) {
  const code = await run(ctx, ctx.uv, ["run", "app/jobs.py", "desktop-icon"], ctx.dir);
  return code === 0 ? SAY.iconDone : SAY.iconSkipped;
}

// step 8: the start script the Desktop icon runs (update, then the window)
async function start(ctx) {
  const [command, args] = ctx.platform === "win32"
    ? ["cmd", ["/c", path.join(ctx.dir, "app", "install", "start-windows.bat")]]
    : ["bash", [path.join(ctx.dir, "app", "install", "start-mac.sh")]];
  if ((await run(ctx, command, args, ctx.dir)) !== 0) throw new SetupError(FAIL.start);
  return SAY.opening;
}

const STEPS = [
  ["uv", ensureUv],
  ["program", layProgram],
  ["environment", prepareEnvironment],
  ["window", windowSetup],
  ["icon", desktopIcon],
  ["start", start],
];

// opts: ai, programDir (<extension folder>/program), fs, exec(command, args, {cwd, env, timeout}) =>
// Promise<{code}>, download(url, {timeout}) => Promise<Buffer>, say(line), env, home, platform, arch.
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
    checkFolder(ctx.fs, ctx.dir);
    say(SAY.folderReady(ctx.dir));
  } catch (e) {
    return { ok: false, step: "folder", line: e instanceof SetupError ? e.message : FAIL.folderWrite(ctx.dir || "") };
  }
  for (const [name, step] of STEPS) {
    try {
      say(await step(ctx));
    } catch (e) {
      return { ok: false, step: name, line: e instanceof SetupError ? e.message : FAIL.ready };
    }
  }
  return { ok: true, folder: ctx.dir };
}

module.exports = {
  UV_VERSION, UV_ASSETS, UV_URL, STEP_NAMES: STEPS.map(([name]) => name), PRIVATE, FAIL, SAY,
  fetchBytes, MAX_REDIRECTS, aiWord, jobsFolder, isJobFinderFolder, checkFolder, uvAsset, ensureUv, layProgram, prepareEnvironment, windowSetup, desktopIcon, start, childEnv, setUp,
};
