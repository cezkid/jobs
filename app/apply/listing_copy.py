"""A job board that copies postings from employers' careers pages (EchoJobs: freehire `source` echojobs) -
the job list's link is that board's page, not the form, and the board shows the employer's Apply link only
to its own signed-in users ("Sign in to apply", measured 2026-10-22). The job search usually lists the
same posting from the employer's own system too: found by the original title + the posting's text, its
link is where the form is.

Measured 2026-10-22 on 180 US EchoJobs rows: every description opens with the employer's own title as
<h1> (180 of 180). Searching the job search for that title, then keeping rows of another source whose
text starts the same (word overlap >= 0.6 of the first 150 words): 96 one copy, 23 several (other
boards copying the same posting - Workday + a board, two Workday copies of one job in two cities),
61 none (the title alone matched other employers' jobs, overlap 0.0-0.35). Of the 96: Workday 53,
Greenhouse 17, Ashby 14, Lever 3, Rippling 3, others 1 each. The board's company name can carry a
slogan ("<Brand>: <tagline>") that never matches the employer's own slug, so the company is not used.

Built In (freehire `source` builtin, `builtin.com/job/...`): the row keeps the employer's own title, the
description has no <h1> - same search by the row's title, the whole description as the text. Measured
2026-10-29 on 41 US Built In rows: 19 resolved to a system here (Workday 8, Ashby 2, Gem 2,
SmartRecruiters 2, Greenhouse, Zoho Recruit, JazzHR, Workable, Oracle 1 each), the rest none (best
overlap 0.0-0.52, or a system not here: Dayforce). One with none ran Apply on Built In itself (`isApplyFormEnabled` in its page): a
Built In account's form, filled by the user.

Himalayas (`himalayas`, `himalayas.app/companies/<co>/jobs/...`; its pages sit behind a Cloudflare check, so
never read) and startup.jobs (`startupjobs`): the row keeps the employer's own title, no <h1> - the Built In
way. Measured 2026-10-30 on random open rows: Himalayas 14 of 60 resolved (Zoho Recruit 5, Teamtailor 3,
Workday, Greenhouse, Lever, Manatal, SmartRecruiters, UKG 1 each), startup.jobs 10 of 15 (Ashby 4, Lever 3,
Workday, Greenhouse, Rippling 1 each); each hit checked: same employer (or its parent company's careers site). Whatjobs, betterteam and adzuna matched none -
not added.

Wellfound (`wellfound`, `wellfound.com/jobs/<id>-<slug>`): its Apply is Wellfound's own, behind a Wellfound sign-in, and its
pages answer 403 to a plain read. That sample matched only other Wellfound pages, so few resolve - it is here so `prepare`
says the board's-copy line: its link has Teamtailor's shape, and read as one it crashed on the 403 (2026-11-23, a posting
the employer's own Greenhouse board had already closed). None found -> `own_form` says its steps (app/docs/apply/wellfound.md).

Jobgether (`jobgether`, `jobgether.com/offer/<24 hex>-<slug>`; pages behind a Cloudflare check): the row keeps
the employer's own title, and its description opens with "This is a fully remote job, the offer is available
from: <places>" then the employer's text. Its company name is often another firm's (2026-12-17: one posting
listed as two other companies; the real employer only in the text), so the company is never used: the title +
the text decide, as for every board. Its Apply goes to the employer's own site (Jobgether FAQ, not measured
here: the page can't be loaded in the lab). None found -> `own_form` says so.

The job search's rows mostly carry no `url` (`apply_url`, a pass-through, instead: freehire.md "url blank"):
the best matching rows' `apply_url` is asked header-only for the employer's link, as the job check does.
"""
import html
import re
from urllib.parse import urlsplit

import httpx

from apply import systems
from text import plain_line

JOBGETHER = r"jobgether\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?offer/"  # an optional locale part
LINK = re.compile(r"https?://(?:www\.)?(?:(?:echojobs\.io|builtin\.com)/job/|himalayas\.app/companies/[^/]+/jobs/|startup\.jobs/|wellfound\.com/jobs/|" + JOBGETHER + ")",
                  re.I)
