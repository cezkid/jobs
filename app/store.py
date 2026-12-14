import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ISO = "%Y-%m-%dT%H:%M:%SZ"

JSON_COLS = {"cities", "countries", "regions", "skills", "collections", "enrichment", "reality"}

# Normalized row shape; every ingest path emits exactly these keys.
COLS = (
    "public_slug", "tier", "title", "company", "company_slug", "url", "source", "location",
    "cities", "countries", "regions", "work_mode", "skills", "collections",
    "employment_type", "seniority", "category",
    "salary_min", "salary_max", "salary_currency", "salary_period",
    "posted_at", "created_at", "last_seen_at", "closed_at",
    "description", "enrichment", "reality", "requires_clearance",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    public_slug TEXT PRIMARY KEY,
    tier TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT,
    company_slug TEXT,
    url TEXT NOT NULL,
    source TEXT,
    location TEXT,
    cities TEXT,
    countries TEXT,
    regions TEXT,
    work_mode TEXT,
    skills TEXT,
    collections TEXT,
    employment_type TEXT,
    seniority TEXT,
    category TEXT,
    salary_min INTEGER,
    salary_max INTEGER,
    salary_currency TEXT,
    salary_period TEXT,
    posted_at TEXT,
    created_at TEXT,
    last_seen_at TEXT,
    closed_at TEXT,
    description TEXT,
    enrichment TEXT,
    reality TEXT,
    requires_clearance INTEGER,
    first_fetched_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    -- last time the job search was asked about it by listing id (freehire.recheck)
    checked_at TEXT,
    link_asked_at TEXT
);
CREATE INDEX IF NOT EXISTS jobs_tier_posted ON jobs (tier, posted_at);
CREATE TABLE IF NOT EXISTS seen (
    public_slug TEXT PRIMARY KEY,
    alerted_at TEXT NOT NULL
);
-- where each job the user acts on stands (status.py). A new record is keyed by its posting link (`link_key`:
-- tracking tags aside), not slug: jobs pasted in + jobs applied outside Job Finder have no jobs row
CREATE TABLE IF NOT EXISTS applications (
    key TEXT PRIMARY KEY,
    url TEXT,
    company TEXT,
    title TEXT,
    public_slug TEXT,
    state TEXT NOT NULL,
    state_at TEXT NOT NULL,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS application_log (
    key TEXT NOT NULL,
    state TEXT NOT NULL,
    at TEXT NOT NULL
);
-- the job's score when its resume was made / when it was sent (to learn later whether higher scores
-- hear back more); NULL scores = pasted job, none to give. state = resume_made | applied
CREATE TABLE IF NOT EXISTS score_snapshots (
    key TEXT NOT NULL,
    state TEXT NOT NULL,
    at TEXT NOT NULL,
    match REAL,
    title_fit REAL,
    total REAL
);
-- last time the chat asked "did you send it?" about a job (status.to_ask): never twice in 3 days
CREATE TABLE IF NOT EXISTS asked (
    key TEXT PRIMARY KEY,
    at TEXT NOT NULL
);
-- company website from the job search's company record (companies.py); website NULL = none on
-- record. Asked at the job check, never at click time. nonprofit: 1 = the record calls it one
-- (organization_type Non-Profit or industry nonprofit), 0 = it doesn't, NULL = not asked yet;
-- staffing the same for a staffing firm (companies.staffing)
CREATE TABLE IF NOT EXISTS companies (
    slug TEXT PRIMARY KEY,
    website TEXT,
    fetched_at TEXT NOT NULL,
    nonprofit INTEGER,
    staffing INTEGER
);
-- job number the user sees in chat, email, Today page: given the first time a job is shown,
-- never changed or reused (AUTOINCREMENT). key = slug, or the applications key of a job w/o one
CREATE TABLE IF NOT EXISTS numbers (
    num INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    at TEXT NOT NULL
);
"""
# "12", "#12", "job 12" -> 12
NUMBER = re.compile(r"(?:job\s*)?#?\s*(\d+)", re.I)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(ISO)


def link_key(url: str | None) -> str:
    """A posting link as both its copies read: the job search tags every link it serves
    utm_source=freehire.me (1431 of 1431 stored rows, 2026-09-30), a link copied from the
    employer's page has none. Scheme + host lowercased, utm_* params + trailing slash dropped;
    other params + the fragment kept - some job ids live there (#/jobs/123). Not a link -> as is."""
    text = (url or "").strip()
    parts = urlsplit(text)
    if not parts.scheme or not parts.netloc:
        return text
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_")])
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), query, parts.fragment))


