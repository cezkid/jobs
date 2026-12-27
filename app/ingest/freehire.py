import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

import httpx

import asks
import cfg
import companies
import paytext
import store
from text import plain_line

API_OFFSET_CEILING = 10000
# same filters + rows as /jobs/search, description whole (5,855 chars vs 986 per row, 2026-10-09; same
# speed): the pay range + "About us" sit at the end, past the ~1,000 chars /jobs/search keeps - pay in
# the first 1,000 on 71 of 1,000 HR-titled rows, in the whole text on 279 (paytext)
SEARCH = "/agent/jobs/search"
# posted_at compared against local clock; margin keeps window-edge rows from false close
WINDOW_EDGE_MARGIN = timedelta(hours=1)
# Older listed jobs asked about one by one (recheck), and the limit job + company records share:
# why + measurements in app/docs/jobs/freehire.md#rate-limit
RECHECK_DAYS = 2
RECHECK_BATCH = 150
RECORD_ASKS = 250
# Jobs sent without their own link, asked of the pass-through /go/ link (links): app/docs/jobs/freehire.md
# "url blank". No link there -> asked again after LINK_RETRY_DAYS, so dead ones never crowd out new rows
LINK_BATCH = 300
LINK_RETRY_DAYS = 2


def query_params(params: dict) -> dict:
    out = {k: ",".join(v) if isinstance(v, list) else v for k, v in params.items()}
    if out.get("q"):
        out["q"] = phrase(out["q"])
    return out


def phrase(words: str) -> str:
    """Title words as one exact phrase. Unquoted (2026-10-01): "nurse" also matched "Nursery ..."
    titles (35 of the first 100), "staff accountant" matched any title w/ either word (12,818,
    mostly Staff ... Engineer)."""
    words = words.strip()
    return words if len(words) > 1 and words[0] == words[-1] == '"' else f'"{words}"'


def ignored(body: dict) -> list[str]:
    """Filters the job search did not understand. It answers them with every job, never an error
    (2026-09-30: bogus_param=1 -> 798,143 US rows, meta.ignored_params [{"param": "bogus_param"}])."""
    return [p.get("param", "?") if isinstance(p, dict) else str(p)
            for p in (body.get("meta") or {}).get("ignored_params") or []]


def understood(body: dict) -> dict:
    """Stop before a misspelled filter floods the list w/ the whole catalogue."""
    if bad := ignored(body):
        total = (body.get("meta") or {}).get("total")
        raise SystemExit(f"search settings name a filter the job search doesn't know ({', '.join(bad)}) - it "
                         f"answered with every job{f' ({total:,})' if total else ''}. Nothing saved.")
    return body


def fetch_pass(client: httpx.Client, base: str, params: dict, page_limit: int) -> tuple[list[dict], bool]:
    """Rows + whether the API ceiling cut the pass short (rows past it were never seen)."""
    rows, offset = [], 0
    while True:
        limit = min(page_limit, API_OFFSET_CEILING - offset)
        resp = client.get(f"{base}{SEARCH}", params={**query_params(params), "limit": limit, "offset": offset})
        if resp.status_code == 429:  # rows past here unseen, as past the ceiling: nothing closed for it
            print("warning: job search rate limit hit, rest of this search next check", file=sys.stderr)
            return rows, True
        resp.raise_for_status()
        body = understood(resp.json())
        rows += body["data"]
        offset += limit
        total = body["meta"]["total"]
        if total > API_OFFSET_CEILING:
            print(f"warning: total {total} exceeds API offset ceiling, truncated", file=sys.stderr)
        if not body["data"] or offset >= min(total, API_OFFSET_CEILING):
            return rows, total > API_OFFSET_CEILING


def pay(raw: dict) -> dict:
    """Pay fields: the range the posting states in its own words (paytext), else the job search's
    own field. The words win when both are there: of 38 HR-titled rows where they differed
    (2026-10-09), the field was a stale or other band on every one read by hand ($22k-32k on a
    posting saying $80,000-$82,000)."""
    e = raw.get("enrichment") or {}
    if said := paytext.stated(raw.get("description")):
        return {"salary_min": said[0], "salary_max": said[1], "salary_currency": "USD", "salary_period": said[2]}
    currency = e.get("salary_currency")
    return {"salary_min": e.get("salary_min"), "salary_max": e.get("salary_max"),
            "salary_currency": currency.upper() if currency else None, "salary_period": e.get("salary_period")}


