import importlib
import inspect
import json
import pkgutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from chrome_process import CHROME_POLL_S, DEVTOOLS_ANSWER_S, headless_chrome

from apply import answers, browser, form, questions, systems
from apply.systems import adp, ashby, bamboohr, breezy, greenhouse, icims, jazzhr, jobvite, lever, loxo, manatal, oracle, paycom, paylocity, smartrecruiters, teamtailor, ukg, workable, workday, zoho

CONTACT = {"name": "Ada King Lovelace", "email": "ada@example.com", "phone": "555-0100",
           "links": ["linkedin.com/in/ada", "github.com/ada"]}
CONTRACT = {"NAME": str, "READY": str, "SOURCES": tuple, "EXAMPLES": tuple,
            "matches": 1, "application_url": 1, "questions": 1, "fill": 3, "ids_on_page": 1}


def q(title, kind="text", key=None, required=True, options=(), id=None):
    return questions.question(id or title, title, kind, required, options, key)


NEVER_NOTES = {"never_mention": [{"said": 'never "Globex"'}]}


def test_never_mention_form_ai_answer_fails():
    a = {**q("Why us?"), "answer": "I admired Globex for years.", "source": "resume"}
    fails, warns = form.never_mention([a], notes=NEVER_NOTES)
    assert len(fails) == 1 and "Globex" in fails[0] and not warns


def test_never_mention_form_users_own_answer_only_warns():
    a = {**q("Why us?"), "answer": "I admired Globex for years.", "source": questions.USER_SAID}
    fails, warns = form.never_mention([a], notes=NEVER_NOTES)
    assert not fails and len(warns) == 1 and "ask them" in warns[0]


def test_never_mention_form_employer_only_warns(monkeypatch, capsys):
    monkeypatch.setattr(form.about, "load", lambda: NEVER_NOTES)
    a = {**q("Why us?"), "answer": "I like Globex.", "source": "resume"}
    form.refuse([a], "Globex")  # the employer written to: warns, no exit
    assert "warning" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        form.refuse([a])  # not the employer: fails


def test_never_mention_form_clean_answers_and_employer_pass():
    a = {**q("Why us?"), "answer": "Good fit.", "source": "resume"}
    assert form.never_mention([a], notes=NEVER_NOTES) == ([], [])
    b = {**q("Why us?"), "answer": "I like Globex.", "source": "resume"}
    fails, warns = form.never_mention([b], company="Globex", notes=NEVER_NOTES)
    assert not fails and len(warns) == 1


# --- every system: same contract, so adding one never touches the shared code ---

@pytest.mark.parametrize("module", [m.name for m in pkgutil.iter_modules(systems.__path__)])
def test_every_system_module_is_found_and_keeps_the_contract(module):
    system = importlib.import_module(f"apply.systems.{module}")
    assert system in systems.SYSTEMS, f"{module} not found by systems.discover()"
    for name, want in CONTRACT.items():
        got = getattr(system, name)
        if isinstance(want, type):
            assert isinstance(got, want), name
        else:
            # a defaulted parameter is the system's own extra (Greenhouse: questions(url, schools=1))
            assert sum(p.default is p.empty for p in inspect.signature(got).parameters.values()) == want, name
    assert system.SOURCES and system.EXAMPLES and all(isinstance(x, str) for x in system.SOURCES + system.EXAMPLES)


# optional members the shared code calls by name -> how many arguments it passes; a helper of the
# same name taking other arguments crashed every fill (JazzHR's gone(response), 2026-10-07)
OPTIONAL = {"closed": 1, "gone": 2, "holds": 2, "read": 1, "on_tab": 2, "step": 1, "page_errors": 1}


@pytest.mark.parametrize("system", systems.SYSTEMS, ids=lambda s: s.__name__.rsplit(".", 1)[-1])
def test_optional_members_take_what_the_shared_code_passes(system):
    for name, n in OPTIONAL.items():
        if hasattr(system, name):
            params = inspect.signature(getattr(system, name)).parameters.values()
            assert sum(p.default is p.empty for p in params) == n, f"{name}: shared code passes {n}"


# systems whose answers form.recheck reads back off the page (shown value, never the filler's word);
# the other systems are left as filled until they join this list
IN_SCOPE = [greenhouse, ashby, lever, jazzhr, workable, bamboohr, oracle, icims, smartrecruiters, ukg, paylocity, adp, paycom, manatal, breezy, teamtailor, zoho, loxo, jobvite]


@pytest.mark.parametrize("system", IN_SCOPE, ids=lambda s: s.__name__.rsplit(".", 1)[-1])
def test_read_back_systems_define_holds(system):
    assert sum(p.default is p.empty for p in inspect.signature(system.holds).parameters.values()) == 2


def test_systems_found_in_name_order_no_hand_list():
    names = [m.__name__.rsplit(".", 1)[-1] for m in systems.SYSTEMS]
    assert names == sorted(m.name for m in pkgutil.iter_modules(systems.__path__))


@pytest.mark.parametrize("system", systems.SYSTEMS, ids=lambda s: s.__name__.rsplit(".", 1)[-1])
def test_each_example_link_matches_exactly_one_system(system):
    for link in system.EXAMPLES:
        assert [s for s in systems.SYSTEMS if s.matches(link)] == [system], link
        assert system.matches(system.application_url(link)), link
        assert "acme" in link.casefold(), "example links stay anonymised"


def test_link_picks_its_system_or_says_where_else():
    assert systems.for_url("https://jobs.ashbyhq.com/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a") is ashby
    assert systems.for_url("https://boards.greenhouse.io/acme/jobs/1") is greenhouse
    assert systems.for_url("https://acme.recruitee.com/o/analyst") is None
    assert systems.for_url("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/Remote/Analyst_R1") is workday
    assert "Workday" in systems.elsewhere("https://wd5.myworkday.com/acme/d/inst/1$1/2.htmld")


# --- shared answers: work the same for every system ---

@pytest.mark.parametrize("given", ["linkedin.com/in/ada", "www.linkedin.com/in/ada", "https://linkedin.com/in/ada",
                                   "http://linkedin.com/in/ada", "https://www.linkedin.com/in/ada", "https://uk.linkedin.com/in/ada"])
def test_linkedin_link_written_as_linkedin_writes_it(given):
    # Gem refused "https://linkedin.com/in/..." on a user's form (2026-10-26): every spelling -> one
    assert questions.link({"links": [given]}, "linkedin.") == "https://www.linkedin.com/in/ada"



def test_resume_answers_only_what_it_states():
    qs = [q("Name", key="name"), q("First name", key="first_name"), q("Last name", key="last_name"),
          q("Email", "email"), q("Phone", "phone"), q("LinkedIn Profile URL", key="linkedin"),
          q("GitHub", key="github"), q("Location", "location", key="location"), q("Why us?", "longtext")]
    got = {a["title"]: a["answer"] for a in questions.draft(qs, CONTACT)}
    assert got["Name"] == "Ada King Lovelace"
    assert got["First name"] is None and got["Last name"] is None  # Ada King / Lovelace or Ada / King Lovelace
    assert got["Email"] == "ada@example.com" and got["Phone"] == "555-0100"
    assert got["LinkedIn Profile URL"] == "https://www.linkedin.com/in/ada"
    assert got["GitHub"] == "https://www.github.com/ada"
    assert got["Location"] is None and got["Why us?"] is None  # the user's, never guessed


def test_link_questions_recognised_by_title():
    assert questions.key_from_title("LinkedIn Profile URL", "text") == "linkedin"
    assert questions.key_from_title("Portfolio or website", "url") == "portfolio"
    assert questions.key_from_title("Personal website", "url") == "website"
    assert questions.key_from_title("Why LinkedIn?", "longtext") is None


def test_phone_box_recognised_by_title():
    want = {"Phone": "phone", "Phone Number": "phone", "Mobile phone number": "phone", "Cell": "phone",
            "Your best contact phone": "phone", "Reference phone": None, "Do you have a phone?": None,
            "Phone interview availability": None, "Emergency contact phone": None}
    assert {t: questions.key_from_title(t, "text") for t in want} == want


NAME_BOXES = [q("Name", key="name"), q("First name", key="first_name"), q("Last name", key="last_name")]


def name_answers(contact, boxes=NAME_BOXES):
    return {a["title"]: (a["answer"], a["source"]) for a in questions.draft(boxes, contact)}


@pytest.mark.parametrize("name, first, last", [
    ("Ada Lovelace", "Ada", "Lovelace"),        # two words: said outright
    ("Mary Ann Smith", None, None),             # Mary Ann / Smith or Mary / Ann Smith: never guessed
    ("J. Smith", None, None),                   # an initial on the page is not what a form wants
    ("Ada L", None, None),
    ("Sukarno", "Sukarno", None),               # a mononym has no last name to give
])
def test_first_and_last_only_when_the_name_says_it_outright(name, first, last):
    got = name_answers({"name": name})
    assert got["Name"][0] == name
    assert (got["First name"][0], got["Last name"][0]) == (first, last)
    assert all(source == questions.ASK for answer, source in got.values() if answer is None)


def test_name_boxes_recognised_by_title():
    want = {"Legal first name": "legal_first", "Full legal name": "legal_name", "Name for background check": "legal_name",
            "Preferred name": "preferred_name", "Preferred first name": "preferred_first",
            "What name do you go by?": "preferred_name", "Other names used": "other_names", "Maiden name": "other_names",
            "Surname": "last_name", "Middle name": "middle_name", "Full name": "name",
            "Referrer name": None, "Hiring manager name": None, "Name of school": None, "Username": None}
    assert {t: questions.key_from_title(t, "text") for t in want} == want


LEGAL = {"name": "J. Doe", "legal_first": "Jane", "legal_middle": "Quinn", "legal_last": "Doe",
         "other_names": ["Jane Roe"]}


def test_legal_box_gets_legal_name_and_preferred_box_the_page_name():
    boxes = [q(t, key=questions.key_from_title(t, "text")) for t in
             ("Legal first name", "Legal last name", "Full legal name", "Preferred name", "Other names used")]
    got = name_answers(LEGAL, boxes)
    assert got["Legal first name"][0] == "Jane" and got["Legal last name"][0] == "Doe"
    assert got["Full legal name"][0] == "Jane Quinn Doe"
    assert got["Preferred name"][0] == "J. Doe"
    assert got["Other names used"][0] == "Jane Roe"
    assert name_answers({"name": "J. Doe"}, boxes)["Full legal name"] == (None, questions.ASK)  # no legal fields


def test_plain_name_box_asks_once_when_page_and_legal_differ_then_reuses_the_answer():
    got = name_answers(LEGAL)
    assert got["Name"] == got["First name"] == got["Last name"] == (None, questions.ASK_FORM_NAME)
    legal = name_answers({**LEGAL, "form_name": "legal"})
    assert [legal[t][0] for t in ("Name", "First name", "Last name")] == ["Jane Quinn Doe", "Jane", "Doe"]
    page = name_answers({**LEGAL, "form_name": "page"})
    assert [page[t][0] for t in ("Name", "First name", "Last name")] == ["J. Doe", "J.", "Doe"]


@pytest.mark.parametrize("page", ["José García", "jose garcia", "JOSÉ  GARCÍA", "José Luis García"])
def test_accents_case_spacing_and_a_left_out_middle_name_are_no_mismatch(page):
    got = name_answers({"name": page, "legal_first": "José", "legal_middle": "Luis", "legal_last": "García"})
    assert got["Name"][0] == page
    assert (got["First name"][0], got["Last name"][0]) == ("José", "García")


# Apply = the yes to upload (owner 2026-10-13): on => resume box answered, cover letter still asked;
# off or not yet asked => no file answered by the program; switched off later => the old yes lapses
def test_apply_click_is_the_upload_yes_only_while_the_setting_is_on():
    boxes = [q("Resume/CV", "file", "resume"), q("Cover letter", "file", "cover_letter")]
    on = questions.draft(boxes, CONTACT, config={"upload_on_apply": True})
    assert [(a["answer"], a["source"]) for a in on] == [(True, questions.UPLOAD_ON_APPLY), (None, questions.ASK)]
    for setting in (None, False):
        assert [a["answer"] for a in questions.draft(boxes, CONTACT, config={"upload_on_apply": setting})] == [None, None]
    assert questions.draft(boxes, CONTACT, on, {"upload_on_apply": False})[0]["answer"] is None
    said = [{**on[0], "source": questions.USER_SAID}]  # a yes given in the chat stays
    assert questions.draft(boxes, CONTACT, said, {"upload_on_apply": False})[0]["answer"] is True


# cover_letter: never (owner 2026-11-02): no question; optional box empty, required box gets the letter; default asks
def test_cover_letter_never_empties_an_optional_box_and_writes_for_a_required_one():
    optional, required = q("Cover letter", "file", "cover_letter", False), q("Cover letter", "file", "cover_letter")
    never = {"cover_letter": "never"}
    left = questions.draft([optional], CONTACT, config=never)
    assert (left[0]["answer"], left[0]["source"]) == (None, questions.COVER_LETTER_OFF)
    assert questions.missing(left) == [] and not form.for_the_user(left[0]) and form.letter_note(left) == ""
    write = questions.draft([required], CONTACT, config=never)
    assert (write[0]["answer"], write[0]["source"]) == (None, questions.COVER_LETTER_REQUIRED)
    assert questions.missing(write) == write and form.letter_note(write).startswith("cover letter box is required")
    assert not questions.unvouched([{**write[0], "answer": True}])
    assert form.letter_note([{**write[0], "answer": True}]) == ""
    for config in ({"cover_letter": "ask"}, {}):
        assert questions.draft([required], CONTACT, config=config)[0]["source"] == questions.ASK
    both = questions.draft([q("Resume/CV", "file", "resume"), required], CONTACT,
                           config={"upload_on_apply": True, "cover_letter": "never"})
    assert "Apply click was the yes" in form.upload_note(greenhouse, both)
    kept = [{**write[0], "answer": True}]  # the written letter survives a second prepare
    assert questions.draft([required], CONTACT, kept, never)[0]["answer"] is True


def test_every_standing_choice_is_asked_in_one_question_at_the_first_form_then_never():
    ask = form.standing_ask({})
    assert ask.startswith("ask once, ONE clickable multiSelect") and ask.count("\n  - ") == len(form.STANDING)
    assert "ticked text_messages: false" in ask and "ticked upload_on_apply: true" in ask
    assert "continue_on_apply" not in form.standing_ask({"continue_on_apply": False})
    assert form.standing_ask({"upload_on_apply": True, "continue_on_apply": False, "text_messages": True,
                              "saved_answers": False}) == ""
    # one left: a Yes / No question (a multiSelect needs 2-4 options)
    one = form.standing_ask({"upload_on_apply": True, "continue_on_apply": False, "text_messages": True})
    assert "multiSelect" not in one and "Yes (Recommended) -> saved_answers: true / No -> false" in one
    # a form whose system takes the file when chosen: the upload option names it
    assert f"{greenhouse.NAME}, this form: as soon as the file is chosen" in form.standing_ask({}, greenhouse)
    assert "this form" not in form.standing_ask({})


def test_apply_click_is_the_upload_yes_once_set():
    resume = [{**q("Resume/CV", "file", "resume"), "answer": None, "source": questions.ASK}]
    told = [{**resume[0], "answer": True, "source": questions.UPLOAD_ON_APPLY}]
    assert "Apply click was the yes" in form.upload_note(greenhouse, told)
    assert "in the question asking" in form.upload_note(greenhouse, resume)


def test_earlier_answers_survive_a_second_prepare():
    old = [{"id": "Why us?", "title": "Why us?", "answer": "Their words.", "source": "user"}]
    assert questions.draft([q("Why us?", "longtext")], CONTACT, old)[0]["answer"] == "Their words."


def test_work_permit_only_for_the_same_us_question():
    config = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False}}
    same = [q("Are you legally authorized to work in the U.S. without restriction for any employer?", "yesno"),
            q("Will you now or in the future require immigration sponsorship to work in the U.S.?", "yesno")]
    assert [a["answer"] for a in questions.draft(same, CONTACT, config=config)] == ["Yes", "No"]
    other = [q("Are you authorized to work in Canada?", "yesno"),
             q("Are you legally authorized to work in the U.S. without restriction for any employer?")]
    assert [a["answer"] for a in questions.draft(other, CONTACT, config=config)] == [None, None]
    unset = questions.draft(same, CONTACT, config={"work_authorization": {"authorized_us": None}})
    assert unset[0]["answer"] is None and unset[0]["source"] == questions.ASK
    unnamed = [q("Will you now or in the future require sponsorship for an immigration-related employment benefit, "
                 "such as H-1B, E-3, TN, etc.?*", "yesno")]
    assert questions.draft(unnamed, CONTACT, config=config)[0]["answer"] == "No"
    visa = {"work_authorization": {"authorized_us": None, "needs_sponsorship": True}}
    assert questions.draft(unnamed, CONTACT, config=visa)[0]["answer"] == "Yes"
    # no visa class, no country: stays the user's (the job's other countries, an inverted wording)
    unclear = [q("Are you able to work without sponsorship now and in the future?", "yesno"),
               q("Will you now or in the future require Skilled Worker visa sponsorship?", "yesno"),
               q("Are you able to work without H-1B sponsorship now and in the future?", "yesno")]
    assert [a["answer"] for a in questions.draft(unclear, CONTACT, config=config)] == [None, None, "Yes"]
    assert [a["answer"] for a in questions.draft(unclear, CONTACT, config=visa)] == [None, None, None]


# a Workday form, 2026-11-04: green card holder asked on every form; its yes/no questions are menus, kind "choice"
def test_work_permit_any_wording_of_the_us_question():
    free = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False}}
    menu = ["Yes", "No", "Yes", "No"]
    asked = [q("Are you eligible to work in the US?", "yesno"),
             q("Do you have the legal right to work in the United States?", "yesno"),
             q("Will you now or in the future require sponsorship to legally work in the US for the position?", "choice", options=menu)]
    assert [a["answer"] for a in questions.draft(asked, CONTACT, config=free)] == ["Yes", "Yes", "No"]
    visa = {"work_authorization": {"authorized_us": True, "needs_sponsorship": True}}
    assert questions.draft(asked[:2], CONTACT, config=visa)[0]["answer"] is None
    student = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False, "student_visa": True}}
    assert questions.draft(asked[:2], CONTACT, config=student)[1]["answer"] is None
    other = [q("Are you eligible to work in Canada?", "yesno"), q("Are you authorized to work for this employer only?", "yesno"),
             q("Are you authorized to work? Tell us about it", "yesno"),
             q("Are you authorized to work in the US on a visa?", "yesno")]
    assert [a["answer"] for a in questions.draft(other, CONTACT, config=free)] == [None] * 4


# Octane's Greenhouse form, 2026-11-09: a green card holder asked "Do you require work authorization?" + a required
# context box under it - both from setup's answers, a US job only
def test_require_work_authorization_is_no_for_someone_free_to_work():
    free = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False, "citizen_or_permanent_resident": True}}
    asked = [q("Do you require work authorization?\n", "yesno"),
             q("If applicable, please provide additional context to the previous question.", "longtext")]
    got = questions.draft(asked, CONTACT, config=free, job_in_us=True)
    assert [a["answer"] for a in got] == ["No", questions.PERMIT_CONTEXT_ANSWER]
    assert [a["answer"] for a in questions.draft(asked, CONTACT, config=free)] == [None, None]
    us = [q("Will you require work authorization to work in the United States?", "yesno")]
    assert questions.draft(us, CONTACT, config=free)[0]["answer"] == "No"
    for wa in ({"authorized_us": True, "needs_sponsorship": True}, {"authorized_us": True, "needs_sponsorship": False,
               "student_visa": True}, {"authorized_us": None}):
        assert [a["answer"] for a in questions.draft(asked, CONTACT, config={"work_authorization": wa}, job_in_us=True)] \
            == [None, None]
    other = [q("Do you require work authorization in Canada?", "yesno"), q("Do you need a work visa?", "yesno"),
             q("Do you require work authorization sponsorship?", "yesno")]
    assert [a["answer"] for a in questions.draft(other, CONTACT, config=free, job_in_us=True)] == [None] * 3
    # a context box after any other question stays asked
    alone = [q("What is your strongest language?"), asked[1]]
    assert questions.draft(alone, CONTACT, config=free, job_in_us=True)[1]["answer"] is None


def test_country_the_job_is_in_is_the_us_question_only_for_a_us_job():
    free = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False}}
    asked = [q("Are you eligible to work in the country in which this position is located?", "yesno"),
             q("Are you legally authorized to work in the country where the job is located without any restrictions?", "yesno"),
             q("Will you now, or in the future, require sponsorship to work in the country where the job is located?", "yesno")]
    assert [a["answer"] for a in questions.draft(asked, CONTACT, config=free, job_in_us=True)] == ["Yes", "Yes", "No"]
    assert [a["answer"] for a in questions.draft(asked, CONTACT, config=free)] == [None] * 3
    student = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False, "student_visa": True}}
    assert questions.draft(asked[:1], CONTACT, config=student, job_in_us=True)[0]["answer"] is None


