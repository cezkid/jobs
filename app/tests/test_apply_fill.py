"""Each filler types into a copy of its system's form in a real headless Chrome, served from this computer; the page is
read back, never the filler's word."""
import contextlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from apply import browser, dom, form, questions
from apply.systems import ashby, greenhouse, jazzhr, lever, oracle, workable

FORM = Path(__file__).parent / "fixtures" / "dom" / "greenhouse-form.html"
ASHBY_FORM = FORM.with_name("ashby-form.html")
ASHBY_PATH = "/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a/application"
ASHBY_EDUCATION_PATH = "/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a/education"
LEVER_FORM = FORM.parent.parent / "lever" / "tenant-a.html"
ORACLE_PAGES = {f"/oracle/{name}": FORM.parent.parent / "oracle" / name for name in ("start-box.html", "step-1.html", "step-4.html")}
LEVER_PATH = "/acme/1b2c3d4e-5f60-4718-9a0b-1c2d3e4f5a6b/apply"
# what Lever's own scripts do that its saved form lacks: the place search offers towns 300 ms after
# typing stops (a pick = the town in the box + Lever's own record; typing again drops the record), a
# chosen resume shows its verdict 500 ms later; the verdicts + search notes hidden until then
LEVER_BEHAVES = """<style>.resume-upload-failure, .resume-upload-working, .resume-upload-success, .resume-upload-oversize,
  .dropdown-no-results, .dropdown-loading-results {display: none}</style>
<script>
const box = document.getElementById("location-input"), pick = document.getElementById("selected-location"),
  results = document.querySelector(".dropdown-results"), file = document.getElementById("resume-upload-input");
const PLACES = ["Austin, Texas, United States", "Austin, Minnesota, United States", "Boston, Massachusetts, United States"];
let typing;
box.addEventListener("input", () => {
  pick.value = ""; results.replaceChildren(); clearTimeout(typing);
  typing = setTimeout(() => { const t = box.value.trim().toLowerCase();
    for (const p of PLACES.filter((p) => t && p.toLowerCase().startsWith(t))) {
      const d = document.createElement("div"); d.textContent = p; results.append(d); } }, 300); });
results.addEventListener("click", (ev) => { const d = ev.target.closest(".dropdown-results > div");
  if (d) { box.value = d.textContent; pick.value = JSON.stringify({name: d.textContent}); results.replaceChildren(); } });
file.addEventListener("change", () => setTimeout(() => {
  document.querySelector(".visible-resume-upload .filename").textContent = file.files[0] ? file.files[0].name : "";
  document.querySelector(".resume-upload-success").style.display = "inline"; }, 500));
</script>"""
JAZZHR_FORM = FORM.parent.parent / "jazzhr" / "tenant-b.html"
JAZZHR_PATH = "/apply/AbCdE00001/Test-Role"
# what JazzHR's own page does that its saved form lacks: class none hides, "Attach resume" swaps the
# paste / attach choice for the file box (its href="#" link)
JAZZHR_BEHAVES = """<style>.none {display: none}</style>
<script>
document.getElementById("resumator-choose-upload").addEventListener("click", (e) => { e.preventDefault();
  document.getElementById("resumator-resume-options").classList.add("none");
  document.getElementById("resumator-resume-upload-wrapper").classList.remove("none"); });
</script>"""
WORKABLE_FORM = FORM.with_name("workable-form.html")
WORKABLE_PATH = "/acme/j/1A2B3C4D5E/apply/"
# what the live page has that the hand-built form lacks: Workable's cookie dialog over the whole form on load
# (data-ui=cookie-consent, role=dialog, aria-modal, grey overlay - 2 tenants, plan-k8n.7); its buttons do
# nothing here (the filler never clicks them)
WORKABLE_BEHAVES = """<div data-ui="cookie-consent" role="dialog" aria-modal="true"
  style="position: fixed; inset: 0; z-index: 10; background: rgba(0, 0, 0, .4)">
  <div style="position: absolute; left: 0; right: 0; bottom: 0; background: #fff; padding: 12px">
    This website uses cookies to enhance your experience.
    <button type="button">Accept all</button><button type="button">Decline all</button>
    <button type="button">Cookies settings</button></div></div>"""
BAMBOOHR_FORM = FORM.with_name("bamboohr-form.html")
BAMBOOHR_PATH = "/careers/101"
MANATAL_FORM = FORM.parent.parent / "manatal" / "apply.html"
MANATAL_PATH = "/acme/job/AB12CD34/apply"
BREEZY_FORM = FORM.parent.parent / "breezy" / "apply.html"
BREEZY_PATH = "/p/0a1b2c3d4e5f-software-engineer/apply"
TEAMTAILOR = FORM.parent.parent / "teamtailor"
# tenant -> its form's link; each frame wrapped as test_apply_teamtailor's open_form does, page.js beside it
TEAMTAILOR_PATHS = {t: f"/jobs/70000{n}-software-engineer/applications/new" for n, t in enumerate("abc", 1)}
# a same-site frame, another site's frame (the same server by its other name), open + closed shadow roots
FRAMES_PATH = "/dom/frames-shadow.html"