SOURCES = ("echojobs", "builtin", "himalayas", "startupjobs", "wellfound", "jobgether")
TITLED = ("builtin", "himalayas", "startupjobs", "wellfound", "jobgether")  # boards whose row title is the employer's own (no <h1> in the description)
TITLE = re.compile(r"<h1[^>]*>(.*?)</h1>", re.I | re.S)
TAG = re.compile(r"<[^>]+>")
SAME = 0.6
# Jobgether's first line: the places the offer is open from ("United States", "Ohio (USA), Texas (USA)"), then the
# employer's text in the next tag (300 of 300 rows, 2026-12-17)
AVAILABLE = re.compile(r"^\s*(?:<[^>]+>\s*)*This is a fully remote job, the offer is available from:([^<]{0,300})", re.I)
FOLLOWS = 3  # pass-through links asked per copy
MIN_WORDS = 15  # fewer distinct words on either side: too short to say two postings are one
WORDS = 150


WELLFOUND = re.compile(r"https?://(?:www\.)?wellfound\.com/jobs/\d+-[^/?#]+", re.I)
# where the profile's resume is changed; the application sends that one, never a file chosen on the form
WELLFOUND_RESUME = "https://wellfound.com/profile/edit/resume"


def own_form(url: str) -> str | None:
    """A board whose Apply is not filled here, when the job search lists no copy from the employer's site: what
    `prepare` says instead of filling - the steps, each the user's (None: another board). Built In 2026-10-29; Jobgether 2026-12-17; Wellfound 2026-11-24 (app/docs/apply/wellfound.md)."""
    if re.match(r"https?://(?:www\.)?" + JOBGETHER, url.strip(), re.I):
        return ("this posting is on Jobgether and the job search lists no copy from the employer's own site - Jobgether's "
                "Apply goes on to the employer's own site (its FAQ; the page sits behind a bot check, so unmeasured here), "
                "not filled here. Steps, each the user's: 1. jobs.py open --outside \"<the posting link>\" (their own "
                "browser) - they click Apply and copy the link the employer's form opens at. 2. prepare again with that "
                "link. The company name on the job list may be another firm's: the posting's text (\"Position at "
                "<employer>\") names the real one")
    if "builtin.com" in url.casefold():
        return ("this posting is on Built In and the job search lists no copy from the employer's own site - its "
                "Apply is Built In's own form, behind a Built In sign-in, not filled here: open the posting in the "
                "window (jobs.py open); the user signs in, clicks Apply and chooses the tailored resume themselves "
                "(it reaches Built In and the employer then) - or ask for the employer's own posting link")
    if m := WELLFOUND.match(url.strip()):
        return ("this posting is on Wellfound and the job search lists no copy from the employer's own site - its Apply is "
                "Wellfound's own, behind a Wellfound sign-in, not filled here. Steps, each the user's: "
                f"1. jobs.py open --outside \"{m.group(0)}?autoOpenApplication=true\" (their own browser: Google sign-in) - "
                "they sign in. Signed out, the page shows a new-account form instead: never type their email there (it is "
                "checked with Wellfound as its box is left, measured). "
                "2. Signed in, the form is one optional note + Send application, and Wellfound sends the resume on their "
                f"Wellfound profile, never a file chosen on the form: {WELLFOUND_RESUME} says how old that one is - ask once, "
                "naming the file, whether to put the tailored resume there (it replaces the profile's resume for every "
                "recruiter on Wellfound, at once); they upload it there, or say which to keep. "
                "3. Note: empty unless they want one (cover_letter). They click Send application. "
                "A posting marked \"Reposted: N years ago\" may be stale - say so")
    return None


def matches(url: str) -> bool:
    return bool(LINK.match(url.strip()))


def places(description: str | None) -> list[str]:
    """The places a Jobgether copy says the offer is open from, lower case, "(USA)" and "United States" left off."""
    m = AVAILABLE.match(description or "")
    found = [p.strip().removesuffix("(USA)").strip().casefold() for p in (m.group(1) if m else "").split(",")]
    return [p for p in found if p and p != "united states"]


