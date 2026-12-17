"""Jobvite: link shapes, its tab among other employers' on one host, each page of the form read off a local
page (anonymised, rebuilt from the measured boxes - it doesn't load while writes are blocked), the file
boxes found by their place, the consent page + every signature left to the applicant, Jobgether's copies
resolved to the employer's own posting (apply/listing_copy.py)."""
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest

from apply import browser, form, listing_copy, questions, systems
from apply.systems import jobvite

FIXTURES = Path(__file__).parent / "fixtures" / "jobvite"
POSTING = "https://jobs.jobvite.com/acme/job/oAbCdEfG"
APPLY = POSTING + "/apply"


def test_links_match_and_open_the_apply_page():
    for url in (POSTING, POSTING + "?utm_source=freehire.me", APPLY, APPLY + "?__jvst=Job%20Board",
                "https://jobs.jobvite.com/careers/acme/job/oAbCdEfG", "http://jobs.jobvite.com/ACME/job/oAbCdEfG/"):
        assert systems.for_url(url) is jobvite, url
        assert jobvite.application_url(url) == APPLY
    for url in ("https://jobs.jobvite.com/careers/acme/jobs", "https://jobs.jobvite.com/acme/job",
                "https://jobs.jobvite.com.evil.example/acme/job/oAbCdEfG", "https://www.jobvite.com/acme/job/oAbCdEfG"):
        assert not jobvite.matches(url), url


def test_tab_is_this_employers_job_never_the_same_id_under_another_tenant():
    # one job id showed under a company and its parent (2026-12-17): the tenant tells them apart
    assert jobvite.on_tab(POSTING, APPLY + "?x=1")
    assert jobvite.on_tab(APPLY, POSTING)
    assert jobvite.on_tab(POSTING, POSTING + "/apply/page-2")  # the app may go deeper inside the job
    assert jobvite.on_tab(POSTING, "https://jobs.jobvite.com/careers/acme/job/oAbCdEfG/apply")
    assert not jobvite.on_tab(POSTING, "https://jobs.jobvite.com/beta/job/oAbCdEfG/apply")
    assert not jobvite.on_tab(POSTING, "https://jobs.jobvite.com/acme/job/oZzZzZzZ")
    assert not jobvite.on_tab(POSTING, "https://jobs.jobvite.com/acme/job/oAbCdEfGh")
    assert not jobvite.on_tab(POSTING, "https://example.com/acme/job/oAbCdEfG")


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
    """at(name) -> a page showing fixtures/jobvite/<name>.html; nothing reaches the network."""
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
        page.goto(f"https://acme.example/{name}.html")
        return page
    yield go
    assert set(asked) <= {"acme.example"}, asked
    context.close()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(jobvite, "READY_MS", 1500)


def test_consent_page_ends_the_read_with_its_step_by_heading_or_by_buttons(at, capsys):
    for name in ("consent", "consent-buttons"):  # a heading variant, and a page with no "Data Consent" heading
        with pytest.raises(SystemExit, match="data consent page first"):
            jobvite.read(at(name))
        assert "click I Accept (or I Decline) yourself" in capsys.readouterr().out
    assert jobvite.ids_on_page(at("consent")) == [] and jobvite.ids_on_page(at("consent-buttons")) == []
    assert questions.signs("I Accept") and questions.signs("I decline")


def test_application_page_questions(at):
    qs = jobvite.read(at("application"))
    by = {q["title"]: q for q in qs}
    assert {q["page"] for q in qs} == {"Personal Information"}  # named by its first heading
    assert by["Resume"]["kind"] == "file" and by["Resume"]["key"] == "resume" and by["Resume"]["required"]
    assert by["Cover letter"]["key"] == "cover_letter" and not by["Cover letter"]["required"]
    assert "File" not in by and "Type or paste your Resume here" not in by  # the portfolio box + paste boxes: the user's
    assert (by["First Name"]["key"], by["Last Name"]["key"], by["Email"]["key"], by["Phone"]["key"]) == \
        ("first_name", "last_name", "email", "phone")
    assert by["Phone"]["kind"] == "phone" and by["City"]["key"] == "city"
    assert by["Country"]["options"] == ["Canada", "United States"]
    permit = next(q for t, q in by.items() if t.startswith("Are you authorized"))
    assert permit["kind"] == "yesno" and permit["required"]
    assert "Attach LinkedIn profile" not in by


def test_file_boxes_follow_the_add_buttons_the_page_shows(at):
    qs = {q["title"]: q for q in jobvite.read(at("application-no-cover-letter"))}
    assert "Resume" in qs and "Cover letter" not in qs  # file-input-1 is the portfolio here
    assert jobvite.file_roles(["add cover letter", "add portfolio"]) == \
        {"file-input-0": ("Resume", "resume"), "file-input-1": ("Cover letter", "cover_letter"), "file-input-2": None}
    assert jobvite.file_roles(["add portfolio"]) == {"file-input-0": ("Resume", "resume"), "file-input-1": None}


