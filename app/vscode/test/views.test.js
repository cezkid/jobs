// node --test app/vscode/test/*.test.js: the lists under Today, against folders held in memory
const test = require("node:test");
const assert = require("node:assert");
const views = require("../views");
const today = require("../today");
const start = require("../start");
const say = require("../say.json");
const manifest = require("../package.json");

const tpls = today.templates(say);
const { menus, commands } = manifest.contributes;

// { "My Jobs/x/file": "text" } => the disk that views.js reads
function diskWith(files) {
  return {
    text: async (rel) => files[rel] || "",
    mtime: async (rel) => Number(files[rel]) || 0,
    entries: async (rel) => {
      const inside = Object.keys(files).filter((f) => f.startsWith(`${rel}/`)).map((f) => f.slice(rel.length + 1).split("/"));
      const names = new Map(inside.map(([name, ...rest]) => [name, rest.length > 0]));
      return [...names].map(([name, folder]) => ({ name, folder, file: !folder }));
    },
  };
}

const job = (dir, company, title, { url = null, files = [] } = {}) => ({
  [`${dir}/.data/jd.json`]: JSON.stringify({ company, title, url }), ...Object.fromEntries(files.map((f) => [`${dir}/${f}`, "x"])),
});

test("My Jobs: a job for each folder with a job file, under its stage, with its files in plain names", async () => {
  const acme = "My Jobs/2 Applied/12 - Acme - Data Analyst";
  const all = await views.jobs(diskWith({
    ...job(acme, "Acme", "Data Analyst", { url: "https://jobs.example.com/a?x=1", files: ["Follow-up email.md", "portfolio.pdf", "start-me.cmd",
      "Ana_Cruz_Cover_Letter.pdf", "Cover letter.md", "Ana_Cruz_Resume.pdf", "Job posting.md", "Check before sending.md"] }),
    ...job("My Jobs/1 To apply/13 - Beta - Clerk", "Beta", "Clerk"),
    ...job("My Jobs/my own folder/7 - Gamma - Cook", "Gamma", "Cook"),
    "My Jobs/1 To apply/a note.md": "x",
    "My Jobs/1 To apply/99 - half copied/Job posting.md": "x",
    "My Jobs/3 Heard back/98 - broken/.data/jd.json": "{",
  }));
  assert.deepStrictEqual(all.map((j) => [j.num, j.label, j.stage]), [[13, "Job 13 - Beta - Clerk", "apply"],
    [12, "Job 12 - Acme - Data Analyst", "applied"], [7, "Job 7 - Gamma - Cook", "loose"]]);
  const twelve = all[1];
  assert.deepStrictEqual([twelve.resume, twelve.url], [`${acme}/Ana_Cruz_Resume.pdf`, "https://jobs.example.com/a?x=1"]);
  assert.deepStrictEqual(twelve.files.map((f) => f.label), ["Resume", "Job posting", "Check before sending", "Cover letter",
    "Cover letter, the text", "Follow-up email", "portfolio.pdf"]);
  assert.deepStrictEqual(views.stageRows(all).map((s) => [s.label, s.jobs.length]),
    [["To apply", 1], ["Applied", 1], ["Heard back", 0], ["Closed", 0], ["Other", 1]]);
  assert.deepStrictEqual(views.stageRows([]), [], "an empty list draws its line and its button only with no row at all");
});

// a status click goes by the number: a wrong one files another job
test("a job's number counts only in a folder that still has the name Job Finder gave it", () => {
  const acme = { company: "Acme, Inc.", title: "C++ / Data Analyst (Remote)" };
  assert.equal(views.numberOf("12 - Acme, Inc. - C++ Data Analyst (Remote)", acme), 12);
  assert.equal(views.numberOf("12 - Acme, Inc. - C++ Data", acme), null, "a short name was not cut by Job Finder");
  const long = { company: "Acme", title: "Senior Analyst of Many Different Long Things and Several Other Words and More Still Beyond" };
  assert.equal(views.numberOf("12 - Acme - Senior Analyst of Many Different Long Things and Several Other Words", long), 12, "a long name is cut");
  assert.equal(views.numberOf("12 - Acme - Senior Analyst of Many Different Long Things", long), null, "shortened by hand");
  assert.equal(views.numberOf("12 - Acme - Lead", { company: "Acme", title: `Lead ${"a".repeat(80)}` }), 12, "a cut at a word end can be short");
  assert.equal(views.numberOf("2026 - best ones", acme), null);
  assert.equal(views.numberOf("12", acme), null);
  assert.equal(views.numberOf("12", { company: "", title: "" }), 12);
  assert.equal(views.numberOf("12 - Cafe\u0301 - Cook", { company: "Caf\u00e9", title: "Cook" }), 12, "a Mac splits the accent off");
  for (const name of ["Acme, Inc. - C++", "0 - Acme", "12- Acme", "-1 - Acme"]) assert.equal(views.numberOf(name, acme), null, name);
});

