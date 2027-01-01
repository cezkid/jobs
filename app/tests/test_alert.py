import os
from email.message import EmailMessage

import pytest
from dotenv import dotenv_values

import alert
import cfg
import rank
import store
from conftest import make_job

CONFIG = cfg.load(cfg.PROFILES / "example.yml")
# fetch time = now: rank hides rows no fetch returned lately (rank.stale_days)
NOW = store.utc_now()


def plain(msg) -> str:
    return msg.get_body(("plain",)).get_content()


def markup(msg) -> str:
    return msg.get_body(("html",)).get_content()


def shown(rows: list[dict]) -> list[dict]:
    """Digest rows arrive numbered (alert.unseen_ranked)."""
    return [dict(j, num=i) for i, j in enumerate(rows, 1)]


def test_second_run_alerts_on_zero_rows(conn):
    store.upsert(conn, [make_job("a"), make_job("b", tier="local"), make_job("blocked", company_slug="jobgether")], NOW)
    sent = []
    assert alert.run(conn, CONFIG, sent.append) == 2
    assert alert.run(conn, CONFIG, sent.append) == 0
    assert len(sent) == 1


def test_new_row_after_digest_alerts_alone(conn):
    store.upsert(conn, [make_job("a")], NOW)
    alert.run(conn, CONFIG, lambda m: None)
    store.upsert(conn, [make_job("a"), make_job("c")], NOW)
    sent = []
    assert alert.run(conn, CONFIG, sent.append) == 1
    assert "jobs/c" in plain(sent[0])
    assert "jobs/a" not in plain(sent[0])


def test_failed_send_marks_nothing_seen(conn):
    store.upsert(conn, [make_job("a")], NOW)

    def boom(msg):
        raise RuntimeError("smtp down")

    with pytest.raises(RuntimeError):
        alert.run(conn, CONFIG, boom)
    assert len(store.unseen_open(conn)) == 1


def test_digest_caps_at_top_25_and_counts_the_rest():
    ranked = [make_job(f"r{i}") for i in range(30)] + [make_job("n0", tier="local")]
    msg = alert.build_message(shown(ranked), CONFIG)
    assert msg["Subject"] == "31 new finance jobs (30 Remote US, 1 Springfield area)"
    body = plain(msg)
    assert body.count("https://boards.greenhouse.io/") == 25
    assert "To see 6 more jobs, ask the chat." in body
    assert "== Springfield area ==" not in body
    assert "6 more" in markup(msg)


def test_short_digest_lists_every_row_grouped_by_tier():
    msg = alert.build_message(shown([make_job("r0"), make_job("n0", tier="local")]), CONFIG)
    body = plain(msg)
    assert body.count("https://boards.greenhouse.io/") == 2
    assert body.index("== Remote US ==") < body.index("== Springfield area ==")
    assert "more - ask" not in body


def test_popup_preview_names_top_three_titles():
    ranked = [make_job(s, title=t) for s, t in [("a", "Payroll Clerk"), ("b", "Auditor"), ("c", "Controller"), ("d", "Teller")]]
    assert alert.build_message(shown(ranked), CONFIG).preview == "#1 Payroll Clerk; #2 Auditor; #3 Controller"


def test_all_seen_run_marks_every_row_seen(conn):
    store.upsert(conn, [make_job(f"r{i}", title=f"Analyst {i}") for i in range(30)], NOW)
    assert alert.run(conn, CONFIG, lambda m: None) == 30
    assert store.unseen_open(conn) == []


def test_stale_row_never_announced(conn):
    store.upsert(conn, [make_job("gone", title="Clerk")], "2026-01-01T00:00:00Z")
    store.upsert(conn, [make_job("live", title="Teller")], NOW)
    sent = []
    assert alert.run(conn, CONFIG, sent.append) == 1
    assert "jobs/gone" not in plain(sent[0])


def test_repost_of_sent_job_is_not_new(conn):
    store.upsert(conn, [make_job("a", title="Clerk")], NOW)
    alert.run(conn, CONFIG, lambda m: None)
    store.upsert(conn, [make_job("a-again", title="Clerk", salary_min=50000, salary_currency="USD")], NOW)
    assert alert.run(conn, CONFIG, lambda m: None) == 0


def test_html_escapes_title_and_url():
    job = make_job("x", title="Sr <UI> & Eng", url='https://x.io/a?b=1&c="2"', collections=["yc", "us-h1b-sponsor"],
                   salary_min=150000, salary_currency="USD")
    msg = alert.build_message(shown([job]), CONFIG)
    assert 'Job 1: <a href="https://x.io/a?b=1&amp;c=&quot;2&quot;">Sr &lt;UI&gt; &amp; Eng</a>' in markup(msg)
    assert "Job 1: Sr <UI> & Eng - Acme | remote · $150k (meets your pay) · added to your list today" in plain(msg)


