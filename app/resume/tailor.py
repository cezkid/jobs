import argparse
import functools
import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx
import pymupdf

import about
import cfg
import store
from apply import readahead
from resume import handoff, jd, knockout, lint, measure, render, report, schema, typeface
from text import strip_hidden

STRING, NULLABLE, STRINGS, obj, array = handoff.STRING, handoff.NULLABLE, handoff.STRINGS, handoff.obj, handoff.array
# plan #Visual spec: bullets/role 6 max, 1-2 lines. A bullet is judged on its RENDERED width
# (resume/measure.py, real font advances), never on a character count: one glyph runs 3.1x the
# width of another, so counting characters mis-sizes a line by a quarter
MAX_BULLETS_PER_ENTRY = 6
MAX_BULLET_LINES = 2
# one-line bullets among the two-line ones keep lint's uniform-bullet-length CV off the floor
ONE_LINE_SHARE = 5
SKILLS_TITLE = "Skills"
CERTS_TITLE = "Certifications"
# Indeed/Monster/Coursera: 10-15 years is the convention (docs/resume/bullets.md Tier 3). A role that
# ended this long ago may leave the page, but only from the end: a hole mid-career is a gap
OLD_ROLE_YEARS = 15
# a mirrored or headline title may not claim a level the candidate's own title does not hold.
# Words that ARE a level in most fields; ones that are an entry title somewhere (Account Executive,
# Loan Officer, Product Owner, HR Business Partner) stay out - a gate that blocks honest titles gets overruled
SENIORITY = ("senior", "lead", "leader", "principal", "staff", "manager", "director", "head", "chief", "supervisor",
             "supervising", "charge", "superintendent", "foreman", "architect", "vp", "vice", "president", "founder",
             "ceo", "cto", "cfo", "coo", "cio", "ciso")
# "Senior" in the top line from years in the work, never held as a title (owner 2026-10-12): the
# posting's own years ask when it states one, never under SENIOR_YEARS_FLOOR; else SENIOR_YEARS.
# Live 2026-10-12, US "Senior" titles, 30 days: 5 years the commonest ask in every field measured
# (software 25/61, finance 21/79, sales 22/79, marketing 21/84, healthcare 15/40); 8 covers 57/61
# software asks. Top line only: work-history titles stay as held. Lead, Staff, Manager ... never by years
SENIOR = "senior"
SENIOR_YEARS = 8
SENIOR_YEARS_FLOOR = 5
# one kind of work under several names, for those years only (2026-10-13: years as Lead Developer
# and Web Developer counted for nothing toward "Senior Frontend Engineer")
SAME_WORK = {"developer": "engineer", "programmer": "engineer"}
# a grade numeral ends a title ("Engineer III"); anywhere else it is a word ("IV Infusion Nurse" = intravenous)
GRADES = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}
# words two titles share by accident, not by naming the same work
TITLE_FILLER = {"and", "the", "for", "with"}
# a posting title ending in one of these names a program, not a job anyone holds: "Acme Fellows
# Program" printed as a top line read as their role (user report 2026-10-15) - null keeps their own
NOT_A_ROLE = {"program", "programme", "programs", "fellowship", "internship", "apprenticeship", "residency",
              "cohort", "bootcamp", "scholarship", "initiative", "opportunity", "opportunities"}
# posting words a tailored title may not shorten; wider than schema.ABBREVIATED_TITLE, which also
# judges the user's own file (their "Sales Mgr" is theirs to keep)
ABBREVIATED = re.compile(r"\b(Sr|Jr|Snr|Jnr|Mgr)\b\.?", re.I)
# coverage evidence beyond on-page bullets: facts that always render, and copied skills items
EVIDENCE_REF = re.compile(r"^(certifications|education)\[(\d+)\]$")
# a link on the contact line (a reel, a portfolio) answers an ask to see their work; a line of an
# `other` section (a film credit, an award) always prints as written
LINK_REF = re.compile(r"^links\[(\d+)\]$")
OTHER_REF = re.compile(r"^other\[(\d+)\]\.lines\[(\d+)\]$")
SKILL_REF = "skills:"
# prose the character guides are read off: a writer thinks in characters, so the prompt has to
# quote some, but how many fit is a property of the font. Wrapping this in the configured font
# is what turns one into the other - no number here survives a font change unmeasured.
GUIDE_PROSE = (
    "Built retrieval-augmented search over support documentation with an evaluation harness "
    "scoring answer grounding, cutting first-tier ticket volume across the support platform "
    "and shipping the change to every customer region in the same quarter without regression"
)

TAILORED_SCHEMA = obj(
    summary=NULLABLE,
    headline_title=NULLABLE,
    entries=array(obj(id=STRING, title_mirror=NULLABLE, bullets=array(obj(text=STRING, sources=STRINGS)))),
    skills=array(obj(group=STRING, items=STRINGS)),
    inferences=array(obj(claim=STRING, sources=STRINGS)),
    coverage=array(obj(requirement={"type": "integer"}, evidence=STRINGS, note=STRING)),
    reasons=array(obj(id=STRING, reason=STRING)),
)
# optional: an answer without reasons still checks; the report just has less to show the user.
# headline_title too: left out = null, so the page keeps their headline; the check still names an allowed title
TAILORED_SCHEMA["required"].remove("reasons")
TAILORED_SCHEMA["required"].remove("headline_title")
# headline = "Title | main skills" (docs/resume/page-format.md #The headline): the part before the bar
# is the one a tailored copy may swap for the posting's title
HEADLINE_BAR = "|"


# low edge of the two-line window the writer is handed. Not render.TARGET_LINE_FILL: a second
# line is capped by what two lines hold, so aiming the window that high leaves nothing to aim
# in. Window width measured in Caladea 2026-09-22, in characters of guide prose: 49 at the 40%
# floor, 28 at 60%, 14 at 75%, 4 at 85%, empty at 90%. 60% is the fullest edge that still
# leaves the writer about four words of choice, and it retires the 145-char bullet the old edge
# advertised as "fills two" while its second row came out 48% empty.
TWO_LINE_FILL = 0.60


def char_guides(font: str) -> tuple[int, tuple[int, int]]:
    """Characters that land a bullet on the right side of the fill bands, in THIS font.

    Found by wrapping real prose, not assumed: where one line stops fitting, where a second
    first clears the fill floor, and where a third would start. Each edge is pulled one word
    inside the true boundary, because the writer edits in words - a bullet written exactly to
    the boundary crosses it the moment a word changes, and bullet_shape sends it back.

    In Caladea at 11pt that is 91 characters or fewer for one line, 145-194 to fill two; the gap
    between is what makes a stub. Another family moves all three, which is why they are read
    off the font here instead of being written down.
    """
    avail = measure.bullet(font)
    # one average word of this prose, the space before it included: the unit an edit moves by
    slack = measure.width(font, GUIDE_PROSE) / len(GUIDE_PROSE.split())
    sized = {n: (measure.fit(font, GUIDE_PROSE[:n], avail), measure.width(font, GUIDE_PROSE[:n]))
             for n in range(1, len(GUIDE_PROSE) + 1)}
    one = [n for n, ((lines, _), w) in sized.items() if lines == 1 and w <= avail - slack]
    two = [n for n, ((lines, _), _w) in sized.items() if lines == MAX_BULLET_LINES]
    filled = [n for n in two if sized[n][0][1] * avail >= TWO_LINE_FILL * avail + slack]
    high = [n for n in two if sized[n][1] <= MAX_BULLET_LINES * avail - slack]
    return max(one), (min(filled), max(high))


MIRROR_ALWAYS = ("The user's settings pre-approve mirrors: add one on every role whose work "
                 "genuinely matches the posting's title; null only where it does not.")


