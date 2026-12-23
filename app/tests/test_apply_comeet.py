"""Comeet: link shapes, the posting page's data -> shared questions, each widget rule on a saved form.
Facts: app/docs/apply/comeet.md."""
import html
import json
from pathlib import Path

import httpx
import pytest
from test_apply_in_window import playwright_chrome  # noqa: F401 - fixture

from apply import questions as shared
from apply import systems
from apply.systems import comeet

FIXTURES = Path(__file__).parent / "fixtures" / "comeet"
POSTING = "https://www.comeet.com/jobs/acme/00.000/software-engineer/A1.234"


def data(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def read(name: str) -> dict:
    return {q["id"]: q for q in comeet.from_page(data(name))}


def titled(qs: dict, start: str) -> dict:
    return next(q for q in qs.values() if q["title"].startswith(start))


# --- links ---

@pytest.mark.parametrize("url, application", [
    (POSTING, POSTING), (f"{POSTING}?utm_source=freehire.me", POSTING), (f"{POSTING}/", POSTING),
    ("https://www.comeet.co/jobs/acme/00.000/software-engineer/A1.234", POSTING),
    ("https://www.comeet.com/jobs/acme/00.000/software-engineer---x%20y/A1.234",
     "https://www.comeet.com/jobs/acme/00.000/software-engineer---x%20y/A1.234")])
def test_comeet_link_plain_or_freehire_tail(url, application):
    assert comeet.matches(url) and systems.for_url(url) is comeet
    assert comeet.application_url(url) == application
    assert comeet.parse_url(url)[-1] == "A1.234"


@pytest.mark.parametrize("url", ["https://www.comeet.com/jobs/acme/00.000", "https://www.comeet.com/jobs/acme",
                                 "https://www.comeet.com/jobs/acme/00.000/all/positions",
                                 "https://www.comeet.com.example.com/jobs/acme/00.000/x/A1.234",
                                 "https://acme.com/careers/co/boston/A1.234/software-engineer/all"])
def test_not_a_comeet_posting_refused(url):
    assert not comeet.matches(url)
    with pytest.raises(ValueError):
        comeet.application_url(url)


# --- the form, from the page's data ---

def test_comeet_form_boxes_all_shown_when_the_tenant_set_none():
    a = read("tenant-a")
    assert list(a) == ["firstName", "lastName", "email", "phone", "cv", "websiteUrl", "coverLetter", "portfolio", "comment"]
    assert [a[i]["required"] for i in a] == [True, True, True, True, True, False, False, False, False]
    assert [a[i]["key"] for i in a] == ["first_name", "last_name", "email", "phone", "resume", "website", "cover_letter", None, None]
    assert a["cv"]["kind"] == "file" and a["portfolio"]["key"] is None  # a portfolio file box is never the resume box


def test_comeet_tenant_that_listed_its_fields_shows_only_those():
    b = read("tenant-b")
    assert "portfolio" not in b and "comment" not in b and "linkedin" not in b
    assert b["cv"]["required"]  # require_profile "resume"
    assert b["coverLetter"]["required"] and not b["websiteUrl"]["required"]


def test_comeet_resume_and_linkedin_follow_the_tenants_profile_rule():
    d = read("tenant-d")
    assert "websiteUrl" not in d and "coverLetter" not in d  # listed fields only
    assert d["cv"]["required"]  # require_profile "resume-linkedin"
    assert d["linkedin"]["required"] and d["linkedin"]["key"] == "linkedin" and not d["phone"]["required"]
    profile = {"COMPANY_DATA": {"application_form_settings": {"applicant_fields": {"resume": False, "require_profile": "none"}}},
               "POSITION_DATA": {"uid": "A1"}, "QUESTIONNAIRES_DATA": []}
    assert not {q["id"]: q for q in comeet.from_page(profile)}["cv"]["required"]
    profile["COMPANY_DATA"]["application_form_settings"]["applicant_fields"]["require_profile"] = "resume"
    assert {q["id"]: q for q in comeet.from_page(profile)}["cv"]["required"]


def test_comeet_consent_ticks_shown_by_the_positions_flags_and_left_to_the_user():
    d, a = read("tenant-d"), read("tenant-a")
    assert "gdprConsent" not in a and "smsOptIn" not in a
    assert d["gdprConsent"]["on_page"] and "Acme" in d["smsOptIn"]["title"] and shared.signs(d["smsOptIn"]["title"])
    assert not shared.missing([d["gdprConsent"] | {"required": True, "answer": None}])


def test_comeet_questionnaire_kinds_options_and_widget_kept():
    b = read("tenant-b")
    street, state = titled(b, "Street"), titled(b, "State")
    assert (street["id"], street["kind"], street["native"], street["required"]) == ("q1001_11", "text", "comeet:text", True)
    assert (state["kind"], state["native"], state["options"]) == ("choice", "comeet:dropdown", ["AL", "AK", "FL"])
    assert titled(b, "Are you legally")["kind"] == "yesno" and titled(b, "Are you legally")["native"] == "comeet:radio"
    assert titled(b, "Do you have a valid")["kind"] == "choice"  # Yes / No / Not sure
    assert titled(b, "Work History")["kind"] == "longtext"
    assert titled(b, "Which of these")["kind"] == "multichoice" and not titled(b, "Which of these")["required"]
    assert titled(b, "I certify")["on_page"] and titled(b, "I certify")["options"] == ["I Acknowledge"]
    assert titled(b, "Are you legally")["option_uids"] == [131, 132]


def test_comeet_survey_question_reads_the_camel_case_required_flag_and_stays_fillable_when_covered():
    gender = titled(read("tenant-b"), "Gender")
    assert gender["required"] is False and gender["native"] == "comeet:dropdown" and not gender.get("on_page")
    colour = titled(read("tenant-d"), "Favourite colour")
    assert colour["on_page"]  # a survey no saved answer covers is the user's


def test_comeet_explanation_and_fineprint_join_the_title_words():
    d = read("tenant-d")
    licence, years = titled(d, "Do you hold"), titled(d, "Years")
    assert licence["title"].endswith("By answering you agree to the terms & conditions.") and shared.signs(licence["title"])
    assert years["title"] == "Years of experience - Numbers only" and years["field"] == "Years of experience"


def test_comeet_odd_data_never_breaks_the_read():
    d = read("tenant-d")
    assert titled(d, "Odd one")["native"] == "comeet:unknown" and titled(d, "Pick a date")["native"] == "comeet:unknown"
    assert not any(q["title"].startswith("Words only") for q in d.values())  # type 8 draws no box
    assert not any("No uid" in q["title"] or "Lost" in q["title"] for q in d.values())  # nothing to address
    assert d["q3001_46"]["title"] == ""  # a null title is no "None"
    assert titled(d, "Only one tick")["on_page"]


def test_comeet_folded_questionnaire_marked_so_fill_never_waits_on_it():
    extra = titled(read("tenant-d"), "Anything else")
    assert extra["collapsed"] == "Extra"
    assert comeet.fill(None, extra | {"answer": "x"}, None).startswith("ASK the questionnaire 'Extra' is folded")


def test_comeet_gone_posting_said_plainly():
    with pytest.raises(ValueError, match="may have closed"):
        comeet.from_page(data("gone"))


def test_comeet_page_data_read_from_a_saved_page_excerpt():
    page = (FIXTURES / "page-excerpt.html").read_text(encoding="utf-8")
    assert comeet.page_data(page, "COMPANY_DATA")["name"] == "Acme"  # not OLD_COMPANY_DATA, not the prose line
    assert comeet.page_data(page, "POSITION_DATA")["uid"] == "A1.234" and comeet.page_data(page, "QUESTIONNAIRES_DATA") == []
    with pytest.raises(ValueError, match="no application data"):
        comeet.page_data("<html></html>", "COMPANY_DATA")
    with pytest.raises(ValueError, match="could not be read"):
        comeet.page_data("COMPANY_DATA = {broken", "COMPANY_DATA")


def test_comeet_closed_from_the_pages_own_data(monkeypatch):
    monkeypatch.setattr(comeet, "read_page", lambda url: data("tenant-a"))
    assert comeet.closed(POSTING) is None
    monkeypatch.setattr(comeet, "read_page", lambda url: data("gone"))
    assert "no longer on Comeet" in comeet.closed(POSTING)


def test_comeet_closed_says_it_cannot_tell_for_http_errors_and_pages_without_data(monkeypatch):
    def refuse(url):
        raise httpx.ConnectError("down")

    def bot_check(url):
        raise ValueError("Comeet's page carries no application data (a bot check, or not a posting page)")
    for failing in (refuse, bot_check):
        monkeypatch.setattr(comeet, "read_page", failing)
        assert comeet.closed(POSTING).startswith("can't tell if the posting is open")


# --- fill on the saved form in real Chrome ---

def posting_page(form: str, mode: str) -> str:
    """The posting page. `mode`: "open" = the form's frame drawn; "button" = an Apply button that draws it and is then
    removed, as on Comeet; "drawn-empty" = a frame drawn whose form has not come yet."""
    frame = f'<iframe name="comeet-applyform-1" srcdoc="{html.escape(form)}"></iframe>'
    empty = '<iframe name="comeet-applyform-1" srcdoc=""></iframe>'
    button = ('<button data-qa="applyButton" id="showApplyForm">APPLY FOR THIS JOB</button>'
              f'<script>const frame = {json.dumps(frame)}; document.querySelector("[data-qa=applyButton]").onclick = '
              '() => { slot.innerHTML = frame; document.querySelector("[data-qa=applyButton]").remove(); };</script>')
    return f'<div id="slot">{frame if mode == "open" else empty if mode == "drawn-empty" else ""}</div>' + \
        (button if mode == "button" else "")


def open_page(chrome, mode="open", form=None):
    context = chrome.new_context()
    context.route("**/*", lambda route: route.fulfill(status=404, body=""))  # the form loads nothing
    pg = context.new_page()
    pg.set_default_timeout(3000)
    pg.set_content(posting_page(form or (FIXTURES / "form.html").read_text(encoding="utf-8"), mode))
    return context, pg


@pytest.fixture
def page(playwright_chrome):  # noqa: F811
    context, pg = open_page(playwright_chrome)
    yield pg
    context.close()


def q(title: str, kind: str, answer, native: str, id=None, key=None, options=(), required=True, **more) -> dict:
    return {"id": id or title, "title": title, "field": title, "kind": kind, "key": key, "options": list(options),
            "native": native, "required": required, "answer": answer} | more


def box(id: str, kind: str, answer, key=None, title="x") -> dict:
    return q(title, kind, answer, "comeet:field", id=id, key=key)


def choice(base: str, uids: list[int], kind: str, title: str, answer, options: list[str], native="comeet:radio", **more) -> dict:
    return q(title, kind, answer, native, id=base, options=options, option_uids=uids, **more)


def test_comeet_form_found_by_its_name_and_boxes_in_the_child_frame(page):
    frame = comeet.form_frame(page)
    assert frame is not None and frame is not page.main_frame and frame.locator("#inputFirstName").count() == 1


def test_comeet_a_frame_that_is_not_the_application_form_is_not_taken(playwright_chrome):  # noqa: F811
    form = (FIXTURES / "form.html").read_text(encoding="utf-8")
    context, pg = open_page(playwright_chrome, form=form)
    pg.set_content(f'<iframe name="comeet-referfriend-1" srcdoc="{html.escape(form)}"></iframe>')
    assert comeet.form_frame(pg) is None and not comeet.frame_drawn(pg)
    context.close()


def test_comeet_apply_button_pressed_only_while_no_application_frame_exists(playwright_chrome):  # noqa: F811
    context, pg = open_page(playwright_chrome, "button")
    assert comeet.form_frame(pg) is None
    comeet.recover(pg, POSTING)
    assert comeet.form_frame(pg) is not None and pg.locator('button[data-qa="applyButton"]').count() == 0
    comeet.recover(pg, POSTING)  # nothing to press now: it only waits for the frame
    assert comeet.form_frame(pg) is not None
    context.close()


def test_comeet_frame_already_drawn_is_waited_for_never_pressed_over(playwright_chrome, monkeypatch):  # noqa: F811
    context, pg = open_page(playwright_chrome, "drawn-empty")
    pg.evaluate('document.body.insertAdjacentHTML("beforeend", "<button data-qa=applyButton>x</button>")')
    monkeypatch.setattr(comeet, "FORM_WAIT_S", 1)
    comeet.recover(pg, POSTING)  # the frame exists but holds no form: no press, a short wait, no form
    assert pg.locator('button[data-qa="applyButton"]').count() == 1 and comeet.form_frame(pg) is None
    assert comeet.fill(pg, box("email", "email", "a@example.com"), None).startswith("FAIL")
    context.close()


def test_comeet_fills_each_widget_and_reads_it_back(page):
    filled = [box("firstName", "text", "Test", "first_name"), box("email", "email", "test@example.com", "email"),
              box("websiteUrl", "url", "https://www.example.com", "website"),
              box("linkedin", "url", "https://www.linkedin.com/in/test-person", "linkedin"),
              box("phone", "phone", "(201) 555-0123", "phone"), box("comment", "longtext", "A note."),
              q("Street Address", "text", "1 Main Street", "comeet:text", id="q1001_11"),
              q("Work History", "longtext", "Their words.", "comeet:textarea", id="q1001_15"),
              q("State", "choice", "FL", "comeet:dropdown", id="q1001_12", options=["AL", "AK", "FL"]),
              choice("q1001_13", [131, 132], "yesno", "Are you legally eligible to work in the United States?", "No", ["Yes", "No"]),
              choice("q1001_14", [141, 142, 143], "choice", "Do you have a valid driver's licence?", "Not sure", ["Yes", "No", "Not sure"]),
              choice("q1001_16", [161, 162, 163], "multichoice", "Which of these tools do you use?", ["Alpha", "Gamma"],
                     ["Alpha", "Beta", "Gamma"], native="comeet:ticks", required=False),
              q("Gender", "choice", "Female", "comeet:dropdown", id="q1002_21", options=["Male", "Female"], required=False)]
    assert [comeet.fill(page, x, None) for x in filled] == ["ok"] * len(filled)
    assert all(comeet.holds(page, x) for x in filled)
    frame = comeet.form_frame(page)
    assert frame.locator("#inputTel").input_value() == "(201) 555-0123"
    assert frame.locator('[id="1001_13_132"]').is_checked() and not frame.locator('[id="1001_13_131"]').is_checked()
    assert [frame.locator(f'[id="1001_16_16{i}"]').is_checked() for i in (1, 2, 3)] == [True, False, True]


def test_comeet_an_answer_that_changed_after_filling_no_longer_holds(page):
    x = q("Street Address", "text", "1 Main Street", "comeet:text", id="q1001_11")
    assert comeet.fill(page, x, None) == "ok" and comeet.holds(page, x)
    comeet.form_frame(page).locator('[name="Street Address"]').fill("Elsewhere")
    assert not comeet.holds(page, x)
    phone = box("phone", "phone", "201-555-0123", "phone")
    assert comeet.fill(page, phone, None) == "ok"
    comeet.form_frame(page).locator("#inputTel").fill("(202) 555-0123")
    assert not comeet.holds(page, phone)  # same length, another number: digits compared exactly


@pytest.mark.parametrize("number, shown, flag", [("(201) 555-0123", "(201) 555-0123", "United States +1"),
                                                 ("1-201-555-0123", "(201) 555-0123", "United States +1"),
                                                 ("+1 201 555 0123", "(201) 555-0123", "United States +1"),
                                                 ("+44 20 7946 0958", "2079460958", "United Kingdom +44")])
def test_comeet_phone_goes_in_with_its_country_code_and_reads_back_flag_and_digits(page, number, shown, flag):
    x = box("phone", "phone", number, "phone")
    assert comeet.fill(page, x, None) == "ok" and comeet.holds(page, x)
    frame = comeet.form_frame(page)
    assert frame.locator("#inputTel").input_value() == shown and frame.locator("#country").inner_text() == flag


@pytest.mark.parametrize("number", ["555-0100", "12345", "+12", "20155501234"])
def test_comeet_phone_that_names_no_country_and_is_not_a_us_number_left_to_the_user(page, number):
    assert comeet.fill(page, box("phone", "phone", number, "phone"), None).startswith("ASK")
    assert comeet.form_frame(page).locator("#inputTel").input_value() == ""


def test_comeet_dropdown_never_picks_an_option_not_offered(page):
    said = comeet.fill(page, q("State", "choice", "TX", "comeet:dropdown", id="q1001_12", options=["AL", "FL"]), None)
    assert said.startswith("ASK no option 'TX'") and "FL" in said
    assert comeet.form_frame(page).locator('[id="State"]').inner_text() == "Choose"


def test_comeet_radio_offered_answer_only_and_found_by_option_uid(page):
    x = choice("q1001_14", [141, 142, 143], "choice", "Do you have a valid driver's licence?", "Maybe", ["Yes", "No", "Not sure"])
    assert comeet.fill(page, x, None).startswith("ASK no option 'Maybe'")
    # the label carries more words than the option's title: the match is by the id's option uid
    comeet.form_frame(page).evaluate("document.querySelector('label[for=\"1001_14_143\"]').append(' - we will ask later')")
    assert comeet.fill(page, x | {"answer": "Not sure"}, None) == "ok" and comeet.holds(page, x | {"answer": "Not sure"})


def test_comeet_dropdown_drawn_as_radios_on_a_phone_layout_is_still_filled(page):
    x = choice("q1001_14", [141, 142, 143], "choice", "Do you have a valid driver's licence?", "No", ["Yes", "No", "Not sure"],
               native="comeet:dropdown")
    assert comeet.fill(page, x, None) == "ok" and comeet.holds(page, x)


def test_comeet_two_boxes_with_one_title_never_get_a_false_ok(page):
    frame = comeet.form_frame(page)
    frame.evaluate("() => { const e = document.querySelector('[name=\"Street Address\"]'); e.after(e.cloneNode(true)); }")
    x = q("Street Address", "text", "1 Main Street", "comeet:text", id="q1001_11")
    assert comeet.fill(page, x, None).startswith("ASK 2 boxes carry the title 'Street Address'")
    assert not comeet.holds(page, x)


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


def test_comeet_upload_the_page_does_not_show_is_asked_not_called_ok(page, tmp_path):
    pdf = tmp_path / "Test_Resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    comeet.form_frame(page).evaluate("document.getElementById('cv-name').id = 'elsewhere'")  # the name never shows
    assert comeet.fill(page, box("cv", "file", True, "resume"), str(pdf)).startswith("ASK upload not confirmed")


def test_comeet_ticks_unknown_type_and_missing_boxes(page):
    lone = choice("q1001_17", [171], "multichoice", "I certify that all statements made in this application are true.",
                  ["I Acknowledge"], ["I Acknowledge"], native="comeet:ticks", on_page=True)
    assert comeet.fill(page, lone, None).startswith("ASK")
    assert not comeet.form_frame(page).locator('[id="1001_17_171"]').is_checked()
    plain_lone = lone | {"title": "Yes I do", "on_page": True}
    assert comeet.fill(page, plain_lone, None).startswith("ASK")  # no consent words: still the user's
    unknown = q("Odd one", "text", "x", "comeet:unknown", id="q3001_43")
    assert comeet.fill(page, unknown, None).startswith("ASK a box Job Finder doesn't fill")  # before any page lookup
    assert comeet.fill(None, unknown, None).startswith("ASK a box Job Finder doesn't fill")
    assert comeet.fill(page, q("Not on this form", "text", "x", "comeet:text", id="q9_9"), None) == "FAIL question not on page"
    assert comeet.fill(page, box("nope", "text", "x"), None) == "FAIL question not on page"
    assert comeet.fill(page, box("nope", "text", "x") | {"required": False}, None).startswith("skipped")
    assert comeet.fill(page, q("Keep my data", "yesno", "Yes", "comeet:consent", id="gdprConsent"), None).startswith("ASK")


def test_comeet_ids_on_page_by_box_name_question_title_and_consent_ticks(page, monkeypatch):
    monkeypatch.setattr(comeet, "questions", lambda url: comeet.from_page(data("tenant-b")))
    ids = comeet.ids_on_page(page)
    assert ids[:4] == ["firstName", "lastName", "email", "phone"]
    assert {"q1001_11", "q1001_12", "q1001_13", "q1001_14", "q1001_15", "q1001_16", "q1001_17", "q1002_21"} <= set(ids)
    assert ids.count("q1001_16") == 1 and "gdprConsent" in ids and "smsOptIn" in ids and "linkedin" in ids
    assert not any(i.startswith("label:") for i in ids)  # every title-named box matched a question
    monkeypatch.setattr(comeet, "questions", lambda url: [])
    assert "label:Street Address" in comeet.ids_on_page(page)


def test_comeet_closed_form_has_no_ids(playwright_chrome):  # noqa: F811
    context = playwright_chrome.new_context()
    pg = context.new_page()
    pg.set_content("<button data-qa='applyButton'>APPLY</button>")
    assert comeet.ids_on_page(pg) == [] and comeet.fill(pg, box("email", "email", "a@example.com"), None).startswith("FAIL")
    context.close()


def test_comeet_draft_leaves_the_users_ticks_and_survey_unasked_and_unneeded():
    qs = [x | {"answer": None} for x in comeet.from_page(data("tenant-d"))]
    drafted = shared.draft(qs, {"email": "a@example.com", "phone": "201-555-0123", "name": "Test Applicant"})
    by_id = {a["id"]: a for a in drafted}
    for id in ("gdprConsent", "smsOptIn", "q3001_47", "q3003_61"):
        assert shared.SIGN_ON_PAGE in by_id[id]["source"] and not by_id[id]["answer"]
    assert not {a["id"] for a in shared.missing(drafted)} & {"gdprConsent", "smsOptIn", "q3001_47", "q3003_61"}


def test_comeet_required_sms_question_of_a_screening_questionnaire_is_the_users_to_answer():
    c = comeet.from_page(data("tenant-c"))
    sms = next(x for x in c if x["title"].startswith("SMS Consent"))
    assert sms["required"] and shared.signs(sms["title"])
    drafted = shared.draft([x | {"answer": None} for x in c], {"email": "a@example.com", "phone": "201-555-0123"})
    assert sms["id"] not in {a["id"] for a in shared.missing(drafted)}