# the form's own request that readies its file box: answered after this many seconds (Greenhouse asks
# its storage form once the page has loaded, plan-29g.25)
PRESIGNED = {"after": 1.5}


@pytest.fixture(scope="module")
def site():
    """The form on this computer -> its link."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/uncacheable_attributes/presigned_fields?"):
                time.sleep(PRESIGNED["after"])
                body, kind = b'{"resume": {}}', "application/json"
            else:
                page = {"/acme/jobs/1": FORM, ASHBY_PATH: ASHBY_FORM,
                        ASHBY_EDUCATION_PATH: FORM.with_name("ashby-education.html"), BAMBOOHR_PATH: BAMBOOHR_FORM,
                        MANATAL_PATH: MANATAL_FORM, BREEZY_PATH: BREEZY_FORM,
                        FRAMES_PATH: FORM.with_name("frames-shadow.html"),
                        FRAMES_PATH.replace("shadow", "inner"): FORM.with_name("frames-inner.html"),
                        **ORACLE_PAGES}.get(self.path)
                body, kind = (page.read_bytes() if page else None), "text/html; charset=utf-8"
                if self.path == JAZZHR_PATH:
                    form = JAZZHR_FORM.read_text(encoding="utf-8")
                    body = ("<!doctype html><html><head><meta charset=utf-8><title>Test Role - Acme</title></head><body>"
                            f"{form}{JAZZHR_BEHAVES}</body></html>").encode()
                if self.path == WORKABLE_PATH:
                    body = WORKABLE_FORM.read_text(encoding="utf-8").replace("</body>", f"{WORKABLE_BEHAVES}</body>").encode()
                if self.path == "/page.js":
                    body, kind = (TEAMTAILOR / "page.js").read_bytes(), "text/javascript"
                for tenant, path in TEAMTAILOR_PATHS.items():
                    if self.path == path:
                        body = ('<html><head><style>.hidden{display:none}</style></head><body>'
                                + (TEAMTAILOR / f"tenant-{tenant}.html").read_text(encoding="utf-8")
                                + '<script src="/page.js"></script></body></html>').encode()
                if self.path == LEVER_PATH:
                    form = LEVER_FORM.read_text(encoding="utf-8")
                    body = ("<!doctype html><html><head><meta charset=utf-8><title>Apply - Acme</title></head><body>"
                            f"{form}{LEVER_BEHAVES}</body></html>").encode()
            with contextlib.suppress(OSError):  # the tab moved on while it waited
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body or b"")

        def do_POST(self):
            # Workable's storage + BambooHR's upload stand-ins: a chosen resume goes here at once
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = {"/workable-upload.json": b'{"url": "/stored/resume"}',
                    "/bamboohr-upload.json": BAMBOOHR_FORM.with_name("bamboohr-upload.json").read_bytes()}.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/acme/jobs/1"
    server.shutdown()
    server.server_close()


# waits that a page served from this computer needs
LOCAL_PAGE_CLICK_MS, LOCAL_PAGE_SHOWN_MS = 300, 500


def asked(id, title, kind, answer, key=None, options=(), native=None):
    return questions.question(id, title, kind, True, options, key, native) | {"answer": answer}


ANSWERS = [asked("first_name", "First Name", "text", "Ada", key="first_name"),
           asked("email", "Email", "email", "ada@example.com", key="email"),
           asked("question_5", "Country of residence", "choice", "Canada", options=["Canada", "Cameroon"]),
           # the page empties it once, 800 ms after the pick: read back, filled again, it holds
           asked("question_6", "Sponsorship", "yesno", "No", options=["Yes", "No"]),
           # the page empties every pick: never an ok the page doesn't show (plan-29g.20)
           asked("question_7", "How did you hear about this job?", "choice", "Referral", options=["Career Fair", "Referral"]),
           asked("question_100[]", "Employment Preference", "multichoice", ["Part Time", "Contract"]),
           asked("resume", "Resume/CV", "file", True, key="resume")]


@pytest.fixture(scope="module")
def playwright_chrome():
    """Playwright's own headless Chrome."""
    pw = pytest.importorskip("playwright.sync_api")
    try:
        exe = browser.chrome()
    except SystemExit:
        pytest.skip("Chrome not installed")
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, headless=True)
        yield b
        b.close()


