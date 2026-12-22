"""Fill a job application on any supported system in the user's own Chrome window - never Submit.

`prepare <job> <link>` (job = its number or slug) picks the system from the link, reads the form's
questions and writes `<job folder>/.data/application.json`: contact boxes answered from the resume,
the US work-permit questions from setup, every other question blank for the AI to fill with the user.
`fill <job>` opens the form in Job Finder's Chrome, types each answer, prints what took, and lets
go - the window stays open for the user to check and click Submit. A system it can't fill whose
questions were read ahead (apply/readahead.py): `prepare` drafts from those, `paste <job>` writes
the answers as a page to paste from.
A form spread over pages: `fill` works on the user's own tab, fills what this page shows (the rest
reported LATER), the user clicks Next / Continue, then `prepare` again (systems that read the page)
and `fill` again. With `continue_on_apply: true` in search settings (asked once) `fill` presses the
page's own Next / Continue / Save and Continue itself (a system with `NEXT`), reads the next page and
fills on, until a page holds something for the user (a blank required or user-only question, an
answer that didn't take, the page's own error) or the button left is Submit - never pressed. `--in-window` (trial): the window's tab instead of Chrome's; a multi-page form there
runs in one holder process that stays on the user's tab between runs (apply/window.py hold);
`let-go` ends it.
`measure <link>` (developers): a safe look at a live form - apply/lab.py; `try <link> [--next] [--no-upload]`: a
system's filler on it with synthetic answers - apply/trial.py.
`survey <links file>` (developers): question kinds on many Ashby + Lever forms, plain reads - apply/survey.py.
`workday-fixture <json>` (developers): a Workday step's snapshot() -> anonymised fixture - apply/workday_fixture.py.
Systems + how to add one: app/docs/apply/apply-systems.md.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import httpx

import about
import cfg
import status
from apply import answers as saved_answers
from apply import browser, careers_page, listing_copy, questions, readahead, systems
from resume import render, schema, tailor
from text import inert_md

# a system the program can't fill: answers drafted from the read-ahead, pasted by the user
PASTE = "paste"
ANSWERS_FILE = "Application answers.md"
# how long a form gets to save typed answers before they are read back
SETTLE_MS = 2500
# what a closed posting says where its form would be
# "deleted 6 months after the position has been filled" (an employer's privacy notice under an open form,
# 2026-10-05) is no closed posting: a time clause ahead of the words rules them out
CLOSED = re.compile(r"no longer (?:accepting applications|available|open)|"
                    r"(?<!after the )(?<!once the )(?<!until the )(?<!when the )(?:position|job|role) (?:has been|is) "
                    r"(?:filled|closed)|(?:this )?job (?:post(?:ing)? )?(?:is )?closed|isn't accepting applications|"
                    r"not accepting applications|posting (?:has )?expired|"
                    # Lever, 404 at the form link (2026-10-03)
                    r"posting you['’]re looking for might have closed|"
                    # Paylocity (2026-10-03)
                    r"does not exist or is not currently active|"
                    # SmartRecruiters: posting page "Sorry, this job has expired", form app "This job ad has
                    # expired" (2026-10-06); its "the form has been closed" = a timed-out session, not matched
                    r"job (?:ad )?has expired|"
                    # UKG's posting page of a gone opportunity: "This opportunity is currently not available.",
                    # its 404 words "Sorry, this opportunity is not available." (its English strings, 2026-10-07)
                    r"opportunity is (?:currently )?not available|"
                    # Paycom's job page of a job id it doesn't have: "We Couldn't Find This Job" (2026-10-07)
                    r"couldn['’]t find this job", re.I)
# the only buttons fill presses itself (continue_on_apply: true) - a page's way on, never one that sends
# the application: Submit, Apply, Review, Finish stay the user's (owner 2026-10-22)
CONTINUE = re.compile(r"^\s*(?:next|continue|next step|save (?:and|&) continue)\s*$", re.I)
# pages passed in one fill at most: Workday has 7 steps; more means the same page came back
MAX_PAGES = 12
# how long a pressed Next gets to show the next page (Workday's Save and Continue: ~2-6 s, tenant H)
MOVE_MS = 20000
NO_WAY_ON = "no Next / Continue here (Submit stays the user's)"


def job_dir(config: dict, slug: str) -> Path:
    found = tailor.find_job_dir(cfg.resume_path(config, "jobs_dir"), tailor.by_number(config, slug))
    if found is None:
        sys.exit(f"no job folder for {slug}; run tailor first")
    return found


def resume_for(config: dict, folder: Path) -> str | None:
    """The job's tailored PDF where its folder is now - never a path saved earlier: the folder
    moves when its status does (sent, heard back ...). The file is named from the name on the page,
    which can change after tailoring (initials, a name they go by) -> then the one *_Resume.pdf
    there; none or several -> None, fill says why."""
    resume = folder / render.file_name(schema.load(cfg.resume_path(config, "master")))
    if resume.exists():
        return str(resume)
    found = sorted(folder.glob("*_Resume.pdf"))
    return str(found[0]) if len(found) == 1 else None


def system_for(url: str):
    system = systems.for_url(url)
    if system is None:
        other = systems.elsewhere(url)
        sys.exit(other or "this application system is not supported yet - give the user the tailored PDF "
                          "and answers to paste; to add it see app/docs/apply/apply-systems.md")
    return system


def line(a: dict) -> str:
    """One question as prepare prints it; a sensitive one names its kind so the AI asks, never fills -
    or, a work break answered from the user's saved words, shows them those words before Submit."""
    state = "ok" if not questions.blank(a["answer"]) else ("NEEDED" if a["required"] else "optional")
    opts = f" options={a['options']}" if a["options"] else ""
    tag = f" ({a['source'].split(' - ', 1)[1]})" if " - sensitive: " in a["source"] or \
        f" - {questions.SIGN_ON_PAGE}: " in a["source"] else ""
    room = f" (at most {a['max_chars']} characters)" if a.get("max_chars") else ""
    return f"  [{state}] {a['kind']}: {a['title']}{opts}{room}{tag}"


