// Runs inside the extension host of a scratch VS Code (--extensionTestsPath). It starts the real
// command "CEZ Job Finder: Set up", accepts the first item of the pick list (Claude) and waits
// for the Job Finder window to write its ready file.
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

const PICK_WAIT_MS = 4000;
const SETUP_LIMIT_MS = 280000;
const POLL_MS = 500;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const started = Date.now();
const log = (text) => fs.appendFileSync(process.env.REHEARSAL_LOG, `${((Date.now() - started) / 1000).toFixed(1)}s ${text}\n`);

exports.run = async () => {
  const ready = path.join(process.env.JOBS_DIR, ".data", "window-ready");
  const launched = path.join(process.env.JOBS_DIR, ".data", "launched");
  log(`trusted ${vscode.workspace.isTrusted}, appRoot ${vscode.env.appRoot}`);
  log(`command registered: ${(await vscode.commands.getCommands(true)).includes("cezJobFinder.setup")}`);
  let returned = false;
  vscode.commands.executeCommand("cezJobFinder.setup").then(() => { returned = true; log("command returned"); }, (e) => log(`command failed: ${e}`));
  await sleep(PICK_WAIT_MS);
  await vscode.commands.executeCommand("workbench.action.acceptSelectedQuickOpenItem");
  log("first pick-list item accepted");
  while (Date.now() - started < SETUP_LIMIT_MS) {
    if (fs.existsSync(ready) || (returned && fs.existsSync(launched))) break;
    await sleep(POLL_MS);
  }
  log(`ai file: ${fs.existsSync(path.join(process.env.JOBS_DIR, ".data", "ai")) ? fs.readFileSync(path.join(process.env.JOBS_DIR, ".data", "ai"), "utf8").trim() : "missing"}`);
  log(`launched file: ${fs.existsSync(launched)}, window-ready file: ${fs.existsSync(ready)}, command returned: ${returned}`);
  await sleep(3000);
  log("done");
};
