// The lists under Today as VS Code draws them: rows from views.js, one command for each action. A look at a list
// reads folders and starts no program. desk = what extension.js lends: the gate, files, links, statuses, the chat
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const start = require("./start");
const today = require("./today");
const views = require("./views");
const say = require("./say.json");

const NO_JOBS_LINE = "No job is ready for that step yet.";
const MOVED_LINE = "That job moved. Click it again in its new place.";
const NO_FOLDER_LINE = "That folder is not here yet.";
const FAILED_LINE = "CEZ Job Finder could not do that. Try again, or ask in the chat.";
const FORM_LINE = "Choose your resume in the form at the top of the side bar.";
const ONE_FILE_LINE = "Drop only one resume file (PDF or Word).";
const NO_FILE_LINE = "CEZ Job Finder could not read that. Click + at the top of My Resume and choose the file.";
const OWN_FILE_LINE = "CEZ Job Finder already has that file. To use it, click + at the top of My Resume and choose it.";
const MADE_FILE_LINE = "CEZ Job Finder made that resume. Choose the resume file that you wrote.";
const CANT_OPEN_LINE = "CEZ Job Finder cannot open that file here. Look for it in its folder.";
const FORM_LINE_SEARCH = "Your search is not ready. First, answer the form at the top of the side bar.";
const NO_NOTES_LINE = "There are no notes about you yet. Tell the chat a fact to keep. It asks before it saves.";
const COPILOT_TAB_LINE = "Copilot can read an open tab with your next message. If you do not want that, close this tab first.";
const OPEN_ROW = "cezJobFinder.openRow";
const PATH_COPIED_LINE = "The file location is copied.";
const NO_GUIDE_LINE = "There are no guides yet. They come with the next update.";
const SAVING = "Save in progress...";
const READING = "CEZ Job Finder reads your resume...";
const MORE_TITLE = "What do you want to do?";

const CHANGES_SETTLE_MS = 300;
const WATCHED = {
  [views.VIEWS.jobs]: [[views.JOBS, "**"]],
  [views.VIEWS.resume]: [[views.RESUME, "*"]],
  [views.VIEWS.settings]: [[views.SETTINGS, "*"], [path.dirname(start.AI_FILE), path.basename(start.AI_FILE)]],
};
const FILE_ROWS = ["file", "search"];
const DROPPED_FILES = "files";
const DROPPED_LINKS = "text/uri-list";

const STAGE_ICONS = { apply: "inbox", applied: "send", heard: "comment-discussion", closed: "archive", loose: "folder" };
const KIND_ICONS = { job: "briefcase", search: "search", knows: "account", ai: "hubot" };
const ASK_TO_CHANGE = "To change it, ask in the chat";
const isPdf = (rel) => /\.pdf$/i.test(rel);

function diskOf(root) {
  const at = (rel) => path.join(root, ...rel.split("/"));
  return {
    entries: async (rel) => {
      try {
        return (await fs.promises.readdir(at(rel), { withFileTypes: true })).map((e) => ({ name: e.name, folder: e.isDirectory(), file: e.isFile() }));
      } catch {
        return [];
      }
    },
    mtime: async (rel) => {
      try { return (await fs.promises.stat(at(rel))).mtimeMs; } catch { return 0; }
    },
    text: async (rel) => {
      const file = at(rel);
      try { return await fs.promises.readFile(file, "utf8"); } catch { return ""; }
    },
  };
}

// never "file": VS Code then draws its own icon for the kind, an exclamation mark for the resume details
function iconOf(row, view) {
  const name = row.kind === "stage" ? STAGE_ICONS[row.stage]
    : KIND_ICONS[row.kind] || (view === views.VIEWS.guides ? "book" : isPdf(row.rel) ? "file-pdf" : "note");
  return new vscode.ThemeIcon(name);
}

const childrenOf = (row) => (row.kind === "stage" ? row.jobs : row.kind === "job" ? row.files : []);

const uriOf = (root, rel) => vscode.Uri.file(path.join(root, ...rel.split("/")));