TOP_LINE_ON = ("Always set it: the top line names the job they apply for. Null only when the master headline is the "
               "candidate's own sentence (below), when no words of the posting's title are a fair, allowed name for "
               "their current work, or when they repeat the headline's own title - the check names an allowed title "
               "when null is wrong.")
TOP_LINE_OFF = "The user's settings keep their own top line: null."


@functools.cache
def system(font: str, mirror_always: bool = False, top_line: bool = True) -> str:
    one_line_chars, two_line_chars = char_guides(font)
    return f"""You tailor one candidate's resume to one job posting. Input JSON: `master` (candidate facts, stable ids), `job` (posting + indexed requirements), `budget`. You emit selection + rewrite JSON; code lays out the page and checks every rule below.

Entries
- `entries` lists every master role id, plus any project ids worth page space. Keep every role: dates must stay contiguous.
- A project with `role` is a club, team or student group the candidate held that role in. Its `name` prints exactly as written - never renamed, shortened or generalised. Leave one out only when it proves nothing this job asks, like any project; never because of what kind of group it is (cultural, religious, identity, political). One exception: roles at the END of the master list (the oldest) that ended {OLD_ROLE_YEARS}+ years ago may be dropped when they prove nothing this posting requires. Never drop a role while an older one stays on the page.
- `career_break` and `other` in master go on the page exactly as written: never list, reword or drop them.
- Each bullet's `sources` = ids of master bullets from the SAME entry that it restates. Never move a claim into another role or project. Order bullets by relevance to this job: strongest first, since the opening bullet is the one always read. A bullet carrying a number outranks one without it; the weakest ends the entry.
- Every requirement with priority `required` that a master claim proves gets that claim on the page, and it leads its entry.
- Bullets per entry, by relevance to this posting, recency breaking ties: 3-5 for a recent role ({MAX_BULLETS_PER_ENTRY} max), 2-3 for older. An old role that proves a required item keeps the bullets proving it; 0 bullets for the oldest only when it proves nothing required.
- Every bullet either fits ONE line or FILLS two. Land between and it wraps to a stub carrying a few words, wasting a whole row. The check measures rendered width in the real font, so character counts are a guide only: about {one_line_chars} characters or fewer fits one line, {two_line_chars[0]}-{two_line_chars[1]} fills two. Write to the nearer edge, never into the gap. Never cut a number or a name to make a line fit; shorten the other words.
- Mix the two: at least one bullet in {ONE_LINE_SHARE} fits a single line, so the page never reads templated.
- `title_mirror`: null, or whole words of the posting's title copied exactly, on a role whose work genuinely matches it. Rendered as "Master Title (mirror)". Never abbreviate. Never a level the candidate's own title lacks ({", ".join(SENIORITY)}): a Staff Nurse is never mirrored as Nurse Manager. {MIRROR_ALWAYS if mirror_always else 'The user confirms every mirror.'}

Wording
- Start from the candidate's own claim text. Keep their words where they already fit; change only what this job makes relevant: what leads, emphasis, the posting's term for the same thing.
- Every bullet names a product, stack item, number or proper noun.
- Numbers only as written in master claims or metrics. Never invent or round one. A word that qualifies a number (about, over, nearly, up to, ~, +) is part of it: keep it.
- AI/LLM wording only inside entries whose `ai_era` is true (absent = false).
- Where the posting names a technology differently from master, spell both forms once, full name then short form: "Electronic Health Record (EHR)", and list the new form in `inferences`.
- A specialist term stays spelled exactly as the field writes it - screeners match the string, so never swap it for a plain paraphrase. Carry its meaning in the same sentence instead ("WCAG 2.1 AA accessibility", "CI/CD build and release time"), so a non-specialist reader loses nothing. Gloss a term once per page, not in every bullet; `skills` items stay bare.
- Plain text: no markdown, no em dashes, no non-breaking or zero-width spaces.
- Never add: {", ".join((*lint.STYLE_WORD_LIST, *lint.RESUME_VERB_LIST, *lint.GRADE_LIST))}. A grade the reader cannot check says nothing; write the fact that earned it. A word already in the candidate's facts or the posting's own terms is fine: "Advanced Cardiac Life Support (ACLS)", "Consumer Insights", "leveraged finance".
- Keep "assisted with" or "helped" where the source claim uses it for the candidate's actual part. Never upgrade the candidate's part in the work: assisted -> performed, coordinated -> led, member -> lead, Assistant Editor -> editor. A film or TV credit names the role as held, and credits are public (IMDb, end titles).
- A client the master calls confidential or under NDA, or a project it calls unreleased, stays described the way master describes it: never a name or title for it.
- HR work: never an employee's name, health condition, accommodation, complaint, investigation finding, discipline or settlement amount; scope and outcome only ("Ran 140 workplace investigations a year with counsel").
- Never revenue, P&L, stock or equity plans, M&A, donors or grants the source does not state, whatever the posting asks; a nonprofit's "programs" or "development" (fundraising) is said as what it was.
- Security work: never anything classified (a program, system, codeword, location or capability), a penetration-test or red-team client's name or finding, a breach or incident detail, or an unpatched vulnerability; scope and outcome only ("Led 30 external penetration tests a year for financial clients"). A security clearance, certification or polygraph is said exactly as the source states it - never a higher level, never "active" for one the source calls inactive, never "CISSP" for "Associate of ISC2".
- Bullet punctuation follows master: if its claims end in a period every bullet does, if none do none do.
- Every clause adds something the reader did not have. Cut a clause that is true of any instance of the thing named ("a component library, so screens reuse existing pieces"), restates the bullet's own opening, or would be true of anyone in the role.
- No "not only X but also Y", no filler lists of three, no two consecutive bullets opening with the same word.
- No one opening word on more than {lint.MAX_SAME_OPENING - 1} bullets across the page. Vary it only with a verb the source fact supports: "Built" may become "Shipped" when the thing shipped, never "Led" when the candidate did not lead.
- US English spelling (theater, center, organize). A two-word modifier before its noun takes a hyphen: full-stack engineer, live-streaming channels, end-to-end tests; after it, none: shipped features end to end.
- No "successfully", "actively", or first person (I, my, we, our).

Summary
- `summary`: at most {render.MAX_BLOCK_WORDS} words and {render.MAX_SUMMARY_LINES} lines, fragments over sentences, leads with the candidate's real current title and this job's core stack; null to omit. A candidate still studying (an education entry with `expected` true, or an `end` after today) leads with the degree they are earning and when ("Statistics student, expected May 2027"), unless their current job is the work this posting is for - never a title they don't hold. It may name a licence or certification the posting requires and the candidate holds. Build it only from facts in master. It sits in a narrower column than the bullets, and its last line follows the bullet rule: well filled, never a stub.
- A `headline` in master prints above the summary; the summary need not repeat it.
- `headline_title`: {TOP_LINE_ON if top_line else TOP_LINE_OFF} Whole words of the posting's title copied exactly (same capitals); pick the plain part ("Data Analyst" of "Data Analyst Rockstar - Remote"). It replaces the title part of the headline, the words before "{HEADLINE_BAR}": "Software Engineer {HEADLINE_BAR} Python, SQL" becomes "Backend Engineer {HEADLINE_BAR} Python, SQL"; the words after the bar print as written. No headline in master: the title alone becomes one. A master headline without "{HEADLINE_BAR}", or whose part before it is no job title (skills first), is the candidate's own sentence: null. A posting title naming a program rather than a job ("Fellows Program", "Summer Internship") or the employer itself ("Acme Fellow"): null. Never abbreviate, never a level their current title or the headline's own title lacks ({", ".join(SENIORITY)}) - one exception: "Senior" when their years in this kind of work (roles sharing a word with the title; Developer and Programmer count as Engineer) reach the posting's own years ask (at least {SENIOR_YEARS_FLOOR}), or {SENIOR_YEARS} when it states none; without them, leave the level word out ("Software Engineer" of "Senior Software Engineer"). The headline stays one row: drop words such as a location or team rather than wrap. Its words count as generated words, in place of the title words they replace.
- When the posting's requirements name a certification the candidate holds, code moves Certifications up to sit under the summary.

Skills
- `skills`: master skill groups reordered and filtered for this job, most relevant first. Items copied from master exactly, never added; a group label may be renamed.
- Each group's rendered "Label: items" line follows the bullet rule: one line, or a second line {render.TARGET_LINE_FILL:.0%} full. Trim items or merge groups to get there; never add a low-value item to fill a line.

Honesty
- Implied-but-unwritten claims are allowed only when master bullets support them. Each one gets an `inferences` entry: `claim` = the exact added wording, `sources` = supporting master bullet ids. Any company, tool, number or credential absent from master must appear in an inference.
- Never change employer, title, dates, degrees or certifications. A degree still in progress (`expected` true, or an `end` after today) is never written as held: "B.S. in Statistics, expected May 2027", never "B.S. in Statistics" alone or "graduated".
- Accuracy outranks relevance: never add a term, number or grade to match a requirement or fill a line. A requirement with no master claim behind it is a coverage gap, not a word to insert.

Coverage
- `coverage`: exactly one entry per job requirement index. `evidence` = what on the page alone proves it: ids of master bullets you placed on the page, `certifications[i]` or `education[i]` (index into master), `other[i].lines[j]` for a line of an `other` section (a film credit, an award), `links[i]` (index into master `contact.links`) for a portfolio or reel the posting asks to see, or `skills:<item>` for a skills item you kept. Empty = gap. `note` = short phrase: how it is proven, or what is missing.
- A line related to a requirement but not proving it (another tool for the same job, the same work at a smaller scale) is no evidence: leave it out of `evidence`, and start `note` with "related, not the same: " then that line as the candidate wrote it. It stays a gap the candidate is asked about - never reworded to look the same.

Reasons
- `reasons`: one per master bullet, role and skills item left off the page: `id` = bullet id, role id, or the skills item as written; `reason` = a few plain words the candidate would accept ("older, and this job does not ask for it"). The candidate reads these and may overrule any.

Budget
- One page for under about 5 years of experience, or whenever the facts that matter fit; two pages only with enough real substance to fill most of the second.
- Page word count must land inside one of budget.page_words windows (measured from this candidate's page density: one page mostly full, or most of a second). Fixed parts (contact, headings, dates, education) take budget.fixed_words, so summary + bullets + skills must land inside the matching budget.generated_words window.
- If even every fact falls short of the lowest window, write what is true: the check reports it and never asks for padding."""