def upload_note(system, answers: list[dict]) -> str:
    """A system that sends a file the moment it is chosen: the yes for the named file says so - or,
    the Apply click being that yes (upload_on_apply), the handover does."""
    if getattr(system, "FILE_ON_CHOICE", False) and any(a["kind"] == "file" for a in answers):
        if all(a.get("source") in (questions.UPLOAD_ON_APPLY, questions.COVER_LETTER_OFF, questions.COVER_LETTER_REQUIRED)
               for a in answers if a["kind"] == "file"):
            return (f"{system.NAME}: the resume goes to the employer's site as soon as it is chosen, before Submit - "
                    "their Apply click was the yes (upload_on_apply); say so at handover, naming the file")
        return (f"{system.NAME}: a file goes to the employer's site as soon as it is chosen, before Submit - "
                "say so in the question asking the user's yes (the standing choices, or the named file)")
    return ""


def letter_note(answers: list[dict]) -> str:
    """A required cover letter box under cover_letter: never: the letter is written, no question first."""
    if any(a.get("source") == questions.COVER_LETTER_REQUIRED and questions.blank(a.get("answer")) for a in answers):
        return ("cover letter box is required (cover_letter: never): no question - write the letter (job-tailor step "
                "6), confirm each paragraph, answer true for a file box or the letter's text for a text box, keep its "
                "source; name it at handover, and when it reached the employer")
    return ""


# setting -> (value when ticked, option the user reads). One question at the first application holds
# every unset one, whether or not this form needs it: four questions spread over forms stalled the run
STANDING = {
    "upload_on_apply": (True, "Put my resume in the form when I click Apply - it reaches the employer's site then, "
                              "some sites before Submit"),
    "continue_on_apply": (True, "Click Next / Continue for me on a page with nothing left for me - each page's "
                                "answers reach the employer's site as it's passed; Submit always stays mine"),
    "text_messages": (False, "Leave every optional \"get text messages\" box unticked"),
    "saved_answers": (True, "Keep my own answers for the next form - on this computer, named before Submit"),
}


def standing_ask(config: dict, system=None) -> str:
    """The choices that apply to every application and are not made yet, as one question; "" once made.
    One left = a Yes / No question: the question tool needs 2-4 options."""
    unset = [k for k in STANDING if config.get(k) is None]
    if not unset:
        return ""
    option = {k: STANDING[k][1] for k in unset}
    if "upload_on_apply" in option and getattr(system, "FILE_ON_CHOICE", False):
        option["upload_on_apply"] += f" ({system.NAME}, this form: as soon as the file is chosen)"
    if len(unset) == 1:
        (k,) = unset
        return (f"ask once, ONE clickable question - \"{option[k]}, on every application?\" Yes (Recommended) -> "
                f"{k}: {str(STANDING[k][0]).lower()} / No -> {str(not STANDING[k][0]).lower()}; save it in search "
                "settings, then prepare again")
    lines = [f"  - {option[k]} -> ticked {k}: {str(STANDING[k][0]).lower()}, unticked "
             f"{str(not STANDING[k][0]).lower()}" for k in unset]
    return ("ask once, ONE clickable multiSelect (recommended: tick all; none ticked or \"none\" typed = all "
            "unticked) - \"Do these for you on every application? Tick all that fit, then Submit\":\n"
            + "\n".join(lines) + "\n  save each in search settings, then prepare again")


def typed_note(system, answers: list[dict]) -> str:
    """A system whose boxes search its own list as they're typed: those words leave before Submit.
    By key or kind: an Ashby Location box of the employer's own has no key."""
    typed = [k for k in getattr(system, "SEARCHED_AS_TYPED", ()) if any(k in (a.get("key"), a["kind"]) for a in answers)]
    if typed and (other := getattr(system, "SEARCHED_WITH", "")):
        return (f"{system.NAME}: the {', '.join(typed)} boxes search {other}'s list as they're typed - "
                f"those words reach {other} during the fill, before Submit; say so when naming them")
    if typed:
        return (f"{system.NAME}: the {', '.join(typed)} boxes search {system.NAME}'s own list as they're typed - "
                "those words reach its site during the fill, before Submit; say so when naming them")
    return ""


