// What the lists under Today show. A folder name or a title can hold an employer's text: it becomes a label,
// never a command, a link or markup
const today = require("./today");

const JOBS = "My Jobs";
const RESUME = "My Resume";
const SETTINGS = "My Settings";
const GUIDES = "Guides";
const VIEWS = { jobs: "cezJobFinder.myJobs", resume: "cezJobFinder.myResume", guides: "cezJobFinder.guides", settings: "cezJobFinder.settings" };

// app/status.py STAGES, in the order that a job goes through them
const STAGES = [
  { key: "apply", folder: "1 To apply", label: "To apply" },
  { key: "applied", folder: "2 Applied", label: "Applied" },
  { key: "heard", folder: "3 Heard back", label: "Heard back" },
  { key: "closed", folder: "4 Closed", label: "Closed" },
];
// a job folder that the user moved out of the stages
const LOOSE = { key: "loose", folder: null, label: "Other" };

const JOB_DATA = ".data";
const JOB_FILE = "jd.json";
const DEEPEST_JOB = 6;
const LABEL_MAX = 200;
// app/resume/tailor.py MAX_FOLDER_CHARS and ILLEGAL_IN_NAME
const MAX_FOLDER_CHARS = 80;
const ILLEGAL_IN_NAME = /[<>:"/\\|?*\x00-\x1f]/g;

const AI_LABELS = { claude: "Claude", chatgpt: "ChatGPT", copilot: "GitHub Copilot" };
// app/about.py VIEW, written by `about show`
const KNOWS_PAGE = `${JOB_DATA}/What Job Finder knows about you.md`;
const SEARCH_FILE = "Search settings.yml";
const NOTES_FILE = "About me.yml";

// the kinds that a list shows; the file manager shows the others
const LISTED = /\.(pdf|md|docx?|docm|rtf|odt|pages|txt|ya?ml|csv|png|jpe?g)$/i;
const PAGE = /\.md$/i;

const COVER_LETTER_PDF = /_Cover_Letter\.pdf$/i;
// app/resume/render.py file_name
const RESUME_PDF = /^(.+_)?Resume\.pdf$/;
const MADE_RESUME = "Resume made by Job Finder";
const DETAILS = "Resume details";
const NAMES_IN = {
  job: [[RESUME_PDF, "Resume"], [/^Job posting\.md$/, "Job posting"], [/^Check before sending\.md$/, "Check before sending"],
    [COVER_LETTER_PDF, "Cover letter"], [/^Cover letter\.md$/, "Cover letter, the text"], [/^Application answers\.md$/, "Application answers"],
    [/^Follow-up email\.md$/, "Follow-up email"]],
  resume: [[/^Original resume\./, "The resume you gave"], [RESUME_PDF, MADE_RESUME], [/^Resume details\.yml$/, DETAILS],
    [/^Resume feedback\.md$/, "Resume feedback"]],
  guides: [[/^What you can ask\.md$/, "What you can ask"]],
};

// one line of text for a label: no control characters, none that turns or hides the text around it
function plain(text) {
  return String(text == null ? "" : text).replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, " ")
    .replace(/[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g, "").replace(/ +/g, " ").trim().slice(0, LABEL_MAX);
}

// a notification draws [text](command:x) as a link that runs: a file's name must not make one
function inert(text) {
  return String(text).replace(/\]\(/g, "] (");
}

const letters = (text) => String(text || "").normalize("NFC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

// the words of a job folder's name after its number, as app/resume/tailor.py folder_name makes them
function folderWords(num, company, title) {
  let words = (company ? `${company} - ${title}` : title).replace(ILLEGAL_IN_NAME, " ").split(/\s+/).filter(Boolean).join(" ");
  const room = MAX_FOLDER_CHARS - num.length - " - ".length;
  if ([...words].length > room) {
    const head = [...words].slice(0, room + 1).join("");
    words = head.includes(" ") ? head.slice(0, head.lastIndexOf(" ")) : head;
  }
  return words.replace(/[ .,&-]+$/, "");
}

// Guards a click against another job's number: a renamed folder gets none. A new number with the same words
// passes, since the job file holds no number
function numberOf(name, { company, title }) {
  const found = /^([1-9]\d{0,5})(?: - (.*))?$/.exec(name);
  return found && letters(found[2]) === letters(folderWords(found[1], company, title)) ? Number(found[1]) : null;
}

function jobFile(text) {
  try {
    const job = JSON.parse(text);
    return job && typeof job === "object" && !Array.isArray(job) ? job : null;
  } catch {
    return null;
  }
}

// known files first, in the order of `names`, then the user's own
function fileRows(dir, entries, names) {
  const place = (name) => {
    const at = names.findIndex(([re]) => re.test(name));
    return at < 0 ? names.length : at;
  };
  return entries.filter((e) => e.file && !e.name.startsWith(".") && LISTED.test(e.name))
    .map(({ name }) => ({ name, at: place(name) }))
    .sort((a, b) => a.at - b.at || a.name.localeCompare(b.name))
    .map(({ name, at }) => {
      const known = names[at];
      return { kind: "file", rel: `${dir}/${name}`, label: known ? known[1] : plain(name.replace(PAGE, "")), note: known ? plain(name) : "" };
    });
}

// two made resumes in one job folder: the newest is "Resume", the others keep their file names
async function oneResume(disk, files) {
  const made = files.filter((f) => RESUME_PDF.test(f.rel.split("/").pop()));
  if (made.length < 2) return files;
  const times = await Promise.all(made.map((f) => disk.mtime(f.rel)));
  const newest = made[times.indexOf(Math.max(...times))];
  return [newest, ...files.filter((f) => f !== newest).map((f) => (made.includes(f) ? { ...f, label: f.note, note: "" } : f))];
}

async function jobRow(disk, rel, job, entries) {
  const parts = rel.split("/");
  const name = parts[parts.length - 1];
  const num = numberOf(name, { company: job.company || "", title: job.title || "" });
  const files = await oneResume(disk, fileRows(rel, entries, NAMES_IN.job));
  const resume = files.find((f) => RESUME_PDF.test(f.rel.split("/").pop()));
  const isStaged = parts.length > 2;
  return {
    kind: "job", rel, num, files, resume: resume ? resume.rel : null, url: today.cleanUrl(job.url),
    stage: ((isStaged && STAGES.find((s) => s.folder === parts[1])) || LOOSE).key,
    label: [num ? `Job ${num}` : "", plain(job.company), plain(job.title)].filter(Boolean).join(" - ") || plain(name),
  };
}

// each folder under My Jobs that holds a job file, at any depth (app/resume/tailor.py job_dirs), newest number first
async function jobs(disk) {
  const found = [];
  const walk = async (rel, depth) => {
    const entries = await disk.entries(rel);
    if (rel !== JOBS && entries.some((e) => e.folder && e.name === JOB_DATA)) {
      const job = jobFile(await disk.text(`${rel}/${JOB_DATA}/${JOB_FILE}`));
      if (job) found.push(await jobRow(disk, rel, job, entries));
    }
    if (depth < DEEPEST_JOB) await Promise.all(entries.filter((e) => e.folder && !e.name.startsWith(".")).map((e) => walk(`${rel}/${e.name}`, depth + 1)));
  };
  await walk(JOBS, 0);
  return found.sort((a, b) => (b.num || 0) - (a.num || 0) || a.rel.localeCompare(b.rel));
}

// every stage once there is a job, so the user sees where one goes next
function stageRows(all) {
  if (!all.length) return [];
  return [...STAGES, LOOSE].map(({ key, label }) => ({ kind: "stage", stage: key, label, jobs: all.filter((job) => job.stage === key) }))
    .filter((row) => row.stage !== LOOSE.key || row.jobs.length);
}

async function resumeFiles(disk) {
  const rows = fileRows(RESUME, await disk.entries(RESUME), NAMES_IN.resume);
  // A made resume comes from the details. No details, or two such names: a file can be the user's own
  const isSure = rows.some((row) => row.label === DETAILS) && rows.filter((row) => row.label === MADE_RESUME).length === 1;
  return rows.map((row) => (row.label === MADE_RESUME && !isSure ? { ...row, label: row.note, note: "" } : row));
}

async function guides(disk) {
  return fileRows(GUIDES, (await disk.entries(GUIDES)).filter((e) => PAGE.test(e.name)), NAMES_IN.guides).map((row) => ({ ...row, note: "" }));
}

async function settings(disk, ai) {
  const entries = await disk.entries(SETTINGS);
  const file = (name, label, kind) => (entries.some((e) => e.file && e.name === name) ? [{ kind, rel: `${SETTINGS}/${name}`, label, note: "" }] : []);
  return [
    ...file(SEARCH_FILE, "Search settings", "search"),
    ...file(NOTES_FILE, "Notes about you", "file"),
    { kind: "knows", label: "What Job Finder knows about you", note: "" },
    { kind: "ai", label: "Your AI", note: AI_LABELS[ai] || "not chosen yet" },
  ];
}

// The row, its right-click menu, the "..." list and the palette follow this list (package.json names the same).
// say = id in say.json; status = saved here with no chat; at = the stages that offer it, none named = all
const ACTIONS = [
  { id: "openResume", title: "Open its resume", needs: "resume" },
  { id: "openPosting", title: "Open the job posting", needs: "posting" },
  { id: "showFolder", title: "Show its folder" },
  { id: "apply", say: "apply", needs: "number", at: ["apply", "loose"] },
  { id: "followUp", say: "follow_up", needs: "number", at: ["applied", "heard", "loose"] },
  { id: "practise", say: "practise", needs: "number", at: ["applied", "heard", "loose"] },
  { id: "sent", say: "sent", status: true, needs: "number", at: ["apply", "heard", "closed", "loose"] },
  { id: "heardBack", say: "heard_back", status: true, needs: "number" },
  { id: "interview", say: "interview", status: true, needs: "number" },
  { id: "offer", say: "offer", status: true, needs: "number" },
  { id: "saidNo", say: "said_no", status: true, needs: "number" },
  { id: "notSending", say: "not_sending", status: true, needs: "number" },
  { id: "closed", say: "closed", status: true, needs: "number" },
];
const JOB_COMMAND = "cezJobFinder.job.";
const HAS = { number: (job) => !!job.num, resume: (job) => !!job.resume, posting: (job) => !!job.url };

function mayDo(action, job) {
  return (!action.needs || HAS[action.needs](job)) && (!action.at || action.at.includes(job.stage));
}

function titleOf(action, tpls) {
  return action.title || tpls.find((t) => t.id === action.say).label;
}

// what the `when` lines of package.json read: the kind, then one +flag for each thing that the row has
// (the pattern of GitLens's contextValue)
function contextOf(row) {
  if (row.kind !== "job") return `cezJobFinder:${row.kind}`;
  return ["cezJobFinder:job", row.stage, ...Object.keys(HAS).filter((flag) => HAS[flag](row))].join("+");
}

// a pick list draws $(name) in a label as an icon; a row of a tree does not
function pickText(text) {
  return text.replace(/\$\(/g, "$ (");
}

module.exports = {
  JOBS, RESUME, SETTINGS, GUIDES, VIEWS, STAGES, LOOSE, KNOWS_PAGE, AI_LABELS, ACTIONS, JOB_COMMAND,
  MADE_RESUME, RESUME_PDF, plain, inert, numberOf, jobs, stageRows, resumeFiles, guides, settings, mayDo, titleOf, contextOf, pickText,
};
