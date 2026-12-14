"""Oracle Recruiting Cloud (<pod>.fa.<dc>.oraclecloud.com/hcmUI/CandidateExperience): the start box read
off the user's tab, then each step they continue to (.../apply/section/<n>), read generically (dom).

The start box ("Job application form", .../job/<id>/apply/email) asks for an email and a terms tick;
the user's own click on Next sends the email and creates their candidate profile (the page's words).
No public form definition; the posting's own record is public (closed). Measured facts, and what
isn't measured: app/docs/apply/oracle.md.
"""
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from apply import browser, dom
from apply.questions import left_on_page, signs

NAME = "Oracle Recruiting Cloud"
# every freehire `oracle` link (300 of 300 newest US, 2026-10-03): <lang>, <site>, <job id> vary; the
# host is a pod on oraclecloud.com, or (1 of 300) the employer's own domain - the path is Oracle's
PATH = re.compile(r"/hcmUI/CandidateExperience/[^/]+/sites/([^/]+)/job/([^/?#]+)(?:/|$)", re.I)
# freehire `source` whose links land here (test_systems_live.py); link shapes, anonymised
SOURCES = ("oracle",)
EXAMPLES = ("https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/12345?utm_source=x",
            "https://fa-acme-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/jobsearch/job/REQ_123",
            "https://acme.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/es/sites/AcmeCareers/job/678/apply/email")
PER_PAGE = True
# "Import your profile" sends the file when it is chosen and reads it into the boxes (tenant E)
FILE_ON_CHOICE = True
READY = "input:not([type=hidden]):visible, select:visible, textarea:visible"
START = "Job application form"
UNMEASURED = "one application measured - check every box"
# the assistant's box draws before the form's own: how long a read waits for a box of the form
DRAW_S = 15
# an id ends in a counter the page gives at each draw (addressLine1-26 became -45 when the profile
# import redrew the address block): the id without it names the box, across draws and reads
DRAWN = re.compile(r'^\[id="(.+)-\d+"\]$')
# the last step's box under "E-Signature": typing the name there signs the application
SIGNATURE = "fullName"
IMPORT = re.compile(r"import your profile", re.I)
# the State filters the zip list, a zip pick ("zip, city, county, state") fills City and County
ADDRESS_ORDER = ("region2", "postalCode", "city", "region1")
# a box every start box carries, read as shown (4 of 4 tenants, 2026-10-03) but meant for bots only:
# typing in it marks the applicant a bot - never a question, never filled. Its id swaps with the
# email box's between employers (honey-pot-0 / primary-email-1): dom.fill's label check catches a stale hook
TRAP = re.compile(r"honey-?pot", re.I)
# the hidden digital-assistant box on every page (oda-work-summary-text-area, 4 of 4): not the form's
ASSISTANT = re.compile(r'^\[id="oda-')
# the posting's record, as the job page reads it (plain GET, no sign-in; 42 links, 2026-10-06): 200 with
# items [] once Oracle drops it - but the start box still opened for 2 of 4 such links on the open
# list (oracle.md "Closed"), so the page decides first and this only speaks when no box shows
RECORD = ('https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails'
          '?expand=all&onlyData=true&finder=ById;Id="{job}",siteNumber={site}')


def parse_url(url: str) -> tuple[str, str, str]:
    """(host, site, job id). Job ids are per employer (pod) and may carry letters (REQ_814278)."""
    u = urlsplit(url.strip())
    m = PATH.match(u.path)
    if u.scheme not in ("http", "https") or not u.hostname or not m:
        raise ValueError(f"not an Oracle Recruiting Cloud posting link: {url}")
    return u.hostname.casefold(), m.group(1), m.group(2)


def matches(url: str) -> bool:
    try:
        parse_url(url)
    except ValueError:
        return False
    return True


def application_url(url: str) -> str:
    """The start box's own link: it opens straight from it (4 tenants, 2026-10-03), in English - the
    start box is recognised by its boxes, the steps printed by their English words."""
    host, site, job = parse_url(url)
    return f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{job}/apply/email"