def test_job_in_us_reads_the_job_list(tmp_path, monkeypatch):
    import cfg
    import store
    db = tmp_path / "jobs.db"
    conn = store.connect(db)
    rows = [("here", ["ca", "us"]), ("away", ["ca"]), ("unknown", [])]
    store.upsert(conn, [{"public_slug": s, "tier": "1", "title": "T", "url": f"https://x/{s}", "countries": c} for s, c in rows],
                 "2026-11-04T00:00:00Z")
    conn.commit()
    conn.close()
    monkeypatch.setattr(cfg, "db_path", lambda config: db)
    assert [form.job_in_us({}, s) for s in ("here", "away", "unknown", "pasted")] == [True, False, False, False]


# a Greenhouse form, 2026-10-27: filled "No" from needs_sponsorship: false - its Yes is the opposite
def test_authorized_without_sponsorship_is_yes_when_none_needed():
    title = ("Are you legally authorized to work in the United States for Acme on a full-time basis, without "
             "current or future employer sponsorship (including H-1B, OPT, CPT, or STEM OPT)?")
    ask = [q(title, "yesno"), q("Can you work in the US without visa sponsorship?", "yesno")]
    free = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False}}
    assert [a["answer"] for a in questions.draft(ask, CONTACT, config=free)] == ["Yes", "Yes"]
    needs = {"work_authorization": {"authorized_us": True, "needs_sponsorship": True}}
    assert [a["answer"] for a in questions.draft(ask, CONTACT, config=needs)] == ["No", "No"]
    student = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False, "student_visa": True}}
    assert questions.draft(ask[:1], CONTACT, config=student)[0]["answer"] is None


def test_citizen_or_green_card_answered_only_for_the_us():
    config = {"work_authorization": {"citizen_or_permanent_resident": True}}
    us = [q("Are you a US citizen or lawful permanent resident?", "yesno"),
          q("Are you a U.S. citizen or green card holder?", "yesno")]
    assert [a["answer"] for a in questions.draft(us, CONTACT, config=config)] == ["Yes", "Yes"]
    canada = [q("Are you a Canadian citizen or permanent resident?", "yesno")]
    assert questions.draft(canada, CONTACT, config=config)[0]["answer"] is None
    unset = questions.draft(us, CONTACT, config={"work_authorization": {}})
    assert unset[0]["answer"] is None and unset[0]["source"] == questions.ASK



# "Are you eligible to obtain a clearance?" is setup's clearance answer; one held now (its level, "current") is
# theirs to say each time - a clearance stops being current 2 years after leaving it
def test_clearance_to_get_from_settings_one_held_always_asked():
    config = {"work_authorization": {"can_hold_clearance": True}}
    get = [q("Are you eligible for a clearance?", "yesno"),
           q("This position requires a U.S. security clearance. Successful applicants must demonstrate that they can "
             "obtain the necessary government security clearance. Are you eligible to obtain a clearance based on "
             "these requirements?", "yesno")]
    assert [a["answer"] for a in questions.draft(get, CONTACT, config=config)] == ["Yes", "Yes"]
    held = [q("Do you have a current DoD security clearance?", "yesno"),
            q("Are you willing to undergo a security clearance process?", "yesno")]
    assert [a["answer"] for a in questions.draft(held, CONTACT, config=config)] == [None, None]
    no_citizen = {"work_authorization": {"citizen_or_permanent_resident": False}}
    assert questions.draft(get[:1], CONTACT, config=no_citizen)[0]["answer"] == "No"

SENSITIVE = [
    ("Date of birth", "date", "date of birth"),
    ("Birthdate (MM/DD/YYYY)", "text", "date of birth"),
    ("DOB", "date", "date of birth"),
    ("Graduation date", "date", "graduation date"),
    ("What year did you graduate from high school?", "number", "graduation date"),
    ("Year of graduation", "number", "graduation date"),
    ("When did you graduate?", "text", "graduation date"),
    ("Have you ever been convicted of a felony?", "yesno", "criminal history"),
    ("Do you have any criminal convictions in the last 7 years?", "yesno", "criminal history"),
    ("Have you ever been arrested or pleaded guilty to a misdemeanor?", "yesno", "criminal history"),
    ("Please explain any gaps in your employment history", "longtext", "work break"),
    ("Why were you unemployed between jobs?", "longtext", "work break"),
    ("Tell us about any career break longer than six months", "longtext", "work break"),
    ("Do you have a disability or medical condition we should know about?", "yesno", "disability or health"),
    ("Voluntary Self-Identification of Disability", "choice", "disability or health"),
    ("Will you need a reasonable accommodation to complete the interview?", "yesno", "disability or health"),
    ("Have you ever been the subject of a FINRA disciplinary action?", "yesno", "regulatory or disciplinary history"),
    ("Are you subject to a statutory disqualification?", "yesno", "regulatory or disciplinary history"),
    ("Have you ever been named in a customer complaint or arbitration?", "yesno", "regulatory or disciplinary history"),
    ("Has your securities license ever been revoked or suspended?", "yesno", "regulatory or disciplinary history"),
    ("Have you ever been terminated or asked to resign from a job?", "yesno", "being let go from a job"),
    ("Were you ever discharged or permitted to resign after allegations?", "yesno", "being let go from a job"),
    ("Have you filed for bankruptcy in the past 10 years?", "yesno", "credit or bankruptcy"),
    ("Do you have any unsatisfied judgments or liens against you?", "yesno", "credit or bankruptcy"),
    ("Other names used", "text", "other names"),
    ("Have you ever been known by any other names?", "text", "other names"),
]
NEAR_MISSES = ["Are you at least 18 years of age?", "Does your date of birth make you 18 or older?", "Post-graduation plans",
               "Do you hold a graduate degree?", "Experience in a recording studio", "Degree in criminal justice?",
               "Years of experience with criminal defense cases", "BLS certification for cardiac arrest",
               "Describe a gap analysis you led", "Are you available over spring break?",
               "Experience with medical devices", "Tell us about your health and safety training",
               "Previous employer name", "Why us?",
               # someone's job, not their record: compliance, payroll, HR, credit and paralegal postings
               "Experience handling customer complaints", "Garnishments processing",
               "Describe FINRA investigations you supported", "Experience with bankruptcy filings",
               "Years of experience reviewing credit reports", "Why are you leaving your current role?",
               "Have you ever been employed by Acme?", "Experience with SEC filings",
               "Describe your experience with disciplinary actions as an HR partner"]


@pytest.mark.parametrize("title, kind, want", SENSITIVE)
def test_sensitive_questions_tagged_and_left_for_the_user(title, kind, want):
    (a,) = questions.draft([q(title, kind, key=questions.key_from_title(title, kind))], CONTACT)
    assert questions.sensitive(a, CONTACT) == want
    assert a["answer"] is None and a["source"] == f"{questions.ASK} - sensitive: {want}"


@pytest.mark.parametrize("title", NEAR_MISSES)
def test_near_miss_titles_not_tagged(title):
    kind = "yesno" if title.endswith("?") else "text"
    assert questions.sensitive(q(title, kind, key=questions.key_from_title(title, kind)), CONTACT) is None


def test_sensitive_question_stays_blank_even_when_a_saved_answer_fits():
    config = {"work_authorization": {"authorized_us": True}}
    both = q("Are you authorized to work in the U.S. without restriction, and have you ever been convicted of a "
             "crime?", "yesno")
    assert questions.draft([both], CONTACT, config=config)[0]["answer"] is None
    # a program-filled answer from before the tag is dropped; the user's own answer survives
    auto = [{"id": both["id"], "title": both["title"], "answer": "Yes", "source": "search settings - name it to the user"}]
    assert questions.draft([both], CONTACT, auto, config)[0]["answer"] is None
    theirs = [{"id": both["id"], "title": both["title"], "answer": "No", "source": "user"}]
    assert questions.draft([both], CONTACT, theirs, config)[0]["answer"] == "No"
    # other names saved in resume details are theirs to give: no tag, answer filled
    other = q("Other names used", key="other_names")
    assert questions.draft([other], LEGAL)[0]["answer"] == "Jane Roe"
    assert questions.draft([other], CONTACT, [{"id": other["id"], "title": other["title"], "answer": "Jane Roe", "source": "resume"}])[0][
        "answer"] is None


CONSENT = ["I agree to the Terms and Conditions", "I have read the Privacy Notice", "Privacy policy consent",
           "SMS consent", "I consent to receive text messages about my application",
           "Would you like to receive SMS updates about your application?", "May we text you?",
           "Electronic Signature", "Signature (type your full name)", "E-sign: type your legal name",
           "Type your full name to sign", "I certify that the information above is true and complete",
           "I acknowledge that I have read the above statement", "Opt in to automated calls",
           "Terms of Use", "Do you give us permission to text you?"]
CONSENT_NEAR_MISSES = ["Do you hold a Series 7 license?", "Describe a project you signed off",
                       "Privacy engineering experience?", "Experience obtaining informed consent in clinical trials?",
                       "Do you hold a professional certification?", "Experience with digital signature algorithms",
                       "Are you authorized to work in the United States?", "Why us?"]


@pytest.mark.parametrize("title", CONSENT)
def test_consent_terms_and_signature_left_for_the_user_on_the_page(title):
    kind = "yesno" if title.endswith("?") or title.startswith(("I ", "SMS", "Opt", "Privacy")) else "text"
    (a,) = questions.draft([q(title, kind, key=questions.key_from_title(title, kind))], CONTACT)
    assert questions.never_draft(title) == "agreeing, consenting or signing"
    assert a["answer"] is None and a["source"] == f"{questions.ASK} - {questions.SIGN_ON_PAGE}: {questions.SIGNING}"
    assert "(yours to do on the page: agreeing, consenting or signing)" in form.line(a)


@pytest.mark.parametrize("title", CONSENT_NEAR_MISSES)
def test_consent_near_misses_not_tagged(title):
    assert questions.never_draft(title) != questions.SIGNING


# measured 2026-10-05, Greenhouse tenant E (employer's own page), a required question
AI_ATTESTATION = ("I confirm that my application materials and interview responses reflect my own work and were not "
                  "generated, edited, or supplemented by AI tools (e.g., ChatGPT, Gemini, Claude, etc.).")
AI_USE = [AI_ATTESTATION, "Did you use AI tools such as ChatGPT to write or edit your resume or cover letter?",
          "I certify that my responses to this application were not written by artificial intelligence.",
          "Was any part of your application generated using AI?"]
AI_NEAR_MISSES = ["Do you have experience with AI tools such as ChatGPT or Copilot?",
                  "Describe how you have used generative AI in your work.",
                  "Tell us about a time you used AI to draft responses to customers.",
                  "How would you use LLMs to help our recruiting team review applications?",
                  "Please confirm your email address"]


@pytest.mark.parametrize("title", AI_USE)
def test_ai_use_attestation_left_for_the_user_on_the_page(title):
    (a,) = questions.draft([q(title, "yesno")], CONTACT)
    assert questions.never_draft(title) == questions.AI_USE and questions.signs(title)
    assert a["answer"] is None and a["source"] == f"{questions.ASK} - {questions.SIGN_ON_PAGE}: {questions.AI_USE}"
    assert "(yours to do on the page: saying whether AI helped)" in form.line(a)
    # a Yes the AI wrote, or the user's own "you said": never kept, never typed, not counted missing
    said = {**a, "answer": "Yes", "source": questions.USER_SAID}
    assert questions.draft([q(title, "yesno")], CONTACT, [said])[0]["answer"] is None
    assert questions.missing([a]) == [] and questions.on_page([said])
    with pytest.raises(SystemExit, match="ticks or signs these on the page"):
        form.refuse([said])
    assert questions.left_on_page(a) == "ASK yours to do on the page - saying whether AI helped"
    assert "tailored with AI help" in form.ai_note([a]) and form.ai_note([q("Why us?", "longtext")]) == ""


@pytest.mark.parametrize("title", AI_NEAR_MISSES)
def test_ai_use_near_misses_not_tagged(title):
    assert questions.never_draft(title) != questions.AI_USE and not questions.signs(title)


def test_signature_box_never_answered_from_the_resume():
    for title in ("Signature (type your full name)", "Electronic signature - legal name", "Full name (signature)"):
        assert questions.key_from_title(title, "text") is None, title
        (a,) = questions.draft([q(title, key=questions.key_from_title(title, "text"))], CONTACT)
        assert a["answer"] is None, title
    # a system's own name field id on a signing box: still not the resume's name
    (a,) = questions.draft([q("Signature (type your full name)", key="name")], CONTACT)
    assert a["answer"] is None


def test_consent_answer_never_kept_never_typed_and_not_counted_missing():
    terms = q("I agree to the Terms and Conditions", "yesno")
    # even the user's own "you said" from an earlier prepare is dropped: they tick it on the page
    old = [{**terms, "answer": "Yes", "source": questions.USER_SAID}]
    (a,) = questions.draft([terms], CONTACT, old)
    assert a["answer"] is None and a["source"].startswith(questions.ASK)
    assert questions.missing([a]) == []
    assert questions.on_page([{**a, "answer": "Yes", "source": questions.USER_SAID}])
    with pytest.raises(SystemExit, match="ticks or signs these on the page"):
        form.refuse([{**a, "answer": True, "source": questions.USER_SAID}])


def test_old_answer_kept_only_for_the_same_id_and_title():
    old = [{"id": "rc_select_4", "title": "Please tell us: why us?", "answer": "Their words.", "source": questions.USER_SAID}]
    # same question, polite wording and case folded away: kept
    assert questions.draft([q("Why us?", "longtext", id="rc_select_4")], CONTACT, old)[0]["answer"] == "Their words."
    # a generated id naming another question on the next load: drafted fresh
    (a,) = questions.draft([q("Anything else we should know?", "longtext", id="rc_select_4")], CONTACT, old)
    assert a["answer"] is None and a["source"] == questions.ASK
    # an id that held a "you said" answer now on a consent box: blank, the user's on the page
    (a,) = questions.draft([q("SMS consent", "yesno", id="rc_select_4")], CONTACT, old)
    assert a["answer"] is None and a["source"].startswith(questions.ASK)


def test_fill_report_by_id_when_two_questions_share_a_title(tmp_path, monkeypatch, capsys):
    import contextlib

    from resume import tailor
    folder = tmp_path / "7 - Acme - Analyst"
    phones = [{**q("Phone", "phone", id="p1"), "answer": "555-0100"}, {**q("Phone", "phone", id="p2"), "answer": "555-0100"}]
    questions.save(folder / tailor.JOB_DATA / questions.FILE,
                   {"system": "Fake", "url": "https://jobs.example/1", "questions": phones})
    monkeypatch.setattr(form.cfg, "load", lambda: {})
    monkeypatch.setattr(form, "job_dir", lambda config, slug: folder)
    monkeypatch.setattr(form, "resume_for", lambda config, folder: None)

    class Fake:
        NAME, READY = "Fake", "form"

        def fill(page, q, resume_file):
            return "ok" if q["id"] == "p1" else "FAIL box not found"

        def ids_on_page(page):
            return ["p1", "p2"]

    class Page:
        first = property(lambda self: self)
        locator = lambda self, selector: self
        wait_for = lambda self, timeout: None
        inner_text = lambda self, timeout: ""
    monkeypatch.setattr(form, "system_for", lambda url: Fake)
    monkeypatch.setattr(form.browser, "page_at", lambda url, match=None: contextlib.nullcontext(Page()))
    form.fill("7")
    out = capsys.readouterr().out
    assert "  [ok] Phone\n  [FAIL box not found] Phone\n" in out
    assert "required answered 1 of 2 - still to do on the page: Phone" in out


def test_prepare_line_names_the_sensitive_kind():
    (a,) = questions.draft([q("Date of birth", "date")], CONTACT)
    assert form.line(a) == "  [NEEDED] date: Date of birth (sensitive: date of birth)"
    (plain,) = questions.draft([q("Why us?", "longtext", required=False)], CONTACT)
    assert form.line(plain) == "  [optional] longtext: Why us?"


BREAKS = [{"reason": "Caring for a family member", "start": "2021-02", "end": "2023-01",
           "explain": "I cared for a family member full time and kept my skills current."},
          {"reason": "Travel", "start": "2012", "end": "2013", "explain": "I travelled for a year."}]
TODAY = date(2026, 9, 29)


def test_work_break_question_answered_from_the_users_saved_words():
    newest = q("Explain any gaps in employment", "longtext")
    (a,) = questions.draft([newest], CONTACT, breaks=BREAKS[:1])
    assert a["answer"] == BREAKS[0]["explain"]
    assert a["source"] == "resume - sensitive: work break - read it before Submit"
    assert form.line(a) == "  [ok] longtext: Explain any gaps in employment (sensitive: work break - read it before Submit)"
    # a window the question names: the 2012 break is outside the last 5 years
    last5 = q("Explain any gaps in employment in the last 5 years", "longtext")
    assert questions.break_answer(last5, BREAKS, TODAY) == BREAKS[0]["explain"]
    # no window: every break, each after its dates, newest first
    every = questions.break_answer(q("Please explain any gaps in your employment history", "longtext"), BREAKS, TODAY)
    assert every == f"Feb 2021 - Jan 2023: {BREAKS[0]['explain']}\n2012 - 2013: {BREAKS[1]['explain']}"
    assert questions.break_answer(q("Employment gaps since 2020", "text"), BREAKS, TODAY) == BREAKS[0]["explain"]
    assert questions.break_answer(q("Explain gaps in employment in the past ten years"), BREAKS, TODAY) \
        == BREAKS[0]["explain"]
    # a re-prepare refreshes the program's answer from the latest saved words; the user's own edit stays
    later = [{**BREAKS[0], "explain": "Reworded."}]
    assert questions.draft([newest], CONTACT, [a], breaks=later)[0]["answer"] == "Reworded."
    theirs = [{"id": newest["id"], "title": newest["title"], "answer": "Their words.", "source": "user"}]
    assert questions.draft([newest], CONTACT, theirs, breaks=later)[0]["answer"] == "Their words."


def test_work_break_question_stays_needed_without_saved_words_for_every_break_it_asks_about():
    gaps = q("Please explain any gaps in your employment history", "longtext")
    unexplained = [BREAKS[0], {k: v for k, v in BREAKS[1].items() if k != "explain"}]
    for breaks in (None, [], unexplained):  # part of the story would read as the whole of it
        (a,) = questions.draft([gaps], CONTACT, breaks=breaks)
        assert a["answer"] is None and a["source"] == "ask the user - sensitive: work break"
    last_year = q("Any gaps in employment in the last 1 year? Explain.", "text")
    assert questions.break_answer(last_year, BREAKS, TODAY) is None  # no break in the window: theirs to say
    assert questions.break_answer(q("Do you have gaps in your employment?", "yesno"), BREAKS, TODAY) is None


@pytest.mark.parametrize("title, kind", [("Date of birth", "date"), ("Have you ever been convicted of a crime?", "text"),
                                         ("Do you need a reasonable accommodation?", "longtext"),
                                         ("What year did you graduate?", "text")])
def test_saved_break_words_never_answer_another_sensitive_kind(title, kind):
    (a,) = questions.draft([q(title, kind)], CONTACT, breaks=BREAKS)
    assert a["answer"] is None and a["source"].startswith("ask the user - sensitive: ")


def test_blank_required_questions_are_listed():
    answers = [{**q("A"), "answer": None}, {**q("B", required=False), "answer": None},
               {**q("C", "multichoice"), "answer": []}, {**q("D", "yesno"), "answer": "No"}]
    assert [a["title"] for a in questions.missing(answers)] == ["A", "C"]


def test_unknown_kind_or_key_is_refused():
    with pytest.raises(AssertionError):
        questions.question("x", "X", "dropdown", True)
    with pytest.raises(AssertionError):
        questions.question("x", "X", "text", True, key="salary")


# --- Ashby ---

def test_ashby_link_with_or_without_application_or_tracking_tail():
    base = "https://jobs.ashbyhq.com/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a"
    for url in (base, base + "/application", base + "?utm_source=freehire.me"):
        assert ashby.application_url(url) == base + "/application"
    with pytest.raises(ValueError):
        ashby.parse_url("https://acme.myworkdayjobs.com/x")


def test_ashby_org_with_a_space_read_as_ashby_names_it():
    """Measured 2026-10-05: a link spelling the org "acme%20corp" - question read null under that
    spelling, the posting's 9 questions under "acme corp"; prepare stopped on an open posting."""
    url = "https://jobs.ashbyhq.com/acme%20corp/45bdb7e5-14a8-494f-8fcb-30e42f0be67a?utm_source=freehire.me"
    assert ashby.parse_url(url) == ("acme corp", "45bdb7e5-14a8-494f-8fcb-30e42f0be67a")
    assert ashby.application_url(url) == \
        "https://jobs.ashbyhq.com/acme%20corp/45bdb7e5-14a8-494f-8fcb-30e42f0be67a/application"