@contextlib.contextmanager
def form_page(playwright_chrome, url):
    """The form in a new tab of the headless Chrome, loaded."""
    context = playwright_chrome.new_context()
    try:
        page = context.new_page()
        page.goto(url)
        yield page
    finally:
        context.close()


def test_fills_greenhouse(site, playwright_chrome, tmp_path, monkeypatch):
    monkeypatch.setattr(form, "SETTLE_MS", 1500)  # past the page's 800 ms drop, quicker than live
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with form_page(playwright_chrome, site) as page:
        assert page.url == site and form.closed(page) is None
        page.locator(greenhouse.READY).first.wait_for(timeout=5000)
        report, extra = form.fill_page(page, greenhouse, ANSWERS, str(resume), None)
        got = dict(report)
        # a slow run sees it empty at the pick's own read-back ("not selected"), else at recheck: FAIL either way
        assert got.pop("question_7").startswith("FAIL ")
        assert got == {q["id"]: "ok" for q in ANSWERS if q["id"] != "question_7"} and extra == []
        # read back off the page itself, not the filler's word: the old name replaced, not added to
        assert page.evaluate("document.getElementById('first_name').value") == "Ada"
        assert page.evaluate("document.getElementById('email').value") == "ada@example.com"
        shown = "id => document.getElementById(id).closest('.select__control').querySelector('.select__single-value')?.innerText"
        assert [page.evaluate(f"({shown})('question_{n}')") for n in (5, 6, 7)] == ["Canada", "No", None]
        assert page.evaluate("[...document.querySelectorAll('[name=\"question_100[]\"]')].map(b => b.checked)") == [False, True, True]
        assert page.evaluate("document.getElementById('resume').files[0].name") == resume.name


def ashby_url(site):
    return site.replace("/acme/jobs/1", ASHBY_PATH)


ASHBY_ANSWERS = [asked("_systemfield_name", "Name", "text", "Ada Lovelace", key="name"),
                 asked("_systemfield_email", "Email", "email", "ada@example.com", key="email"),
                 asked("q_phone", "Phone", "phone", "555-0100"),
                 asked("q_why", "Why Acme?", "longtext", "Their own words."),
                 # pressed 200 ms after the click; a second click clears
                 asked("q_sponsor", "Will you require sponsorship?", "yesno", "No", options=["Yes", "No"]),
                 # ticked 200 ms after the label's click; a second click clears
                 asked("q_years", "Years of experience", "choice", "8+", options=["0-2", "3-5", "8+"]),
                 asked("q_stack", "Which do you use?", "multichoice", ["Python", "SQL"]),
                 asked("q_country", "Country", "choice", "United States"),
                 # the page empties every pick 800 ms later: never an ok the page doesn't show
                 asked("q_region", "Region", "choice", "West"),
                 asked("q_city", "Location", "location", "Austin, Texas"),
                 asked("_systemfield_resume", "Resume", "file", True, key="resume")]
# each box's value or tick, pressed buttons, the file name shown - read off the page, never the filler's word
ASHBY_SHOWN = ("es => es.map(e => e.matches('input[type=radio], input[type=checkbox]') ? e.checked"
               " : e.matches('button') ? e.getAttribute('aria-pressed') : e.matches('input[type=file]') ? e.files.length"
               " : 'value' in e ? e.value : e.innerText)")


def test_fills_ashby(site, playwright_chrome, tmp_path, monkeypatch):
    # ashby.fill + holds + form.fill_page: a second
    # fill changes nothing (a chosen Yes / No or radio clicked again would clear)
    monkeypatch.setattr(form, "SETTLE_MS", 1200)  # past the page's 800 ms drop
    monkeypatch.setattr(ashby, "ERROR_WAIT_MS", 500)
    monkeypatch.setattr(ashby, "SAVE_START_MS", 0)  # this page fires no save request per box
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with form_page(playwright_chrome, ashby_url(site)) as page:
        page.locator(ashby.READY).first.wait_for(timeout=5000)
        assert form.closed(page, ashby) is None
        report, extra = form.fill_page(page, ashby, ASHBY_ANSWERS, str(resume), None)
        done = dict(report)
        assert extra == []
        page.wait_for_timeout(300)
        once = page.eval_on_selector_all("form input, form textarea, form button, form .name", ASHBY_SHOWN)
        assert [ashby.fill(page, q, None) for q in ASHBY_ANSWERS if q["kind"] != "file" and q["id"] != "q_region"] == ["ok"] * 9
        page.wait_for_timeout(300)
        assert page.eval_on_selector_all("form input, form textarea, form button, form .name", ASHBY_SHOWN) == once
        shown = once
        assert [q["id"] for q in ASHBY_ANSWERS if q["kind"] != "file" and not ashby.holds(page, q)] == ["q_region"]
    assert done == {q["id"]: "ok" for q in ASHBY_ANSWERS} | {"q_region": "FAIL answer dropped after filling - fill it by hand"}
    assert shown == ["Ada Lovelace", "ada@example.com", "555-0100", "Their own words.", "false", "true",
                               False, False, True, True, True, False, "United States", "", "Austin, TX, United States",
                               f"{resume.name} Replace", 1]