def connect(path: Path | str) -> sqlite3.Connection:
    # another chat or the morning check may be writing: wait for it instead of "database is locked"
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.create_function("link_key", 1, link_key, deterministic=True)
    add_columns(conn)
    merge_link_copies(conn)
    merge_listing_copies(conn)
    return conn


# stages before anything was sent: a record past these outranks one still here, whatever its date
NOT_SENT = ("saved", "resume_made")
# a slug names one listing only when the list holds it: a pasted posting's slug is its company + title
LISTED = "public_slug IN (SELECT public_slug FROM jobs)"
LINK_KEY_FIRST = "key LIKE 'outside:%', added_at, key"


def fold(conn: sqlite3.Connection, old: sqlite3.Row, new: str) -> None:
    """Record `old` into the record keyed `new`: the status further along wins, each table's rows move with it."""
    kept = conn.execute("SELECT * FROM applications WHERE key = ?", (new,)).fetchone()
    conn.execute("DELETE FROM applications WHERE key = ?", (old["key"],))
    winner = max((r for r in (old, kept) if r), key=lambda r: (r["state"] not in NOT_SENT, r["state_at"]))
    urls = [r["url"] for r in (old, kept) if r and r["url"]]
    conn.execute("INSERT OR REPLACE INTO applications VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (new, next((u for u in urls if link_key(u) == new), urls[0] if urls else None),
                  winner["company"], winner["title"],
                  old["public_slug"] or (kept and kept["public_slug"]), winner["state"], winner["state_at"],
                  min(r["added_at"] for r in (old, kept) if r)))
    for table in ("application_log", "score_snapshots"):
        conn.execute(f"UPDATE {table} SET key = ? WHERE key = ?", (new, old["key"]))
    conn.execute("INSERT INTO asked SELECT ?, at FROM asked WHERE key = ? ON CONFLICT (key) DO UPDATE SET"
                 " at = MAX(at, excluded.at)", (new, old["key"]))
    conn.execute("DELETE FROM asked WHERE key = ?", (old["key"],))


def merge_listing_copies(conn: sqlite3.Connection) -> None:
    """Records of one job on the list under two keys -> one, under the key that is a link when one is (a record
    found by `status.record_key` keeps the key it has). Runs at connect: reads only, once none is left."""
    def left() -> list[str]:
        return [r[0] for r in conn.execute(f"SELECT public_slug FROM applications WHERE {LISTED}"
                                           " GROUP BY public_slug HAVING COUNT(*) > 1")]
    if not left():
        return
    with conn:
        conn.execute("BEGIN IMMEDIATE")  # another chat may be merging: read what it left, not what it merged
        for slug in left():
            keep, *rest = conn.execute(f"SELECT * FROM applications WHERE public_slug = ? ORDER BY {LINK_KEY_FIRST}",
                                       (slug,)).fetchall()
            for old in rest:
                fold(conn, old, keep["key"])


