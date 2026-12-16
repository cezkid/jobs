import copy
import json
from datetime import date

import pytest

import cfg
from resume import handoff, jd, jobfit, schema, tailor
from test_tailor import EXAMPLE, pasted

TODAY = date(2026, 12, 11)
REQUIREMENTS = [
    ("5+ years Vue", "required"),
    ("12+ years of software engineering", "required"),
    ("Experience building search or retrieval features", "required"),
    ("Strong communication skills", "required"),
    ("Must be authorized to work in the US", "required"),
    ("GraphQL is a plus", "preferred"),
    ("Kubernetes is a plus", "required"),
]
JOB = {"public_slug": "senior-vue-acme-x1", "title": "Senior Vue Engineer, Search", "company": "Acme",
       "url": "https://jobs.ashbyhq.com/acme/1", "source": "ashby", "text": "Build search UI with Vue.",
       "requirements": [{"text": t, "priority": p} for t, p in REQUIREMENTS], "enrichment": {}, "reality": {}}
VUE, YEARS, SEARCH, TRAIT, PERMIT, GRAPHQL, WISH = range(len(REQUIREMENTS))


def ask(requirement, weight, shown, evidence=(), note=""):
    return {"requirement": requirement, "weight": weight, "shown": shown, "evidence": list(evidence), "note": note}


GOOD = {"asks": [
    ask(VUE, "must", "yes", ["acme-inp", "skills:Vue"]),
    ask(YEARS, "must", "partly", ["acme-rag-search"], "Your dated jobs show 7 years, the posting asks 12."),
    ask(SEARCH, "matters", "yes", ["acme-rag-search"]),
    ask(TRAIT, "minor", "cant_tell"),
    ask(PERMIT, "must", "cant_tell"),
    ask(GRAPHQL, "minor", "no"),
    ask(WISH, "minor", "no"),
]}


@pytest.fixture
def master() -> dict:
    return copy.deepcopy(schema.load(EXAMPLE))


def changed(index, **fields) -> dict:
    answer = copy.deepcopy(GOOD)
    answer["asks"][index].update(fields)
    return answer


def one_line(text, priority="required", **fields) -> tuple[dict, dict]:
    job = {**JOB, "requirements": [{"text": text, "priority": priority}]}
    return job, {"asks": [{**ask(0, "matters", "no"), **fields}]}


def test_a_read_resting_on_cited_lines_passes(master):
    assert jobfit.check(master, JOB, GOOD, TODAY) == []


def test_task_carries_no_contact_block(master):
    data = json.loads(jobfit.payload(master, JOB))
    assert "contact" not in data["resume_details"]
    assert [r["index"] for r in data["job"]["requirements"]] == list(range(len(REQUIREMENTS)))


@pytest.mark.parametrize("answer, said", [
    ({"asks": GOOD["asks"][1:]}, "requirement 0 missing"),
    ({"asks": [*GOOD["asks"], GOOD["asks"][0]]}, "requirement 0 listed twice"),
    ({"asks": [*GOOD["asks"], ask(len(REQUIREMENTS), "minor", "no")]}, "out of range"),
    (changed(VUE, evidence=[]), "shown yes needs evidence"),
    (changed(VUE, evidence=["acme-made-up"]), "not a bullet id in the resume details"),
    (changed(VUE, evidence=["skills:GraphQL"]), "not a master skills item"),
    (changed(VUE, evidence=["certifications[0]"]), "out of range"),
    (changed(GRAPHQL, evidence=["acme-inp"]), "shown no takes no evidence"),
    (changed(TRAIT, evidence=["acme-inp"]), "shown cant_tell takes no evidence"),
    (changed(YEARS, note=" "), "shown partly needs a note"),
    (changed(VUE, weight="critical"), "weight 'critical' is not one of"),
    (changed(VUE, shown="maybe"), "shown 'maybe' is not one of"),
])
def test_shape_and_refs_that_name_nothing_fail(master, answer, said):
    assert any(said in v for v in jobfit.check(master, JOB, answer, TODAY))


def test_education_ref_stands(master):
    assert jobfit.check(master, *one_line("Bachelor's degree", shown="yes", evidence=["education[0]"]), TODAY) == []


# the resume's own dates refuse it: 7 dated years never show 12, and the read may not leave the miss out
@pytest.mark.parametrize("fields, said", [
    ({"shown": "yes", "note": ""}, "fall short here"),
    ({"shown": "cant_tell", "evidence": [], "note": ""}, "fall short here"),
    ({"weight": "minor"}, "is a condition"),
])
def test_a_miss_the_resume_dates_show_cannot_be_read_away(master, fields, said):
    [violation] = jobfit.check(master, JOB, changed(YEARS, **fields), TODAY)
    assert "requirement 1" in violation and said in violation


# an inferred gap never counts: a trait or a form question is can't tell, never missing
@pytest.mark.parametrize("index", [TRAIT, PERMIT])
def test_a_line_no_resume_answers_is_never_a_gap(master, index):
    [violation] = jobfit.check(master, JOB, changed(index, shown="no"), TODAY)
    assert f"requirement {index}" in violation and "cant_tell" in violation