def test_fills_ashby_education(site, playwright_chrome, monkeypatch):
    # two schools' blocks (same ids in each, school 2 through "+ Add Education")
    monkeypatch.setattr(form, "SETTLE_MS", 300)
    monkeypatch.setattr(ashby, "SAVE_START_MS", 0)  # this page fires no save request per box
    job = {"applicationForm": {"sections": [{"fieldEntries": [{"isRequired": True, "field": {
        "path": ashby.EDUCATION_PATH, "title": "Education History", "type": "EducationHistory", "schoolName": "required",
        "degree": "optional", "major": "optional", "startDate": "optional", "endDate": "optional"}}]}]}}
    schools = [{"institution": "New York University", "degree": "BS", "field": "Economics", "end": "2020-05"},
               {"institution": "Massachusetts Institute of Technology", "degree": "MS", "field": "Computer Science",
                "end": "2022-06"}]
    drafted = questions.draft(ashby.from_form(job, 2), {}, schools=schools)
    with form_page(playwright_chrome, site.replace("/acme/jobs/1", ASHBY_EDUCATION_PATH)) as page:
        page.locator(ashby.READY).first.wait_for(timeout=5000)
        report, extra = form.fill_page(page, ashby, drafted, None, None)
        done = dict(report)
        assert extra == ["_systemfield_name"]
        shown = page.eval_on_selector_all(
            "form input, form select", "es => es.map(e => e.tagName === 'SELECT' ? (e.value ? e.selectedOptions[0].text"
            " : '') : e.type === 'checkbox' ? e.checked : e.value)")
    assert done == {q["id"]: "ok" for q in drafted}
    assert shown == [
        "", "New York University", "Bachelor of Science", "Economics", "", "", "May", "2020", False,
        "Massachusetts Institute of Technology", "Master of Science", "Computer Science", "", "", "June", "2022", False]


def lever_url(site):
    return site.replace("/acme/jobs/1", LEVER_PATH)


# tenant A's own questions, each kind answered once: radios, a dropdown, ticks, text, a place, the resume;
# the rest left blank (skipped, as an unanswered one is)
LEVER_GIVEN = {"resume": True, "name": "Ada Lovelace", "email": "ada@example.com", "phone": "555-0100",
               "location": "Austin, Texas", "urls[LinkedIn]": "https://www.linkedin.com/in/ada",
               "Are you authorized to work in the United States?": "Yes",
               "Will you require sponsorship for employment now or": "No",
               "If yes, what type of sponsorship?": "None needed.",
               "Acme provides technology": "Other", "How did you hear about us?": "LinkedIn Post",
               "Please state your full legal name:": "Ada King Lovelace",
               "Are you local to or willing to relocate?": "Yes",
               "What office(s) would you be willing to relocate to": ["Boston, MA", "International"],
               "eeo[gender]": "Decline to self-identify", "eeo[race]": "Asian (Not Hispanic or Latino)",
               "eeo[disability]": "I do not want to answer", "eeo[disabilitySignature]": "Ada Lovelace"}


def lever_answers() -> list[dict]:
    out = []
    for q in lever.from_page(LEVER_FORM.read_text(encoding="utf-8")):
        given = [v for k, v in LEVER_GIVEN.items() if k == q["id"] or q["title"].startswith(k)]
        out.append(q | {"answer": given[0] if given else ""})
    assert sum(1 for q in out if q["answer"] != "") == len(LEVER_GIVEN)
    return out


# each box's value or tick, each list's picked texts, Lever's own place record + the resume verdict shown -
# read off the page, never the filler's word
LEVER_SHOWN = ("es => es.map(e => e.matches('input[type=radio], input[type=checkbox]') ? e.checked"
               " : e.matches('select') ? [...e.selectedOptions].map(o => o.text.trim()).join('|')"
               " : e.matches('input[type=file]') ? e.files.length : e.value)"
               ".concat([document.getElementById('selected-location').value,"
               " document.querySelector('.visible-resume-upload .filename').textContent])")
LEVER_BOXES = "#application-form input:not([type=hidden]), #application-form select, #application-form textarea"