# pay or hours said in a title ("Server Assistant - $20.25/hr", "$24.65*/HR - Shift Manager", "36 hrs./wk."):
# the job search matches its "hr" to a title search for HR - 184 of the 1,000 newest US "HR" titles,
# 2026-10-09 ("Payroll/HR Specialist" keeps its HR: no number before it)
# ("2027 HR Intern" keeps it: a year is no rate or shift length)
HOURS_IN_TITLE = re.compile(r"(?:\$\s?\d[\d.,]*|\b\d{1,3}(?:\.\d+)?)\s*[*+]?\s*(?:/|per|an?)?\s*(?:hrs?|hours?)\b\.?", re.I)


# a job board's tag on the end of the title, not the employer's words: "Software Developer III with Security
# Clearance" (adzuna). 814 of the 5,347 US titles a "security" search found in 30 days, 2026-10-09 - 734 of
# them not security work - and 379 of the 745 a "security engineer" search added; the job search's own
# clearance flag was on 279 of the 814
CLEARANCE_TAG = re.compile(r"\s*[-–,]?\s*with (?:a |an )?(?:active )?security clearance\s*$", re.I)


def pay_word_only(title: str, params: dict) -> bool:
    """A title search's word found in this title only as a pay or hours unit, or in a job board's
    "with Security Clearance" tag - not the job searched for."""
    q = (params.get("q") or "").strip('" ').lower().split()
    found = lambda text, w: re.search(rf"(?<!\w){re.escape(w)}", text, re.I)
    stripped = CLEARANCE_TAG.sub(" ", HOURS_IN_TITLE.sub(" ", title))
    return any(found(title, w) and not found(stripped, w) for w in q)


def plain_or_blank(value: str | None) -> str | None:
    """plain_line; a blank value stays as sent: None and "" both mean none."""
    return plain_line(value) if value else value


def normalize(raw: dict, tier: str) -> dict:
    e = raw.get("enrichment") or {}
    title = plain_line(raw["title"])
    return {
        "public_slug": raw["public_slug"],
        "tier": tier,
        "title": title,
        "company": plain_line(raw.get("company")),
        "company_slug": raw.get("company_slug"),
        "url": raw.get("url") or "",  # blank since 2026-11-23: links() asks for it
        "source": raw.get("source"),
        "location": plain_or_blank(raw.get("location")),
        "cities": raw.get("cities") or [],
        "countries": raw.get("countries") or [],
        "regions": raw.get("regions") or [],
        "work_mode": raw.get("work_mode"),
        "skills": raw.get("skills") or [],
        "collections": raw.get("collections") or [],
        "employment_type": e.get("employment_type"),
        "seniority": e.get("seniority"),
        "category": e.get("category"),
        **pay(raw),
        "posted_at": raw.get("posted_at"),
        "created_at": raw.get("created_at"),
        "last_seen_at": raw.get("last_seen_at"),
        "closed_at": raw.get("closed_at"),
        "description": raw.get("description"),
        "enrichment": e,
        "reality": raw.get("reality") or {},
        # true or absent, never false: absent = no clearance wording found, not "none needed"
        # ... or the board's own title tag says one is needed (535 of 814 tagged rows lacked the flag)
        "requires_clearance": True if raw.get("requires_clearance") or CLEARANCE_TAG.search(title) else None,
    }


def windows(params: dict, window: dict) -> list[int]:
    """Days to try in order: pass's own or default start, then each wider step."""
    start = params.get("posted_within_days", window["days"])
    return [start] + [d for d in window["widen_to"] if d > start]


def fetch_widening(client: httpx.Client, base: str, params: dict, page_limit: int, window: dict) -> tuple[list[dict], bool, int]:
    """Narrowest window returning min_jobs rows, else the widest. Rows, truncated, days used."""
    for days in windows(params, window):
        rows, truncated = fetch_pass(client, base, {**params, "posted_within_days": days}, page_limit)
        if len(rows) >= window["min_jobs"]:
            break
    return rows, truncated, days


def posted_since(params: dict, now: datetime) -> str | None:
    days = params.get("posted_within_days")
    if days is None:
        return None
    return (now - timedelta(days=days) + WINDOW_EDGE_MARGIN).strftime(store.ISO)