def on_tab(url: str, tab_url: str) -> bool:
    """This employer's job: same host + site + job id in the path (job page, start box, each step
    under .../job/<id>/apply/section/<n>)."""
    try:
        return tuple(map(str.casefold, parse_url(tab_url))) == tuple(map(str.casefold, parse_url(url)))
    except ValueError:
        return False


def recover(page, url: str) -> None:
    """Tab still on the job page (no box shows) -> open the start box's link, the page Apply Now
    leads to; a read, nothing sent. Nothing is clicked."""
    if not page.locator(READY).count() and "/apply/" not in urlsplit(page.url).path:
        page.goto(application_url(url), wait_until="load")


def trap(c: dict) -> bool:
    return bool(TRAP.search(c["hook"]) or TRAP.search(c["name"]) or TRAP.search(c["label"]))


def page_only(snap: dict) -> dict:
    """The snapshot without the bot trap and the assistant's box."""
    return snap | {"controls": [c for c in snap["controls"] if not (trap(c) or ASSISTANT.match(c["hook"]))]}


def start_box(snap: dict) -> bool:
    """The start box: its email box (name primary-email, 4 of 4 tenants) shows."""
    return any(c["visible"] and c["name"] == "primary-email" for c in snap["controls"])


def named(snap: dict) -> dict[str, str]:
    """Each box's hook on the page as drawn -> the id its question carries: the draw counter cut,
    unless two boxes would then share one (dq-option-4, dq-option-7: an option's number, not a draw)."""
    hooks = [c["hook"] for c in snap["controls"]]
    cut = [DRAWN.sub(r'[id="\1"]', h) for h in hooks]
    return {h: c if cut.count(c) == 1 else h for h, c in zip(hooks, cut)}


def as_drawn(snap: dict, q: dict) -> dict:
    """The question under the hook its box has on the page now; unchanged when the box is not here."""
    hook = next((h for h, name in named(snap).items() if name == q["id"]), None)
    return q | {"id": hook} if hook else q


def from_snapshot(snap: dict) -> list[dict]:
    """Questions off the page as read, the page named: the start box, else the page's first heading.
    The signature box is the applicant's; the address boxes come in the order they must be filled."""
    heading = next((c["section"] for c in snap["controls"] if c["visible"] and c["section"]), "") or "after the start box"
    control = {c["hook"]: c for c in snap["controls"]}
    name = named(snap)
    qs = [q | {"id": name[q["id"]]} | ({"on_page": True} if control[q["id"]]["name"] == SIGNATURE else {})
          for q in dom.questions(snap, page=START if start_box(snap) else heading)]
    box = {name[h]: c["name"] for h, c in control.items()}
    slots = [i for i, q in enumerate(qs) if box[q["id"]] in ADDRESS_ORDER]
    for i, q in zip(slots, sorted((qs[i] for i in slots), key=lambda q: ADDRESS_ORDER.index(box[q["id"]]))):
        qs[i] = q
    return qs


def steps(snap: dict) -> list[str]:
    """The applicant's own steps on this page, in plain words - never done by us."""
    said = [q["title"] for q in dom.questions(snap) if signs(q["title"])]
    out = [f"tick '{t}' yourself (agreeing or consenting)" for t in said]
    out += dom.user_steps(snap)
    if any(c["name"] == SIGNATURE and c["visible"] for c in snap["controls"]):
        out.append("type your name in the E-Signature box yourself - it signs the application")
    if any(c["type"] == "file" and IMPORT.search(f"{c['label']} {c['section']}") for c in snap["controls"]):
        out.append("check the work history, education and State that Oracle reads off the imported resume, on "
                   "this step and the Experience step, before Next - its reading is its own (oracle.md)")
    if start_box(snap):
        out.append("click Next yourself - your email goes to this employer then and your profile with them "
                   "is created (the page's words); a code by email may follow - yours to type. The last step asks "
                   "you to type your name as an e-signature - yours to type")
    return out