def test_fills_lever(site, playwright_chrome, tmp_path, monkeypatch):
    # lever.fill + holds + form.fill_page on tenant A's saved form: every
    # answer read back, a second fill changes nothing (a tick clicked again would clear)
    monkeypatch.setattr(form, "SETTLE_MS", 1000)
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    qs = lever_answers()
    answered = [q for q in qs if q["answer"] != ""]
    again = [q for q in answered if q["kind"] != "file" and q.get("native") != "eeo:signature"]
    with form_page(playwright_chrome, lever_url(site)) as page:
        assert form.closed(page, lever) is None
        report, extra = form.fill_page(page, lever, qs, str(resume), None)
        done = dict(report)
        assert extra == []
        page.wait_for_timeout(300)
        once = page.eval_on_selector_all(LEVER_BOXES, LEVER_SHOWN)
        assert [lever.fill(page, q, None) for q in again] == ["ok"] * len(again)
        page.wait_for_timeout(500)  # past the place search's own wait
        assert page.eval_on_selector_all(LEVER_BOXES, LEVER_SHOWN) == once
        shown = once
        assert [q["id"] for q in again if not lever.holds(page, q)] == []
    assert done == {q["id"]: "ok" for q in answered} | {"eeo[disabilitySignature]": questions.left_on_page(
        next(q for q in qs if q["id"] == "eeo[disabilitySignature]"))}
    # what shows, empty boxes + clear ticks left out: the file, text boxes, ticks (Yes, No, Other, LinkedIn Post,
    # Boston, International, Asian), lists (veteran left at its own "Select ..."), Lever's place record, its verdict
    assert [v for v in shown if v not in ("", False, 0)] == [
        1, "Ada Lovelace", "ada@example.com", "555-0100", "Austin, Texas, United States", "https://www.linkedin.com/in/ada",
        True, True, "None needed.", True, True, "Ada King Lovelace", "Yes", True, True, "Decline to self-identify", True,
        "Select ...", "I do not want to answer", '{"name":"Austin, Texas, United States"}', resume.name]


def jazzhr_url(site):
    return site.replace("/acme/jobs/1", JAZZHR_PATH)


# tenant B's own questions, each kind answered once: contact + address boxes, upper-case YES / NO lists,
# Yes / No as two ticks, the attestation tick (left to the applicant), a voluntary list, the resume
JAZZHR_GIVEN = {"resume": True, "first_name": "Ada", "last_name": "Lovelace", "email": "ada@example.com",
                "phone": "555-0100", "street": "1 Main St", "city": "Austin", "state": "TX", "zip": "78701",
                "I understand": "Yes", "Desired/expected": "90000", "Are you currently, or have you ever": "No",
                "Do you currently have a non-compete": "Yes", "Do you need, or will you need": "No",
                "Do you live in the geographical": "Yes", "Race/Ethnicity": "Asian, not Hispanic or Latino"}


def jazzhr_answers() -> list[dict]:
    out = []
    for q in jazzhr.from_html(JAZZHR_FORM.read_text(encoding="utf-8")):
        given = [v for k, v in JAZZHR_GIVEN.items() if k == q.get("key") or q["title"].startswith(k)]
        out.append(q | {"answer": given[0] if given else ""})
    assert sum(1 for q in out if q["answer"] != "") == len(JAZZHR_GIVEN)
    return out


# each box's value or tick, each list's shown text, the file's name, whether the file box shows - read off
# the page, never the filler's word
JAZZHR_SHOWN = ("es => es.map(e => e.type === 'checkbox' ? e.checked : e.matches('select') ? e.selectedOptions[0].text"
                " : e.type === 'file' ? (e.files[0] || {}).name || '' : e.value)"
                ".concat([!document.getElementById('resumator-resume-upload-wrapper').classList.contains('none')])")
JAZZHR_BOXES = "#form_submit_new_resume input:not([type=hidden]), #form_submit_new_resume select, #form_submit_new_resume textarea"


def test_fills_jazzhr(site, playwright_chrome, tmp_path, monkeypatch):
    # jazzhr.fill + holds + form.fill_page on tenant B's saved form: every
    # answer read back, a second fill changes nothing (a tick clicked again would clear)
    monkeypatch.setattr(form, "SETTLE_MS", 300)
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    qs = jazzhr_answers()
    answered = [q for q in qs if q["answer"] != ""]
    attest = next(q for q in qs if q["title"].startswith("I understand"))
    again = [q for q in answered if q["kind"] != "file" and q is not attest]
    with form_page(playwright_chrome, jazzhr_url(site)) as page:
        assert form.closed(page, jazzhr) is None
        report, extra = form.fill_page(page, jazzhr, qs, str(resume), None)
        done = dict(report)
        assert extra == []
        once = page.eval_on_selector_all(JAZZHR_BOXES, JAZZHR_SHOWN)
        assert [jazzhr.fill(page, q, None) for q in again] == ["ok"] * len(again)
        assert page.eval_on_selector_all(JAZZHR_BOXES, JAZZHR_SHOWN) == once
        shown = once
        assert [q["id"] for q in again if not jazzhr.holds(page, q)] == []
    assert done == {q["id"]: "ok" for q in answered} | {attest["id"]: questions.left_on_page(attest)}
    # what shows, empty boxes + clear ticks left out: contact + address, the file, the referral box left
    # empty, salary, NO / YES as the page writes them, ticks (NO, YES), gender left at its own "Decline",
    # race, the file box shown by "Attach resume"
    assert [v for v in shown if v not in ("", False)] == [
        "Ada", "Lovelace", "ada@example.com", "555-0100", "1 Main St", "Austin", "TX", "78701", resume.name,
        "90000", "NO", "YES", True, True, "Decline to answer", "Asian, not Hispanic or Latino", True]


