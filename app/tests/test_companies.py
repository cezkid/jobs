from datetime import datetime, timedelta, timezone

import httpx
import pytest

import asks
import companies
import store
from conftest import make_job

BASE = "https://api.test"
NOW = datetime(2026, 10, 3, 12, tzinfo=timezone.utc)


def stamp(days: int) -> str:
    return (NOW - timedelta(days=days)).strftime(store.ISO)


def client(answers: dict, asked: list | None = None) -> httpx.Client:
    def handler(request):
        slug = request.url.path.rsplit("/", 1)[-1]
        if asked is not None:
            asked.append(slug)
        got = answers.get(slug, 404)
        if isinstance(got, Exception):
            raise got
        if isinstance(got, int):
            return httpx.Response(got)
        return httpx.Response(200, json={"data": {"company": {"company_info": {"website": got}}}})
    return httpx.Client(transport=httpx.MockTransport(handler))


def listed(conn, *slugs):
    store.upsert(conn, [make_job(f"j-{s}", company=s.title(), company_slug=s) for s in slugs], stamp(0))


def cached(conn, slug):
    found = conn.execute("SELECT website, fetched_at FROM companies WHERE slug = ?", (slug,)).fetchone()
    return tuple(found) if found else None


# a company's website shows on Today after one morning check, from its job search record
def test_website_stored_once_answered(conn):
    listed(conn, "notion")
    assert companies.refresh(conn, client({"notion": "https://notion.so"}), BASE, NOW) == 1
    assert cached(conn, "notion") == ("https://notion.so", stamp(0))


# the job search asked about each company once a month, not at every check
def test_fresh_answer_not_asked_again_old_one_is(conn):
    listed(conn, "notion", "figma")
    conn.execute("INSERT INTO companies VALUES ('notion', 'https://notion.so', ?, 0, 0)", (stamp(5),))
    conn.execute("INSERT INTO companies VALUES ('figma', NULL, ?, 0, 0)", (stamp(31),))
    asked = []
    companies.refresh(conn, client({"figma": "https://figma.com"}, asked), BASE, NOW)
    assert asked == ["figma"]
    assert cached(conn, "figma")[0] == "https://figma.com"


# no record on the job search = a web search link, and not asked again for a month
def test_no_record_stored_as_none(conn):
    listed(conn, "muse")
    companies.refresh(conn, client({}), BASE, NOW)
    assert cached(conn, "muse") == (None, stamp(0))


# a hiccup at the job search doesn't leave a company without its website for a month
@pytest.mark.parametrize("failure", [500, httpx.ConnectError("down")])
def test_failed_request_retried_next_check(conn, failure):
    listed(conn, "notion")
    assert companies.refresh(conn, client({"notion": failure}), BASE, NOW) == 0
    assert cached(conn, "notion") is None
    assert companies.due(conn, NOW) == ["notion"]


# a website value the browser shouldn't open never becomes a link on Today
@pytest.mark.parametrize("bad", ["javascript:alert(1)", "ftp://x.test", "https://x.test/a b",
                                 'https://x.test/"onclick', "notion.so", "", None])
def test_unsafe_website_dropped(conn, bad):
    listed(conn, "notion")
    companies.refresh(conn, client({"notion": bad}), BASE, NOW)
    assert cached(conn, "notion") == (None, stamp(0))


# a long job list asks politely: a small batch per check, the rest next time
def test_batch_per_check(conn):
    listed(conn, *[f"c{i:02}" for i in range(5)])
    asked = []
    companies.refresh(conn, client({}, asked), BASE, NOW, limit=3)
    assert len(asked) == 3 and len(companies.due(conn, NOW)) == 2


# a 429 or a run of timeouts stops the lookup: the rest wait for the next check, never past the run limit
@pytest.mark.parametrize("failure, most", [(429, asks.WORKERS), (httpx.ReadTimeout("slow"), 2 * asks.WORKERS - 1)])
def test_rate_limit_or_timeouts_stop_asking(conn, failure, most):
    listed(conn, *[f"c{i:02}" for i in range(40)])
    asked = []
    assert companies.refresh(conn, client({f"c{i:02}": failure for i in range(40)}, asked), BASE, NOW) == 0
    assert len(asked) <= most and len(companies.due(conn, NOW)) == 40


# a new list's top employers are looked up first: their jobs came in with the newest fetch
def test_newest_fetched_employer_asked_first(conn):
    store.upsert(conn, [make_job("j-old", company="Old", company_slug="zeta")], stamp(3))
    store.upsert(conn, [make_job("j-new", company="New", company_slug="alpha2")], stamp(0))
    store.upsert(conn, [make_job("j-new2", company="New2", company_slug="beta")], stamp(0))
    assert companies.due(conn, NOW) == ["alpha2", "beta", "zeta"]


