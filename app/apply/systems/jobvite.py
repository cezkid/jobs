"""Jobvite (jobs.jobvite.com): the form read off the page the user is on (dom), page by page, answers
typed into its plain boxes. Next, the consent page and every signature stay the user's.

One host for every employer. The apply page is an Angular app: a box's id is made per question
(`jv-field-<id>`); measured stable between two loads of page 1 only (later pages: unmeasured). The
form's definition sits in the page's own inline script (`preScreeningFormFields`, plain HTTP) - not
read: the boxes on the user's tab are. Measured facts and why each rule exists: app/docs/apply/jobvite.md.
"""
import contextlib
import re
from urllib.parse import urlsplit

import httpx

import cfg

from apply import browser, dom
from apply.questions import KEYS, left_on_page, question, signs

NAME = "Jobvite"
# posting + form: /<tenant>/job/<id>[/apply]; some links carry /careers/ in front of the tenant (200 too)
POSTING_URL = re.compile(r"https?://jobs\.jobvite\.com/(?:careers/)?([\w.-]+)/job/(\w+)(?:/apply)?/?(?=[?#]|$)", re.I)
# any page of the app inside one job
TAB_PATH = re.compile(r"^/(?:careers/)?([\w.-]+)/job/(\w+)(?:/|$)", re.I)
# freehire `source` whose links land here (test_systems_live.py); link shapes, anonymised
SOURCES = ("jobvite",)
EXAMPLES = ("https://jobs.jobvite.com/acme/job/oAbCdEfG?utm_source=freehire.me",
            "https://jobs.jobvite.com/acme/job/oAbCdEfG/apply",
            "https://jobs.jobvite.com/careers/acme/job/oAbCdEfG")
# the form is several pages in one app: fill works on the user's own tab, boxes on other pages are LATER
PER_PAGE = True
# a chosen resume / cover letter POSTs to Jobvite at once, before Next (jobvite.md)
FILE_ON_CHOICE = True
# Next sends the page to the employer's site at the latest (the privacy table row)
NEXT_SENDS = True
# the consent page has one list; every page after it, boxes named jv-field-<id> (the hidden file + paste boxes come
# first in the page, so a bare input selector waits on one of them); a radio sits hidden under its label
READY = "input[id^=jv-field-]:visible, select:visible, label[for^=jv-field-]"
READY_MS, SETTLE_TRIES, SETTLE_STEP_MS = 10000, 6, 300
# a job id the tenant doesn't have: 303 to /careers/<tenant>/jobs?error=404 (measured 2026-12-17, synthetic id; a
# real closed posting is unmeasured)
NOT_FOUND = "error=404"
CONSENT = "data consent"
ACCEPT = ("i accept", "i decline")
LAST_PAGE_BUTTON = "send application"
# the hidden file boxes come in page order: the resume, then one per "Add ..." button the page shows
FILE_BUTTONS = {"add cover letter": ("Cover letter", "cover_letter"), "add portfolio": None}
# the signature under the self-identification blocks: the applicant's own name + date
SIGNATURE = re.compile(r"^(?:your name|today.s date)$", re.I)
SELF_ID = re.compile(r"self[- ]identif", re.I)
NAME_KEYS = {k for k in KEYS if k and "name" in k}


def matches(url: str) -> bool:
    return bool(POSTING_URL.match(url.strip()))


def parse_url(url: str) -> tuple[str, str]:
    """(tenant, job id): one job id showed under two tenants (a company and its parent, 2026-12-17)."""
    m = POSTING_URL.match(url.strip())
    if not m:
        raise ValueError(f"not a Jobvite (jobs.jobvite.com) posting link: {url}")
    return m.group(1).casefold(), m.group(2)


def application_url(url: str) -> str:
    tenant, job = parse_url(url)
    return f"https://jobs.jobvite.com/{tenant}/job/{job}/apply"


def closed(url: str) -> str | None:
    """Why no form shows (form.closed): the apply page by plain GET, redirect not followed. Sent on to the
    tenant's job list with error=404 -> closed; any other answer -> None (the page decides)."""
    try:
        r = httpx.get(application_url(url), timeout=30, follow_redirects=False, headers={"User-Agent": cfg.USER_AGENT})
    except httpx.HTTPError as e:
        return f"can't tell if the posting is open - Jobvite didn't answer ({type(e).__name__})"
    if r.is_redirect and NOT_FOUND in r.headers.get("location", ""):
        return "Jobvite no longer has this job (it sends the link to the employer's job list with a 404) - it may have closed"
    return None


def gone(page, url: str) -> str | None:
    """The tab was sent to the tenant's job list with error=404 (form.closed, before the form wait)."""
    if NOT_FOUND in urlsplit(page.url).query:
        return "Jobvite no longer has this job (it sent the link to the employer's job list with a 404) - it may have closed"
    return None


def recover(page, url: str) -> None:
    """Tab still on the posting page (no box shows) -> its apply page; a read, nothing clicked."""
    if not page.locator(READY).count() and "/apply" not in urlsplit(page.url).path and not gone(page, url):
        page.goto(application_url(url), wait_until="load")


def on_tab(url: str, tab_url: str) -> bool:
    """This employer's job, wherever the app went inside it: tenant + job id both, never the host alone."""
    tab = urlsplit(tab_url)
    m = TAB_PATH.match(tab.path)
    return (tab.hostname or "").casefold() == "jobs.jobvite.com" and bool(m) and (m.group(1).casefold(), m.group(2)) == parse_url(url)


