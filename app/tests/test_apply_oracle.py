"""Oracle Recruiting Cloud: link shapes (pods, the employer's own domain, letters in job ids), its tab
among other jobs on one site, the start box read off a local page (rebuilt from what measure read on 4
tenants), the bot-trap box never touched, the applicant's own steps."""
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from apply import browser, dom, questions, systems
from apply.systems import oracle

FIXTURES = Path(__file__).parent / "fixtures" / "oracle"
LINK = "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/12345?utm_source=freehire.me"
APP = "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/12345/apply/email"


def test_links_match_every_host_shape_and_open_the_start_box():
    for url, app in ((LINK, APP),
                     ("https://fa-acme-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/es/sites/jobsearch/job/REQ_123/",
                      "https://fa-acme-saasfaprod1.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/jobsearch/job/REQ_123/apply/email"),
                     ("https://careers.acme.example/hcmUI/CandidateExperience/en/sites/Acme/job/9/apply/email",
                      "https://careers.acme.example/hcmUI/CandidateExperience/en/sites/Acme/job/9/apply/email")):
        assert systems.for_url(url) is oracle, url
        assert oracle.application_url(url) == app
    for url in ("https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions",
                "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/",
                "https://acme.fa.us2.oraclecloud.com/fscmUI/faces/FuseWelcome", "ftp://acme.example/hcmUI/CandidateExperience/en/sites/A/job/1"):
        assert not oracle.matches(url), url


def test_tab_is_this_job_never_another_on_the_same_site():
    assert oracle.on_tab(LINK, APP)
    assert oracle.on_tab(LINK, APP.replace("/apply/email", "/apply/section/1").replace("/en/", "/es/"))
    assert not oracle.on_tab(LINK, APP.replace("12345", "123456"))
    assert not oracle.on_tab(LINK, APP.replace("CX_1", "CX_2"))
    assert not oracle.on_tab(LINK, APP.replace("acme.", "beta."))
    assert not oracle.on_tab(LINK, "https://acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/requisitions")


@pytest.fixture(scope="module")
def chrome():
    pw = pytest.importorskip("playwright.sync_api")
    try:
        exe = browser.chrome()
    except SystemExit:
        pytest.skip("Chrome not installed")
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, headless=True)
        yield b
        b.close()


@pytest.fixture
def at(chrome):
    """at(name) -> a page showing fixtures/oracle/<name>; nothing reaches the network."""
    context = chrome.new_context()
    asked = []

    def serve(route):
        u = urlsplit(route.request.url)
        asked.append(u.hostname)
        file = FIXTURES / u.path.lstrip("/")
        return route.fulfill(path=str(file)) if u.hostname == "acme.example" and file.is_file() else route.abort()

    context.route("**/*", serve)
    page = context.new_page()

    def go(name):
        page.goto(f"https://acme.example/{name}")
        return page
    yield go
    assert set(asked) <= {"acme.example"}, asked
    context.close()


def test_start_box_read_email_and_terms_next_left_to_the_applicant(at, capsys):
    qs = oracle.read(at("start-box.html"))
    by = {q["title"]: q for q in qs}
    assert set(by) == {"Email Address", "I agree with the terms and conditions"}
    assert {q["page"] for q in qs} == {oracle.START}
    assert by["Email Address"]["key"] == "email" and by["Email Address"]["required"]
    out = capsys.readouterr().out
    assert "tick 'I agree with the terms and conditions' yourself" in out
    assert "click Next yourself - your email goes to this employer" in out and "e-signature" in out
    assert oracle.CHECK_ALL not in out