def test_ashby_form_becomes_shared_questions():
    def entry(path, title, kind, required=True, values=None, off=False):
        f = {"path": path, "title": title, "type": kind, "isDeactivated": off}
        if values:
            f["selectableValues"] = [{"label": v, "isArchived": v.startswith("old")} for v in values]
        return {"isRequired": required, "field": f}
    job = {"applicationForm": {"sections": [{"fieldEntries": [
        entry("_systemfield_name", "Name", "String"), entry("_systemfield_resume", "Resume", "File"),
        entry("abc", "LinkedIn Profile URL", "String"), entry("def", "Years?", "ValueSelect", values=["old", "10+"]),
        entry("ghi", "Authorized?", "Boolean"), entry("gone", "Gone", "String", off=True),
        entry("new", "Rating", "SomeNewType", required=False), {"isRequired": True},
    ]}]}}
    got = {x["id"]: x for x in ashby.from_form(job)}
    assert list(got) == ["_systemfield_name", "_systemfield_resume", "abc", "def", "ghi", "new"]
    assert got["_systemfield_name"]["key"] == "name" and got["_systemfield_resume"]["kind"] == "file"
    assert got["abc"]["key"] == "linkedin" and got["def"]["options"] == ["10+"] and got["ghi"]["kind"] == "yesno"
    assert got["new"]["kind"] == "text" and got["new"]["native"] == "SomeNewType"  # unknown type: typed as text


def test_ashby_retitled_name_box_takes_the_name_its_title_asks():
    def keys(title):
        form = {"applicationForm": {"sections": [{"fieldEntries": [
            {"isRequired": True, "field": {"path": "_systemfield_name", "title": title, "type": "String"}},
            {"isRequired": True, "field": {"path": "xyz", "title": "Last Name", "type": "String"}}]}]}}
        return [x["key"] for x in ashby.from_form(form)]
    assert keys("First Name") == ["first_name", "last_name"]
    assert keys("Legal First Name") == ["legal_first", "last_name"]
    assert keys("Full Name")[0] == keys("Name")[0] == "name"


def test_ashby_types_from_real_forms_url_and_education_history():
    """Url (31 of 111 open forms) + EducationHistory (2), 2026-10-05: ashby.md "Kinds on real forms"."""
    job = json.loads((Path(__file__).parent / "fixtures" / "ashby" / "survey-kinds.json").read_text(encoding="utf-8"))
    got = {q["title"]: q for q in ashby.from_form(job)}
    assert {q["native"] for q in got.values()} <= set(ashby.KIND)
    assert (got["LinkedIn Profile"]["kind"], got["LinkedIn Profile"]["key"]) == ("url", "linkedin")
    samples = next(q for t, q in got.items() if t.startswith("Please provide relevant work samples"))
    # a link box asking for work samples takes their portfolio link (2026-10-09; blank before)
    assert (samples["kind"], samples["key"], samples["required"]) == ("url", "portfolio", False)
    # one block of boxes per school, never one answer: school required, start dates left out (not on a resume)
    boxes = [(q["id"], q["kind"], q["required"]) for q in ashby.from_form(job, 2) if q["native"] == "EducationHistory"]
    path = ashby.EDUCATION_PATH
    assert boxes == [(f"{path}--{key}--{i}", kind, key == "school") for i in (0, 1)
                     for key, kind in (("school", "choice"), ("degree", "text"), ("discipline", "text"),
                                       ("school_end_month", "choice"), ("school_end_year", "number"))]
    assert "Education History" not in got and got["Education 1: School"]["entry"] == 0


def test_ashby_education_filled_per_school_from_resume_details(fixture_page, monkeypatch):
    """Education History (2 employers, 2026-10-05) drafted from Resume details: the school picked off the
    search by its exact words, degree spelled out + field as written in the free-text boxes, graduation
    month + year in the end date's selects; school 2 through the page's own "+ Add Education" (same ids
    in each block); holds() reads each back. A school the list doesn't offer -> the user picks theirs."""
    job = json.loads((Path(__file__).parent / "fixtures" / "ashby" / "survey-kinds.json").read_text(encoding="utf-8"))
    asked = [q for q in ashby.from_form(job, 2) if q["native"] == "EducationHistory"]
    schools = [{"institution": "University of California, Berkeley", "degree": "BA", "field": "Economics", "end": "2016-05"},
               {"institution": "Massachusetts Institute of Technology", "degree": "PhD", "field": "Computer Science",
                "end": "2021"}]
    drafted = questions.draft(asked, {}, schools=schools)
    monkeypatch.setattr(form, "SETTLE_MS", 500)
    page = fixture_page("ashby-education.html")
    report, extra = form.fill_page(page, ashby, drafted, None, None)
    assert report == [(q["id"], "ok") for q in drafted if q["answer"]] and len(report) == 9
    assert extra == ["_systemfield_name"]  # the Education History wrapper is never a question the file lacks
    assert all(ashby.holds(page, q) for q in drafted if q["answer"])
    assert page.locator('[id="_systemfield_education_history-degree"]').evaluate_all("es => es.map(e => e.value)") == \
        ["Bachelor of Arts", "Doctor of Philosophy"]
    assert page.locator("input[role=combobox]").evaluate_all("es => es.map(e => e.value)") == \
        ["University of California, Berkeley", "Massachusetts Institute of Technology"]
    ends = page.locator('[id="_systemfield_education_history-endDate"] select').evaluate_all(
        "es => es.map(e => e.value ? e.selectedOptions[0].text : '')")
    assert ends == ["May", "2016", "", "2021"]  # a year alone: no month chosen
    assert page.locator(".block").count() == 2
    assert [ashby.fill(page, q, None) for q in drafted if q["answer"]] == ["ok"] * 9  # again: nothing changes
    assert page.locator(".block").count() == 2
    monkeypatch.setattr(ashby, "LIST_WAIT_MS", 1000)
    school = drafted[0] | {"answer": "Springfield Community College"}
    assert ashby.fill(page, school, None) == \
        "ASK school 'Springfield Community College' not on the form's list - the user picks theirs on the page"
    assert not ashby.holds(page, school)
    month = next(q for q in drafted if q["key"] == "school_end_month") | {"answer": "Smarch"}
    assert ashby.fill(page, month, None) == "ASK no option 'Smarch' - the user picks it on the page"


# --- UKG Pro Recruiting ---

UKG_BASE = "https://recruiting2.ultipro.com/acme1001/JobBoard/0a1b2c3d-0000-4000-8000-00000000b0a4"
UKG_ID = "0a1b2c3d-0000-4000-8000-0000000000f1"
# SNAPSHOT as read off a signed-in form (tenant A, 2026-09), employer renamed, no answers in it
UKG_FORM = {
    "signin": False, "upload": True, "referral": True, "startDate": True,
    "fields": [
        {"id": "Country", "label": "Country", "required": False, "options": ["Canada", "United States"]},
        {"id": "AddressLine1", "label": "Address 1", "required": True, "options": []},
        {"id": "State", "label": "State / Province", "required": True, "options": ["Alabama", "New Jersey"]},
        {"id": "Phone", "label": "Primary Phone", "required": True, "options": []},
        {"id": "ApplicantSource", "label": "How did you hear about this opportunity?", "required": True,
         "options": ["Acme Careers", "LinkedIn", "Other"]}],
    "questions": [
        {"Id": "0a1b2c3d-0000-4000-8000-000000000001", "ResponseType": "MultipleChoice", "Choices": ["Yes", "No"],
         "Question": "Have you ever been employed within the executive or legislative branch of the U.S. Federal\nGovernment?"},
        {"Id": "0a1b2c3d-0000-4000-8000-000000000002", "ResponseType": "Text", "Choices": [],
         "Question": "What state are you currently located in?"},
        {"Id": "11111111-2222-3333-4444-555555555555", "ResponseType": "MultipleChoice",
         "Choices": ["0-2", "3-5", "6+"], "Question": "Years of experience?"},
        {"Id": "66666666-7777-8888-9999-000000000000", "ResponseType": "Numeric", "Choices": [],
         "Question": "Desired salary?"}],
    "eeo": [
        {"id": "Gender", "label": "Gender", "required": True, "options": ["Male", "Female"], "decline": True},
        {"id": "EthnicOrigin", "label": "Race", "required": False, "options": ["White", "Asian"], "decline": True},
        {"id": "USFederalContractor", "label": "Are you a protected veteran?", "required": True,
         "options": ["Yes", "No"], "decline": True}],
}


def test_ukg_link_detail_or_apply_with_or_without_tracking_tail():
    want = f"{UKG_BASE}/OpportunityApply?opportunityId={UKG_ID}"
    for url in (f"{UKG_BASE}/OpportunityDetail?opportunityId={UKG_ID}", want,
                f"{UKG_BASE}/OpportunityDetail?opportunityId={UKG_ID}&utm_source=freehire.me",
                f"{UKG_BASE}/OpportunityDetail?utm_source=freehire.me&opportunityId={UKG_ID}"):
        assert systems.for_url(url) is ukg and ukg.application_url(url) == want
    assert systems.for_url("https://recruiting.ultipro.com/acme1001/JobBoard/list") is None
    with pytest.raises(ValueError):
        ukg.parse_url("https://jobs.ashbyhq.com/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a")


def test_ukg_form_becomes_shared_questions():
    got = {x["id"]: x for x in ukg.from_snapshot(UKG_FORM)}
    assert got["Phone"]["key"] == "phone" and got["Phone"]["kind"] == "phone"
    assert got["AddressLine1"]["key"] == "street" and got["State"]["options"] == ["Alabama", "New Jersey"]
    assert got["resume"]["kind"] == "file" and got["start-date"]["kind"] == "date"
    assert got["employeereferral"]["kind"] == "yesno"
    fed = got["0a1b2c3d-0000-4000-8000-000000000001"]
    assert fed["kind"] == "yesno" and "Federal Government?" in fed["title"]  # line break in the title folded
    assert got["0a1b2c3d-0000-4000-8000-000000000002"]["kind"] == "longtext"
    assert got["11111111-2222-3333-4444-555555555555"]["kind"] == "choice"
    assert got["66666666-7777-8888-9999-000000000000"]["kind"] == "number"
    assert got["Gender"]["options"] == ["Male", "Female", ukg.DECLINE]  # decline is a checkbox beside the list
    assert got["EthnicOrigin"]["required"] is False  # Race shows only after "Not Hispanic/Latino"
    last = list(got.values())[-1]
    assert last["id"] == ukg.PROFILE and last["required"] is False and "as it is added" in last["title"]


def test_ukg_form_questions_asked_not_guessed():
    config = {"work_authorization": {"authorized_us": True, "needs_sponsorship": False}}
    drafted = questions.draft(ukg.from_snapshot(UKG_FORM), CONTACT, config=config)
    answered = {a["id"]: a["answer"] for a in drafted if a["answer"]}
    assert answered == {"Phone": "555-0100"}  # everything else - address, disclosures, sections - asked


def test_address_box_known_by_its_whole_title_in_the_applicants_own_block_only():
    key = questions.address_key
    titles = ("Country", "State / Province", "City", "Postal Code")
    assert [key(t, "choice", "Address") for t in titles] == ["country", "state", "city", "zip"]
    assert key("Address Line 1", "text", "Home address:") == "street"
    # a school's, an employer's or an earlier address, a phone's Country under the applicant's details
    for title, kind, section in (("Country", "choice", "Education"), ("City", "text", "Employer Address"),
                                 ("City", "text", "Previous Address"), ("State", "choice", "Mailing Address"),
                                 ("Country", "choice", "Personal Details"), ("Country", "choice", "Contact Information"),
                                 ("State", "choice", "Emergency Contact"), ("Country", "choice", ""),
                                 ("State of residence", "text", "Address"), ("Address Line 2", "text", "Address"),
                                 ("County", "choice", "Address"), ("Country", "yesno", "Address")):
        assert key(title, kind, section) is None, (title, section)


def test_saved_address_written_as_the_list_writes_it_country_only_for_a_us_state():
    home = {"home_address": {"city": "Riverton", "state": "Ohio", "zip": "04501"}}
    boxes = [q("State", "choice", key="state", options=["OH", "OK"]), q("Country", "choice", key="country"),
             q("Country code", "choice", key="country", options=["usa", "CAN"]), q("County")]
    assert [a["answer"] for a in questions.draft(boxes, CONTACT, config=home)] == ["OH", "United States", "usa", None]
    # a 2-letter code can be another country's state, Puerto Rico its own country on a list: the country is asked
    for state in ("Ontario", "WA", "Puerto Rico"):
        home["home_address"]["state"] = state
        assert [a["answer"] for a in questions.draft(boxes, CONTACT, config=home)] == [state, None, None, None], state
    assert questions.also_written("state", "oh") == ("Ohio",) and questions.also_written("city", "Ohio") == ()
    # no setting holds a country: the answer they gave on an earlier form still fills the box
    said = [{"key": "country", "question": "Country", "answer": "Canada", "job": "Job 1", "company": "", "on": "2026-01-01"}]
    assert questions.draft(boxes[1:2], CONTACT, config=home, saved=said)[0]["answer"] == "Canada"
    assert answers.key(boxes[0]) is None and answers.key(boxes[1]) == "country"


def test_box_the_page_fills_from_another_boxs_pick_takes_what_the_page_puts_there():
    city, county = (q(t, "choice", key=k) | {"follows": "Postal Code"} for t, k in (("City", "city"), ("County", None)))
    first = questions.draft([city, county], CONTACT)
    assert [a["answer"] for a in first] == [True, True] and first[1]["source"].startswith(questions.PAGE_FILLS)
    assert not questions.missing(first)
    # a city saved after that prepare answers the box; the county stays the page's
    home = {"home_address": {"city": "Riverton"}}
    assert [a["answer"] for a in questions.draft([city, county], CONTACT, first, home)] == ["Riverton", True]
    # where they live in their own words is theirs, whatever the page fills
    lives = q("City of residence", "choice") | {"follows": "Postal Code"}
    assert questions.blank(questions.draft([lives], CONTACT)[0]["answer"])


def test_ukg_address_from_saved_home_address_only():
    config = {"home_address": {"street": "1 Main St", "city": "Springfield", "state": "Ohio", "zip": "04501"}}
    drafted = {a["id"]: a for a in questions.draft(ukg.from_snapshot(UKG_FORM), CONTACT, config=config)}
    got = {i: drafted[i]["answer"] for i in ("AddressLine1", "City", "State", "PostalCode") if i in drafted}
    assert got == {i: v for i, v in {"AddressLine1": "1 Main St", "City": "Springfield", "State": "Ohio",
                                     "PostalCode": "04501"}.items() if i in drafted}
    assert all(drafted[i]["source"].startswith("search settings") for i in got)


class FakeBox:
    def __init__(self, visible): self.visible, self.checked = visible, False
    def is_visible(self): return self.visible
    def is_checked(self): return self.checked
    def check(self):
        assert self.visible, "ticked a hidden box"  # Playwright waits 30s, then fails
        self.checked = True
    @property
    def first(self): return self


class FakeSelfIdPage:
    def __init__(self, visible): self.box = FakeBox(visible)
    def locator(self, selector): return self.box


def test_ukg_decline_skipped_when_race_is_hidden():
    q = {"id": "EthnicOrigin", "answer": ukg.DECLINE}
    assert ukg.put_self_id(FakeSelfIdPage(visible=False), q).startswith("skipped")  # Hispanic/Latino hides Race
    assert ukg.put_self_id(FakeSelfIdPage(visible=True), q) == "ok"


def test_ukg_resume_sections_mapping():
    assert [ukg.degree_word(d) for d in ("BA", "B.S.", "AA", "MBA", "MS", "PhD", "Doctor of Medicine", "")] == \
        ["Bachelor", "Bachelor", "Associate", "Master", "Master", "Doctor", "Doctor", None]
    majors = ["Art", "Art Education", "Art History", "Computer Science"]
    assert ukg.major_option("Art Education in School and Community", majors) == "Art Education"
    assert ukg.major_option("computer science", majors) == "Computer Science"
    assert ukg.major_option("Artificial Intelligence", majors) is None  # never a partial word
    assert ukg.month_year("2023-02") == ("Feb", "2023") and ukg.month_year("2016") == ("", "2016")
    assert ukg.month_year("present") is None and ukg.month_year(None) is None
    assert [ukg.link_title(u) for u in ("linkedin.com/in/ada", "https://github.com/ada", "ada.dev")] == \
        ["LinkedIn", "GitHub", "Website"]


def test_ukg_work_description_uses_tailored_lines_first():
    role = {"id": "acme", "bullets": [{"claim": "Master line."}]}
    tailored = {"entries": [{"id": "acme", "bullets": [{"text": "Tailored line one."}, {"text": "Two."}]}]}
    assert ukg.description(role, tailored) == "- Tailored line one.\n- Two."
    assert ukg.description(role, {}) == "- Master line."
    assert len(ukg.description({"id": "x", "bullets": [{"claim": "x" * 3000}]}, {})) == 2000

def test_open_chrome_found_by_its_command_line_when_the_port_file_is_gone(tmp_path, monkeypatch):
    from apply import browser
    monkeypatch.setattr(browser, "PROFILE", tmp_path)
    monkeypatch.setattr(browser, "PORT_FILE", tmp_path / "job-finder-port")
    line = f"  4331 /Applications/Google Chrome --remote-debugging-port=55211 --user-data-dir={tmp_path} --no-first-run\n"
    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: browser.subprocess.CompletedProcess(a, 0, line, ""))
    monkeypatch.setattr(browser, "answers", lambda port: port == 55211)
    assert browser.live_port() == 55211
    assert (tmp_path / "job-finder-port").read_text(encoding="utf-8") == "55211"


def test_port_file_naming_a_closed_chrome_falls_back_to_the_open_one(tmp_path, monkeypatch):
    # two chats started Chrome at once: the second handed its link over, its port never answers
    from apply import browser
    monkeypatch.setattr(browser, "PROFILE", tmp_path)
    monkeypatch.setattr(browser, "PORT_FILE", tmp_path / "job-finder-port")
    (tmp_path / "job-finder-port").write_text("40001", encoding="utf-8")
    line = f"  4331 /Applications/Google Chrome --remote-debugging-port=55211 --user-data-dir={tmp_path}\n"
    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: browser.subprocess.CompletedProcess(a, 0, line, ""))
    monkeypatch.setattr(browser, "answers", lambda port: port == 55211)
    assert browser.live_port() == 55211
    assert (tmp_path / "job-finder-port").read_text(encoding="utf-8") == "55211"


def test_chrome_refusing_the_attach_is_closed_so_a_fresh_one_starts(tmp_path, monkeypatch):
    # 2026-10-29: a Job Finder Chrome open ~6 h answered its port but refused Playwright's attach -
    # every fill failed until the user closed it by hand
    from apply import browser
    monkeypatch.setattr(browser.sys, "platform", "darwin")  # the ps + SIGTERM path; Windows lists + closes via subprocess
    monkeypatch.setattr(browser, "PROFILE", tmp_path)
    monkeypatch.setattr(browser, "PORT_FILE", tmp_path / "job-finder-port")
    (tmp_path / "job-finder-port").write_text("55211", encoding="utf-8")
    alive = [True]
    line = f"  4331 /Applications/Google Chrome --remote-debugging-port=55211 --user-data-dir={tmp_path}\n"
    monkeypatch.setattr(browser.subprocess, "run",
                        lambda *a, **k: browser.subprocess.CompletedProcess(a, 0, line if alive[0] else "", ""))
    killed = []

    def kill(pid, sig):
        killed.append((pid, sig))
        alive[0] = False
    monkeypatch.setattr(browser.os, "kill", kill)
    assert browser.running() == (4331, 55211)
    browser.restart()
    assert killed == [(4331, browser.signal.SIGTERM)]
    assert not (tmp_path / "job-finder-port").exists()
    assert browser.refuses_attach(Exception("Protocol error (Browser.setDownloadBehavior): Browser context management is not supported."))
    assert not browser.refuses_attach(Exception("Target page, context or browser has been closed"))


def test_another_profiles_chrome_is_never_closed(tmp_path, monkeypatch):
    from apply import browser
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "apply-browser")
    line = "  77 /Applications/Google Chrome --remote-debugging-port=9222 --user-data-dir=/Users/x/Chrome\n"
    monkeypatch.setattr(browser.subprocess, "run", lambda *a, **k: browser.subprocess.CompletedProcess(a, 0, line, ""))
    monkeypatch.setattr(browser.os, "kill", lambda *a: pytest.fail("closed another Chrome"))
    browser.restart()


BRAVE_EXE = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def installed(monkeypatch, present: set[str]) -> None:
    monkeypatch.setattr(browser.shutil, "which", lambda name: None)
    monkeypatch.setattr(browser.Path, "exists", lambda self: str(self) in present)


def test_brave_is_opened_before_edge_and_chrome_before_both(monkeypatch):
    # owner 2026-12-14, a Windows computer with Brave and no Chrome: every application opened in Edge
    installed(monkeypatch, {BRAVE_EXE, EDGE_EXE})
    assert browser.chrome() == BRAVE_EXE
    installed(monkeypatch, {EDGE_EXE})
    assert browser.chrome() == EDGE_EXE
    installed(monkeypatch, {BRAVE_EXE, EDGE_EXE, CHROME_EXE})
    assert browser.chrome() == CHROME_EXE


