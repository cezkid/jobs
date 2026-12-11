import argparse
import json
import sys
import textwrap
from datetime import date, datetime, timezone
from pathlib import Path

import best
import cfg
import rank
import store
from resume import handoff, jd, knockout, schema, tailor
from resume.handoff import STRING, STRINGS, array, obj

# why + what was measured: app/docs/jobs/fit-read.md
WEIGHTS = ("must", "matters", "minor")
MUST, MATTERS, MINOR = WEIGHTS
SHOWN = ("yes", "partly", "no", "cant_tell")
YES, PARTLY, NO, CANT_TELL = SHOWN
LABELS = ("most", "some", "few")
MOST, SOME, FEW = LABELS
# share of the asks that matter the resume backs: at or over = "most", under = "few" (convention)
MOST_SHARE = 2 / 3
FEW_SHARE = 1 / 3
PARTLY_COUNTS = 0.5
# this many musts with nothing behind them = "few", whatever else is backed
MUSTS_MISSING_FEW = 2
SHOWN_LINES = 3
QUOTE_CHARS = 140

FIT_SCHEMA = obj(asks=array(obj(requirement={"type": "integer"}, weight=STRING, shown=STRING,
                                evidence=STRINGS, note=STRING)))

FIT_SYSTEM = f"""Read one job posting against one person's resume details. Say, ask by ask, what the resume shows.
You judge each ask; a program counts them and words the result. The person decides whether to apply: never tell
them to, never predict what the employer will do.

Work in two passes.

Pass 1 - the posting alone, before you read the resume. Give every requirement a `weight`:
- `{MUST}`: the posting makes it a condition - "required", "must", "minimum", a licence, a degree, a number of years.
- `{MATTERS}`: a main part of the work, not worded as a condition.
- `{MINOR}`: a duty anyone in the job does, a personal trait, a wish ("a plus", "preferred", "ideally").
Weight comes from the posting's words only. Never raise or lower it because of what the resume holds.

Pass 2 - the resume details. Give every requirement a `shown`:
- `{YES}`: lines in the resume details show this very thing. Cite them in `evidence`.
- `{PARTLY}`: lines show something near it - a related tool, fewer years, a smaller scale, the same work in another
  field. Cite them, and say the difference in `note`.
- `{NO}`: the resume details show nothing for it, and it is a thing a resume shows (a tool, a licence, a kind of work, years).
- `{CANT_TELL}`: a resume does not answer it - work permit, citizenship, location, travel, hours, age, a personal
  trait - or the line is too vague to judge.
A gap you only infer is `{CANT_TELL}`, never `{NO}`: a resume that is silent about a trait shows no gap.

`evidence` = refs into the resume details: a bullet's `id`; `certifications[i]`; `education[i]`; `other[i].lines[j]`;
`skills:<item>` copied as written; the input's `work_link` ref for an ask to see their work, when it is not null.
`{YES}` and `{PARTLY}` need one or more; `{NO}` and `{CANT_TELL}` take none. Cite the one or two strongest lines, never
every line that shares a word.

`note`: one plain sentence the person can read, or "". `{PARTLY}` needs one. Never a number, title, tool or fact the
resume details do not hold.

One entry per requirement `index`, each index once.
"""


def bullets(master: dict) -> dict[str, str]:
    return {b["id"]: b["claim"] for e in tailor.entries_by_id(master).values() for b in e.get("bullets") or []}


def ref_problem(master: dict, ref: str) -> str | None:
    """Why one evidence ref names nothing in the resume details, or None when it stands."""
    if any(p.match(ref) for p in (tailor.LINK_REF, tailor.OTHER_REF, tailor.EVIDENCE_REF)) or ref.startswith(tailor.SKILL_REF):
        every_skill = {"skills": master.get("skills") or []}
        return tailor.evidence_problem(master, every_skill, ref, set())
    return None if ref in bullets(master) else "not a bullet id in the resume details"


def ref_text(master: dict, ref: str) -> str:
    return bullets(master).get(ref) or tailor.evidence_text(master, {}, ref)


def never_a_gap(text: str) -> bool:
    """A line no resume answers (form question, trait): silence on it is never a gap."""
    form_only = best.NOT_ON_RESUME.search(text) or (best.CITIZEN.search(text) and not knockout.SECURITY_CLEARANCE.search(text))
    return bool(form_only) or tailor.is_trait(text)


def visible_miss(master: dict, requirement: dict, today: date) -> str | None:
    """knockout's own reading of one line: years, degree, licence or work link the resume details visibly lack."""
    lines = knockout.shortfalls(master, {"requirements": [{**requirement, "priority": "required"}]}, today)
    return lines[0] if lines else None


def a_condition(requirement: dict) -> bool:
    text = requirement["text"]
    worded = requirement["priority"] == "required" or best.MUST.search(text)
    return bool(worded) and bool(best.asked(text)) and not tailor.is_trait(text)


