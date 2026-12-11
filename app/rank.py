import argparse
import re
from collections import defaultdict
from datetime import date, datetime, timezone

import cfg
import software
import store

PERIODS_PER_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}
# period missing: a figure this small cannot be yearly pay
HOURLY_BELOW, MONTHLY_BELOW = 1000, 10000
COMPANY_SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp", "llp"}
COLLECTION_NAMES = {"fortune500": "Fortune 500", "bigtech": "big tech", "mag7": "Magnificent 7",
                    "unicorn": "unicorn startup", "yc": "Y Combinator"}
# posting this much older than its day on the user's list => its own age shown too (a repost or
# long-open job reaching the list now); closer than that the two read the same
POSTING_AGE_GAP = 7
# title words that clearly contradict a stated career level; a title without any is never demoted
_JUNIOR = r"interns?|internships?|co-?op|junior|jr|entry[ -]level|trainee|apprentice"
_TOP = r"director|vp|vice president|chief|head of"
# individual-contributor + support titles: below "Manager, director or executive" (leader) unless the
# title also names a role that leads (LEADS). 2026-10-09, 3,341 US HR-titled rows: 1,301 carry one of
# these and no leading word - generalist 430, specialist 227, coordinator 181, analyst 97, assistant 85,
# associate 46, recruiter 37 ... For a head of HR they filled half the list
_SUPPORT = (r"coordinators?|assistants?|specialists?|generalists?|associates?|clerks?|representatives?|reps?|"
            r"analysts?|recruiters?|sourcers?|technicians?|aides?|schedulers?|processors?|receptionists?")
LEADS = r"manager|director|head|chief|vp|svp|evp|vice[- ]president|officer|president|lead|leader|principal|partner|" \
        r"supervisor|superintendent|dean|executive director"
# support roles even beside a leader's title: "Executive Assistant to the Chief People Officer"
SUPPORT_ALWAYS = r"executive assistants?|assistants? to|administrative (?:assistant|coordinator)s?|admin coordinators?"
# a first-rung title, numbered: "Information Security Analyst I", "Tier 1 SOC Analyst", "Help Desk Level 1",
# "L1". 2026-10-09, 5,248 US security rows: 85 (76 end in "I"). Below senior + leader unless the title also
# says senior or leads ("Sr. Cybersecurity Engineer I"); a DoD cert level in a title ("IAT Level I") is no rung
FIRST_RUNG = re.compile(r"(?<![\w&-])I(?=\s*(?:$|[-,(|/–:]))|(?i:\btier[\s-]*(?:1|i)\b|\blevel[\s-]*(?:1|i)\b|\bL1\b)")
DOD_LEVEL_IN_TITLE = re.compile(r"(?i)\b(?:IAT|IAM|IASAE)[\s-]*(?:Level[\s-]*)?(?:III|II|I|[123])\b")
# level -> (words above it, words below it)
LEVEL_MISMATCH = {
    "entry": (rf"senior|sr|principal|lead|{_TOP}", None),
    # owner 2026-10-26: "senior jobs are hard to get ... software engineer 1, 2, 3 preferred" - a mid-level
    # user's list was topped by Senior titles; mid now reads senior / lead / principal / staff as above too
    "mid": (rf"senior|sr|principal|staff|lead|{_TOP}", r"interns?|internships?|co-?op|trainee|apprentice"),
    "senior": (None, _JUNIOR),
    "leader": (None, _JUNIOR),
}
# blocklist.max_level -> title words above it, hidden (career_level only sorts them lower). Senior keeps Lead
# ("Lead Frontend Engineer" is senior work at many employers) and Manager (a field's own senior rung: "HR Manager")
_ABOVE_SENIOR = rf"principal|staff|distinguished|{_TOP}|svp|evp"
ABOVE_LEVEL = {"entry": rf"senior|sr|lead|{_ABOVE_SENIOR}", "mid": rf"senior|sr|lead|{_ABOVE_SENIOR}",
               "senior": _ABOVE_SENIOR}
# banks rank individual contributors AVP / VP / SVP: "Senior Lead Full Stack Software Developer, VP", "VP, Senior
# Salesforce Engineer" (12 of 23 open VP titles, one install 2026-10-29) - a rank, not an executive, when the
# title also names the work. "VP of Engineering", "VP, Engineering - HR Technology" stay executives
BANK_RANK = re.compile(r"(?<!\w)(?:(?:senior |executive )?vice[- ]presidents?|s?vp|evp)(?!\w)", re.I)
BANK_RANK_BELOW = re.compile(r"(?<!\w)(?:assistant vice[- ]presidents?|avp)(?!\w)", re.I)
BANK_RANK_WORK = re.compile(r"(?<!\w)(?:engineers?|developers?|programmers?|analysts?|designers?|scientists?|sdets?|"
                            r"software engineering)(?!\w)", re.I)


# a title naming an early-career job: where the job search's experience_years_min tag misreads
# most (10 on "Software Engineer - New Grad", 20 on "Entry Level Sales Representative", 2026-10-07)
EARLY_CAREER = rf"{_JUNIOR}|new (?:college )?grad(?:uate)?s?|early career|graduate program|university grad(?:uate)?"
# level words that name no level: a shop's shift lead (an hourly floor role), lead generation (sales), senior
# living / care (who's served), member of technical staff (a general AI-lab title), staff accountant / nurse /
# auditor (a first job in the field). Read out before entry + mid look for a title above theirs
ENTRY_TITLE_KEEP = re.compile(r"\bshift (?:lead|leader|supervisor)\b|\blead[- ]gen(?:eration)?\b|"
                              r"\bsenior (?:living|care|services|center|citizens?|housing|community|communities)\b|"
                              r"\bmember of (?:the )?technical staff\b|"
                              r"\bstaff (?:accountant|auditor|nurse|rn|attorney|writer|pharmacist|member|assistant|accounting)s?\b", re.I)
# the job search tags 87 of 300 real internships full time (summer hours) and 17 part time
# (2026-10-07, newest intern-titled US rows): the title says what the job is. One way only - a
# title can keep a job its tag would hide or sort lower, never hide one ("Intern Program Manager")
# Freelance / temporary titles (2026-10-09, 63 on 3,000 newest video, creative, finance, software,
# healthcare, marketing US rows): tagged contract 38, part time 15, full time 5, internship 4 => contract
TITLE_TYPES = (("internship", re.compile(r"(?<!\w)(?:interns?|internships?|co-?op|co op)(?!\w)", re.I)),
               ("part_time", re.compile(r"(?<!\w)part[- ]time(?!\w)", re.I)),
               ("contract", re.compile(r"(?<!\w)(?:freelancer?|temporary|temp)(?!\w)", re.I)))
# a student programme titled without an intern word ("2027 Summer Analyst Program", "Rotational
# Program", "Fellowship", "University New Hire"): 16 of 133 such titles on 442 intern-tagged
# business rows, 2026-10-08; the other 117 were ordinary jobs (Account Executive, a VP)
STUDENT_PROGRAM = (r"fellows?|fellowships?|students?|scholars?|rotational|rotation|campus|career fair"
                   r"|university (?:new )?(?:hire|grad|graduate|recruit)s?|new hires?|summer (?:analyst|associate)s?"
                   r"|(?:summer|analyst|associate|development|leadership|graduate|trainee|early talent|emerging talent)"
                   r" program(?:me)?s?|20\d\d grads?|class of 20\d\d")
# entry level: a required line asking this many years or more is a job for someone further on
# (knockout.years_asked reads the posting's own line; the job search's experience_years_min tag read
# 10 on "Software Engineer - New Grad" and 7 on "18+ years old", 2026-10-07)
ENTRY_MAX_YEARS = 3
# shorter than this: no posting's text to read years off, the job search's tag stands in
THIN_POSTING = 200
# graduation compared only while studying or this soon after: a year further back says nothing
# about an internship's window, and a year they hid stays hidden
GRADUATION_RECENT_MONTHS = 24


def words(phrase: str) -> re.Pattern:
    """Whole-word, case-insensitive: "intern" hides "Tax Intern", never "Internal Auditor"."""
    return re.compile(rf"(?<!\w)(?:{phrase})(?!\w)", re.I)


def norm(text: str | None) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def norm_company(name: str | None) -> str:
    parts = norm(name).split()
    while len(parts) > 1 and parts[-1] in COMPANY_SUFFIXES:
        parts.pop()
    return " ".join(parts)


# job boards and reposters: they list other employers' postings, the employer's own hiring system holds the
# real one (and where it's sent). Any other source counts as the employer's own - today's order if unsure
BOARDS = {"4dayweek", "adzuna", "arc", "builtin", "djinni", "echojobs", "energyjobline", "hackernews", "himalayas", "jobboardly",
          "jobicy", "jobspresso", "jobstash", "powertofly", "remotedotcom", "remotive", "seek", "startupjobs", "staffy",
          "torre", "weworkremotely", "wellfound", "whatjobs", "workatastartup", "wttj"}


def board_copy(job: dict) -> bool:
    return board_in(job, BOARDS)


def board_in(job: dict, boards: list[str] | None) -> bool:
    """The row's job board is one named - its country editions too (whatjobs covers whatjobs-ca)."""
    source = (job.get("source") or "").lower()
    return any(source == b.lower() or source.startswith(b.lower() + "-") for b in boards or [])