def entries_by_id(master: dict) -> dict:
    return {e["id"]: e for e in [*master["roles"], *master.get("projects", [])]}


def page_model(master: dict, tailored: dict, job: dict | None = None) -> dict:
    """Master page model w/ tailored summary, entry selection, bullets, skills; everything else verbatim.

    With the job: Certifications moves up under the summary when the posting requires one held.
    """
    base = render.page_model(master)
    chosen = {t["id"]: t for t in tailored["entries"]}
    sections = []
    for section in base["sections"]:
        if "entries" in section:
            # no id = never selected: a career break (the user's own account of the time) or a school,
            # both on the page as written
            entries = [
                e if "id" not in e else
                {**e, "heading": mirrored(e["heading"], chosen[e["id"]]["title_mirror"]),
                 "bullets": [b["text"] for b in chosen[e["id"]]["bullets"]]}
                for e in section["entries"] if "id" not in e or e["id"] in chosen
            ]
            if entries:
                sections.append({**section, "entries": entries})
        elif section["title"] == SKILLS_TITLE:
            lines = [{"label": g["group"], "text": ", ".join(g["items"])} for g in tailored["skills"] if g["items"]]
            if lines:
                sections.append({**section, "lines": lines})
        else:
            sections.append(section)
    if job and certification_required(master, job):
        sections.sort(key=lambda section: section["title"] != CERTS_TITLE)
    return {**base, "headline": headline(master, tailored.get("headline_title")),
            "summary": tailored["summary"] or None, "sections": sections}


def certification_required(master: dict, job: dict) -> bool:
    """A held certification named in the requirements, by full name or its bracketed short form."""
    asked = " ".join(r["text"] for r in job["requirements"])
    for cert in master.get("certifications") or []:
        short = re.findall(r"\(([^)]+)\)", cert["name"])
        full = re.sub(r"\s*\([^)]*\)", "", cert["name"]).strip()
        if any(re.search(rf"(?<!\w){re.escape(form)}(?!\w)", asked, re.I) for form in [full, *short] if form):
            return True
    return False


def mirrored(title: str, mirror: str | None) -> str:
    return f"{title} ({mirror})" if mirror else title


def headline_parts(master: dict) -> tuple[str, str] | None:
    """(title, rest) of a "Title | skills" headline; None when there is no title part to swap: no bar,
    or the part before it shares no word with any of their job titles ("Python, SQL | Engineer")."""
    line = master.get("headline")
    if not line or HEADLINE_BAR not in line:
        return None
    title, rest = (part.strip() for part in line.split(HEADLINE_BAR, 1))
    held = {w for r in master.get("roles") or [] for w in title_words(r["title"])}
    return (title, rest) if held & title_words(title) else None


def title_words(title: str) -> set[str]:
    return {w for w in re.findall(r"\w+", title.casefold()) if len(w) > 2 and w not in TITLE_FILLER}


def headline(master: dict, title: str | None) -> str | None:
    """The headline this copy prints: the posting's title in place of the user's, the rest as written."""
    own = master.get("headline")
    if not title:
        return own
    if not own:
        return title
    parts = headline_parts(master)
    # no title part to swap: check_headline_title fails it; the page keeps their words
    if not parts:
        return own
    return f"{title} {HEADLINE_BAR} {parts[1]}" if parts[1] else title


def current_titles(master: dict) -> list[str]:
    """Titles the candidate holds now: every role still running, else the newest one (out of work)."""
    roles = master.get("roles") or []
    return [r["title"] for r in roles if r["end"] == schema.PRESENT] or [r["title"] for r in roles[:1]]


def headline_rows(font: str, text: str) -> int:
    """Rows the headline takes at full column width, in the weight the template sets it in (600:
    the nearest face at or above it, as Typst picks), tracking included."""
    faces = typeface.faces(font)
    weight = min((w for w in faces if w >= 600), default=max(faces))
    face = pymupdf.Font(fontfile=str(faces[weight]))
    lines, current = 1, ""
    for word in text.split():
        trial = f"{current} {word}" if current else word
        if current and face.text_length(trial, fontsize=measure.SIZE) + render.TRACKING_EM * measure.SIZE * len(trial) > measure.COLUMN:
            lines, current = lines + 1, word
        else:
            current = trial
    return lines


def check_headline_title(master: dict, job: dict, title: str | None, font: str = typeface.DEFAULT,
                         today: date | None = None, top_line: bool = True) -> list[str]:
    """Posting's title in the headline: its exact words, never a level the candidate's current title lacks
    ("Senior" aside, from years: senior_by_years). Set on every job an allowed one exists (top_line);
    the user's settings may keep their own top line."""
    where, own = "headline_title", master.get("headline")
    if title and not top_line:
        return [f"{where}: settings keep the user's own top line - leave it null"]
    if not title:
        fit = top_line and suggested_headline_title(master, job, font, today)
        return [f"{where}: null - the top line names the job applied for: use {fit!r}, or other whole words "
                "of the posting's title that fit"] if fit else []
    return headline_title_problems(master, job, title, font, today)


