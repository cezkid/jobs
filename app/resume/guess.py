"""Search answers a resume gives, each with its reason: setup confirms them in its one question
instead of asking each (`job-setup` #0). A guess, never a fact on the page: nothing here is written."""
from datetime import date

import rank
import software
from resume import knockout
from resume.lint import LANGUAGE_LINE, SEVERAL_LANGUAGES

# dated work years -> career level when the title names none (the user confirms the guess)
ENTRY_BELOW_YEARS = 2
SENIOR_FROM_YEARS = 8
# rank's own level words: a title it sorts above a mid-level user reads senior here
TOP_TITLE = rank.words(rank._TOP)
SENIOR_TITLE = rank.words(rank.LEVEL_MISMATCH["mid"][0])
CLEARANCE = rank.words(r"clearance|ts/sci|top secret")


def latest_title(master: dict) -> tuple[str, str]:
    role = (master.get("roles") or [{}])[0]
    return role.get("title") or "", role.get("company") or ""


def level(master: dict, today: date) -> tuple[str | None, str]:
    if any(s.get("expected") for s in master.get("education") or []):
        return "entry", "degree in progress"
    title, _ = latest_title(master)
    title_read = rank.ENTRY_TITLE_KEEP.sub(" ", title)
    if m := TOP_TITLE.search(title_read):
        return "leader", f"latest title says {m[0]}"
    if m := SENIOR_TITLE.search(title_read):
        return "senior", f"latest title says {m[0]}"
    years = knockout.dated_years(master, today)
    if years is None:
        return None, "no dated jobs - ask"
    if years < ENTRY_BELOW_YEARS:
        return "entry", f"{years} years of dated work"
    return ("senior" if years >= SENIOR_FROM_YEARS else "mid"), f"{years} years of dated work"


def resume_text(master: dict) -> str:
    lines = [i for g in master.get("skills") or [] for i in g.get("items") or []]
    for entry in (master.get("roles") or []) + (master.get("projects") or []):
        for b in entry.get("bullets") or []:
            lines.append(b.get("claim", "") if isinstance(b, dict) else str(b))
    return "\n".join(lines)


def software_kinds(master: dict) -> list[tuple[str, list[str]]]:
    """Kinds of software work the resume shows, each with the words that show it; [] off software."""
    title, _ = latest_title(master)
    if not software.SOFTWARE_TITLE.search(title):
        return []
    found = {k: [title] for k in software.named(title)}
    text = resume_text(master)
    for kind, rx in software.LANGUAGE.items():
        hits = sorted({m[0] for m in rx.finditer(text)}, key=str.casefold)
        if hits:
            found.setdefault(kind, []).extend(hits)
    return list(found.items())


def languages(master: dict) -> tuple[list[str], list[str]]:
    """(lines with a level, lines without one)."""
    lines = master.get("languages") or []
    leveled = [x for x in lines if LANGUAGE_LINE.fullmatch(x.strip()) and not SEVERAL_LANGUAGES.search(x.split("(")[0])]
    return leveled, [x for x in lines if x not in leveled]


def clearance(master: dict) -> str | None:
    lines = [ln for s in master.get("other") or [] for ln in s.get("lines") or []]
    lines += [c.get("name", "") for c in master.get("certifications") or []]
    return next((ln for ln in lines if CLEARANCE.search(ln)), None)


def report(master: dict, today: date) -> list[str]:
    title, company = latest_title(master)
    lvl, why = level(master, today)
    leveled, unleveled = languages(master)
    kinds = software_kinds(master)
    student = any(s.get("expected") for s in master.get("education") or [])
    out = ["read from the resume - setup confirms these in its one question, never asks them one by one:",
           f"  job        {title or '- (no job title: ask)'}" + (f" (latest job, {company})" if company else ""),
           f"  level      {lvl or '-'} ({why})",
           f"  town       {(master.get('contact') or {}).get('location') or '- (none on the resume: ask)'}",
           f"  student    {'yes - degree in progress' if student else 'no'}",
           f"  languages  {', '.join(leveled) or 'none listed'}"
           + (f"; level not given: {', '.join(unleveled)} - ask the level" if unleveled else "")]
    if kinds:
        out.append("  software   " + "; ".join(f"{software.label(k)} ({', '.join(w)})" for k, w in kinds))
    if line := clearance(master):
        out.append(f"  clearance  {line}")
    return out