def workable_url(site):
    return site.replace("/acme/jobs/1", WORKABLE_PATH)


# the hand-built form's questions, each kind answered once: text boxes, YES / NO + single-choice radios, ticks,
# both dropdowns, the resume
WORKABLE_ANSWERS = [
    asked("firstname", "First name", "text", "Ada", key="first_name", native="firstname"),
    asked("lastname", "Last name", "text", "Lovelace", key="last_name", native="lastname"),
    asked("email", "Email", "email", "ada@example.com", key="email", native="email"),
    asked("phone", "Phone", "phone", "555-0100", key="phone", native="phone"),
    # prefilled by the page, never the user's answer: left as it shows
    asked("address", workable.PREFILLED, "location", "", key="location", native="address"),
    asked("summary", "Summary", "longtext", "Built the monthly reports.", native="summary"),
    asked("QA_1", "Why Acme?", "longtext", "Their own words.", native="QA:paragraph"),
    asked("QA_2", "Expected salary", "number", "90000", native="QA:number"),
    asked("QA_3", "Are you authorized to work in the US?", "yesno", "Yes", options=["Yes", "No"], native="QA:boolean"),
    asked("QA_4", "Do you need adjustments?", "choice", "No", options=["Yes - please add details below", "No"],
          native="QA:multiple"),
    asked("CA_9", "Which shifts can you work?", "multichoice", ["Weekends", "Holiday"],
          options=["Weekends", "Evenings", "Holiday"], native="CA:multiple:152176,152177,152178"),
    asked("CA_1", "Highest degree", "choice", "Associate", options=["High School/GED", "Associate", "Bachelor's"],
          native="CA:dropdown"),
    asked("CA_2", "Are you 18 or older?", "yesno", "No", options=["Yes", "No"], native="CA:dropdown"),
    asked("resume", "Resume", "file", True, key="resume", native="resume")]
# each box's value or tick, each radio's aria-checked, each list's shown pick, the resume box's words - read off
# the page, never the filler's word
WORKABLE_SHOWN = ("es => es.map(e => ['checkbox', 'radio'].includes(e.type) ? e.checked : e.type === 'file' ? e.files.length : e.value)"
                  ".concat([...document.querySelectorAll('[role=radio]')].map(r => r.getAttribute('aria-checked')),"
                  " [document.querySelector('[data-ui=\"section-fields\"] > :has([data-ui=\"resume\"]) .file').textContent])")
WORKABLE_BOXES = "#application input:not([type=hidden]), #application textarea"


def test_fills_workable(site, playwright_chrome, tmp_path, monkeypatch):
    # workable.fill + holds + form.fill_page, under the cookie dialog as measured:
    # every answer read back, a second fill changes nothing
    monkeypatch.setattr(form, "SETTLE_MS", 300)
    monkeypatch.setattr(workable, "ERROR_WAIT_MS", 500)
    monkeypatch.setattr(workable, "OPEN_CLICK_MS", LOCAL_PAGE_CLICK_MS)  # the covered first click times out on this page by design
    monkeypatch.setattr(workable, "OPEN_SHOWN_MS", LOCAL_PAGE_SHOWN_MS)
    monkeypatch.setattr(workable, "PICK_CLICK_MS", LOCAL_PAGE_CLICK_MS)
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    answered = [q for q in WORKABLE_ANSWERS if q["answer"] != ""]
    again = [q for q in answered if q["kind"] != "file"]
    with form_page(playwright_chrome, workable_url(site)) as page:
        assert form.closed(page, workable) is None
        # the dialog is what a click at a list's middle meets, as on the live page
        assert page.evaluate("""() => { const b = document.querySelector('[data-ui=CA_1] [role=combobox]');
          b.scrollIntoView({block: 'center'}); const r = b.getBoundingClientRect();
          return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2).closest('[role=dialog]') !== null; }""")
        report, extra = form.fill_page(page, workable, WORKABLE_ANSWERS, str(resume), None)
        done = dict(report)
        assert extra == []
        once = page.eval_on_selector_all(WORKABLE_BOXES, WORKABLE_SHOWN)
        assert [workable.fill(page, q, None) for q in again] == ["ok"] * len(again)
        page.wait_for_timeout(300)
        assert page.eval_on_selector_all(WORKABLE_BOXES, WORKABLE_SHOWN) == once
        shown = once
        assert [q["id"] for q in answered if not workable.holds(page, q)] == []
    assert done == {q["id"]: "ok" for q in answered}
    # what shows, empty boxes + clear ticks left out: contact, the page's own address, the resume chosen,
    # summary, both answers, the inputs under YES + No, ticks (Weekends, Holiday), both picks, YES + No as
    # Workable marks them, the stored file's name
    assert [v for v in shown if v not in ("", False, 0, "false")] == [
        "Ada", "Lovelace", "ada@example.com", "555-0100", "Example City", 1, "Built the monthly reports.",
        "Their own words.", "90000", True, True, True, True, "Associate", "No", "true", "true", resume.name]


