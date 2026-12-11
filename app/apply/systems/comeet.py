"""Comeet (www.comeet.com/jobs/<company>/<uid>/<slug>/<uid>): questions from the data the posting page
carries, answers typed into the form frame its Apply button opens.

Measured facts and why each rule exists: app/docs/apply/comeet.md.
"""
import contextlib
import json
import re
import time
from pathlib import Path

import httpx

import cfg
from apply import dom
from apply.questions import key_from_title, left_on_page, question, signs

NAME = "Comeet"
# company uid (87.00B), job slug, job uid (C2.67B); the slug may be anything - Comeet answers the same page
POSTING_URL = re.compile(r"https?://(?:www\.)?comeet\.(?:com|co)/jobs/([\w-]+)/([\w.-]+)/([\w%.-]+)/([\w.-]+)/?(?:[?#].*)?$", re.I)
SOURCES = ("comeet",)
EXAMPLES = ("https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234",
            "https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234?utm_source=freehire.me")
# the posting page's own data: no browser, only the posting's address goes out
QUESTIONS_OVER_HTTP = True
# main-frame hook that shows before the click: the Apply button, or the form's frame once it is open
READY = "#showApplyForm, iframe[name^='comeet-applyform']"
APPLY_BUTTON = "#showApplyForm"
FORM_BOX = "#inputFirstName"
FORM_WAIT_S = 30
# the form's own boxes, by name: (title, kind, key); the page shows the ones its tenant switched on
FIELDS = {"firstName": ("First name", "text", "first_name"), "lastName": ("Last name", "text", "last_name"),
          "email": ("Email", "email", "email"), "phone": ("Phone", "phone", "phone"),
          "cv": ("Resume", "file", "resume"), "websiteUrl": ("Personal website", "url", "website"),
          "coverLetter": ("Cover Letter", "file", "cover_letter"), "portfolio": ("Portfolio", "file", None),
          "comment": ("Personal note", "longtext", None)}
# the tenant's switches (comeet.md "Which boxes"): applicant_fields key per optional box
SWITCH = {"email": "email", "phone": "phone", "websiteUrl": "website", "coverLetter": "coverletter",
          "portfolio": "portfolio", "comment": "personalnote"}
ALWAYS_REQUIRED = ("firstName", "lastName", "cv")
# questionnaire question type -> (shared kind, widget); 3 is a radio set, 4 a dropdown, 5 a tick set
TYPES = {1: ("text", "text"), 2: ("longtext", "textarea"), 3: ("choice", "radio"), 4: ("choice", "dropdown"),
         5: ("multichoice", "ticks")}
QUESTION_ID = re.compile(r"^(q\d+_\d+)(?:_\d+)?$")
GDPR_BOX = "gdprConsent"
# a box the page is about to fill carries this, so a locator finds it again
MARK = "data-jf"


def matches(url: str) -> bool:
    return bool(POSTING_URL.match(url.strip()))


def parse_url(url: str) -> tuple[str, str, str, str]:
    """(company, company uid, slug, job uid)."""
    m = POSTING_URL.match(url.strip())
    if not m:
        raise ValueError(f"not a Comeet posting link: {url}")
    return m.group(1), m.group(2), m.group(3), m.group(4)


def application_url(url: str) -> str:
    company, company_uid, slug, job_uid = parse_url(url)
    return f"https://www.comeet.com/jobs/{company}/{company_uid}/{slug}/{job_uid}"


def norm(s) -> str:
    return " ".join(str(s).split())


# --- the posting page's data, read without a browser ---

def page_data(html: str, name: str):
    start = html.find(f"{name} = ")
    if start < 0:
        raise ValueError("not a Comeet posting page - it carries no application data")
    return json.JSONDecoder().raw_decode(html[start + len(name) + 3:].lstrip())[0]