def test_self_identification_page_signs_nothing(at, capsys):
    page = at("self-id")
    qs = jobvite.read(page)
    by = {(q["id"], q["title"]): q for q in qs}
    assert {q["page"] for q in qs} == {"Gender"}
    names = [q for q in qs if q["title"] in ("Your Name", "Full Name")]
    dates = [q for q in qs if q["kind"] == "date"]
    assert len(names) == 3 and len(dates) == 3  # both signature pairs, a name box with another title, a date box with another title
    assert all(q.get("on_page") for q in names + dates)
    out = capsys.readouterr().out
    assert out.count("answer 'Your Name' yourself (agreeing or signing)") == 2 and "answer 'Full Name' yourself" in out
    drafted = {a["id"]: a for a in questions.draft(qs, {"name": "Ada Lovelace"})}
    assert all(questions.blank(drafted[q["id"]]["answer"]) for q in names + dates + [by[next(k for k in by if k[1] == "Gender")]])
    for q in names + dates:
        assert jobvite.fill(page, q | {"answer": "Ada"}, None).startswith("ASK yours to do on the page")
        assert not jobvite.holds(page, q | {"answer": "Ada"})
    assert not any(page.eval_on_selector_all("input[type=text], input[type=date]", "es => es.map(e => e.value)"))


def test_a_later_page_is_named_by_its_own_heading_and_the_last_one_says_so(at):
    qs = jobvite.read(at("screening"))
    assert [(q["title"], q["key"], q["page"]) for q in qs] == \
        [("Please provide your LinkedIn profile link.", "linkedin", "Acme - US Screening Form")]
    assert not jobvite.more_pages(at("screening")) and jobvite.more_pages(at("application"))
    assert jobvite.NEXT_SENDS


def test_fill_every_kind_of_box_and_read_it_back(at, tmp_path):
    page = at("application")
    resume = tmp_path / "Ada_Lovelace_Resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    qs = {q["title"]: q for q in jobvite.read(page)}
    permit = next(q for t, q in qs.items() if t.startswith("Are you authorized"))
    answers = {"Resume": True, "First Name": "Ada", "Email": "test@example.com", "Phone": "555-0100",
               "Country": "United States", "How did you find out about this position?": "Company Website"}
    for title, answer in answers.items():
        q = qs[title] | {"answer": answer}
        assert jobvite.fill(page, q, str(resume)) == "ok", title
        assert jobvite.holds(page, q), title
    q = permit | {"answer": "Yes"}
    assert jobvite.fill(page, q, None) == "ok" and jobvite.holds(page, q)
    assert page.locator("#file-input-0").evaluate("e => e.files[0].name") == resume.name
    assert not page.locator("#file-input-1").evaluate("e => e.files.length")
    assert not jobvite.holds(page, qs["Email"] | {"answer": "other@example.com"})
    gone = {"id": '[id="jv-field-gone"]', "title": "Gone", "kind": "text", "answer": "x"}
    assert jobvite.fill(page, gone, None).startswith(questions.LATER)


def test_a_page_is_filled_by_the_shared_form_code(at, tmp_path):
    page = at("application")
    resume = tmp_path / "r.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    qs = jobvite.read(page)
    for q in qs:
        q["answer"] = {"file": True, "yesno": "Yes", "phone": "555-0100", "email": "test@example.com"}.get(
            q["kind"], q["options"][-1] if q["options"] else "Test")
    report, extra = form.fill_page(page, jobvite, qs, str(resume), str(resume))
    assert [(id, r) for id, r in report if r != "ok"] == [] and extra == []
    assert set(jobvite.ids_on_page(page)) >= {q["id"] for q in qs}


def test_a_file_answer_is_only_put_in_after_the_users_yes(at, tmp_path):
    page = at("application")
    resume = tmp_path / "r.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    q = next(q for q in jobvite.read(page) if q["title"] == "Resume")
    assert jobvite.fill(page, q | {"answer": None}, str(resume)).startswith("skipped")
    assert not page.locator("#file-input-0").evaluate("e => e.files.length")


def test_ids_on_page_lists_the_file_boxes_and_the_hidden_radios_not_the_paste_boxes(at):
    ids = jobvite.ids_on_page(at("application"))
    assert '[id="file-input-0"]' in ids and '[id="jv-field-yAaaAfw1"]' in ids
    assert any("yGggAfw7" in i for i in ids)
    assert not any("paste-resume" in i or "edit-resume" in i for i in ids)