def check(master: dict, job: dict, answer: dict, today: date) -> list[str]:
    """Violations the AI fixes: shape, refs that name nothing, and judgements the resume's own facts refuse."""
    count = len(job["requirements"])
    indexes = [a["requirement"] for a in answer["asks"]]
    out = [f"requirement {i} listed twice" for i in sorted({i for i in indexes if indexes.count(i) > 1})]
    out += [f"requirement {i} out of range 0-{count - 1}" for i in indexes if not 0 <= i < count]
    out += [f"requirement {i} missing" for i in range(count) if i not in indexes]
    for a in answer["asks"]:
        i = a["requirement"]
        if not 0 <= i < count:
            continue
        requirement, where = job["requirements"][i], f"requirement {i}"
        if a["weight"] not in WEIGHTS:
            out.append(f"{where}: weight {a['weight']!r} is not one of {', '.join(WEIGHTS)}")
        if a["shown"] not in SHOWN:
            out.append(f"{where}: shown {a['shown']!r} is not one of {', '.join(SHOWN)}")
            continue
        cited = a["shown"] in (YES, PARTLY)
        if cited and not a["evidence"]:
            out.append(f"{where}: shown {a['shown']} needs evidence - cite the line, or say {NO}")
        if not cited and a["evidence"]:
            out.append(f"{where}: shown {a['shown']} takes no evidence")
        out += [f"{where}: evidence {ref!r} {problem}" for ref in a["evidence"] if (problem := ref_problem(master, ref))]
        if a["shown"] == PARTLY and not a["note"].strip():
            out.append(f"{where}: shown {PARTLY} needs a note saying what differs")
        if a["weight"] == MUST and not a_condition(requirement):
            out.append(f"{where}: the posting does not word this as a condition (a wish, a trait or a duty) - "
                       f"weight {MATTERS} or {MINOR}")
        miss = visible_miss(master, requirement, today)
        if miss and a["shown"] == YES:
            out.append(f"{where}: the resume details' own dates, degrees and licences say otherwise - {miss} "
                       f"Say {PARTLY} with the difference, or {NO}")
        if not miss and a["shown"] == NO and never_a_gap(requirement["text"]):
            out.append(f"{where}: a resume does not answer this line (a form question or a trait) - {CANT_TELL}")
    return out


def result(job: dict, answer: dict) -> dict:
    """The counted read: label by code, never by the AI. Minor asks and can't-tell lines are not counted."""
    rows = sorted(({**job["requirements"][a["requirement"]], **a} for a in answer["asks"]),
                  key=lambda r: (WEIGHTS.index(r["weight"]), r["requirement"]))
    counted = [r for r in rows if r["weight"] != MINOR and r["shown"] != CANT_TELL]
    yes, partly = (sum(r["shown"] == s for r in counted) for s in (YES, PARTLY))
    musts_missing = sum(r["weight"] == MUST and r["shown"] == NO for r in counted)
    label = None
    if counted:
        share = (yes + PARTLY_COUNTS * partly) / len(counted)
        label = (FEW if share < FEW_SHARE or musts_missing >= MUSTS_MISSING_FEW
                 else MOST if share >= MOST_SHARE and yes * 2 > len(counted) and not musts_missing else SOME)
    return {"label": label, "backed": yes, "partly": partly, "counted": len(counted),
            "musts_missing": musts_missing, "rows": rows}


def quote(text: str) -> str:
    return '"' + textwrap.shorten(" ".join(text.split()), QUOTE_CHARS, placeholder="...") + '"'


def said(master: dict, read: dict, why: str | None = None) -> list[str]:
    """The read in plain words for the AI to pass on: what is backed, what is missing, never a prediction."""
    if read["label"] is None:
        head = "This posting names too little to tell how your resume fits it."
    else:
        partly = f", {read['partly']} more partly" if read["partly"] else ""
        head = (f"Your resume backs {read['label']} of what this job asks: {read['backed']} of {read['counted']} "
                f"asks that matter{partly}.")
    counted = [r for r in read["rows"] if r["weight"] != MINOR]
    out = [head]
    for title, shown, limit in (("Backs", YES, SHOWN_LINES), ("Partly", PARTLY, SHOWN_LINES), ("Missing", NO, None)):
        rows = [r for r in counted if r["shown"] == shown]
        if not rows:
            continue
        out.append(f"{title}:")
        for r in rows[:limit]:
            must = " (the posting makes it a condition)" if r["weight"] == MUST and shown != YES else ""
            line = f"  {quote(r['text'])}{must}"
            if r["evidence"]:
                line += f" <- {quote(ref_text(master, r['evidence'][0]))}"
            out.append(line + (f" - {r['note'].strip()}" if r["note"].strip() and shown == PARTLY else ""))
        if limit and len(rows) > limit:
            out.append(f"  and {len(rows) - limit} more")
    unread = sum(r["shown"] == CANT_TELL for r in read["rows"])
    if unread:
        out.append(f"Not counted: {unread} lines a resume does not answer (form questions, traits, vague lines).")
    if why:
        out.append(f"Also: {why}")
    return out


def fit_dir(slug: str) -> Path:
    return cfg.ROOT / ".data" / "fit" / slug


