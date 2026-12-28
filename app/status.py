import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

import cfg
import locks
import store
from resume import report, tailor

# state -> what the user reads. Order = the path a job usually takes
STATES = {
    "saved": "Saved",
    "resume_made": "Resume made",
    "applied": "Applied",
    "heard_back": "Heard back",
    "interview": "Interview",
    "no": "They said no",
    "offer": "Offer",
    "not_sending": "Not sending",
    "closed": "Closed",
}
# what happens to an application w/o changing where it stands: logged beside the states, never one
EVENTS = {"followed_up": "Followed up", "filled": "Application filled"}
LINK_LINE = "- Link: "
# resume made this many days ago -> asked "did you send it?" at chat start; untouched this long
# -> drops out of Waiting on you
ASK_AFTER_DAYS, QUIET_AFTER_DAYS = 3, 14
# still being worked on => worth asking "is it still open?"; no / offer / not sending / closed are done
IN_PROGRESS = ("saved", "resume_made", "applied", "heard_back", "interview")
# status -> its job folder's place under My Jobs. Same pipeline job-search trackers use (to apply,
# applied, interviewing, closed) - convention, not a measured rule. Numbered => every file list
# (VS Code, Finder, Explorer, a browser's upload box) shows the stages in this order
STAGES = {
    "saved": "1 To apply", "resume_made": "1 To apply",
    "applied": "2 Applied",
    "heard_back": "3 Heard back", "interview": "3 Heard back", "offer": "3 Heard back",
    "no": "4 Closed", "not_sending": "4 Closed", "closed": "4 Closed",
}
# stage folders under names since changed: removed once empty (a job inside is filed out first,
# never deleted); a stray Finder .DS_Store doesn't count as content
RETIRED_STAGES = ("1 To send", "2 Sent")


def retire_stages(jobs_dir: Path) -> list[Path]:
    gone = []
    for name in RETIRED_STAGES:
        d = jobs_dir / name
        if not d.is_dir() or any(c.name != ".DS_Store" for c in d.iterdir()):
            continue
        try:
            (d / ".DS_Store").unlink(missing_ok=True)
            d.rmdir()
            gone.append(d)
        except OSError:  # something appeared or is open: left for next time
            pass
    return gone


def state_key(word: str) -> str:
    """'resume made', 'Heard-back', 'not_sending' -> key; the AI passes the user's own words."""
    key = "_".join(word.casefold().replace("-", " ").replace("_", " ").split())
    by_label = {"_".join(label.casefold().split()): k for k, label in STATES.items()}
    if key in STATES:
        return key
    if key in by_label:
        return by_label[key]
    raise ValueError(f"{word}: not a status; use one of {', '.join(STATES)}")


def outside_key(company: str, title: str) -> str:
    return "outside:" + " ".join(company.casefold().split()) + "|" + " ".join(title.casefold().split())


def job_key(url: str | None, company: str, title: str) -> str:
    """The key a new record gets (`record_key` finds an existing one first): a link keys as both its copies read
    (`store.link_key`), the job search's tagged link and the employer's bare one alike."""
    return store.link_key(url) if url and url.strip() else outside_key(company, title)


def _same(a: str | None, b: str | None) -> bool:
    return " ".join((a or "").casefold().split()) == " ".join((b or "").casefold().split())


def folder_link(text: str) -> str | None:
    for line in text.splitlines():
        if line.startswith(LINK_LINE):
            return line[len(LINK_LINE):].strip() or None
    return None


def folder(job_dir: Path) -> dict | None:
    """One job folder, read only: its job file names the job, Check before sending.md the link +
    whether the resume passed (resume made; a failed check is still saved). No readable job file
    => not a job folder (a stray note, a half-copied folder): never counted, numbered or moved."""
    jd = tailor.read_jd(job_dir)
    if jd is None:
        return None
    check, saved = job_dir / tailor.CHECK_FILE, job_dir / tailor.JOB_DATA / "jd.json"
    try:
        text = check.read_text(encoding="utf-8") if check.exists() else ""
        made = report.ready(text)
        at = datetime.fromtimestamp((check if made else saved).stat().st_mtime, timezone.utc).strftime(store.ISO)
        link = folder_link(text)
    except OSError:  # moved or deleted while being read
        return None
    return {
        "dir": job_dir, "url": link or jd.get("url") or None,
        "company": jd.get("company") or "", "title": jd.get("title") or "", "public_slug": jd.get("public_slug"),
        "state": "resume_made" if made else "saved", "at": at,
    }


def folders(jobs_dir: Path) -> list[dict]:
    return [f for d in tailor.job_dirs(jobs_dir) if (f := folder(d))]


def record_key(conn, job: dict) -> str:
    """The key of this job's record. A job on the list is found by its listing, since its link can arrive after
    the record (two records for one job, measured 2026-12-14); a pasted slug is no listing: company + title only."""
    row = job.get("public_slug") and conn.execute(
        f"SELECT key FROM applications WHERE public_slug = ? AND {store.LISTED} ORDER BY {store.LINK_KEY_FIRST}",
        (job["public_slug"],)).fetchone()
    return row["key"] if row else job_key(job["url"], job["company"] or "", job["title"] or "")


