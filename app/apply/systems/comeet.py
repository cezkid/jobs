"""Comeet (www.comeet.com/jobs/<company>/<company uid>/<slug>/<job uid>): questions from the data the
posting page carries, answers typed into the form frame its Apply button opens.

Measured facts and why each rule exists: app/docs/apply/comeet.md.
"""
import contextlib
import html as htmllib
import json
import re
import time
from pathlib import Path

import httpx

import cfg
from apply import dom
from apply.questions import asks_voluntary, key_from_title, left_on_page, question, signs

NAME = "Comeet"
UID = r"[a-zA-Z0-9]{2,5}\.[a-zA-Z0-9]{2,5}(?:\.[a-zA-Z0-9]{2,5})?"
POSTING_URL = re.compile(rf"https?://(?:www\.)?comeet\.(?:com|co)/jobs/([\w-]+)/({UID})/([\w%.-]+)/({UID})/?(?:[?#].*)?$", re.I)
SOURCES = ("comeet",)
EXAMPLES = ("https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234",
            "https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234?utm_source=freehire.me")
QUESTIONS_OVER_HTTP = True
# main-frame hook that shows before the click: the Apply button, or the form's frame once it is open
APPLY_BUTTON = 'button[data-qa="applyButton"]'
FRAME_PREFIX = "comeet-applyform"
READY = f"{APPLY_BUTTON}, iframe[name^='{FRAME_PREFIX}']"
FORM_BOX = "#inputFirstName"
FORM_WAIT_S = 30
# the form's own boxes, by name: (title, kind, key)
FIELDS = {"firstName": ("First name", "text", "first_name"), "lastName": ("Last name", "text", "last_name"),
          "email": ("Email", "email", "email"), "phone": ("Phone", "phone", "phone"),
          "cv": ("Resume", "file", "resume"), "linkedin": ("LinkedIn profile", "url", "linkedin"),
          "websiteUrl": ("Personal website", "url", "website"),
          "coverLetter": ("Cover Letter", "file", "cover_letter"), "portfolio": ("Portfolio", "file", None),
          "comment": ("Personal note", "longtext", None)}
# applicant_fields key that shows each optional box (a non-empty dict shows only the keys it lists)
SWITCH = {"email": "email", "phone": "phone", "cv": "resume", "linkedin": "linkedin", "websiteUrl": "website",
          "coverLetter": "coverletter", "portfolio": "portfolio", "comment": "personalnote"}
# shown when the tenant set none (comeet.md "Which boxes")
DEFAULT_SHOWN = ("firstName", "lastName", "email", "phone", "cv", "websiteUrl", "coverLetter", "portfolio", "comment")
REQUIRE_RESUME = ("resume", "resume-linkedin")
REQUIRE_LINKEDIN = ("linkedin", "resume-linkedin")
# questionnaire question type -> (shared kind, widget); 6 FILE and 7 DATE draw no box, 8 draws only words
TYPES = {1: ("text", "text"), 2: ("longtext", "textarea"), 3: ("choice", "radio"), 4: ("choice", "dropdown"),
         5: ("multichoice", "ticks")}
NO_INPUT = 8
SURVEY = 1
# the two ticks the position can switch on: name = id, shown by a POSITION_DATA flag
CONSENT = {"gdprConsent": ("is_consent_needed",
                           "I agree that you can keep my data for an extended time period so that it will be easier "
                           "for you to contact me about job opportunities."),
           "smsOptIn": ("is_sms_consent_needed", "I agree to receive SMS updates from {company} about this and future opportunities")}
QUESTION_ID = re.compile(r"^(q\d+_\d+)(?:_\d+)?$")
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
    return " ".join(str(s if s is not None else "").split())


def plain(markup) -> str:
    """Words of an explanation (HTML as the employer wrote it)."""
    return norm(htmllib.unescape(re.sub(r"<[^>]*>", " ", str(markup or ""))))


# --- the posting page's data, read without a browser ---

def page_data(html: str, name: str):
    start = re.search(rf"^\s*{name} = ", html, re.M)
    if not start:
        raise ValueError("Comeet's page carries no application data (a bot check, or not a posting page)")
    try:
        return json.JSONDecoder().raw_decode(html[start.end():])[0]
    except ValueError:
        raise ValueError(f"Comeet's {name} could not be read - the page changed") from None


