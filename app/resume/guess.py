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
# rank's own level words: a title it sorts above a mid-level user reads senior here, its top words leader
TOP_TITLE = rank.words(rank._TOP)
SENIOR_TITLE = rank.words(rank.LEVEL_MISMATCH["mid"][0].replace(f"|{rank._TOP}", ""))
JUNIOR_TITLE = rank.words(rank.EARLY_CAREER)
# "Manager, director or executive" is setup's leader answer; a manager of one's own work (project,
# product, account, case) is not a people leader, so that title asks
MANAGER_TITLE = rank.words(r"managers?|supervisors?|superintendents?")
OWN_WORK_MANAGER = rank.words(r"(?:project|program|product|account|case|community|social media|content|"
                              r"property|office|marketing|brand|portfolio) managers?")
# a kind of software work needs this many of its stack words when the title names no kind
KIND_MIN_WORDS = 2
LANGUAGE_LEVEL_WORD = rank.words(r"native|fluent|bilingual|professional|proficient|advanced|intermediate|"
                                 r"conversational|basic|elementary|beginner")


def latest_title(master: dict) -> tuple[str, str]:
    role = (master.get("roles") or [{}])[0]
    return role.get("title") or "", role.get("company") or ""


def title_level(title: str) -> tuple[str | None, str]:
    """Level the title alone names, with rank's own exceptions: support titles beside a leader's
    ("Executive Assistant to the VP"), a bank's VP rank on an engineer's title, a shop's shift lead."""
    read = rank.ENTRY_TITLE_KEEP.sub(" ", rank.BANK_RANK_BELOW.sub(" ", title))
    if rank.BANK_RANK_WORK.search(read):
        read = rank.BANK_RANK.sub(" ", read)
    if m := JUNIOR_TITLE.search(read):
        return "entry", f"latest title says {m[0]}"
    if rank.below_leader(read) and not SENIOR_TITLE.search(read):
        return None, ""
    if (m := TOP_TITLE.search(read)) and not rank.words(r"assistant|associate").search(read):
        return "leader", f"latest title says {m[0]}"
    if (m := MANAGER_TITLE.search(read)) and not OWN_WORK_MANAGER.search(read):
        return "leader", f"latest title says {m[0]}"
    if m := SENIOR_TITLE.search(read):
        return "senior", f"latest title says {m[0]}"
    return None, ""


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def level(master: dict, today: date) -> tuple[str | None, str]:
    title, _ = latest_title(master)
    named, why = title_level(title)
    years = knockout.dated_years(master, today)
    if named:
        return named, why
    if any(s.get("expected") for s in master.get("education") or []) and (years is None or years < ENTRY_BELOW_YEARS):
        return "entry", "degree in progress"
    if years is None:
        return None, "no dated jobs - ask"
    worked = f"{plural(years, 'year')} of dated work, all jobs counted"
    if years < ENTRY_BELOW_YEARS:
        return "entry", worked
    return ("senior" if years >= SENIOR_FROM_YEARS else "mid"), worked


def resume_text(master: dict) -> str:
    lines = [str(i) for g in master.get("skills") or [] if isinstance(g, dict) for i in g.get("items") or []]
    for entry in (master.get("roles") or []) + (master.get("projects") or []):
        for b in entry.get("bullets") or []:
            lines.append(b.get("claim", "") if isinstance(b, dict) else str(b))
    return "\n".join(lines)


def software_kinds(master: dict) -> list[tuple[str, list[str]]]:
    """Kinds of software work the resume shows, each with the words that show it; [] off software.
    A kind the title names counts at once; one from the stack needs KIND_MIN_WORDS distinct words."""
    title, _ = latest_title(master)
    if not software.SOFTWARE_TITLE.search(title):
        return []
    found = {k: [title] for k in software.named(title)}
    text = resume_text(master)
    for kind, rx in software.LANGUAGE.items():
        hits = sorted({m[0].casefold(): m[0] for m in rx.finditer(text)}.values(), key=str.casefold)
        if kind in found:
            found[kind].extend(hits)
        elif len(hits) >= KIND_MIN_WORDS:
            found[kind] = hits
    return list(found.items())


def languages(master: dict) -> tuple[list[str], list[str], list[str]]:
    """(lines with a level in brackets, lines naming a level another way, lines with no level)."""
    leveled, reworded, bare = [], [], []
    for line in (x for x in master.get("languages") or [] if isinstance(x, str)):
        if LANGUAGE_LINE.fullmatch(line.strip()) and not SEVERAL_LANGUAGES.search(line.split("(")[0]):
            leveled.append(line)
        elif LANGUAGE_LEVEL_WORD.search(line):
            reworded.append(line)
        else:
            bare.append(line)
    return leveled, reworded, bare


def clearance(master: dict) -> str | None:
    """First line naming a security clearance (knockout's own pattern: never customs or medical)."""
    lines = [ln for s in master.get("other") or [] if isinstance(s, dict) for ln in s.get("lines") or []]
    lines += [c.get("name", "") if isinstance(c, dict) else str(c) for c in master.get("certifications") or []]
    lines += [master.get("summary") or ""] + resume_text(master).splitlines()
    return next((ln for ln in lines if knockout.SECURITY_CLEARANCE.search(ln)), None)


def report(master: dict, today: date) -> list[str]:
    title, company = latest_title(master)
    lvl, why = level(master, today)
    leveled, reworded, bare = languages(master)
    kinds = software_kinds(master)
    student = any(s.get("expected") for s in master.get("education") or [])
    job = (f"{title} (latest job, {company})" if company else title) if title else "- (no job title: ask)"
    langs = ", ".join(leveled) or ("none listed" if not reworded + bare else "-")
    if reworded:
        langs += f"; level given another way, write it as 'Spanish (Fluent)': {', '.join(reworded)}"
    if bare:
        langs += f"; level not given: {', '.join(bare)} - ask the level"
    out = ["read from the resume - search answers, each a guess for the user to confirm:",
           f"  job        {job}",
           f"  level      {lvl or '-'} ({why})",
           f"  town       {(master.get('contact') or {}).get('location') or '- (none on the resume: ask)'}",
           f"  student    {'yes - degree in progress' if student else 'no'}",
           f"  languages  {langs}"]
    if kinds:
        out.append("  software   " + "; ".join(f"{software.label(k)} ({', '.join(w)})" for k, w in kinds))
    if line := clearance(master):
        out.append(f"  clearance  {line}")
    return out