def test_bot_trap_box_never_a_question_never_filled(at):
    # read as shown on 4 of 4 tenants (2026-10-03): dom alone would ask it
    page = at("start-box.html")
    raw = dom.questions(dom.snapshot(page))
    assert "honeypot" in [q["title"] for q in raw]
    assert "honeypot" not in [q["title"] for q in oracle.read(page)]
    assert not [h for h in oracle.ids_on_page(page) if "honey" in h or "oda-" in h]
    assert oracle.fill(page, {"id": '[id="honey-pot-1"]', "title": "honeypot", "kind": "text", "answer": "x"},
                       None).startswith("FAIL")
    assert page.input_value("#honey-pot-1") == ""
    # the ids swap between employers: a stale email hook naming the trap fails on its label
    stale = {"id": '[id="honey-pot-1"]', "title": "Email Address", "kind": "email", "answer": "test@example.com"}
    assert oracle.fill(page, stale, None).startswith("FAIL")
    assert page.input_value("#honey-pot-1") == ""


def test_start_box_answers_from_the_resume_terms_left_unticked(at):
    page = at("start-box.html")
    contact = {"name": "Ada Lovelace", "email": "ada@example.com", "phone": "555-0100"}
    drafted = {a["title"]: a for a in questions.draft(oracle.read(page), contact)}
    assert drafted["Email Address"]["answer"] == "ada@example.com"
    assert questions.blank(drafted["I agree with the terms and conditions"].get("answer"))
    assert oracle.fill(page, drafted["Email Address"] | {"answer": "test@example.com"}, None) == "ok"
    assert page.input_value("#primary-email-0") == "test@example.com"
    terms = drafted["I agree with the terms and conditions"] | {"answer": "Yes"}
    assert oracle.fill(page, terms, None).startswith("ASK yours to do")
    assert not page.is_checked("#legal-disclaimer-checkbox")
    assert oracle.fill(page, {"id": "#gone", "title": "Gone", "kind": "text", "answer": "x"}, None).startswith(questions.LATER)


def test_job_page_says_click_apply_now_first(at):
    with pytest.raises(SystemExit, match="Apply Now"):
        oracle.read(at("job.html"))


def test_a_step_without_readable_boxes_is_the_users_never_apply_now(at, monkeypatch):
    # Application Questions (tenant E): its Yes / No answers are not boxes
    monkeypatch.setattr(oracle, "DRAW_S", 0)
    page = at("job.html")
    page.evaluate("history.pushState({}, '', '/hcmUI/CandidateExperience/en/sites/CX_1/job/12345/apply/section/2')")
    with pytest.raises(SystemExit) as said:
        oracle.read(page)
    assert "answers it on the page and clicks Next" in str(said.value) and "Apply Now" not in str(said.value)


def test_read_waits_for_a_box_of_the_form_not_the_assistants(at):
    # the assistant's box is there from the first paint; the form's own boxes draw after it
    page = at("job.html")
    page.evaluate("history.pushState({}, '', '/hcmUI/CandidateExperience/en/sites/CX_1/job/12345/apply/section/1')")
    page.evaluate("""() => { document.querySelector('textarea').remove();
        document.body.insertAdjacentHTML('beforeend', '<textarea id="oda-work-summary-text-area|input"></textarea>');
        setTimeout(() => document.body.insertAdjacentHTML('beforeend',
        '<h2>Contact</h2><label for="late-1">Late Box</label><input id="late-1" name="late">'), 700); }""")
    assert [q["title"] for q in oracle.read(page)] == ["Late Box"]


def step_1(page, tmp_path, monkeypatch, **answers):
    """Step 1 read, the given titles answered -> (questions by title, fill_page's results by title)."""
    from apply import form
    monkeypatch.setattr(form, "SETTLE_MS", 200)
    by = {q["title"]: q for q in oracle.read(page)}
    resume = tmp_path / "Test_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4")
    qs = [q | {"answer": answers.get(title)} for title, q in by.items()]
    report = dict(form.fill_page(page, oracle, qs, str(resume), None)[0])
    return by, {q["title"]: report[q["id"]] for q in qs if q["id"] in report}


