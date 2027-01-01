"""Resume feedback: how the user's own resume reads, in plain words, with what to do next.

Everything here is measured by code that already exists - lint.py's wording rules, the file
checks, the gap finder - plus a count of the lines showing leadership, initiative and teamwork.
It judges content only. Page layout is not scored: render.py's gates hold every PDF to it
before the user ever sees one (docs/resume/page-format.md).

Writes My Resume/Resume feedback.md and keeps the last result in .data/, so each run can say
what moved since the one before. Statuses are guidance, never a pass mark: a thin area is
something to ask the user about (`resume-gaps`), never words to add (docs/resume/bullets.md Tier 1).
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import cfg
from resume import lint, render, schema

REPORT_NAME = "Resume feedback.md"
STATE = cfg.DATA / "resume-feedback.json"
GUIDE = "../Guides/What makes a good resume.md"
# shown under Details and dates - fires on dates/details in the file, the same line for everyone
BIAS_GUIDE = "../Guides/Unfair hiring - what's known, what helps.md"
STRONG, GOOD, LOOK = "Strong", "Good", "Worth a look"
# no lines to count is not a share of 0: the area says so instead of a grade
UNGRADED, NO_LINES = "Not graded", "No job or project lines yet"
# share of lines carrying a number or scope. Career guidance asks for evidence on most lines,
# not all (docs/resume/bullets.md: "every bullet needs a metric" did not survive) - convention, not measured
NUMBER_STRONG, NUMBER_GOOD = 0.80, 0.60
# a maker's name in front of a tool: "Adobe Premiere Pro" and "Premiere Pro" are one tool
MAKERS = {"adobe", "microsoft", "google", "apple", "autodesk", "blackmagic", "maxon", "avid", "sony", "canon", "dji"}
# lines showing a quality across the page: two or more reads as a pattern, one as a mention
SHOWN_STRONG = 2
# words that show the quality when a line uses them for the candidate's own act. Counted, never
# required: a quality the user's work did not involve is not a gap to fill with a verb.
# "paired" stays out of Teamwork: it pairs code as often as people ("paired screens with APIs")
QUALITIES = {
    "Leadership": r"\b(led|lead|leading|mentor\w*|coach\w*|train(ed|ing)?|onboard\w*|manag(ed|ing)|"
                  r"supervis\w*|direct(ed|ing)|head(ed|ing)|hired|delegat\w*)\b",
    "Initiative": r"\b(launch\w*|start(ed|ing)|found(ed|ing)|introduc\w*|propos\w*|initiat\w*|"
                  # "stood up the vulnerability management program": security + government for starting one
                  # (2026-10-09, a made-up director of cyber defense read 0 initiative lines); never a stand-up meeting
                  r"establish\w*|pioneer\w*|set up|stood up|stand(ing)? up (a|an|the)|creat(ed|ing))\b",
    "Teamwork": r"\b(collaborat\w*|partner\w*|align\w*|coordinat\w*|cross-functional|"
                r"teams?|stakeholders?|with (the )?(designers?|engineers?|product))\b",
}
# lint rules grouped the way a reader meets them; anything not listed is not a content question
WORDING = ("spelling", "compound-modifier", "overused-opening", "same-verb-opening", "filler-word",
           "style-word", "unmeasurable-grade", "hedge", "resume-verb", "empty-clause", "em-dash",
           "markdown", "invisible-unicode", "canonical-casing", "uniform-bullet-length")
EVIDENCE = ("lead-bullet-weak",)
AGE = ("old-graduation-year", "old-certification-year")
PERSONAL = ("street-address", "personal-details", *AGE, "abbreviated-school", "language-level", "expected-date-passed")
# once to every student (a degree in progress), the same words whatever the GPA - never only to a
# low one (a nudge only they get would talk them out of their own choice). NACE Job Outlook 2026,
# 183 employers, surveyed Aug-Sep 2025: 42% screen by GPA (73% in 2019) - employer survey
GPA_NOTE = ("GPA: your call whether it shows. In a 2026 survey of 183 US employers, 42% said they screen by GPA "
            "(73% did in 2019), and many applications ask for it anyway. When it shows, it's exactly your "
            "transcript's figure - never rounded up or converted from another scale.")
# once to every file with a club or group under its role, never triggered by a group's name
# (docs/resume/fair-screening.md, affinity items: their call). Kang 2016: field experiment
GROUPS_NOTE = ("Clubs and groups: how each shows is your call - its full name, a general description you write "
               "(\"Treasurer, 40-member student group\"), or left off. One US study found describing student groups "
               "in general terms, instead of naming a racial or ethnic group, raised callbacks for Black and Asian "
               "applicants - but it renamed the groups, which on a real resume would be false. Leaving one off also "
               "drops real leadership. Job Finder never renames one.")
DATES = ("role-dates-overlap", "bullet-taper")
# once to every file whose contact links name linkedin.com, never graded. Jobscan State of the Job
# Search 2025, 384 recruiters, Feb-Mar 2025: 46.75% check LinkedIn matches the application - vendor
# survey. Points at the facts a check compares, never "make the two match" (docs/resume/page-format.md)
LINKEDIN_NOTE = ("Your resume links your LinkedIn. In a 2025 survey of 384 recruiters, about half said they check "
                 "it matches the application. Check the job titles, employers and dates there match the ones here. "
                 "The top line made for each job is a label and may differ. If one is wrong, fix whichever is wrong.")
# once per report, not per year: the years only help left off together (docs/resume/fair-screening.md "Age cues")
BUNDLE = ("Your degree is {years}+ years old, so we recommend leaving off, together, every year that lets a reader "
          "guess age: the graduation year, certification years from {old}+ years ago{jobs}, and a long count like "
          "\"25 years of experience\" (say \"{old}+ years\" or leave the count out). In the studies, a shorter job "
          "history changed nothing while the graduation year still showed. Small cost: in one survey of 1,000 hiring "
          "managers, 60% said a resume should show the graduation year. Your call - say \"leave off the years that "
          "show age\" in the chat.")


def bullets(master: dict) -> list[tuple[str, str]]:
    """(where, claim) for every line under a job or project."""
    return [(f"{e.get('title', e.get('name'))}" + (f" at {e['company']}" if e.get("company") else ""), b["claim"])
            for e in [*master["roles"], *master.get("projects", [])] for b in e["bullets"]]


def status(share: float, strong: float, good: float) -> str:
    return STRONG if share >= strong else GOOD if share >= good else LOOK


def unlisted_tools(master: dict) -> list[str]:
    """Tools the lines name (their stack notes) that the Skills list leaves out - a search for one
    finds it only in a line. Measured 2026-10-01 on a real resume: 4, all real tools. The reverse,
    skills no line names (27 of 60 there), is never reported: the full list is where search terms
    land (docs/resume/page-format.md #Advice declined, "Cut skills to 6-12"). A maker's name is no
    part of the tool: "Premiere Pro" is listed by "Adobe Premiere Pro" and by "Adobe Creative Cloud
    (Premiere Pro, After Effects)" (2026-10-09: 1 of 6 video tools read as missing that way)."""
    listed = " | ".join(lint.norm(i) for g in master.get("skills") or [] for i in g["items"])
    tools = [s for e in [*master["roles"], *master.get("projects", [])] for b in e["bullets"] for s in b.get("stack", [])]
    return sorted({t for t in tools if not re.search(rf"(?<!\w){re.escape(core(t))}(?!\w)", listed)}, key=str.casefold)


def core(tool: str) -> str:
    """A tool's name w/o its maker in front: "Adobe Premiere Pro" -> "premiere pro"."""
    words = lint.norm(tool).split()
    while len(words) > 1 and words[0] in MAKERS:
        words = words[1:]
    return " ".join(words)


def assess(master: dict, today: date) -> dict:
    lines = bullets(master)
    findings = lint.lint(render.page_model(master), master) + lint.master_findings(master, today)
    counted = [f for f in findings if f.rule in (*WORDING, *EVIDENCE, *PERSONAL, *DATES)]
    named = lint.names(master)
    numbered = [(w, c) for w, c in lines if lint.has_count(c, named)]
    bare = [(w, c) for w, c in lines if not lint.has_count(c, named)]
    shown = {q: [(w, c) for w, c in lines if re.search(p, c, re.I)] for q, p in QUALITIES.items()}
    gaps = schema.employment_gaps(master, today)
    old_jobs = [r for r in master["roles"]
                if r["end"] != schema.PRESENT and today.year - int(r["end"][:4]) >= lint.OLD_GRADUATION_YEARS]
    bundle = lint.age_bundle_due(master, today) and any(f.rule in AGE for f in counted)
    areas = {
        "Numbers and scope": (status(len(numbered) / len(lines), NUMBER_STRONG, NUMBER_GOOD),
                              f"{len(numbered)} of {len(lines)} lines say how many, how much or what changed")
                             if lines else (UNGRADED, NO_LINES),
        "Wording": (STRONG if not [f for f in counted if f.rule in WORDING] else LOOK,
                    f"{sum(f.rule in WORDING for f in counted)} note(s): spelling, repetition, filler"),
        **{q: (STRONG if len(s) >= SHOWN_STRONG else GOOD if s else LOOK, f"{len(s)} line(s) show it")
           for q, s in shown.items()},
        "Personal details and dates": (STRONG if not [f for f in counted if f.rule in (*PERSONAL, *DATES)] and not gaps
                                       else LOOK,
                                       f"{sum(f.rule in (*PERSONAL, *DATES) for f in counted) + len(gaps)} note(s)"),
    }
    return {"date": today.isoformat(), "areas": areas, "bare": bare, "shown": shown, "gaps": gaps,
            "notes": [(f.rule, f.where, f.detail) for f in counted], "bundle": {"old_jobs": len(old_jobs)} if bundle else None,
            "unlisted": unlisted_tools(master),
            "student": any(schema.in_progress(e, today) for e in master.get("education") or []),
            "groups": any(p.get("role") for p in master.get("projects") or []),
            "linkedin": any("linkedin.com" in link.lower() for link in master["contact"].get("links") or []),
            "lines": len(lines)}


def changes(now: dict, before: dict | None) -> list[str]:
    if not before:
        return []
    out = []
    for area, (state, detail) in now["areas"].items():
        was = before.get("areas", {}).get(area)
        if was and (was[0], was[1]) != (state, detail):
            out.append(f"{area}: {was[0]} -> {state} ({detail})" if was[0] != state else f"{area}: {detail} (was: {was[1]})")
    return out


def plain(rule: str, where: str, detail: str) -> str:
    """One note as the user reads it: why it matters, then the text it is about."""
    return f"- {lint.WHY.get(rule, rule)} {detail} ({where})"


def report_md(result: dict, moved: list[str]) -> str:
    out = ["# Resume feedback", "",
           f"Checked {result['date']}. How it reads to an employer + what would strengthen it.",
           f"Why: [What makes a good resume]({GUIDE.replace(' ', '%20')}). "
           "Page layout not scored here - checked automatically on every resume.", ""]
    if moved:
        out += ["## Since last time", "", *(f"- {m}" for m in moved), ""]
    out += ["## At a glance", "", "| Area | How it reads | |", "| --- | --- | --- |"]
    out += [f"| {area} | {state} | {detail} |" for area, (state, detail) in result["areas"].items()]
    look = [area for area, (state, _) in result["areas"].items() if state == LOOK]

    if result["bare"]:
        out += ["", "## Lines without a number", "",
                "A number shows the size of the work. Only add ones you know - "
                "say \"help me add numbers to my resume\", the chat asks line by line.", ""]
        out += [f"- {claim} ({where})" for where, claim in result["bare"]]
    notes = result["notes"]
    wording = [n for n in notes if n[0] in WORDING]
    if wording:
        out += ["", "## Wording notes", "", "Worth a look; none block sending.", ""]
        out += [plain(*n) for n in wording]
    personal = [n for n in notes if n[0] in (*PERSONAL, *DATES, *EVIDENCE)]
    if personal or result["gaps"] or result.get("linkedin"):
        out += ["", "## Details and dates", ""]
        out += [plain(*n) for n in personal]
        today = date.fromisoformat(result["date"])
        for g in result["gaps"]:
            current = schema.gap_is_current(g, today)
            span = f"since your last job ({g['after']} to now)" if current else f"between jobs ({g['after']} to {g['before']})"
            out.append(f"- {g['months']}-month break {span}. {schema.gap_note(g['months'], current)}")
        out += [f"- {LINKEDIN_NOTE}"] if result.get("linkedin") else []
        if result["bundle"]:
            n = result["bundle"]["old_jobs"]
            jobs = f", the {n} job(s) that ended {lint.OLD_GRADUATION_YEARS}+ years ago (kept with no lines, or left off)" if n else ""
            out += ["", BUNDLE.format(years=lint.AGE_BUNDLE_YEARS, old=lint.OLD_GRADUATION_YEARS, jobs=jobs)]
        # the bias line answers breaks, age and personal details - a LinkedIn link alone raises none
        if personal or result["gaps"]:
            out += ["", "If you worry about bias (your name, age or a break), ask at any time, or read "
                        f"[Unfair hiring - what's known, what helps]({BIAS_GUIDE.replace(' ', '%20')})."]
    if result.get("unlisted"):
        out += ["", "## Tools your lines name, not in your Skills list", "",
                "Add any you'd want a search to find there - your call: " + ", ".join(result["unlisted"]) + "."]
    if result.get("student") or result.get("groups"):
        out += ["", "## For students", ""]
        out += [f"- {GPA_NOTE}"] if result.get("student") else []
        out += [f"- {GROUPS_NOTE}"] if result.get("groups") else []
    out += ["", "## What your lines show", ""]
    for quality, found in result["shown"].items():
        out.append(f"**{quality}** - {len(found)} line(s)" + (":" if found else
                   ". Led, started or worked with others on something? Say so in the chat - only what happened."))
        out += [f"- {claim} ({where})" for where, claim in found]
        out.append("")
    steps = []
    if not result.get("lines", 1):
        steps.append("\"Add a class project to my resume\" (or a club, a team, a part-time job) - your own words "
                     "about something you really did; projects and activities fill a student's page.")
    if result["bare"]:
        steps.append("\"Help me add numbers to my resume\" - asks about each line above; skip any you don't know.")
    if wording:
        steps.append("\"Go through the wording notes\" - you decide each; nothing changes without your yes.")
    if any(q in look for q in QUALITIES):
        steps.append("\"Help me show leadership\" - asks what you led, started or taught.")
    if steps:
        out += ["## Next steps", "", *(f"{n}. {s}" for n, s in enumerate(steps, 1))]
    else:
        out += ["## Next steps", "", "Nothing stands out. Pick a job, ask for a resume made for it."]
    return "\n".join(out).rstrip() + "\n"


def run(path: Path, today: date | None = None, state: Path = STATE) -> tuple[Path, dict, list[str]]:
    result = assess(schema.load(path), today or date.today())
    before = json.loads(state.read_text(encoding="utf-8")) if state.exists() else None
    moved = changes(result, before)
    report = path.parent / REPORT_NAME
    report.write_text(report_md(result, moved), encoding="utf-8")
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"date": result["date"], "areas": result["areas"]}, indent=1), encoding="utf-8")
    return report, result, moved


def main() -> None:
    ap = argparse.ArgumentParser(description="plain-words feedback on the user's own resume: evidence, wording, what it shows")
    ap.add_argument("--master", type=Path, help="resume details file (default: the one in settings)")
    args = ap.parse_args()
    path = args.master or cfg.resume_path(cfg.load(), "master")
    if not path.exists():
        sys.exit(f"{path} missing - import the resume PDF first")
    report, result, moved = run(path)
    for area, (state, detail) in result["areas"].items():
        print(f"  {state:13} {area:28} {detail}")
    for m in moved:
        print(f"  moved         {m}")
    print(f"report: {report}")


if __name__ == "__main__":
    main()