def test_upload_waits_for_the_page_to_ready_its_file_box(site, playwright_chrome, tmp_path):
    # owner's run: a file chosen as the form showed got the page's own error, the name never came
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    q = asked("resume", "Resume/CV", "file", True, key="resume")
    error, name = "document.getElementById('resume-error').innerText", "document.querySelector('.file-upload__filename').innerText"
    with form_page(playwright_chrome, site) as page:
        page.locator("#resume").set_input_files(str(resume))  # as the fill did: no wait
        page.wait_for_function(f"{error}.includes('uploadFile')", timeout=3000)
        assert "Cannot read properties of undefined (reading 'uploadFile')" in page.evaluate(error) and page.evaluate(name) == ""
        page.goto(site)
        start = time.monotonic()
        assert greenhouse.put_file(page, q, str(resume)) == "ok"
        assert time.monotonic() - start >= PRESIGNED["after"] - 0.2  # waited for the page's own request
        assert page.evaluate(name) == resume.name and page.evaluate(error) == ""


def test_upload_the_page_never_readies_is_a_fail_to_do_by_hand(site, playwright_chrome, tmp_path, monkeypatch):
    # its request still out when the wait gives up: chosen anyway, the page's error read back -> never ok
    monkeypatch.setitem(PRESIGNED, "after", 10)
    monkeypatch.setattr(greenhouse, "IDLE_WAIT_MS", 1000)
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with form_page(playwright_chrome, site) as page:
        with pytest.raises(Exception, match="(?i)timeout"):
            page.wait_for_load_state("networkidle", timeout=1000)
        assert greenhouse.put_file(page, asked("resume", "Resume/CV", "file", True, key="resume"), str(resume)) == greenhouse.NOT_READY
        assert page.evaluate("document.querySelector('.file-upload__filename').innerText") == ""


ORACLE_STEP_1 = {"First Name": "Ada", "Email Address": "other@example.com", "State": "BB", "Postal Code": "00010",
                 "City": "Riverton", "Hispanic or Latino": "Yes"}


def test_oracle_steps_read_fill_and_last_page(site, playwright_chrome, monkeypatch):
    monkeypatch.setattr(dom, "LIST_MS", 2000)
    with form_page(playwright_chrome, site.replace("/acme/jobs/1", "/oracle/step-1.html")) as page:
        by = {q["title"]: q for q in oracle.read(page)}
        done = {t: oracle.fill(page, by[t] | {"answer": a}, None) for t, a in ORACLE_STEP_1.items()}
        shows = [page.locator(f"input[name={n}]").input_value() for n in ("region2", "postalCode", "city", "region1")]
        assert oracle.more_pages(page) and "Postal Code" in by
    assert done == {"First Name": "ok", "State": "ok", "Postal Code": "ok", "City": "ok",
                    "Email Address": "ASK the page locks this box (it shows 'ada@example.com') - the user checks it",
                    "Hispanic or Latino": f"{questions.LATER} on a later step of the form"}
    assert shows == ["BB", "00010", "Riverton", "Mill"]
    for step, follows in (("start-box.html", True), ("step-4.html", False)):
        with form_page(playwright_chrome, site.replace("/acme/jobs/1", f"/oracle/{step}")) as page:
            assert oracle.more_pages(page) is follows, step


def frames_url(site):
    return site.replace("/acme/jobs/1", FRAMES_PATH)


def loaded(page):
    """Both frames in: the same-site one with its boxes, the other site's listed."""
    deadline = time.monotonic() + 10
    while len(page.frames) < 3 and time.monotonic() < deadline:
        time.sleep(0.1)
    page.frames[1].locator("#city").wait_for(timeout=10000)
    return page


