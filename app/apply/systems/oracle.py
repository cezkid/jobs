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
from apply.questions import LATER, also_written, left_on_page, signs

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
# a step reaches the employer by the applicant's Next at the latest (the start box's words; requests not captured)
NEXT_SENDS = True
READY = "input:not([type=hidden]):visible, select:visible, textarea:visible"
START = "Job application form"
CHECK_ALL = "one application measured - check every box"
# the assistant's box draws before the form's own: how long a read waits for the form's boxes to stand still
DRAW_S = 15
POLL_MS = 250
# how long the page has to redraw its boxes from a file chosen under "Import your profile"
IMPORT_S = 10
# the last step's box under "E-Signature": typing the name there signs the application
SIGNATURE = "fullName"
SIGNED = re.compile(r"e-?signature", re.I)
IMPORT = re.compile(r"import your profile", re.I)
# the State filters the zip list, a zip pick ("zip, city, county, state") fills City and County
ZIP = "postalCode"
ADDRESS_ORDER = ("region2", ZIP, "city", "region1")
# A zip pick fills these boxes. The delay of the real page is not measured: the wait stops at the first value.
# Which tenants fill them is not measured either.
ZIP_FILLS = ("city", "region1")
ZIP_FILLS_S = 3
SUBMIT = "submit"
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
    """Each box's hook on the page as drawn -> the id its question carries: its `name`, when no other
    box has it. An id ends in a counter the page gives at each draw (addressLine1-26 became -45)."""
    names = [c["name"] for c in snap["controls"]]
    return {c["hook"]: f'[name="{c["name"]}"]' if c["name"] and names.count(c["name"]) == 1 else c["hook"]
            for c in snap["controls"]}


def as_drawn(snap: dict, q: dict) -> dict:
    """The question under the hook its box has on the page now; unchanged when the box is not here."""
    hook = next((h for h, name in named(snap).items() if name == q["id"]), None)
    return q | {"id": hook} if hook else q


def signature(c: dict) -> bool:
    return c["name"] == SIGNATURE or bool(SIGNED.search(c["section"] or ""))


def from_snapshot(snap: dict) -> list[dict]:
    """Questions off the page as read, the page named: the start box, else the page's first heading.
    The signature box is the applicant's; the address boxes come in the order they must be filled.
    A box that a zip pick fills gets `follows`, the title of the zip box."""
    heading = next((c["section"] for c in snap["controls"] if c["visible"] and c["section"]), "") or "after the start box"
    control = {c["hook"]: c for c in snap["controls"]}
    name = named(snap)
    qs = [q | {"id": name[q["id"]]} | ({"on_page": True} if signature(control[q["id"]]) else {})
          for q in dom.questions(snap, page=START if start_box(snap) else heading)]
    box = {name[h]: c["name"] for h, c in control.items()}
    slots = [i for i, q in enumerate(qs) if box[q["id"]] in ADDRESS_ORDER]
    zip_title = next((q["title"] for q in qs if box[q["id"]] == ZIP), None)
    for i, q in zip(slots, sorted((qs[i] for i in slots), key=lambda q: ADDRESS_ORDER.index(box[q["id"]]))):
        qs[i] = q | ({"follows": zip_title} if zip_title and box[q["id"]] in ZIP_FILLS else {})
    return qs


def shows(q: dict, value: str) -> bool:
    """True if the value of a list box is the answer in one of its forms (a state as its code)."""
    forms = (str(q["answer"]), *also_written(q.get("key"), q["answer"]))
    return dom.norm(value).casefold() in {form.strip().casefold() for form in forms}


def zip_filled(page, q: dict) -> str:
    """The value that the page wrote into a box that follows the zip pick. '' if the zip box is empty
    (no pick: a value in the box is an older address), or if no value shows in ZIP_FILLS_S."""
    end = time.monotonic() + ZIP_FILLS_S
    while True:
        snap = page_only(dom.snapshot(page))
        hook = as_drawn(snap, q)["id"]
        shown = [c for c in snap["controls"] if c["visible"]]
        if not any(dom.norm(c["value"]) for c in shown if c["name"] == ZIP):
            return ""
        value = next((dom.norm(c["value"]) for c in shown if c["hook"] == hook), "")
        if value or time.monotonic() >= end:
            return value
        page.wait_for_timeout(POLL_MS)