def test_ready_waits_for_a_visible_box_or_a_label_even_when_a_radio_comes_first(at):
    page = at("radio-first")
    page.locator(jobvite.READY).first.wait_for(timeout=2000)
    assert form.closed(page, jobvite, POSTING) is None
    assert page.locator(jobvite.READY).count() >= 8


def test_no_boxes_yet_says_so(chrome):
    page = chrome.new_page()
    page.set_content("<html><body><p>Loading</p></body></html>")
    with pytest.raises(SystemExit, match="shows no boxes yet"):
        jobvite.read(page)
    page.close()


def test_a_tab_sent_to_the_job_list_is_a_closed_posting(at):
    page = at("application")
    page.goto("https://acme.example/application.html?error=404")
    assert jobvite.gone(page, POSTING).startswith("Jobvite no longer has this job")
    assert form.closed(page, jobvite, POSTING).startswith("Jobvite no longer has this job")
    with pytest.raises(SystemExit, match="no longer has this job"):
        jobvite.read(page)


class Tab:
    def __init__(self, url, boxes=0):
        self.url, self.boxes, self.went = url, boxes, []

    def locator(self, selector):
        return type("L", (), {"count": lambda _: self.boxes})()

    def goto(self, url, wait_until=None):
        self.went.append(url)


def test_recover_goes_from_the_posting_page_to_the_apply_page_only_when_no_box_shows():
    tab = Tab(POSTING)
    jobvite.recover(tab, POSTING)
    assert tab.went == [APPLY]
    for already in (Tab(POSTING, boxes=3), Tab(APPLY), Tab(POSTING + "?error=404")):
        jobvite.recover(already, POSTING)
        assert already.went == []


def posting_page(monkeypatch, status=303, location="", error=None):
    asked = []

    def get(url, **kw):
        asked.append((url, kw.get("follow_redirects")))
        if error:
            raise error
        return httpx.Response(status, headers={"location": location}, request=httpx.Request("GET", url))
    monkeypatch.setattr(jobvite.httpx, "get", get)
    return asked


def test_closed_reads_where_the_apply_page_redirects(monkeypatch):
    asked = posting_page(monkeypatch, 303, "https://jobs.jobvite.com/careers/acme/jobs?error=404")
    assert jobvite.closed(POSTING).startswith("Jobvite no longer has this job")
    assert asked == [(APPLY, False)]
    posting_page(monkeypatch, 200)
    assert jobvite.closed(POSTING) is None
    posting_page(monkeypatch, 302, "https://jobs.jobvite.com/acme/job/oAbCdEfG/apply?x=1")
    assert jobvite.closed(POSTING) is None
    posting_page(monkeypatch, error=httpx.ConnectError("down"))
    assert jobvite.closed(POSTING).startswith("can't tell")


# --- Jobgether's copy -> the employer's own Jobvite posting (apply/listing_copy.py) ---

TEXT = ("<p>The Role: we are looking for a widget engineer to build the assembly line software that moves boxes "
        "between stations, from the conveyor controller to the dashboard the floor team reads every morning.</p>")
JOBGETHER = "<p>This is a fully remote job, the offer is available from: Ohio (USA), Texas (USA)</p> <p>Description Position at Acme</p>" + TEXT
OFFER = "https://jobgether.com/offer/0123456789abcdef01234567-widget-engineer-ii?utm_source=freehire.me"
TITLE = "Widget Engineer II"
BASE = "https://api.example"


def rows(*found):
    class Reply:
        def json(self):
            return {"data": list(found)}
    return lambda url, params=None, timeout=None: Reply()


def passes_to(location, asked=None):
    def head(url, follow_redirects=None, timeout=None):
        if asked is not None:
            asked.append((url, follow_redirects))
        where = location[url] if isinstance(location, dict) else location
        return httpx.Response(302 if where else 404, headers={"location": where or ""}, request=httpx.Request("HEAD", url))
    return head


def mine(n="x", **more):
    return {"source": "jobvite", "title": TITLE, "description": TEXT, "url": "", "company": "Acme",
            "apply_url": f"{BASE}/go/{n}?src=web"} | more


def copy_row(**more):
    return {"source": "jobgether", "title": TITLE, "description": JOBGETHER, "url": OFFER, "company": "Wrong Co"} | more