def test_snapshot_reads_frames_and_open_shadow_roots(site, playwright_chrome):
    with form_page(playwright_chrome, frames_url(site)) as page:
        snap = dom.snapshot(loaded(page))
    inner = frames_url(site).replace("shadow", "inner")
    assert [c["hook"] for c in snap["controls"] if c["frame"] == inner] == [
        '[id="years"]', '[id="degree"]', '[name="relocate"]', '[id="weekends"]', '[id="city"]']
    assert [c["hook"] for c in snap["controls"] if c["in_shadow"]] == ['[id="nick"]', '[id="cv"]']
    assert snap["captcha"] == [{"url": frames_url(site), "marker": "g-recaptcha"}]
    assert [f["url"] for f in snap["other_frames"]] == [inner.replace("127.0.0.1", "localhost")]
    assert [(n["host"], n["why"]) for n in snap["not_readable"]] == [("closed-box", "closed shadow root - not readable")]


FRAMES_ANSWERS = [("full_name", "Ada Lovelace"), ("country", "Mexico"), ("years", "8"), ("degree", "Bachelor's"),
                  ("relocate", "No"), ("weekends", "Yes"), ("city", "Austin, Texas"), ("nick", "Ada"), ("cv", True)]
# each box as the page shows it, in its own frame + shadow root - never the filler's word
FRAMES_SHOWN = """() => { const deep = (d) => d.querySelector('shadow-box') ? d.querySelector('shadow-box').shadowRoot : d;
  const inner = document.getElementById('same').contentDocument, s = deep(document);
  return [document.getElementById('full_name').value, document.getElementById('country').value,
    inner.getElementById('years').value, inner.getElementById('degree').value,
    [...inner.querySelectorAll('[name=relocate]')].map(r => r.checked), inner.getElementById('weekends').checked,
    inner.getElementById('city').value, s.getElementById('nick').value,
    s.getElementById('cv').files[0] ? s.getElementById('cv').files[0].name : '']; }"""


def test_fills_boxes_in_the_page_a_frame_and_a_shadow_root(site, playwright_chrome, tmp_path):
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF\n")
    with form_page(playwright_chrome, frames_url(site)) as page:
        qs = {q["id"]: q for q in dom.questions(dom.snapshot(loaded(page)))}
        todo = [qs[f'[id="{i}"]'] if f'[id="{i}"]' in qs else qs[f'[name="{i}"]'] for i, _ in FRAMES_ANSWERS]
        done = [dom.fill(page, q | {"answer": a} | ({"key": "resume"} if a is True else {}), str(resume))
                for q, (_, a) in zip(todo, FRAMES_ANSWERS)]
        shown = page.evaluate(FRAMES_SHOWN)
    assert done == ["ok"] * len(FRAMES_ANSWERS)
    assert shown == [
        "Ada Lovelace", "Mexico", "8", "Bachelor's", [False, True], True, "Austin, Texas, United States", "Ada", resume.name]


def fill_setup(tmp_path, monkeypatch, name):
    from resume import tailor
    folder = tmp_path / "7 - Acme - Analyst"
    questions.save(folder / tailor.JOB_DATA / questions.FILE, {"system": name, "url": "https://jobs.example/1",
                                                               "questions": [ANSWERS[0]]})
    monkeypatch.setattr(form.cfg, "load", lambda: {})
    monkeypatch.setattr(form, "job_dir", lambda config, slug: folder)
    monkeypatch.setattr(form, "resume_for", lambda config, folder: None)

    class System:
        NAME, READY = name, "form"

        def fill(page, q, resume_file):
            return "ok"

        def ids_on_page(page):
            return ["first_name"]

    class Page:
        first = property(lambda self: self)
        locator = lambda self, selector: self
        wait_for = lambda self, timeout: None
        inner_text = lambda self, timeout: ""

    opened = []
    monkeypatch.setattr(form, "system_for", lambda url: System)
    monkeypatch.setattr(form.browser, "page_at", lambda url, match=None: opened.append("chrome") or contextlib.nullcontext(Page()))
    return opened


def handover(out: str) -> str:
    """Fill's report up to the handover: the "Did you send it?" ask line after it, checked + dropped."""
    *rest, ask = out.splitlines(keepends=True)
    assert ask.startswith("last, in the same reply as the handover") and "naming Job 7" in ask
    return "".join(rest)


def test_fill_opens_chrome_and_hands_over_before_submit(tmp_path, monkeypatch, capsys):
    opened = fill_setup(tmp_path, monkeypatch, "Greenhouse")
    monkeypatch.setattr(form.sys, "argv", ["form.py", "fill", "7"])
    form.main()
    assert opened == ["chrome"]
    assert handover(capsys.readouterr().out).endswith("Chrome is open on the filled form. Nothing is sent until the user clicks Submit.\n")