def headline_title_problems(master: dict, job: dict, title: str, font: str = typeface.DEFAULT,
                            today: date | None = None) -> list[str]:
    where, own = "headline_title", master.get("headline")
    parts = headline_parts(master)
    if own and not parts:
        return [f"{where}: headline {own!r} has no job title before {HEADLINE_BAR!r} to swap - leave it null"]
    squeeze = lambda text: " ".join(text.split())  # noqa: E731
    # capitals as the posting writes them, so the top line reads as its title; an all-caps posting
    # title leaves the casing to the writer
    flags = re.I if job["title"].isupper() else 0
    if (HEADLINE_BAR in title or not re.search(r"\w", title)
            or not re.search(rf"(?<!\w){re.escape(squeeze(title))}(?!\w)", squeeze(job["title"]), flags)):
        return [f"{where}: {title!r} not whole words of job title {job['title']!r}, capitals as written"]
    words = re.findall(r"\w+", title.casefold())
    if words[-1] in NOT_A_ROLE:
        return [f"{where}: {title!r} names a program, not a job title - leave it null"]
    company = (job.get("company") or "").casefold().strip()
    if company and re.search(rf"(?<!\w){re.escape(company)}(?!\w)", title.casefold()):
        return [f"{where}: {title!r} names the employer - reads as a job held there; leave it null"]
    if parts and lint.norm(title) == lint.norm(parts[0]):
        return [f"{where}: {title!r} repeats the headline's own title - leave it null"]
    out = []
    current = current_titles(master)
    claimed = claims(title, [*current, *([parts[0]] if parts else [])])
    if SENIOR in claimed and senior_by_years(master, job, title, today or date.today()):
        claimed.remove(SENIOR)
    if claimed:
        out.append(f"{where}: {title!r} claims {', '.join(claimed)} - not in the candidate's current title "
                   f"{' / '.join(map(repr, current)) or '(none)'}")
    if ABBREVIATED.search(title):
        out.append(f"{where}: {title!r} abbreviated")
    line = headline(master, title)
    if (rows := headline_rows(font, line)) > (headline_rows(font, own) if own else 1):
        out.append(f"{where}: headline {line!r} wraps to {rows} rows - use fewer of the posting title's words")
    return out


def related_years(master: dict, title: str, today: date) -> int:
    """Whole years in roles naming the same work as `title` (a shared title word past its level words),
    overlaps once: 12 years as Software Engineer back "Senior Software Engineer", 12 as a cook do not;
    Web Developer and Software Engineer are the same work (SAME_WORK)."""
    def work(t: str) -> set[str]:
        return {SAME_WORK.get(w, w) for w in title_words(t)}
    words = work(title) - set(SENIORITY)
    roles = [r for r in master.get("roles") or [] if words & work(r["title"])]
    return render.months_worked(roles, today) // 12


def years_needed(job: dict) -> int:
    asks = [n for r in job.get("requirements") or [] if (n := knockout.years_asked(r["text"]))]
    return max(max(asks), SENIOR_YEARS_FLOOR) if asks else SENIOR_YEARS


def top_line_confirm(master: dict, title: str | None) -> bool:
    """Top line asked about only when it names "Senior" from years: a level, not just the posting's label."""
    if not title:
        return False
    parts = headline_parts(master)
    return SENIOR in claims(title, [*current_titles(master), *([parts[0]] if parts else [])])


def senior_by_years(master: dict, job: dict, title: str, today: date) -> bool:
    """"Senior" in the top line w/o the title ever held: their years in the work meet the posting's own ask."""
    return SENIOR in levels(title) and related_years(master, title, today) >= years_needed(job)


def suggested_headline_title(master: dict, job: dict, font: str = typeface.DEFAULT,
                             today: date | None = None) -> str | None:
    """An allowed top-line title from the posting's, or None: its words before a dash, bracket, comma or
    bar ("Senior Vue Engineer" of "Senior Vue Engineer, Search"), a leading level word the candidate
    can't claim dropped. None = null is right (their own sentence, a repeat, nothing allowed)."""
    title = re.split(r"\s[-\u2013\u2014|/]\s|[(,:]", job["title"], maxsplit=1)[0].strip()
    while title:
        if not headline_title_problems(master, job, title, font, today):
            return title
        first, _, rest = title.partition(" ")
        if first.casefold() not in SENIORITY:
            return None
        title = rest.strip()
    return None


def skeleton(master: dict) -> dict:
    return {"summary": None, "entries": [{"id": r["id"], "title_mirror": None, "bullets": []} for r in master["roles"]],
            "skills": []}


def page_words(model: dict) -> int:
    return sum(len(render.tokens(s)) for s in render.page_strings(model))


def build_request(master: dict, job: dict, font: str = typeface.DEFAULT, mirror_always: bool = False,
                  top_line: bool = True) -> dict:
    """Everything AI tailors from; pure function of master + JD + font => byte-identical per slug.

    Master goes without its contact block: rewriting lines never needs the name, email or phone,
    names shift model judgments (Rozado, PeerJ CS 2026), and less personal data in the chat is better
    privacy. Render and gates read master off disk, so the page keeps it. Resume import is the one
    task that sends the name: it reads the PDF's own text verbatim.
    """
    fixed = page_words(page_model(master, skeleton(master)))
    untailored = render.page_model(master)
    with pymupdf.open(stream=render.compile_pdf(untailored, font), filetype="pdf") as doc:
        windows = render.word_windows(page_words(untailored), render.pages_used(doc))
    payload = {
        "job": {
            "title": job["title"], "company": job["company"], "description": job["text"],
            "requirements": [{"index": i, **r} for i, r in enumerate(job["requirements"])],
        },
        "budget": {"page_words": windows, "fixed_words": fixed,
                   "generated_words": [[low - fixed, high - fixed] for low, high in windows]},
        "master": {k: v for k, v in master.items() if k != "contact"},
    }
    return {"system": system(font, mirror_always, top_line), "schema": TAILORED_SCHEMA, "prompt": json.dumps(payload, indent=1, ensure_ascii=False)}


def bullet_shape(text: str, where: str, font: str = typeface.DEFAULT) -> list[str]:
    """Bullet must fit one line or fill two - measured in points off the font, not in characters.

    The gap between those two is what leaves a stub line carrying a few words and wasting a whole
    row. render.py's line-fill gate re-checks this on the rendered PDF and has the last word.
    """
    avail = measure.bullet(font)
    lines, fill = measure.fit(font, text, avail)
    if lines > MAX_BULLET_LINES:
        # what spills past the last allowed line, not total width less two lines: a long word
        # that won't break leaves a line short, and that sum came out as "cut -15 chars"
        over = measure.width(font, " " + " ".join(measure.wrap(font, text, avail)[MAX_BULLET_LINES:]))
        return [f"{where}: renders {lines} lines (max {MAX_BULLET_LINES}) - cut "
                f"{measure.chars_for(font, text, over)} chars: {text!r}"]
    if lines > 1 and fill < render.MIN_LINE_FILL:
        tail = measure.wrap(font, text, avail)[-1]
        cut = measure.chars_for(font, text, measure.width(font, text) - avail)
        add = measure.chars_for(font, text, render.TARGET_LINE_FILL * avail - measure.width(font, tail))
        grow = f", or add ~{add} to fill two" if add > 0 else ""
        return [f"{where}: wraps to a line only {fill:.0%} full - cut {cut} chars to fit one line"
                f"{grow}: {text!r}"]
    return []


def droppable(master: dict, today: date) -> set[str]:
    """Role ids that may leave the page: the trailing run of roles that ended OLD_ROLE_YEARS+ ago."""
    cutoff = f"{today.year - OLD_ROLE_YEARS:04d}-{today.month:02d}"
    out = set()
    for role in reversed(master["roles"]):
        # a year alone reads as its December: a role is never called old on a month it may not have ended in
        if schema.month_index(role["end"], today, end=True) > schema.month_index(cutoff, today):
            break
        out.add(role["id"])
    return out