def buttons(page) -> list[str]:
    return [b.strip().casefold() for b in page.locator("button").filter(visible=True).all_inner_texts()]


def consent_page(page, snap: dict) -> bool:
    """The consent page: its heading over a shown box, or its Accept / Decline buttons."""
    return any(c["visible"] and c["section"].casefold().startswith(CONSENT) for c in snap["controls"]) \
        or any(b in ACCEPT for b in buttons(page))


def more_pages(page) -> bool:
    """A later page follows unless this one shows Send Application (the Submit)."""
    return LAST_PAGE_BUTTON not in buttons(page)


def file_roles(shown: list[str]) -> dict[str, tuple[str, str] | None]:
    """File box id -> (question title, key), None for a box that is the user's (portfolio): `file-input-0` is the
    resume, each "Add ..." button the page shows takes the next box, in page order."""
    roles = {"file-input-0": ("Resume", "resume")}
    for n, button in enumerate((b for b in shown if b in FILE_BUTTONS), 1):
        roles[f"file-input-{n}"] = FILE_BUTTONS[button]
    return roles


def file_id(q: dict) -> str:
    """The id a file question's hook names (`[id="file-input-0"]`)."""
    return q["id"].removeprefix('[id="').removesuffix('"]')


def own_box(q: dict, self_id: bool) -> bool:
    """A name or date box the applicant fills themselves: a signature, anywhere a page signs, and every name
    or date box under the self-identification blocks - this system never signs."""
    return bool(SIGNATURE.match(q["title"])) or (self_id and (q["key"] in NAME_KEYS or q["kind"] == "date"))


def from_snapshot(snap: dict, shown: list[str] = (), self_id: bool = False) -> list[dict]:
    """The page's questions, the page named by its first heading (as Oracle): the file boxes named by their
    place, the signature boxes the user's own."""
    roles = file_roles(list(shown))
    heading = next((c["section"] for c in snap["controls"] if c["visible"] and c["section"]), "") or "next page"
    resume_needed = any(c["id"].startswith("jv-edit-resume") and c["section"].rstrip().endswith("*") for c in snap["controls"])
    out = []
    for q in dom.questions(snap, page=heading):
        if q["native"] == "dom:input:file":
            if role := roles.get(file_id(q)):
                title, key = role
                out.append(question(q["id"], title, "file", key == "resume" and resume_needed, key=key,
                                    native=q["native"], page=heading))
            continue  # a box that is the user's (portfolio)
        out.append(q | {"on_page": True} if own_box(q, self_id) else q)
    return out


def steps(page, snap: dict) -> list[str]:
    """The applicant's own steps on this page, in plain words - never done by us."""
    out = dom.user_steps(snap)
    if consent_page(page, snap):
        out.append("choose the location of residence + click I Accept (or I Decline) yourself - it agrees to "
                   "background checks and to the employer contacting past employers")
    self_id = bool(SELF_ID.search(page.locator("body").inner_text()))
    out += [f"answer '{q['title']}' yourself (agreeing or signing)" for q in dom.questions(snap)
            if q["title"].strip() and (signs(q["title"]) or own_box(q, self_id))]
    return out


def settled(page) -> dict:
    """The snapshot once the Angular page stopped changing: a box shows, then two reads agree."""
    with contextlib.suppress(Exception):
        page.locator(READY).first.wait_for(timeout=READY_MS)
    before = None
    for _ in range(SETTLE_TRIES):
        snap = dom.snapshot(page)
        now = [(c["hook"], c["visible"]) for c in snap["controls"]]
        if now == before:
            break
        before = now
        page.wait_for_timeout(SETTLE_STEP_MS)
    return snap


def read(page) -> list[dict]:
    """The page the user is on. The consent page ends the read with its step, as Taleo's privacy page does."""
    if said := gone(page, ""):
        raise SystemExit(f"{said} - nothing read; ask the user, then status set <job> closed if it is")
    snap = settled(page)
    if not any(c["visible"] for c in snap["controls"]):
        raise SystemExit("Jobvite shows no boxes yet: wait for the form to load, then run prepare again")
    for step in steps(page, snap):
        print(f"  the applicant's own step: {step}")
    if consent_page(page, snap):
        raise SystemExit("Jobvite shows its data consent page first: the user chooses the location of residence and "
                         "clicks I Accept themselves, then run prepare again")
    return from_snapshot(snap, buttons(page), bool(SELF_ID.search(page.locator("body").inner_text())))


def questions(url: str) -> list[dict]:
    with browser.page_at(application_url(url), match=lambda tab: on_tab(url, tab)) as page:
        recover(page, url)
        return read(page)


def ids_on_page(page) -> list[str]:
    snap = dom.snapshot(page)
    if consent_page(page, snap):
        return []
    files = {box for box, role in file_roles(buttons(page)).items() if role}  # the portfolio box is the user's
    return [c["hook"] for c in snap["controls"] if not c["password"]
            and (c["visible"] or c["id"] in files or c["control"] in ("radio", "checkboxes", "checkbox"))]


def file_box(q: dict) -> bool:
    return q["kind"] == "file"


def holds(page, q: dict) -> bool:
    """The answer still shows (form.recheck): dom.holds. A file box is labelled just "File" on the page, so
    it is found by its id alone; the signature boxes are the applicant's, never read as ours."""
    return not (signs(q["title"]) or q.get("on_page")) and dom.holds(page, q, worded=file_box(q))


def fill(page, q: dict, resume_file: str | None) -> str:
    if q.get("on_page"):
        return left_on_page(q)
    return dom.fill(page, q, resume_file, later=True, worded=file_box(q))