def merge_link_copies(conn: sqlite3.Connection) -> None:
    """Records keyed by a link as it was written -> keyed by `link_key`, copies of one job merged into one. Runs at
    connect: reads only, once none is left. Each table's rows move with it, so history, the "did you send it?" pause
    and the job's number are kept."""
    def left() -> tuple[list, list]:
        nums = {r["key"]: r["num"] for r in conn.execute("SELECT key, num FROM numbers WHERE key LIKE 'http%'")}
        return ([r for r in conn.execute("SELECT * FROM applications") if link_key(r["key"]) != r["key"]],
                # a tagged key whose bare link holds a lower number is done: it stays, naming the job by its own link
                [k for k, n in nums.items() if (c := link_key(k)) != k and nums.get(c, n + 1) > n])
    if left() == ([], []):
        return
    with conn:
        conn.execute("BEGIN IMMEDIATE")  # another chat may be merging: read what it left, not what it merged
        stale, numbers = left()
        for old in stale:
            fold(conn, old, link_key(old["key"]))
        for old in numbers:
            new = link_key(old)
            if not conn.execute("UPDATE numbers SET key = ? WHERE key = ? AND NOT EXISTS"
                                " (SELECT 1 FROM numbers WHERE key = ?)", (new, old, new)).rowcount:
                # both numbered: the lower stays the job's; the other keeps naming it through its own link
                low, high = sorted(conn.execute("SELECT num FROM numbers WHERE key IN (?, ?)", (old, new)).fetchall(), key=lambda r: r[0])
                conn.execute("UPDATE numbers SET key = ? WHERE num = ?", ("\0swap", low[0]))
                conn.execute("UPDATE numbers SET key = ? WHERE num = ?", (old, high[0]))
                conn.execute("UPDATE numbers SET key = ? WHERE num = ?", (new, low[0]))


def add_columns(conn: sqlite3.Connection) -> None:
    """Columns newer than a user's database: CREATE TABLE IF NOT EXISTS never adds them."""
    for table, col, kind in (("jobs", "requires_clearance", "INTEGER"), ("companies", "nonprofit", "INTEGER"),
                             ("companies", "staffing", "INTEGER"), ("jobs", "checked_at", "TEXT"),
                             ("jobs", "link_asked_at", "TEXT")):
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
            except sqlite3.OperationalError:  # another chat added it a moment ago
                pass


def jobs_by_link(conn: sqlite3.Connection, url: str | None) -> sqlite3.Row | None:
    """The listed job a link names, tracking tags aside. Several rows can share one link (one
    apply page for every city): an open one first, then the newest fetched."""
    if not url:
        return None
    return conn.execute("SELECT * FROM jobs WHERE link_key(url) = ? ORDER BY closed_at IS NOT NULL, fetched_at DESC",
                        (link_key(url),)).fetchone()