def test_address_fills_state_then_zip_through_the_import_redraw(at, tmp_path, monkeypatch):
    page = at("step-1.html")
    by, got = step_1(page, tmp_path, monkeypatch, **{
        "Import your profile from resume": True, "First Name": "Ada", "Email Address": "ada@example.com",
        "Country": "Testland", "Address Line 1": "1 Test St", "State": "BB", "Postal Code": "00010",
        "City": "Riverton", "County": "Mill"})
    # a question's id is its box's name, not the id the page renumbers; State and zip come before the boxes they fill
    assert by["Address Line 1"]["id"] == '[name="addressLine1"]' and by["Import your profile from resume"]["key"] == "resume"
    order = list(by)
    assert order.index("State") < order.index("Postal Code") < order.index("City") < order.index("County")
    assert set(got.values()) == {"ok"} and len(got) == 9, got
    # the import redrew the address block a moment after the file was chosen (new ids, the State it read)
    assert page.input_value("#addressLine1-145") == "1 Test St"
    shows = [page.input_value(f"input[name={n}]") for n in ("region2", "postalCode", "city", "region1")]
    assert shows == ["BB", "00010", "Riverton", "Mill"]
    # the zip pick filled City and County; the Country already showed its answer: none of them touched
    assert set(page.evaluate("window.opened")) == {"region2", "postalCode"}
    assert all(oracle.holds(page, by[t] | {"answer": a}) for t, a in (("State", "BB"), ("Postal Code", "00010"), ("City", "Riverton")))


HOME = {"home_address": {"street": "1 Test St", "city": "Riverton", "state": "Ohio", "zip": "00010"}}
ADDRESS = ("Country", "Address Line 1", "State", "Postal Code", "City", "County")


def test_saved_address_answers_every_address_box_the_state_by_its_code_the_county_from_the_zip_pick(at, monkeypatch):
    from apply import form
    monkeypatch.setattr(form, "SETTLE_MS", 200)
    page = at("step-1.html?us")
    qs = questions.draft(oracle.read(page), {"name": "Ada Lovelace", "email": "ada@example.com"}, config=HOME)
    by = {q["title"]: q for q in qs}
    assert {t: by[t]["key"] for t in ADDRESS} == {"Country": "country", "Address Line 1": "street", "State": "state",
                                                  "Postal Code": "zip", "City": "city", "County": None}
    # the state as saved (its full name), the country a US state is in, the county left to the zip pick
    assert [by[t]["answer"] for t in ADDRESS] == ["United States", "1 Test St", "Ohio", "00010", "Riverton", True]
    assert by["County"]["follows"] == by["City"]["follows"] == "Postal Code" and questions.PAGE_FILLS in by["County"]["source"]
    assert not questions.missing([by[t] for t in ADDRESS])
    report, _ = form.fill_page(page, oracle, qs, None, None)
    assert {t: dict(report)[by[t]["id"]] for t in ADDRESS} == dict.fromkeys(ADDRESS, "ok")
    shows = [page.input_value(f"input[name={n}]") for n in ("country", "region2", "postalCode", "city", "region1")]
    assert shows == ["United States", "OH", "00010", "Riverton", "Mill"]
    assert all(oracle.holds(page, by[t]) for t in ADDRESS)
    assert "still to do" not in form.page_report(qs, report, set(oracle.ids_on_page(page)), True)[0][-1]
    # filled again: every list box shows its answer, the State under its code - none is opened
    page.evaluate("window.opened = []")
    assert dict(form.fill_page(page, oracle, qs, None, None)[0])[by["State"]["id"]] == "ok"
    assert page.evaluate("window.opened") == []