def test_the_browser_named_at_setup_is_opened_first(monkeypatch, capsys):
    installed(monkeypatch, {BRAVE_EXE, EDGE_EXE, CHROME_EXE})
    for want, exe in (("brave", BRAVE_EXE), ("edge", EDGE_EXE), ("chrome", CHROME_EXE)):
        monkeypatch.setattr(browser.cfg, "load_or_defaults", lambda want=want: {"application_browser": want})
        assert browser.chrome() == exe
    # named, then uninstalled: an application still opens, in the first one there is
    installed(monkeypatch, {EDGE_EXE})
    monkeypatch.setattr(browser.cfg, "load_or_defaults", lambda: {"application_browser": "brave"})
    assert browser.chrome() == EDGE_EXE and browser.installed() == ["edge"]


def test_settings_check_asks_for_the_browser_once_and_only_with_a_choice(tmp_path, monkeypatch, capsys):
    import jobs
    config = {"application_browser": None}
    monkeypatch.setattr(browser.cfg, "load", lambda: config)
    monkeypatch.setattr(browser, "installed", lambda: ["brave", "edge"])
    jobs.check_settings()
    assert "ask once: which browser" in (said := capsys.readouterr().out) and "brave, edge" in said
    config["application_browser"] = "brave"
    jobs.check_settings()
    assert "browser" not in capsys.readouterr().out
    config["application_browser"] = None
    monkeypatch.setattr(browser, "installed", lambda: ["edge"])
    jobs.check_settings()
    assert "browser" not in capsys.readouterr().out


def test_a_browser_that_cannot_be_filled_is_refused_by_name(monkeypatch):
    import copy
    base = browser.cfg.defaults()
    assert "application_browser" in base and set(browser.BROWSERS) == {"chrome", "brave", "edge"}
    bad = {**copy.deepcopy(base), "passes": [], "application_browser": "firefox"}
    monkeypatch.setattr(browser.cfg, "merge", lambda *a: bad)
    monkeypatch.setattr(browser.cfg, "read_yaml", lambda p: {})
    with pytest.raises(ValueError, match="application_browser: 'firefox'"):
        browser.cfg.load(browser.cfg.APP / "defaults.yml")


def test_a_running_brave_on_the_profile_is_found_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(browser.sys, "platform", "win32")
    monkeypatch.setattr(browser, "PROFILE", tmp_path)
    asked = []

    def run(command, **kwargs):
        asked.extend([" ".join(command), kwargs.get("encoding")])
        listed = f"812 brave.exe --remote-debugging-port=55211 --user-data-dir={tmp_path}\n"
        return browser.subprocess.CompletedProcess(command, 0, listed, "")
    monkeypatch.setattr(browser.subprocess, "run", run)
    assert browser.running() == (812, 55211)
    assert "Name='brave.exe'" in asked[0]
    # a folder name past ASCII in the profile path must read back as it is
    assert asked[1] == "utf-8"


def test_a_profile_another_browser_made_is_kept_beside_and_comes_back_with_it(tmp_path, monkeypatch):
    # one browser on another's files can refuse to start, and it cannot read the other's sign-ins
    profile = tmp_path / "apply-browser"
    monkeypatch.setattr(browser, "PROFILE", profile)
    (profile / "Default").mkdir(parents=True)
    (profile / "Default" / "Cookies").write_text("edge sign-ins", encoding="utf-8")
    # a profile from before the marker: Chromium's own record of the browser that last used it
    (profile / "Last Browser").write_bytes(EDGE_EXE.encode("utf-16-le"))
    assert browser.made_by() == "msedge"

    browser.own_profile(BRAVE_EXE)
    assert (tmp_path / "apply-browser.msedge" / "Default" / "Cookies").read_text(encoding="utf-8") == "edge sign-ins"
    assert browser.made_by() == "brave" and not (profile / "Default").exists()

    (profile / "brave sign-ins").write_text("x", encoding="utf-8")
    browser.own_profile(BRAVE_EXE)  # same browser: nothing moves
    assert (profile / "brave sign-ins").exists() and not (tmp_path / "apply-browser.brave").exists()

    browser.own_profile(EDGE_EXE)
    assert (tmp_path / "apply-browser.brave" / "brave sign-ins").exists()
    assert (profile / "Default" / "Cookies").read_text(encoding="utf-8") == "edge sign-ins" and not (tmp_path / "apply-browser.msedge").exists()