def run(config: dict, conn, client: httpx.Client) -> dict[str, dict]:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime(store.ISO)
    api = config["api"]
    summary = {}
    passes = config["passes"]
    # passes fetched at once (network is the whole wait); db writes stay on this thread, in order
    with ThreadPoolExecutor(max_workers=len(passes) or 1) as pool:
        fetched = list(pool.map(
            lambda p: fetch_widening(client, api["base"], p["params"], api["page_limit"], config["window"]), passes))
    tiers = {}
    for p, (raw, truncated, days) in zip(passes, fetched):
        rows = [normalize(r, p["tier"]) for r in raw if not pay_word_only(r["title"], p["params"])]
        with conn:
            store.upsert(conn, rows, now)
        t = tiers.setdefault(p["tier"], {"slugs": set(), "truncated": False, "days": []})
        t["slugs"] |= {r["public_slug"] for r in rows}
        t["truncated"] |= truncated
        t["days"].append(days)
    # a tier filled by several passes (an internship search: one per tag) closes only what none of
    # them returned, inside the window all of them fetched. Closed per pass, the second closed every
    # row only the first found - 40 of 214 open internships on one fresh check (2026-10-08).
    # A truncated pass never saw rows past the ceiling => absence proves nothing
    for tier, t in tiers.items():
        with conn:
            closed = 0 if t["truncated"] else store.close_missing(
                conn, tier, t["slugs"], posted_since({"posted_within_days": min(t["days"])}, now_dt), now)
        summary[tier] = {"fetched": len(t["slugs"]), "closed": closed, "truncated": t["truncated"], "days": max(t["days"])}
    return summary


def recheck_due(conn, fetch_started: str, now: datetime, limit: int = RECHECK_BATCH) -> list[str]:
    """Open rows no fetch since `fetch_started` returned, not asked in RECHECK_DAYS: never asked first,
    most recently seen of them first (still near the top of the list), then longest since asked."""
    asked = (now - timedelta(days=RECHECK_DAYS)).strftime(store.ISO)
    return [r[0] for r in conn.execute(
        "SELECT public_slug FROM jobs WHERE closed_at IS NULL AND fetched_at < ?"
        " AND (checked_at IS NULL OR checked_at < ?)"
        " ORDER BY COALESCE(checked_at, ''), fetched_at DESC LIMIT ?", (fetch_started, asked, limit))]


def listed_open(client: httpx.Client, base: str, slug: str, budget: asks.Budget) -> bool | None:
    """The job search's word on one listed job, by its listing id - nothing about the user, never
    the employer's page (as status.ask_job_search). False = marked closed, or gone (404); True =
    open; None = no answer, asked again next check."""
    try:
        resp = client.get(f"{base}/jobs/{quote(slug, safe='')}")
    except httpx.TimeoutException:
        budget.timed_out()
        return None
    except httpx.HTTPError:
        return None
    budget.answered()
    if resp.status_code == 429:
        budget.stop("rate limit")
        return None
    if resp.status_code == 404:
        return False
    try:
        resp.raise_for_status()
        data = resp.json().get("data")
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    return not data.get("closed_at") if isinstance(data, dict) else None


def recheck(conn, client: httpx.Client, base: str, fetch_started: str, now: datetime | None = None,
            budget: asks.Budget | None = None) -> tuple[int, int]:
    """Closes listed jobs the job search says are closed or gone. (asked, closed)."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime(store.ISO)
    slugs = recheck_due(conn, fetch_started, now)
    budget = budget or asks.Budget()
    answers = asks.ask_all(lambda slug: listed_open(client, base, slug, budget), slugs, budget)
    asked = [(stamp, s) for s, ok in zip(slugs, answers) if ok is not None]
    gone = [(stamp, s) for s, ok in zip(slugs, answers) if ok is False]
    with conn:
        conn.executemany("UPDATE jobs SET checked_at = ? WHERE public_slug = ?", asked)
        conn.executemany("UPDATE jobs SET closed_at = ? WHERE public_slug = ? AND closed_at IS NULL", gone)
    return len(asked), len(gone)


def drop_long_closed(conn) -> int:
    """Jobs closed DROP_CLOSED_DAYS ago the user never acted on (store.drop_closed)."""
    before = (datetime.now(timezone.utc) - timedelta(days=store.DROP_CLOSED_DAYS)).strftime(store.ISO)
    with conn:
        return store.drop_closed(conn, before)


def links_due(conn, now: datetime, limit: int = LINK_BATCH) -> list[str]:
    """Open rows with no link, not asked in LINK_RETRY_DAYS: newest fetch first, then newest posted
    (a fetch stamps all its rows alike)."""
    asked = (now - timedelta(days=LINK_RETRY_DAYS)).strftime(store.ISO)
    return [r[0] for r in conn.execute(
        "SELECT public_slug FROM jobs WHERE closed_at IS NULL AND url = ''"
        " AND (link_asked_at IS NULL OR link_asked_at < ?)"
        " ORDER BY fetched_at DESC, COALESCE(posted_at, '') DESC LIMIT ?", (asked, limit))]


def own_link(client: httpx.Client, base: str, slug: str, budget: asks.Budget) -> str | None:
    """Where the job search's pass-through link for one listed job leads: the employer's own posting.
    Header-only, the redirect read and never followed. '' = no link there; None = no answer (429,
    network), asked again next check."""
    try:
        resp = client.head(f"{base}/go/{quote(slug, safe='')}", follow_redirects=False)
    except (httpx.InvalidURL, httpx.RemoteProtocolError):  # a Location httpx can't read: none we would store
        return ""
    except httpx.TimeoutException:
        budget.timed_out()
        return None
    except httpx.HTTPError:
        return None
    budget.answered()
    if resp.status_code == 429:
        budget.stop("rate limit")
        return None
    to = companies.website(resp.headers.get("location")) if resp.status_code in (301, 302, 303, 307, 308) else None
    if not to or urlsplit(to).hostname == urlsplit(base).hostname:
        return ""
    return to


def links(conn, client: httpx.Client, base: str, now: datetime | None = None,
          budget: asks.Budget | None = None) -> tuple[int, int]:
    """Fills the link of listed jobs that came without one. (asked, found)."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime(store.ISO)
    slugs = links_due(conn, now)
    budget = budget or asks.Budget()
    answers = asks.ask_all(lambda slug: own_link(client, base, slug, budget), slugs, budget)
    got = [(stamp, url, s) for s, url in zip(slugs, answers) if url is not None]
    with conn:
        conn.executemany("UPDATE jobs SET link_asked_at = ?, url = ? WHERE public_slug = ? AND url = ''", got)
    return len(got), sum(1 for _, url, _ in got if url)


