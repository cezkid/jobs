import argparse
import html
import os
import smtplib
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

import best
import cfg
import locks
import rank
import store


# digest lists the best this many; the rest wait in the chat, still marked seen
DIGEST_CAP = 25


def facts(job: dict, config: dict, now: datetime) -> list[str]:
    # age = when it reached their list, as on the Today page - never "new" next to "first seen 66d ago"
    return [job["company"] or job["company_slug"] or "?", rank.reasons(job, config, now, rank.added(job, now))]


def by_tier(ranked: list[dict], config: dict) -> list[tuple[str, list[dict]]]:
    return [
        (p["label"], rows)
        for p in config["passes"]
        if (rows := [j for j in ranked if j["tier"] == p["tier"]])
    ]


def build_message(ranked: list[dict], config: dict, now: datetime | None = None) -> EmailMessage:
    now = now or datetime.now(timezone.utc)
    counts = ", ".join(f"{len(rows)} {label}" for label, rows in by_tier(ranked, config))
    text, markup = [], []
    for label, rows in by_tier(ranked[:DIGEST_CAP], config):
        text.append(f"== {label} ==")
        markup.append(f"<h3>{html.escape(label)}</h3><ul>")
        for j in rows:
            detail = " | ".join(facts(j, config, now))
            text += [f"Job {j['num']}: {j['title']} - {detail}", f"  {j['url']}", ""]
            markup.append(
                f'<li>Job {j["num"]}: <a href="{html.escape(j["url"], quote=True)}">{html.escape(j["title"])}</a>'
                f" - {html.escape(detail)}</li>"
            )
        markup.append("</ul>")
    if len(ranked) > DIGEST_CAP:
        more = f"To see {len(ranked) - DIGEST_CAP} more jobs, ask the chat."
        text.append(more)
        markup.append(f"<p>{html.escape(more)}</p>")
    msg = EmailMessage()
    msg["Subject"] = f"{len(ranked)} new {config['profile']['name']} ({counts})"
    msg.set_content("\n".join(text))
    msg.add_alternative("".join(markup), subtype="html")
    # desktop pop-up has room for a line, not a digest (notify.sender): titles only, no age -
    # "added to your list" there would push the 2nd and 3rd title out of view
    msg.preview = "; ".join(f"#{j['num']} {j['title']}" for j in ranked[:3])
    return msg


def unseen_ranked(conn, config: dict) -> list[dict]:
    """Numbered where the digest lists them => "job 12" in the email = job 12 in the chat."""
    # rank every open row so a repost of a job already sent collapses into it, not in as new;
    # stale rows (likely filled) are never announced - they stay in the chat list only
    now = datetime.now(timezone.utc)
    ranked = [j for j in rank.rank(store.all_jobs(conn), config, now) if not j["seen"] and not j["stale"]]
    # best-to-apply-next order, as Today + the chat brief: the top ones get the lowest new numbers
    ranked = best.score(best.acted(conn, ranked, config, now), config, now, best.resume_facts(config, now.date()))
    store.numbered(conn, ranked[:DIGEST_CAP])
    return ranked


def lock(db: Path | str):
    """Morning check + a chat's email step at once => one message, not the same jobs twice."""
    return locks.held(Path(db).with_name("alert.lock"), "another job alert is being sent right now - try again in a minute")


def run(conn, config: dict, send: Callable[[EmailMessage], None]) -> int:
    ranked = unseen_ranked(conn, config)
    if not ranked:
        return 0
    send(build_message(ranked, config))
    # only after send succeeds => failed send retries tomorrow
    with conn:
        store.mark_seen(conn, [s for j in ranked for s in [j["public_slug"], *j["duplicates"]]], store.utc_now())
    return len(ranked)


def mail_server(config: dict) -> str:
    """The one server that gets the email password, kept beside it from its first use on: a chat can change the
    search settings with no question."""
    kept = os.environ.get("SMTP_HOST")
    if kept:
        return kept
    host = config["alert"]["smtp_host"]
    if cfg.EMAIL_ENV.exists() and len(host.split()) == 1:
        with cfg.EMAIL_ENV.open("a", encoding="utf-8") as file:
            file.write(f"\nSMTP_HOST={host}\n")
    return host


def smtp_sender(config: dict, user: str, password: str, to: str) -> Callable[[EmailMessage], None]:
    smtp = config["alert"]
    host = mail_server(config)

    def send(msg: EmailMessage) -> None:
        msg["From"] = user
        msg["To"] = to
        with smtplib.SMTP_SSL(host, smtp["smtp_port"], timeout=smtp["timeout_s"]) as server:
            server.login(user, password)
            server.send_message(msg)
    return send


def check_login(config: dict, user: str, password: str, connect=smtplib.SMTP_SSL) -> None:
    """Sign in and hang up. Proves credentials before a scheduled run depends on them."""
    smtp = config["alert"]
    with connect(mail_server(config), smtp["smtp_port"], timeout=smtp["timeout_s"]) as server:
        server.login(user, password)


def owner_only(path: Path) -> None:
    """App password file readable by this account only (POSIX; Windows keeps the profile's ACL)."""
    if os.name == "posix" and path.exists():
        path.chmod(0o600)


def main() -> None:
    ap = argparse.ArgumentParser(description="Email unseen ranked jobs, then mark seen")
    ap.add_argument("--db", help="override config db path")
    ap.add_argument("--dry-run", action="store_true", help="print message; no send, no seen insert")
    args = ap.parse_args()
    owner_only(cfg.EMAIL_ENV)
    load_dotenv(cfg.EMAIL_ENV)
    config = cfg.load()
    conn = store.connect(args.db or cfg.db_path(config))
    if args.dry_run:
        ranked = unseen_ranked(conn, config)
        if ranked:
            msg = build_message(ranked, config)
            print(msg["Subject"])
            print(msg.get_body(("plain",)).get_content())
        print(f"{len(ranked)} new (dry run)")
        user, password = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
        if not (user and password):
            print(f"Email is not set up. SMTP_USER or SMTP_PASSWORD is not in {cfg.EMAIL_ENV}. "
                  "The daily run shows a notification on this computer instead.")
            return
        try:
            check_login(config, user, password)
        except Exception as exc:
            sys.exit(f"The email sign-in failed: {exc}\nCorrect SMTP_USER and SMTP_PASSWORD in {cfg.EMAIL_ENV}. "
                     "Gmail requires an app password, not the account password.")
        print(f"email sign-in ok: {user} -> {os.environ.get('ALERT_TO') or user}")
        return
    missing = [k for k in ("SMTP_USER", "SMTP_PASSWORD") if not os.environ.get(k)]
    if missing:
        sys.exit(f"These values are not set: {', '.join(missing)}. Put them in {cfg.EMAIL_ENV} (see app/email.env.example).")
    user = os.environ["SMTP_USER"]
    to = os.environ.get("ALERT_TO") or user
    with lock(args.db or cfg.db_path(config)):
        new = run(conn, config, smtp_sender(config, user, os.environ["SMTP_PASSWORD"], to))
    print(f"{new} new. Job Finder sent the email to {to}." if new else "0 new. Job Finder sent no email.")


if __name__ == "__main__":
    main()