def blocked(job: dict, blocklist: dict) -> bool:
    if board_in(job, blocklist.get("sources")):
        return True
    fields = {"companies": "company_slug", "categories": "category"}
    for key, field in fields.items():
        blocked_values = {v.lower() for v in blocklist.get(key) or []}
        if (job.get(field) or "").lower() in blocked_values:
            return True
    if norm_company(job.get("company")) in {norm_company(c) for c in blocklist.get("companies") or []}:
        return True
    # the job search's own tags: a job w/o one is never hidden by them, nor one whose title names
    # a type they kept (an internship tagged full time)
    hidden_types = blocklist.get("employment_types") or []
    if job.get("employment_type") in hidden_types and job.get("employment_type") \
            and not ((t := title_type(job)) and t not in hidden_types):
        return True
    if blocklist.get("clearance") and job.get("requires_clearance"):
        return True
    if blocklist.get("staffing") and staffing_firm(job):
        return True
    # kinds of software work they chose to hide, by title only: "Java Full Stack" stays when only back-end is
    if software.hidden(job, blocklist.get("software_kinds")):
        return True
    return above_max_level(job.get("title") or "", blocklist) or title_blocked(job.get("title") or "", blocklist)


def slashes(text: str) -> str:
    """"Senior / Staff" and "Senior/Staff" read alike."""
    return re.sub(r"\s*/\s*", "/", text)


def kept_out(title: str, blocklist: dict) -> str:
    """The title w/ its title_keep phrases read out."""
    title = slashes(title)
    for keep in blocklist.get("title_keep") or []:
        title = words(re.escape(slashes(keep))).sub(" ", title)
    return title


def title_blocked(title: str, blocklist: dict) -> bool:
    """title_phrases match whole words, never inside a title_keep phrase: keep "member of
    technical staff" + phrase "staff" hides "Staff Engineer", not "Member of Technical Staff"."""
    title = kept_out(title, blocklist)
    return any(words(re.escape(p)).search(title) for p in blocklist.get("title_phrases") or [])


def above_max_level(title: str, blocklist: dict) -> bool:
    """Title names a level above blocklist.max_level: "Principal Engineer", "VP of Engineering" past
    senior - never "Member of Technical Staff", "Staff Accountant", a title_keep phrase ("Senior/Staff") or a
    bank's rank ("Full Stack Software Engineer, VP")."""
    above = ABOVE_LEVEL.get(blocklist.get("max_level") or "")
    if not above:
        return False
    title = BANK_RANK_BELOW.sub(" ", ENTRY_TITLE_KEEP.sub(" ", kept_out(title, blocklist)))
    if BANK_RANK_WORK.search(title):
        title = BANK_RANK.sub(" ", title)
    return bool(words(above).search(title))


def pay(job: dict) -> tuple[float, float, str] | None:
    """(low, high, period) in USD; period inferred from size when the posting omits it."""
    lo, hi = job.get("salary_min"), job.get("salary_max")
    if job.get("salary_currency") != "USD" or (lo is None and hi is None):
        return None
    lo, hi = lo if lo is not None else hi, hi if hi is not None else lo
    period = job.get("salary_period")
    if period not in PERIODS_PER_YEAR:
        period = "hour" if hi < HOURLY_BELOW else "month" if hi < MONTHLY_BELOW else "year"
    return lo, hi, period


def annual_usd(job: dict) -> float | None:
    """Midpoint of the range, per year - the one number rows are ordered by."""
    p = pay(job)
    return (p[0] + p[1]) / 2 * PERIODS_PER_YEAR[p[2]] if p else None


def meets_floor(job: dict, floor: float) -> bool:
    # top of the range: a $55k-$90k job is open to someone asking $60k
    p = pay(job)
    return bool(p) and p[1] * PERIODS_PER_YEAR[p[2]] >= floor


def money(x: float) -> str:
    return f"{x:,.2f}".removesuffix(".00")


def pay_label(job: dict) -> str:
    p = pay(job)
    if not p:
        return ""
    lo, hi, period = p
    if period == "hour":
        return f"${money(lo)}/hr" if lo == hi else f"${money(lo)}-{money(hi)}/hr"
    lo, hi = lo * PERIODS_PER_YEAR[period] // 1000, hi * PERIODS_PER_YEAR[period] // 1000
    return f"${lo:.0f}k" if lo == hi else f"${lo:.0f}k-{hi:.0f}k"


def hourly_floor(rc: dict) -> bool:
    return rc.get("salary_floor_unit") == "hour"


def floor_words(rc: dict, floor: float | None = None) -> str:
    """Their lowest pay in the unit they gave it: "$22/hr" (stored yearly, x 2080) or "$60,000"."""
    floor = rc.get("salary_floor_usd") if floor is None else floor
    if hourly_floor(rc):
        return f"${money(round(floor / PERIODS_PER_YEAR['hour'], 2))}/hr"
    return f"${floor:,.0f}"


def parse_floor(text: str) -> tuple[int, str]:
    """"22/hr", "$22 an hour", "45000" -> (yearly USD, unit). An hourly floor is kept yearly
    (x 2080) so every comparison stays one sum; the unit only changes how it is said."""
    m = re.fullmatch(r"\$?\s*([\d,]+(?:\.\d+)?)\s*(/\s*(?:hr|hour|h)|an? hour|per hour|hourly)?", text.strip(), re.I)
    if not m:
        raise ValueError(f"{text!r}: a pay like 22/hr or 45000")
    value = float(m[1].replace(",", ""))
    hourly = bool(m[2]) or value < HOURLY_BELOW
    return round(value * PERIODS_PER_YEAR["hour"]) if hourly else round(value), "hour" if hourly else "year"


def incomparable(job: dict, rc: dict) -> bool:
    """A part-time job listing a yearly or monthly sum against an hourly floor: the hours behind
    the sum are unknown ($25,000 for 20 hours a week is $24/hr), so it is never read as low pay."""
    p = pay(job)
    return hourly_floor(rc) and bool(p) and p[2] in ("year", "month") and job_type(job) == "part_time"


def pay_hidden(job: dict, rc: dict) -> str | None:
    """Why rank.pay_filter hides it: "below" (top of range under the floor), "unlisted" (no USD
    pay to compare - not low pay, just unknown), else None. No floor set => never hidden."""
    pf, floor = rc.get("pay_filter") or {}, rc.get("salary_floor_usd")
    if not floor:
        return None
    if pay(job) is None:
        return "unlisted" if pf.get("hide_unlisted") else None
    if incomparable(job, rc):
        return None
    return "below" if pf.get("hide_below_floor") and not meets_floor(job, floor) else None