// text only: a label or a tooltip with an employer's words is a string, never a MarkdownString
function itemOf(row, view, saving, root) {
  const isSaving = row.kind === "job" && saving.has(row.num);
  const { None, Collapsed } = vscode.TreeItemCollapsibleState;
  const item = new vscode.TreeItem(row.label, childrenOf(row).length ? Collapsed : None);
  item.id = `${view}:${row.rel || row.stage || row.kind}`;
  item.description = isSaving ? SAVING : row.kind === "stage" ? String(row.jobs.length) : row.note;
  item.tooltip = row.note ? `${row.label} - ${row.note}` : row.label;
  // the settings and the notes open as the text file that they are
  if (view === views.VIEWS.settings && row.rel) item.tooltip = `${row.label} - ${ASK_TO_CHANGE}`;
  item.iconPath = iconOf(row, view);
  item.contextValue = isSaving ? "cezJobFinder:saving" : views.contextOf(row);
  // a chat then takes the dragged row as that file
  if (FILE_ROWS.includes(row.kind)) item.resourceUri = uriOf(root, row.rel);
  if (row.kind !== "stage" && row.kind !== "job") {
    item.command = { command: OPEN_ROW, title: row.label, arguments: [{ kind: row.kind, rel: row.rel }] };
  }
  return item;
}

// A list's "nothing here" words show only after a load found no row: while the key is unset they would
// show for a moment before the rows (the manifest's viewsWelcome `when`).
const emptyKey = (view) => `${view}.empty`;