# a form question on the same line as a degree the resume lacks: the degree is a real gap
def test_a_visible_miss_on_a_form_line_is_still_a_gap(master):
    job, answer = one_line("Master's degree; must be authorized to work in the US", weight="must")
    assert jobfit.never_a_gap(job["requirements"][0]["text"])
    assert jobfit.check(master, job, answer, TODAY) == []


# words a trait or a form question shares with real work: the ask is the experience, so it can be missing or a must
@pytest.mark.parametrize("text", [
    "Experience with ITAR and EAR export control compliance",
    "Experience with relocation services and global mobility",
    "Experience in internal communications and media relations",
    "Experience ensuring data integrity in pipelines",
])
def test_experience_of_the_thing_is_a_work_ask(master, text):
    assert jobfit.check(master, *one_line(text, weight="must"), TODAY) == []


# importance comes from the posting's wording: a wish or a trait is never a condition, whatever its tag
@pytest.mark.parametrize("index", [TRAIT, GRAPHQL, WISH])
def test_a_wish_or_trait_is_never_a_must(master, index):
    [violation] = jobfit.check(master, JOB, changed(index, weight="must", shown="cant_tell"), TODAY)
    assert f"requirement {index}" in violation and "condition" in violation


def test_a_preferred_line_that_says_must_can_be_a_condition(master):
    assert jobfit.check(master, *one_line("Must know Terraform", "preferred", weight="must"), TODAY) == []
    [violation] = jobfit.check(master, *one_line("Terraform", "preferred", weight="must"), TODAY)
    assert "condition" in violation


# the note reaches the person: what the lines show, never advice or what an employer does
@pytest.mark.parametrize("note", [
    "You will be rejected; add a PhD to your resume and apply now.",
    "Recruiters are unlikely to pass this.",
    "x" * (jobfit.NOTE_CHARS + 1),
])
def test_a_note_that_advises_or_predicts_fails(master, note):
    [violation] = jobfit.check(master, JOB, changed(YEARS, note=note), TODAY)
    assert "requirement 1: note" in violation


def read_of(*asks) -> dict:
    job = {**JOB, "requirements": [{"text": f"ask {i}", "priority": "required"} for i in range(len(asks))]}
    return jobfit.result(job, {"asks": [ask(i, w, s, ["acme-inp"] if s in ("yes", "partly") else [])
                                        for i, (w, s) in enumerate(asks)]})


@pytest.mark.parametrize("asks, label", [
    ([("must", "yes"), ("matters", "yes"), ("matters", "no")], "most"),
    # one must with nothing behind it: never "most", however much else is backed
    ([("must", "no"), ("matters", "yes"), ("matters", "yes"), ("matters", "yes")], "some"),
    # the label never disagrees with its count: 20 of 22 backed is not "few" (2 musts missing read so before)
    ([("must", "no")] * 2 + [("matters", "yes")] * 20, "some"),
    ([("matters", "partly"), ("matters", "partly"), ("matters", "no")], "some"),
    # "most" has to hold on the fully backed asks alone: 4 of 9 with 4 partly read "most ... 4 of 9" (2026-12-11)
    ([("matters", "yes")] * 4 + [("matters", "partly")] * 4 + [("matters", "no")], "some"),
    ([("matters", "yes"), ("matters", "no"), ("matters", "no"), ("matters", "no")], "few"),
    # can't tell and minor lines are not counted either way
    ([("must", "yes")] * 3 + [("must", "cant_tell"), ("minor", "no"), ("minor", "no")], "most"),
    # too few counted asks carry no label: "1 of 1" is no perfect fit, "0 of 1" no verdict
    ([("matters", "yes")], None),
    ([("must", "no"), ("minor", "no")], None),
    ([("must", "cant_tell"), ("minor", "no")], None),
])
def test_label_is_counted_by_code(asks, label):
    assert read_of(*asks)["label"] == label


def test_said_in_plain_words_with_their_own_lines(master):
    lines = jobfit.said(master, jobfit.result(JOB, GOOD), "remote · $160k")
    assert lines[0] == "Your resume backs most of what this job asks: 2 of 3 asks that matter, 1 more partly."
    text = "\n".join(lines)
    assert '"5+ years Vue" - your resume: "Cut checkout INP' in text
    assert "(the posting makes it a condition)" in text and "the posting asks 12." in text
    # a condition the resume cannot answer is named, never dropped into a count
    assert 'Conditions a resume does not answer - yours to check:\n  "Must be authorized to work in the US"' in text
    assert "Not counted: 1 line a resume does not answer" in text and lines[-1] == "Also: remote · $160k"
    # no number score, no prediction of what the employer does, no arrows in words for the person
    assert not any(w in text.lower() for w in ("score", "screened", "rejected", "chance", "<-", "->"))