def read_page(url: str) -> dict:
    r = httpx.get(application_url(url), headers={"User-Agent": cfg.USER_AGENT}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return {name: page_data(r.text, name) for name in ("COMPANY_DATA", "POSITION_DATA", "QUESTIONNAIRES_DATA")}


def from_page(data: dict) -> list[dict]:
    """The shared questions, in page order: the form's own boxes, then each questionnaire's questions."""
    if not data["POSITION_DATA"]:
        raise ValueError("posting not found on Comeet - it may have closed")
    shown = ((data["COMPANY_DATA"] or {}).get("application_form_settings") or {}).get("applicant_fields") or {}
    out = []
    for name, (title, kind, key) in FIELDS.items():
        if shown and name in SWITCH and SWITCH[name] not in shown:
            continue  # a tenant that set its fields shows only the ones it listed
        required = name in ALWAYS_REQUIRED or (bool(shown.get(SWITCH[name])) if shown else name in ("email", "phone"))
        out.append(question(name, title, kind, required, (), key, "comeet:field"))
    for questionnaire in data["QUESTIONNAIRES_DATA"] or []:
        for q in questionnaire.get("questions") or []:
            kind, widget = TYPES.get(q.get("type"), ("text", "unknown"))
            options = [norm(o["title"]) for o in q.get("options") or []]
            if kind == "choice" and widget == "radio" and sorted(options) == ["No", "Yes"]:
                kind = "yesno"
            title = norm(q["title"])
            out.append(question(f"q{questionnaire['id']}_{q['uid']}", title, kind,
                                bool(q.get("is_required") or q.get("isRequired")), options,
                                key_from_title(title, kind), f"comeet:{widget}"))
    return out


def questions(url: str) -> list[dict]:
    return from_page(read_page(url))


def closed(url: str) -> str | None:
    """Why the form isn't there (form.closed): a gone posting sends the page on to the company's list."""
    try:
        data = read_page(url)
    except httpx.HTTPStatusError as e:
        return f"can't tell if the posting is open - Comeet answered {e.response.status_code}"
    except httpx.HTTPError as e:
        return f"can't tell if the posting is open - Comeet didn't answer ({type(e).__name__})"
    except ValueError as e:
        return str(e)
    return None if data["POSITION_DATA"] else "the posting is no longer on Comeet - it may have closed"


# --- the form in the browser ---

def form_frame(page):
    """The frame that holds the form's boxes: on the company's own host, its name made per load."""
    for frame in page.frames:
        if frame is not page.main_frame:
            with contextlib.suppress(Exception):
                if frame.locator(FORM_BOX).count():
                    return frame
    return None


def recover(page, url: str) -> None:
    """Open the form: the Apply button is a toggle, so it is pressed only while no frame holds the boxes."""
    if form_frame(page):
        return
    page.locator(APPLY_BUTTON).first.click(timeout=10000)
    end = time.monotonic() + FORM_WAIT_S
    while not form_frame(page) and time.monotonic() < end:
        page.wait_for_timeout(250)


# every box the form shows, by what names it: the form's own name, a questionnaire's radio / tick set
# (its name or ids carry the question), or the title a text / dropdown box is named by
IDS = """() => {
  const out = [];
  for (const e of document.querySelectorAll('#applyForm input, #applyForm textarea, #applyForm a[dropdown-toggle]')) {
    const name = e.name || (e.id === 'gdprConsent' ? e.id : '');
    if (!name || ['hidden', 'submit', 'button'].includes(e.type)) continue;
    const m = /^(q\\d+_\\d+)_\\d+$/.exec(name);
    const id = m && e.type === 'checkbox' ? m[1] : name;
    if (!out.includes(id)) out.push(id);
  }
  return out; }"""
FIND = """([title, mark]) => {
  document.querySelectorAll(`[${mark}]`).forEach(e => e.removeAttribute(mark));
  const plain = s => s.replace(/\\s+/g, ' ').trim();
  const box = [...document.querySelectorAll('#applyForm input[type=text], #applyForm textarea, #applyForm a[dropdown-toggle]')]
    .find(e => plain(e.name) === title);
  if (!box) return false;
  box.setAttribute(mark, title);
  return true;
}"""


def ids_on_page(page) -> list[str]:
    """Question ids the page shows; a title-named box the page data lacks is kept as `label:<title>`."""
    frame = form_frame(page)
    if frame is None:
        return []
    try:
        by_title = {q["title"]: q["id"] for q in questions(page.url)}
    except (ValueError, httpx.HTTPError):
        by_title = {}
    return [i if i in FIELDS or QUESTION_ID.match(i) or i == GDPR_BOX else by_title.get(norm(i), f"label:{norm(i)}")
            for i in frame.evaluate(IDS)]


def titled(frame, q: dict):
    """The text / dropdown box named by the question's title (the form gives it no other hook)."""
    frame.evaluate(FIND, [q["title"], MARK])
    return frame.locator(f"[{MARK}]").first


def ticks(frame, q: dict) -> tuple[list, list[str]]:
    """A radio or tick set: the inputs, and each one's words."""
    base = q["id"]
    members = frame.locator(f'input[type=radio][name="{base}"], input[type=checkbox][id^="{base[1:]}_"]').all()
    return members, [norm(m.evaluate("e => e.labels && e.labels[0] ? e.labels[0].innerText : ''")) for m in members]


def wanted(q: dict) -> list[str]:
    value = q["answer"]
    if isinstance(value, list):
        return [norm(v) for v in value]
    return [("Yes" if dom.yes(value) else "No") if q["kind"] == "yesno" else norm(value)]


def put_menu(frame, toggle, want: str) -> str:
    """Comeet's dropdown: the toggle opens a list of links; the one that is the answer is clicked."""
    toggle.scroll_into_view_if_needed()
    toggle.click()
    menu = toggle.locator("xpath=ancestor::*[@dropdown][1]")
    items = menu.locator("ul li a")
    words = [norm(t) for t in items.evaluate_all("els => els.map(e => e.firstElementChild ? e.firstElementChild.innerText : e.innerText)")]
    if want not in words:
        toggle.click()
        return f"ASK no option '{want}'; offered: {', '.join(words)[:200]}"
    items.nth(words.index(want)).click()
    frame.page.wait_for_timeout(200)
    got = norm(toggle.inner_text())
    return "ok" if got == want else f"FAIL shows '{got}'"


def put_phone(frame, box, value) -> str:
    """The box starts on United States +1: ten digits go in as they are, another country as +<code> ... which
    switches the flag; a number with no country code that is not ten digits is the user's to check."""
    v, d = str(value).strip(), dom.digits(str(value))
    if v.startswith("+"):
        typed = v
    elif len(d) == 11 and d.startswith("1"):
        typed = d[1:]
    elif len(d) == 10:
        typed = d
    else:
        return f"ASK '{value}' needs its country code (+44 ...) - the phone box starts on United States +1"
    box.fill(typed)
    box.evaluate("e => { e.dispatchEvent(new Event('change', {bubbles: true})); e.blur(); }")
    return "ok" if phone_holds(frame, box, v) else f"FAIL shows '{box.input_value()}'"


def phone_holds(frame, box, value: str) -> bool:
    """The box keeps the number without its country code: its digits end the answer's digits."""
    got, d = dom.digits(box.input_value()), dom.digits(value)
    return len(got) >= 7 and d.endswith(got)


def put_file(frame, box, path: str) -> str:
    """The box shows the chosen file's name beside it; Comeet keeps the file in the page until Submit."""
    box.set_input_files(path)
    name = Path(path).name
    holder = box.locator("xpath=..")
    for _ in range(20):
        if name in holder.inner_text():
            return "ok"
        frame.page.wait_for_timeout(250)
    return "ASK upload not confirmed on page - check the resume box"


def holds(page, q: dict) -> bool:
    """The answer still shows, read off the page as a person sees it (form.recheck)."""
    frame = form_frame(page)
    if frame is None:
        return False
    kind, value = q["kind"], q["answer"]
    if q["id"] in FIELDS:
        box = frame.locator(f'#applyForm [name="{q["id"]}"]').first
        if not box.count():
            return False
        if kind == "file":  # form.recheck leaves files to the upload's own check
            return True
        return phone_holds(frame, box, str(value)) if kind == "phone" else box.input_value() == str(value)
    native = q.get("native") or ""
    if native in ("comeet:radio", "comeet:ticks"):
        members, names = ticks(frame, q)
        want = wanted(q)
        return bool(members) and all((n in want) == m.evaluate("e => e.checked") for m, n in zip(members, names))
    box = titled(frame, q)
    if not box.count():
        return False
    if native == "comeet:dropdown":
        return norm(box.inner_text()) == wanted(q)[0]
    return box.input_value() == str(value)


def fill(page, q: dict, resume_file: str | None) -> str:
    kind, value, native = q["kind"], q["answer"], q.get("native") or ""
    if signs(q["title"]) or (kind == "multichoice" and len(q["options"]) == 1):
        return left_on_page(q)  # a lone tick is an agreement or an acknowledgement: the user's
    frame = form_frame(page)
    if frame is None:
        return "FAIL the form isn't open on the page"
    if native == "comeet:field":
        box = frame.locator(f'#applyForm [name="{q["id"]}"]').first
        if not box.count():
            return "FAIL question not on page" if q["required"] else "skipped - this form has no such box"
        if kind == "file":
            if q.get("key") not in ("resume", "cover_letter"):
                return f"ASK not the resume box ({q['title']}) - the user uploads their own file there"
            if q.get("key") == "cover_letter" and not resume_file:
                return "ASK cover letter box - no letter made for this job (letter prepare), or the user uploads their own"
            return put_file(frame, box, resume_file) if value is True and resume_file else "skipped - upload not approved"
        box.scroll_into_view_if_needed()
        return put_phone(frame, box, value) if kind == "phone" else dom.put_text(box, str(value), kind, editable=False)
    if native in ("comeet:radio", "comeet:ticks"):
        members, names = ticks(frame, q)
        if not members:
            return "FAIL question not on page"
        return dom.put_ticks(members, names, wanted(q), role=False, single=kind != "multichoice")
    box = titled(frame, q)
    if not box.count():
        return "FAIL question not on page"
    if native == "comeet:dropdown":
        return put_menu(frame, box, wanted(q)[0])
    if native not in ("comeet:text", "comeet:textarea"):
        return f"ASK a box Job Finder doesn't fill ({q['title']}) - the user answers it on the page"
    box.scroll_into_view_if_needed()
    return dom.put_text(box, str(value), kind, editable=False)