def test_a_state_the_list_lacks_is_asked_and_a_box_no_zip_pick_filled_is_the_users(at, monkeypatch):
    monkeypatch.setattr(oracle, "ZIP_FILLS_S", 0)
    monkeypatch.setattr(dom, "LIST_MS", 1000)
    page = at("step-1.html?us")
    by = {q["title"]: q for q in questions.draft(oracle.read(page), {}, config=HOME)}
    assert oracle.fill(page, by["State"] | {"answer": "Texas"}, None) == "ASK no option 'Texas'; offered: OH, OK, OR"
    assert page.input_value("input[name=region2]") == ""
    # a county the profile holds from an older address, no zip picked: never read as the zip pick's
    page.evaluate("document.querySelector('input[name=region1]').value = 'Stone'")
    assert oracle.fill(page, by["County"], None).startswith("ASK the page fills this box from the Postal Code pick")
    assert not oracle.holds(page, by["County"])
    # the list offers nothing for "USA" as typed: the next form of the answer is typed and picked
    assert oracle.fill(page, by["Country"] | {"answer": "USA"}, None) == "ok"
    assert page.input_value("input[name=country]") == "United States" and oracle.holds(page, by["Country"] | {"answer": "USA"})
    # an address in no US state: its country is not ours to name
    abroad = {"home_address": HOME["home_address"] | {"state": "Ontario"}}
    asked = {q["title"]: q for q in questions.draft(oracle.read(page), {}, config=abroad)}["Country"]
    assert questions.blank(asked["answer"]) and asked["source"] == questions.ASK


def test_locked_email_and_a_zip_two_towns_share_are_asked_never_guessed(at, tmp_path, monkeypatch):
    monkeypatch.setattr(dom, "LIST_MS", 1000)
    page = at("step-1.html")
    _, got = step_1(page, tmp_path, monkeypatch, **{"Email Address": "other@example.com", "State": "AA", "Postal Code": "00020"})
    assert got["Email Address"] == "ASK the page locks this box (it shows 'ada@example.com') - the user checks it"
    assert got["State"] == "ok"
    assert got["Postal Code"].startswith("ASK no option '00020'; offered: 00020, Hillview, Stone, AA, 00020, Eastfield")
    assert page.input_value("input[name=postalCode]") == "" and page.input_value("#email-21") == "ada@example.com"


def test_an_option_that_only_opens_with_the_answer_is_picked_in_the_zip_box_alone(at, monkeypatch):
    monkeypatch.setattr(dom, "LIST_MS", 1000)
    page = at("step-1.html")
    by = {q["title"]: q for q in oracle.read(page)}
    assert oracle.fill(page, by["State"] | {"answer": "BB"}, None) == "ok"
    zip_box = by["Postal Code"] | {"answer": "00010"}
    # any other caller of the shared filler: "00010, Riverton ..." is not the answer "00010"
    live = oracle.as_drawn(oracle.page_only(dom.snapshot(page)), zip_box)
    assert dom.fill(page, live, None).startswith("ASK no option '00010'")
    assert page.input_value("input[name=postalCode]") == ""
    assert oracle.fill(page, zip_box, None) == "ok" and page.input_value("input[name=city]") == "Riverton"


def test_a_box_locked_through_its_group_is_asked_a_later_steps_tick_left_for_later(at):
    page = at("step-1.html")
    by = {q["title"]: q for q in oracle.read(page)}
    page.evaluate("""() => { const e = document.querySelector('[name=firstName]'), set = document.createElement('fieldset');
        e.value = 'Ada'; set.disabled = true; e.before(set); set.append(e); }""")
    assert oracle.fill(page, by["First Name"] | {"answer": "Ada"}, None) == "ok"
    assert oracle.fill(page, by["First Name"] | {"answer": "Bea"}, None).startswith("ASK the page locks this box (it shows 'Ada')")
    # the last step's ticks are in the page from the first step, not shown
    tick = by["Hispanic or Latino"] | {"answer": "Yes"}
    assert oracle.fill(page, tick, None) == f"{questions.LATER} on a later step of the form"
    assert not page.is_checked("#dq-option-4")