def drawn(page) -> dict:
    """The page's snapshot once a box of the form shows, or as it stands when none does in time."""
    end = time.monotonic() + DRAW_S
    while True:
        snap = page_only(dom.snapshot(page))
        if any(c["visible"] for c in snap["controls"]) or time.monotonic() >= end:
            return snap
        page.wait_for_timeout(250)


def read(page) -> list[dict]:
    """The page the user is on: the start box, or the step they continued to (read generically)."""
    snap = drawn(page)
    if not any(c["visible"] for c in snap["controls"]):
        if "/apply/section/" in urlsplit(page.url).path:
            raise SystemExit("Oracle shows no boxes Job Finder can read on this step (Application Questions: its "
                             "Yes / No answers are not boxes) - the user answers it on the page and clicks Next, "
                             "then run prepare again")
        raise SystemExit("Oracle shows no boxes yet: the user clicks Apply Now on the job page (the 'Job "
                         "application form' page opens), then run prepare again")
    if not start_box(snap):
        print(f"{NAME}: {UNMEASURED} - this page is read as plain boxes")
    for step in steps(snap):
        print(f"  the applicant's own step: {step}")
    return from_snapshot(snap)


def more_pages(page) -> bool:
    """A step with Next under it: the last step shows Submit in its place (tenant E)."""
    return bool(page.get_by_role("button", name=re.compile(r"^\s*next\s*$", re.I)).count())


def questions(url: str) -> list[dict]:
    with browser.page_at(application_url(url), match=lambda tab: on_tab(url, tab)) as page:
        recover(page, url)
        return read(page)


def when(stamp: str) -> datetime:
    t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def closed(url: str) -> str | None:
    """Why no box shows (form.closed, after the page's own words): the posting's record. None = posted
    and not ended. A record without a posted date (3 of 26 open, 2 of 16 closed; off the job list
    either way) or any error = can't tell - never a guess."""
    host, site, job = parse_url(url)
    try:
        r = httpx.get(RECORD.format(host=host, job=job, site=site), timeout=30)
        if r.status_code != 200:
            return f"can't tell if the posting is open - Oracle answered {r.status_code}"
        items = r.json().get("items") or []
        if not items:
            return "Oracle no longer has the posting on record - it may have closed"
        start, end = items[0].get("ExternalPostedStartDate"), items[0].get("ExternalPostedEndDate")
        now = datetime.now(timezone.utc)
        if end and when(end) <= now:
            return f"Oracle's record says the posting ended on {when(end).date()} - it may have closed"
        if not start or when(start) > now:
            return "can't tell if the posting is open - Oracle has it on record, not posted on the employer's job list"
        return None
    except (httpx.HTTPError, ValueError, AttributeError) as e:
        return f"can't tell if the posting is open - Oracle didn't answer ({type(e).__name__})"


def ids_on_page(page) -> list[str]:
    snap = page_only(dom.snapshot(page))
    name = named(snap)
    return [name[c["hook"]] for c in snap["controls"] if c["visible"] and not c["password"]]


def holds(page, q: dict) -> bool:
    """The answer still shows, read off the page once the form had time to keep it (form.recheck),
    as oracle.md "Read back (2026-10)" records it: dom.holds on the page without the bot trap - a
    hook naming the trap reads as nothing (False), the email box by its exact value. The terms tick
    is the applicant's (never filled, never read as ours)."""
    if signs(q["title"]) or q.get("on_page") or TRAP.search(q["id"]) or TRAP.search(q["title"]):
        return False
    snap = page_only(dom.snapshot(page))
    return dom.holds(page, as_drawn(snap, q), snap)


def fill(page, q: dict, resume_file: str | None) -> str:
    if TRAP.search(q["id"]) or TRAP.search(q["title"]):
        return "FAIL a box meant for bots only - never filled"
    if q.get("on_page"):
        return left_on_page(q)
    return dom.fill(page, as_drawn(page_only(dom.snapshot(page)), q), resume_file, later=True)
