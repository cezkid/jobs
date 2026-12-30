// For --extensionTestsPath: runs "CEZ Job Finder: Set up", picks item PICK_INDEX (0 Claude, 1 ChatGPT,
// 2 Copilot). Fails when setup did not end with that AI.
const fs = require("fs");
const os = require("os");
const path = require("path");
const vscode = require("vscode");

const PICK_WAIT_MS = 4000;
const SETUP_LIMIT_MS = 280000;
const POLL_MS = 500;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const started = Date.now();
const log = (text) => fs.appendFileSync(process.env.REHEARSAL_LOG, `${((Date.now() - started) / 1000).toFixed(1)}s ${text}\n`);

exports.run = async () => {
  const jobs = process.env.JOBS_DIR || path.join(os.homedir(), "jobs");
  const data = (name) => path.join(jobs, ".data", name);
  const read = (name) => (fs.existsSync(data(name)) ? fs.readFileSync(data(name), "utf8").trim() : "missing");
  log(`VS Code ${vscode.version}, trusted ${vscode.workspace.isTrusted}, appRoot ${vscode.env.appRoot}`);
  const extension = vscode.extensions.getExtension("cez.job-finder");
  log(`extension ${extension ? extension.packageJSON.version : "missing"}`);
  await extension.activate();
  log(`command registered: ${(await vscode.commands.getCommands(true)).includes("cezJobFinder.setup")}`);
  let returned = false;
  vscode.commands.executeCommand("cezJobFinder.setup").then(() => { returned = true; log("command returned"); }, (e) => { returned = true; log(`command failed: ${e}`); });
  await sleep(PICK_WAIT_MS);
  for (let i = 0; i < Number(process.env.PICK_INDEX || 0); i++) await vscode.commands.executeCommand("workbench.action.quickOpenSelectNext");
  await vscode.commands.executeCommand("workbench.action.acceptSelectedQuickOpenItem");
  log(`pick-list item ${process.env.PICK_INDEX || 0} accepted`);
  while (!returned && Date.now() - started < SETUP_LIMIT_MS) await sleep(POLL_MS);
  const ended = returned && fs.existsSync(path.join(jobs, "app", "jobs.py")) && !fs.existsSync(data("setup-running"));
  log(`ai file: ${read("ai")}, program digest: ${read("program-digest")}, command returned: ${returned}, setup ended: ${ended}`);
  log(`chat extensions: ${vscode.extensions.all.map((e) => e.id).filter((id) => /claude|chatgpt|codex/i.test(id)).join(", ") || "none"}`);
  if (!ended) throw new Error("setup did not end");
  const picked = ["claude", "chatgpt", "copilot"][Number(process.env.PICK_INDEX || 0)];
  if (read("ai") !== picked) throw new Error(`setup saved ${read("ai")}, not ${picked}`);
};