def test_last_step_signature_and_voluntary_boxes_are_the_applicants(at, capsys):
    page = at("step-4.html")
    qs = oracle.read(page)
    out = capsys.readouterr().out
    assert "type your name in the E-Signature box yourself" in out
    contact = {"name": "Ada Lovelace", "email": "ada@example.com", "phone": "555-0100"}
    drafted = {a["title"]: a for a in questions.draft(qs, contact)}
    name = drafted["Full Name"]
    assert questions.blank(name["answer"]) and questions.SIGN_ON_PAGE in name["source"]
    signed = name | {"answer": "Ada Lovelace"}
    assert questions.on_page([signed]) == [signed]
    assert oracle.fill(page, signed, None).startswith("ASK yours to do")
    assert page.input_value("#fullName-6") == "" and not oracle.holds(page, name | {"answer": ""})
    for title in ("Hispanic or Latino", "Select the races you identify with.", "Gender", "Military Spouse/Domestic Partner",
                  "Military Status", "Veteran Status"):
        assert questions.blank(drafted[title]["answer"]) and questions.never_draft(title) == questions.VOLUNTARY, title
    # a link the import garbled is put right from the resume's own
    assert oracle.fill(page, drafted["Link 1"] | {"answer": "https://example.com/ada"}, None) == "ok"
    assert page.input_value("#siteLink-1-43") == "https://example.com/ada"


def test_the_signature_box_is_known_by_its_heading_under_any_name(at):
    page = at("step-4.html")
    page.evaluate("document.querySelector('[name=fullName]').name = 'signedBy'")
    name = next(q for q in oracle.read(page) if q["title"] == "Full Name")
    assert name["on_page"] and name["id"] == '[name="signedBy"]'
    # an answers file written before the box was known as the signature's
    old = {k: v for k, v in name.items() if k != "on_page"} | {"answer": "Ada Lovelace"}
    assert oracle.fill(page, old, None).startswith("ASK yours to do") and page.input_value("#fullName-6") == ""


def test_next_names_a_later_page_submit_the_last(at):
    assert oracle.more_pages(at("start-box.html")) and oracle.more_pages(at("step-1.html"))
    assert not oracle.more_pages(at("step-4.html"))


def test_page_after_next_read_generically_password_captcha_consent_left(at, capsys):
    page = at("next.html")
    qs = oracle.read(page)
    assert [q["title"] for q in qs if q["kind"] != "yesno"] == ["First Name"] and qs[0]["page"] == "Contact Information"
    out = capsys.readouterr().out
    assert oracle.CHECK_ALL in out and "password box 'Password' - yours to type" in out
    assert "security check (captcha) - yours to do" in out and "(agreeing or consenting)" in out
    assert "click Next yourself" not in out


def test_easy_apply_start_box_read_as_the_start_box_security_check_left(at, capsys):
    # .../apply/email redirected to .../easy-apply/email on 1 tenant (2026-10-06): own label + heading
    qs = oracle.read(at("start-box-easy-apply.html"))
    assert [(q["title"], q["key"], q["page"]) for q in qs if q["kind"] == "email"] == [("What's your email?", "email", oracle.START)]
    assert "honeypot" not in [q["title"] for q in qs]
    out = capsys.readouterr().out
    assert "security check (captcha) - yours to do" in out and "click Next yourself" in out
    assert oracle.on_tab(LINK, APP.replace("/apply/", "/easy-apply/"))


def email(page) -> dict:
    return next(q for q in oracle.read(page) if q["kind"] == "email") | {"answer": "test@example.com"}


@pytest.mark.parametrize("name", ["start-box.html", "start-box-easy-apply.html"])
def test_holds_reads_the_email_box_as_shown_trap_and_terms_never_ours(at, name):
    page = at(name)
    q = email(page)
    assert not oracle.holds(page, q)  # empty box: nothing shows
    assert oracle.fill(page, q, None) == "ok" and oracle.holds(page, q)
    assert not oracle.holds(page, q | {"answer": "Test@example.com"})  # exact, as typed
    page.fill("#primary-email-0", "")
    assert not oracle.holds(page, q)
    # a hook naming the trap is never read as an answer, filled or not
    page.fill("#honey-pot-1", "test@example.com")
    assert not oracle.holds(page, q | {"id": '[id="honey-pot-1"]'})
    assert not oracle.holds(page, q | {"id": '[id="honey-pot-1"]', "title": "honeypot"})
    page.check("#legal-disclaimer-checkbox")
    terms = next(t for t in dom.questions(dom.snapshot(page)) if t["kind"] == "yesno") | {"answer": "Yes"}
    assert not oracle.holds(page, terms)