def recorded_note(system) -> str:
    """A system whose page records the visit for an analytics company, typed boxes unmasked (measured): what's
    typed leaves as it is typed, whoever the form is for."""
    if who := getattr(system, "RECORDED_BY", ""):
        return (f"{system.NAME}: the page records the visit for {who} - every box as it is typed (name, email, phone, "
                "answers) and the resume's file name reach them during the fill, before Submit; say so before fill")
    return ""


def ai_note(answers: list[dict]) -> str:
    """A form asking the applicant to say whether AI helped: the AI names it and how the resume was made."""
    if any(questions.never_draft(a["title"]) == questions.AI_USE for a in answers):
        return (f"name it to the user: the form asks them to say whether AI helped ({questions.AI_USE}) - their "
                "resume was tailored with AI help in this chat; only they answer it, on the page, never drafted or ticked")
    return ""


def window_opener(system, step: str):
    """window.page_at for a system the window fills, else one plain line + the Chrome way."""
    from apply import window
    if why := window.REFUSED.get(system.NAME):
        sys.exit(f"not in the window: {system.NAME} - {why}; run {step} without --in-window")
    if system.NAME not in window.SYSTEMS:
        sys.exit(f"in the window: {', '.join(window.SYSTEMS)} only for now - run {step} without --in-window")
    return window.page_at


def copied_from(config: dict, url: str) -> tuple[str, str] | None:
    """(the employer's own posting link, its row's company) for a board's copy on the job list (apply/listing_copy.py)."""
    import store
    conn = store.connect(cfg.db_path(config))
    try:
        row = store.jobs_by_link(conn, url)
    finally:
        conn.close()
    if not row:
        return None
    title = row["title"] if row["source"] in listing_copy.TITLED else None
    return listing_copy.resolve(row["description"], config["api"]["base"], title=title)


def fill_on_forms_ask(config: dict, answers: list[dict]) -> str | None:
    """The once-ask for `self_identification.fill_on_forms`: only with a saved answer and a voluntary question."""
    selfid = config.get("self_identification") or {}
    saved = [k for k, v in selfid.items() if k not in questions.SELF_ID_SETTINGS and v is not None]
    if not (questions.asks_voluntary(answers) and saved and selfid.get("fill_on_forms") is None):
        return None
    return ("ask once: fill the user's saved voluntary answers (gender, pronouns, race, veteran, orientation, "
            "transgender, disability, armed forces) on forms, named before "
            "Submit? Yes -> self_identification.fill_on_forms: true in search settings, then prepare again; "
            "No -> false (asked on each form as now)")


def prepare(slug: str, url: str, in_window: bool = False) -> None:
    config = cfg.load()
    master = schema.load(cfg.resume_path(config, "master"))
    folder = job_dir(config, slug)
    system = systems.for_url(url)
    form = None if system else readahead.load(folder / tailor.JOB_DATA)
    if system is None and listing_copy.matches(url):
        # a board's copy (EchoJobs, Built In, Himalayas, startup.jobs, Wellfound, Jobgether): the job search's row of the employer's own system for the same posting
        if copy := copied_from(config, url):
            found, company = copy
            print(f"the posting is a copy - the employer's own posting is {found} (job list company: {company or 'none'}) - "
                  "name the real employer to the user before fill; a board's company name can be another firm's")
            url, system = found, systems.for_url(found)
        elif own := listing_copy.own_form(url):
            # the board's Apply isn't filled here (Built In, Wellfound, Jobgether): its steps, the user's
            sys.exit(own)
        else:
            sys.exit("this posting is a job board's copy (its Apply shows only to that board's signed-in users, or "
                     "behind its bot check), and the job search lists no copy from the employer's own site - ask the user to open the posting "
                     "(jobs.py open), find the employer's own posting, and give its link")
    if system is None and not systems.elsewhere(url) and not (form and form.get("found")):
        # an employer's careers page (Radancy): its Apply names the system - a plain read of the posting page
        try:
            found = careers_page.apply_link(url)
        except ValueError as e:
            sys.exit(f"{e} - nothing read; ask the user, then status set <job> closed if it is")
        if found:
            print(f"the posting's Apply leads to {found}")
            url, system = found, systems.for_url(found)
    opener = window_opener(system, "prepare") if in_window and system is not None else browser.page_at
    if system is None and not (form and form.get("found")):
        system_for(url)  # says why: filled another way, or not supported
    out = folder / tailor.JOB_DATA / questions.FILE
    old = questions.load(out)
    name, app_url = (system.NAME, system.application_url(url)) if system else (PASTE, url)
    same_form = old and old.get("url") == app_url
    before = old["questions"] if same_form else []
    reads = hasattr(system, "read")
    if in_window and reads:
        from apply import window
        if not window.holding():  # read off the tab the holder keeps
            return window.forward("prepare", slug, url)
    flag = " --in-window" if in_window else ""
    schools = master.get("education") or []
    if reads:  # a form read page by page, off the tab the user is on
        with opener(app_url, match=systems.tab_match(system, url)) as page:
            asked = system.read(page)
    elif system is None:
        asked = readahead.as_questions(form)
    else:  # one set of Education boxes per school on the resume (Greenhouse's Add another)
        try:
            asked = system.questions(url, len(schools)) if getattr(system, "EDUCATION_ENTRIES", False) else system.questions(url)
        except (ValueError, httpx.HTTPError) as e:  # posting taken down, or its page refused the read
            sys.exit(f"{system.NAME}: {e} - nothing read; ask the user, then status set <job> closed if it is")
    answers = drafted(config, master, asked, before, reads, slug)
    questions.save(out, {"system": name, "url": app_url, "questions": answers})
    where = f"{name} form" if system else f"{(form.get('provider') or 'this').title()} form, read ahead (no options captured)"
    print(f"{where} -> {out}: {len(answers)} questions, {len(questions.missing(answers))} required still blank")
    for a in answers:
        print(line(a))
    if note := upload_note(system, answers):
        print(note)
    if note := letter_note(answers):
        print(note)
    if note := typed_note(system, answers):
        print(note)
    if note := recorded_note(system):
        print(note)
    if note := ai_note(answers):
        print(note)
    if ask := fill_on_forms_ask(config, answers):
        print(ask)
    if ask := standing_ask(config, system):
        print(ask)
    print("Write answers into the file (file kind: answer = true only after the user said yes to uploading; a "
          f"question marked '{questions.YOURS}' or 'sensitive': the user's own answer, its source set to "
          f"'{questions.USER_SAID}'; one marked '{questions.SIGN_ON_PAGE}': left blank, the user ticks or signs it "
          f"there; one the user chooses to type on the page: blank, source '{questions.SIGN_ON_PAGE}'), then: uv run app/jobs.py apply-form {'fill' if system else 'paste'} {slug}{flag if system else ''}")