def listed_days(job: dict, now: datetime) -> int | None:
    """Days since it reached their list (first fetch)."""
    since = job.get("first_fetched_at")
    return None if not since else (now - datetime.strptime(since[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)).days


def pay_filter(jobs: list[dict], rc: dict, now: datetime) -> list[dict]:
    """The one pay filter every list goes through (rank => Today, chat brief, email, find):
    drops jobs under the pay floor (and, per setting, w/o pay listed); rows stay in jobs.db.
    Relax: fewer than relax_under_new_per_week live jobs that pass reached the list in the last
    7 days => hidden ones from that week come back up to it, closest first - below-floor
    nearest the floor (pay known, gap small), then pay not listed, newest first (unknown, could
    be either). Each back carries `pay_relaxed` = why it was hidden, named in its reasons."""
    hide = [pay_hidden(j, rc) for j in jobs]
    if not any(hide):
        return jobs
    want = (rc.get("pay_filter") or {}).get("relax_under_new_per_week") or 0
    week = lambda j: not j.get("stale") and (d := listed_days(j, now)) is not None and d < 7
    short = want - sum(1 for j, h in zip(jobs, hide) if not h and week(j))
    pool = sorted((i for i, j in enumerate(jobs) if hide[i] and week(jobs[i])), key=lambda i: (
        hide[i] == "unlisted", -(top_annual(jobs[i]) or 0), listed_days(jobs[i], now)))
    back = set(pool[:max(0, short)])
    return [dict(j, pay_relaxed=hide[i]) if i in back else j
            for i, j in enumerate(jobs) if not hide[i] or i in back]


def pay_probe(jobs: list[dict], config: dict, floor: float, hide_unlisted: bool, now: datetime) -> str:
    """What a floor would hide among the rows shown today (blocklist + max_age_days applied, pay
    filter off) - the narrowing count AGENTS.md wants said before saving."""
    off = cfg.merge(config, {"rank": {"pay_filter": {"hide_below_floor": False, "hide_unlisted": False}}})
    rc = cfg.merge(config["rank"], {"salary_floor_usd": floor,
                                    "pay_filter": {"hide_below_floor": True, "hide_unlisted": hide_unlisted}})
    shown, out = rank(jobs, off, now), []
    week = [j for j in shown if (d := listed_days(j, now)) is not None and d < 7]
    for label, rows in (("open", shown), ("reached your list in the last 7 days", week)):
        why = [pay_hidden(j, rc) for j in rows]
        out.append(f"{label}: {len(rows)} - keeps {why.count(None)}, hides {why.count('below')} below"
                   f" {floor_words(rc, floor)}" + (f" + {why.count('unlisted')} with no pay listed" if hide_unlisted else
                                        f" (no pay listed, kept: {sum(1 for j in rows if pay(j) is None)})"))
    return "\n".join(out)


def top_annual(job: dict) -> float | None:
    p = pay(job)
    return p[1] * PERIODS_PER_YEAR[p[2]] if p else None


def pay_words(job: dict, rc: dict) -> str:
    """Pay in a job's why: shown against their floor; one the pay filter let back says so."""
    label = pay_label(job)
    if job.get("pay_relaxed") == "below":
        return f"below your pay: {label} (few new jobs this week)"
    if job.get("pay_relaxed") == "unlisted":
        return "pay not listed (few new jobs this week)"
    if label and rc["salary_floor_usd"] and not incomparable(job, rc):
        label += " (meets your pay)" if meets_floor(job, rc["salary_floor_usd"]) else " (below your pay)"
    return label or "pay not listed"


def has_salary(job: dict) -> bool:
    return job.get("salary_min") is not None or job.get("salary_max") is not None


def collections_hit(job: dict, boost: list[str]) -> bool:
    return bool(set(job.get("collections") or []) & set(boost))


def reposts(job: dict) -> int:
    """Earlier postings of this role that closed: repost_count less mass_posting_count. Both
    count postings sharing the role's fingerprint, the second only the open ones, the job
    itself included - so a role open in 3 cities at once reads 3/3, reposted 0. Raw
    repost_count called those copies "reposted 3x" on 75 of 111 demoted rows of a real list
    (docs/jobs/freehire.md #reality); freehire's own reality classifier subtracts the same way."""
    r = job.get("reality") or {}
    return max(0, (r.get("repost_count") or 0) - (r.get("mass_posting_count") or 1))


def doubts(job: dict, rc: dict) -> list[str]:
    """Plain reasons the posting may be a ghost: relisted often, open for months, or evergreen."""
    r = job.get("reality") or {}
    out = []
    if reposts(job) >= rc["repost_demote"]:
        out.append(f"reposted {reposts(job)}x")
    if (r.get("age_days") or 0) >= rc["old_days"]:
        out.append("old listing")
    if r.get("class") == "likely-evergreen":
        out.append("always-open listing")
    if job.get("closing_passed"):
        out.append(f"its closing date has passed ({job['closing_passed']})")
    return out


# a closing date the posting itself states (career-ops closing-soon.mjs reads the same from notes):
# 2026-11-02, 2,436 software rows 9 state one, 6 passed while the job search still lists them open; 2,046 rows
# of 6 fields 18, 3 passed
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
CLOSES = re.compile(
    r"\b(?:clos(?:es|ing)(?: date)?|deadline(?: to apply| for applications?)?|apply by|expected to close|"
    r"applications?(?: will be| are| being)*(?: accepted)?(?: through| until| by| close| closes| due)|"
    r"accepted (?:through|until)|posting (?:closes|end date|expires)|open until)\b[^.\n]{0,30}?"
    rf"(?:(20\d\d)-(\d\d)-(\d\d)|\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(20\d\d))?|\b(\d{{1,2}})/(\d{{1,2}})/(20\d\d))", re.I)
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def closing_date(job: dict) -> date | None:
    """The date the posting says applications close. No year given: read against when it was first seen,
    a date over 60 days before that being next year's. MM/DD only when it can't be DD/MM (career-ops).
    "Open until at least" is a floor, no close."""
    if not (m := CLOSES.search(TAG.sub(" ", job.get("description") or ""))) or "at least" in m[0].lower():
        return None
    seen = (job.get("first_fetched_at") or job.get("posted_at") or "")[:10]
    try:
        if m[1]:
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m[9]:
            month, day = int(m[7]), int(m[8])
            return date(int(m[9]), month, day) if day > 12 or month == day else None
        month, day = MONTHS[m[4][:3].lower()], int(m[5])
        if m[6]:
            return date(int(m[6]), month, day)
        if not seen:
            return None
        when = date(int(seen[:4]), month, day)
        return when.replace(year=when.year + 1) if (date.fromisoformat(seen) - when).days > 60 else when
    except ValueError:
        return None


def title_type(job: dict) -> str | None:
    """Employment type the title itself names, or None."""
    title = job.get("title") or ""
    return next((kind for kind, rx in TITLE_TYPES if rx.search(title)), None)


def early_career(job: dict) -> bool:
    return job.get("seniority") in ("intern", "junior") or bool(words(EARLY_CAREER).search(job.get("title") or ""))


def job_type(job: dict) -> str | None:
    """Type as the title says it, else the job search's tag."""
    return title_type(job) or job.get("employment_type")


def below_leader(title: str) -> bool:
    """An individual-contributor or support title, for someone who leads: "HR Generalist", "People
    Operations Coordinator", "Executive Assistant to the CHRO" - never "Assistant Director of HR",
    "Associate Director", "Lead Generalist"."""
    return bool(words(SUPPORT_ALWAYS).search(title)) or bool(words(_SUPPORT).search(title)) and not words(LEADS).search(title)


def first_rung(title: str) -> bool:
    """"Security Analyst I", "Tier 1 SOC Analyst" - not "Sr. Engineer I", "Analyst II", "IAT Level I"."""
    return bool(FIRST_RUNG.search(DOD_LEVEL_IN_TITLE.sub(" ", title))) and not words(rf"senior|sr|principal|lead|staff|manager|{_TOP}|{LEADS}").search(title)


def mismatches(job: dict, rc: dict) -> list[str]:
    out = []
    level = rc.get("career_level") or ""
    above, below = LEVEL_MISMATCH.get(level, (None, None))
    title = job.get("title") or ""
    if above and words(above).search(ENTRY_TITLE_KEEP.sub(" ", title) if level in ("entry", "mid") else title):
        out.append("title above your level")
    if below and words(below).search(title) or level == "leader" and below_leader(title) \
            or level in ("senior", "leader") and first_rung(title):
        out.append("title below your level")
    wanted, kind = rc.get("employment_types") or [], job_type(job)
    # an intern title below a mid-level user's level already says it: one doubt, not two
    if wanted and kind and kind not in wanted and "title below your level" not in out:
        human = lambda t: t.replace("_", " ")
        out.append(f"{human(kind)}, you asked {' or '.join(map(human, wanted))}")
    # internships only: the job search tags ordinary jobs intern too - 117 of 442 intern-tagged
    # business rows (2026-10-08), 8 of a student's top 15; none whose posting called it an
    # internship but 2 SkillBridge (service members). Title naming none => sorted lower, never hidden
    elif wanted and set(wanted) <= {"internship", "fellowship"} and kind in (None, *wanted) \
            and not title_type(job) and not words(rf"{EARLY_CAREER}|{STUDENT_PROGRAM}").search(title):
        out.append("title doesn't say internship")
    # another kind of software work than theirs (front-end user, back-end title): one reason, sorted lower
    return (out + software.mismatch(job, rc.get("software_kinds")) + avoided(job, rc.get("avoid_skills"))
            + engineer_asked(job, rc.get("engineer_background")))


# a name another one starts with, written apart: "Java Script" is JavaScript
SPELLED_APART = {"java": "script"}


def skill_named(skill: str) -> re.Pattern:
    """The skill as a whole name: "Java" never inside "JavaScript" or "Java Script", "C" never in "C++" or "C#"."""
    apart = rf"|[\s-]?{SPELLED_APART[skill.lower()]}" if skill.lower() in SPELLED_APART else ""
    return re.compile(rf"(?<![\w+#.]){re.escape(skill)}(?![\w+#]{apart})", re.I)


# a line offering a choice: "Python, Node.js, or Java", "at least one of Python, Java or Go", "(e.g. Rust, Java)"
CHOICE = re.compile(r"(?i)\bor\b|\bat least one\b|\bone or more\b|\bany of\b|\be\.g\.|\bsuch as\b|\blike\b|\bsimilar\b|\betc\b")


def title_avoided(job: dict, skills: list[str] | None) -> str | None:
    """The skill they'd rather not work in (rank.avoid_skills) that the title names: the job is that work, so
    it goes after every other job - one demerit left "Java Full Stack Developer" at #7 and #8 of a React
    user's remote list (2026-11-03, 9 of 11 asks met by word overlap, $128k-173k, posted today). Never hidden.
    A name of two letters or less never counts: "Go-to-Market Engineer" isn't Go."""
    title = job.get("title") or ""
    return next((s for s in skills or [] if len(s) > 2 and skill_named(s).search(title)), None)


def avoided(job: dict, skills: list[str] | None) -> list[str]:
    """One reason when the job asks a skill they'd rather not work in (rank.avoid_skills): its title naming it,
    a required line
    naming it, wishes cut ("Java a plus" asks nothing) and never one offering a choice - or, no required
    lines, the job search's skill tags. A name of two letters or less ("Go", "R") is read off the tags
    only: "go to market" isn't Go. 2026-10-12, a front-end list, Java: 31 of 161 open jobs flagged, 17 of
    them only on a choice ("Python, Node.js, or Java") - those cut; no JavaScript line ever read as Java."""
    if not skills:
        return []
    if named := title_avoided(job, skills):
        return [f"title says {named}"]
    import best  # imports this module
    listed = required_lines(job)
    lines = [a for t in listed if (a := best.asked(t)) and not CHOICE.search(a)]
    tags = {t.lower() for t in job.get("skills") or []}
    for s in skills:
        if listed and len(s) > 2:
            if any(skill_named(s).search(t) for t in lines):
                return [f"asks {s}"]
        elif s.lower() in tags:
            return [f"lists {s}"]
    return []


# a required line asking for the background of someone who built the systems, not led them: worked as an
# engineer, codes, or deep technical / engineering depth. For rank.engineer_background false - a project /
# program manager who leads technical work at a high level. Managing software development ("5+ years
# managing software development projects") never counts; a line saying no code is needed never does.
ENGINEER_ASK = re.compile(
    r"(?i)\b(?:experience|years|background|career|time)\s+(?:working\s+)?as\s+an?\s+(?:[\w/-]+\s+){0,3}?"
    r"(?:engineers?|developers?|programmers?|data scientists?|software architects?)\b"
    r"|\b(?:software|hands[- ]on|technical) (?:engineering|development|developer) (?:background|experience)\b"
    r"|\b(?:prior|previous|hands[- ]on) (?:software |firmware |technical )?(?:engineering|development)(?: or test)?"
    r" (?:experience|background|role)"
    r"|\b\d+\+?\s*(?:-\s*\d+\+?\s*)?years? (?:of )?(?:professional |hands[- ]on )?(?:software|firmware) (?:development|engineering)"
    r"(?! (?:projects?|programs?|teams?|lifecycle|life cycle|methodolog\w*|processe?s?))\b"
    r"|\b(?:coding|programming|scripting) (?:skills?|experience|ability|background|proficiency)\b"
    r"|\b(?:write|read|reading|writing) (?:production |a )?code(?:base)?\b|\bhands[- ]on (?:coding|programming)\b"
    r"|\bproficien\w* (?:in|with) (?:\w+ ){0,2}(?:python|java|c\+\+|golang|javascript|typescript|scala|rust)\b"
    r"|\b(?:deep|strong|solid|significant) (?:technical|engineering) (?:background|depth|expertise|foundation|acumen)\b"
    r"|\bengineering background\b|(?<!enough )(?<!sufficient )\btechnical depth\b"
    r"|\bbackground in (?:software|computer|electrical|mechanical|systems|network) engineering\b")
NO_CODE = re.compile(r"(?i)\bno (?:coding|programming)\b|\bwithout (?:writing|write) code|"
                     r"\b(?:do not|don't|won't|will not|doesn't|does not) (?:need|have|require) (?:you )?to (?:write )?code|"
                     r"\b(?:coding|programming) (?:is )?not required|"
                     # a door a high-level manager can walk through: "Strong technical background or proven
                     # ability to engage in technical discussions"
                     r"\bor (?:a )?(?:proven |demonstrated )?(?:ability|experience) (?:to )?(?:engage|work|partner)")


def engineer_asked(job: dict, background: bool | None) -> list[str]:
    """One reason when they said they never worked as an engineer (rank.engineer_background false) and a
    required line asks that background - wishes cut ("C++ a plus" asks nothing). Sorted lower, never hidden:
    most TPM postings ask a CS degree "or equivalent", which this never reads (docs/jobs/freehire.md)."""
    if background is not False:
        return []
    import best  # imports this module
    lines = [a for t in required_lines(job) if (a := best.asked(t)) and not NO_CODE.search(a)]
    return ["asks an engineer's background"] if any(ENGINEER_ASK.search(t) for t in lines) else []


def required_lines(job: dict) -> list[str]:
    return [r["text"] for r in (job.get("enrichment") or {}).get("requirements") or [] if r.get("priority") == "required"]


def asks_beyond(job: dict, config: dict, graduation: str | None, today, credentials: str | None = None) -> list[str]:
    """What a posting's own required lines ask that the user clearly lacks: 3+ years (entry level
    only), a graduation window theirs misses, a licence or certification their resume details never
    name ("asks Series 24" - compliance, finance and nursing posts ask these outright; one held from
    an either/or list answers it; one their resume says lapsed is "not current"), an active clearance above
    the one their resume shows ("asks an active TS/SCI clearance, your resume shows a Secret clearance").
    Sorted lower, never hidden. A credential is counted once per posting: "Active CPA license" + "CPA
    required" say it once, "Series 7 required" folds into "Series 7 and Series 63 required"."""
    from resume import knockout, posting_years  # light: the posting's text only
    out = []
    if credentials is not None:
        out += [f"asks {said}, {knockout.missing_words(missing, credentials)}"
                for missing, said in credential_asks(job, credentials)]
        # an active clearance at a level (or a polygraph) their resume doesn't show - once per job. Not for one
        # who can't hold any: the clearance demerit already says it
        if can_hold_clearance(config) is not False and \
                (short := next(filter(None, (knockout.clearance_short(t, credentials) for t in required_lines(job))), None)):
            out.append(f"asks {short[0]}, {short[1]}")
    if config["rank"].get("career_level") == "entry":
        asked = [y for t in required_lines(job) if (y := knockout.years_asked(t)) is not None]
        if not asked and (said := posting_years.asked(job.get("description"))):
            asked = [said]
        if asked and max(asked) >= ENTRY_MAX_YEARS:
            out.append(f"asks {max(asked)}+ years")
    reqs = (job.get("enrichment") or {}).get("requirements") or []
    if hit := knockout.graduation_asked({"requirements": reqs}, graduation, today):
        out.append(f"asks graduating {hit[0]}; yours {knockout.window_label(graduation_span(graduation, today))}")
    return out


def credential_asks(job: dict, credentials: str) -> list[tuple[list[str], str]]:
    """Each distinct set of credentials the required lines ask that their resume lacks, w/ its wording,
    once per posting. One verdict told on several lines counts once (2026-10-10: three CPA lines were
    -0.45 and said three times): a set asked whole inside another drops ("Series 7" in "Series 7 and
    Series 63"); an either/or set drops when getting another ask's credential would answer it."""
    from resume import knockout
    asks = {}  # (missing set, any one answers it) -> (missing, wording), first line first
    for t in required_lines(job):
        if missing := knockout.credentials_missing(t, credentials):
            any_one = len(missing) > 1 and knockout.credentials_asked(t)[2]
            asks.setdefault((frozenset(missing), any_one), (missing, knockout.credential_words(missing, t)))

    def covered(ask, other):
        (names, any_one), (others, other_any) = ask, other
        if any_one:  # a menu: answered by another ask's credential, or by any one of a smaller menu
            return other_any and others < names or not other_any and bool(others & names)
        return not other_any and names < others
    return [said for ask, said in asks.items() if not any(covered(ask, other) for other in asks)]


GAP_KINDS = (("credential", "Licences and certifications"), ("tool", "Named tools"), ("years", "Years of experience"),
             ("degree", "Degrees"), ("language", "Languages"))


def job_gaps(job: dict, facts: dict) -> set[tuple[str, str]]:
    """What a posting's required lines ask that the resume doesn't show, as (kind, wording): a licence or
    certification, a named tool, years, a degree, a language. Each once per job. Asks no resume answers
    (a trait, work permit, age) are never a gap: best.backed says None for them."""
    import best  # imports this module
    from resume import knockout
    out = {("credential", said) for _, said in credential_asks(job, facts["credentials"])}
    most = 0
    for text in map(best.asked, required_lines(job)):
        if not text or best.backed(text, facts) is not False:
            continue
        if knockout.credentials_missing(text, facts["credentials"]):
            continue  # said above, folded
        years = knockout.years_asked(text)
        if years is not None and (facts.get("years") or 0) < years:
            most = max(most, years)  # one years ask per job: the longest; only when the resume falls short
        elif degree := knockout.degree_asked(text):
            out.add(("degree", degree))
        elif asked := best.languages(text) - {"english"}:
            out.add(("language", " and ".join(sorted(a.title() for a in asked))))
        else:
            for name in best.named(text):
                if name and not any(best.forms(t) & facts["stems"] for t in name):
                    out.add(("tool", " ".join(w.upper() if len(w) < 4 else w.title() for w in name)))
    if most:
        out.add(("years", f"{most}+ years"))
    return out


def gaps_report(jobs: list[dict], sent_off: list[dict], facts: dict, limit: int) -> list[str]:
    """Plain lines: per kind, each unbacked ask w/ how many of the open jobs carry it (once per job)."""
    lines = []
    found = {j["public_slug"]: job_gaps(j, facts) for j in jobs}
    total = len(jobs)
    counts = {}
    for gs in found.values():
        for g in gs:
            counts[g] = counts.get(g, 0) + 1
    for kind, heading in GAP_KINDS:
        rows = sorted(((n, w) for (k, w), n in counts.items() if k == kind), key=lambda r: (-r[0], r[1]))[:limit]
        if rows:
            lines.append(f"{heading}:")
            lines += [f"  {w} - {n} of {total} open jobs ask it; not on your resume." for n, w in rows]
    if not lines:
        lines.append(f"Nothing the open jobs ask is missing from your resume ({total} open jobs read).")
    if sent_off:
        lines.append(f"Jobs you chose not to send ({len(sent_off)}):")
        for j in sent_off:
            missing = sorted(w for _, w in job_gaps(j, facts))
            lines.append(f"  {j['title']} | {j['company']}: " + (", ".join(missing) or "no missing ask found"))
    if total < 20:
        lines.append(f"Only {total} open jobs: small numbers, read the counts as rough.")
    return lines


OTHER_MATCH = 0.6  # share of required asks backed
OTHER_FIT = 0.34   # title words found in the resume: at or under = a title they don't use


def other_titles(jobs: list[dict], config: dict, facts: dict, limit: int = 5) -> list[dict]:
    """Titles in the local list the resume backs but never uses: high match, low title fit. Never one with a
    level mismatch (a level 2+ rungs above theirs, a seniority demerit) or a required licence / certification
    / clearance they lack. Grouped by title: {title, count, backing, match}, most jobs first, top `limit`."""
    import best  # imports this module
    from resume import knockout
    rc = config["rank"]
    groups = {}
    for j in jobs:
        share, _ = best.match(j, facts)
        if share < OTHER_MATCH or best.title_fit(j, facts) > OTHER_FIT:
            continue
        if mismatches(j, rc) or best.above_level(j, config, facts) or credential_asks(j, facts["credentials"]):
            continue
        if any(knockout.clearance_short(t, facts["credentials"]) for t in required_lines(j)):
            continue
        line = next(filter(None, (best.backing(t, facts) for t in best.required(j))), None)
        if line is None:
            continue
        g = groups.setdefault(norm(re.sub(r"\(.*?\)", " ", j.get("title") or "")),
                              {"title": j["title"], "count": 0, "backing": line, "match": share})
        g["count"] += 1
        g["match"] = max(g["match"], share)
    return sorted(groups.values(), key=lambda g: (-g["count"], -g["match"], g["title"]))[:limit]


def other_titles_report(jobs: list[dict], config: dict, facts: dict, limit: int = 5) -> list[str]:
    found = other_titles(jobs, config, facts, limit)
    if not found:
        return [f"No other titles stand out: nothing among {len(jobs)} open jobs reads as backed by your resume"
                " under a title you don't use, within your level."]
    lines = ["Other titles your resume backs (within your level, no licence you lack):"]
    for g in found:
        lines.append(f"  {g['title']} - {g['count']} open job{'s' if g['count'] != 1 else ''} here; your resume: {g['backing']}")
    if len(jobs) < 20:
        lines.append(f"Only {len(jobs)} open jobs: small numbers, read the counts as rough.")
    return lines


def graduation_span(graduation: str, today) -> tuple[int, int]:
    from resume import schema
    return schema.month_index(graduation, today), schema.month_index(graduation, today, end=True)


def resume_credentials(config: dict) -> str | None:
    """Their resume details as text a credential is looked for in; none yet or unreadable => None
    (nothing to compare: no job is told it asks something they lack)."""
    from resume import knockout, schema
    try:
        return knockout.credential_text(schema.load(cfg.resume_path(config, "master")))
    except (OSError, ValueError, KeyError):
        return None


def student_graduation(config: dict, today) -> str | None:
    """Their graduation as internship and new-grad windows are read against: a degree in
    progress, or one finished in the last GRADUATION_RECENT_MONTHS, its year not hidden. Read off
    their resume details; none yet or unreadable => None."""
    from resume import schema
    try:
        master = schema.load(cfg.resume_path(config, "master"))
    except (OSError, ValueError, KeyError):
        return None
    when = schema.graduation(master, today)
    school = next((s for s in master.get("education") or [] if s.get("end") == when), {})
    if not when or school.get("hide_year"):
        return None
    now = schema.month_index(schema.PRESENT, today)
    recent = schema.in_progress(school, today) or now - schema.month_index(when, today, end=True) <= GRADUATION_RECENT_MONTHS
    return when if recent else None


# the posting saying it won't sponsor, the job search's tag empty: career-ops scan.mjs DEFAULT_VISA_NEGATIVE.
# 2026-11-02, 2,436 open rows, 2,120 w/ no tag: 65 more on top of 211 tagged, 30 of 30 sampled read right - "with
# or without sponsorship" (an employer's eligibility line) read out
NO_SPONSOR = re.compile(r"(?<!with or )(?<!and )\bwithout (?:\w+ )?sponsorship\b|\bno (?:visa )?sponsorship\b|"
                        r"\b(?:unable|not able) to (?:provide )?sponsor\b|\b(?:can ?not|can't|do not|does not|don't|doesn't|will not|won't)"
                        r" (?:be able to )?(?:offer |provide )?(?:visa )?sponsor(?:ship)?\b|"
                        r"\bnot (?:offer|provide) (?:visa )?sponsorship\b|\bsponsorship (?:is )?not available\b|"
                        r"\bpermanent residents only\b", re.I)


def sponsorship(job: dict, config: dict) -> list[str]:
    """User needs a visa sponsor and freehire marks this job as never sponsoring, or the posting says it
    won't. A weak label (docs/jobs/freehire.md #Visa sponsorship): demoted like a mismatch, never hidden."""
    wa = config.get("work_authorization") or {}
    tagged = (job.get("enrichment") or {}).get("visa_sponsorship")
    if not (wa.get("needs_sponsorship") and (tagged is False or tagged is None and NO_SPONSOR.search(TAG.sub(" ", job.get("description") or "")))):
        return []
    # CPT and OPT need no employer sponsorship: an internship saying "no sponsorship" may still take them
    return ["says no visa sponsorship - CPT or OPT may still work, read the posting"] if wa.get("student_visa") \
        else ["says no visa sponsorship"]


def clearance(job: dict) -> list[str]:
    """Job asks for a US security clearance (the job search's own flag: Secret, TS/SCI,
    polygraph...; 45,763 US jobs 2026-10-01), or a required line does where the flag is missing (10 of
    549 senior security postings asking one, 2026-10-09). Named on every such job, so a user can see it."""
    from resume import knockout  # light: the posting's lines only
    if job.get("requires_clearance") or any(knockout.SECURITY_CLEARANCE.search(t) and not knockout.CLEARANCE_WISH.search(t)
                                            for t in required_lines(job)):
        return ["needs a security clearance"]
    return []


# What a posting says about its employer, named on the job when the user asked for that kind
# (`rank.posting_says`, set after a values / workplace note). Never hides, never sorts lower: a
# preference, not a fit. Employer's own words only - never a stance looked up elsewhere.
# 2026-10-06, 1,091 US postings (11 categories, 30 days): faith 7 rows / 7 employers, all religious
# schools, dioceses, a church university; defense 41 rows / 8 employers, 0 false ("national
# security" left out: an energy association's goals; 2 defense employers said only that). Politics measured + declined: "advocacy",
# "progressive" matched patient care and legal aid, no party stance (app/docs/about-me.md).
_NONPROFIT = r"(?:non-?profit|not-for-profit|not for profit|501\s*\(\s*c\s*\)\s*\(?\s*3\s*\)?)"
POSTING_SAYS = {
    "faith": ("religious employer", re.compile(
        r"\b(faith[- ]based|christ[- ]centered|catholic|lutheran|baptist|methodist|presbyterian|episcopal|"
        r"(arch)?diocese|ministr(?:y|ies)|jewish (?:community|federation|day school)|islamic (?:school|center|relief)|"
        r"christian (?:school|academy|university|college|ministry|ministries|values|faith|organization|mission|worldview))\b",
        re.I)),
    "defense": ("defense or military work", re.compile(
        r"\b(defen[cs]e (?:technology|technologies|contractor|industry|industrial base|systems|company|programs?)|"
        r"department of (?:defense|war)|DoD|munitions|missiles?|weapons? systems?|warfighters?|"
        r"military (?:capabilities|customers|programs?|systems|applications|contracts?))\b", re.I)),
    # the employer calling itself one ("X is a nonprofit", "X, a 501(c)(3)", "we are a ... not-for-profit"),
    # never an ask ("nonprofit experience preferred") or a client ("clients run ... a large nonprofit")
    "nonprofit": ("nonprofit employer", re.compile(
        rf"\b(?:is|are|as|become|became)\s+(?:a|an|the|one of the)\s+(?:[\w,'’&-]+\s+){{0,6}}?{_NONPROFIT}|"
        rf"(?-i:[A-Z][\w.&'’-]*)\s*,\s+(?:a|an)\s+(?:[\w'’&-]+\s+){{0,4}}?{_NONPROFIT}|"
        rf"\b(?:we are|we're)\s+(?:a|an)?\s*(?:[\w,'’&-]+\s+){{0,5}}?{_NONPROFIT}", re.I)),
}
TAG = re.compile(r"<[^>]+>")


def posting_says(job: dict, rc: dict) -> list[str]:
    """Named in the posting's own words; a nonprofit also when the job search's company record
    calls it one (companies.nonprofit - 3x the employers the text names, about 1 in 7 a misfile:
    two recruiting firms in 20) - said as the record's word, not the posting's."""
    text, wanted = TAG.sub(" ", job.get("description") or ""), rc.get("posting_says") or []
    out = [f"posting says: {words}" for kind, (words, rx) in POSTING_SAYS.items() if kind in wanted and rx.search(text)]
    # a staffing firm filed as a nonprofit: 2 of 20 such records (2026-10-09)
    if "nonprofit" in wanted and job.get("company_nonprofit") and not job.get("company_staffing") \
            and not any("nonprofit" in o for o in out):
        out.append("listed as a nonprofit employer")
    return out


# A staffing firm posting a job it fills for another company: the user meets the firm first, the
# employer is often unnamed. Project / program manager users, 2026-10: "too many recruiter postings".
# 2026-10-13, newest 300 US rows per title (30 days): IT project manager 95 from Adzuna, nearly all
# staffing firms; technical project / program manager 46; project manager 25; program manager 11.
# Employers' own hiring systems (Greenhouse, Workday ...) carry almost none. Three signals, any one:
# the job search's company record (companies.staffing - most of them), a name saying so, contract
# terms only a third party writes. Docs: app/docs/jobs/freehire.md #Staffing firms
STAFFING_NAME = re.compile(r"staffing|recruit(?:ing|ment|ments|ers)?\b|personnel|placements?\b|manpower|\btalent", re.I)
# a name written as one word (recruitingfromscratch, decircletalentpartner): no word edge to find,
# 3 of 3 such names in a React search staffing firms, 2026-10-27
STAFFING_ONE_WORD = re.compile(r"recruit|talent", re.I)
# a hiring system's host in the name (murphysfamilystaffing.zohorecruit.com): its word is no sign
ATS_HOST = re.compile(r"\.(?:zohorecruit|recruitee|smartrecruiters)\.\w+.*$", re.I)
# C2C / corp-to-corp / "on W2" / "W2 contract": 32 of 1,502 rows above, 25 of their firms already on
# record, the other 7 staffing firms read by hand. "No C2C" is an employer turning third parties away
# One employer the poster won't name - "Our client is a seed-stage AI company", "on behalf of our
# client", a rewrite opening "About the Role Join an early-stage ... team" (Clera, True Talent): 2026-10-27,
# 2,509 rows of a React search 97 hits, 71 firms on record, the rest recruiters or outsourcers read by
# hand; 2,400 newest US rows (PM, consultant, analyst, software) 17, all placing at another company.
# Plain "our client" stays out (a contractor's own "our clients", Accenture Federal) and so does
# "our client is the ..." (a government agency). 2026-10-29, React list, 114 staffing rows: + "one of
# our clients", "join our client", "our client is revolutionizing", "About the Company Our client",
# "Join a small, early-stage ... team" - 7 more, each read by hand; "our clients" (a firm's own
# work), "on behalf of its client, Altimetrik" (named) stay out
UNNAMED_EMPLOYER = re.compile(r"\bour\s+(?:[\w-]+\s+){0,2}client,?\s+(?:is\s+)?(?:an?|looking|seeking|hiring|searching|building)\b"
                              r"|\babout\s+(?:our|the)\s+client\b|\bon\s+behalf\s+of\s+(?:our|a|one\s+of\s+our)\s+(?:[\w-]+\s+)?clients?\b"
                              r"|^\s*About the Role\s+Join\s+an?\s+(?:[\w,-]+\s+){0,5}(?:team|company|startup)\b"
                              r"|\bone\s+of\s+our\s+(?:[\w-]+\s+)?clients\b|\bjoin\s+our\s+client\b"
                              r"|\bour\s+client\s+is\s+\w+ing\b|\bAbout the Company\s+Our client\b", re.I)
STAFFING_TEXT = re.compile(r"(?<!\bno )(?<!\bnot )(?<!\bnot a )\b(?:C2C|corp[- ]to[- ]corp)\b"
                           r"|\b(?:on|only) W-?2\b|\bW-?2 (?:contract|role|only|position|hourly)\b"
                           r"|" + UNNAMED_EMPLOYER.pattern, re.I)


def staffing_firm(job: dict) -> bool:
    """Posted by a staffing firm: its company record says so, its name does, its contract terms, or
    an employer it won't name."""
    name = ATS_HOST.sub("", job.get("company") or "").strip()
    return bool(job.get("company_staffing")) or bool(STAFFING_NAME.search(name)) \
        or (" " not in name and bool(STAFFING_ONE_WORD.search(name))) \
        or bool(STAFFING_TEXT.search(TAG.sub(" ", job.get("description") or "")))


# A firm that won't say who it hires for sorts below one that does: user 2026-10-29, "keep legit,
# only way is through them" - sorted lower, never hidden unasked (pay + their other settings still
# hide). Unnamed is no sign of a fake: a firm keeps its client back for its fee or the client's
# wish, often names it on the first call. React list 2026-10-29: 61 of 116 staffing rows; many of
# the rest just as vague ("a high-growth NYC startup")
def unnamed_employer(job: dict) -> bool:
    """A staffing firm's posting that says it won't name the employer ("Our client is a ...")."""
    return staffing_firm(job) and bool(UNNAMED_EMPLOYER.search(TAG.sub(" ", job.get("description") or "")))


def staffing_named(job: dict) -> list[str]:
    """What a job says about who posted it: a staffing firm, and whether it names the employer."""
    return (["staffing firm"] + (["employer not named"] if unnamed_employer(job) else [])) if staffing_firm(job) else []


def staffing(job: dict, rc: dict) -> list[str]:
    """Named on every such job, so the user sees who posted it; sorts lower unless they keep them
    (rank.staffing: keep) - one not naming the employer lower still. blocklist.staffing hides them."""
    return staffing_named(job) if rc.get("staffing", "lower") == "lower" else []


def can_hold_clearance(config: dict) -> bool | None:
    """Setup's answer; else US clearances go to citizens only, so "neither citizen nor green card"
    settles it. A green card alone doesn't - asked, never guessed."""
    wa = config.get("work_authorization") or {}
    if wa.get("can_hold_clearance") is not None:
        return wa["can_hold_clearance"]
    return False if wa.get("citizen_or_permanent_resident") is False else None


def stale_for(job: dict, rc: dict, now: datetime) -> int | None:
    """Days since any fetch returned it, when past rank.stale_days - likely filled
    (close_missing only sees its fetch window). Demoted, not hidden: may still be open."""
    if not job.get("fetched_at"):
        return None
    days = (now - datetime.strptime(job["fetched_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)).days
    return days if days > rc["stale_days"] else None


def link_dead(job: dict, rc: dict, now: datetime) -> int | None:
    """Days since first seen, when past rank.link_days for its job board - that board's link stops
    working while the job search still lists the job open (WhatJobs: within about a week)."""
    limit = next((days for board, days in (rc.get("link_days") or {}).items() if board_in(job, [board])), None)
    if limit is None or not job.get("first_fetched_at"):
        return None
    days = (now - datetime.strptime(job["first_fetched_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)).days
    return days if days > limit else None


def dedupe_key(job: dict) -> tuple[str, str, str]:
    where = "remote" if job.get("work_mode") == "remote" else norm(next(iter(job.get("cities") or []), job.get("location")))
    return norm_company(job.get("company") or job.get("company_slug")), norm(job.get("title")), where


def collapse(jobs: list[dict]) -> list[dict]:
    """One row per (company, title, place): a live copy over a stale one, then the copy with
    pay, the employer's own over a job board's (4 of 4 mixed groups kept the board's, 2026-11-02),
    else the earliest seen.
    Kept row carries `duplicates` (other slugs) and `seen` (any copy already notified)."""
    groups = defaultdict(list)
    for j in jobs:
        groups[dedupe_key(j)].append(j)
    kept = []
    for group in groups.values():
        group.sort(key=lambda j: (bool(j.get("stale")), not has_salary(j), board_copy(j),
                                  j.get("first_fetched_at") or j.get("posted_at") or ""))
        best = dict(group[0], duplicates=[j["public_slug"] for j in group[1:]],
                    seen=any(j.get("alerted_at") for j in group))
        kept.append(best)
    return kept


def unaged(jobs: list[dict], config: dict, now: datetime) -> list[dict]:
    """Rows past the blocklist + cities, marked stale / link dead: what the age cutoff reads."""
    rc = config["rank"]

    def marked(j: dict) -> dict:
        dead = link_dead(j, rc, now)
        return dict(j, stale=stale_for(j, rc, now) or dead, link_dead=dead)

    return [marked(j) for j in jobs if not blocked(j, config["blocklist"]) and not far(j, config)]


CLOSES_SOON = 14  # days


def day_words(when: date) -> str:
    return f"{when:%b} {when.day}"


def closing(job: dict, now: datetime) -> dict:
    """What a job's why says about the closing date its posting states: passed (a doubt), or soon."""
    when = closing_date(job)
    if not when:
        return {}
    return {"closing_passed": day_words(when)} if when < now.date() else {"closes": when.isoformat()}


def closes_words(job: dict, now: datetime) -> str:
    """Said only when close: a closing date further off changes nothing they'd do today."""
    when = date.fromisoformat(job["closes"]) if job.get("closes") else None
    return f"closes {day_words(when)}" if when and (when - now.date()).days <= CLOSES_SOON else ""


def rank(jobs: list[dict], config: dict, now: datetime | None = None) -> list[dict]:
    rc = config["rank"]
    tiers = {t: i for i, t in enumerate(cfg.tier_order(config))}
    now = now or datetime.now(timezone.utc)
    base = unaged(jobs, config, now)
    limits = age_limits(collapse(base), rc, now)
    kept = pay_filter(collapse([j for j in base if not too_old(j, limits.get(list_of(j)), now)]), rc, now)
    # read once per list, kept on each row: the sort key, its reasons and best's demerits all read it
    graduation, credentials = student_graduation(config, now.date()), resume_credentials(config)
    kept = [dict(j, beyond=asks_beyond(j, config, graduation, now.date(), credentials), **closing(j, now)) for j in kept]
    # Order, most decisive first:
    # tier - user's own where-first choice;
    # stale - no fetch returned it in rank.stale_days: probably filled, so below every live row,
    #   yet shown - hiding an open job costs a chance, showing a closed one costs a click;
    # title naming a skill they avoid - that work is the job, so below any job that isn't;
    # demerits - likely ghost / wrong level / wrong hours / no sponsor for a user who needs one /
    #   a clearance the user can't hold / a required licence their resume never names:
    #   a trustworthy fitting job beats any pay;
    # pay floor - user's stated minimum (top of range, so a range spanning it counts);
    # pay - a fact about this job, so it outranks employer lists;
    # collections - employer lists, mostly tech-only, so they only order rows pay can't
    #   (no salary listed - most rows outside tech);
    # recency - days since freehire first saw it (see age), a weak signal, last.
    kept.sort(key=lambda j: age(j, now) if age(j, now) is not None else 1 << 30)
    kept.sort(key=lambda j: (
        tiers.get(j["tier"], len(tiers)),
        bool(j["stale"]),
        bool(title_avoided(j, rc.get("avoid_skills"))),
        # ghost reasons are one verdict told several ways (likely-evergreen = two of old,
        # reposted, many copies open, "always hiring" text), so they count once
        demerits(j, config),
        not meets_floor(j, rc["salary_floor_usd"]),
        -(annual_usd(j) or 0),
        not collections_hit(j, rc["boost_collections"]),
    ))
    return kept


def demerits(job: dict, config: dict) -> int:
    """How many reasons sort a job lower: likely ghost (once), level/hours mismatch, no sponsor, a
    clearance they can't hold, what asks_beyond names, a staffing firm, a title they already acted on
    at this employer (best.acted). rank.rank and best both."""
    rc = config["rank"]
    return (bool(doubts(job, rc)) + len(mismatches(job, rc)) + len(job.get("beyond") or [])
            + len(sponsorship(job, config)) + (bool(clearance(job)) and can_hold_clearance(config) is False)
            + len(staffing(job, rc)) + bool(job.get("acted_role")))


def flags(job: dict, config: dict) -> list[str]:
    """The doubts and mismatches each job's reasons name, in the order rank.reasons and best say them."""
    rc = config["rank"]
    named = staffing_named(job)
    return (doubts(job, rc) + mismatches(job, rc) + (job.get("beyond") or []) + sponsorship(job, config)
            + clearance(job) + named + ([job["acted_role"]] if job.get("acted_role") else []))


def too_old(job: dict, limit: int | None, now: datetime) -> bool:
    """Age cutoff (age_limits): first seen more than limit days ago hides. Age unknown stays."""
    days = age(job, now)
    return limit is not None and days is not None and days > limit


def list_of(job: dict) -> str:
    """Which of Today's two lists: a remote job, else one near them (hybrid, on-site, not tagged)."""
    return "remote" if job.get("work_mode") == "remote" else "nearby"


def age_limits(jobs: list[dict], rc: dict, now: datetime) -> dict[str, int | None]:
    """Each list's age cutoff: rank.max_age_days, widened through age_widen_to (then none) while the
    list holds fewer than age_min_jobs live jobs the pay filter keeps - a thin search still fills
    up, a busy one stays fresh (owner 2026-10-27). Jobs already acted on (`acting`) and titles naming an
    avoided skill don't fill it: neither shows on a Today list. jobs = rows past every other filter, collapsed."""
    limit, want = rc.get("max_age_days"), rc.get("age_min_jobs") or 0
    if limit is None:
        return {}
    steps = [limit, *[d for d in rc.get("age_widen_to") or [] if d > limit], None] if want else [limit]
    ages = defaultdict(list)
    for j in jobs:
        if not j["stale"] and not j.get("acting") and not pay_hidden(j, rc) and not title_avoided(j, rc.get("avoid_skills")):
            ages[list_of(j)].append(age(j, now))
    return {k: next((s for s in steps if s is None or sum(d is None or d <= s for d in v) >= want), steps[-1])
            for k, v in {"remote": ages["remote"], "nearby": ages["nearby"]}.items()}


US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia", "PR": "Puerto Rico"}
# "Washington, DC", "Washington D.C.", "District of Columbia" - read before the state named Washington
DC_FORMS = re.compile(r"\bWashington,?\s*(?:D\.?\s?C\b\.?|District of Columbia)|\bD\.C\.|\bDC\b|District of Columbia", re.I)
STATE_CODE = re.compile(r"(?<![A-Za-z])([A-Z]{2})(?![A-Za-z])")
# longest first: "West Virginia" before "Virginia". Washington the state only after a comma
# ("Seattle, Washington", "United States, Washington, Redmond"); "Washington, United States" can't tell
STATE_NAME = re.compile(r"\b(" + "|".join(sorted((n for c, n in US_STATES.items() if c not in ("DC", "WA")),
                                                  key=len, reverse=True)) + r")\b|,\s*(Washington)\b", re.I)
NAME_STATE = {n.lower(): c for c, n in US_STATES.items()}


def states_named(location: str | None) -> set[str]:
    """US states a row's location names, as two-letter codes; none written => empty."""
    text = location or ""
    found = {"DC"} if DC_FORMS.search(text) else set()
    text = DC_FORMS.sub(" ", text)
    found |= {c for c in STATE_CODE.findall(text) if c in US_STATES}
    found |= {NAME_STATE[(a or b).lower()] for a, b in STATE_NAME.findall(text)}
    return found


def far(job: dict, config: dict) -> bool:
    """A city tier's row whose location names only states outside the tier's `states` (or only
    places outside the US): the job search's cities match by name alone - "Washington" brought
    Seattle and Redmond into a DC search, "Newark" more Newark CA than NJ (2026-10-08). Remote
    rows, and rows naming no state, stay: can't tell."""
    wanted = {s.upper() for p in config["passes"] if p["tier"] == job.get("tier") for s in p.get("states") or []}
    if not wanted or job.get("work_mode") == "remote":
        return False
    if named := states_named(job.get("location")):
        return not named & wanted
    countries = job.get("countries") or []
    return bool(countries) and "us" not in countries


def age(job: dict, now: datetime) -> int | None:
    """Days since freehire first saw it: reality.age_days, else posted_at - which is restamped
    on recrawl (reality.fake_freshness), so only a fallback. age_days is as of the fetch that
    stored it: a row no fetch returned since read "first seen 1d ago" 12 days on (2026-10-27,
    real list - mostly jobs the job search had closed), so the days since that fetch are added."""
    days = (job.get("reality") or {}).get("age_days")
    if days is not None and job.get("fetched_at"):
        fetched = datetime.strptime(job["fetched_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        days += max(0, (now - fetched).days)
    if days is None and job.get("posted_at"):
        days = (now - datetime.strptime(job["posted_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)).days
    return days


def age_label(job: dict, now: datetime) -> str:
    days = age(job, now)
    return "" if days is None else "first seen today" if days < 1 else f"first seen {days}d ago"


def added(job: dict, now: datetime) -> str:
    """Age that agrees w/ "new" (Today page, email): when the job reached their list (first
    fetch), not freehire's first sighting - that alone read "new" next to "first seen 66d ago"
    (real install). Posting's own age added only when POSTING_AGE_GAP+ days older."""
    since = job.get("first_fetched_at")
    listed = 0 if not since else max(0, (now - datetime.strptime(since, store.ISO).replace(tzinfo=timezone.utc)).days)
    out = "added to your list " + ("today" if listed < 1 else "1 day ago" if listed == 1 else f"{listed} days ago")
    posting = age(job, now)
    if posting is not None and posting - listed >= POSTING_AGE_GAP:
        out += f" · posting first seen {posting} days ago"
    return out


def reasons(job: dict, config: dict, now: datetime | None = None, when: str | None = None) -> str:
    """Why the row sits where it does, in plain words, most decisive first. when = the age words
    in place of age_label (Today page + email: added, when it reached the user's list)."""
    rc = config["rank"]
    place = "remote" if job.get("work_mode") == "remote" else next(iter(job.get("cities") or []), job.get("location") or "")
    hits = [COLLECTION_NAMES.get(c, c) for c in job.get("collections") or [] if c in rc["boost_collections"]]
    parts = [place, pay_words(job, rc), *hits,
             age_label(job, now or datetime.now(timezone.utc)) if when is None else when,
             closes_words(job, now or datetime.now(timezone.utc))]
    if 1 < reposts(job) < rc["repost_demote"]:
        parts.append(f"reposted {reposts(job)}x")
    parts += flags(job, config) + posting_says(job, rc)
    if job.get("link_dead"):
        parts.append(f"link likely dead - seen {job['link_dead']}d ago, this job board's links stop within a week")
    elif job.get("stale"):
        parts.append(f"may be closed - not seen in {job['stale']}d")
    return " · ".join(p for p in parts if p)


def would_hide(jobs: list[dict], phrase: str, blocklist: dict) -> list[dict]:
    """Rows a new title phrase would hide that nothing hides today."""
    probe = {"title_phrases": [phrase], "title_keep": blocklist.get("title_keep")}
    return [j for j in jobs if not blocked(j, blocklist) and blocked(j, probe)]


def would_hide_kind(jobs: list[dict], kind: str, blocklist: dict) -> list[dict]:
    """Rows hiding one more kind of software work would hide that nothing hides today."""
    probe = {"software_kinds": [*(blocklist.get("software_kinds") or []), kind]}
    return [j for j in jobs if not blocked(j, blocklist) and blocked(j, probe)]


def would_hide_level(jobs: list[dict], level: str, blocklist: dict) -> list[dict]:
    """Rows a blocklist.max_level would hide that nothing hides today."""
    probe = {"max_level": level, "title_keep": blocklist.get("title_keep")}
    return [j for j in jobs if not blocked(j, blocklist) and blocked(j, probe)]


def hidden_rule(job: dict, config: dict, now: datetime, limits: dict[str, int | None] | None = None) -> str | None:
    """The first setting that hides a row, in plain words; None = shown. Same tests as blocked(),
    too_old, far and pay_filter, one rule per row (first match). limits = age_limits of the list;
    None = max_age_days unwidened."""
    bl, rc = config["blocklist"], config["rank"]
    if norm_company(job.get("company")) in {norm_company(c) for c in bl.get("companies") or []} \
            or (job.get("company_slug") or "").lower() in {v.lower() for v in bl.get("companies") or []}:
        return "company hidden"
    if board_in(job, bl.get("sources")):
        return "source hidden"
    if (job.get("category") or "").lower() in {v.lower() for v in bl.get("categories") or []}:
        return "category hidden"
    if blocked(job, {"employment_types": bl.get("employment_types")}):
        return "job type hidden"
    if blocked(job, {"clearance": bl.get("clearance")}):
        return "clearance jobs hidden"
    if blocked(job, {"staffing": bl.get("staffing")}):
        return "staffing firms hidden"
    if blocked(job, {"software_kinds": bl.get("software_kinds")}):
        return "kind of software work hidden"
    if above_max_level(job.get("title") or "", bl):
        return "title above your highest level"
    if title_blocked(job.get("title") or "", bl):
        return "title phrase hidden"
    if too_old(job, rc.get("max_age_days") if limits is None else limits.get(list_of(job)), now):
        return "older than your age limit"
    if far(job, config):
        return "too far from your cities"
    why = pay_hidden(job, rc)
    return {"below": "under your pay floor", "unlisted": "no pay listed"}.get(why)


def hidden_report(jobs: list[dict], config: dict, now: datetime, days: int = 7, samples: int = 5) -> list[str]:
    """What the settings hid among jobs first listed in the last `days` days: count per rule +
    up to `samples` titles. Pay-floor rows the thin-week relax brought back are not counted."""
    recent = [j for j in jobs if (d := listed_days(j, now)) is not None and d < days]
    limits = age_limits(collapse(unaged(jobs, config, now)), config["rank"], now)
    by_rule = defaultdict(list)
    for j in recent:
        if rule := hidden_rule(j, config, now, limits):
            by_rule[rule].append(j)
    total = sum(len(v) for v in by_rule.values())
    out = [f"settings hid {total} of {len(recent)} jobs listed in the last {days} days"
           + ("" if total else " - nothing")]
    for rule, rows in sorted(by_rule.items(), key=lambda kv: -len(kv[1])):
        out.append(f"{rule}: {len(rows)}")
        out += [f"  {j['title']} | {j['company']}" for j in rows[:samples]]
    return out


def suspects(jobs: list[dict], min_categories: int) -> list[tuple[str, set[str]]]:
    cats = defaultdict(set)
    for j in jobs:
        if j.get("category"):
            cats[j["company_slug"]].add(j["category"])
    return sorted(((c, s) for c, s in cats.items() if len(s) >= min_categories), key=lambda cs: -len(cs[1]))


def row(job: dict, config: dict, now: datetime, why: str | None = None) -> str:
    """One printed line: job number first (same in every chat, email, Today page), link = the
    posting's real address, slug last."""
    new = "-" if job["seen"] else "NEW"
    return (f"#{job['num']:<4} {new:3} {job['tier']:6} {job['title'][:60]} | {job['company']}  "
            f"[{why or reasons(job, config, now)}]  {job['url']}  {job['public_slug']}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Print ranked open jobs")
    ap.add_argument("--db", help="override config db path")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--suspects", action="store_true", help="list companies spanning unrelated categories")
    ap.add_argument("--would-hide", metavar="PHRASE", help="count + sample titles a title phrase would hide")
    ap.add_argument("--would-hide-kind", metavar="KIND", choices=list(software.KINDS),
                    help="count + sample titles hiding one kind of software work would hide (software.KINDS)")
    ap.add_argument("--would-hide-level", metavar="LEVEL", choices=list(ABOVE_LEVEL),
                    help="count + sample titles above a highest level would hide (blocklist.max_level)")
    ap.add_argument("--staffing", action="store_true", help="count + sample open jobs posted by staffing firms")
    ap.add_argument("--pay-floor", metavar="PAY", help="count what a pay floor would hide - yearly (45000) or"
                    " hourly (22/hr) - all open + last 7 days, before the thin-week relax, to say before saving it")
    ap.add_argument("--hide-unlisted", action="store_true", help="with --pay-floor: no pay listed hides too")
    ap.add_argument("--best", action="store_true", help="Today page's 'Best to apply next' order: open jobs not"
                    " acted on, best fit for their resume first, then where and freshness (app/best.py)")
    ap.add_argument("--where", choices=["remote", "nearby"], help="with --best: one of Today's two lists"
                    " (remote jobs, or jobs near them), in its own order")
    ap.add_argument("--gaps", action="store_true", help="what open jobs ask that the resume doesn't show, counted"
                    " once per job by kind, plus jobs marked not sending (--limit = rows per kind)")
    ap.add_argument("--other-titles", action="store_true", help="titles in the list your resume backs but never"
                    " uses, never above your level or a licence you lack; --limit = titles (default 5 here)")
    ap.add_argument("--hidden", action="store_true", help="what your settings hid, per rule, count + sample"
                    " titles, among jobs first listed in the window")
    ap.add_argument("--days", type=int, default=7, help="with --hidden: window in days (default 7)")
    args = ap.parse_args()
    config = cfg.load()
    conn = store.connect(args.db or cfg.db_path(config))
    jobs = store.all_jobs(conn)
    if args.suspects:
        for company, categories in suspects(jobs, config["rank"]["suspect_min_categories"]):
            print(f"{company}: {', '.join(sorted(categories))}")
        return
    if args.hidden:
        print("\n".join(hidden_report(jobs, config, datetime.now(timezone.utc), args.days)))
        return
    if args.would_hide:
        hidden = would_hide(jobs, args.would_hide, config["blocklist"])
        print(f'"{args.would_hide}" would hide {len(hidden)} of {len(jobs)} open jobs')
        for j in hidden[:10]:
            print(f"  {j['title']} | {j['company']}")
        return
    if args.would_hide_kind:
        hidden = would_hide_kind(jobs, args.would_hide_kind, config["blocklist"])
        print(f'{software.label(args.would_hide_kind)} titles would hide {len(hidden)} of {len(jobs)} open jobs')
        for j in hidden[:10]:
            print(f"  {j['title']} | {j['company']}")
        return
    if args.would_hide_level:
        hidden = would_hide_level(jobs, args.would_hide_level, config["blocklist"])
        print(f"titles above {args.would_hide_level} would hide {len(hidden)} of {len(jobs)} open jobs")
        for j in hidden[:10]:
            print(f"  {j['title']} | {j['company']}")
        return
    if args.staffing:
        shown = [j for j in jobs if not blocked(j, {**config["blocklist"], "staffing": False})]
        firms = [j for j in shown if staffing_firm(j)]
        print(f"staffing firms posted {len(firms)} of {len(shown)} open jobs"
              f" ({len({norm_company(j['company']) for j in firms})} firms),"
              f" {sum(unnamed_employer(j) for j in firms)} of them not naming the employer")
        for j in firms[:10]:
            print(f"  {j['title']} | {j['company']}")
        return
    now = datetime.now(timezone.utc)
    if args.pay_floor is not None:
        floor, unit = parse_floor(args.pay_floor)
        config = cfg.merge(config, {"rank": {"salary_floor_unit": unit}})
        print(pay_probe(jobs, config, floor, args.hide_unlisted, now))
        if unit == "hour":
            print(f"to save: rank.salary_floor_usd: {floor}  rank.salary_floor_unit: hour  ({floor_words(config['rank'], floor)})")
        return
    if args.gaps:
        import best  # imports this module
        facts = best.resume_facts(config, now.date())
        if facts is None:
            print("No resume details yet: nothing to compare the open jobs with.")
            return
        slugs = {r[0] for r in conn.execute("SELECT public_slug FROM applications WHERE state = 'not_sending'")}
        sent_off = [j for j in store.all_jobs(conn, include_closed=True) if j["public_slug"] in slugs]
        print("\n".join(gaps_report([j for j in rank(jobs, config, now) if not j["stale"]], sent_off, facts, args.limit)))
        return
    if args.other_titles:
        import best  # imports this module
        facts = best.resume_facts(config, now.date())
        if facts is None:
            print("No resume details yet: nothing to compare the open jobs with.")
            return
        print("\n".join(other_titles_report([j for j in rank(jobs, config, now) if not j["stale"]], config, facts,
                                            args.limit if args.limit != 30 else 5)))
        return
    if args.best:
        import best  # imports this module
        for j in store.numbered(conn, best.ordered(conn, config, now, args.where)[: args.limit]):
            print(row(j, config, now, best.reasons(j, config, now)))
        return
    for j in store.numbered(conn, rank(jobs, config, now)[: args.limit]):
        print(row(j, config, now))


if __name__ == "__main__":
    main()