def test_jobgether_copy_resolves_by_title_and_text_never_by_its_company_name():
    assert listing_copy.matches(OFFER) and systems.for_url(OFFER) is None
    assert listing_copy.matches("https://jobgether.com/en/offer/0123456789abcdef01234567-widget-engineer-ii")
    assert "jobgether" in listing_copy.TITLED and "jobgether" in listing_copy.SOURCES
    # the job search's rows carry no `url`: the pass-through is asked header-only
    other = mine("y", description="<p>Another employer, same title, a different set of words about a different job.</p>")
    asked = []
    got = listing_copy.resolve(JOBGETHER, BASE, get=rows(copy_row(), other, mine()), title=TITLE,
                               head=passes_to(POSTING + "?utm_source=freehire.me", asked))
    assert got == (POSTING, "Acme") and asked == [(f"{BASE}/go/x?src=web", False)]
    # the same posting only on a board no filler handles (Indeed): not asked, not resolved
    asked.clear()
    assert listing_copy.apply_link(JOBGETHER, BASE, get=rows(mine(source="indeed")), title=TITLE,
                                   head=passes_to("https://www.indeed.com/viewjob?jk=1", asked)) is None and asked == []
    # a pass-through that leads nowhere: not resolved, never a traceback
    assert listing_copy.apply_link(JOBGETHER, BASE, get=rows(mine()), title=TITLE, head=passes_to("")) is None


def test_a_pass_through_on_another_host_is_never_asked():
    asked = []
    row = mine(apply_url="https://elsewhere.example/go/x")
    assert listing_copy.apply_link(JOBGETHER, BASE, get=rows(row), title=TITLE, head=passes_to(POSTING, asked)) is None
    assert asked == []


def test_at_most_follows_pass_through_asks_per_copy():
    many = [mine(str(n)) for n in range(listing_copy.FOLLOWS + 4)]
    asked = []
    assert listing_copy.apply_link(JOBGETHER, BASE, get=rows(*many), title=TITLE, head=passes_to("", asked)) is None
    assert len(asked) == listing_copy.FOLLOWS


def test_two_different_links_at_the_same_overlap_need_a_place_to_tell_them_apart():
    a, b = mine("a", location="Columbus, Ohio"), mine("b", location="Austin, Texas")
    links = {f"{BASE}/go/a?src=web": "https://jobs.jobvite.com/acme/job/oAAAAAAA", f"{BASE}/go/b?src=web": "https://jobs.jobvite.com/acme/job/oBBBBBBB"}
    head = passes_to(links)
    assert listing_copy.apply_link(JOBGETHER, BASE, get=rows(a, b), title=TITLE, head=head) is None  # Ohio and Texas both named
    only_ohio = JOBGETHER.replace("Ohio (USA), Texas (USA)", "Ohio (USA)")
    assert listing_copy.apply_link(only_ohio, BASE, get=rows(a, b), title=TITLE, head=head) == "https://jobs.jobvite.com/acme/job/oAAAAAAA"
    nowhere = JOBGETHER.replace("Ohio (USA), Texas (USA)", "United States")
    assert listing_copy.apply_link(nowhere, BASE, get=rows(a, b), title=TITLE, head=head) is None
    same = {k: "https://jobs.jobvite.com/acme/job/oAAAAAAA" for k in links}  # two rows, one link: no tie
    assert listing_copy.apply_link(nowhere, BASE, get=rows(a, b), title=TITLE, head=passes_to(same)) is not None


def test_a_short_description_is_never_the_same_posting():
    short = "<p>Widget engineer wanted, remote.</p>"
    assert listing_copy.overlap(short, short) == 0.0
    assert listing_copy.apply_link(short, BASE, get=rows(mine(description=short)), title=TITLE, head=passes_to(POSTING)) is None
    assert listing_copy.overlap(TEXT, TEXT) == 1.0


@pytest.mark.parametrize("first", [
    "<p>This is a fully remote job, the offer is available from: United States</p>",
    "<p>This is a fully remote job, the offer is available from: Ohio (USA), Texas (USA), District of Columbia (USA)</p>",
    "<div><p><strong>This is a fully remote job, the offer is available from: Puerto Rico</strong></p></div>",
    "This is a fully remote job, the offer is available from: Alberta, Canada",
])
def test_the_whole_availability_line_is_dropped_before_the_text_is_compared(first):
    assert listing_copy.words(first + TEXT) == listing_copy.words(TEXT)
    assert listing_copy.overlap(first + TEXT, TEXT) == 1.0


def test_places_from_the_availability_line():
    assert listing_copy.places(JOBGETHER) == ["ohio", "texas"]
    assert listing_copy.places("<p>This is a fully remote job, the offer is available from: United States</p>") == []
    assert listing_copy.places(TEXT) == []


def test_jobgether_without_a_copy_says_the_steps_not_unsupported():
    said = listing_copy.own_form(OFFER)
    assert said and "Jobgether" in said and "not supported" not in said and "jobs.py open --outside" in said
    assert listing_copy.own_form("https://jobgether.com/es/offer/0123456789abcdef01234567-x")