def dropped_roles(master: dict, ids: list[str], today: date) -> list[str]:
    """Dropped roles breaking the rule: not old, or leaving an older role on the page below them."""
    roles = [r["id"] for r in master["roles"]]
    dropped = [r for r in roles if r not in ids]
    # only a suffix of the list may go, so the page's dates never open a hole mid-career
    suffix = roles[len(roles) - len(dropped):] if dropped else []
    allowed = droppable(master, today)
    return [r for r in dropped if r not in allowed or dropped != suffix]


def check_selection(master: dict, job: dict, tailored: dict, font: str = typeface.DEFAULT,
                    today: date | None = None, top_line: bool = True) -> list[str]:
    """Rules lint cannot see: entry ids, claim ownership, mirror + headline title source, coverage shape."""
    violations: list[str] = []
    entries = entries_by_id(master)
    owner = {b["id"]: e["id"] for e in entries.values() for b in e["bullets"]}
    ids = [t["id"] for t in tailored["entries"]]
    violations += [f"entries: {i!r} listed twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    violations += [f"entries: {i!r} not a master role or project id" for i in ids if i not in entries]
    violations += [f"entries: role {r!r} dropped - only the oldest roles, from the end of the list, that ended "
                   f"{OLD_ROLE_YEARS}+ years ago may go" for r in dropped_roles(master, ids, today or date.today())]
    roles = {r["id"]: r for r in master["roles"]}
    job_title = lint.norm(job["title"])
    for t in tailored["entries"]:
        where = f"entries[{t['id']}]"
        if len(t["bullets"]) > MAX_BULLETS_PER_ENTRY:
            violations.append(f"{where}: {len(t['bullets'])} bullets (max {MAX_BULLETS_PER_ENTRY})")
        for n, bullet in enumerate(t["bullets"], 1):
            if not bullet["sources"]:
                violations.append(f"{where} bullet {n}: sources empty")
            for source in bullet["sources"]:
                if owner.get(source) != t["id"]:
                    violations.append(f"{where} bullet {n}: source {source!r} belongs to {owner.get(source)!r}, not this entry")
            if t["id"] in entries and (unsourced := unsourced_entities(entries[t["id"]], bullet, tailored["inferences"])):
                violations.append(f"{where} bullet {n}: {unsourced} in none of its sources' facts or inferences: {bullet['text']!r}")
            violations += bullet_shape(bullet["text"], f"{where} bullet {n}", font)
        mirror = t["title_mirror"]
        if mirror:
            if t["id"] not in roles:
                violations.append(f"{where}: title_mirror on non-role")
            elif not re.search(rf"(?<!\w){re.escape(lint.norm(mirror))}(?!\w)", job_title):
                violations.append(f"{where}: title_mirror {mirror!r} not whole words of job title {job['title']!r}")
            elif lint.norm(mirror) == lint.norm(roles[t["id"]]["title"]):
                violations.append(f"{where}: title_mirror repeats master title")
            elif claimed := claims(mirror, [roles[t["id"]]["title"]]):
                violations.append(f"{where}: title_mirror {mirror!r} claims {', '.join(claimed)} - "
                                  f"not in the candidate's own title {roles[t['id']]['title']!r}")
            if ABBREVIATED.search(mirror):
                violations.append(f"{where}: title_mirror {mirror!r} abbreviated")
    violations += check_headline_title(master, job, tailored.get("headline_title"), font, today, top_line)
    violations += never_mention(master, job, tailored)[0]

    if tailored["summary"] and (rows := measure.fit(font, tailored["summary"], measure.SUMMARY)[0]) > render.MAX_SUMMARY_LINES:
        violations.append(f"summary: renders {rows} lines (max {render.MAX_SUMMARY_LINES}) - shorten it")

    # an older import split "Adobe Creative Cloud (Premiere Pro, After Effects)" at its comma: moved
    # apart, the bracket opens in one place and closes in another on the page
    violations += [f"skills: group {g['group']!r} opens a bracket it never closes - keep the items of "
                   "one bracketed list together, in their order" for g in tailored["skills"]
                   if ", ".join(g["items"]).count("(") != ", ".join(g["items"]).count(")")]
    master_items = {lint.norm(i) for g in master.get("skills", []) for i in g["items"]}
    violations += [f"skills: {i!r} not in the candidate's skills - items are copied, never added"
                   for g in tailored["skills"] for i in g["items"] if lint.norm(i) not in master_items]

    on_page = on_page_sources(tailored)
    indexes = [c["requirement"] for c in tailored["coverage"]]
    count = len(job["requirements"])
    violations += [f"coverage: requirement {i} listed twice" for i in sorted({i for i in indexes if indexes.count(i) > 1})]
    violations += [f"coverage: requirement {i} out of range 0-{count - 1}" for i in indexes if not 0 <= i < count]
    violations += [f"coverage: requirement {i} missing" for i in range(count) if i not in indexes]
    for c in tailored["coverage"]:
        for source in c["evidence"]:
            if problem := evidence_problem(master, tailored, source, on_page):
                violations.append(f"coverage: requirement {c['requirement']} evidence {source!r} {problem}")
        # a near match is told as a gap: citing it would print "Yes" for what the line does not prove
        if c["evidence"] and report.related_line(c["note"]) is not None:
            violations.append(f"coverage: requirement {c['requirement']} note says {report.RELATED.strip()!r} - "
                              "a related line is no evidence: leave `evidence` empty, keep the note")
    return violations


def never_mention(master: dict, job: dict, tailored: dict) -> tuple[list[str], list[str]]:
    """(fails, warnings): the user's never-mention words in what the AI wrote (about.never_check)."""
    text = "\n".join([tailored.get("summary") or "", tailored.get("headline_title") or "",
                      *(t.get("title_mirror") or "" for t in tailored["entries"]),
                      *(b["text"] for t in tailored["entries"] for b in t["bullets"]),
                      *(i for g in tailored["skills"] for i in g["items"])])
    locked = [*(r.get(k) for r in master["roles"] for k in ("company", "title")),
              *(s.get(k) for s in master.get("education") or [] for k in ("institution", "degree"))]
    return about.never_check(text, posting=posting_text(job), company=job.get("company") or "",
                             locked=[str(f) for f in locked if f])


def levels(title: str) -> set[str]:
    return set(re.findall(r"\w+", title.casefold())) & set(SENIORITY)


def grade(title: str) -> int:
    words = re.findall(r"\w+", title.casefold())
    return GRADES.get(words[-1], 0) if words else 0


def claims(title: str, held: list[str]) -> list[str]:
    """Level words in `title` none of the `held` titles carry, plus a grade numeral above theirs."""
    out = sorted(levels(title) - set().union(*map(levels, held)))
    if grade(title) > max(map(grade, held), default=0):
        out.append(re.findall(r"\w+", title)[-1])
    return out


def evidence_problem(master: dict, tailored: dict, ref: str, on_page: set[str]) -> str | None:
    """Why one coverage evidence ref proves nothing on this page, or None when it stands."""
    if m := LINK_REF.match(ref):
        links = master["contact"].get("links") or []
        return None if int(m[1]) < len(links) else f"out of range: {len(links)} contact links in master"
    if m := OTHER_REF.match(ref):
        sections = master.get("other") or []
        if int(m[1]) >= len(sections):
            return f"out of range: {len(sections)} other sections in master"
        lines = sections[int(m[1])]["lines"]
        return None if int(m[2]) < len(lines) else f"out of range: {len(lines)} lines in other[{m[1]}]"
    if m := EVIDENCE_REF.match(ref):
        held = master.get(m.group(1)) or []
        return None if int(m.group(2)) < len(held) else f"out of range: {len(held)} {m.group(1)} in master"
    if ref.startswith(SKILL_REF):
        item = lint.norm(ref[len(SKILL_REF):])
        if item not in {lint.norm(i) for g in master.get("skills", []) for i in g["items"]}:
            return "not a master skills item"
        return None if item in {lint.norm(i) for g in tailored["skills"] for i in g["items"]} else "not on the page's skills"
    return None if ref in on_page else "not a source of any on-page bullet"


def evidence_text(master: dict, tailored: dict, ref: str) -> str:
    """What the page shows for one evidence ref, in the words the candidate reads."""
    if m := LINK_REF.match(ref):
        return master["contact"]["links"][int(m[1])]
    if m := OTHER_REF.match(ref):
        return master["other"][int(m[1])]["lines"][int(m[2])]
    if m := EVIDENCE_REF.match(ref):
        fact = master[m.group(1)][int(m.group(2))]
        return fact.get("name") or schema.degree_words(fact, date.today())
    if ref.startswith(SKILL_REF):
        return f"Skills: {ref[len(SKILL_REF):]}"
    return " / ".join(b["text"] for t in tailored["entries"] for b in t["bullets"] if ref in b["sources"])


def unsourced_entities(entry: dict, bullet: dict, inferences: list[dict]) -> list[str]:
    """Entity resolving only elsewhere in master = claim moved between entries."""
    facts = [b for b in entry["bullets"] if b["id"] in bullet["sources"]]
    header = {k: entry.get(k) for k in ("company", "title", "name", "role", "blurb", "location")}
    corpus = lint.master_strings([facts, header])
    corpus += [i["claim"] for i in inferences if set(i["sources"]) & set(bullet["sources"])]
    known = {lint.entity_key(t) for t in lint.TOKEN.findall(" ".join(corpus))}
    return sorted({e for e in lint.entities(bullet["text"]) if lint.entity_key(e) not in known})


def on_page_sources(tailored: dict) -> set[str]:
    return {s for t in tailored["entries"] for b in t["bullets"] for s in b["sources"]}


# soft traits ("strong communication skills"): shown in interview and in how the lines read, never
# a line of their own - adding soft-skill keywords did not survive (docs/resume/bullets.md). Trait
# word w/o a digit or a capitalised term (a tool, a product): measured 2026-10-01 on 128 real
# requirements - 15 held a trait word, 14 traits; "UI/UX design collaboration" kept by its capitals
TRAITS = re.compile(r"communicat|collaborat|interpersonal|team ?player|teamwork|self-?starter|detail[- ]oriented|"
                    r"attention to detail|organi[sz]ed|organi[sz]ational|time management|prioriti|problem[- ]solv|"
                    r"adaptab|flexib|motivated|proactive|passion|curio|empath|growth mindset|work ethic|"
                    r"positive attitude|fast[- ]paced|multi-?task|independently|accountab|integrity|initiative|"
                    r"ambigu|bias (?:for|to) action|resourceful|enthusias|solution[- ]oriented|"
                    # taking notes on a cut: 12 of 1,233 video requirement lines (2026-10-09); "feedback"
                    # alone stays out - motion design names UI feedback as a craft
                    r"(?:receiv|tak|incorporat|open|receptive|accept)\w*(?:\W+\w+){0,3}?\W+feedback", re.I)
NAMED_TERM = re.compile(r"(?<!^)(?<![.!?]\s)\b[A-Z][\w+#./-]*")
# how strongly a requirement is shown, strongest first (bullets.md Tier 2: evidence > a keyword)
STRENGTH = ("certificate or degree", "a link to your work", "a line with a number", "a line", "Skills list only")
CERT, LINK, NUMBERED, LINE, SKILLS_ONLY = STRENGTH


def is_trait(text: str) -> bool:
    return bool(TRAITS.search(text)) and not re.search(r"\d", text) and not NAMED_TERM.search(text)


def evidence_strength(master: dict, tailored: dict, ref: str, named: list[str] = ()) -> str:
    if EVIDENCE_REF.match(ref):
        return CERT
    if LINK_REF.match(ref):
        return LINK
    if ref.startswith(SKILL_REF):
        return SKILLS_ONLY
    lines = [evidence_text(master, tailored, ref)] if OTHER_REF.match(ref) else \
        [b["text"] for t in tailored["entries"] for b in t["bullets"] if ref in b["sources"]]
    return NUMBERED if any(lint.has_count(line, named) for line in lines) else LINE


def work_link(master: dict) -> str | None:
    """`links[i]` of the first contact link a reel or portfolio can be seen at (never LinkedIn)."""
    link = knockout.portfolio_link({"contact": {"links": master["contact"].get("links") or []}})
    return f"links[{master['contact']['links'].index(link)}]" if link else None


def coverage_rows(job: dict, tailored: dict, master: dict) -> list[dict]:
    by_index = {c["requirement"]: c for c in tailored["coverage"]}
    on_page, named = on_page_sources(tailored), lint.names(master)
    rows = []
    for i, requirement in enumerate(job["requirements"]):
        claimed = by_index.get(i, {"evidence": [], "note": "not addressed"})
        evidence = [s for s in claimed["evidence"] if not evidence_problem(master, tailored, s, on_page)]
        # their reel on the contact line is what a portfolio ask wants: shown, whoever cited it
        if knockout.portfolio_asked(requirement["text"]) and (link := work_link(master)) and link not in evidence:
            evidence.insert(0, link)
        strengths = sorted((evidence_strength(master, tailored, s, named) for s in evidence), key=STRENGTH.index)
        rows.append({**requirement, "index": i, "evidence": evidence, "note": claimed["note"],
                     "shown": [evidence_text(master, tailored, s) for s in evidence],
                     "status": "met" if evidence else "gap", "strength": strengths[0] if strengths else None,
                     "trait": is_trait(requirement["text"])})
    return rows


def lint_inferences(tailored: dict) -> list[dict]:
    return [{"claim": i["claim"], "from": i["sources"]} for i in tailored["inferences"]]


def posting_text(job: dict) -> str:
    return " ".join([job["title"], job.get("text") or "", *(r["text"] for r in job["requirements"])])


def second_looks(master: dict, tailored: dict) -> list[tuple[str, str]]:
    """(kind, line) per bullet that claims more than the facts it cites: a hedge upgraded, a reach no fact
    makes, a vendor's work credited. Report-only 2026-10 (bullets.md "hedge upgrade" / "reach claim" /
    "vendor credit": no operator count earned a FAIL) - never in `failed`, so the user's own line, and
    a false hit, never costs a try."""
    entries = entries_by_id(master)
    out: list[tuple[str, str]] = []
    for t in tailored["entries"]:
        if t["id"] not in entries:
            continue
        for bullet in t["bullets"]:
            facts = [b["claim"] for b in entries[t["id"]]["bullets"] if b["id"] in bullet["sources"]]
            facts += [i["claim"] for i in tailored["inferences"] if set(i["sources"]) & set(bullet["sources"])]
            if bullet["text"] in facts:
                continue  # the user's own line
            out += [(kind, f"{bullet['text']!r} - {detail}") for kind, detail in lint.overstatements(bullet["text"], facts)]
    return out


def evaluate(master: dict, job: dict, tailored: dict, out_dir: Path, font: str = typeface.DEFAULT,
             top_line: bool = True) -> dict:
    model = page_model(master, tailored, job)
    # every fact on the page is the most words the truth can reach: below a window, budget reports
    available = page_words(render.page_model(master))
    pdf, gates = render.render(model, out_dir, budget=True, font=font, available=available)
    findings = lint.lint(model, master, lint_inferences(tailored), posting_text(job), font)
    selection = check_selection(master, job, tailored, font, top_line=top_line)
    failed = [
        *selection,
        *(f"lint {f.rule} at {f.where}: {f.detail}" for f in findings if f.severity == lint.FAIL),
        *(f"gate {name}: {detail}" for name, ok, detail in gates if not ok),
    ]
    return {"model": model, "pdf": pdf, "gates": gates, "findings": findings, "selection": selection, "failed": failed,
            "second_looks": second_looks(master, tailored)
            + [("never mention", w) for w in never_mention(master, job, tailored)[1]]}


JOB_DATA = ".data"
ILLEGAL_IN_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Windows path limit leaves room for My Jobs/<stage>/<name>/.data/<file> under deep home dirs
MAX_FOLDER_CHARS = 80
CHECK_FILE = "Check before sending.md"
POSTING_FILE = "Job posting.md"


def folder_name(job: dict, num: int) -> str:
    """'12 - Acme - Data Analyst': same number as the chat, Today page + email ("job 12"); the
    number is never cut, the words are."""
    prefix = str(num)
    words = f"{job['company']} - {job['title']}" if job.get("company") else job.get("title") or ""
    words = " ".join(ILLEGAL_IN_NAME.sub(" ", words).split())
    room = MAX_FOLDER_CHARS - len(prefix) - len(" - ")
    if len(words) > room:
        words = words[:room + 1].rsplit(" ", 1)[0]
    words = words.rstrip(" .,-&")
    return f"{prefix} - {words}" if words else prefix


def read_jd(job_dir: Path) -> dict | None:
    """The job a folder holds; unreadable or gone mid-read => not a job folder, never a crash."""
    try:
        jd = json.loads((job_dir / JOB_DATA / "jd.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return jd if isinstance(jd, dict) else None


def job_dirs(root: Path) -> list[Path]:
    """Every job folder under My Jobs, at any depth: found by the job file inside, never by
    its name or place - a folder moved or renamed by hand is still found."""
    if not root.is_dir():
        return []
    return sorted({p.parent.parent for p in root.glob(f"**/{JOB_DATA}/jd.json")} - {root})


def find_job_dir(root: Path, slug: str) -> Path | None:
    return next((d for d in job_dirs(root) if (read_jd(d) or {}).get("public_slug") == slug), None)


def job_dir_for(root: Path, job: dict, num: int, stage: str) -> Path:
    """Same job => same folder, wherever its status filed it; new job => under `stage`. The
    number makes the name the job's own, so two chats preparing it at once share one folder."""
    found = find_job_dir(root, job["public_slug"])
    if found:
        return found
    path = root / stage / folder_name(job, num)
    path.mkdir(parents=True, exist_ok=True)
    if root.resolve() == (cfg.ROOT / "My Jobs").resolve():
        # its tabs named "12 resume" etc. from now on (workspace.tab_labels); VS Code reads it live
        try:
            import launch
            launch.write_workspace(launch.chosen_ai())
        except Exception:
            pass  # names come at the next start; never stops the resume
    return path


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_command(slug: str) -> str:
    return f'uv run app/jobs.py tailor check "{slug}"'


def posting_files(text_file: Path) -> tuple[Path, Path]:
    """Task + answer beside the pasted text, named after it => two chats, two postings, no
    shared file. `.data/posting.txt` keeps the old `posting-task.md` + `posting.json`."""
    return text_file.with_name(f"{text_file.stem}-task.md"), text_file.with_suffix(".json")


NOT_READY = "The resume tailored for this job didn't pass its checks - it's not ready, don't send it."


def untailored(config: dict, tailoring: bool = False) -> str:
    """Stop line's safe fallback for a tailoring step: the untailored PDF, when made. Tailoring
    => also says the tailored one isn't ready (Copilot test: its answer gave the failed PDF)."""
    master_path = cfg.resume_path(config, "master")
    try:
        pdf = master_path.parent / render.file_name(schema.load(master_path))
    except (OSError, ValueError, KeyError):
        pdf = None
    safe = f"Meanwhile your untailored resume is ready to send: {pdf}" if pdf and pdf.exists() else ""
    return "\n  ".join(filter(None, [NOT_READY if tailoring else "", safe]))


def not_ready_path(job_dir: Path, pdf: Path) -> Path:
    """Where a tailored PDF failing its checks waits: hidden, never under the name sent."""
    return job_dir / JOB_DATA / f"not ready - {pdf.name}"


def hold_back(job_dir: Path, pdf: Path) -> None:
    """Checks failed => the PDF just made leaves the job folder, so no one hands it over as done."""
    try:
        pdf.replace(not_ready_path(job_dir, pdf))
    except FileNotFoundError:
        return
    except OSError:  # Windows: open in a viewer => can't move; say so, never leave it looking done
        print(f"  {pdf.name} is open in another program and failed its checks - not ready, don't send it")
        return
    print(f"  tailored PDF not ready - kept out of the job folder until the check passes: "
          f"{not_ready_path(job_dir, pdf)}")


def say_hidden(count: int) -> None:
    """Smuggled characters removed (text.strip_hidden) => the AI passes it on; the user can't see them."""
    if count:
        print(f"this posting had {count} hidden characters a reader can't see - removed before the AI read it. "
              "Tell the user in one line.")


def posting(text_file: Path, url: str, command: str = "tailor") -> None:
    """`command` = the step that reads the posting next: its own `prepare --posting` follows."""
    then = f'uv run app/jobs.py {command} prepare --posting "{text_file}"' + (f' --url "{url}"' if url else "")
    text, hidden = strip_hidden(text_file.read_text(encoding="utf-8"))
    # the stop line offers the untailored resume only on the way to a tailored one
    fallback = untailored(cfg.load_or_defaults()) if command == "tailor" else ""
    handoff.write_task(*posting_files(text_file), jd.EXTRACT_SYSTEM, jd.EXTRACT_SCHEMA, text.strip(), then,
                       fallback, "the rules for reading the posting")
    say_hidden(hidden)


def from_listing(job: dict, command: str = "tailor") -> None:
    """A listed posting w/o a requirement list: its own text saved as a pasted posting, the AI reads
    the requirements off it (`posting`). The file is named by the row's slug => `prepare --posting`
    keeps its job number (`listed_row`), link or no link."""
    text_file = cfg.ROOT / ".data" / "postings" / f"{job['public_slug']}.txt"
    text_file.parent.mkdir(parents=True, exist_ok=True)
    head = " - ".join(filter(None, [job.get("title"), job.get("company")]))
    text_file.write_text(f"{head}\n\n{job['text']}\n", encoding="utf-8")
    print("the job search lists no requirements for this posting - its text is saved as a pasted posting, "
          "read them off it:")
    posting(text_file, job.get("url") or "", command)


def by_number(config: dict, job: str, command: str = "tailor") -> str:
    """Job number ("12", "job 12") -> its slug; slug or link as is. Numbers are stored, so any
    chat, the email and the Today page name the same job by the same number. `command` = the step
    whose `posting` route an exit names."""
    conn = store.connect(cfg.db_path(config))
    try:
        key = store.key_for(conn, job)
    except LookupError as e:
        sys.exit(f"{e} - name it by its link instead")
    finally:
        conn.close()
    if key.startswith("outside:"):
        sys.exit(f"{job}: no posting on file for this job. Save the posting page's text to a file, then run:\n"
                 f'  uv run app/jobs.py {command} posting "<text file>" --url "<posting url>"')
    return key


def slug_for(config: dict, job: str, command: str = "tailor") -> str:
    """Job number, slug or the row's own link -> slug; a link the user copied works as well."""
    job = by_number(config, job, command)
    if not job.startswith(("http://", "https://")):
        return job
    conn = store.connect(cfg.db_path(config))
    try:
        row = store.jobs_by_link(conn, job)
    finally:
        conn.close()
    if row is None:
        sys.exit(f"{job}: not a job on your list. Save the posting page's text to a file, then run:\n"
                 f'  uv run app/jobs.py {command} posting "<text file>" --url "{job}"')
    return row["public_slug"]


def listed_row(config: dict, posting_file: Path, url: str):
    """The job on the list a pasted posting is: its file carries the row's slug (`from_listing`), or
    its link is the row's. The job search sends no link for many rows, so the slug leads."""
    conn = store.connect(cfg.db_path(config))
    try:
        return store.job_by_slug(conn, posting_file.stem) or store.jobs_by_link(conn, url)
    finally:
        conn.close()


def read_job(config: dict, slug: str | None, posting_file: Path | None, url: str,
             client: httpx.Client | None = None, command: str = "tailor") -> dict | None:
    """The posting one AI step works against: pasted (its `posting` answer) or listed (the job search's
    detail read, listing id only). None = no requirement list: its text went to the pasted-posting path,
    whose task is printed and returns to `command`."""
    if posting_file:
        got = handoff.read_answer(posting_files(posting_file)[1], jd.EXTRACT_SCHEMA)
        job = jd.from_text(posting_file.read_text(encoding="utf-8"), url, got)
        # a listed job whose page text was pasted (job search had no requirements for it) keeps
        # its row's key => same job number, status and folder as the list shows
        if (row := listed_row(config, posting_file, url)) is not None:
            job["public_slug"], job["url"] = row["public_slug"], url or row["url"] or ""
        return job
    if client is None:
        with httpx.Client(timeout=config["api"]["timeout_s"]) as own:
            return read_job(config, slug, None, url, own, command)
    try:
        return jd.fetch(client, config["api"]["base"], slug)
    except jd.NoRequirements as e:
        # every gate downstream scores against requirements, so there is no degraded
        # tailoring to fall back to - only the pasted-posting path, which reads them
        # off the posting's text. The job search's copy of that text came back with it
        # => handed to that path here (2026-11-05: 13 KB of posting, no list);
        # none => the user's page. Never a traceback.
        if e.job and e.job.get("text"):
            from_listing(e.job, command)
            return None
        sys.exit(f"{slug}: this posting lists no requirements, so there is nothing to "
                 f"read it against. Save the posting page's text to a file, then run:\n"
                 f'  uv run app/jobs.py {command} posting "<text file>" --url "<posting url>"')


def prepare(config: dict, slug: str | None, posting_file: Path | None, url: str) -> None:
    master = schema.load(cfg.resume_path(config, "master"))
    form = None
    with httpx.Client(timeout=config["api"]["timeout_s"]) as client:
        job = read_job(config, slug, posting_file, url, client)
        # what the application asks: same request family as the posting, its listing id only -
        # a listed job only, its text pasted or not
        if job is not None and (not posting_file or listed_row(config, posting_file, url) is not None):
            form = readahead.fetch(client, config["api"]["base"], job["public_slug"])
    if job is None:
        return
    import status  # status files job folders; it reads them through this module
    jobs_dir = cfg.resume_path(config, "jobs_dir")
    conn = store.connect(cfg.db_path(config))
    try:
        # pasted posting's first sight => it gets its number here; committed before it names a folder
        with conn:
            num = store.number(conn, job["public_slug"])
        job_dir = job_dir_for(jobs_dir, job, num, status.STAGES["saved"])
        data = job_dir / JOB_DATA
        data.mkdir(parents=True, exist_ok=True)
        write_json(data / "jd.json", job)
        if form is not None:
            readahead.save(data, form)
        # filed before any path is handed out => the task file's answer path is where it stays
        job_dir, reopened = status.file_job(conn, jobs_dir, job_dir)
    finally:
        conn.close()
    data = job_dir / JOB_DATA
    (job_dir / POSTING_FILE).write_text(report.posting_md(job), encoding="utf-8")
    request = build_request(master, job, cfg.resume_font(config), cfg.title_mirror_always(config),
                            cfg.top_line_title(config))
    handoff.write_task(data / "task.md", data / "tailored.json", request["system"], request["schema"],
                       request["prompt"], check_command(job["public_slug"]), untailored(config, tailoring=True))
    print(f"job {num}, job folder: {job_dir}")
    if reopened:
        print(f"was marked {reopened} - back in {job_dir.parent.name}")
    say_hidden(job.get(jd.HIDDEN, 0))
    if short := knockout.shortfalls(master, job, date.today()):
        print("minimum asks the resume details don't meet - say each, quoting the posting, before "
              "tailoring; ONE question, tailor anyway / skip:")
        print("\n".join(f"  {line}" for line in short))


def check(config: dict, slug: str) -> int:
    master = schema.load(cfg.resume_path(config, "master"))
    job_dir = find_job_dir(cfg.resume_path(config, "jobs_dir"), by_number(config, slug))
    if job_dir is None:
        sys.exit(f"no job folder for {slug}; run tailor prepare first")
    data = job_dir / JOB_DATA
    job = json.loads((data / "jd.json").read_text(encoding="utf-8"))
    tailored = handoff.read_answer(data / "tailored.json", TAILORED_SCHEMA)
    result = evaluate(master, job, tailored, job_dir, cfg.resume_font(config), cfg.top_line_title(config))
    rows = coverage_rows(job, tailored, master)
    today = date.today()
    gaps = schema.employment_gaps(master, today)
    mirror_ok = cfg.title_mirror_always(config)
    top_confirm = top_line_confirm(master, tailored.get("headline_title"))
    (job_dir / CHECK_FILE).write_text(
        report.report_md(job, tailored, result, rows, gaps, today, master, readahead.load(job_dir / JOB_DATA),
                         mirror_ok, top_confirm)
        + "\n" + report.diff_md(master, tailored, result["model"], mirror_ok, top_confirm),
        encoding="utf-8")

    for name, ok, detail in result["gates"]:
        print(f"  {'pass' if ok else 'FAIL'}  {name:22} {detail}")
    for line in result["failed"]:
        print(f"  FAIL  {line}")
    met = sum(r["status"] == "met" for r in rows)
    required_gaps = [r for r in rows if r["status"] == "gap" and r["priority"] == "required"]
    print(f"coverage {met}/{len(rows)} met, {len(required_gaps)} required gap(s)")
    print(f"{'FAILED - fix tailored.json, rerun check' if result['failed'] else 'passed'}: {job_dir}")
    if result["failed"]:
        hold_back(job_dir, result["pdf"])
        handoff.failed(data / "tailored.json")
        return 1
    not_ready_path(job_dir, result["pdf"]).unlink(missing_ok=True)
    handoff.passed(data / "tailored.json")
    import status  # status files job folders; it reads them through this module
    conn = store.connect(cfg.db_path(config))
    try:
        status.record_made(conn, job_dir, store.utc_now(), status.scores_of(config, job, conn=conn))
    finally:
        conn.close()
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="Tailor resume to one job: AI writes content, this prepares + checks it")
    steps = ap.add_subparsers(dest="step", required=True)
    p = steps.add_parser("posting", help="pasted posting text -> AI task extracting title, company, requirements")
    p.add_argument("text_file", type=Path)
    p.add_argument("--url", default="")
    p = steps.add_parser("prepare", help="job folder + AI tailoring task")
    p.add_argument("slug", nargs="?", help="job number, jobs.public_slug or the row's https link; omit with --posting")
    p.add_argument("--posting", type=Path, help="pasted posting text file, after posting step")
    p.add_argument("--url", default="", help="posting URL, with --posting")
    p = steps.add_parser("check", help="check AI's tailored.json: PDF, gates, Check before sending.md")
    p.add_argument("slug", help="job number or slug")
    args = ap.parse_args()
    if args.step == "posting":
        posting(args.text_file, args.url)
        return
    config = cfg.load()
    if args.step == "prepare":
        if bool(args.slug) == bool(args.posting):
            ap.error("prepare takes either slug or --posting")
        prepare(config, args.slug and slug_for(config, args.slug), args.posting, args.url)
    else:
        sys.exit(check(config, args.slug))


if __name__ == "__main__":
    main()