# names copied from the job search: a listed job's row + its record. A record with no listing holds the user's
# own words, and its key is built from them (status.outside_key) - never rewritten
STORED_NAMES = (("jobs", "public_slug", ("title", "company", "location"), "1"),
                ("applications", "key", ("company", "title"), store.LISTED))


def decode_stored(conn) -> int:
    """Rows stored with an HTML entity in a name ("JPMorgan Chase &amp; Co.") -> plain_line of it; how many rows."""
    fixed = set()
    for table, key, cols, which in STORED_NAMES:
        for col in cols:
            held = conn.execute(f"SELECT {key}, {col} FROM {table} WHERE {col} LIKE '%&%;%' AND {which}").fetchall()
            changed = [(plain, r[key], r[col]) for r in held if (plain := plain_line(r[col])) != r[col]]
            with conn:  # only the value read: another chat's newer one stays
                conn.executemany(f"UPDATE {table} SET {col} = ? WHERE {key} = ? AND {col} = ?", changed)
            fixed |= {(table, r[1]) for r in changed}
    return len(fixed)


def after_fetch(conn, client: httpx.Client, base: str, fetch_started: str, budget: asks.Budget) -> None:
    """Stored names + links first: the alert and the Today page read them. Company records next, before the older
    jobs: they take the record asks the recheck leaves (RECORD_ASKS). A step that fails is logged, the next one runs."""
    now = datetime.now(timezone.utc)
    company_asks = RECORD_ASKS - len(recheck_due(conn, fetch_started, now))
    steps = (("stored names", "{0} repaired", lambda: (decode_stored(conn),)),
             ("job links", "{1} of {0} found", lambda: links(conn, client, base, now, budget)),
             ("company websites", "{0} looked up",
              lambda: (companies.refresh(conn, client, base, now, company_asks, budget),)),
             ("older jobs", "{0} asked, {1} closed", lambda: recheck(conn, client, base, fetch_started, now, budget)),
             ("long closed jobs", "{0} removed", lambda: (drop_long_closed(conn),)))
    for name, line, step in steps:
        try:
            counts = step()
            if any(counts):
                print(f"{name}: {line.format(*counts)}")
        except Exception as exc:  # noqa: BLE001 - never stops the job check
            print(f"{name}: skipped ({exc})", file=sys.stderr)
    if budget.stopped_by:
        print(f"asks stopped early ({budget.stopped_by}): the rest wait for the next check")


def check(config: dict, conn, client: httpx.Client) -> None:
    """One job check: fetch, then the asks after it. fetch_started is taken before the fetch, else
    recheck_due counts every row fetched now as not returned."""
    budget, fetch_started = asks.Budget(), store.utc_now()
    for tier, s in run(config, conn, client).items():
        print(f"{tier}: fetched {s['fetched']} ({s['days']} days), closed {s['closed']}" + (" (cut short)" if s["truncated"] else ""))
    after_fetch(conn, client, config["api"]["base"], fetch_started, budget)


def main() -> None:
    ap = argparse.ArgumentParser(description="Poll freehire API into SQLite")
    ap.add_argument("--db", help="override config db path")
    args = ap.parse_args()
    config = cfg.load()
    conn = store.connect(args.db or cfg.db_path(config))
    try:
        with httpx.Client(timeout=config["api"]["timeout_s"]) as client:
            check(config, conn, client)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