# a company without a website on record shows as plain words: no web search, no link from its id
def test_link_none_without_a_website(conn):
    listed(conn, "sample")
    assert companies.link(conn, {"company": "Sample & Co", "company_slug": "sample"}) is None
    assert companies.link(conn, {"company": ""}) is None


# live: the job search still answers with a website for a well-known company (Notion, 2026-10-03)
@pytest.mark.live
def test_live_companies_endpoint_has_a_website():
    with httpx.Client(timeout=30) as c:
        site, nonprofit, staffing = companies.ask(c, "https://freehire.me/api/v1", "notion", asks.Budget())
    assert site and site.startswith("http"), site
    assert nonprofit is False and staffing is False


# live: the record still calls a well-known charity a nonprofit (American Red Cross, 2026-10-09)
@pytest.mark.live
def test_live_companies_endpoint_names_a_nonprofit():
    with httpx.Client(timeout=30) as c:
        _, nonprofit, _ = companies.ask(c, "https://freehire.me/api/v1", "american-red-cross", asks.Budget())
    assert nonprofit


# the record's own word: organization_type Non-Profit or industry nonprofit; anything else isn't one
@pytest.mark.parametrize("record, expected", [
    ({"organization_type": "Non-Profit"}, True), ({"industries": ["healthcare", "nonprofit"]}, True),
    ({"organization_type": "Private", "industries": ["saas"]}, False), ({}, False), ({"industries": None}, False)])
def test_nonprofit_read_off_the_record(record, expected):
    assert companies.nonprofit(record) is expected


# a company looked up before the nonprofit column existed is asked once more, then stored either way
def test_company_cached_before_nonprofit_column_is_asked_again(conn):
    listed(conn, "redcross", "notion")
    conn.execute("INSERT INTO companies (slug, website, fetched_at) VALUES ('redcross', NULL, ?)", (stamp(2),))
    conn.execute("INSERT INTO companies VALUES ('notion', 'https://notion.so', ?, 0, 0)", (stamp(2),))
    asked = []

    def handler(request):
        asked.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"data": {"company": {"organization_type": "Non-Profit", "company_info": {}}}})
    companies.refresh(conn, httpx.Client(transport=httpx.MockTransport(handler)), BASE, NOW)
    assert asked == ["redcross"]
    assert conn.execute("SELECT nonprofit FROM companies WHERE slug = 'redcross'").fetchone()[0] == 1
    assert {j["public_slug"]: j["company_nonprofit"] for j in store.all_jobs(conn)} == {"j-redcross": 1, "j-notion": 0}


# live: the record still calls a staffing firm one (System One, 2026-10-13)
@pytest.mark.live
def test_live_companies_endpoint_names_a_staffing_firm():
    with httpx.Client(timeout=30) as c:
        _, _, staffing = companies.ask(c, "https://freehire.me/api/v1", "system-one", asks.Budget())
    assert staffing


# outstaff on the record = a staffing firm, unless it's a government contractor or names an industry
# of its own (Peraton, CACI: defense; Tekni-Plex: packaging) - those employ the people they hire
@pytest.mark.parametrize("record, expected", [
    ({"company_types": ["outstaff"]}, True), ({"company_types": ["outsource", "outstaff"], "industries": ["it-services"]}, True),
    ({"company_types": ["agency", "outstaff"], "industries": ["recruitment"]}, True),
    ({"company_types": ["government", "outsource", "outstaff"], "industries": ["defense"]}, False),
    ({"company_types": ["inhouse", "outstaff", "product"], "industries": ["healthcare"]}, False),
    ({"company_types": ["agency", "product"]}, False), ({}, False), ({"company_types": None, "industries": None}, False)])
def test_staffing_read_off_the_record(record, expected):
    assert companies.staffing(record) is expected


# the record's staffing word is kept with the company, and a company asked before it existed is asked again
def test_staffing_stored_and_asked_for_once(conn):
    listed(conn, "systemone", "notion")
    conn.execute("INSERT INTO companies (slug, website, fetched_at, nonprofit) VALUES ('systemone', NULL, ?, 0)", (stamp(2),))
    conn.execute("INSERT INTO companies VALUES ('notion', 'https://notion.so', ?, 0, 0)", (stamp(2),))
    asked = []

    def handler(request):
        asked.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, json={"data": {"company": {"company_types": ["outstaff"], "company_info": {}}}})
    companies.refresh(conn, httpx.Client(transport=httpx.MockTransport(handler)), BASE, NOW)
    assert asked == ["systemone"]
    assert conn.execute("SELECT staffing FROM companies WHERE slug = 'systemone'").fetchone()[0] == 1
    assert {j["company_slug"]: j["company_staffing"] for j in store.all_jobs(conn)} == {"systemone": 1, "notion": 0}