def check_command(slug: str) -> str:
    return f'uv run app/jobs.py job-fit check "{slug}"'


def payload(master: dict, job: dict) -> str:
    """Resume details go without the contact block, as in tailoring (tailor.build_request)."""
    return json.dumps({
        "job": {"title": job["title"], "company": job["company"], "description": job["text"],
                "requirements": [{"index": i, **r} for i, r in enumerate(job["requirements"])]},
        "work_link": tailor.work_link(master),
        "resume_details": {k: v for k, v in master.items() if k != "contact"},
    }, indent=1, ensure_ascii=False)


def by_words(config: dict, master: dict, job: dict, today: date) -> str:
    """What code alone can say, for the stop line: the word match + knockout's visible misses."""
    as_row = {**job, "enrichment": {**(job.get("enrichment") or {}), "requirements": job["requirements"]}}
    matched = best.match(as_row, best.resume_facts(config, today))[1]
    words = (f"By word match alone, less sure than a read: your resume backs {matched[0]} of {matched[1]} required asks."
             if matched else "The posting's requirements could not be read by word match either.")
    return " ".join([words, *knockout.shortfalls(master, job, today)])


def why_line(config: dict, slug: str, now: datetime) -> str | None:
    """Pay, place, age and anything that sorts it lower - the list's own reasons; None off the list."""
    conn = store.connect(cfg.db_path(config))
    try:
        if not conn.execute("SELECT 1 FROM jobs WHERE public_slug = ?", (slug,)).fetchone():
            return None
        ranked = rank.rank(store.all_jobs(conn, True), config, now)
    finally:
        conn.close()
    row = next((j for j in ranked if slug == j["public_slug"] or slug in j.get("duplicates", ())), None)
    return rank.reasons(row, config, now) if row else None


def prepare(config: dict, slug: str | None, posting_file: Path | None, url: str) -> None:
    master = schema.load(cfg.resume_path(config, "master"))
    job = tailor.read_job(config, slug, posting_file, url, command="job-fit")
    if job is None:
        return
    conn = store.connect(cfg.db_path(config))
    try:
        with conn:
            num = store.number(conn, job["public_slug"])
    finally:
        conn.close()
    data = fit_dir(job["public_slug"])
    data.mkdir(parents=True, exist_ok=True)
    tailor.write_json(data / "jd.json", job)
    handoff.write_task(data / "task.md", data / "fit.json", FIT_SYSTEM, FIT_SCHEMA, payload(master, job),
                       check_command(job["public_slug"]), by_words(config, master, job, date.today()),
                       "the rules for reading a job against the resume")
    print(f"job {num}")
    tailor.say_hidden(job.get(jd.HIDDEN, 0))


def checked(config: dict, ref: str) -> int:
    master = schema.load(cfg.resume_path(config, "master"))
    slug = tailor.by_number(config, ref)
    data = fit_dir(slug)
    if not (data / "jd.json").exists():
        sys.exit(f"no fit read started for {ref}; run job-fit prepare first")
    job = json.loads((data / "jd.json").read_text(encoding="utf-8"))
    answer = handoff.read_answer(data / "fit.json", FIT_SCHEMA)
    violations = check(master, job, answer, date.today())
    if violations:
        print("\n".join(f"  FAIL  {v}" for v in violations))
        print("FAILED - fix fit.json, rerun check")
        handoff.failed(data / "fit.json")
        return 1
    handoff.passed(data / "fit.json")
    now = datetime.now(timezone.utc)
    read = result(job, answer)
    tailor.write_json(data / "result.json", {"at": store.utc_now(), **read})
    print(f"{job['title']} | {job['company']}")
    print("\n".join(said(master, read, why_line(config, slug, now))))
    print("Pass these lines on in plain words, then ask nothing more: whether to apply is their call.")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="How one job's asks fit the resume, before any resume work")
    steps = ap.add_subparsers(dest="step", required=True)
    p = steps.add_parser("posting", help="pasted posting text -> AI task extracting title, company, requirements")
    p.add_argument("text_file", type=Path)
    p.add_argument("--url", default="")
    p = steps.add_parser("prepare", help="AI task: each ask of the posting against the resume details")
    p.add_argument("slug", nargs="?", help="job number, jobs.public_slug or the row's https link; omit with --posting")
    p.add_argument("--posting", type=Path, help="pasted posting text file, after posting step")
    p.add_argument("--url", default="", help="posting URL, with --posting")
    p = steps.add_parser("check", help="check the AI's fit.json, then print the read in plain words")
    p.add_argument("slug", help="job number or slug")
    args = ap.parse_args()
    if args.step == "posting":
        tailor.posting(args.text_file, args.url, "job-fit")
        return
    config = cfg.load()
    if args.step == "prepare":
        if bool(args.slug) == bool(args.posting):
            ap.error("prepare takes either slug or --posting")
        prepare(config, args.slug and tailor.slug_for(config, args.slug), args.posting, args.url)
    else:
        sys.exit(checked(config, args.slug))


if __name__ == "__main__":
    main()
