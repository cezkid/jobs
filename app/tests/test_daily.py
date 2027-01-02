import contextlib

import pytest

import daily


def test_failure_notifies_through_next_way_when_email_fails():
    got = []

    def email(msg):
        raise OSError("mail server down")

    def boom():
        raise RuntimeError("freehire unreachable")

    assert not daily.guarded(boom, lambda: [(email, "emailed"), (got.append, "notified")])
    assert [m["Subject"] for m in got] == [daily.FAILED]
    assert "freehire unreachable" in got[0].get_content()


def test_broken_settings_still_notify():
    got = []

    def missing_settings():
        raise SystemExit("Search settings.yml missing")

    assert not daily.guarded(missing_settings, lambda: [(got.append, "notified")])
    assert got[0].preview == daily.FAILED_HINT


def test_success_sends_no_failure():
    got = []
    assert daily.guarded(lambda: None, lambda: [(got.append, "notified")])
    assert got == []


def test_desktop_is_last_resort_after_email(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "me@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")
    assert [label for _, label in daily.senders(daily.cfg.defaults())] == ["Job Finder sent the email to me@example.com.", "Job Finder showed the notification."]
    monkeypatch.delenv("SMTP_PASSWORD")
    assert [label for _, label in daily.senders(daily.cfg.defaults())] == ["Job Finder showed the notification."]


def test_today_page_rebuilt_after_each_check(monkeypatch):
    # VS Code left open for days showed the page from the day it was opened
    calls = []
    monkeypatch.setattr(daily.cfg, "load", lambda: {"x": 1})
    monkeypatch.setattr(daily, "check", lambda config, send: calls.append("check"))
    monkeypatch.setattr(daily.today, "write", lambda config: calls.append(("today", config)))
    daily.work()
    assert calls == ["check", ("today", {"x": 1})]


def test_today_page_failing_is_not_a_failed_check(monkeypatch):
    # jobs were found and announced: "could not check for jobs today" would be untrue
    got = []

    def broken(config):
        raise SystemExit("another chat is updating the Today page - try again in a minute")
    monkeypatch.setattr(daily.cfg, "load", lambda: {})
    monkeypatch.setattr(daily, "check", lambda config, send: None)
    monkeypatch.setattr(daily.today, "write", broken)
    assert daily.guarded(daily.work, lambda: [(got.append, "notified")])
    assert got == []


def test_daily_ok_line_survives_count_failure(monkeypatch, capsys):
    monkeypatch.setattr(daily.cfg, "load", lambda: {})
    monkeypatch.setattr(daily, "check", lambda config, send: None)
    monkeypatch.setattr(daily, "refresh_today", lambda config: None)
    daily.work()
    out = capsys.readouterr().out
    assert out.startswith("ok ") and "jobs" not in out


def test_daily_last_ok_reads_newest_ok_line(tmp_path):
    (tmp_path / "daily.log").write_text(
        "== 2026-01-01T07:00:00\nok 2026-01-01T07:01:00 5 jobs\n"
        "failed 2026-01-03T07:01:00 boom\nok 2026-01-02T07:01:00 6 jobs\n", encoding="utf-8")
    got = daily.last_ok(tmp_path)
    assert got.utcoffset().total_seconds() == 0
    assert got.astimezone().replace(tzinfo=None).isoformat() == "2026-01-02T07:01:00"


def test_daily_last_ok_none_without_log_or_store(tmp_path):
    assert daily.last_ok(tmp_path) is None


def test_daily_last_ok_falls_back_to_store(tmp_path):
    import store
    conn = store.connect(tmp_path / "jobs.db")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)") if r[3] and r[4] is None]
    conn.execute(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                 ["2026-02-02T08:00:00" if c.endswith("fetched_at") else "x" for c in cols])
    conn.commit()
    conn.close()
    (tmp_path / "daily.log").write_text("failed 2026-02-03T07:00:00 boom\n", encoding="utf-8")
    assert daily.last_ok(tmp_path).isoformat() == "2026-02-02T08:00:00+00:00"