def read_page(url: str) -> dict:
    r = httpx.get(application_url(url), headers={"User-Agent": cfg.USER_AGENT}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return {name: page_data(r.text, name) for name in ("COMPANY_DATA", "POSITION_DATA", "QUESTIONNAIRES_DATA")}


def own_boxes(settings: dict) -> list[dict]:
    """The form's own boxes the tenant's switches show, with whether each is required."""
    shown = (settings.get("application_form_settings") or {}).get("applicant_fields") or {}
    profile = shown.get("require_profile") or "none" if shown else "resume"
    out = []
    for name, (title, kind, key) in FIELDS.items():
        if shown:
            if name in SWITCH and SWITCH[name] not in shown:
                continue
        elif name not in DEFAULT_SHOWN:
            continue
        if name in ("firstName", "lastName"):
            required = True
        elif name == "cv":
            required = profile in REQUIRE_RESUME
        elif name == "linkedin":
            required = profile in REQUIRE_LINKEDIN
        else:
            required = shown.get(SWITCH[name]) is True if shown else name in ("email", "phone")
        out.append(question(name, title, kind, required, (), key, "comeet:field"))
    return out


def consent_ticks(position: dict, company: str) -> list[dict]:
    """The data-keeping and text-message ticks the position switches on: the user's, never filled."""
    out = []
    for name, (flag, words) in CONSENT.items():
        if position.get(flag):
            out.append(question(name, words.format(company=company), "yesno", False, ["Yes", "No"], None, "comeet:consent")
                       | {"on_page": True})
    return out


def read_questions(questionnaire: dict) -> list[dict]:
    """One questionnaire's questions; a question the page cannot address (no uid) is skipped."""
    if not isinstance(questionnaire, dict) or questionnaire.get("id") is None:
        return []
    asked = [q for q in questionnaire.get("questions") or [] if isinstance(q, dict) and q.get("uid") is not None]
    collapsed = (norm(questionnaire.get("name")) or "this questionnaire") if questionnaire.get("show_collapsed_in_application_form") \
        and not any(q.get("is_required") for q in asked) else None
    out = []
    for q in asked:
        if q.get("type") == NO_INPUT:
            continue
        kind, widget = TYPES.get(q.get("type"), ("text", "unknown"))
        options = [o for o in q.get("options") or [] if isinstance(o, dict) and o.get("uid") is not None]
        titles = [norm(o.get("title")) for o in options]
        if kind == "choice" and widget == "radio" and sorted(titles) == ["No", "Yes"]:
            kind = "yesno"
        field = norm(q.get("title"))
        # the words that decide what the question is (consent, voluntary ...) include the lines under it
        title = " - ".join(t for t in (field, plain(q.get("explanation")), plain(q.get("fineprint"))) if t)
        item = question(f"q{questionnaire['id']}_{q['uid']}", title, kind, bool(q.get("is_required") or q.get("isRequired")),
                        titles, key_from_title(title, kind), f"comeet:{widget}")
        item |= {"field": field, "option_uids": [o["uid"] for o in options]}
        if collapsed:
            item["collapsed"] = collapsed
        out.append(item)
    return out


def from_page(data: dict) -> list[dict]:
    """The shared questions, in page order: the form's own boxes, the two ticks, each questionnaire's questions."""
    position = data["POSITION_DATA"]
    if not position:
        raise ValueError("posting not found on Comeet - it may have closed")
    company = data["COMPANY_DATA"] or {}
    out = own_boxes(company) + consent_ticks(position, norm(company.get("name")) or "the employer")
    for questionnaire in data["QUESTIONNAIRES_DATA"] or []:
        survey = isinstance(questionnaire, dict) and questionnaire.get("specific_type") == SURVEY
        for item in read_questions(questionnaire):
            leave = lone_tick(item) or (survey and not asks_voluntary([item]))  # a survey the saved answers cover stays fillable
            out.append(item | {"on_page": True} if leave else item)
    return out


def lone_tick(q: dict) -> bool:
    """One option to tick: an agreement or an acknowledgement, the user's own whatever it says."""
    return q["kind"] == "multichoice" and len(q["options"]) == 1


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
        return f"can't tell if the posting is open - {e}"
    return None if data["POSITION_DATA"] else "the posting is no longer on Comeet - it may have closed"


# --- the form in the browser ---

def form_frame(page):
    """The application form's frame: named comeet-applyform-<n> and holding the first-name box. The refer-a-friend
    form shares the template, so the box alone is not enough."""
    for frame in page.frames:
        if frame is not page.main_frame and frame.name.startswith(FRAME_PREFIX):
            with contextlib.suppress(Exception):
                if frame.locator(FORM_BOX).count():
                    return frame
    return None


def frame_drawn(page) -> bool:
    return any(f is not page.main_frame and f.name.startswith(FRAME_PREFIX) for f in page.frames)


def recover(page, url: str) -> None:
    """Open the form. The Apply button is removed once the form is open, so it is pressed only while no application
    frame exists; a frame already drawn is waited for."""
    if not frame_drawn(page):
        page.locator(APPLY_BUTTON).first.click(timeout=10000)
    end = time.monotonic() + FORM_WAIT_S
    while not form_frame(page) and time.monotonic() < end:
        page.wait_for_timeout(250)


# every box the form shows, by what names it: the form's own name, a questionnaire's radio / tick set (its name
# carries the question), the two consent ticks (by id), or the title a text / dropdown box is named by
IDS = """() => {
  const out = [];
  for (const e of document.querySelectorAll('#applyForm input, #applyForm textarea, #applyForm a[dropdown-toggle]')) {
    const name = e.name || (['gdprConsent', 'smsOptIn'].includes(e.id) ? e.id : '');
    if (!name || ['hidden', 'submit', 'button'].includes(e.type)) continue;
    const m = /^(q\\d+_\\d+)_\\d+$/.exec(name);
    const id = m && e.type === 'checkbox' ? m[1] : name;
    if (!out.includes(id)) out.push(id);
  }
  return out; }"""
# marks the one box named by the title; returns how many carry it
FIND = """([title, mark]) => {
  document.querySelectorAll(`[${mark}]`).forEach(e => e.removeAttribute(mark));
  const plain = s => s.replace(/\\s+/g, ' ').trim();
  const boxes = [...document.querySelectorAll('#applyForm input[type=text], #applyForm textarea, #applyForm a[dropdown-toggle]')]
    .filter(e => plain(e.name) === title);
  if (boxes.length === 1) boxes[0].setAttribute(mark, title);
  return boxes.length;
}"""


def ids_on_page(page) -> list[str]:
    """Question ids the page shows; a title-named box the page data lacks is kept as `label:<title>`."""
    frame = form_frame(page)
    if frame is None:
        return []
    try:
        by_title = {q["field"]: q["id"] for q in questions(page.url) if q.get("field")}
    except (ValueError, httpx.HTTPError):
        by_title = {}
    return [i if i in FIELDS or QUESTION_ID.match(i) or i in CONSENT else by_title.get(norm(i), f"label:{norm(i)}")
            for i in frame.evaluate(IDS)]


def titled(frame, q: dict):
    """The text / dropdown box named by the question's title -> (box, how many boxes carry that title)."""
    count = frame.evaluate(FIND, [q["field"], MARK])
    return frame.locator(f"[{MARK}]").first, count


def ticks(frame, q: dict) -> tuple[list, list[str]]:
    """A radio or tick set: each offered option's input (found by its option uid in the id) and its title."""
    base = q["id"][1:]
    members = [frame.locator(f'input[id="{base}_{uid}"]').first for uid in q["option_uids"]]
    return members, [norm(o) for o in q["options"]]


def wanted(q: dict) -> list[str]:
    value = q["answer"]
    if isinstance(value, list):
        return [norm(v) for v in value]
    return [("Yes" if dom.yes(value) else "No") if q["kind"] == "yesno" else norm(value)]


def put_menu(frame, toggle, want: str) -> str:
    """Comeet's dropdown: the toggle opens a list of links; the one that is the answer is clicked."""
    toggle.scroll_into_view_if_needed()
    toggle.click()
    items = toggle.locator("xpath=ancestor::*[@dropdown][1]").locator("ul li a")
    words = [norm(t) for t in items.evaluate_all("els => els.map(e => e.firstElementChild ? e.firstElementChild.innerText : e.innerText)")]
    if want not in words:
        toggle.click()
        return f"ASK no option '{want}'; offered: {', '.join(words)[:200]}"
    items.nth(words.index(want)).click()
    frame.page.wait_for_timeout(200)
    got = norm(toggle.inner_text())
    return "ok" if got == want else f"FAIL shows '{got}'"


def phone_wanted(value) -> str | None:
    """The number as digits with its country code: +<code> ... as given, ten digits as US / Canada (+1)."""
    v, d = str(value).strip(), dom.digits(str(value))
    if v.startswith("+"):
        return d if 8 <= len(d) <= 15 else None
    if len(d) == 10:
        return "1" + d
    return d if len(d) == 11 and d.startswith("1") else None


def phone_holds(frame, box, want: str) -> bool:
    """The flag's dial code and the box's own digits are, together, exactly the number."""
    flag = frame.locator('button[aria-label="Selected country"]').first
    code = re.search(r"\+(\d+)", flag.inner_text()) if flag.count() else None
    return bool(code) and code.group(1) + dom.digits(box.input_value()) == want


def put_phone(frame, box, value) -> str:
    """The flag starts on the country the server detected, so the number goes in with its +<code>: the box switches
    the flag and keeps the rest. Read back: the flag's code + the box's digits."""
    want = phone_wanted(value)
    if want is None:
        return f"ASK '{value}' needs its country code (+44 ...) - the phone box takes it from the number"
    box.fill("+" + want)
    box.evaluate("e => { e.dispatchEvent(new Event('change', {bubbles: true})); e.blur(); }")
    return "ok" if phone_holds(frame, box, want) else f"FAIL shows '{box.input_value()}'"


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
    kind, value, native = q["kind"], q["answer"], q.get("native") or ""
    if native == "comeet:field":
        box = frame.locator(f'#applyForm [name="{q["id"]}"]').first
        if not box.count():
            return False
        if kind == "file":  # form.recheck leaves files to the upload's own check
            return True
        return phone_holds(frame, box, phone_wanted(value) or "") if kind == "phone" else box.input_value() == str(value)
    if native in ("comeet:radio", "comeet:ticks"):
        return ticks_hold(frame, q)
    box, count = titled(frame, q)
    if count == 0 and native == "comeet:dropdown":
        return ticks_hold(frame, q)  # the phone layout draws a dropdown as radios
    if count != 1:
        return False
    if native == "comeet:dropdown":
        return norm(box.inner_text()) == wanted(q)[0]
    return box.input_value() == str(value)


def ticks_hold(frame, q: dict) -> bool:
    members, names = ticks(frame, q)
    want = wanted(q)
    return bool(members) and all(m.count() == 1 and (n in want) == m.evaluate("e => e.checked") for m, n in zip(members, names))


def fill(page, q: dict, resume_file: str | None) -> str:
    kind, value, native = q["kind"], q["answer"], q.get("native") or ""
    if q.get("on_page") or signs(q["title"]) or native == "comeet:consent":
        return left_on_page(q)  # an agreement, an acknowledgement or a voluntary survey: the user's
    if native == "comeet:unknown":
        return f"ASK a box Job Finder doesn't fill ({q['title']}) - the user answers it on the page"
    if q.get("collapsed"):
        return f"ASK the questionnaire '{q['collapsed']}' is folded on the page - the user opens it and answers there"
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
        return put_ticks(frame, q)
    box, count = titled(frame, q)
    if count > 1:
        return f"ASK {count} boxes carry the title '{q['field']}' - the user answers them on the page"
    if count == 0:
        return put_ticks(frame, q) if native == "comeet:dropdown" and ticks(frame, q)[0][0].count() else "FAIL question not on page"
    if native == "comeet:dropdown":
        return put_menu(frame, box, wanted(q)[0])
    box.scroll_into_view_if_needed()
    return dom.put_text(box, str(value), kind, editable=False)


def put_ticks(frame, q: dict) -> str:
    members, names = ticks(frame, q)
    if not members or any(m.count() != 1 for m in members):
        return "FAIL question not on page"
    return dom.put_ticks(members, names, wanted(q), role=False, single=q["kind"] != "multichoice")