def _log(conn, key: str, state: str, at: str) -> None:
    conn.execute("INSERT INTO application_log VALUES (?, ?, ?)", (key, state, at))


def log_event(conn, key: str, event: str, at: str) -> None:
    _log(conn, key, event, at)
    conn.commit()


def last_event(conn, key: str, event: str, since: str) -> str | None:
    """Latest `event` for this job at or after `since` (its current stage's date)."""
    return conn.execute("SELECT MAX(at) FROM application_log WHERE key = ? AND state = ? AND at >= ?",
                        (key, event, since)).fetchone()[0]


def history(conn, key: str) -> list[tuple[str, str]]:
    """(day, what) newest first: states + logged events, repeats dropped, a same-day Saved just
    before Resume made folded into it (one step to the user)."""
    out: list[tuple[str, str]] = []
    for state, at in conn.execute("SELECT state, at FROM application_log WHERE key = ? ORDER BY at", (key,)):
        what = STATES.get(state) or EVENTS.get(state) or state
        if out and out[-1][1] == what:
            continue
        if out and out[-1] == (at[:10], STATES["saved"]) and state == "resume_made":
            out.pop()
        out.append((at[:10], what))
    return out[::-1]


def _record(conn, f: dict, at: str) -> bool:
    """New job -> its folder's state; saved -> resume made. A status already recorded (applied,
    not sending ...) is never overridden."""
    key = record_key(conn, f)
    row = conn.execute("SELECT state, url FROM applications WHERE key = ?", (key,)).fetchone()
    if row is None:
        conn.execute("INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (key, f["url"], f["company"], f["title"], f["public_slug"], f["state"], at, at))
        _log(conn, key, f["state"], at)
        return True
    if f["url"] and not row["url"]:  # the folder learned its link after the record was made
        conn.execute("UPDATE applications SET url = ? WHERE key = ?", (f["url"], key))
    if row["state"] == "saved" and f["state"] == "resume_made":
        conn.execute("UPDATE applications SET state = ?, state_at = ? WHERE key = ?", (f["state"], at, key))
        _log(conn, key, f["state"], at)
    return False


def backfill(conn, jobs_dir: Path) -> int:
    """Job folder w/ a resume = resume made; folder still being tailored = saved."""
    added = sum(_record(conn, f, f["at"]) for f in folders(jobs_dir))
    conn.commit()
    return added


def record_filled(conn, job_dir: Path, at: str) -> int | None:
    """An application filled for this job (`apply`, `apply-form fill`): the next chat asks "did you
    send it?" at once, not 3 days on - users click Submit on the page and never come back to the
    chat to say so (the question waited on that). Job number back for the ask line; None = not a
    job folder."""
    f = folder(job_dir)
    if f is None:
        return None
    _record(conn, f, at)
    key = record_key(conn, f)
    log_event(conn, key, "filled", at)
    return numbered(conn, [dict(f, key=key)])[0]["num"]


def filled(job_dir: Path, config: dict) -> None:
    """Fill commands' last line: the job recorded as filled + the ask, put in this reply. Asked
    only once the user said they were done, it never came for most - they click Submit and leave."""
    num = None
    try:  # never stops the fill: the ask still goes, w/ the number its folder name carries
        conn = store.connect(cfg.db_path(config))
        try:
            num = record_filled(conn, job_dir, store.utc_now())
        finally:
            conn.close()
    except Exception:
        pass
    if num is None and (lead := job_dir.name.split(" - ")[0]).isdigit():
        num = int(lead)
    if num is not None:
        print(f"last, in the same reply as the handover (never wait for them to say they're done): ONE clickable"
              f" 'Did you send it?' naming Job {num} - Sent -> status set {num} applied, Not yet -> nothing,"
              f" Not sending -> status set {num} not_sending")


def snapshot(conn, key: str, state: str, at: str, scores: dict | None) -> None:
    """Keep the job's score at this moment; no scores (pasted job) = NULLs. Caller commits."""
    s = scores or {}
    conn.execute("INSERT INTO score_snapshots VALUES (?, ?, ?, ?, ?, ?)",
                 (key, state, at, s.get("match"), s.get("title_fit"), s.get("total")))


def scores_of(config: dict, job: dict, now=None, conn=None) -> dict | None:
    """match / title fit / total of one listed job, scored from its jobs-table row (best.score);
    None for a pasted job (no row) or no data."""
    if not job.get("public_slug") or conn is None:
        return None
    try:
        import best
        row = next((j for j in store.all_jobs(conn, True) if j["public_slug"] == job["public_slug"]), None)
        if row is None:
            return None
        job = row
        now = now or datetime.now(timezone.utc)
        row = best.score([job], config, now, best.resume_facts(config, now.date()))[0]
        return {"match": row["best_parts"]["match"], "title_fit": row["best_parts"]["title"], "total": row["best"]}
    except Exception:
        return None


def record_made(conn, job_dir: Path, at: str, scores: dict | None = None) -> None:
    """`tailor check` passed => resume made, w/o the user saying so. `scores` = the caller's."""
    f = folder(job_dir)
    if f and f["state"] == "resume_made":
        _record(conn, f, at)
        snapshot(conn, record_key(conn, f), "resume_made", at, scores)
        conn.commit()


class NotFound(LookupError):
    pass


def _from_jobs_row(row) -> dict:
    return {"url": row["url"], "company": row["company"] or "", "title": row["title"], "public_slug": row["public_slug"]}


def _from_folder(f: dict) -> dict:
    return {k: f[k] for k in ("url", "company", "title", "public_slug")}


def resolve(conn, jobs_dir: Path, job: str | None = None, company: str | None = None,
            title: str | None = None, url: str | None = None) -> dict:
    """Job number, listed job (slug or link), pasted posting (its link, slug or job folder name),
    or a job applied outside Job Finder (company + title, link optional) -> key, url, company, title."""
    found = None
    try:
        job = job and store.key_for(conn, job)
    except LookupError as e:
        raise NotFound(str(e)) from None
    if job and job.startswith(("http://", "https://")):
        url = job
    elif job:
        row = conn.execute("SELECT * FROM jobs WHERE public_slug = ?", (job,)).fetchone()
        found = _from_jobs_row(row) if row else next(
            (_from_folder(f) for f in folders(jobs_dir) if job in (f["public_slug"], f["dir"].name)), None)
        if found is None:
            found = next((dict(r) for r in conn.execute("SELECT * FROM applications") if _same(r["key"], job)), None)
        if found is None:
            raise NotFound(f"{job}: no such job on your list or in your job folders")
    if found is None and url:
        url, want = url.strip(), store.link_key(url)
        row = conn.execute("SELECT * FROM applications WHERE link_key(key) = ? OR link_key(url) = ?", (want, want)).fetchone()
        jobs_row = store.jobs_by_link(conn, url)
        folder = next((f for f in folders(jobs_dir) if f["url"] and store.link_key(f["url"]) == want), None)
        found = (dict(row) if row else _from_jobs_row(jobs_row) if jobs_row
                 else _from_folder(folder) if folder else None)
    if found is None and company and title:
        row = next((r for r in conn.execute("SELECT * FROM applications")
                    if _same(r["company"], company) and _same(r["title"], title)), None)
        listed = [r for r in conn.execute("SELECT * FROM jobs WHERE closed_at IS NULL")
                  if _same(r["company"], company) and _same(r["title"], title)]
        folder = next((f for f in folders(jobs_dir) if _same(f["company"], company) and _same(f["title"], title)), None)
        found = (dict(row) if row else _from_jobs_row(listed[0]) if len(listed) == 1
                 else _from_folder(folder) if folder
                 else {"url": url or None, "company": company.strip(), "title": title.strip(), "public_slug": None})
    if found is None:
        raise NotFound("name the job: its link, or company + title" if not url
                       else f"{url}: not a job on your list or in your job folders - add company + title")
    found = {k: found.get(k) for k in ("url", "company", "title", "public_slug")}
    found["key"] = record_key(conn, found)
    return found


def set_state(conn, job: dict, state: str, at: str, scores: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET"
        " state = excluded.state, state_at = excluded.state_at,"
        " url = COALESCE(applications.url, excluded.url),"
        " public_slug = COALESCE(applications.public_slug, excluded.public_slug)",
        (job["key"], job["url"], job["company"], job["title"], job["public_slug"], state, at, at))
    _log(conn, job["key"], state, at)
    if state == "applied":
        snapshot(conn, job["key"], state, at, scores)
    conn.commit()


def undo(conn, key: str, state: str) -> None:
    """Today's Undo: the last state recorded taken back - its log line dropped, the one before
    restored w/ its own date (history + "sent so far" as if never clicked). Only while `state`
    still holds => never takes back a later change from a chat. None before => no status again."""
    row = get(conn, key)
    marks = ",".join("?" * len(STATES))
    last = conn.execute(f"SELECT rowid, state, at FROM application_log WHERE key = ? AND state IN ({marks})"
                        " ORDER BY rowid DESC LIMIT 2", (key, *STATES)).fetchall()
    if not row or row["state"] != state or not last or last[0]["state"] != state:
        raise ValueError(f"nothing to undo: this job isn't marked {STATES.get(state, state).lower()} now")
    conn.execute("DELETE FROM application_log WHERE rowid = ?", (last[0]["rowid"],))
    if len(last) > 1:
        conn.execute("UPDATE applications SET state = ?, state_at = ? WHERE key = ?", (last[1]["state"], last[1]["at"], key))
    else:
        conn.execute("DELETE FROM applications WHERE key = ?", (key,))
    conn.commit()


def get(conn, key: str) -> dict | None:
    row = conn.execute("SELECT * FROM applications WHERE key = ?", (key,)).fetchone()
    return dict(row) if row else None


def all_statuses(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM applications ORDER BY state_at DESC")]


def numbered(conn, rows: list[dict]) -> list[dict]:
    """Same number the job had on the list; a job w/o a slug (applied outside) gets its own."""
    with conn:
        for r in rows:
            r["num"] = store.number(conn, r["public_slug"] or r["key"])
    return rows


def line(row: dict) -> str:
    name = " - ".join(x for x in (row["company"], row["title"]) if x)
    return f"#{row['num']:<4} {STATES[row['state']]:13} {row['state_at'][:10]}  {name}  {row['url'] or '(no link)'}"


def _days(since: str, now: str) -> float:
    return (datetime.strptime(now, store.ISO) - datetime.strptime(since, store.ISO)).total_seconds() / 86400


def posting_closed(conn, row: dict) -> str | None:
    """Day the job search dropped this job's posting; None while listed, or never on the list."""
    job = (row.get("public_slug") and conn.execute(
        "SELECT closed_at FROM jobs WHERE public_slug = ?", (row["public_slug"],)).fetchone()) \
        or store.jobs_by_link(conn, row.get("url"))
    return _day(job["closed_at"]) if job and job["closed_at"] else None


def _made(conn, now: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM applications WHERE state = 'resume_made' ORDER BY state_at")
    return [dict(r) for r in rows if _days(r["state_at"], now) < QUIET_AFTER_DAYS]


def waiting(conn, now: str) -> list[dict]:
    """Resume made, not sent yet, posting still listed, oldest first. Untouched 14+ days -> drops
    out quietly: kept, never deleted, never asked about again. A posting gone from the job
    search is no longer waiting on the user: to_ask settles it once instead."""
    return [r for r in _made(conn, now) if not posting_closed(conn, r)]


def _filled(conn, now: str) -> list[dict]:
    """Not marked sent, application filled since its stage began and not asked about since -
    oldest fill first. Its own 14 days: a fill is new news even on an old resume."""
    out = []
    for r in conn.execute("SELECT * FROM applications WHERE state IN ('saved', 'resume_made')"):
        at = last_event(conn, r["key"], "filled", r["state_at"])
        asked = conn.execute("SELECT at FROM asked WHERE key = ?", (r["key"],)).fetchone()
        if at and _days(at, now) < QUIET_AFTER_DAYS and not (asked and asked["at"] >= at):
            out.append(dict(r, filled_at=at))
    return sorted(out, key=lambda r: r["filled_at"])


def to_ask(conn, now: str) -> dict | None:
    """The one job to ask 'did you send it?' about at chat start: an application filled and not
    asked about since (`filled_at` set) first, else the oldest resume made 3+ days ago, unless it
    was asked in the last 3 days. One job, never a stack; the ask is recorded here, so a second
    chat opened the same day asks nothing. Posting gone from the job search -> `closed_since`
    set: asked whether it went before it closed."""
    with conn:
        oldest = next(iter(_filled(conn, now)), None)
        if oldest is None:
            due = [r for r in _made(conn, now) if _days(r["state_at"], now) >= ASK_AFTER_DAYS]
            if not due:
                return None
            oldest = due[0]
            asked = conn.execute("SELECT at FROM asked WHERE key = ?", (oldest["key"],)).fetchone()
            if asked and _days(asked["at"], now) < ASK_AFTER_DAYS:
                return None
            # a filled form asked about today + still unanswered: that was today's one question
            last = conn.execute("SELECT MAX(asked.at) FROM asked JOIN applications USING (key)"
                                " WHERE state IN ('saved', 'resume_made')").fetchone()[0]
            if last and _days(last, now) < 1:
                return None
        conn.execute("INSERT INTO asked VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET at = excluded.at",
                     (oldest["key"], now))
    return dict(oldest, closed_since=posting_closed(conn, oldest))


def _day(at: str) -> str:
    return at[:10]


def listed(conn, row: dict) -> bool:
    return bool(row.get("public_slug") and conn.execute(
        "SELECT 1 FROM jobs WHERE public_slug = ?", (row["public_slug"],)).fetchone())


def ask_job_search(client, base: str, slug: str, stale_days: int, now: str) -> tuple[str, str] | None:
    """The job search's own word on one listed job - sends its listing id, nothing about the
    user; never the employer's page. Measured 2026-10-01 on 6 jobs our list had dropped: 3 came
    back w/ closed_at, 3 answered 404 (gone from the catalogue). Its closed_at can follow its
    own age rule, so "may be closed", never "closed". None -> unreachable: the list answers."""
    try:
        resp = client.get(f"{base}/jobs/{slug}")
    except httpx.HTTPError:
        return None
    if resp.status_code == 404:
        return "may be closed", "the job search no longer lists it"
    if resp.status_code != 200:
        return None
    data = resp.json().get("data") or {}
    if data.get("closed_at"):
        return "may be closed", f"the job search marked it closed on {_day(data['closed_at'])}"
    seen = data.get("last_seen_at")
    if seen and _days(seen[:19] + "Z", now) > stale_days:
        return "may be closed", f"the job search last saw it on {_day(seen)}"
    return "open", f"the job search saw it {_day(seen)}" if seen else "the job search lists it"


def still_open(conn, row: dict, stale_days: int, now: str) -> tuple[str, str]:
    """Open / may be closed / can't tell, w/ why - read off the job list only, never the
    employer's page (that would send something new off the computer). A pasted posting or a job
    applied outside was never on the list, so nothing can say it closed."""
    job = (row["public_slug"] and conn.execute("SELECT * FROM jobs WHERE public_slug = ?", (row["public_slug"],)).fetchone()) \
        or store.jobs_by_link(conn, row["url"])
    if not job:
        return "can't tell", "never on your job list (pasted or found elsewhere) - check the link"
    if job["closed_at"]:
        return "may be closed", f"gone from your job search since {_day(job['closed_at'])}"
    # measured from the last check, not today: a morning check that stopped running must not
    # turn every job "closed"
    last = conn.execute("SELECT MAX(fetched_at) FROM jobs").fetchone()[0]
    unseen = int(_days(job["fetched_at"], last))
    if unseen > stale_days:
        return "may be closed", f"not seen in {unseen} days"
    if (idle := int(_days(last, now))) > stale_days:
        return "can't tell", f"no job check in {idle} days - check the link"
    return "open", f"on your job list, seen {_day(job['fetched_at'])}"


def in_progress(conn) -> list[dict]:
    marks = ",".join("?" * len(IN_PROGRESS))
    return [dict(r) for r in conn.execute(
        f"SELECT * FROM applications WHERE state IN ({marks}) ORDER BY state_at", IN_PROGRESS)]


def lock(wait_s: float = 60):
    """Two chats (or a chat + the launcher) filing folders at once => one moves, the other waits."""
    return locks.held(cfg.DATA / "job-folders.lock", "another chat is moving job folders - try again in a minute",
                      wait_s)


def placed(conn, f: dict, jobs_dir: Path) -> Path | None:
    """Where a job folder belongs: under the stage its status names, as 'N - Company - Title'.
    No status yet => where a new one starts (saved / resume made)."""
    row = get(conn, record_key(conn, f))
    stage = STAGES.get(row["state"] if row else f["state"])
    if stage is None:
        return None
    with conn:  # committed => the number in the name is the one every chat reads
        num = store.number(conn, f["public_slug"] or record_key(conn, f))
    return jobs_dir / stage / tailor.folder_name(f, num)


def sort_folders(conn, jobs_dir: Path, key: str | None = None,
                 wait_s: float = 60) -> tuple[list[tuple[Path, Path]], list[tuple[Path, str]]]:
    """Every job folder (key => that job's only) -> where `placed` says. Renamed, never copied,
    merged, overwritten or deleted. Can't move now (a file open on Windows, name taken) => stays
    whole where it is, said why, tried again next time. Deepest first => a job folder dragged
    inside another is filed before the outer one moves. Emptied stage folders stay."""
    # str: WindowsPath == ignores letter case, so a case-only rename was never queued
    todo = [(f["dir"], to) for f in sorted(folders(jobs_dir), key=lambda f: -len(f["dir"].parts))
            if key in (None, record_key(conn, f)) and (to := placed(conn, f, jobs_dir)) and str(to) != str(f["dir"])]
    moved, stuck = [], []
    if not todo:
        if key is None:
            retire_stages(jobs_dir)
        return moved, stuck
    with lock(wait_s):
        for d, to in todo:
            if not d.is_dir():  # another chat filed it first
                continue
            try:
                # same folder under other letter case (macOS, Windows) => a rename, not a clash
                if to.exists() and not to.samefile(d):
                    stuck.append((d, f"{to.parent.name}/{to.name} already there - left both"))
                    continue
                to.parent.mkdir(parents=True, exist_ok=True)
                d.rename(to)
                moved.append((d, to))
            except OSError as e:
                stuck.append((d, f"could not move now - {e.strerror or type(e).__name__}"))
        if key is None:
            retire_stages(jobs_dir)
    return moved, stuck


def folder_of(conn, jobs_dir: Path, key: str) -> Path | None:
    return next((f["dir"] for f in folders(jobs_dir) if record_key(conn, f) == key), None)


def file_job(conn, jobs_dir: Path, job_dir: Path) -> tuple[Path, str | None]:
    """A job tailored (again) => its folder filed now, before any path is handed out. Tailoring a
    closed one again reopens it (saved => To apply). -> folder, status it left when reopened."""
    f = folder(job_dir)
    if f is None:
        return job_dir, None
    key, reopened = record_key(conn, f), None
    row = get(conn, key)
    if row and STAGES.get(row["state"]) == STAGES["closed"]:
        reopened = STATES[row["state"]]
        set_state(conn, row, "saved", store.utc_now())
    sort_folders(conn, jobs_dir, key)
    return folder_of(conn, jobs_dir, key) or job_dir, reopened


def sort_jobs(config: dict, wait_s: float = 5) -> tuple[list, list]:
    """Launch: every misplaced job folder filed before the Today page is built."""
    conn = store.connect(cfg.db_path(config))
    try:
        return sort_folders(conn, cfg.resume_path(config, "jobs_dir"), wait_s=wait_s)
    finally:
        conn.close()


def when(day: str | None, now: str) -> str:
    return date.fromisoformat(day).strftime("%Y-%m-%dT12:00:00Z") if day else now


def rebuild_today(config: dict) -> None:
    """A status recorded from a chat shows on Today at once - the page's own buttons rebuild it
    too. Never stops the record: a page that can't be written now is rebuilt at the next job check."""
    import today  # today imports status
    try:
        today.write(config)
    except (Exception, SystemExit):
        print("Today page: updates at the next job check")


# status progress: how the search is going. Small numbers => floors: a verdict needs p < 0.05 AND
# at least MIN_REPLIES replies on each side. 4+ jobs set to applied on one day = a catch-up
# (recorded after the fact): left out of timing + comparisons
REPLY_STATES = ("heard_back", "interview", "no", "offer")
MIN_REPLIES, ALPHA, CATCH_UP_JOBS, FAST_DAYS = 5, 0.05, 4, 3
NO_REPLY_END = ("closed", "not_sending")


def fisher_p(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher's exact test on [[a, b], [c, d]] (pure Python)."""
    from math import comb
    r1, r2, c1, n = a + b, c + d, a + c, a + b + c + d
    if n == 0:
        return 1.0
    denom = comb(n, c1)

    def pmf(x: int) -> float:
        return comb(r1, x) * comb(r2, c1 - x) / denom

    seen = pmf(a)
    return min(1.0, sum(p for x in range(max(0, c1 - r2), min(r1, c1) + 1)
                        if (p := pmf(x)) <= seen * (1 + 1e-9)))


def _sent_jobs(conn) -> list[dict]:
    """One dict per sent job: applied_at, first reply (at), state, key."""
    log: dict[str, list[tuple[str, str]]] = {}
    for key, state, at in conn.execute("SELECT key, state, at FROM application_log ORDER BY at, rowid"):
        log.setdefault(key, []).append((state, at))
    out = []
    for key, steps in log.items():
        applied = next((at for s, at in steps if s == "applied"), None)
        replies = [at for s, at in steps if s in REPLY_STATES]
        if applied is None and not replies:
            continue
        app = get(conn, key) or {}
        out.append({"key": key, "applied_at": applied or min(replies), "reply_at": min(replies) if replies else None,
                    "states": {s for s, _ in steps}, "state": app.get("state"), "row": app})
    return out


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def _listed_job(conn, row: dict):
    return (row.get("public_slug") and conn.execute(
        "SELECT jobs.first_fetched_at, companies.staffing FROM jobs LEFT JOIN companies"
        " ON companies.slug = jobs.company_slug WHERE jobs.public_slug = ?", (row["public_slug"],)).fetchone())


def _verdict(label_a: str, label_b: str, ga: list[dict], gb: list[dict]) -> str | None:
    """ga / gb = sent jobs on each side. Waiting jobs never count as no reply: only a job that
    got a reply, or ended (closed / not sending) w/o one, enters the test."""
    def tally(g):
        got = sum(1 for j in g if j["reply_at"])
        return got, got + sum(1 for j in g if not j["reply_at"] and j["state"] in NO_REPLY_END)
    (ra, na), (rb, nb) = tally(ga), tally(gb)
    if not ga or not gb:
        return None
    p = fisher_p(ra, na - ra, rb, nb - rb)
    if p < ALPHA and min(ra, rb) >= MIN_REPLIES:
        more = ra / na > rb / nb
        hi, lo = (label_a, label_b) if more else (label_b, label_a)
        hr, hn, lr, ln = (ra, na, rb, nb) if more else (rb, nb, ra, na)
        return (f"{hi.capitalize()} heard back more often than {lo} ({hr} of {hn} vs {lr} of {ln}) -"
                f" a pattern in your jobs, it may not hold for the next ones.")
    short = max(0, MIN_REPLIES - min(ra, rb))
    rate = max((ra + rb) / max(na + nb, 1), 0.1)
    more_jobs = -(-short // rate) if short else MIN_REPLIES
    return f"{label_a.capitalize()} vs {label_b}: no clear difference yet - {int(more_jobs)} more sent jobs would help."


def _fit_when_sent(conn) -> dict[str, float]:
    """Each sent job's fit as it was scored then: its match + title parts, evenly. Never the stored total -
    what that total weighs changes between versions, so two totals do not compare."""
    return {r["key"]: (r["match"] + r["title_fit"]) / 2 for r in conn.execute(
        "SELECT key, match, title_fit FROM score_snapshots WHERE state = 'applied'"
        " AND match IS NOT NULL AND title_fit IS NOT NULL")}


def progress(conn, now: str | None = None) -> list[str]:
    """How the search is going, from what the user recorded. Never counts unsent jobs."""
    jobs = _sent_jobs(conn)
    if not jobs:
        return ["Nothing marked as sent yet, so there is nothing to show."]
    per_day: dict[str, int] = {}
    for j in jobs:
        per_day[j["applied_at"][:10]] = per_day.get(j["applied_at"][:10], 0) + 1
    steady = [j for j in jobs if per_day[j["applied_at"][:10]] < CATCH_UP_JOBS]
    replied = [j for j in jobs if j["reply_at"]]
    out = [f"Sent: {len(jobs)}. Heard back: {len(replied)}."
           f" Interviews: {sum('interview' in j['states'] or 'offer' in j['states'] for j in jobs)}."
           f" Offers: {sum('offer' in j['states'] for j in jobs)}."]
    if not replied:
        out.append("No replies yet. That says nothing about you or your resume.")
        return out
    days = [_days(j["applied_at"], j["reply_at"]) for j in steady if j["reply_at"]]
    if days:
        out.append(f"Half of the replies came within {_median(days):.0f} days of sending.")
    skipped = len(jobs) - len(steady)
    if skipped:
        out.append(f"{skipped} jobs recorded on a catch-up day are left out of timing and comparisons.")
    out.append(f"{sum(1 for j in jobs if j['state'] == 'applied')} still waiting - waiting is not counted as no reply.")
    first, kind, band = {}, {}, {}
    for j in steady:
        found = _listed_job(conn, j["row"])
        kind[j["key"]] = "list" if found else "pasted"
        if found:
            first[j["key"]] = (_days(found["first_fetched_at"], j["applied_at"]) <= FAST_DAYS) \
                if found["first_fetched_at"] else None
            first[("staff", j["key"])] = None if found["staffing"] is None else bool(found["staffing"])
    fit = _fit_when_sent(conn)
    mid = _median(list(fit.values())) if fit else None
    tests = [
        ("applied within 3 days of first seen", "applied later",
         [j for j in steady if first.get(j["key"]) is True], [j for j in steady if first.get(j["key"]) is False]),
        ("staffing firm jobs", "direct employer jobs",
         [j for j in steady if first.get(("staff", j["key"])) is True],
         [j for j in steady if first.get(("staff", j["key"])) is False]),
        ("jobs from the list", "pasted jobs",
         [j for j in steady if kind[j["key"]] == "list"], [j for j in steady if kind[j["key"]] == "pasted"]),
    ]
    if mid is not None:
        tests.append(("better-fit jobs", "weaker-fit jobs",
                      [j for j in steady if j["key"] in fit and fit[j["key"]] > mid],
                      [j for j in steady if j["key"] in fit and fit[j["key"]] <= mid]))
    verdicts = [v for t in tests if (v := _verdict(*t))]
    if not verdicts:  # no comparison has jobs on both sides yet
        got = sum(1 for j in steady if j["reply_at"])
        need = max(0, 2 * MIN_REPLIES - got)
        rate = max(got / max(len(steady), 1), 0.1)
        verdicts = [f"Between kinds of jobs: no clear difference yet - {int(-(-need // rate)) if need else MIN_REPLIES}"
                    f" more sent jobs would help."]
    return out + verdicts


def main() -> None:
    ap = argparse.ArgumentParser(description="Where each job stands: saved, resume made, applied, heard back ...")
    steps = ap.add_subparsers(dest="step")
    steps.add_parser("list", help="every job w/ a status, newest first (default)")
    steps.add_parser("ask", help="chat start: the one job to ask 'did you send it?' about, if any")
    steps.add_parser("open", help="each job in progress: open, may be closed, or can't tell - and why")
    steps.add_parser("sent", help="each job not marked sent: sent page in this computer's browser history? sent,"
                     " likely not sent, can't tell - and why")
    steps.add_parser("progress", help="how the search is going: sent, replies, timing; honest about small numbers")
    steps.add_parser("sort", help="file every job folder under the stage its status names (launch does it too)")
    for name, helptext in (("show", "one job's status, its history + its folder"),
                           ("set", "record a job's status; its folder moves to that stage"),
                           ("followed-up", "log a follow-up the user sent; the job stays where it stands"),
                           ("undo", "take back the last status set (Today's Undo); its folder moves back")):
        p = steps.add_parser(name, help=helptext)
        p.add_argument("job", nargs="?", help="job number, slug, the job's https link, or its job folder name")
        p.add_argument("--company")
        p.add_argument("--title")
        p.add_argument("--url", help="link for a job applied outside Job Finder")
        if name == "set":
            p.add_argument("state", help=" | ".join(STATES))
        if name in ("set", "followed-up"):
            p.add_argument("--on", help="YYYY-MM-DD it happened, when not today")
        if name == "undo":
            p.add_argument("--from", dest="was", required=True, help="the status being taken back - must still hold")
    # `set <job> <state>` or `set <state> --company C --title T`: argparse fills state first
    args = ap.parse_args()
    config = cfg.load_or_defaults()
    jobs_dir = cfg.resume_path(config, "jobs_dir")
    conn = store.connect(cfg.db_path(config))
    try:
        backfill(conn, jobs_dir)
        if args.step in (None, "list"):
            rows = numbered(conn, all_statuses(conn))
            print("\n".join(map(line, rows)) if rows else "no jobs w/ a status yet")
            return
        if args.step == "progress":
            print("\n".join(progress(conn)))
            return
        if args.step == "ask":
            now = store.utc_now()
            row = to_ask(conn, now)
            if row is None:
                print("nothing to ask")
                return
            print(line(numbered(conn, [row])[0]))
            made = (f"application filled {int(_days(row['filled_at'], now))} days ago, not marked sent"
                    if row.get("filled_at") else f"resume made {int(_days(row['state_at'], now))} days ago")
            if row["closed_since"]:
                print(f"{made}; posting gone from the job search since {row['closed_since']} (may be closed)"
                      f" - ask once: did you send it before it closed? (Sent -> applied, Not sent -> closed)")
            else:
                print(f"{made} - ask once: did you send it?"
                      f" (Sent -> applied, Not yet -> nothing, Not sending -> not_sending)")
            return
        if args.step == "open":
            now, stale_days = store.utc_now(), config.get("rank", cfg.defaults()["rank"])["stale_days"]
            api = config.get("api", cfg.defaults()["api"])
            rows = numbered(conn, in_progress(conn))
            with httpx.Client(timeout=api["timeout_s"]) as client:
                for row in rows:
                    # only a job that was on the list has a listing id the job search knows; a
                    # pasted posting's slug is made up here
                    said = listed(conn, row) and ask_job_search(client, api["base"], row["public_slug"], stale_days, now)
                    print(line(row) + "\n      " + " - ".join(said or still_open(conn, row, stale_days, now)))
            if not rows:
                print("no jobs in progress")
            return
        if args.step == "sent":
            import sent
            visits, unread = sent.all_visits()
            rows = numbered(conn, [r for r in in_progress(conn) if r["state"] in ("saved", "resume_made")])
            for row in rows:
                print(line(row) + "\n      " + " - ".join(sent.verdict(row, visits)))
            if not rows:
                print("no jobs waiting to be sent")
            if unread:
                print("could not read: " + ", ".join(unread) + " (macOS: Safari needs Full Disk Access)"
                      * ("Safari" in unread))
            return
        if args.step == "sort":
            moved, stuck = sort_folders(conn, jobs_dir)
            for old, new in moved:
                print(f"moved: {old.relative_to(jobs_dir)} -> {new.relative_to(jobs_dir)}")
            for d, why in stuck:
                print(f"left: {d.relative_to(jobs_dir)} - {why}")
            if not moved and not stuck:
                print("every job folder is where its status says")
            return
        stuck = []
        try:
            job = resolve(conn, jobs_dir, args.job, args.company, args.title, args.url)
            if args.step == "set":
                state = state_key(args.state)
                scores = None
                if state == "applied" and job.get("public_slug"):
                    scores = scores_of(config, job, conn=conn)
                set_state(conn, job, state, when(args.on, store.utc_now()), scores)
                stuck = sort_folders(conn, jobs_dir, job["key"])[1]
            if args.step == "undo":
                undo(conn, job["key"], state_key(args.was))
                stuck = sort_folders(conn, jobs_dir, job["key"])[1]
            if args.step == "followed-up":
                if (get(conn, job["key"]) or {}).get("state") not in ("applied", "heard_back", "interview"):
                    raise ValueError("a follow-up is for a job sent and waiting on a reply - record that first")
                log_event(conn, job["key"], "followed_up", when(args.on, store.utc_now()))
        except (NotFound, ValueError) as e:
            sys.exit(str(e))
        row = get(conn, job["key"])
        print(line(numbered(conn, [row])[0]) if row else f"no status yet: {job['company']} - {job['title']}")
        if row and args.step not in ("set", "undo"):
            print("\n".join(f"      {day}  {what}" for day, what in history(conn, job["key"])))
        # moved folder => old paths in the chat are stale; this line is the one to use
        if d := folder_of(conn, jobs_dir, job["key"]):
            print(f"folder: {d}" + "".join(f" - not moved now ({why}); moves at the next status click or status sort"
                                           for _, why in stuck))
        if args.step == "set" and row and row["state"] == "interview":
            print("offer: interview practice (job-interview skill)")
    finally:
        conn.close()
    if args.step in ("set", "undo", "followed-up"):
        rebuild_today(config)


if __name__ == "__main__":
    main()