test("an employer's text stays one plain line, and its link opens only as https", async () => {
  const dir = "My Jobs/1 To apply/5 - Evil $(trash) [click](command x) - Boss";
  const [row] = await views.jobs(diskWith(job(dir, "Evil\u202e $(trash)\n[click](command:x)", "Bo\u200bss", { url: "vscode://x.y/run" })));
  assert.deepStrictEqual([row.label, row.url], ["Job 5 - Evil $(trash) [click](command:x) - Boss", null]);
  assert.equal(views.pickText(row.label).includes("$("), false);
  assert.equal(views.mayDo(views.ACTIONS.find((a) => a.id === "openPosting"), row), false);
});

test("a click opens a path inside the four folders only, and none that is hidden", () => {
  for (const rel of ["My Jobs/a/b.pdf", "My Resume/r.pdf", "My Settings/Search settings.yml", "Guides/x.md"]) assert.equal(today.cleanPath(rel), rel);
  for (const rel of ["", "app/jobs.py", ".data/email.env", "My Jobs/../.data/email.env", "My Jobs/a/.data/task.md", "C:/x.pdf", "/etc/x", "My Jobs\\x", null, 5]) {
    assert.equal(today.cleanPath(rel), null, String(rel));
  }
});

test("My Resume, Guides and Settings: plain names, known files first", async () => {
  const disk = diskWith({ "My Resume/Resume details.yml": "x", "My Resume/cv 2024.docx": "x", "My Resume/Ana_Cruz_Resume.pdf": "x", "My Resume/Original resume.pdf": "x",
    "My Resume/.DS_Store": "x", "Guides/Who sees what.md": "x", "Guides/What you can ask.md": "x", "Guides/For students.md": "x",
    "My Settings/Search settings.yml": "x" });
  assert.deepStrictEqual((await views.resumeFiles(disk)).map((r) => r.label), ["The resume you gave", "Resume made by Job Finder", "Resume details", "cv 2024.docx"]);
  const madeAnd = (name) => diskWith({ "My Resume/Resume details.yml": "x", "My Resume/Ana_Cruz_Resume.pdf": "x", [`My Resume/${name}`]: "x" });
  assert.deepStrictEqual((await views.resumeFiles(diskWith({ "My Resume/Ana_Cruz_Resume.pdf": "x" }))).map((r) => r.label), ["Ana_Cruz_Resume.pdf"], "no details yet");
  assert.deepStrictEqual((await views.resumeFiles(madeAnd("New resume.pdf"))).map((r) => r.label), ["Resume made by Job Finder", "Resume details", "New resume.pdf"]);
  assert.deepStrictEqual((await views.resumeFiles(madeAnd("My_Resume.pdf"))).map((r) => r.label), ["Ana_Cruz_Resume.pdf", "My_Resume.pdf", "Resume details"]);
  assert.deepStrictEqual((await views.guides(disk)).map((r) => [r.label, r.note]), [["What you can ask", ""], ["For students", ""], ["Who sees what", ""]]);
  const rows = await views.settings(disk, "claude");
  assert.deepStrictEqual(rows.map((r) => [r.kind, r.label, r.note]), [["search", "Search settings", ""],
    ["knows", "What Job Finder knows about you", ""], ["ai", "Your AI", "Claude"]]);
  assert.equal((await views.settings(diskWith({ "My Settings/About me.yml": "x" }), null)).map((r) => r.note || r.label).join(), "Notes about you,What Job Finder knows about you,not chosen yet");
});

test("the manifest names each list and shows it as it shows Today, folded", () => {
  const own = manifest.contributes.views.cezJobFinder;
  const side = own.find((v) => v.id === start.SIDE_VIEW);
  assert.deepStrictEqual(own.filter((v) => Object.values(views.VIEWS).includes(v.id)).map((v) => [v.id, v.name, v.visibility, v.when]),
    [["jobs", "My Jobs"], ["resume", "My Resume"], ["guides", "Guides"], ["settings", "Settings"]].map(([key, name]) => [views.VIEWS[key], name, "collapsed", side.when]));
  assert.equal(own.indexOf(side) < own.findIndex((v) => v.id === views.VIEWS.jobs), true, "Today is not on top");
  for (const { view, contents } of manifest.contributes.viewsWelcome) {
    const links = [...contents.matchAll(/\(command:([\w.]+)\)/g)].map((found) => found[1]);
    assert.ok(links.length === 1 && commands.some((c) => c.command === links[0]), view);
  }
});