// Commands and lists of one copy of the extension. Returns what extension.js asks of them
function register(context, desk) {
  const tpls = today.templates(say);
  const saving = new Set();
  const lists = {};
  let working = 0;
  // never awaited: a person answers a message later, or never
  const message = (text) => { vscode.window.showInformationMessage(views.inert(text)); };

  const rowsOf = {
    [views.VIEWS.jobs]: async (root) => views.stageRows(await views.jobs(diskOf(root))),
    [views.VIEWS.resume]: (root) => views.resumeFiles(diskOf(root)),
    [views.VIEWS.guides]: (root) => views.guides(diskOf(root)),
    [views.VIEWS.settings]: (root) => views.settings(diskOf(root), desk.ai(root)),
  };

  const refresh = (view) => lists[view].changed.fire(undefined);
  const refreshAll = () => Object.keys(lists).forEach(refresh);

  // the first look at a list starts its watcher: a window whose user never opens one watches nothing
  const watched = new Set();
  const watch = (root, view) => {
    if (watched.has(root + view)) return;
    watched.add(root + view);
    let settle = null;
    const later = () => {
      clearTimeout(settle);
      settle = setTimeout(() => refresh(view), CHANGES_SETTLE_MS);
    };
    context.subscriptions.push({ dispose: () => clearTimeout(settle) });
    for (const [folder, pattern] of WATCHED[view] || []) {
      const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(vscode.Uri.file(path.join(root, folder)), pattern));
      context.subscriptions.push(watcher, watcher.onDidCreate(later), watcher.onDidChange(later), watcher.onDidDelete(later));
    }
  };

  // the editor area opens a dragged row from these links only: it does not read resourceUri
  const dragged = (rows, data) => {
    const root = desk.folder();
    const files = rows.filter((row) => FILE_ROWS.includes(row.kind));
    if (files.some((row) => row.kind === "file" && row.rel.startsWith(`${views.SETTINGS}/`))) warnCopilot(root);
    // no link for a file that no tab can show: a chat still takes its row
    const links = files.filter((row) => desk.canShow(row.rel)).map((row) => uriOf(root, row.rel).toString());
    if (links.length) data.set(DROPPED_LINKS, new vscode.DataTransferItem(links.join("\r\n")));
  };

  for (const view of Object.values(views.VIEWS)) {
    const changed = new vscode.EventEmitter();
    const treeDataProvider = {
      onDidChangeTreeData: changed.event,
      getTreeItem: (row) => itemOf(row, view, saving, desk.folder()),
      getChildren: async (row) => {
        if (row) return childrenOf(row);
        let rows = [];
        try {
          const root = desk.folder();
          if (!root || desk.refusal(root)) return rows;
          watch(root, view);
          rows = await rowsOf[view](root);
          return rows;
        } finally {
          vscode.commands.executeCommand("setContext", emptyKey(view), rows.length === 0);
        }
      },
    };
    const dragAndDropController = { dragMimeTypes: [DROPPED_LINKS], dropMimeTypes: [], handleDrag: dragged };
    if (view === views.VIEWS.resume) Object.assign(dragAndDropController, { dropMimeTypes: [DROPPED_FILES, DROPPED_LINKS], handleDrop: (row, data) => run(dropped, data) });
    const options = { treeDataProvider, dragAndDropController, showCollapseAll: view === views.VIEWS.jobs };
    const tree = vscode.window.createTreeView(view, options);
    lists[view] = { tree, changed };
    context.subscriptions.push(tree, changed, tree.onDidChangeVisibility((e) => { if (e.visible) refresh(view); }));
  }

  // every click comes through here: the gate first, then the action
  async function run(action, arg) {
    const root = desk.folder();
    const refused = root ? desk.refusal(root) : start.SETUP_UNSUPPORTED_LINE;
    if (refused) return message(refused);
    working += 1;
    try {
      await action(root, arg);
    } catch {
      message(FAILED_LINE);
    } finally {
      working -= 1;
    }
  }

  const inView = (view, task) => vscode.window.withProgress({ location: { viewId: view } }, task);

  // the lines of a task: the status bar while it runs, a message where the user has to act on the last one
  async function chatTask(root, view, words) {
    if (desk.formShows(root)) {
      await desk.showSide();
      return message(FORM_LINE_SEARCH);
    }
    let last = "";
    const ui = { busy() {}, keeper: desk.keeper(root), context, tell: (text) => { last = text; vscode.window.setStatusBarMessage(text, today.CLEAR_MS); } };
    const ran = await inView(view, () => desk.say(root, words, ui));
    if ((!ran || ran === "copy") && last) message(last);
  }

  const tellAndRefresh = (text) => {
    message(text);
    refreshAll();
  };
  const open = (root, rel, how = "file") => desk.open(root, rel, how, { tell: tellAndRefresh, moved: MOVED_LINE });

  function openChecked(root, rel, how) {
    const clean = today.cleanPath(rel);
    return clean ? open(root, clean, how) : message(CANT_OPEN_LINE);
  }

  // a row names its job by its folder, and the job is read again: a list on screen can be older than the folders
  async function jobFor(root, arg, action, title) {
    const all = await views.jobs(diskOf(root));
    if (arg && typeof arg.rel === "string") {
      const job = all.find((one) => one.rel === arg.rel);
      if (job && (!action || views.mayDo(action, job))) return job;
      refresh(views.VIEWS.jobs);
      message(MOVED_LINE);
      return null;
    }
    const fits = all.filter((job) => !action || views.mayDo(action, job));
    if (!fits.length) {
      message(NO_JOBS_LINE);
      return null;
    }
    const stageOf = (job) => [...views.STAGES, views.LOOSE].find((s) => s.key === job.stage).label;
    const pick = await vscode.window.showQuickPick(fits.map((job) => ({ label: views.pickText(job.label), description: stageOf(job), job })),
      { title, placeHolder: "Which job?", matchOnDescription: true });
    return pick ? pick.job : null;
  }

  async function setStatus(root, job, action) {
    const words = tpls.find((t) => t.id === action.say).words.replace("{n}", job.num);
    saving.add(job.num);
    refresh(views.VIEWS.jobs);
    try {
      await desk.keeper(root).set(job.num, action.say, words, true);
    } finally {
      saving.delete(job.num);
      refresh(views.VIEWS.jobs);
    }
  }

  function doJob(root, job, action) {
    if (action.id === "openResume") return openChecked(root, job.resume);
    if (action.id === "openPosting") return desk.openLink(job.url);
    if (action.id === "showFolder") return desk.open(root, job.rel, "folder", { tell: tellAndRefresh, moved: MOVED_LINE });
    if (action.status) return setStatus(root, job, action);
    return chatTask(root, views.VIEWS.jobs, tpls.find((t) => t.id === action.say).words.replace("{n}", job.num));
  }

  // the right-click menu for a finger, a keyboard, and a user who never clicks right
  async function more(root, arg) {
    const job = await jobFor(root, arg, null, MORE_TITLE);
    if (!job) return;
    const items = views.ACTIONS.filter((action) => views.mayDo(action, job)).map((action) => ({ label: views.titleOf(action, tpls), action }));
    const firstStatus = items.findIndex((item) => item.action.status);
    if (firstStatus > 0) items.splice(firstStatus, 0, { label: "Where it stands", kind: vscode.QuickPickItemKind.Separator });
    const pick = await vscode.window.showQuickPick(items, { title: views.pickText(job.label), placeHolder: MORE_TITLE });
    if (pick) await doJob(root, job, pick.action);
  }

  // the path from Job Finder's folder of a file that is in one of its own folders, null = a file from elsewhere
  const ownRel = (root, file) => today.cleanPath(start.relInside({ root, file, platform: process.platform, realpath: fs.realpathSync }));

  async function isMade(root, rel) {
    if (!rel) return false;
    if (rel.startsWith(`${views.JOBS}/`)) return views.RESUME_PDF.test(rel.split("/").pop());
    return (await views.resumeFiles(diskOf(root))).some((row) => row.rel === rel && row.label === views.MADE_RESUME);
  }

  async function addResume(root, from = null) {
    if (desk.formShows(root)) {
      await desk.showSide();
      return message(FORM_LINE);
    }
    const file = from || await desk.pickResume();
    if (!file) return;
    if (await isMade(root, ownRel(root, file))) return message(MADE_FILE_LINE);
    const got = await inView(views.VIEWS.resume, () => {
      const taken = desk.takeResume(root, file);
      vscode.window.setStatusBarMessage(READING, taken);
      return taken;
    });
    refresh(views.VIEWS.resume);
    if (got.error) return message(got.error);
    await chatTask(root, views.VIEWS.resume, tpls.find((t) => t.id === "import").words);
  }

  async function copyPath(root, arg) {
    const rel = arg && today.cleanPath(arg.rel);
    if (!rel) return message(CANT_OPEN_LINE);
    const file = desk.place(root, rel, { tell: tellAndRefresh, moved: MOVED_LINE });
    if (!file) return;
    await vscode.env.clipboard.writeText(file);
    vscode.window.setStatusBarMessage(PATH_COPIED_LINE, today.CLEAR_MS);
  }

  async function dropped(root, data) {
    const files = [];
    data.forEach((item) => {
      const file = item.asFile();
      if (file && file.uri && file.uri.scheme === "file") files.push(file.uri.fsPath);
    });
    const links = data.get(DROPPED_LINKS);
    if (!files.length && links) {
      for (const line of String(await links.asString()).split(/\r?\n/).filter((l) => l && !l.startsWith("#"))) {
        const uri = vscode.Uri.parse(line);
        // a host in the link = another computer: Windows contacts it at the first look at the file
        if (uri.scheme === "file" && !uri.authority) files.push(uri.fsPath);
      }
    }
    if (!files.length) return message(NO_FILE_LINE);
    if (new Set(files).size > 1) return message(ONE_FILE_LINE);
    const rel = ownRel(root, files[0]);
    if (rel) return message(await isMade(root, rel) ? MADE_FILE_LINE : OWN_FILE_LINE);
    return addResume(root, files[0]);
  }

  const warnCopilot = (root) => {
    if (desk.ai(root) === "copilot") vscode.window.setStatusBarMessage(COPILOT_TAB_LINE, today.CLEAR_MS);
  };

  async function showKnows(root) {
    await inView(views.VIEWS.settings, () => desk.run(root, ["about", "show"]));
    await open(root, views.KNOWS_PAGE);
    warnCopilot(root);
  }

  async function chooseAi(root) {
    const now = desk.ai(root);
    const pick = await vscode.window.showQuickPick(start.SETUP_AIS.map(({ ai, label }) => ({ label, ai, description: ai === now ? "in use now" : "" })),
      { title: "Which AI do you use?", placeHolder: "CEZ Job Finder's buttons use its chat" });
    if (!pick || pick.ai === now) return;
    await inView(views.VIEWS.settings, () => desk.run(root, ["ai", pick.ai]));
    refresh(views.VIEWS.settings);
    desk.redrawToday();
  }

  async function pickFile(rows, title) {
    if (rows.length < 2) return rows[0];
    const pick = await vscode.window.showQuickPick(rows.map((row) => ({ label: views.pickText(row.label), description: views.pickText(row.note), row })), { title });
    return pick ? pick.row : null;
  }

  async function openGuide(root) {
    const rows = await views.guides(diskOf(root));
    if (!rows.length) return message(NO_GUIDE_LINE);
    const row = await pickFile(rows, "Which guide?");
    if (row) await openChecked(root, row.rel);
  }

  async function openMyResume(root) {
    const rows = await views.resumeFiles(diskOf(root));
    if (!rows.length) return addResume(root);
    const row = await pickFile(rows, "Which file?");
    if (row) await openChecked(root, row.rel);
  }

  async function openSetting(root, kind) {
    const row = (await views.settings(diskOf(root), null)).find((one) => one.kind === kind && one.rel);
    if (!row) return message(kind === "search" ? FORM_LINE_SEARCH : NO_NOTES_LINE);
    await openChecked(root, row.rel);
    if (kind === "file") warnCopilot(root);
  }

  function openRow(root, arg) {
    if (!arg) return undefined;
    if (arg.kind === "knows") return showKnows(root);
    if (arg.kind === "ai") return chooseAi(root);
    const opened = openChecked(root, arg.rel);
    if (arg.kind === "file" && String(arg.rel).startsWith(`${views.SETTINGS}/`)) warnCopilot(root);
    return opened;
  }

  const sayWords = (id, view) => (root) => chatTask(root, view, tpls.find((t) => t.id === id).words);
  const showFolder = (top) => (root) => desk.open(root, top, "folder", { tell: message, moved: NO_FOLDER_LINE });

  const commands = {
    [OPEN_ROW]: openRow,
    "cezJobFinder.file.showInFolder": (root, arg) => openChecked(root, arg && arg.rel, "mark"),
    "cezJobFinder.file.copyPath": copyPath,
    [`${views.JOB_COMMAND}more`]: more,
    "cezJobFinder.jobs.find": sayWords("find", views.VIEWS.jobs),
    "cezJobFinder.jobs.showFolder": showFolder(views.JOBS),
    "cezJobFinder.resume.add": (root) => addResume(root),
    "cezJobFinder.resume.open": openMyResume,
    "cezJobFinder.resume.showFolder": showFolder(views.RESUME),
    "cezJobFinder.guides.open": openGuide,
    "cezJobFinder.settings.changeSearch": sayWords("search", views.VIEWS.settings),
    "cezJobFinder.settings.openSearch": (root) => openSetting(root, "search"),
    "cezJobFinder.settings.openNotes": (root) => openSetting(root, "file"),
    "cezJobFinder.settings.showKnows": showKnows,
    "cezJobFinder.settings.chooseAi": chooseAi,
    "cezJobFinder.refresh": async () => refreshAll(),
  };
  for (const action of views.ACTIONS) {
    commands[views.JOB_COMMAND + action.id] = async (root, arg) => {
      const job = await jobFor(root, arg, action, views.titleOf(action, tpls));
      if (job) await doJob(root, job, action);
    };
  }
  for (const [name, action] of Object.entries(commands)) {
    context.subscriptions.push(vscode.commands.registerCommand(name, (arg) => run(action, arg)));
  }

  return { refreshAll, isBusy: () => working > 0, isShown: () => Object.values(lists).some(({ tree }) => tree.visible === true) };
}

module.exports = { register, OPEN_ROW };