def words(text: str | None) -> set[str]:
    plain = html.unescape(TAG.sub(" ", AVAILABLE.sub("", text or ""))).casefold()
    return set(re.findall(r"[a-z0-9]+", plain)[:WORDS])


def overlap(a: str | None, b: str | None) -> float:
    wa, wb = words(a), words(b)
    if min(len(wa), len(wb)) < MIN_WORDS:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def original(description: str | None) -> tuple[str, str] | None:
    """(the employer's own title, the text after it) off the copy's description, None without one."""
    m = TITLE.search(description or "")
    if not m:
        return None
    title = " ".join(html.unescape(TAG.sub(" ", m.group(1))).split())
    return (title, description[m.end():]) if title else None


def plain_link(url: str) -> str:
    return url.split("?utm_source=")[0].split("&utm_source=")[0]


def fillable_sources() -> set[str]:
    return {s for system in systems.SYSTEMS for s in getattr(system, "SOURCES", ())}


def passed_to(row: dict, base: str, head) -> str:
    """Where the row's own pass-through link (`apply_url`, on the job search's own host) leads: header-only,
    redirect not followed, '' when nowhere."""
    url = row.get("apply_url") or ""
    if urlsplit(url).hostname != urlsplit(base).hostname:
        return ""
    try:
        r = head(url, follow_redirects=False, timeout=30)
    except (httpx.HTTPError, ValueError):
        return ""
    return plain_link(r.headers.get("location", "")) if r.is_redirect else ""


def near(row: dict, open_from: list[str]) -> bool:
    """The row's own place names one of the places the copy is open from."""
    where = " ".join([row.get("location") or "", *(row.get("cities") or [])]).casefold()
    return any(p in where for p in open_from)


def resolve(description: str | None, base: str, get=httpx.get, title: str | None = None, head=httpx.head) -> tuple[str, str] | None:
    """The employer's own posting for a copied posting -> (link, the row's company), or None: the job search's rows
    of another source with the same title and the same opening text (overlap >= SAME) whose link a system here
    fills (or Workday's). A row with no `url` has its pass-through link asked header-only (`passed_to`, at most
    FOLLOWS asks, only rows whose source a system here fills). Two different links at the best overlap -> the one
    whose place matches a place the copy is open from; else None (never a guess). `title`: the row's own, for a
    board that keeps it (TITLED)."""
    found = (" ".join(title.split()), description or "") if title and title.strip() else original(description)
    if not found:
        return None
    title, text = found
    try:
        r = get(f"{base}/agent/jobs/search", params={"q": f'"{title.replace(chr(34), "")}"', "q_fields": "title",
                                                     "limit": 50}, timeout=30)
        rows = r.json().get("data") or []
    except (httpx.HTTPError, ValueError):
        return None
    hits = sorted(((-overlap(text, row.get("description")), n, row) for n, row in enumerate(rows)
                   if row.get("source") not in SOURCES and plain_line(row.get("title")).casefold() == title.casefold()),
                  key=lambda hit: hit[:2])
    fills, asked, linked = fillable_sources(), 0, []
    for score, _, row in hits:
        if -score < SAME:
            break
        link = plain_link(row.get("url") or "")
        if not link and row.get("source") in fills and asked < FOLLOWS:
            asked += 1
            link = passed_to(row, base, head)
        if link and (systems.for_url(link) or systems.elsewhere(link)):
            linked.append((round(-score, 3), link, row))
    best = [hit for hit in linked if hit[0] == max(h[0] for h in linked)]
    if len({link for _, link, _ in best}) > 1:
        best = [hit for hit in best if near(hit[2], places(description))]
    if not best or len({link for _, link, _ in best}) != 1:
        return None
    return best[0][1], plain_line(best[0][2].get("company"))


def apply_link(description: str | None, base: str, get=httpx.get, title: str | None = None, head=httpx.head) -> str | None:
    """`resolve`'s link alone (None: no copy found, or two different ones with nothing to tell them apart)."""
    return (resolve(description, base, get, title, head) or (None,))[0]