def test_a_profile_with_no_record_is_chromes_and_never_handed_to_another_browser(tmp_path, monkeypatch):
    # a Mac's Chrome profile holds no "Last Browser": picking Brave stamped Chrome's sign-ins as Brave's
    profile = tmp_path / "apply-browser"
    monkeypatch.setattr(browser, "PROFILE", profile)
    monkeypatch.setattr(browser, "program", lambda name: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    (profile / "Default").mkdir(parents=True)
    (profile / "Default" / "Cookies").write_text("chrome sign-ins", encoding="utf-8")
    browser.own_profile("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
    assert (tmp_path / "apply-browser.google chrome" / "Default" / "Cookies").exists()
    assert browser.made_by() == "brave browser" and not (profile / "Default").exists()


def test_a_switch_that_fails_half_way_puts_the_first_profile_back(tmp_path, monkeypatch):
    # a file held in the kept profile failed the 2nd move: no profile left, its sign-ins never found again
    profile, kept = tmp_path / "apply-browser", tmp_path / "apply-browser.brave"
    monkeypatch.setattr(browser, "PROFILE", profile)
    for folder, name in ((profile, "msedge"), (kept, "brave")):
        folder.mkdir()
        (folder / browser.MADE_BY_NAME).write_text(name, encoding="utf-8")
    move = Path.rename
    held = [True]

    def rename(self, target):
        if held[0] and self == kept:
            raise PermissionError("in use")
        return move(self, target)
    monkeypatch.setattr(browser.Path, "rename", rename)
    with pytest.raises(SystemExit, match="open in Brave, but files of the Edge window"):
        browser.own_profile(BRAVE_EXE)
    assert browser.made_by() == "msedge" and kept.exists()
    held[0] = False
    browser.own_profile(BRAVE_EXE)
    assert browser.made_by() == "brave" and (tmp_path / "apply-browser.msedge").exists() and not kept.exists()


def test_a_window_open_in_another_browser_is_reused_and_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(browser, "PROFILE", tmp_path)
    (tmp_path / browser.MADE_BY_NAME).write_text("msedge", encoding="utf-8")
    monkeypatch.setattr(browser, "live_port", lambda: 55211)
    monkeypatch.setattr(browser, "new_tab", lambda port, url: "t1")
    monkeypatch.setattr(browser, "chosen", lambda: "brave")
    monkeypatch.setattr(browser, "program", lambda name: BRAVE_EXE)
    assert browser._open_tab("https://jobs.example.com/1") == (55211, "t1")
    assert "still open in Edge" in (said := capsys.readouterr().out) and "opens in Brave" in said


def test_a_new_profile_is_marked_with_its_browser(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "apply-browser")
    assert browser.made_by() is None
    browser.own_profile(CHROME_EXE)
    assert browser.made_by() == "chrome" and list(tmp_path.iterdir()) == [tmp_path / "apply-browser"]


# the watcher (browser.watch) runs on a Mac only: it locks w/ fcntl, which Windows lacks
MAC_WATCHER = pytest.mark.skipif(sys.platform == "win32", reason="Mac-only Chrome watcher (fcntl)")
TEST_WATCH_POLL_S = 0.5
TEST_WATCH_IDLE_POLLS = 2
WATCHER_QUIT_S = 15
TAB_COUNT_S = 10


def watch_files(monkeypatch, tmp_path):
    monkeypatch.setattr(browser, "PROFILE", tmp_path / "apply-browser")
    monkeypatch.setattr(browser, "PORT_FILE", tmp_path / "apply-browser" / "job-finder-port")
    monkeypatch.setattr(browser, "WATCH_FILE", tmp_path / "apply-browser" / "job-finder-watch")
    monkeypatch.setattr(browser.time, "sleep", lambda s: None)


@MAC_WATCHER
def test_chrome_with_no_window_left_is_quit_found_by_profile_not_process_id(tmp_path, monkeypatch):
    # 2026-11-20: Job Finder's Chrome sat windowless ~10 days (Chrome's own update relaunched it
    # 2026-11-10, a new process id) - the Mac's Chrome button went to it and no window came up
    watch_files(monkeypatch, tmp_path)
    pids = [100, 100, 100, 200, 200, 200, 200, 200, 200]  # relaunched mid-watch
    seen = [0, 1, 0, 0, None, 0, 0, 0, 0]  # a window back, then a port gap: count starts over
    monkeypatch.setattr(browser, "running", lambda: (pids.pop(0), 55211) if pids else None)
    monkeypatch.setattr(browser, "windows", lambda port: seen.pop(0))
    closed = []
    monkeypatch.setattr(browser, "restart", lambda: closed.append(True))
    browser.watch(idle_polls=3)
    # closed once, only after 3 windowless polls in a row + the final look (every poll used up)
    assert closed == [True] and not seen and not pids


@MAC_WATCHER
def test_watch_ends_when_the_user_quits_chrome_and_never_closes_one_with_a_window(tmp_path, monkeypatch):
    watch_files(monkeypatch, tmp_path)
    found = [(4331, 55211)] * 5
    monkeypatch.setattr(browser, "running", lambda: found.pop() if found else None)
    monkeypatch.setattr(browser, "windows", lambda port: 2)
    monkeypatch.setattr(browser, "restart", lambda: pytest.fail("closed a Chrome with windows"))
    browser.watch(idle_polls=1)
    assert not found


def _watch_with_lock_error(monkeypatch, tmp_path, error):
    """The watcher on a fake fcntl, so it runs on every platform; `error` is what the open lock raises first."""
    import contextlib
    import types
    watch_files(monkeypatch, tmp_path)
    monkeypatch.setitem(sys.modules, "fcntl", types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, LOCK_UN=8, flock=lambda fd, mode: None))
    monkeypatch.setattr(browser, "running", lambda: (100, 55211))
    monkeypatch.setattr(browser, "windows", lambda port: 0)
    closed, tries = [], []

    @contextlib.contextmanager
    def held(path, busy, wait_s=60):
        tries.append(path)
        if len(tries) == 1:
            raise error
        yield

    monkeypatch.setattr(browser.locks, "held", held)
    monkeypatch.setattr(browser, "restart", lambda: closed.append(True))
    return closed, tries


def test_watch_looks_again_when_a_tab_kept_the_open_lock_busy(tmp_path, monkeypatch):
    closed, tries = _watch_with_lock_error(monkeypatch, tmp_path, browser.locks.Busy("tab opening"))
    browser.watch(idle_polls=1)
    assert closed == [True] and len(tries) == 2


def test_watch_ends_with_the_disk_s_own_message_when_the_lock_cannot_be_made(tmp_path, monkeypatch):
    closed, tries = _watch_with_lock_error(monkeypatch, tmp_path, SystemExit("The disk of the folder does not let one program hold a file"))
    with pytest.raises(SystemExit, match="does not let one program hold a file"):
        browser.watch(idle_polls=1)
    assert not closed and len(tries) == 1


@MAC_WATCHER
def test_one_watcher_at_a_time(tmp_path, monkeypatch):
    import fcntl
    import os
    watch_files(monkeypatch, tmp_path)
    assert not browser.watching()
    browser.WATCH_FILE.parent.mkdir(parents=True)
    fd = os.open(browser.WATCH_FILE, os.O_CREAT | os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert browser.watching()
        monkeypatch.setattr(browser, "running", lambda: pytest.fail("a second watcher ran"))
        browser.watch()
    finally:
        os.close(fd)
    assert not browser.watching()


def test_watcher_starts_on_mac_only_and_once(tmp_path, monkeypatch):
    from conftest import REAL_START_WATCH
    watch_files(monkeypatch, tmp_path)
    monkeypatch.setattr(browser.cfg, "DATA", tmp_path)
    started = []
    monkeypatch.setattr(browser.subprocess, "Popen", lambda args, **kw: started.append((args, kw)))
    for platform, watching, starts in (("win32", False, 0), ("darwin", True, 0), ("darwin", False, 1)):
        monkeypatch.setattr(browser.sys, "platform", platform)
        monkeypatch.setattr(browser, "watching", lambda: watching)
        started.clear()
        REAL_START_WATCH()
        assert len(started) == starts
    args, kw = started[0]
    assert args[-2:] == ["apply-form", "chrome-watch"] and kw["start_new_session"]


@MAC_WATCHER
@pytest.mark.loopback
def test_real_chrome_left_with_no_tab_is_quit(tmp_path, monkeypatch):
    profile = tmp_path / "apply-browser"
    profile.mkdir()
    monkeypatch.setattr(browser, "PROFILE", profile)
    monkeypatch.setattr(browser, "PORT_FILE", profile / "job-finder-port")
    monkeypatch.setattr(browser, "WATCH_FILE", profile / "job-finder-watch")
    # a fixed port: the watcher reads it off Chrome's command line (browser.running); 0 there never answers
    with headless_chrome(profile, browser.free_port()) as (proc, port):
        wait_for_tabs(port, 1)
        for t in browser.httpx.get(f"http://127.0.0.1:{port}/json/list", timeout=DEVTOOLS_ANSWER_S).json():
            if t["type"] == "page":
                browser.httpx.get(f"http://127.0.0.1:{port}/json/close/{t['id']}", timeout=DEVTOOLS_ANSWER_S)
        wait_for_tabs(port, 0)
        real_restart, closed = browser.restart, []
        monkeypatch.setattr(browser, "restart", lambda: (closed.append(True), real_restart()))
        browser.watch(poll_s=TEST_WATCH_POLL_S, idle_polls=TEST_WATCH_IDLE_POLLS)
        assert closed, "Chrome quit by itself: nothing measured"
        try:
            proc.wait(WATCHER_QUIT_S)
        except subprocess.TimeoutExpired:
            pytest.fail(f"the watcher's restart did not quit Chrome in {WATCHER_QUIT_S} s")


def wait_for_tabs(port: int, count: int):
    deadline = time.monotonic() + TAB_COUNT_S
    while (seen := browser.windows(port)) != count:
        assert time.monotonic() < deadline, f"Chrome shows {seen} tabs after {TAB_COUNT_S} s, not {count}"
        time.sleep(CHROME_POLL_S)


def test_fill_uploads_the_pdf_from_where_its_folder_is_now(tmp_path, monkeypatch):
    # job folders move with their status (sent, heard back ...): a path saved at prepare went
    # stale - Ashby's upload failed, UKG typed the untailored resume's lines with no error
    import contextlib

    from apply import form
    from resume import render, tailor
    folder = tmp_path / "My Jobs" / "2 Applied" / "7 - Acme - Analyst"
    (folder / tailor.JOB_DATA).mkdir(parents=True)
    pdf = folder / render.file_name({"contact": CONTACT})
    pdf.write_bytes(b"%PDF-1.7")
    questions.save(folder / tailor.JOB_DATA / questions.FILE, {
        "system": "Fake", "url": "https://jobs.example/1",
        "resume_file": str(tmp_path / "My Jobs" / "Acme - Analyst" / pdf.name),  # where it was
        "questions": [{**q("Resume", "file", "resume"), "answer": True}]})
    monkeypatch.setattr(form.cfg, "load", lambda: {"resume": {"master": "Resume details.yml"}})
    monkeypatch.setattr(form.schema, "load", lambda path: {"contact": CONTACT})
    monkeypatch.setattr(form, "job_dir", lambda config, slug: folder)
    uploaded = []

    class Fake:
        NAME, READY = "Fake", "form"

        def fill(page, q, resume_file):
            uploaded.append(resume_file)
            return "ok"

        def ids_on_page(page):
            return []

    class Page:
        first = property(lambda self: self)

        def locator(self, selector):
            return self

        def wait_for(self, timeout):
            pass
    monkeypatch.setattr(form, "system_for", lambda url: Fake)
    monkeypatch.setattr(form.browser, "page_at", lambda url, match=None: contextlib.nullcontext(Page()))
    form.fill("7")
    assert uploaded == [str(pdf)]
    pdf.unlink()
    form.fill("7")
    assert uploaded[-1] is None  # no PDF there => nothing uploaded, never a stale one


class FakeUkgBox:
    """Any UKG locator: records what is typed or picked, by the data-automation name."""
    def __init__(self, log, name=""):
        self.log, self.name = log, name

    def locator(self, selector):
        return FakeUkgBox(self.log, selector.split("=")[-1].split("]")[0])

    first = property(lambda self: self)
    inner_text = lambda self: ""
    evaluate = lambda self, script: []
    select_option = lambda self, label: self.log.append((self.name, label))


def education_filled(monkeypatch, school: dict) -> list:
    log = []
    monkeypatch.setattr(ukg, "panel", lambda page, name: FakeUkgBox(log))
    monkeypatch.setattr(ukg, "open_entry", lambda p, probe: None)
    monkeypatch.setattr(ukg, "pick_typeahead", lambda page, box, typed, starts: typed)
    monkeypatch.setattr(ukg, "save_entry", lambda page, p: "ok")
    monkeypatch.setattr(ukg, "put_text", lambda box, value: log.append((box.name, value)) or "ok")
    assert ukg.add_education(None, [school]) == ["Acme State University: ok"]
    return log


def test_ukg_education_leaves_a_hidden_graduation_year_blank(monkeypatch):
    school = {"institution": "Acme State University", "degree": "BA", "end": "1998-05"}
    assert ("to-year-textbox", "1998") in education_filled(monkeypatch, dict(school))
    filled = education_filled(monkeypatch, dict(school, hide_year=True))
    assert not [f for f in filled if f[0].startswith("to-")]  # neither month nor year


# --- old jobs left off the tailored page: same on the form unless the user or the form says all ---

def jobs(form_jobs=None) -> dict:
    roles = [{"id": i, "title": "Clerk", "company": i.title(), "start": "2000-01", "end": "2001-01", "bullets": []}
             for i in ("acme", "globex", "initech", "hooli")]
    return {"contact": {"name": "Jane Doe"} | ({"form_jobs": form_jobs} if form_jobs else {}), "roles": roles}


PAGE = {"entries": [{"id": "acme"}, {"id": "globex"}, {"id": "project-x"}]}  # oldest two left off


def ids(roles):
    return [r["id"] for r in roles]


def test_form_jobs_same_as_page_all_or_asked_never_guessed():
    roles, note = questions.form_roles(jobs(), PAGE)
    assert roles == [] and note.startswith("ASK") and "same 2 jobs as your resume, or all 4 jobs" in note
    assert "15+ years ago" in note and "contact.form_jobs" in note
    assert (ids(questions.form_roles(jobs("page"), PAGE)[0]), questions.form_roles(jobs("page"), PAGE)[1]) == (
        ["acme", "globex"], None)
    assert questions.form_roles(jobs("all"), PAGE) == (jobs()["roles"], None)
    # nothing left off the page, or no tailored page: every job, nothing to ask
    assert questions.form_roles(jobs(), {"entries": [{"id": i} for i in ids(jobs()["roles"])]}) == (jobs()["roles"], None)
    assert questions.form_roles(jobs(), None) == (jobs()["roles"], None)


def test_form_asking_for_complete_history_gets_every_job_whatever_they_chose():
    for choice in (None, "page"):
        roles, note = questions.form_roles(jobs(choice), PAGE, complete=True)
        assert ids(roles) == ["acme", "globex", "initech", "hooli"] and "complete work history" in note
        assert not note.startswith("ASK")


@pytest.mark.parametrize("text, complete", [
    ("Please list your complete employment history.", True),
    ("Enter your full work history, starting with the most recent.", True),
    ("Give a complete history of your employment", True),
    ("List all previous employers for the last 10 years", True),
    ("Include every employer since high school", True),
    ("Work Experience\nAdd your most recent jobs", False),
    ("Acme is an equal opportunity employer. All employment decisions are made without regard to race.", False),
    ("View all jobs | Search all positions", False),
])
def test_complete_history_read_off_the_form(text, complete):
    assert questions.asks_complete_history(text) is complete


class FakePage:
    def __init__(self, text=""):
        self.text = text

    def locator(self, selector):
        return type("Body", (), {"inner_text": lambda _: self.text})()


def ukg_profile(monkeypatch, master, tailored, text="") -> tuple[str, list]:
    added = []
    monkeypatch.setattr(ukg, "resume_facts", lambda resume_file: (master, tailored))
    monkeypatch.setattr(ukg, "add_work", lambda page, roles, t: added.extend(ids(roles)) or [f"{r['id']}: ok" for r in roles])
    monkeypatch.setattr(ukg, "add_education", lambda page, schools: [])
    monkeypatch.setattr(ukg, "add_skills", lambda page, items: ["skills: ok"])
    monkeypatch.setattr(ukg, "add_links", lambda page, links: ["links: ok"])
    return ukg.put_profile(FakePage(text), "resume.pdf"), added


def test_ukg_work_history_takes_the_same_jobs_as_the_page(monkeypatch):
    result, added = ukg_profile(monkeypatch, jobs(), PAGE)
    assert added == [] and result.startswith("ASK") and "same 2 jobs" in result
    assert ukg_profile(monkeypatch, jobs("page"), PAGE)[1] == ["acme", "globex"]
    result, added = ukg_profile(monkeypatch, jobs("page"), PAGE, "Work Experience - list your complete work history")
    assert added == ["acme", "globex", "initech", "hooli"] and result.startswith("ok") and "complete work history" in result


def test_resume_found_after_the_page_name_changed(tmp_path, monkeypatch):
    """Tailored as Jane_Doe_Resume.pdf, page name since changed to initials: the folder's one
    resume PDF is the one; two of them -> none, never a guess."""
    from apply import form
    monkeypatch.setattr(form.cfg, "resume_path", lambda config, key: tmp_path / "details.yml")
    monkeypatch.setattr(form.schema, "load", lambda path: {"contact": {"name": "J. Doe"}})
    folder = tmp_path / "Job 3 - Acme - Clerk"
    folder.mkdir()
    (folder / "Jane_Doe_Resume.pdf").write_bytes(b"%PDF-1.7")
    assert form.resume_for({}, folder) == str(folder / "Jane_Doe_Resume.pdf")
    (folder / "Other_Resume.pdf").write_bytes(b"%PDF-1.7")
    assert form.resume_for({}, folder) is None
    (folder / "J_Doe_Resume.pdf").write_bytes(b"%PDF-1.7")
    assert form.resume_for({}, folder) == str(folder / "J_Doe_Resume.pdf")


def test_resume_goes_in_the_resume_box_only():
    """A cover letter upload box marked yes still never gets the resume."""
    from apply.systems import ashby

    class Box:
        first = property(lambda self: self)
        count = lambda self: 1
        scroll_into_view_if_needed = lambda self: None

    class Page:
        locator = lambda self, selector: Box()
        on = remove_listener = lambda self, event, f: None
        wait_for_timeout = lambda self, ms: None
    letter = {"id": "f1", "title": "Cover Letter", "kind": "file", "answer": True,
              "key": questions.key_from_title("Cover Letter", "file")}
    assert letter["key"] == "cover_letter"
    assert [questions.key_from_title(t, "file") for t in ("Resume/CV", "Upload your CV", "Portfolio")] == \
        ["resume", "resume", None]
    assert ashby.fill(Page(), letter, None).startswith("ASK cover letter box - no letter made")
    other = {**letter, "title": "Portfolio", "key": None}
    assert ashby.fill(Page(), other, "/tmp/Jane_Doe_Resume.pdf").startswith("ASK not the resume box")


# --- a file that leaves when chosen ---

def test_file_on_choice_systems_say_so_in_prepare_and_the_privacy_table():
    """Greenhouse's resume POSTs to its storage on choosing it (3 of 3 employers, 2026-10-05): prepare
    tells the AI to say so in the upload yes, and AGENTS.md's row says "as soon as" - only for
    systems measured so, never "once you click Submit" for a file that leaves sooner."""
    import re

    import cfg
    asked = [q("Resume/CV", "file", "resume"), q("First Name")]
    assert "as soon as it is chosen" in form.upload_note(greenhouse, asked)
    assert form.upload_note(greenhouse, asked[1:]) == "" and form.upload_note(ukg, asked) == ""
    assert "Ashby: a file goes to the employer's site as soon as it is chosen" in form.upload_note(ashby, asked)
    table = (cfg.ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
    for system in systems.SYSTEMS:
        rows = [r for r in table if f"that employer's {system.NAME} site" in r]
        early = any(re.search(r"\b(?:choose|chosen|pick)", r.split("|")[3]) for r in rows)
        assert early == getattr(system, "FILE_ON_CHOICE", False), system.NAME


# --- Greenhouse ---

def test_greenhouse_link_plain_eu_embed_or_tracking_tail():
    base = "https://job-boards.greenhouse.io/acme/jobs/1234567"
    for url in (base, base + "?utm_source=freehire.me", "https://boards.greenhouse.io/acme/jobs/1234567",
                "https://boards.greenhouse.io/embed/job_app?for=acme&token=1234567",
                "https://job-boards.greenhouse.io/embed/job_app?token=1234567&for=acme"):
        assert greenhouse.matches(url) and greenhouse.application_url(url) == base
    assert greenhouse.application_url("https://job-boards.eu.greenhouse.io/acme/jobs/7") == "https://job-boards.eu.greenhouse.io/acme/jobs/7"


# employer's own careers page w/ the form embedded (?gh_jid=) - "not supported" for 1 in 5 Greenhouse links (2026-10)
def test_greenhouse_employer_site_link_finds_its_board(monkeypatch):
    class Reply:
        def __init__(self, to): self.is_redirect, self.headers = bool(to), {"location": to}
    asked = []
    def get(url, **kw):
        asked.append(url)
        return Reply("https://job-boards.greenhouse.io/embed/job_app?for=acme&token=7654321" if "7654321" in url else "")
    monkeypatch.setattr(greenhouse.httpx, "get", get)
    greenhouse.board_for.cache_clear()
    for url in ("https://www.example.com/careers?gh_jid=7654321",
                "https://careers.example.com/jobs/7654321?gh_jid=7654321&utm_source=freehire.me",
                "https://example.com/careers/?utm_source=x&gh_jid=7654321"):
        assert systems.for_url(url) is greenhouse
        assert greenhouse.application_url(url) == "https://job-boards.greenhouse.io/acme/jobs/7654321"
    assert asked == ["https://boards.greenhouse.io/embed/job_app?token=7654321"]  # listing id only, once
    assert not greenhouse.matches("https://www.example.com/careers?jid=7654321")
    with pytest.raises(ValueError, match="may have closed"):
        greenhouse.parse_url("https://www.example.com/careers?gh_jid=1")


# job board answer, anonymised from a live posting (2026-10-02)
GH_JOB = {
    "questions": [
        {"label": "First Name", "required": True, "fields": [{"name": "first_name", "type": "input_text", "values": []}]},
        {"label": "Email", "required": True, "fields": [{"name": "email", "type": "input_text", "values": []}]},
        {"label": "Phone", "required": True, "fields": [{"name": "phone", "type": "input_text", "values": []}]},
        {"label": "Resume/CV", "required": True, "fields": [{"name": "resume", "type": "input_file", "values": []},
                                                              {"name": "resume_text", "type": "textarea", "values": []}]},
        {"label": "LinkedIn Profile", "required": True, "fields": [{"name": "question_1", "type": "input_text", "values": []}]},
        {"label": "Are you legally authorized to work in the United States for Acme?", "required": True,
         "fields": [{"name": "question_2", "type": "multi_value_single_select", "values": [{"label": "Yes", "value": 1}, {"label": "No", "value": 0}]}]},
        {"label": "Do you now, or will you in the future, require sponsorship?", "required": True,
         "fields": [{"name": "question_3", "type": "multi_value_single_select",
                     "values": [{"label": "No, I do not require sponsorship.", "value": 1}, {"label": "Yes, I require sponsorship.", "value": 2}]}]}],
    "location_questions": [{"label": "Latitude", "required": True, "fields": [{"name": "latitude", "type": "input_hidden", "values": []}]},
                           {"label": "Location", "required": True, "fields": [{"name": "location", "type": "input_text", "values": []}]}],
    "demographic_questions": {"questions": [
        {"id": 401, "label": "How would you describe your gender identity? (mark all that apply)", "required": False,
         "type": "multi_value_multi_select", "answer_options": [{"id": 1, "label": "Man", "free_form": False},
                                                                {"id": 2, "label": "I prefer to self-describe", "free_form": True}]}]},
    "compliance": [{"type": "eeoc", "questions": [
        {"label": "VeteranStatus", "required": False, "fields": [{"name": "veteran_status", "type": "multi_value_single_select",
                                                                   "values": [{"label": "I am not a protected veteran", "value": "1"}]}]},
        {"label": "Race", "required": False, "fields": [{"name": "race", "type": "multi_value_single_select",
                                                          "values": [{"label": "Hispanic or Latino", "value": "4"}]}]}]}]}


def test_greenhouse_board_that_redirects_to_employer_site_opens_embedded_form():
    class Page:
        def __init__(self, url): self.url, self.went = url, None
        def goto(self, url): self.went = url
        def wait_for_load_state(self, state=None): pass
    link = "https://job-boards.greenhouse.io/acme/jobs/1234567"
    away = Page("https://careers.example.com/jobs?gh_jid=1234567")
    greenhouse.recover(away, link)
    assert away.went == ("https://job-boards.greenhouse.io/embed/job_app?for=acme&token=1234567"
                         "&b=https%3A%2F%2Fcareers.example.com")
    home = Page(link)
    greenhouse.recover(home, link)
    assert home.went is None


def test_greenhouse_form_becomes_shared_questions():
    got = {x["id"]: x for x in greenhouse.from_board(GH_JOB)}
    assert (got["first_name"]["key"], got["email"]["kind"], got["phone"]["kind"]) == ("first_name", "email", "phone")
    assert (got["resume"]["kind"], got["resume"]["key"]) == ("file", "resume") and "resume_text" not in got
    assert got["question_1"]["key"] == "linkedin"
    assert got["question_2"]["kind"] == "yesno"  # a Yes / No list
    assert got["question_3"]["kind"] == "choice" and got["question_3"]["options"][0].startswith("No, I do not")
    # boxes the page shows that the board lists elsewhere or not at all
    assert got[greenhouse.COUNTRY]["required"] and got[greenhouse.LOCATION]["kind"] == "location"
    assert "latitude" not in got
    assert got["401"]["kind"] == "multichoice" and got["401"]["options"] == ["Man"]  # self-describe is a free box
    assert got["veteran_status"]["title"] == "Veteran Status" and not got["veteran_status"]["required"]
    ids = list(got)
    assert ids.index("hispanic_ethnicity") == ids.index("race") - 1  # Hispanic/Latino first: it decides if Race shows


def test_greenhouse_single_line_box_takes_255_and_a_longer_answer_is_refused():
    # a 512-character answer showed its first 255 on the page, cut mid-sentence (2026-10-11)
    got = {x["id"]: x for x in greenhouse.from_board(GH_JOB)}
    linkedin = got["question_1"]
    assert linkedin["max_chars"] == 255 and "max_chars" not in got["question_2"] and "max_chars" not in got["email"]
    assert "(at most 255 characters)" in form.line({**linkedin, "answer": None, "source": questions.ASK})
    fits = {**linkedin, "answer": "x" * 255, "source": questions.USER_SAID}
    assert questions.too_long([fits]) == []
    form.refuse([fits])
    with pytest.raises(SystemExit, match=r"LinkedIn Profile \(256 of 255\)"):
        form.refuse([{**fits, "answer": "x" * 256}])


def test_greenhouse_board_without_a_survey():
    # "demographic_questions": null on a live posting (2026-10-03) crashed the read
    got = greenhouse.from_board(GH_JOB | {"demographic_questions": None, "compliance": None})
    assert "first_name" in {x["id"] for x in got} and "401" not in {x["id"] for x in got}


# the Education section as Greenhouse gives it (anonymised from live answers, 2026-10-05): the job board says only
# whether there is one; the form page carries which boxes show (+ the lists' host), the lists come 100 a page
GH_EMBED = ('<script>window.ENV = {"JBEN_URL":"https://boards.example"};</script><script>window.__remixContext = '
            '{"jobPost":{"education_config":{"id":7,"school_name":"optional","degree":"required","discipline":"optional",'
            '"start_month":"hidden","start_year":"required","end_month":"optional","end_year":"optional"},"x":1}};</script>')
GH_LISTS = {"degrees": ["Associate's Degree", "Bachelor's Degree", "Doctor of Philosophy (Ph.D.)", "High School",
                        "Juris Doctor (J.D.)", "Master of Business Administration (M.B.A.)", "Master's Degree", "Other"],
            "disciplines": ["Business Administration", "Computer Science", "Economics", "Other", "Discipline Unknown"]}


def gh_get(asked, embed=GH_EMBED, education="education_optional", per_page=100):
    class Reply:
        def __init__(self, data=None, text=""):
            self.data, self.text, self.status_code = data, text, 200

        def json(self):
            return self.data

        def raise_for_status(self):
            pass

    def get(url, params=None, **kw):
        asked.append((url, params))
        if "/jobs/" in url:
            return Reply({"questions": GH_JOB["questions"][:1], "education": education})
        if "/embed/job_app" in url:
            if embed is None:
                raise greenhouse.httpx.ConnectError("down")
            return Reply(text=embed)
        kind = url.rsplit("/", 1)[1]
        page = GH_LISTS[kind][(params["page"] - 1) * per_page:params["page"] * per_page]
        return Reply({"items": [{"id": i, "text": t} for i, t in enumerate(page)],
                      "meta": {"total_count": len(GH_LISTS[kind]), "per_page": per_page}})
    return get


def test_greenhouse_education_boxes_per_school_as_the_form_page_sets_them(monkeypatch):
    """The job board says only "education_optional"; which boxes show and which are required come with the
    form page (6 of 6 boards differed, plan-29g.26): one set per school on the resume, start dates only when
    required (the resume has none), the degree + discipline lists from the host the page names. Only the
    board + job ids go out."""
    asked = []
    monkeypatch.setattr(greenhouse.httpx, "get", gh_get(asked, per_page=3))
    got = greenhouse.questions("https://job-boards.greenhouse.io/acme/jobs/4001234005", 2)
    edu = [x for x in got if x["native"] == "education"]
    assert [x["id"] for x in edu] == [f"{b}--{i}" for i in (0, 1)
                                      for b in ("school", "degree", "discipline", "start-year", "end-month", "end-year")]
    by = {x["id"]: x for x in edu}
    assert by["degree--1"]["required"] and by["start-year--0"]["required"] and not by["school--0"]["required"]
    assert by["degree--0"]["options"] == GH_LISTS["degrees"]  # 3 a page here: every page read
    assert by["end-month--0"]["options"][0] == "January" and by["end-year--1"]["kind"] == "number"
    assert (by["school--1"]["title"], by["school--1"]["entry"], by["school--1"]["options"]) == ("Education 2: School", 1, [])
    assert ("https://job-boards.greenhouse.io/embed/job_app", {"for": "acme", "token": "4001234005"}) in asked
    assert all(u.startswith("https://boards.example/v1/boards/acme/education/") for u, _ in asked
               if "/education/" in u)
    # no Education section on the form: nothing more fetched; one school by default
    asked.clear()
    monkeypatch.setattr(greenhouse.httpx, "get", gh_get(asked, education=None))
    assert all(x["native"] != "education" for x in greenhouse.questions("https://job-boards.greenhouse.io/acme/jobs/1"))
    assert len(asked) == 1
    # form page unreadable: the boxes every board seen shows, required as the job board says
    monkeypatch.setattr(greenhouse.httpx, "get", gh_get([], embed=None, education="education_required"))
    got = {x["id"]: x["required"] for x in greenhouse.questions("https://job-boards.greenhouse.io/acme/jobs/1")
           if x["native"] == "education"}
    assert got == {"school--0": True, "degree--0": True, "discipline--0": False}


def test_greenhouse_eu_posting_read_from_its_own_job_board_host(monkeypatch):
    """EU postings (job-boards.eu.greenhouse.io) read from boards.eu.greenhouse.io, the host their own page
    reads from: boards-api.eu.greenhouse.io has no address - the newest US list's first link crashed the live
    gate (2026-10-09). US links keep the documented boards-api host."""
    asked = []
    monkeypatch.setattr(greenhouse.httpx, "get", gh_get(asked, education=None))
    greenhouse.questions("https://JOB-BOARDS.EU.greenhouse.io/acme/jobs/4001234005?utm_source=x")
    greenhouse.questions("https://job-boards.greenhouse.io/embed/job_app?for=acme&token=4001234005")
    assert [u for u, _ in asked] == ["https://boards.eu.greenhouse.io/v1/boards/acme/jobs/4001234005",
                                     "https://boards-api.greenhouse.io/v1/boards/acme/jobs/4001234005"]


def test_education_answers_from_resume_details_in_the_forms_words():
    """Each school's boxes from Resume details: degree as the list words it (BA -> Bachelor's Degree, named to
    the user), discipline exact or the longest option it starts with, the graduation date only as the page
    shows it - hidden by the user's choice -> blank, or asked as sensitive when required. Not on the resume ->
    blank, asked when required."""
    edu = lambda key, entry=0, required=False, options=(): questions.question(
        f"{key}--{entry}", f"Education {entry + 1}: {key}", "number" if key.endswith("year") else "choice",
        required, options or (GH_LISTS["degrees"] if key == "degree" else GH_LISTS["disciplines"]
                              if key == "discipline" else questions.MONTHS if key.endswith("month") else []),
        key, "education", entry=entry)
    schools = [{"institution": "University of California, Berkeley", "degree": "BA", "field": "Economics in Asia",
                "end": "2016-05"},
               {"institution": "Acme Institute", "degree": "PhD", "field": "Astrophysics", "end": "2004", "hide_year": True},
               {"institution": "Acme Law School", "degree": "J.D.", "end": "2021"}]
    asked = [edu(k, i) for i in range(3) for k in ("school", "degree", "discipline", "school_end_month", "school_end_year")]
    asked += [edu("school_end_year", 1, required=True) | {"id": "x"}, edu("school_start_year", 0, required=True),
              edu("school", 3, required=True), edu("degree", 3)]
    got = [(a["answer"], a["source"]) for a in questions.draft(asked, CONTACT, schools=schools)]
    named = "as the form's nearest option - name it to the user"
    assert got[:5] == [("University of California, Berkeley", "resume"),
                       ("Bachelor's Degree", f"resume - 'BA' {named}"), ("Economics", f"resume - 'Economics in Asia' {named}"),
                       ("May", "resume"), ("2016", "resume")]
    assert got[5:10] == [("Acme Institute", "resume"), ("Doctor of Philosophy (Ph.D.)", f"resume - 'PhD' {named}"),
                         (None, f"{questions.ASK} - 'Astrophysics' isn't on the form's list: the nearest option is theirs to pick"),
                         (None, "left off your resume (your choice) - left blank"),
                         (None, "left off your resume (your choice) - left blank")]
    assert got[10:15] == [("Acme Law School", "resume"), ("Juris Doctor (J.D.)", f"resume - 'J.D.' {named}"),
                          (None, "not on your resume - left blank"), (None, "not on your resume - left blank"),
                          ("2021", "resume")]
    assert got[15:] == [(None, f"{questions.ASK} - sensitive: graduation date"), (None, f"{questions.ASK} - not on your resume"),
                        (None, f"{questions.ASK} - not on your resume"), (None, "not on your resume - left blank")]
    degrees = GH_LISTS["degrees"]
    assert [questions.degree_option(d, degrees) for d in ("MBA", "AA", "MS", "Bachelor's degree", "High School Diploma",
                                                           "EdD", "Master of Science in Nursing")] == \
        ["Master of Business Administration (M.B.A.)", "Associate's Degree", "Master's Degree", "Bachelor's Degree",
         "High School", None, "Master's Degree"]
    assert questions.major_option("Discipline", GH_LISTS["disciplines"]) is None  # never a catch-all by a shared word


def test_greenhouse_says_school_boxes_search_its_list_as_typed():
    """School, degree, discipline search Greenhouse's own list with each keystroke (measured, plan-29g.26): those
    words reach its site before Submit - prepare tells the AI, AGENTS.md's privacy table has the row."""
    import cfg
    asked = [q("Education 1: School", "choice", "school"), q("Education 1: Degree", "choice", "degree"), q("First Name")]
    assert "school, degree boxes search Greenhouse's own list as they're typed" in form.typed_note(greenhouse, asked)
    assert form.typed_note(greenhouse, asked[2:]) == "" and form.typed_note(ashby, asked[2:]) == ""
    # Ashby's school box searches its school list as typed too (plan-nko.24); its degree is a plain box
    assert "Ashby: the school boxes search Ashby's own list as they're typed" in form.typed_note(ashby, asked)
    where = questions.question("q9", "Where are you based?", "location", True)  # an employer's own Location box: no key
    assert where["key"] is None and "location boxes search Ashby's own list" in form.typed_note(ashby, [where])
    table = (cfg.ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
    for system in systems.SYSTEMS:
        typed = any("typed" in r.split("|")[3] for r in table if f"that employer's {system.NAME} site" in r)
        assert typed == bool(getattr(system, "SEARCHED_AS_TYPED", ())), system.NAME


class GhPage:
    """The page's own name fill lands a moment after a box's first focus."""
    def __init__(self):
        self.pending = None

    def wait_for_timeout(self, ms):
        if self.pending:
            field, self.pending = self.pending, None
            field.value = field.autofill


class GhField:
    def __init__(self, page, autofill=""):
        self.page, self.value, self.autofill, self.focused = page, "", autofill, False

    def focus(self):
        if not self.focused and self.autofill:
            self.page.pending = self
        self.focused = True

    def fill(self, v):
        late = self.page.pending is self  # typed before the page's fill landed: they run together
        self.page.pending = None
        self.value = (self.autofill if late else "") + v

    def blur(self):
        pass

    def input_value(self):
        return self.value


def test_greenhouse_text_waits_out_the_pages_own_name_fill():
    field = GhField(GhPage(), autofill="Jane")
    assert greenhouse.put_text(field, "Ada", "text") == "ok" and field.input_value() == "Ada"
    assert greenhouse.put_text(GhField(GhPage()), "(555) 010-0100", "phone") == "ok"


def test_ashby_closed_reads_the_employers_board_once_never_guesses(monkeypatch):
    """jobPosting null = closed or a wrong link (ashby.md "Closed posting"): the public board tells which."""
    import httpx
    url = "https://jobs.ashbyhq.com/acme/45bdb7e5-14a8-494f-8fcb-30e42f0be67a"
    boards = []

    def board(where, timeout):
        boards.append(where)
        return httpx.Response(state["board"], json={"jobs": [{"id": state["listed"]}]},
                              request=httpx.Request("GET", where))
    state = {"posting": None, "board": 200, "listed": "11111111-2222-3333-4444-555555555555"}
    monkeypatch.setattr(ashby, "job_posting", lambda org, posting: state["posting"])
    monkeypatch.setattr(ashby.httpx, "get", board)
    assert ashby.closed(url).endswith("no longer on the employer's Ashby board - it may have closed")
    assert boards == ["https://api.ashbyhq.com/posting-api/job-board/acme"]
    state["board"] = 404
    assert ashby.closed(url).startswith("can't tell") and "board moved?" in ashby.closed(url)
    state.update(board=200, listed="45bdb7e5-14a8-494f-8fcb-30e42f0be67a")
    assert ashby.closed(url).startswith("can't tell")
    with pytest.raises(ValueError, match="can't tell"):
        ashby.questions(url)
    state["posting"] = {"title": "Engineer"}
    boards.clear()
    assert ashby.closed(url) is None and boards == []
    state["posting"] = None
    ashby.closed("https://jobs.ashbyhq.com/acme%20corp/45bdb7e5-14a8-494f-8fcb-30e42f0be67a")
    assert boards == ["https://api.ashbyhq.com/posting-api/job-board/acme%20corp"]


def test_ashby_voluntary_survey_listed_beside_the_form():
    """Gender, race, veteran come as surveyForms - left out, they sat blank on the page (2026-10)."""
    field = lambda path, title, values: {"isRequired": False, "field": {
        "path": path, "title": title, "type": "ValueSelect", "selectableValues": [{"label": v} for v in values]}}
    job = {"applicationForm": {"sections": [{"fieldEntries": [field("q", "Years?", ["1", "2"])]}]},
           "surveyForms": [{"sections": [{"fieldEntries": [
               field("_systemfield_eeoc_gender", "Gender", ["Male", "Female", "Decline to self-identify"])]}]}]}
    assert [q["id"] for q in ashby.from_form(job)] == ["q", "_systemfield_eeoc_gender"]


def test_ashby_untitled_consent_left_for_the_applicant():
    """Measured 2026-10-05 (tenant D): an "I agree" tick, title "", its consent words in the entry's
    description - the try run ticked it. Read as its title; a box with no words at all is theirs too."""
    job = json.loads((Path(__file__).parent / "fixtures" / "ashby" / "consent-untitled.json").read_text(encoding="utf-8"))
    got = {q["id"]: q for q in ashby.from_form(job)}
    assert got["_systemfield_name"]["title"] == "Name"  # a titled box keeps its title, not its hint
    consent, blank = got["_systemfield_data_consent_ack"], got["untitled"]
    assert consent["title"].startswith("I consent to my data being retained beyond one year")
    assert blank["title"] == "" and all(questions.signs(q["title"]) for q in (consent, blank))
    drafted = {a["id"]: a for a in questions.draft(list(got.values()), CONTACT)}  # prepare
    for id, why in (("_systemfield_data_consent_ack", questions.SIGNING), ("untitled", questions.UNTITLED)):
        assert drafted[id]["answer"] is None
        assert drafted[id]["source"] == f"{questions.ASK} - {questions.SIGN_ON_PAGE}: {why}"
    assert drafted["_systemfield_name"]["answer"] == CONTACT["name"]
    assert questions.missing(list(drafted.values())) == []  # required, but theirs on the page: not asked for
    for id in ("_systemfield_data_consent_ack", "untitled"):  # fill: an answer there is refused, never ticked
        with pytest.raises(SystemExit, match="ticks or signs"):
            form.refuse([{**drafted[id], "answer": ["I agree"], "source": questions.USER_SAID}])


VETERAN = ["I identify as one or more of the classifications of protected veteran listed above",
           "I am not a protected veteran", "I decline to self-identify for protected veteran status"]
RACE = ["Hispanic or Latino", "White (Not Hispanic or Latino)", "Decline to self-identify"]


def test_saved_voluntary_answers_fill_only_after_the_users_yes():
    selfid = {"gender": "Male", "hispanic_latino": True, "protected_veteran": False}
    asked = [questions.question("g", "Gender", "choice", False, ["Male", "Female", "Decline to self-identify"]),
             questions.question("r", "Race", "choice", False, RACE),
             questions.question("v", "Veteran Status", "choice", False, VETERAN)]
    for consent in (None, False):  # not asked yet, or said no: asked on the form as before
        got = questions.draft(asked, {}, config={"self_identification": {**selfid, "fill_on_forms": consent}})
        assert all(a["answer"] is None and questions.YOURS in a["source"] for a in got)
    got = questions.draft(asked, {}, config={"self_identification": {**selfid, "fill_on_forms": True}})
    assert [a["answer"] for a in got] == ["Male", "Hispanic or Latino", "I am not a protected veteran"]
    assert all(questions.VOLUNTARY_SAVED in a["source"] for a in got) and not questions.unvouched(got)
    # nothing saved for race beyond "not Hispanic": asked, never guessed
    got = questions.draft(asked[1:2], {}, config={"self_identification": {"hispanic_latino": False, "fill_on_forms": True}})
    assert got[0]["answer"] is None


def test_saved_voluntary_answers_match_other_wordings():
    config = {"self_identification": {"gender": "Male", "hispanic_latino": True, "fill_on_forms": True}}
    asked = [questions.question("g", "Gender Identity", "choice", False, ["Man", "Woman", "Non-Binary"]),
             questions.question("r", "Race/Ethnicity (Select all that apply)", "multichoice", False,
                                ["Asian", "Hispanic, Latinx, or Spanish Origin", "White"])]
    got = questions.draft(asked, {}, config=config)
    assert [a["answer"] for a in got] == ["Man", ["Hispanic, Latinx, or Spanish Origin"]]


def test_saved_hispanic_answer_fills_greenhouse_yes_no_question():
    # "Are you Hispanic/Latino?" Yes / No / Decline: none starts with "Hispanic" - was left for the user (2026-10-11)
    asked = [questions.question(greenhouse.HISPANIC[0], greenhouse.HISPANIC[1], "choice", False, greenhouse.HISPANIC[2])]
    for said, want in ((True, "Yes"), (False, "No")):
        config = {"self_identification": {"hispanic_latino": said, "fill_on_forms": True}}
        assert questions.draft(asked, {}, config=config)[0]["answer"] == want


# Greenhouse's own demographic survey (tenant G's 3 tag lists + Yes/No lists, one more board 2026-10-05:
# "I prefer to self-describe" is a free box, left out by from_board)
SURVEY_DISABILITY = ("Do you have a disability or chronic condition (physical, visual, auditory, cognitive, mental, "
                     "emotional, other) that substantially limits one or more of your major life activities, including "
                     "mobility, communication (seeing, hearing, speaking), & learning")
SURVEY = [questions.question("o", "How would you describe your sexual orientation? (mark all that apply)", "multichoice",
                             False, ["Asexual", "Bisexual and/or pansexual", "Gay", "Heterosexual", "Lesbian", "Queer",
                                     "I don't wish to answer"]),
          questions.question("t", "Do you identify as transgender?", "choice", False, ["Yes", "No", "I don't wish to answer"]),
          questions.question("d", SURVEY_DISABILITY, "choice", False, ["Yes", "No", "I don't wish to answer"]),
          questions.question("a", "Are you a veteran or active member of the United States Armed Forces?", "choice", False,
                             ["Yes, I am a veteran or active member", "No, I am not a veteran or active member",
                              "I don't wish to answer"]),
          questions.question("v", "Veteran Status", "choice", False, VETERAN)]
SELF_ID = {"gender": "Male", "hispanic_latino": True, "protected_veteran": False, "disability": False,
           "sexual_orientation": "Queer", "transgender": False, "armed_forces": False}


def test_saved_orientation_transgender_disability_armed_forces_fill_the_survey():
    got = questions.draft(SURVEY, {}, config={"self_identification": {**SELF_ID, "fill_on_forms": True}})
    assert [a["answer"] for a in got] == [["Queer"], "No", "No", "No, I am not a veteran or active member",
                                          "I am not a protected veteran"]
    assert all(questions.VOLUNTARY_SAVED in a["source"] for a in got) and not questions.unvouched(got)
    # disability stays a sensitive kind: named as one, its wording read back before Submit
    assert "sensitive: disability or health" in got[2]["source"] and questions.READ_FIRST in got[2]["source"]
    assert "disability or health" in form.line(got[2])
    for consent in (None, False):  # asked on the form as before, disability as a sensitive question
        got = questions.draft(SURVEY, {}, config={"self_identification": {**SELF_ID, "fill_on_forms": consent}})
        assert all(a["answer"] is None and a["source"].startswith(questions.ASK) for a in got)
    assert questions.asks_voluntary([SURVEY[2]])  # a form asking only about disability still gets the ask-once


def test_saved_armed_forces_and_protected_veteran_kept_apart():
    """Both titles say "veteran": a protected veteran is one kind of veteran, never answered from the other."""
    only_armed = {"armed_forces": False, "fill_on_forms": True}
    got = questions.draft(SURVEY[3:], {}, config={"self_identification": only_armed})
    assert [a["answer"] for a in got] == ["No, I am not a veteran or active member", None]
    only_eeoc = {"protected_veteran": False, "fill_on_forms": True}
    got = questions.draft(SURVEY[3:], {}, config={"self_identification": only_eeoc})
    assert [a["answer"] for a in got] == [None, "I am not a protected veteran"]
    yes = questions.draft(SURVEY[3:4], {}, config={"self_identification": {"armed_forces": True, "fill_on_forms": True}})
    assert yes[0]["answer"] == "Yes, I am a veteran or active member"
    # the EEOC list decides, whatever armed-forces words its text carries
    long = questions.question("v", "Protected veteran status (disabled veteran, recently separated veteran, active duty "
                                   "wartime or campaign badge veteran, Armed Forces service medal veteran)", "choice",
                              False, VETERAN)
    assert questions.voluntary_kind(long) == "protected_veteran"
    assert questions.voluntary_answer(long, {"self_identification": {**only_eeoc, "armed_forces": True}}) == \
        "I am not a protected veteran"



def test_saved_veteran_spouse_answer_kept_apart_from_own_service():
    """"Are you a spouse or domestic partner to a veteran?" (Greenhouse, 2026-10-23) was read as the
    protected-veteran kind: never filled from it, and no way to save it. Now its own key, Yes / No."""
    q = questions.question("s", "Are you a spouse or domestic partner to a veteran?", "choice", False,
                           ["Yes", "No", "I don't wish to answer"])
    assert questions.voluntary_kind(q) == "veteran_spouse"
    answer = lambda **s: questions.voluntary_answer(q, {"self_identification": {**s, "fill_on_forms": True}})
    assert answer(veteran_spouse=False) == "No" and answer(veteran_spouse=True) == "Yes"
    assert answer(protected_veteran=False, armed_forces=False) is None  # their own service says nothing of it
    assert questions.voluntary_kind(questions.question("m", "Are you a military spouse?", "choice", False,
                                                       ["Yes", "No"])) is None
    got = questions.draft(SURVEY[3:], {}, config={"self_identification": {"veteran_spouse": False, "fill_on_forms": True}})
    assert [a["answer"] for a in got] == [None, None]  # nor their own service off it


WORKDAY_VETERAN = ["I IDENTIFY AS ONE OR MORE OF THE CLASSIFICATIONS OF PROTECTED VETERANS LISTED ABOVE",
                   "I IDENTIFY AS A VETERAN, JUST NOT A PROTECTED VETERAN", "I AM NOT A VETERAN",
                   "I DO NOT WISH TO SELF-IDENTIFY"]


def test_never_served_is_not_a_veteran_on_a_list_naming_both():
    """A Workday tenant's list (2026-10-23) holds "not a veteran" and "a veteran, just not a protected
    one": a user who never served got the second. Served or not decides; unknown is asked."""
    q = questions.question("v", "Please select the veteran status which most accurately describes your status.",
                           "choice", False, WORKDAY_VETERAN)
    answer = lambda **s: questions.voluntary_answer(q, {"self_identification": {**s, "fill_on_forms": True}})
    assert answer(protected_veteran=False, armed_forces=False) == "I AM NOT A VETERAN"
    assert answer(protected_veteran=False, armed_forces=True) == "I IDENTIFY AS A VETERAN, JUST NOT A PROTECTED VETERAN"
    assert answer(protected_veteran=False) is None
    assert answer(protected_veteran=True) == WORKDAY_VETERAN[0]
    # the two-option EEOC list: "not a protected veteran" is right whether or not they served
    assert questions.voluntary_answer(questions.question("v", "Veteran Status", "choice", False, VETERAN),
                                      {"self_identification": {"protected_veteran": False, "armed_forces": False,
                                                               "fill_on_forms": True}}) == "I am not a protected veteran"

def test_saved_voluntary_answers_match_other_survey_wordings():
    """Option lists seen on four more Greenhouse boards (2026-10-05)."""
    config = {"self_identification": {**SELF_ID, "fill_on_forms": True}}
    q = questions.question
    asked = [
        q("o", "What sexual orientation do you most closely identify with? ", "choice", False,
          ["Asexual", "Bisexual", "Gay", "Heterosexual", "Lesbian", "Pansexual", "Queer", "Not listed",
           "I don't wish to answer"]),
        q("t", "Are you a person of transgender experience? ", "choice", False, ["Yes", "No", "I don't wish to answer"]),
        q("d1", "Do you live with a disability (as outlined by the ADA)?", "choice", False,
          ["Yes, I have a disability, or have a history/record of having a disability",
           "No, I do not have a disability, or have a history/record of having a disability", "I don't wish to answer"]),
        q("d2", "What is your disability status?", "choice", False,
          ["Yes, I have a disability", "No, I don't have a disability", "I don't wish to answer"]),
        q("d3", "Disability Status", "choice", False,
          ["I do not want to answer", "No, I do not have a disability and have not had one in the past",
           "Yes, I have a disability, or have had one in the past"]),
        q("a1", "What is your military status?", "choice", False,
          ["I am on active duty", "I am part of the national guard or on reserve", "I have never served in the military",
           "I identify as a protected veteran", "I identify as a non-protected veteran",
           "I identify in multiple military status categories", "I don't wish to answer"]),
        q("a2", "Are you a veteran/have you served in the military? ", "choice", False,
          ["Active Reserve", "Inactive Reserve", "Other Protected Veteran", "Retired", "Unspecified Veteran",
           "Vietnam Era Veteran", "Vietnam Veteran and Other Protected Veteran", "No military service",
           "I don't wish to answer"]),
        q("a3", "Are you a veteran or active member of the United States Armed Forces?", "choice", False,
          ["I am a veteran or active member", "No, I am not a veteran or active member", "I don't wish to answer"])]
    got = questions.draft(asked, {}, config=config)
    assert [a["answer"] for a in got] == [
        "Queer", "No", "No, I do not have a disability, or have a history/record of having a disability",
        "No, I don't have a disability", "No, I do not have a disability and have not had one in the past",
        "I have never served in the military", "No military service", "No, I am not a veteran or active member"]
    straight = {"self_identification": {"sexual_orientation": "Straight", "fill_on_forms": True}}
    assert questions.voluntary_answer(q("o", "Sexual Orientation", "choice", False, ["Gay", "Straight/Heterosexual"]),
                                      straight) == "Straight/Heterosexual"
    assert questions.voluntary_answer(q("o", "Sexual Orientation", "choice", False, ["Gay", "Heterosexual"]),
                                      straight) == "Heterosexual"


def test_saved_voluntary_answers_never_stretched_to_another_question():
    config = {"self_identification": {**SELF_ID, "fill_on_forms": True}}
    q = questions.question
    asked = [q("r", "Will you require a reasonable accommodation due to a disability during the interview?", "yesno",
               False, ["Yes", "No"]),
             q("l", "Do you identify as part of the LGBTQ+ community?", "choice", False,
               ["Yes", "No", "Questioning", "I don't wish to answer"]),
             q("b", "Veteran and disability status", "choice", False, ["Yes", "No"])]  # two kinds in one
    got = questions.draft(asked, {}, config=config)
    assert all(a["answer"] is None and a["source"].startswith(questions.ASK) for a in got)
    assert "sensitive: disability or health" in got[0]["source"]
    assert f"{questions.YOURS}: {questions.VOLUNTARY}" in got[1]["source"]  # never drafted, not even unsaved


def test_answer_dropped_after_filling_is_filled_again_then_flagged():
    class System:
        def __init__(self, sticks): self.sticks, self.fills = sticks, 0
        def holds(self, page, q): return self.fills >= self.sticks
        def fill(self, page, q, resume): self.fills += 1; return "ok"
    class Page:
        def wait_for_timeout(self, ms): pass
    qs = [{"id": "q1", "title": "Preferred First Name", "kind": "text", "answer": "Jane"}]
    assert form.recheck(Page(), System(1), qs, [("q1", "ok")], None) == [("q1", "ok")]
    assert form.recheck(Page(), System(9), qs, [("q1", "ok")], None)[0][1].startswith("FAIL answer dropped")
class FakeRadio:
    """Ashby radio: a label click toggles it (a second click clears it) and the page shows the
    change only after `lag` polls."""
    def __init__(self, checked=False, lag=0):
        self.state = self.shown = checked
        self.lag, self.polls, self.clicks = lag, 0, 0
        self.page = self

    def click(self):
        self.clicks += 1
        self.state, self.polls = not self.state, self.lag

    def is_checked(self):
        if self.polls:
            self.polls -= 1
        else:
            self.shown = self.state
        return self.shown

    def wait_for_timeout(self, ms):
        pass

    def get_attribute(self, name):
        return "radio-0"


class FakeList:
    def __init__(self, item):
        self.item = item
        self.first = item

    def count(self):
        return 1


class FakeChoiceBox:
    def __init__(self, radio):
        self.radio = radio

    def locator(self, selector, has_text=None):
        return FakeList(self.radio)


def test_ashby_choice_already_picked_is_not_clicked_again():
    radio = FakeRadio(checked=True)
    assert ashby.put_choice(FakeChoiceBox(radio), "Frontend only") == "ok"
    assert radio.clicks == 0 and radio.state


def test_ashby_choice_marked_a_moment_after_the_click_is_ok():
    radio = FakeRadio(lag=3)
    assert ashby.put_choice(FakeChoiceBox(radio), "8+") == "ok"
    assert radio.clicks == 1


def test_no_message_piece_prints_its_placeholder_raw():
    # a plain "..." piece inside an f-string message printed "{slug}" to the AI as is
    import ast
    tree = ast.parse(inspect.getsource(form))
    pieces = [s for call in ast.walk(tree) if isinstance(call, ast.Call)
              and getattr(call.func, "id", None) in ("print", "exit")
              for s in ast.walk(call) if isinstance(s, ast.Constant) and isinstance(s.value, str)]
    assert not [s.value for s in pieces if "{slug}" in s.value or "{'fill'" in s.value]


# a Behance-only portfolio left the Portfolio box blank: the box took website(), which skips Behance;
# reel boxes weren't recognised at all (2026-10-09: 204 of 551 video postings ask to see work)
def test_portfolio_and_reel_boxes_get_a_portfolio_site_first():
    key = questions.key_from_title
    assert key("Demo reel link", "text") == "portfolio" and key("Reel", "url") == "portfolio"
    assert key("Link to your work samples", "text") == "portfolio" and key("Vimeo", "url") == "portfolio"
    assert key("Website, Blog, or Portfolio", "url") == "portfolio"
    assert key("How many Reels have you edited?", "text") is None
    q = {"key": "portfolio", "kind": "url"}
    both = {"links": ["linkedin.com/in/your-name", "example.com", "vimeo.com/yourname"]}
    assert questions.from_resume(q, both) == "https://www.vimeo.com/yourname"
    assert questions.from_resume(q, {"links": ["behance.net/yourname"]}) == "https://www.behance.net/yourname"
    assert questions.from_resume(q, {"links": ["example.com"]}) == "https://www.example.com"
    assert questions.from_resume(q, {"links": ["linkedin.com/in/your-name"]}) == ""
    assert questions.from_resume({"key": "website", "kind": "url"}, {"links": ["behance.net/yourname"]}) == ""


def test_website_box_gets_the_resumes_own_site_never_a_profile():
    q = {"key": "website", "kind": "text"}
    contact = {"links": ["linkedin.com/in/your-name", "github.com/your-name", "example.com"]}
    assert questions.from_resume(q, contact) == "https://www.example.com"
    assert questions.from_resume(q, {"links": ["https://portfolio.example.org/work"]}) == "https://portfolio.example.org/work"
    assert questions.from_resume(q, {"links": ["linkedin.com/in/your-name"]}) == ""


# --- fill twice = same state: recheck refills a dropped answer once, so a refill must never untick ---

FIXTURES = Path(__file__).parent / "fixtures" / "dom"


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


@pytest.fixture(autouse=True)
def no_save_wait(monkeypatch):
    """Test pages save nothing (ashby-saves.html aside): no box waits for a save that never starts."""
    monkeypatch.setattr(ashby, "SAVE_START_MS", 0)


@pytest.fixture
def fixture_page(chrome):
    """A page from fixtures/dom/ in real headless Chrome; every other request refused."""
    context = chrome.new_context()
    asked = []

    def serve(route):
        u = urlsplit(route.request.url)
        asked.append(route.request.url)
        file = FIXTURES / u.path.lstrip("/")
        if u.hostname != "acme.example" or not file.is_file():
            return route.fulfill(status=404, body="")
        return route.fulfill(path=str(file))

    context.route("**/*", serve)
    pg = context.new_page()

    def at(name):
        pg.goto(f"https://acme.example/{name}")
        pg.wait_for_load_state("load")
        return pg
    yield at
    assert all(urlsplit(u).hostname == "acme.example" for u in asked), asked
    context.close()


def shown(page) -> list:
    """Everything the form shows: each box's value or tick, pressed buttons, chosen dropdown values."""
    return page.eval_on_selector_all(
        "form input, form textarea, form select, form button, form [class*=single-value], form [class*=multi-value__label]",
        "es => es.map(e => e.matches('input[type=radio], input[type=checkbox]') ? e.checked"
        " : e.matches('button') ? e.getAttribute('aria-pressed') : 'value' in e ? e.value : e.innerText)")


def answered(id, kind, answer, options=(), title="Question"):
    return questions.question(id, title, kind, True, options) | {"answer": answer}


READ_BACK_FORMS = {
    "greenhouse": ("greenhouse-form.html", [
        answered("first_name", "text", "Ada"), answered("email", "email", "ada@example.com"),
        answered("question_5", "choice", "United States"),
        answered("question_100[]", "multichoice", ["Part Time", "Contract"])]),
    "ashby": ("ashby-form.html", [
        answered("_systemfield_name", "text", "Ada Lovelace"), answered("_systemfield_email", "email", "ada@example.com"),
        answered("q_phone", "phone", "555-0100"), answered("q_why", "longtext", "Their own words."),
        answered("q_sponsor", "yesno", "No"), answered("q_years", "choice", "8+"),
        answered("q_stack", "multichoice", ["Python", "SQL"]), answered("q_country", "choice", "United States")]),
    "lever": ("lever-form.html", [
        answered("name", "text", "Ada Lovelace"), answered("phone", "phone", "555-0100"),
        answered("cards[acme][field0]", "longtext", "Their own words."),
        answered("cards[acme][field1]", "yesno", "Yes"), answered("cards[acme][field2]", "choice", "3-5"),
        answered("cards[acme][field3]", "multichoice", ["Python", "Excel"])]),
    "jazzhr": ("jazzhr-form.html", [
        answered("resumator-firstname-value", "text", "Ada"), answered("resumator-email-value", "email", "ada@example.com"),
        answered("resumator-phone-value", "phone", "555-0100"),
        answered("resumator-questionnaire-q1474074", "yesno", "No", ["YES", "NO"]) | {"native": "jazzhr:select"},
        answered("resumator-citizen-value", "choice", "I am a U.S. Citizen/Permanent Resident") | {"native": "jazzhr:select"},
        answered("resumator-questionnaire-q1586173", "choice", "3-5") | {"native": "jazzhr:select"},
        answered("resumator-start-value", "date", "11/02/2026") | {"native": "jazzhr:date"},
        answered("resumator-questionnaire-q1474076", "yesno", "No", ["YES", "NO"]) | {"native": "jazzhr:checkboxes"}]),
    "loxo": ("loxo-form.html", [
        answered("name", "text", "Ada Lovelace") | {"native": "loxo:text"}, answered("email", "email", "ada@example.com"),
        answered("phone", "phone", "555-0100"), answered("custom_question_868593", "text", "https://linkedin.com/in/ada"),
        answered("custom_question_868594", "yesno", "Yes", ["Yes", "No"]) | {"native": "loxo:radio"},
        answered("custom_question_868596", "multichoice", ["Indeed", "Other"]) | {"native": "loxo:checkbox"},
        answered("custom_question_1935", "number", "5") | {"native": "loxo:number"},
        answered("custom_question_1936", "longtext", "Their own words.") | {"native": "loxo:textarea"}]),
    "workable": ("workable-form.html", [
        answered("firstname", "text", "Ada"), answered("email", "email", "ada@example.com"),
        answered("phone", "phone", "555-0100"), answered("address", "location", "Boston, MA"),
        answered("QA_1", "longtext", "Their own words."), answered("QA_2", "number", "90000"),
        answered("QA_3", "yesno", "Yes", ["Yes", "No"]),
        answered("QA_4", "choice", "No", ["Yes - please add details below", "No"]),
        answered("CA_9", "multichoice", ["Weekends", "Holiday"], ["Weekends", "Evenings", "Holiday"])
        | {"native": "CA:multiple:152176,152177,152178"},
        answered("CA_1", "choice", "Associate", ["High School/GED", "Associate", "Bachelor's"]),
        answered("CA_2", "yesno", "No", ["Yes", "No"])]),
    "bamboohr": ("bamboohr-form.html", [
        answered("firstName", "text", "Ada"), answered("email", "email", "ada@example.com"),
        answered("phone", "phone", "555-0100"), answered("streetAddress", "text", "1 Main St"),
        answered("state", "text", "New York"), answered("countryId", "choice", "United States"),
        answered("dateAvailable", "date", "11/02/2026", title="Date Available"),
        answered("educationLevelId", "choice", "Bachelor's Degree"),
        answered("customQuestionAnswers.short_1018", "text", "90000"),
        answered("customQuestionAnswers.long_761", "longtext", "Their own words."),
        answered("customQuestionAnswers.yes_no_1019", "yesno", "No", ["Yes", "No"]) | {"native": "bamboohr:yes_no"},
        answered("veteranStatusId", "choice", "Not a Veteran", bamboohr.VETERAN_OPTIONS)]),
}


@pytest.mark.parametrize("name", list(READ_BACK_FORMS))
def test_fill_twice_leaves_every_kind_as_the_first_fill_did(fixture_page, name):
    system = importlib.import_module(f"apply.systems.{name}")
    file, qs = READ_BACK_FORMS[name]
    page = fixture_page(file)
    assert [system.fill(page, q, None) for q in qs] == ["ok"] * len(qs)
    page.wait_for_timeout(300)  # the page marks a click a moment later
    once = shown(page)
    assert [system.fill(page, q, None) for q in qs] == ["ok"] * len(qs)
    page.wait_for_timeout(300)
    assert shown(page) == once
    if hasattr(system, "holds"):
        assert [q["id"] for q in qs if not system.holds(page, q)] == []


def test_ashby_long_list_choice_the_page_empties_reads_as_dropped(fixture_page):
    page = fixture_page("ashby-form.html")
    region = answered("q_region", "choice", "West")
    assert ashby.fill(page, region, None) == "ok"
    assert ashby.holds(page, region)
    page.wait_for_timeout(1200)  # the page empties the pick after 800 ms
    assert page.locator('[data-field-path="q_region"] input').input_value() == ""
    assert not ashby.holds(page, region)
    assert ashby.fill(page, answered("q_region", "choice", "South"), None) == "FAIL no option 'South'"


def test_ashby_holds_reads_what_shows_never_the_answer(fixture_page):
    """An option the box doesn't have, a box not on the page, a place with no pick: nothing shows = not held."""
    page = fixture_page("ashby-form.html")
    assert not ashby.holds(page, answered("q_years", "choice", "10+"))
    assert not ashby.holds(page, answered("q_gone", "text", "x"))
    assert not ashby.holds(page, answered("q_stack", "multichoice", ["Python"]))
    page.locator('[data-field-path="q_country"] input').fill("Austin, TX, United States")
    assert ashby.holds(page, answered("q_country", "location", "Austin, Texas"))
    assert not ashby.holds(page, answered("q_country", "location", "Boston, MA"))


def test_jazzhr_holds_reads_what_shows_never_the_answer(fixture_page):
    """Untouched dropdown = the no-answer option shows; no tick; a box not on the page: not held."""
    page = fixture_page("jazzhr-form.html")
    sel = lambda id, kind, a, opts=(): answered(id, kind, a, opts) | {"native": "jazzhr:select"}
    assert not jazzhr.holds(page, sel("resumator-over18-value", "yesno", "Yes", ["Yes", "No"]))
    assert not jazzhr.holds(page, sel("resumator-questionnaire-q1586173", "choice", "No answer"))
    ticks = answered("resumator-questionnaire-q1474076", "yesno", "Yes", ["YES", "NO"]) | {"native": "jazzhr:checkboxes"}
    assert not jazzhr.holds(page, ticks)
    assert jazzhr.fill(page, ticks, None) == "ok" and jazzhr.holds(page, ticks)
    page.locator("#resumator-checkbox-1474076-2").check()  # both ticked shows no single answer
    assert not jazzhr.holds(page, ticks)
    assert not jazzhr.holds(page, answered("resumator-gone-value", "text", "x"))
    page.locator("#resumator-phone-value").fill("(555) 010-0999")
    assert not jazzhr.holds(page, answered("resumator-phone-value", "phone", "555-010-0100"))


def test_jazzhr_upload_opens_attach_reads_the_name_and_the_pages_limit(fixture_page, tmp_path):
    """"Attach resume" shows the file box; ok = the box holds the file within the page's own "limit 5MB";
    an error JazzHR's script wrote by the resume box is passed on in its words."""
    page = fixture_page("jazzhr-form.html")
    resume = answered("resumator-resume-value", "file", True, title="Resume") | {"key": "resume"}
    good, big = tmp_path / "Ada_Lovelace_Resume.pdf", tmp_path / "Big_Resume.pdf"
    good.write_bytes(b"%PDF-1.4 test")
    big.write_bytes(b"%PDF-1.4 " + b"0" * (5 * 1024 * 1024 + 1))
    assert not page.locator("#resumator-resume-value").is_visible()
    assert jazzhr.fill(page, resume, str(good)) == "ok"
    assert page.locator("#resumator-resume-value").is_visible() and jazzhr.holds(page, resume)
    got = jazzhr.fill(page, resume, str(big))
    assert got.startswith("FAIL the file is bigger than the page allows") and "limit 5MB" in got
    page.evaluate("""() => document.getElementById('resumator-resume').insertAdjacentHTML('beforeend',
        '<span class="resumator_label_error">Please attach a resume</span>')""")
    assert jazzhr.fill(page, resume, str(good)) == "FAIL the page says 'Please attach a resume' - check the resume box"


def test_workable_holds_reads_what_shows_never_the_answer(fixture_page):
    """Nothing picked, a wrong pick, a box not on the page, a tick too many: not held."""
    page = fixture_page("workable-form.html")
    work = answered("QA_3", "yesno", "Yes", ["Yes", "No"])
    assert not workable.holds(page, work)
    assert workable.fill(page, work | {"answer": "No"}, None) == "ok"
    assert not workable.holds(page, work)
    degree = answered("CA_1", "choice", "Associate")
    assert not workable.holds(page, degree)
    assert workable.fill(page, degree | {"answer": "Bachelor's"}, None) == "ok" and not workable.holds(page, degree)
    shifts = answered("CA_9", "multichoice", ["Weekends"], ["Weekends", "Evenings", "Holiday"]) | {"native": "CA:multiple:152176,152177,152178"}
    assert workable.fill(page, shifts, None) == "ok" and workable.holds(page, shifts)
    page.locator('input[name="152177"]').check()
    assert not workable.holds(page, shifts)
    assert not workable.holds(page, answered("QA_99", "text", "x"))
    page.locator("#input_phone").fill("+1 555-0100")  # a dialling code in front is the box's
    assert workable.holds(page, answered("phone", "phone", "555-0100"))
    assert not workable.holds(page, answered("phone", "phone", "555-0199"))
    assert not workable.holds(page, answered("resume", "file", True) | {"key": "resume"})


def test_workable_upload_waits_for_storage_and_says_the_pages_words(fixture_page, monkeypatch, tmp_path):
    """Choosing the file sends it to storage at once (stand-in endpoint on the fixture host): ok only once
    the name shows and no error follows; the page's own words when it refuses or the upload fails."""
    monkeypatch.setattr(workable, "ERROR_WAIT_MS", 500)
    page = fixture_page("workable-form.html")
    resume = answered("resume", "file", True, title="Resume") | {"key": "resume"}
    good, big = tmp_path / "Ada_Lovelace_Resume.pdf", tmp_path / "Big_Resume.pdf"
    good.write_bytes(b"%PDF-1.4\n%%EOF\n")
    big.write_bytes(b"%PDF-1.4 " + b"0" * (5 * 1024 * 1024 + 1))
    assert workable.fill(page, resume, str(good)) == "ok" and workable.holds(page, resume)
    assert page.locator("#input_files_input_ph0t0").evaluate("e => e.files.length") == 0  # never the photo box
    assert workable.fill(page, resume, str(big)) == \
        "FAIL the page says 'File is too big' - choose the file again on the page, or check the resume box"
    assert not workable.holds(page, resume)
    page.route("**/workable-upload.json", lambda route: route.fulfill(status=500, body=""))
    assert workable.fill(page, resume, str(good)) == ("FAIL the page says 'Something went wrong. We are working on this, "
                                                      "please try again later.' - choose the file again on the page, or check the resume box")


def test_workable_upload_reads_the_live_shaped_resume_box(fixture_page, monkeypatch, tmp_path):
    """Live box (2026-10-07, plan-k8n.33): `data-ui="resume"` sits on the file input, which holds no text -
    the read takes its field's words, so a taken upload reads ok once the name shows; the input drawn away,
    the field its label names; a name the box shortens counts on a box that showed none."""
    monkeypatch.setattr(workable, "ERROR_WAIT_MS", 500)
    page = fixture_page("workable-form.html")
    resume = answered("resume", "file", True, title="Resume") | {"key": "resume"}
    good = tmp_path / "Ada_Lovelace_Resume.pdf"
    good.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert page.locator('[data-ui="resume"]').evaluate("e => e.tagName + ':' + e.innerText") == "INPUT:"
    assert workable.resume_says(page) == ("* Resume Choose file or drag and drop here", "")
    assert workable.fill(page, resume, str(good)) == "ok" and workable.holds(page, resume)
    assert workable.resume_says(page) == ("* Resume Ada_Lovelace_Resume.pdf", "")
    page.locator('[data-ui="resume"]').evaluate("e => e.remove()")
    assert workable.resume_says(page)[0] == "* Resume Ada_Lovelace_Resume.pdf" and workable.holds(page, resume)
    short = fixture_page("workable-form.html")
    short.evaluate("""() => { const row = document.querySelector('[data-role=dropzone] .file');
      new MutationObserver(() => { if (row.textContent.includes('Lovelace')) row.textContent = 'Ada_Lov...sume.pdf'; })
        .observe(row, {childList: true}); }""")
    assert workable.fill(short, resume, str(good)) == "ok"
    assert workable.resume_says(short)[0] == "* Resume Ada_Lov...sume.pdf"


def test_ashby_waits_for_each_answers_save_and_says_when_ashby_refuses(fixture_page, monkeypatch):
    """Two saves in flight lost answers that still showed filled (2 users, 2026-10): a box is done only
    once the save it fired came back - one sent 300 ms after the box is left too; an error = FAIL."""
    monkeypatch.setattr(ashby, "SAVE_START_MS", 1000)
    page = fixture_page("ashby-saves.html")
    kept, refuse = [], []

    def save(route):
        kept.append(route.request.post_data_json["variables"]["path"])
        body = {"errors": [{"message": "not saved"}]} if refuse else {"data": {"setFormValue": True}}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/api/non-user-graphql*", save)
    assert ashby.fill(page, answered("q_salary", "text", "$100,000"), None) == "ok" and kept == ["q_salary"]
    assert ashby.fill(page, answered("q_remote", "yesno", True), None) == "ok" and kept == ["q_salary", "q_remote"]
    assert ashby.fill(page, answered("q_remote", "yesno", True), None) == "ok" and len(kept) == 2  # chosen: no click, no save
    refuse.append(True)
    assert ashby.fill(page, answered("q_salary", "text", "$110,000"), None) == \
        "FAIL Ashby didn't keep this answer - choose it again on the page"


def test_ashby_upload_waits_for_the_pages_verdict_and_says_its_words(fixture_page, monkeypatch, tmp_path):
    """A failed upload still shows the file name + Replace (3 of 3 employers, 2026-10-05): ok only once
    the page has said nothing failed for a while after the name; its own error words otherwise."""
    monkeypatch.setattr(ashby, "ERROR_WAIT_MS", 1000)
    page = fixture_page("ashby-form.html")
    resume = answered("_systemfield_resume", "file", True, title="Resume") | {"key": "resume"}
    good, bad = tmp_path / "Ada_Lovelace_Resume.pdf", tmp_path / "bad_Resume.pdf"
    for f in (good, bad):
        f.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert ashby.fill(page, resume, str(bad)) == \
        "FAIL the page says 'bad_Resume.pdf failed to upload' - choose the file again on the page, or check the resume box"
    assert ashby.fill(page, resume, str(good)) == "ok"


def test_bamboohr_holds_reads_what_shows_never_the_answer(fixture_page):
    """Untouched list shows "-Select-", no radio ticked, another pick, a box not on the page, no file: not held."""
    page = fixture_page("bamboohr-form.html")
    state = answered("state", "text", "New York")
    assert not bamboohr.holds(page, state)
    assert bamboohr.fill(page, state | {"answer": "Alaska"}, None) == "ok" and not bamboohr.holds(page, state)
    assert bamboohr.holds(page, answered("countryId", "choice", "United States"))  # preset by the page
    vet = answered("veteranStatusId", "choice", "Veteran")
    assert not bamboohr.holds(page, vet)
    assert bamboohr.fill(page, vet | {"answer": "Not a Veteran"}, None) == "ok" and not bamboohr.holds(page, vet)
    sponsor = answered("customQuestionAnswers.yes_no_1019", "yesno", "Yes") | {"native": "bamboohr:yes_no"}
    assert not bamboohr.holds(page, sponsor)
    assert bamboohr.fill(page, sponsor, None) == "ok" and bamboohr.holds(page, sponsor)
    assert not bamboohr.holds(page, answered("customQuestionAnswers.short_9", "text", "x"))
    page.locator("#phone").fill("+1 555-0100")  # a dialling code in front is the box's
    assert bamboohr.holds(page, answered("phone", "phone", "555-0100"))
    assert not bamboohr.holds(page, answered("phone", "phone", "555-0199"))
    resume = answered("resumeFileId", "file", True, title="Resume") | {"key": "resume", "native": "bamboohr:file 2 of 2"}
    assert not bamboohr.holds(page, resume)


def test_bamboohr_upload_waits_for_the_block_and_says_the_pages_words(fixture_page, monkeypatch, tmp_path):
    """Choosing the file sends it at once (stand-in endpoint on the fixture host): ok once the name shows,
    sent, with no error after; BambooHR's own banner words when it refuses or the upload fails - a banner
    left from an earlier try is not this one's. Never the cover letter box."""
    monkeypatch.setattr(bamboohr, "ERROR_WAIT_MS", 500)
    page = fixture_page("bamboohr-form.html")
    resume = answered("resumeFileId", "file", True, title="Resume") | {"key": "resume", "native": "bamboohr:file 2 of 2"}
    good = tmp_path / "Ada_Lovelace_Resume.pdf"
    good.write_bytes(b"%PDF-1.4\n%%EOF\n")
    assert bamboohr.fill(page, resume, str(good)) == "ok" and bamboohr.holds(page, resume)
    letter = page.locator("[data-fabric-component=FileUploadList]").first
    assert letter.inner_text() == ""  # never the cover letter box
    page.route("**/bamboohr-upload.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body='{"status": "ERROR", "errorType": "invalid_file_size"}'))
    assert bamboohr.fill(page, resume, str(good)) == (
        "FAIL the page says 'Whoa, this is a big file (a little too big). The maximum file size you can upload is 20 MB.'"
        " - choose the file again on the page, or check the Resume box")
    assert not bamboohr.holds(page, resume)
    page.unroute("**/bamboohr-upload.json")
    page.route("**/bamboohr-upload.json", lambda route: route.fulfill(status=500, body=""))
    assert bamboohr.fill(page, resume, str(good)) == \
        "FAIL the page says 'Request failed with status code 500' - choose the file again on the page, or check the Resume box"


def test_bamboohr_upload_failing_between_reads_says_its_own_words(fixture_page, monkeypatch, tmp_path):
    """The page takes the file off the block + draws its banner between the loop's banner read and its block
    read (flaky in the full suite, plan-k8n.37): the words are this failure's, never the earlier banner's."""
    monkeypatch.setattr(bamboohr, "ERROR_WAIT_MS", 500)
    page = fixture_page("bamboohr-form.html")
    resume = answered("resumeFileId", "file", True, title="Resume") | {"key": "resume", "native": "bamboohr:file 2 of 2"}
    good = tmp_path / "Ada_Lovelace_Resume.pdf"
    good.write_bytes(b"%PDF-1.4\n%%EOF\n")
    page.route("**/bamboohr-upload.json", lambda route: route.fulfill(
        status=200, content_type="application/json", body='{"status": "ERROR", "errorType": "invalid_file_size"}'))
    assert bamboohr.fill(page, resume, str(good)).startswith("FAIL the page says 'Whoa, this is a big file")
    page.unroute("**/bamboohr-upload.json")
    page.route("**/bamboohr-upload.json", lambda route: route.fulfill(status=500, body=""))
    page.clock.install()  # the page's own timer holds the failure until the block read lets it run
    reads, calls = bamboohr.block_says, []

    def late(upload):  # the page's change lands after the loop's banner read, before this one
        if calls:
            for _ in range(40):
                page.clock.run_for(1000)
                if not upload.locator(".name").count():
                    break
                page.wait_for_timeout(50)
        calls.append(1)
        return reads(upload)
    monkeypatch.setattr(bamboohr, "block_says", late)
    assert bamboohr.fill(page, resume, str(good)) == \
        "FAIL the page says 'Request failed with status code 500' - choose the file again on the page, or check the Resume box"


def test_survey_tally_is_counts_only():
    from apply import survey
    f = lambda **k: {"type": "t", "required": False, "survey": False, "resume": False, "file": False, "known": True,
                     "raw": {"title": "Why Acme?"}} | k
    got = survey.tally([("Lever", [f(type="standard:resume:file", file=True, resume=True, required=True),
                                   f(type="card:file-upload", file=True, known=False), f(survey=True)]),
                        ("Lever", None)])["Lever"]
    assert (got["employers"], got["closed"], got["survey_forms"]) == (2, 1, 1)
    assert (got["other_file_boxes"], got["employers_with_other_file"], got["unknown"]) == (1, 1, ["card:file-upload"])
    assert got["types"]["standard:resume:file"] == {"employers": 1, "fields": 1, "required": 1}
    assert "Acme" not in json.dumps(got)  # question text never in the counts


def test_without_restriction_asked_every_time_for_a_visa_holder():
    # CMU + UCI international offices: an F-1 student answers No; setup's old option saved Yes
    title = "Are you legally authorized to work in the U.S. without restriction for any employer?"
    for wa in ({"authorized_us": True, "needs_sponsorship": True}, {"student_visa": True, "needs_sponsorship": True}):
        got = questions.draft([q(title, "yesno")], CONTACT, config={"work_authorization": wa})[0]
        assert got["answer"] is None and got["source"] == questions.ASK, wa
    sponsor = q("Will you now or in the future require immigration sponsorship to work in the U.S.?", "yesno")
    f1 = {"work_authorization": {"student_visa": True, "needs_sponsorship": True, "authorized_us": None}}
    assert questions.draft([sponsor], CONTACT, config=f1)[0]["answer"] == "Yes"


STUDYING = [{"institution": "The Ohio State University", "degree": "B.S.", "field": "Statistics", "end": "2027-05",
             "gpa": "3.62/4.00"}]


def drafted(title, kind="text", options=(), schools=STUDYING):
    return questions.draft([q(title, kind, options=options)], CONTACT, schools=schools)[0]


def test_expected_graduation_filled_only_for_one_degree_in_progress():
    got = drafted("Expected graduation date")
    assert (got["answer"], got["source"]) == ("May 2027", f"resume - {questions.READ_FIRST}")
    assert drafted("When do you expect to graduate?", "choice", ["Dec 2026", "May 2027", "Dec 2027"])["answer"] == "May 2027"
    # a finished degree's date stays the user's (age); a bare "graduation date" may mean high school
    done = [{**STUDYING[0], "end": "2019-05"}]
    assert drafted("Expected graduation date", schools=done)["answer"] is None
    assert drafted("Graduation date")["source"] == f"{questions.ASK} - sensitive: graduation date"
    two = [STUDYING[0], {**STUDYING[0], "institution": "Columbus State Community College", "degree": "AA"}]
    assert drafted("Expected graduation date", schools=two)["answer"] is None


def test_gpa_box_gets_the_transcript_figure_never_converted():
    assert drafted("Cumulative GPA")["answer"] == "3.62/4.00"
    assert drafted("GPA", "number")["answer"] == "3.62"
    assert drafted("What is your GPA?", "choice", ["Below 3.0", "3.0 - 3.49", "3.5 - 3.74", "3.75+"])["answer"] == "3.5 - 3.74"
    assert drafted("Major GPA")["answer"] is None
    ten = [{**STUDYING[0], "gpa": "9.2/10"}]
    got = drafted("GPA", "number", schools=ten)
    assert got["answer"] is None and "never converted" in got["source"]
    assert drafted("GPA", schools=[{**STUDYING[0], "gpa": None}])["answer"] is None


def test_currently_enrolled_yes_only_while_a_degree_is_in_progress():
    assert drafted("Are you currently enrolled in a degree program?", "yesno")["answer"] == "Yes"
    assert drafted("Are you currently enrolled in a degree program?", "yesno",
                   schools=[{**STUDYING[0], "end": "2019-05"}])["answer"] is None
    assert drafted("Will you be returning to school full-time after the internship?", "yesno")["answer"] is None


def test_school_start_boxes_from_the_start_on_file_never_with_years_hidden():
    school = {**STUDYING[0], "start": "2023-08"}
    asked = [q("Start month", "choice", key="school_start_month", options=questions.MONTHS),
             q("Start year", "text", key="school_start_year")]
    got = questions.draft(asked, CONTACT, schools=[school])
    assert [a["answer"] for a in got] == ["August", "2023"]
    hidden = questions.draft(asked, CONTACT, schools=[{**school, "hide_year": True}])
    assert [a["answer"] for a in hidden] == [None, None]


def test_profile_box_fills_from_a_forms_only_link_never_the_website_box():
    contact = {"links": ["linkedin.com/in/your-name", "example.com"], "form_links": ["github.com/your-name"]}
    assert questions.from_resume({"key": "github", "kind": "url"}, contact) == "https://www.github.com/your-name"
    assert questions.from_resume({"key": "website", "kind": "url"}, contact) == "https://www.example.com"


# --- continue_on_apply: fill presses Next / Continue itself, stops where the user is needed ---

class Paged:
    """A form over pages, each its own step: a Next button whose label the page sets, questions read per
    page (read), answers that take only on their own page."""
    NAME, READY, PER_PAGE, NEXT = "Paged", "form", True, "footer"
    pages: list = []
    at = 0
    errors: list = []

    @classmethod
    def here(cls):
        return cls.pages[cls.at]

    @classmethod
    def step(cls, page):
        return cls.here()["step"]

    @classmethod
    def read(cls, page):
        return [dict(x, page=cls.here()["step"]) for x in cls.here()["asks"]]

    @classmethod
    def ids_on_page(cls, page):
        return [x["id"] for x in cls.here()["asks"]]

    @classmethod
    def fill(cls, page, q, resume_file):
        return "ok" if q["id"] in cls.ids_on_page(page) else f"{questions.LATER} on another step"

    @classmethod
    def page_errors(cls, page):
        return cls.errors


class PagedButton:
    first = property(lambda self: self)

    def filter(self, visible):
        return self

    def count(self):
        return 1 if Paged.here().get("button") else 0

    def inner_text(self, timeout=None):
        return Paged.here()["button"]

    def click(self):
        if not Paged.errors:
            Paged.at += 1

    def wait_for(self, timeout=None):
        pass


class PagedPage:
    url = "https://jobs.example/apply"
    first = property(lambda self: self)
    pressed = []

    def locator(self, selector):
        return PagedButton() if selector == Paged.NEXT else self

    def wait_for(self, timeout=None):
        pass

    def wait_for_timeout(self, ms):
        pass

    def inner_text(self, timeout=None):
        return ""


def paged_form(tmp_path, monkeypatch, pages, setting=True):
    import contextlib

    from resume import tailor
    folder = tmp_path / "7 - Acme - Analyst"
    Paged.pages, Paged.at, Paged.errors = pages, 0, []
    first = questions.draft([dict(x, page=pages[0]["step"]) for x in pages[0]["asks"]], CONTACT)
    questions.save(folder / tailor.JOB_DATA / questions.FILE,
                   {"system": "Paged", "url": "https://jobs.example/1", "questions": first})
    monkeypatch.setattr(form.cfg, "load", lambda: {"continue_on_apply": setting})
    monkeypatch.setattr(form.cfg, "resume_path", lambda config, kind: "Resume details.yml")
    monkeypatch.setattr(form.schema, "load", lambda path: {"contact": CONTACT})
    monkeypatch.setattr(form, "job_dir", lambda config, slug: folder)
    monkeypatch.setattr(form, "resume_for", lambda config, folder: None)
    monkeypatch.setattr(form, "system_for", lambda url: Paged)
    monkeypatch.setattr(form.status, "filled", lambda folder, config: None)
    monkeypatch.setattr(form.browser, "page_at", lambda url, match=None: contextlib.nullcontext(PagedPage()))
    return folder


def contact_page(step="My Information", button="Save and Continue"):
    return {"step": step, "button": button, "asks": [{**q("Email", "email", "email", id=f"{step}-email")}]}


def test_continue_goes_page_by_page_and_never_presses_submit(tmp_path, monkeypatch, capsys):
    pages = [contact_page("Autofill", "Continue"), contact_page(), contact_page("Review", "Submit")]
    paged_form(tmp_path, monkeypatch, pages)
    form.fill("7")
    out = capsys.readouterr().out
    assert Paged.at == 2  # Continue + Save and Continue pressed, Submit never
    assert out.count("pressed Next / Continue") == 2
    assert "stopped on this page: no Next / Continue here (Submit stays the user's)" in out
    assert "The 2 page(s) passed went to the employer's site" in out and "Nothing more is sent until" in out


def test_continue_off_or_unasked_presses_nothing(tmp_path, monkeypatch, capsys):
    for setting in (None, False):
        paged_form(tmp_path, monkeypatch, [contact_page(), contact_page("Next step")], setting=setting)
        form.fill("7")
        assert Paged.at == 0
        assert "pressed" not in capsys.readouterr().out


def test_continue_stops_on_a_page_holding_a_question_only_the_user_answers(tmp_path, monkeypatch, capsys):
    gender = {**q("Gender", "choice", required=False, options=["Female", "Male"], id="g")}
    pages = [contact_page(), {"step": "Voluntary Disclosures", "button": "Save and Continue", "asks": [gender]}]
    folder = paged_form(tmp_path, monkeypatch, pages)
    form.fill("7")
    out = capsys.readouterr().out
    assert Paged.at == 1  # passed My Information, stopped on the disclosure page without pressing on
    assert "  [optional] choice: Gender" in out and "stopped on this page: the user's to answer" in out
    from resume import tailor
    saved = questions.load(folder / tailor.JOB_DATA / questions.FILE)
    assert [x["id"] for x in saved["questions"]] == ["My Information-email", "g"]  # next page read + kept


def test_continue_stops_on_an_answer_that_didnt_take_or_the_pages_own_error(tmp_path, monkeypatch, capsys):
    paged_form(tmp_path, monkeypatch, [contact_page(), contact_page("Next step")])
    monkeypatch.setattr(Paged, "fill", classmethod(lambda cls, page, q, f: "FAIL box not found"))
    form.fill("7")
    assert Paged.at == 0 and "stopped on this page: 1 answer(s) didn't take" in capsys.readouterr().out
    monkeypatch.undo()
    paged_form(tmp_path, monkeypatch, [contact_page(), contact_page("Next step")])
    Paged.errors = ["The field Field of Study is required and must have a value."]
    monkeypatch.setattr(form, "MOVE_MS", 1000)
    form.fill("7")
    out = capsys.readouterr().out
    assert Paged.at == 0 and "stopped on this page: the page says: The field Field of Study is required" in out


def test_continue_presses_only_a_next_or_continue_label():
    page = PagedPage()
    for label, pressed in (("Next", True), ("Continue", True), ("Save and Continue", True), ("Save & Continue", True),
                           ("Submit", False), ("Review", False), ("Apply", False), ("Save and Submit", False),
                           ("Continue to Submit", False)):
        Paged.pages, Paged.at = [{"step": "A", "button": label, "asks": []}], 0
        assert (form.next_button(page, Paged) is not None) is pressed, label


def test_workday_start_and_experience_wait_for_their_own_step(monkeypatch):
    """The start choice re-clicked Apply on every later step: a 30 s FAIL that would stop every continue."""
    monkeypatch.setattr(workday, "inject", lambda page: None)
    monkeypatch.setattr(workday, "ids_on_page", lambda page: ["q-email"])
    monkeypatch.setattr(workday, "start", lambda page, choice: pytest.fail("Apply clicked on a later step"))
    monkeypatch.setattr(workday, "experience", lambda page, f: pytest.fail("work history typed on another step"))
    start = {"id": workday.START, "answer": "Apply Manually", "native": "start", "kind": "choice"}
    exp = {"id": workday.EXPERIENCE, "answer": "Yes", "native": "experience", "kind": "yesno"}
    assert workday.fill(None, start, None).startswith(questions.LATER)
    assert workday.fill(None, exp, None).startswith(questions.LATER)


def test_workday_list_shut_when_escape_leaves_it_open():
    """Inside a category Escape left How Did You Hear open over the next box: the heading's click shuts it."""
    clicked = []

    class Shown:
        first = property(lambda self: self)
        count = lambda self: 1
        click = lambda self: clicked.append("heading")

    class Keys:
        press = lambda self, key: clicked.append(key)

    class Page:
        keyboard = Keys()
        locator = lambda self, selector: Shown()
    workday.close_list(Page())
    assert clicked == ["Escape", "heading"]


def test_how_you_heard_defaults_to_the_employers_own_site():
    """Owner 2026-10-23: the employer's website is the default for everybody, named for review - over a
    saved "Job Boards" a list words differently (a Workday tenant's list: Careers Page > Company Website -
    Acme, Job Board > Indeed ...)."""
    title = "How Did You Hear About Us?"
    workday = questions.question("h", title, "choice", True, [
        "Campus", "Careers Page", "Careers Page > Company Website - Acme", "Job Board > Indeed", "Job Board > LinkedIn"])
    saved = [{"key": "how you heard", "question": "How did you hear about this job?", "answer": "Job Boards"}]
    got = questions.draft([workday], {}, saved=saved)[0]
    assert got["answer"] == "Careers Page > Company Website - Acme"
    assert got["source"].startswith(questions.LIKELY) and "name it to the user" in got["source"]
    plain = questions.question("h", title, "choice", False, ["LinkedIn", "Company website", "Referral"])
    assert questions.draft([plain], {})[0]["answer"] == "Company website"
    assert questions.draft([questions.question("h", title, "text", False)], {})[0]["answer"] == "Company website"
    # a list of job boards only: no guess - the user (or their saved answer) decides
    boards = questions.question("h", title, "choice", False, ["Indeed", "LinkedIn", "Glassdoor"])
    assert questions.draft([boards], {})[0]["answer"] is None
    # the category of the career-site options is not itself the employer's site
    tenant_h = questions.question("h", title, "choice", False, ["External Career Site Sources > Job Board",
                                                                "External Career Site Sources > LinkedIn"])
    assert questions.draft([tenant_h], {})[0]["answer"] is None


def test_a_saved_how_you_heard_pick_never_filled_into_a_list_not_read():
    """Another employer's wording ("... Company Website - <brand>") filled on Workday tenant P, whose list
    read as no options (2026-10-30): offered, never filled unseen."""
    saved = [{"key": "how you heard", "question": "How Did You Hear About Us?",
              "answer": "Careers Page > Company Website - Globex", "job": "Job 1", "on": "2026-10-23"}]
    unread = questions.question("source", "How Did You Hear About Us?", "choice", True, [])
    got = questions.draft([unread], {}, saved=saved)[0]
    assert got["answer"] is None and "offer saved answer" in got["source"]
    listed = questions.question("source", "How Did You Hear About Us?", "choice", True,
                                ["Careers Page > Company Website - Globex", "Job Board > Indeed"])
    assert questions.draft([listed], {}, saved=saved)[0]["answer"] == "Careers Page > Company Website - Globex"


# --- text-message opt-ins, optional boxes left blank on their word, pronouns, the employer's AI screening ---
# (owner 2026-10-26, a Workday tenant's My Information "SMS Opt-in", Pronoun menu and AI opt-out question)

def test_text_message_opt_in_left_unticked_once_they_said_never_and_the_page_goes_on():
    sms, terms = q("SMS Opt-in", "yesno", required=False), q("I agree to the terms and conditions", "yesno", required=False)
    asked = q("SMS Opt-in", "yesno", required=True)
    for setting in (None, True):  # not asked yet, or they decide each time: theirs on the page, as before
        (a,) = questions.draft([sms], CONTACT, config={"text_messages": setting})
        assert questions.SIGN_ON_PAGE in a["source"] and form.for_the_user(a)
    drafted = questions.draft([sms, terms, asked], CONTACT, config={"text_messages": False})
    assert [a["answer"] for a in drafted] == [None, None, None]
    assert drafted[0]["source"] == questions.TEXTS_OFF and not form.for_the_user(drafted[0])
    assert questions.SIGN_ON_PAGE in drafted[1]["source"] and form.for_the_user(drafted[1])  # terms: theirs
    assert questions.SIGN_ON_PAGE in drafted[2]["source"] and form.for_the_user(drafted[2])  # required texts: theirs
    assert not questions.on_page(drafted) and not questions.missing(drafted[:2])


def test_optional_box_left_blank_on_their_word_never_stops_the_page():
    left = {**q("Phone Extension", required=False), "answer": None, "source": questions.USER_SAID}
    assert not form.for_the_user(left)
    assert form.for_the_user({**left, "required": True})


PRONOUNS = ["He/Him", "She/Her", "They/Them", "He/they", "They/he", "All pronouns are used", "I prefer not to say"]


def test_saved_pronouns_filled_after_the_users_yes():
    menu = questions.question("p", "Pronoun", "choice", False, PRONOUNS)
    saved = {"pronouns": "He/Him", "fill_on_forms": True}
    (a,) = questions.draft([menu], {}, config={"self_identification": saved})
    assert a["answer"] == "He/Him" and questions.VOLUNTARY_SAVED in a["source"]
    longer = questions.question("p", "Pronouns", "choice", False, ["he / him / his", "she / her / hers"])
    assert questions.draft([longer], {}, config={"self_identification": saved})[0]["answer"] == "he / him / his"
    two_sets = questions.question("p", "Pronouns", "choice", False, ["He/him/his", "He/him/his, they/them/theirs"])
    assert questions.draft([two_sets], {}, config={"self_identification": saved})[0]["answer"] == "He/him/his"
    typed = questions.question("p", "Your pronouns", "text", False)
    assert questions.draft([typed], {}, config={"self_identification": {"pronouns": "they/them", "fill_on_forms": True}}
                           )[0]["answer"] == "they/them"
    (a,) = questions.draft([menu], {}, config={"self_identification": {**saved, "fill_on_forms": None}})
    assert a["answer"] is None and questions.YOURS in a["source"]  # not said yes yet: asked on the form
    assert questions.draft([menu], {}, config={"self_identification": {"fill_on_forms": True}})[0]["answer"] is None


# measured 2026-10-26, a Workday tenant's Application Questions, required
AI_SCREENING = ("At Acme, we use an AI feature that helps compare the experience and skills in your application to the "
                "minimum requirements in the job description, but it doesn't make any hiring decisions. A recruiter "
                "will always review your application.Would you like to opt out of this feature?Your answer won't "
                "affect your chances of being considered.")


def test_employer_ai_screening_opt_out_asked_in_the_chat_not_ai_help():
    asked = q(AI_SCREENING, "choice", options=["Yes, I want to opt out", "No, I do not want to opt out"])
    (a,) = questions.draft([asked], CONTACT)
    assert questions.never_draft(AI_SCREENING) == "opting out of the employer's AI screening"
    assert not questions.signs(AI_SCREENING) and form.ai_note([a]) == ""
    assert a["answer"] is None and questions.YOURS in a["source"]
    said = {**a, "answer": "No, I do not want to opt out", "source": questions.USER_SAID}
    form.refuse([said])  # their answer, typed by the filler


def test_fill_on_forms_ask_ignores_settings_keys_and_needs_a_saved_answer():
    asked = [q("Gender", "choice", options=["Male", "Female"])]
    ask = lambda selfid: form.fill_on_forms_ask({"self_identification": selfid}, asked)
    assert ask({"asked_at": "2026-12-22"}) is None  # a decline at setup saves no answer
    assert ask({"gender": "Male", "asked_at": "2026-12-22"})
    assert ask({"gender": "Male", "fill_on_forms": False}) is None
    assert ask({"gender": None}) is None