def job_in_us(config: dict, slug: str) -> bool:
    """The job search lists this job in the US. A pasted posting has no row: False, its country stays asked."""
    import store
    conn = store.connect(cfg.db_path(config))
    try:
        row = conn.execute("SELECT countries FROM jobs WHERE public_slug = ?", (store.key_for(conn, slug),)).fetchone()
    except LookupError:
        return False
    finally:
        conn.close()
    return bool(row and row["countries"]) and "us" in json.loads(row["countries"])


def drafted(config: dict, master: dict, asked: list[dict], before: list[dict], reads: bool, slug: str) -> list[dict]:
    """The form's questions answered from the resume, search settings and saved answers; a system read
    page by page keeps the pages read before (questions.merge)."""
    keeping = config.get("saved_answers")
    answers = questions.draft(asked, master["contact"], before, config, master.get("career_break"),
                              saved_answers.load() if keeping else [], master.get("education") or [],
                              any(questions.JOB_COUNTRY.search(q["title"].casefold()) for q in asked) and job_in_us(config, slug))
    return questions.merge(before, answers) if reads else answers


def paste(slug: str) -> None:
    """A system the program can't fill: the answers as a page the user pastes from, in order."""
    config = cfg.load()
    folder = job_dir(config, slug)
    data = questions.load(folder / tailor.JOB_DATA / questions.FILE)
    if data is None:
        sys.exit(f"no answers yet; run: uv run app/jobs.py apply-form prepare {slug} <link>")
    refuse(data["questions"], job_company(folder))
    out = ["# Application answers", "",
           "Paste each into the form, in this order. Options weren't read ahead - for a choice, pick the one "
           "that means your answer (the page may word it longer, e.g. \"No, I do not require sponsorship...\").",
           "Check every answer on the page before you click Submit.", ""]
    resume = resume_for(config, folder)
    upload = f"(upload {Path(resume).name} from this job's folder)" if resume else "(upload your resume PDF here)"
    for a in data["questions"]:
        answer = a.get("answer")
        shown = upload if a["kind"] == "file" and answer is True else (
            "(yours to answer on the page)" if questions.blank(answer) or answer is True
            else ", ".join(answer) if isinstance(answer, list) else str(answer))
        # question = the employer's words, inert; answer = the user's, pasted as is
        out += [f"**{inert_md(a['title'])}**{' (required)' if a['required'] else ''}", "", shown, ""]
    path = folder / ANSWERS_FILE
    path.write_text("\n".join(out), encoding="utf-8")
    print(f"written: {path}")
    remember(config, folder, data)