const offers = (menu, row, group = /./) => menus[menu].filter((m) => group.test(m.group)).filter((m) => {
  const rule = /viewItem =~ \/(.+)\/$/.exec(m.when);
  return rule && new RegExp(rule[1]).test(views.contextOf(row));
}).map((m) => m.command || m.submenu);

test("the right-click menu offers what the ... list offers, for each kind of job", () => {
  const statuses = "cezJobFinder.job.stands";
  for (const stage of [...views.STAGES, views.LOOSE].map((s) => s.key)) {
    for (const num of [12, null]) for (const resume of ["My Jobs/r.pdf", null]) for (const url of ["https://a.b", null]) {
      const row = { kind: "job", stage, num, resume, url };
      const listed = views.ACTIONS.filter((a) => views.mayDo(a, row));
      const names = (some) => some.map((a) => views.JOB_COMMAND + a.id);
      const shown = offers("view/item/context", row, /^\d/);
      assert.deepStrictEqual(shown, [...names(listed.filter((a) => !a.status)), ...(num ? [statuses] : [])], JSON.stringify(row));
      if (num) assert.deepStrictEqual(offers(statuses, row), names(listed.filter((a) => a.status)));
    }
  }
  const saving = menus["view/item/context"].filter((m) => new RegExp(/viewItem =~ \/(.+)\/$/.exec(m.when)?.[1] || "^$").test("cezJobFinder:saving"));
  assert.deepStrictEqual(saving, [], "a job on its way to another stage takes a second click");
});

test("a file row can be shown in the file manager and its path copied; nothing renames or deletes one", () => {
  const forFile = ["cezJobFinder.file.showInFolder", "cezJobFinder.file.copyPath"];
  for (const kind of ["file", "search"]) assert.deepStrictEqual(offers("view/item/context", { kind }), forFile);
  for (const kind of ["stage", "knows", "ai"]) assert.deepStrictEqual(offers("view/item/context", { kind, stage: "apply" }), []);
  assert.ok(!commands.some((c) => /rename|delete|remove/i.test(`${c.command} ${c.title}`)));
});

test("each action is in the palette under Job Finder's name, with the words of say.json", () => {
  for (const action of views.ACTIONS) {
    const entry = commands.find((c) => c.command === views.JOB_COMMAND + action.id);
    assert.deepStrictEqual([entry.title, entry.category], [views.titleOf(action, tpls), "CEZ Job Finder"]);
    if (action.status) assert.ok(today.STATUS_SET[action.say], action.id);
    if (action.say) assert.ok(tpls.find((t) => t.id === action.say).words.includes("{n}"));
  }
  const side = manifest.contributes.views.cezJobFinder.find((v) => v.id === start.SIDE_VIEW);
  for (const { command } of commands.filter((c) => c.category)) {
    const rules = menus.commandPalette.filter((m) => m.command === command).map((m) => m.when);
    const needsRow = /^cezJobFinder\.(openRow|file\.\w+)$/.test(command);
    assert.deepStrictEqual(rules, [needsRow ? "false" : side.when], command);
  }
});

test("two made resumes in a job folder: the newest is its resume, the others keep their names", async () => {
  const dir = "My Jobs/1 To apply/5 - Acme - Cook";
  const [row] = await views.jobs(diskWith({ ...job(dir, "Acme", "Cook"), [`${dir}/Ana_Resume.pdf`]: "1", [`${dir}/Ana_Cruz_Resume.pdf`]: "2", [`${dir}/Zed_Resume.pdf`]: "3" }));
  assert.equal(row.resume, `${dir}/Zed_Resume.pdf`);
  assert.deepStrictEqual(row.files.map((f) => f.label), ["Resume", "Ana_Cruz_Resume.pdf", "Ana_Resume.pdf"]);
});

test("a file of the folder is seen as its own where the disk ignores case", () => {
  const inside = (platform, file) => start.relInside({ root: "/Users/ana/jobs", file, platform, realpath: (p) => p });
  const file = "/Users/Ana/jobs/My Resume/cv.pdf";
  assert.equal(inside("darwin", file), "My Resume/cv.pdf");
  assert.equal(inside("linux", file), null);
  assert.equal(inside("darwin", "/Users/ana/jobs-old/cv.pdf"), null);
});

test("Find new jobs shows a chat icon, not a filter", () => {
  assert.equal(commands.find((c) => c.command === "cezJobFinder.jobs.find").icon, "$(comment-discussion)");
});