def test_daily_last_ok_store_fallback_with_z(tmp_path):
    import store
    conn = store.connect(tmp_path / "jobs.db")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(jobs)") if r[3] and r[4] is None]
    conn.execute(f"INSERT INTO jobs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                 ["2026-02-02T08:00:00Z" if c.endswith("fetched_at") else "x" for c in cols])
    conn.commit()
    conn.close()
    got = daily.last_ok(tmp_path)
    assert got.isoformat() == "2026-02-02T08:00:00+00:00"
    (tmp_path / "daily.log").write_text("ok 2026-02-03T07:00:00 1 jobs\n", encoding="utf-8")
    assert daily.last_ok(tmp_path) > got  # log and store compare like with like


def log(tmp_path, *lines: str):
    (tmp_path / "daily.log").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_ran_today_reads_only_todays_lines(tmp_path):
    from datetime import datetime
    now = datetime(2026, 10, 27, 14, 0)
    assert not daily.ran_today(tmp_path, "ok", now)
    log(tmp_path, "ok 2026-10-26T08:00:05 3269 jobs", "failed 2026-10-27T08:00:05 offline")
    assert not daily.ran_today(tmp_path, "ok", now)
    assert daily.ran_today(tmp_path, "failed", now)
    log(tmp_path, "ok 2026-10-27T08:00:05 3368 jobs")
    assert daily.ran_today(tmp_path, "ok", now)


def test_only_the_days_first_check_sends(tmp_path, monkeypatch):
    # every 2 hours, one message a day: later checks fill the list + Today, the jobs stay unseen
    sent = []
    monkeypatch.setattr(daily.cfg, "DATA", tmp_path)
    monkeypatch.setattr(daily.cfg, "load", lambda: {})
    monkeypatch.setattr(daily, "senders", lambda config: [("email", "emailed")])
    monkeypatch.setattr(daily, "check", lambda config, send: sent.append(send))
    monkeypatch.setattr(daily, "refresh_today", lambda config: None)
    daily.work()
    log(tmp_path, f"ok {daily.stamp()} 10 jobs")
    daily.work()
    assert sent == [("email", "emailed"), None]


class FakeConn:
    def __init__(self, steps):
        self.steps = steps

    def close(self):
        self.steps.append("closed")


@pytest.mark.parametrize("first", [True, False])
def test_check_runs_the_whole_job_check_then_alerts_on_the_first_only(monkeypatch, capsys, first):
    steps = []
    monkeypatch.setattr(daily.store, "connect", lambda path: FakeConn(steps))
    monkeypatch.setattr(daily.cfg, "db_path", lambda config: "x.db")
    monkeypatch.setattr(daily.alert, "lock", lambda path: contextlib.nullcontext())
    # freehire.check owns the link lookup: a check without it leaves Today's job titles with no link
    monkeypatch.setattr(daily.freehire, "check", lambda config, conn, client: steps.append("check"))
    monkeypatch.setattr(daily.alert, "run", lambda conn, config, send: steps.append("alert") or 0)
    daily.check({"api": {"timeout_s": 5, "base": "x"}}, (lambda msg: None, "notified") if first else None)
    assert steps == (["check", "alert", "closed"] if first else ["check", "closed"])
    said = "0 new. Job Finder sent no message." if first else "This is a later check. Job Finder sent no message."
    assert capsys.readouterr().out.strip() == said


def test_failure_reported_once_a_day(tmp_path, monkeypatch):
    # offline all day = one "could not check" message, not one per check
    got = []
    monkeypatch.setattr(daily.cfg, "DATA", tmp_path)
    monkeypatch.setattr(daily.cfg, "DAILY_LOG", tmp_path / "daily.log")
    monkeypatch.setattr(daily, "load_dotenv", lambda path: None)
    monkeypatch.setattr(daily, "senders", lambda config: [(got.append, "notified")])
    monkeypatch.setattr(daily, "work", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    # main() points stdout at the log, as the scheduled run does
    monkeypatch.setattr(daily.sys, "stdout", daily.sys.stdout)
    monkeypatch.setattr(daily.sys, "stderr", daily.sys.stderr)
    for _ in range(2):
        try:
            daily.main()
        except SystemExit:
            pass
        daily.sys.stdout.close()
    assert len(got) == 1


# a job check by hand ("find") leaves the Today page as fresh as a scheduled one; the server's poll writes none
def test_find_rebuilds_today_and_poll_does_not(monkeypatch):
    import jobs
    calls = []
    monkeypatch.setattr(jobs, "run_module", lambda module, args: calls.append(module))
    monkeypatch.setattr(daily, "refresh_today", lambda config: calls.append("today"))
    monkeypatch.setattr(daily.cfg, "load", lambda: {})
    for command in ("find", "poll"):
        monkeypatch.setattr("sys.argv", ["jobs.py", command])
        jobs.main()
    assert calls == ["ingest.freehire", "today", "rank", "ingest.freehire"]