def steps(snap: dict) -> list[str]:
    """The applicant's own steps on this page, in plain words - never done by us."""
    said = [q["title"] for q in dom.questions(snap) if signs(q["title"])]
    out = [f"tick '{t}' yourself (agreeing or consenting)" for t in said]
    out += dom.user_steps(snap)
    if any(signature(c) and c["visible"] for c in snap["controls"]):
        out.append("type your name in the E-Signature box yourself - it signs the application")
    if any(c["type"] == "file" and IMPORT.search(f"{c['label']} {c['section']}") for c in snap["controls"]):
        out.append("check the work history, education and State that Oracle reads off the imported resume, on "
                   "this step and the Experience step, before Next - its reading is its own (oracle.md)")
    if start_box(snap):
        out.append("click Next yourself - your email goes to this employer then and your profile with them "
                   "is created (the page's words); a check of who you are may follow - yours to do. The last step asks "
                   "you to type your name as an e-signature - yours to type")
    return out


def drawn(page) -> dict:
    """The page's snapshot once the form's boxes stand still (two reads alike), or as it stands after
    DRAW_S. A page outside the application (the job page) is read once."""
    waits = "apply/" in urlsplit(page.url).path
    end, last = time.monotonic() + DRAW_S, None
    while True:
        snap = page_only(dom.snapshot(page))
        shown = [c["hook"] for c in snap["controls"] if c["visible"]]
        if not waits or (shown and shown == last) or time.monotonic() >= end:
            return snap
        last = shown
        page.wait_for_timeout(POLL_MS)


def redrawn(page, before: dict) -> None:
    """After a file is chosen under "Import your profile": the wait for the boxes the page redraws
    from its reading of the file (new id counters), IMPORT_S at most."""
    ids = [c["id"] for c in before["controls"]]
    end = time.monotonic() + IMPORT_S
    while time.monotonic() < end and [c["id"] for c in page_only(dom.snapshot(page))["controls"]] == ids:
        page.wait_for_timeout(POLL_MS)


def read(page) -> list[dict]:
    """The page the user is on: the start box, or the step they continued to (read generically)."""
    snap = drawn(page)
    if not any(c["visible"] for c in snap["controls"]):
        if "/apply/section/" in urlsplit(page.url).path:
            raise SystemExit("Oracle shows no box Job Finder can read on this step (one read of an Application "
                             "Questions step found none - why is not measured): the user answers it on the page "
                             "and clicks Next, then run prepare again")
        raise SystemExit("Oracle shows no boxes yet: the user clicks Apply Now on the job page (the 'Job "
                         "application form' page opens), then run prepare again")
    if not start_box(snap):
        print(f"{NAME}: {CHECK_ALL} - this page is read as plain boxes")
    for step in steps(snap):
        print(f"  the applicant's own step: {step}")
    return from_snapshot(snap)


def more_pages(page) -> bool:
    """A later step follows unless this one shows Submit (tenant E: Next under every step but the last)."""
    words = page.locator("button").filter(visible=True).all_inner_texts()
    return SUBMIT not in [w.strip().casefold() for w in words]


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
    if q.get("follows") and q["answer"] is True:
        return bool(zip_filled(page, q))
    snap = page_only(dom.snapshot(page))
    return dom.holds(page, as_drawn(snap, q), snap)


def fill(page, q: dict, resume_file: str | None) -> str:
    if TRAP.search(q["id"]) or TRAP.search(q["title"]):
        return "FAIL a box meant for bots only - never filled"
    snap = page_only(dom.snapshot(page))
    live = as_drawn(snap, q)
    c = next((c for c in snap["controls"] if c["hook"] == live["id"]), None)
    if q.get("on_page") or c and signature(c):
        return left_on_page(q)
    if c is None:
        return dom.fill(page, live, resume_file, later=True)
    # a later step's ticks are in the page from the first step, not shown: never filled ahead
    if not c["visible"] and c["type"] != "file":
        return f"{LATER} on a later step of the form"
    filled = zip_filled(page, q) if q.get("follows") else ""
    if q.get("follows") and q["answer"] is True:
        return "ok" if filled else f"ASK the page fills this box from the {q['follows']} pick and it shows no value - the user picks it"
    # a list box that shows its answer (a zip pick fills City and County) is left alone
    if c["control"] == "combobox" and shows(q, filled or c["value"]):
        return "ok"
    result = dom.fill(page, live, resume_file, later=True, led=c["name"] == ZIP)
    if result == "ok" and c["type"] == "file" and IMPORT.search(f"{c['label']} {c['section']}"):
        redrawn(page, snap)
    return result