def test_too_little_to_tell_says_so(master):
    read = jobfit.result(JOB, {"asks": [ask(i, "minor", "cant_tell") for i in range(len(REQUIREMENTS))]})
    assert jobfit.said(master, read)[0] == "This posting names too little to tell how your resume fits it."
    assert jobfit.said(master, read_of(("matters", "yes")))[0] == \
        "This posting names too little to tell how your resume fits it: 1 of 1 asks that matter."


def test_fit_folder_is_never_a_path():
    root = cfg.ROOT / ".data" / "fit"
    assert jobfit.fit_dir("../../outside").parent == root and jobfit.fit_dir("..").name == "posting"


def fit_job(tmp_path, monkeypatch):
    config, posting = pasted(tmp_path, monkeypatch)
    tailor.write_json(tailor.posting_files(posting)[1], {k: JOB[k] for k in ("title", "company", "requirements")})
    return config, posting


def test_prepare_then_check_makes_no_job_folder_and_no_job_number(tmp_path, monkeypatch, capsys):
    config, posting = fit_job(tmp_path, monkeypatch)
    jobfit.prepare(config, None, posting, JOB["url"])
    out = capsys.readouterr().out
    [data] = (tmp_path / ".data" / "fit").iterdir()
    # a pasted posting: a number here would name a job that status and tailor cannot find
    assert "pasted posting: it gets a job number when a resume is made for it" in out
    assert f'job-fit check "{data.name}"' in out and not (tmp_path / "My Jobs").exists()

    tailor.write_json(data / "fit.json", GOOD)
    assert jobfit.checked(config, data.name) == 0
    out = capsys.readouterr().out
    assert "Senior Vue Engineer, Search | Acme" in out and "Your resume backs most of what this job asks" in out
    assert json.loads((data / "result.json").read_text(encoding="utf-8"))["label"] == "most"

    # a later failed check, or a new task, leaves no stale result behind
    tailor.write_json(data / "fit.json", changed(YEARS, shown="yes", note=""))
    assert jobfit.checked(config, data.name) == 1 and not (data / "result.json").exists()


# 3rd failed check: the stop line falls back to what code alone can say (word match + visible misses)
def test_third_failed_check_stops_with_the_word_match(tmp_path, monkeypatch, capsys):
    config, posting = fit_job(tmp_path, monkeypatch)
    jobfit.prepare(config, None, posting, JOB["url"])
    [data] = (tmp_path / ".data" / "fit").iterdir()
    tailor.write_json(data / "fit.json", changed(YEARS, shown="yes", note=""))
    for _ in range(handoff.STOP_AFTER):
        assert jobfit.checked(config, data.name) == 1
    out = capsys.readouterr().out
    assert "STOP" in out and "By word match alone, less sure than a read" in out
    assert not (data / "result.json").exists()


def test_a_listed_posting_without_requirements_returns_to_the_fit_read(tmp_path, monkeypatch, capsys):
    config, _ = pasted(tmp_path, monkeypatch)

    def no_requirements(*_args):
        e = jd.NoRequirements("senior-payroll-analyst: enrichment.requirements empty")
        e.job = {"public_slug": "senior-payroll-analyst", "title": "Senior Payroll Analyst", "company": "Acme",
                 "url": "https://acme.example/jobs/1", "text": "Requirements: 5 years of payroll."}
        raise e

    monkeypatch.setattr(jd, "fetch", no_requirements)
    jobfit.prepare(config, "senior-payroll-analyst", None, "")
    saved = tmp_path / ".data" / "postings" / "senior-payroll-analyst.txt"
    assert f'job-fit prepare --posting "{saved}" --url "https://acme.example/jobs/1"' in capsys.readouterr().out
    assert not (cfg.ROOT / ".data" / "fit").exists()
    # the posting step of a fit read never offers a resume to send when it stops
    assert handoff.read_fails(tailor.posting_files(saved)[1])["fallback"] == ""


# every way out of a fit read names the fit read's own posting step, never tailor's (which makes a job folder)
def test_exits_on_the_fit_path_name_job_fit(tmp_path, monkeypatch):
    config, _ = pasted(tmp_path, monkeypatch)
    for step in (lambda: tailor.slug_for(config, "https://elsewhere.example/job", "job-fit"),
                 lambda: jobfit.checked(config, "https://elsewhere.example/job")):
        with pytest.raises(SystemExit) as exited:
            step()
        assert "job-fit posting" in str(exited.value) and "tailor posting" not in str(exited.value)
    monkeypatch.setattr(jd, "fetch", lambda *_a: (_ for _ in ()).throw(jd.NoRequirements("x: empty")))
    with pytest.raises(SystemExit) as exited:
        jobfit.prepare(config, "x", None, "")
    assert "job-fit posting" in str(exited.value)


# a certification asked by count, none on the resume: a fact in the file, never read away as "yes"
def test_a_certification_the_resume_never_shows_is_a_visible_miss(master):
    master["certifications"] = []
    job, answer = one_line("Requires at least one certification in the current platform", weight="must", shown="yes")
    assert "certification" in jobfit.visible_miss(master, job["requirements"][0], TODAY)
    assert any("certifications fall short" in v for v in jobfit.check(master, job, answer, TODAY))
