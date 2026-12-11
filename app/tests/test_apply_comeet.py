"""Comeet: link shapes, the posting page's data -> shared questions, each widget rule on a saved form.
Facts: app/docs/apply/comeet.md."""
import html
import json
from pathlib import Path

import httpx
import pytest

from apply import browser, systems
from apply.systems import comeet

FIXTURES = Path(__file__).parent / "fixtures" / "comeet"
POSTING = "https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234"


def data(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def read(name: str) -> dict:
    return {q["id"]: q for q in comeet.from_page(data(name))}


def titled(qs: dict, start: str) -> dict:
    return next(q for q in qs.values() if q["title"].startswith(start))


# --- links ---

@pytest.mark.parametrize("url", [POSTING, f"{POSTING}?utm_source=freehire.me", f"{POSTING}/",
                                 "https://www.comeet.co/jobs/acme/00.000/software-engineer/A1.234",
                                 "https://www.comeet.com/jobs/acme/00.000/software-engineer---x%20y/A1.234"])
def test_comeet_link_plain_or_freehire_tail(url):
    assert comeet.matches(url) and comeet.application_url(url).startswith("https://www.comeet.com/jobs/acme/00.000/")
    assert systems.for_url(url) is comeet
    assert comeet.parse_url(url)[-1] == "A1.234"


@pytest.mark.parametrize("url", ["https://www.comeet.com/jobs/acme/00.000", "https://www.comeet.com/jobs/acme",
                                 "https://www.comeet.com.example.com/jobs/acme/00.000/x/A1.234",
                                 "https://acme.com/careers/co/boston/A1.234/software-engineer/all"])
def test_not_a_comeet_posting_refused(url):
    assert not comeet.matches(url)
    with pytest.raises(ValueError):
        comeet.application_url(url)


def test_comeet_tab_of_the_same_posting_found_by_job_uid():
    tab = "https://www.comeet.com/jobs/acme/00.000/another-slug/A1.234"
    assert systems.tab_match(comeet, POSTING)(tab)
    assert not systems.tab_match(comeet, POSTING)("https://www.comeet.com/jobs/acme/00.000/software-engineer/B2.345")


# --- the form, from the page's data ---

def test_comeet_form_boxes_all_shown_when_the_tenant_set_none():
    a = read("tenant-a")
    assert list(a) == ["firstName", "lastName", "email", "phone", "cv", "websiteUrl", "coverLetter", "portfolio", "comment"]
    assert [a[i]["required"] for i in a] == [True, True, True, True, True, False, False, False, False]
    assert [a[i]["key"] for i in a] == ["first_name", "last_name", "email", "phone", "resume", "website", "cover_letter", None, None]
    assert a["cv"]["kind"] == "file" and a["portfolio"]["key"] is None  # a portfolio file box is never the resume box


def test_comeet_tenant_that_listed_its_fields_shows_only_those():
    b = read("tenant-b")
    assert "portfolio" not in b and "comment" not in b
    assert b["coverLetter"]["required"] and not b["websiteUrl"]["required"]


def test_comeet_questionnaire_kinds_options_and_widget_kept():
    b = read("tenant-b")
    street, state = titled(b, "Street"), titled(b, "State")
    assert (street["id"], street["kind"], street["native"], street["required"]) == ("q1001_11", "text", "comeet:text", True)
    assert (state["kind"], state["native"], state["options"]) == ("choice", "comeet:dropdown", ["AL", "AK", "FL"])
    assert titled(b, "Are you legally")["kind"] == "yesno" and titled(b, "Are you legally")["native"] == "comeet:radio"
    assert titled(b, "Do you have a valid")["kind"] == "choice"  # Yes / No / Not sure
    assert titled(b, "Work History")["kind"] == "longtext"
    assert titled(b, "Which of these")["kind"] == "multichoice" and not titled(b, "Which of these")["required"]
    assert titled(b, "I certify")["options"] == ["I Acknowledge"]


def test_comeet_survey_question_reads_the_camel_case_required_flag():
    gender = titled(read("tenant-b"), "Gender")
    assert gender["required"] is False and gender["native"] == "comeet:dropdown"


def test_comeet_unknown_question_type_kept_as_text_for_the_user():
    qs = comeet.from_page({"COMPANY_DATA": {}, "POSITION_DATA": {"uid": "A1.234"}, "QUESTIONNAIRES_DATA": [
        {"id": 5, "questions": [{"title": "Odd", "uid": 9, "type": 99, "options": [], "is_required": True}]}]})
    odd = next(q for q in qs if q["id"] == "q5_9")
    assert (odd["kind"], odd["native"]) == ("text", "comeet:unknown")


def test_comeet_gone_posting_said_plainly():
    with pytest.raises(ValueError, match="may have closed"):
        comeet.from_page(data("gone"))


def test_comeet_page_data_read_out_of_the_pages_script():
    page = 'x COMPANY_DATA = {"name": "Acme"};\nPOSITION_DATA = null;\nQUESTIONNAIRES_DATA = [];\n'
    assert comeet.page_data(page, "COMPANY_DATA") == {"name": "Acme"}
    assert comeet.page_data(page, "POSITION_DATA") is None and comeet.page_data(page, "QUESTIONNAIRES_DATA") == []
    with pytest.raises(ValueError, match="not a Comeet posting page"):
        comeet.page_data("<html></html>", "COMPANY_DATA")


def test_comeet_closed_from_the_pages_own_data(monkeypatch):
    monkeypatch.setattr(comeet, "read_page", lambda url: data("tenant-a"))
    assert comeet.closed(POSTING) is None
    monkeypatch.setattr(comeet, "read_page", lambda url: data("gone"))
    assert "no longer on Comeet" in comeet.closed(POSTING)


def test_comeet_closed_says_when_comeet_did_not_answer(monkeypatch):
    def refuse(url):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(comeet, "read_page", refuse)
    assert comeet.closed(POSTING).startswith("can't tell if the posting is open")


# --- fill on the saved form in real Chrome ---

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


def posting_page(form: str, opened: bool) -> str:
    """The posting page: an Apply button that adds the form's frame (and takes it away on the next press, as
    Comeet's toggle does); the frame holds the form, as on Comeet."""
    frame = f'<iframe name="comeet-applyform-1" srcdoc="{html.escape(form)}"></iframe>'
    return (f'<button id="showApplyForm">APPLY FOR THIS JOB</button><div id="slot">{frame if opened else ""}</div>'
            f'<script>const frame = {json.dumps(frame)}; showApplyForm.onclick = () => '
            "{ slot.innerHTML = slot.innerHTML ? '' : frame; };</script>")


@pytest.fixture
def page(chrome):
    """The saved form, open in its frame; every request it makes refused (it loads nothing)."""
    context = chrome.new_context()
    context.route("**/*", lambda route: route.fulfill(status=404, body=""))
    pg = context.new_page()
    pg.set_default_timeout(3000)
    pg.set_content(posting_page((FIXTURES / "form.html").read_text(), opened=True))
    yield pg
    context.close()


def q(title: str, kind: str, answer, native: str, id=None, key=None, options=(), required=True) -> dict:
    return {"id": id or title, "title": title, "kind": kind, "key": key, "options": list(options), "native": native,
            "required": required, "answer": answer}


def box(id: str, kind: str, answer, key=None, title="x") -> dict:
    return q(title, kind, answer, "comeet:field", id=id, key=key)


def test_comeet_form_found_by_its_boxes_in_the_child_frame(page):
    frame = comeet.form_frame(page)
    assert frame is not None and frame is not page.main_frame and frame.locator("#inputFirstName").count() == 1


def test_comeet_apply_button_pressed_only_while_the_form_is_closed(chrome):
    context = chrome.new_context()
    pg = context.new_page()
    pg.set_default_timeout(3000)
    pg.set_content(posting_page((FIXTURES / "form.html").read_text(), opened=False))
    assert comeet.form_frame(pg) is None
    comeet.recover(pg, POSTING)
    assert comeet.form_frame(pg) is not None
    comeet.recover(pg, POSTING)  # a second press would close it again
    assert comeet.form_frame(pg) is not None
    context.close()


def test_comeet_fills_each_widget_and_reads_it_back(page):
    filled = [box("firstName", "text", "Test", "first_name"), box("email", "email", "test@example.com", "email"),
              box("websiteUrl", "url", "https://www.example.com", "website"), box("phone", "phone", "(201) 555-0123", "phone"),
              box("comment", "longtext", "A note."),
              q("Street Address", "text", "1 Main Street", "comeet:text", id="q1001_11"),
              q("Work History", "longtext", "Their words.", "comeet:textarea", id="q1001_15"),
              q("State", "choice", "FL", "comeet:dropdown", id="q1001_12", options=["AL", "AK", "FL"]),
              q("Are you legally eligible to work in the United States?", "yesno", "No", "comeet:radio", id="q1001_13",
                options=["Yes", "No"]),
              q("Do you have a valid driver's licence?", "choice", "Not sure", "comeet:radio", id="q1001_14",
                options=["Yes", "No", "Not sure"]),
              q("Which of these tools do you use?", "multichoice", ["Alpha", "Gamma"], "comeet:ticks", id="q1001_16",
                options=["Alpha", "Beta", "Gamma"], required=False),
              q("Gender", "choice", "Female", "comeet:dropdown", id="q1002_21", options=["Male", "Female"], required=False)]
    assert [comeet.fill(page, x, None) for x in filled] == ["ok"] * len(filled)
    assert all(comeet.holds(page, x) for x in filled)
    frame = comeet.form_frame(page)
    assert frame.locator("#inputTel").input_value() == "201-555-0123"
    assert frame.locator('[id="1001_13_132"]').is_checked() and not frame.locator('[id="1001_13_131"]').is_checked()
    assert [frame.locator(f'[id="1001_16_16{i}"]').is_checked() for i in (1, 2, 3)] == [True, False, True]


def test_comeet_phone_with_a_country_code_switches_the_flag_and_reads_back(page):
    assert comeet.fill(page, box("phone", "phone", "+44 20 7946 0958", "phone"), None) == "ok"
    frame = comeet.form_frame(page)
    assert frame.locator("#country").inner_text() == "United Kingdom +44"
    assert comeet.holds(page, box("phone", "phone", "+44 20 7946 0958", "phone"))


@pytest.mark.parametrize("number", ["555-0100", "12345"])
def test_comeet_phone_without_a_country_code_that_is_not_ten_digits_left_to_the_user(page, number):
    assert comeet.fill(page, box("phone", "phone", number, "phone"), None).startswith("ASK")
    assert comeet.form_frame(page).locator("#inputTel").input_value() == ""


def test_comeet_dropdown_never_picks_an_option_not_offered(page):
    said = comeet.fill(page, q("State", "choice", "TX", "comeet:dropdown", id="q1001_12", options=["AL", "FL"]), None)
    assert said.startswith("ASK no option 'TX'") and "FL" in said
    assert comeet.form_frame(page).locator('[id="State"]').inner_text() == "Choose"


def test_comeet_radio_offered_answer_only(page):
    x = q("Do you have a valid driver's licence?", "choice", "Maybe", "comeet:radio", id="q1001_14", options=["Yes", "No", "Not sure"])
    assert comeet.fill(page, x, None).startswith("ASK no option 'Maybe'")


def test_comeet_resume_shows_its_name_and_other_file_boxes_left(page, tmp_path):
    pdf = tmp_path / "Test_Resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert comeet.fill(page, box("cv", "file", True, "resume"), str(pdf)) == "ok"
    assert comeet.form_frame(page).locator("#cv-name").inner_text() == "Test_Resume.pdf"
    assert comeet.fill(page, box("cv", "file", False, "resume"), str(pdf)) == "skipped - upload not approved"
    assert comeet.fill(page, box("cv", "file", True, "resume"), None) == "skipped - upload not approved"
    assert comeet.fill(page, box("portfolio", "file", True, None, "Portfolio"), str(pdf)).startswith("ASK not the resume box")
    assert comeet.fill(page, box("coverLetter", "file", True, "cover_letter"), None).startswith("ASK cover letter box")
    assert comeet.form_frame(page).locator("#portfolio").evaluate("e => e.files.length") == 0


def test_comeet_agreement_and_lone_tick_left_for_the_user_and_missing_box_failed(page):
    lone = q("I certify that all statements made in this application are true.", "multichoice", ["I Acknowledge"],
             "comeet:ticks", id="q1001_17", options=["I Acknowledge"])
    assert comeet.fill(page, lone, None).startswith("ASK")
    assert not comeet.form_frame(page).locator('[id="1001_17_171"]').is_checked()
    assert comeet.fill(page, q("Not on this form", "text", "x", "comeet:text", id="q9_9"), None) == "FAIL question not on page"
    assert comeet.fill(page, box("nope", "text", "x"), None) == "FAIL question not on page"
    assert comeet.fill(page, box("nope", "text", "x") | {"required": False}, None).startswith("skipped")


def test_comeet_ids_on_page_by_box_name_question_and_title(page, monkeypatch):
    monkeypatch.setattr(comeet, "questions", lambda url: comeet.from_page(data("tenant-b")))
    ids = comeet.ids_on_page(page)
    assert ids[:4] == ["firstName", "lastName", "email", "phone"]
    assert {"q1001_11", "q1001_12", "q1001_13", "q1001_14", "q1001_15", "q1001_16", "q1001_17", "q1002_21"} <= set(ids)
    assert ids.count("q1001_16") == 1 and "gdprConsent" in ids
    assert not any(i.startswith("label:") for i in ids)  # every title-named box matched a question
    monkeypatch.setattr(comeet, "questions", lambda url: [])
    assert "label:Street Address" in comeet.ids_on_page(page)


def test_comeet_closed_form_has_no_ids(chrome):
    context = chrome.new_context()
    pg = context.new_page()
    pg.set_content("<button id='showApplyForm'>APPLY</button>")
    assert comeet.ids_on_page(pg) == [] and comeet.fill(pg, box("email", "email", "a@example.com"), None).startswith("FAIL")
    context.close()