def test_recheck_fills_a_dropped_email_again_once_then_fails(at, monkeypatch):
    from apply import form
    monkeypatch.setattr(form, "SETTLE_MS", 200)
    page = at("start-box.html")
    q = email(page)
    # the page empties the box once after it changes: filled again, holds
    page.evaluate("""() => { const e = document.querySelector('#primary-email-0'); let n = 0;
        e.addEventListener('change', () => { if (n++ === 0) setTimeout(() => { e.value = ''; }, 150); }); }""")
    assert form.fill_page(page, oracle, [q], None, None)[0] == [(q["id"], "ok")]
    assert page.input_value("#primary-email-0") == "test@example.com"
    # every time: the user fills it by hand
    page = at("start-box.html")
    page.evaluate("""() => { const e = document.querySelector('#primary-email-0');
        e.addEventListener('change', () => setTimeout(() => { e.value = ''; }, 150)); }""")
    assert form.fill_page(page, oracle, [q], None, None)[0] == [(q["id"], "FAIL answer dropped after filling - fill it by hand")]


# --- closed ---

class Got:
    def __init__(self, status, data=None):
        self.status_code, self.data = status, data

    def json(self):
        return self.data


def record(start="2026-09-01T00:00:00+00:00", end=None):
    return Got(200, {"items": [{"Id": "12345", "ExternalPostedStartDate": start, "ExternalPostedEndDate": end}]})


def test_closed_reads_the_postings_record_never_guesses(monkeypatch):
    asked = []
    monkeypatch.setattr(httpx, "get", lambda url, **k: asked.append(url) or record())
    assert oracle.closed(LINK) is None
    assert asked == ['https://acme.fa.us2.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails'
                     '?expand=all&onlyData=true&finder=ById;Id="12345",siteNumber=CX_1']
    # dropped from Oracle's records: 200 with no items (16 of 42 links, 2026-10-06)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Got(200, {"items": []}))
    assert oracle.closed(LINK) == "Oracle no longer has the posting on record - it may have closed"
    # on record but never posted (5 of 42, off the job list): can't tell
    for start in (None, "2099-01-01T00:00:00Z"):
        monkeypatch.setattr(httpx, "get", lambda *a, **k: record(start))
        assert oracle.closed(LINK).startswith("can't tell if the posting is open - Oracle has it on record")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: record(end="2026-01-02T00:00:00"))
    assert oracle.closed(LINK) == "Oracle's record says the posting ended on 2026-01-02 - it may have closed"
    monkeypatch.setattr(httpx, "get", lambda *a, **k: record(end="2099-01-02T00:00:00Z"))
    assert oracle.closed(LINK) is None
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Got(503))
    assert oracle.closed(LINK) == "can't tell if the posting is open - Oracle answered 503"

    def down(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(httpx, "get", down)
    assert oracle.closed(LINK) == "can't tell if the posting is open - Oracle didn't answer (ConnectError)"


def test_closed_page_words_decide_before_the_record(at, monkeypatch):
    from apply import form
    # .../apply/email on a closed posting lands on its job page with these words (2026-10-06)
    page = at("job.html")
    page.set_content("<p>This job is no longer available. You may also VIEW ALL JOBS</p>")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: pytest.fail("the page's words decide"))
    assert "no longer available" in form.closed(page, oracle, LINK)
    # a start box showing = open, whatever Oracle's record says (2 of 4 dropped records still opened one)
    assert form.closed(at("start-box.html"), oracle, LINK) is None