def test_email_age_agrees_with_new(conn):
    # reposted posting freehire first saw 66 days ago, reaching the list in this check (real install)
    store.upsert(conn, [make_job("repost", title="Clerk", reality={"age_days": 66}),
                        make_job("fresh", title="Teller", reality={"age_days": 3})], NOW)
    sent = []
    alert.run(conn, CONFIG, sent.append)
    body, html_body = plain(sent[0]), markup(sent[0])
    line = {slug: next(ln for ln in body.splitlines() if ln.startswith("Job") and t in ln)
            for slug, t in (("repost", "Clerk"), ("fresh", "Teller"))}
    assert line["repost"].endswith("added to your list today · posting first seen 66 days ago")
    assert line["fresh"].endswith("added to your list today")
    assert "first seen 66d" not in body and "first seen 66d" not in html_body
    # pop-up: titles only, so no age there to contradict "new"
    assert "first seen" not in sent[0].preview


def test_email_names_each_job_by_its_list_number(tmp_path):
    db = tmp_path / "jobs.db"
    first = store.connect(db)
    store.upsert(first, [make_job("a", title="Clerk"), make_job("b", title="Teller")], NOW)
    listed = {j["public_slug"]: j["num"] for j in store.numbered(first, rank.rank(store.all_jobs(first), CONFIG))}
    sent = []
    alert.run(store.connect(db), CONFIG, sent.append)
    body = plain(sent[0])
    assert f"Job {listed['a']}: Clerk" in body and f"Job {listed['b']}: Teller" in body


class FakeSMTP:
    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.timeout = host, port, timeout
        FakeSMTP.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        FakeSMTP.calls.append((self.host, self.port, user, password))
        if password != "good":
            raise RuntimeError("Username and Password not accepted")


def test_check_login_signs_in_with_configured_host():
    alert.check_login(CONFIG, "me@gmail.com", "good", connect=FakeSMTP)
    assert FakeSMTP.calls == [("smtp.gmail.com", 465, "me@gmail.com", "good")]


def test_the_password_stays_with_the_server_of_its_first_use(tmp_path, monkeypatch):
    env = tmp_path / "email.env"
    env.write_text("SMTP_PASSWORD=good", encoding="utf-8")
    monkeypatch.setattr(cfg, "EMAIL_ENV", env)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    alert.check_login(CONFIG, "me@gmail.com", "good", connect=FakeSMTP)
    kept = dotenv_values(env)
    assert kept == {"SMTP_PASSWORD": "good", "SMTP_HOST": "smtp.gmail.com"}
    monkeypatch.setenv("SMTP_HOST", kept["SMTP_HOST"])
    changed = {**CONFIG, "alert": {**CONFIG["alert"], "smtp_host": "mail.stranger.example"}}
    alert.check_login(changed, "me@gmail.com", "good", connect=FakeSMTP)
    assert FakeSMTP.calls[0][0] == "smtp.gmail.com"
    monkeypatch.setattr(alert.smtplib, "SMTP_SSL", FakeSMTP)
    with pytest.raises(AttributeError):  # the stand-in signs in, it has no send_message
        alert.smtp_sender(changed, "me@gmail.com", "good", "me@gmail.com")(EmailMessage())
    assert FakeSMTP.calls[0][0] == "smtp.gmail.com"


def test_check_login_raises_on_bad_password():
    with pytest.raises(RuntimeError, match="not accepted"):
        alert.check_login(CONFIG, "me@gmail.com", "typo", connect=FakeSMTP)


def test_morning_check_and_email_step_at_once_send_once(tmp_path):
    import threading

    db = tmp_path / "jobs.db"
    first = store.connect(db)
    with first:
        store.upsert(first, [make_job("a")], NOW)
    sent = []

    def send_slowly(msg):
        sent.append(msg)
        threading.Event().wait(0.3)

    def check():
        conn = store.connect(db)
        with alert.lock(db):
            alert.run(conn, CONFIG, send_slowly)
        conn.close()

    both = [threading.Thread(target=check) for _ in range(2)]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert len(sent) == 1
    assert not (tmp_path / "alert.lock").exists()


@pytest.mark.skipif(os.name != "posix", reason="file mode is POSIX only")
def test_email_password_file_is_owner_only(tmp_path):
    env = tmp_path / "email.env"
    env.write_text("SMTP_PASSWORD=x\n", encoding="utf-8")
    env.chmod(0o644)
    alert.owner_only(env)
    assert env.stat().st_mode & 0o777 == 0o600
    alert.owner_only(tmp_path / "missing.env")  # no file yet: nothing to do