def job_by_slug(conn: sqlite3.Connection, slug: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM jobs WHERE public_slug = ?", (slug,)).fetchone()


def _encode(row: dict, col: str):
    value = row.get(col)
    return json.dumps(value) if col in JSON_COLS and value is not None else value


def _decode(row: sqlite3.Row) -> dict:
    job = dict(row)
    for col in JSON_COLS:
        if job.get(col) is not None:
            job[col] = json.loads(job[col])
    return job


def upsert(conn: sqlite3.Connection, rows: list[dict], now: str) -> None:
    cols = COLS + ("first_fetched_at", "fetched_at")
    # a blank link never replaces a known one: the job search stopped sending `url` (blank on 100 of 100
    # rows, 2026-11-25) and every refetched row lost the link it had (312 of 6,701 on one list)
    updates = ", ".join("url = CASE WHEN excluded.url = '' THEN jobs.url ELSE excluded.url END" if c == "url"
                        else f"{c} = excluded.{c}" for c in COLS[1:] + ("fetched_at",))
    sql = (
        f"INSERT INTO jobs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT (public_slug) DO UPDATE SET {updates}"
    )
    conn.executemany(sql, [[_encode(r, c) for c in COLS] + [now, now] for r in rows])


def close_missing(
    conn: sqlite3.Connection, tier: str, fetched_slugs: set[str], posted_since: str | None, now: str
) -> int:
    # Rows posted before fetch window never return => only in-window absence means closed.
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS fetched (slug TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM fetched")
    conn.executemany("INSERT OR IGNORE INTO fetched VALUES (?)", [(s,) for s in fetched_slugs])
    cur = conn.execute(
        "UPDATE jobs SET closed_at = ? WHERE tier = ? AND closed_at IS NULL"
        " AND (? IS NULL OR posted_at >= ?)"
        " AND public_slug NOT IN (SELECT slug FROM fetched)",
        (now, tier, posted_since, posted_since),
    )
    return cur.rowcount


# closed this long => removed, unless the user acted on it; its number + seen row stay, so the
# number is never given again and a job that reopens is never announced twice
DROP_CLOSED_DAYS = 30


def drop_closed(conn: sqlite3.Connection, before: str) -> int:
    """Removes jobs closed before `before` the user never acted on: no status, no application step,
    no interview ask, no score kept. Owner 2026-10-27: 1,444 of 1,462 closed rows never acted on."""
    cur = conn.execute(
        "DELETE FROM jobs WHERE closed_at IS NOT NULL AND closed_at < ?"
        " AND public_slug NOT IN (SELECT public_slug FROM applications WHERE public_slug IS NOT NULL)"
        " AND public_slug NOT IN (SELECT key FROM applications)"
        " AND public_slug NOT IN (SELECT key FROM application_log)"
        " AND public_slug NOT IN (SELECT key FROM asked)"
        " AND public_slug NOT IN (SELECT key FROM score_snapshots)", (before,))
    return cur.rowcount


def all_jobs(conn: sqlite3.Connection, include_closed: bool = False) -> list[dict]:
    sql = ("SELECT jobs.*, seen.alerted_at, companies.nonprofit AS company_nonprofit,"
           " companies.staffing AS company_staffing,"
           " jobs.public_slug IN (SELECT public_slug FROM applications) AS acting FROM jobs"
           " LEFT JOIN seen USING (public_slug) LEFT JOIN companies ON companies.slug = jobs.company_slug")
    if not include_closed:
        sql += " WHERE closed_at IS NULL"
    return [_decode(r) for r in conn.execute(sql)]


def unseen_open(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM jobs WHERE closed_at IS NULL"
        " AND public_slug NOT IN (SELECT public_slug FROM seen)"
    )
    return [_decode(r) for r in rows]


def mark_seen(conn: sqlite3.Connection, slugs: list[str], now: str) -> None:
    conn.executemany("INSERT OR IGNORE INTO seen VALUES (?, ?)", [(s, now) for s in slugs])


def number(conn: sqlite3.Connection, key: str, *copies: str) -> int:
    """Job's number, given on first sight. Stored => every chat, the email + Today page read the
    same one. copies = other postings of the same job (rank.collapse duplicates): if one was
    shown before, its number stays the job's number."""
    keys = [key, *copies]
    known = conn.execute(f"SELECT MIN(num) FROM numbers WHERE key IN ({', '.join('?' * len(keys))})", keys).fetchone()[0]
    if known is not None:
        return known
    conn.execute("INSERT OR IGNORE INTO numbers (key, at) VALUES (?, ?)", (key, utc_now()))
    return conn.execute("SELECT num FROM numbers WHERE key = ?", (key,)).fetchone()[0]


def numbered(conn: sqlite3.Connection, jobs: list[dict]) -> list[dict]:
    """Sets `num` on each row about to be shown, in shown order => a first list reads 1, 2, 3."""
    with conn:
        for j in jobs:
            j["num"] = number(conn, j["public_slug"], *j.get("duplicates") or [])
    return jobs


def key_for(conn: sqlite3.Connection, ref: str) -> str:
    """Job number ("12", "#12", "job 12") -> its slug (or applications key); anything else as is."""
    m = NUMBER.fullmatch(ref.strip())
    if not m:
        return ref
    row = conn.execute("SELECT key FROM numbers WHERE num = ?", (int(m[1]),)).fetchone()
    if row is None:
        raise LookupError(f"job {m[1]}: no job has that number")
    return row["key"]