def never_mention(qs: list[dict], company: str = "", notes: dict | None = None) -> tuple[list[str], list[str]]:
    """(fails, warnings): the user's never-mention words in the answers. An AI-written answer with a
    quoted term fails; the user's own words ("you said") only warn - ask them."""
    fails, warns = [], []
    for a in qs:
        answer = a.get("answer")
        if questions.blank(answer) or isinstance(answer, bool):
            continue
        text = ", ".join(map(str, answer)) if isinstance(answer, list) else str(answer)
        f, w = about.never_check(text, company=company, notes=notes)
        own = str(a.get("source") or "").startswith(questions.USER_SAID)
        title = a["title"] or questions.UNTITLED
        fails += [f"{title}: {m}" for m in f if not own]
        warns += [f"{title}: {m}" for m in w]
        if own:
            warns += [f"{title}: {m} - it is the user's own answer; ask them, never change it" for m in f]
    return fails, warns


def job_company(folder: Path) -> str:
    """The employer of this job folder (its saved posting), '' when unreadable."""
    try:
        return str(json.loads((folder / tailor.JOB_DATA / "jd.json").read_text(encoding="utf-8")).get("company") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def refuse(qs: list[dict], company: str = "") -> None:
    """Answers nothing may type: the AI's on the user's own questions, any on agreeing or signing."""
    fails, warns = never_mention(qs, company=company)
    for w in warns:
        print(f"warning: {w}")
    if fails:
        sys.exit("never-mention words in answers the AI wrote - take them out: " + "; ".join(fails))
    if bad := questions.on_page(qs):
        sys.exit("the user ticks or signs these on the page themselves - clear the answer: "
                 + "; ".join(a["title"] or questions.UNTITLED for a in bad))
    if bad := questions.unvouched(qs):
        sys.exit("only the user answers these - ask them, set source 'you said': " + "; ".join(a["title"] for a in bad))
    if bad := questions.too_long(qs):
        sys.exit("longer than the box takes - the page would cut it off; shorten it (the user's own answer: "
                 "with them): " + "; ".join(f"{a['title']} ({len(a['answer'])} of {a['max_chars']})" for a in bad))


def page_text(page) -> str:
    try:
        return page.locator("body").inner_text(timeout=10000)
    except Exception:  # unreadable page: the form wait below says what's wrong
        return ""


def fill(slug: str, in_window: bool = False) -> None:
    config = cfg.load()
    folder = job_dir(config, slug)
    saved = folder / tailor.JOB_DATA / questions.FILE
    data = questions.load(saved)
    if data is None:
        sys.exit(f"no answers yet; run: uv run app/jobs.py apply-form prepare {slug} <link>")
    if data.get("system") == PASTE:
        sys.exit(f"this form can't be filled here - write the answers to paste: uv run app/jobs.py apply-form paste {slug}")
    refuse(data["questions"], job_company(folder))
    system = system_for(data["url"])
    # trial, off by default (apply/window.py): only systems checked in the window's tab
    opener = window_opener(system, "fill") if in_window else browser.page_at
    per_page = getattr(system, "PER_PAGE", False)
    if in_window:
        from apply import window
        if per_page and not window.holding():  # the user's own tab, kept by the holder between pages
            return window.forward("fill", slug)
    flag = " --in-window" if in_window else ""
    if not per_page and (gaps := questions.missing(data["questions"])):
        sys.exit("required questions still blank: " + "; ".join(a["title"] for a in gaps))
    resume = resume_for(config, folder)
    letter = next((str(p) for p in folder.glob("*_Cover_Letter.pdf")), None)
    if resume is None and any(q["kind"] == "file" and q.get("answer") is True for q in data["questions"]):
        pdfs = [p.name for p in folder.glob("*_Resume.pdf")]
        print(f"no resume uploaded: {'several resume PDFs in ' + folder.name + ' - ' + ', '.join(pdfs) if pdfs else 'no tailored resume PDF in ' + folder.name} "
              "- the user uploads one by hand, or make the resume again")
    # a multi-page form: the user's own tab, where they are - a fresh tab is page 1 again
    match = systems.tab_match(system, data["url"]) if per_page else None
    # pressing Next / Continue ourselves: the user's yes (continue_on_apply), a system that names its button
    going = per_page and config.get("continue_on_apply") is True and hasattr(system, "NEXT")
    master = schema.load(cfg.resume_path(config, "master")) if going and hasattr(system, "read") else None
    waiting, moved, sent = [], 0, []
    # a system that reads page by page keeps earlier pages' questions in the file: its own word on the last page
    tells = per_page and hasattr(system, "more_pages")
    with opener(data["url"], match=match) as page:
        # a closed posting never shows its form: say so instead of timing out on it
        if said := closed(page, system, data["url"]):
            sys.exit(f"{said} - nothing filled; ask the user, then status set <job> closed if it is")
        open_form(page, system, data["url"])
        for _ in range(MAX_PAGES):
            shown = set(system.ids_on_page(page)) if per_page else set()
            if per_page:  # blank on this page blocks it; blank on another page waits for that page
                gaps = [a for a in questions.missing(data["questions"]) if a["id"] in shown]
                if gaps:
                    sys.exit("required questions on this page still blank: " + "; ".join(a["title"] for a in gaps))
            report, extra = fill_page(page, system, data["questions"], resume, letter)
            sent += on_choice(system, data["questions"], report)
            lines, other = page_report(data["questions"], report, shown, per_page)
            print("\n".join(lines))
            # a system that presses only some pages' button (iCIMS: its start box): the rest are the user's
            if going and hasattr(system, "next_button") and system.next_button(page) is None:
                going = False
            if not going:
                break
            if why := held(data["questions"], report, shown, extra) or go_on(page, system):
                print(f"stopped on this page: {why} - once it's sorted: uv run app/jobs.py apply-form fill {slug}{flag}")
                break
            moved += 1
            questions.save(saved, data)
            if master is not None:  # the next page's questions, answered from what's on file
                data["questions"] = drafted(config, master, system.read(page), data["questions"], True, slug)
                questions.save(saved, data)
            now = set(system.ids_on_page(page))
            print(f"pressed Next / Continue - on to the next page ({len(now)} question(s) on it)")
            if waiting := [q for q in data["questions"] if q["id"] in now and for_the_user(q)]:
                break
        else:
            print(f"stopped after {MAX_PAGES} pages in one go - the user checks where the form is")
        more = system.more_pages(page) if tells else bool(other)
    if waiting:  # moved on to a page with questions only the user answers: ask, then fill again
        for q in waiting:
            print(line(q))
        print("stopped on this page: the user's to answer - ask them, write the answers into the file, then: "
              f"uv run app/jobs.py apply-form fill {slug}{flag}")
        extra = []
    if more and not going:
        blank = [] if tells else [q["title"] for q in questions.missing(other)]
        print(("more pages follow" if tells else f"{len(other)} question(s) on other pages")
              + " - the user checks this page and clicks Next / Continue "
              "themselves (never us), then: " + (f"uv run app/jobs.py apply-form prepare {slug} \"{data['url']}\"{flag}, then " if hasattr(system, "read") else "")
              + f"uv run app/jobs.py apply-form fill {slug}{flag}"
              + (f"; still blank there: {'; '.join(blank)}" if blank else ""))
    if extra:
        print(f"  {len(extra)} question(s) on the page not in the answers file - user answers them on screen")
    remember(config, folder, data)
    passed = (f" The {moved} page(s) passed went to the employer's site as each was passed (continue_on_apply) - "
              "name them at handover;" if moved else "")
    chosen = (f" {'; '.join(sent)}: the file went to the employer's site when it was put in its box - say so at "
              "handover;" if sent else "")
    click = "Next (this page goes to the employer's site then, at the latest)" if more and getattr(system, "NEXT_SENDS", False) else "Submit"
    print(f"{'The Job Finder window shows' if in_window else 'Chrome is open on'} the filled form.{passed}{chosen} "
          f"Nothing {'more ' if moved or sent else ''}is sent until the user clicks {click}.")
    if in_window and (note := window.AT_SUBMIT.get(system.NAME)):
        print(f"note: {note}")
    if not more and not waiting:  # last page filled: the ask goes out now, not once they come back
        status.filled(folder, config)


def on_choice(system, qs: list[dict], report: list[tuple]) -> list[str]:
    """Titles of the file boxes filled on a system that sends a file the moment it is chosen."""
    if not getattr(system, "FILE_ON_CHOICE", False):
        return []
    done = {id for id, result in report if result == "ok"}
    return [q["title"] for q in qs if q["kind"] == "file" and q["id"] in done]


def for_the_user(q: dict) -> bool:
    """A blank question that keeps fill from going on by itself: required, or one only the user answers
    even when optional (sensitive, voluntary, pay, consent, AI use - ticked or typed by them)."""
    if not questions.blank(q.get("answer")):
        return False
    source = q.get("source") or ""
    if not q["required"] and (source.startswith(questions.USER_SAID) or source == questions.TEXTS_OFF):
        return False  # optional, left blank because they said so (owner 2026-10-26)
    return q["required"] or " - sensitive: " in source or f" - {questions.SIGN_ON_PAGE}: " in source \
        or questions.never_draft(q["title"]) is not None


def held(qs: list[dict], report: list[tuple], shown: set, extra: list) -> str | None:
    """Why the filled page stays for the user, or None when nothing on it is left for them."""
    required = {q["id"] for q in qs if q["required"]}
    # FAIL anywhere; ASK on a required box (an optional one's ASK - a skill not on the form's list - is told,
    # and the page's own check after Next stops on anything it can't go without)
    if bad := [id for id, result in report
               if result.startswith("FAIL") or (result.startswith("ASK") and id in required)]:
        return f"{len(bad)} answer(s) didn't take - see the lines above"
    if mine := [q["title"] or questions.UNTITLED for q in qs if q["id"] in shown and for_the_user(q)]:
        return "left for the user: " + "; ".join(mine)
    if extra:
        return f"{len(extra)} question(s) on the page not in the answers file"
    return None


def next_button(page, system):
    """The page's one way on (system NEXT) when its label is Next / Continue / Save and Continue, else
    None: none or several shown, or Submit, Review, Apply - those are the user's. A system whose button sits
    in a frame finds it itself (optional `next_button(page)`, same rule)."""
    if hasattr(system, "next_button"):
        return system.next_button(page)
    found = page.locator(system.NEXT).filter(visible=True)
    if found.count() != 1 or not CONTINUE.match(found.first.inner_text()):
        return None
    return found.first


def spot(page, system) -> str:
    """Where the form is: the system's step name (Workday, Taleo), else the address."""
    return f"{page.url} {system.step(page)}" if hasattr(system, "step") else page.url


def go_on(page, system) -> str | None:
    """Press the page's Next / Continue -> None once the next page shows, else why not: no such button
    (the last page), the page's own error words (optional page_errors), or no change in MOVE_MS."""
    button = next_button(page, system)
    if button is None:
        return NO_WAY_ON
    before = spot(page, system)
    if hasattr(page, "bring_to_front"):  # a page behind other windows sent no Save for 40 s+ (workday.md #Widgets)
        page.bring_to_front()
    button.click()
    for _ in range(MOVE_MS // 500):
        page.wait_for_timeout(500)
        if hasattr(system, "page_errors") and (said := system.page_errors(page)):
            return "the page says: " + "; ".join(said)
        # a step name blank mid-change (Workday redraws the page) is no new page yet
        if spot(page, system) != before and (not hasattr(system, "step") or system.step(page)):
            page.locator(system.READY).first.wait_for(timeout=30000)
            return None
    return f"the page didn't move on {MOVE_MS // 1000} s after Next / Continue"


def closed(page, system=None, url: str | None = None) -> str | None:
    """Why the form isn't there - a closed posting's own words, else the system's own record
    (optional `closed(url)`: Ashby's closed page says only "Page not found") - or None. Its form on
    the page => open, whatever the text says (privacy notices talk about filled positions too) - unless
    the system can tell its own gone page apart (optional `gone(page, url)`: iCIMS shows its job search,
    boxes and all, in place of a closed posting's start box)."""
    if system is not None and url and hasattr(system, "gone") and (said := system.gone(page, url)):
        return said
    if system is not None:
        try:
            page.locator(system.READY).first.wait_for(timeout=10000)
            return None
        except Exception:
            pass  # no form came up: the page's own words decide
    if said := CLOSED.search(page_text(page)):
        return f"the posting says it's closed (\"{said.group()}\")"
    if url and hasattr(system, "closed"):
        return system.closed(url)
    return None


def open_form(page, system, url: str) -> None:
    if hasattr(system, "recover"):  # optional: the link landed somewhere without the form
        system.recover(page, url)
    page.locator(system.READY).first.wait_for(timeout=30000)


def put(page, system, q: dict, file: str | None) -> str:
    """One answer into its box -> what took; one stuck box never stops the rest."""
    try:
        return system.fill(page, q, file)
    except Exception as e:
        return f"FAIL {type(e).__name__}: {str(e).splitlines()[0][:120]}"


def fill_page(page, system, qs: list[dict], resume: str | None, letter: str | None, before=None) -> tuple[list, list]:
    """Every answered question typed into the page as it stands -> (report [(id, result)], ids on
    the page the file lacks). One path for fill and try (lab): what try proves is what fill does.
    `before(q)`: called as each box is filled (try names the box a blocked request came from)."""
    report = []
    # resume first: an upload must never re-trigger anything over typed answers
    for q in sorted(qs, key=lambda q: q["kind"] != "file"):
        if questions.blank(q.get("answer")):
            continue
        if before:
            before(q)
        report.append((q["id"], put(page, system, q, letter if q.get("key") == "cover_letter" else resume)))
    if before:
        before(None)
    report = recheck(page, system, qs, report, resume)
    known = {q["id"] for q in qs}
    return report, [i for i in system.ids_on_page(page) if i not in known]


def page_report(qs: list[dict], report: list[tuple], shown: set, per_page: bool) -> tuple[list[str], list[dict]]:
    """Lines fill prints for the page: one per box filled (LATER ones left out), required count ->
    (lines, questions on other pages - per-page systems only)."""
    later = {id for id, result in report if result.startswith(questions.LATER)}
    # by id: one title can name two questions ("Phone" on two pages)
    title = {q["id"]: q["title"] for q in qs}
    lines = [f"  [{result}] {title[id]}" for id, result in report if id not in later]
    done = {id for id, result in report if result == "ok"}
    here = ({id for id, _ in report if id not in later} | shown) if per_page else {q["id"] for q in qs}
    required = [q for q in qs if q["required"] and q["id"] in here]
    left = [q["title"] for q in required if q["id"] not in done]
    count, todo = f"{len(required) - len(left)} of {len(required)}", f" - still to do on the page: {'; '.join(left)}" if left else ""
    if per_page:
        lines.append(f"this page: {count} required answered{todo}")
    elif required:
        lines.append(f"required answered {count}{todo}")
    return lines, [q for q in qs if q["id"] not in here] if per_page else []


def recheck(page, system, qs: list[dict], report: list[tuple], resume: str | None) -> list[tuple]:
    """Answers that showed then dropped before Submit (a user saw two flagged empty on Ashby,
    2026-10; every Greenhouse dropdown empty though filled ok, plan-29g.20): once the form has had
    time to save, read each back off the page; the ones gone are filled again once, one wait for
    all, still gone -> FAIL so the user fills it by hand. Systems without `holds` are left as filled."""
    if not hasattr(system, "holds"):
        return report
    by_id = {q["id"]: q for q in qs}

    def gone(rows):
        out = set()
        for id, result in rows:
            if result != "ok" or by_id[id]["kind"] == "file":
                continue
            try:
                held = system.holds(page, by_id[id])
            except Exception:  # unreadable = not shown: never an ok the page doesn't back
                held = False
            if not held:
                out.add(id)
        return out

    page.wait_for_timeout(SETTLE_MS)
    if not (dropped := gone(report)):
        return report
    report = [(id, put(page, system, by_id[id], resume) if id in dropped else result) for id, result in report]
    page.wait_for_timeout(SETTLE_MS)
    still = gone([(id, result) for id, result in report if id in dropped])
    return [(id, "FAIL answer dropped after filling - fill it by hand" if id in still else result) for id, result in report]


def remember(config: dict, folder: Path, data: dict) -> None:
    """The user's own answers on this form, kept for the next one - only after they said yes."""
    if config.get("saved_answers"):
        n = saved_answers.keep(data["questions"], "Job " + folder.name.split(" - ")[0], "", date.today().isoformat())
        if n:
            print(f"kept {n} of the user's answers for next time (My Settings/Saved answers.yml)")


def main() -> None:
    ap = argparse.ArgumentParser(description="fill a job application in Chrome, stopping before Submit")
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("prepare", help="read the form's questions, answer what the resume states")
    p.add_argument("slug")
    p.add_argument("url")
    p.add_argument("--in-window", action="store_true", help="(trial) read a multi-page form off the Job Finder "
                   "window's tab, as fill --in-window fills it")
    f = sub.add_parser("fill", help="open Chrome and fill the form from the answers file")
    f.add_argument("slug")
    f.add_argument("--in-window", action="store_true", help="(trial, Greenhouse, Ashby, Lever, JazzHR, BambooHR, Manatal, "
                   "Breezy, Teamtailor, Oracle, iCIMS + Paylocity, off by default) fill in a tab of the Job Finder window "
                   "instead of Chrome")
    sub.add_parser("hold", help="(started by fill / prepare --in-window) stay on a multi-page form's window tab "
                   "between runs")
    sub.add_parser("let-go", help="the window's form helper lets go of the tabs it keeps and stops")
    sub.add_parser("chrome-watch", help="(started with Job Finder's Chrome, Mac) quit it once its last window closes")
    t = sub.add_parser("paste", help="a form that can't be filled here: answers to paste -> Application answers.md")
    t.add_argument("slug")
    m = sub.add_parser("measure", help="(developers) safe look at a live form: throwaway Chrome, every write "
                       "blocked, canary first -> .data/measure/")
    m.add_argument("url")
    m.add_argument("--click", action="append", default=[], help="exact visible text to click first (Apply ...)")
    tr = sub.add_parser("try", help="(developers) a system's filler on a live form: synthetic answers, same block + "
                       "canary as measure, never Submit")
    tr.add_argument("url")
    tr.add_argument("--next", action="store_true", help="then press the one Next / Continue button (block on)")
    tr.add_argument("--no-upload", action="store_true", help="leave file boxes: a page whose upload is blocked "
                    "can break the rest of the form (Workable)")
    tr.add_argument("--upload-errors", action="store_true", help="first choose a wrong-type + an empty file in the "
                    "resume box, keep what the page says")
    sv = sub.add_parser("survey", help="(developers) question kinds on many Ashby + Lever forms: one plain read per "
                        "link, paced, counts only -> .data/measure/")
    sv.add_argument("links", type=Path, help="file of posting links, one per line")
    wf = sub.add_parser("workday-fixture", help="(developers) a Workday step's window.__jf.snapshot() -> anonymised "
                        "app/tests/fixtures/workday/<step>.json, employer names -> .data/measure/tenants.txt")
    wf.add_argument("json", type=Path, help="file holding what snapshot() returned")
    args = ap.parse_args()
    if args.step == "workday-fixture":
        from apply import workday_fixture
        return workday_fixture.fixture(args.json)
    if args.step == "survey":
        from apply import survey
        return survey.survey(args.links)
    if args.step == "measure":
        from apply import lab
        return lab.measure(args.url, args.click)
    if args.step == "try":
        from apply import trial
        return trial.trial(args.url, args.next, upload=not args.no_upload, probe=args.upload_errors)
    if args.step in ("hold", "let-go"):
        from apply import window
        return window.hold() if args.step == "hold" else window.let_go_all()
    if args.step == "chrome-watch":
        return browser.watch()
    {"prepare": lambda: prepare(args.slug, args.url, args.in_window), "fill": lambda: fill(args.slug, args.in_window),
     "paste": lambda: paste(args.slug)}[args.step]()


if __name__ == "__main__":
    main()
