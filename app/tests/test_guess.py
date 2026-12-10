from datetime import date

import pytest

from resume import guess

TODAY = date(2026, 12, 10)


def resume(title="Software Engineer", start="2019-06", bullets=("Built checkout UI in React and TypeScript",), **extra):
    master = {"contact": {"name": "Jane Doe", "location": "Springfield, IL"},
              "roles": [{"company": "Acme Inc.", "title": title, "start": start, "end": "present",
                         "bullets": [{"claim": b} for b in bullets]}]}
    master.update(extra)
    return master


@pytest.mark.parametrize("title,start,want", [
    ("Director of Finance", "2024-01", "leader"),
    ("Engineering Manager", "2024-01", "leader"),
    ("Project Manager", "2022-01", "mid"),  # manages the work, not people: years decide
    ("Senior Accountant", "2025-01", "senior"),
    ("Accountant", "2016-01", "senior"),
    ("Accountant", "2022-01", "mid"),
    ("Accountant", "2026-01", "entry"),
    ("Shift Lead", "2022-01", "mid"),  # a shop's shift lead names no level (rank.ENTRY_TITLE_KEEP)
    ("Executive Assistant to the VP", "2022-01", "mid"),
    ("Assistant Director of Admissions", "2022-01", "mid"),
    ("Software Engineer, VP", "2022-01", "mid"),  # a bank's rank on an engineer's title
    ("Software Engineer Intern", "2015-01", "entry"),
    ("Senior Software Engineer Intern", "2015-01", "entry"),
])
def test_level_from_title_with_ranks_exceptions_then_dated_years(title, start, want):
    assert guess.level(resume(title, start), TODAY)[0] == want


def test_degree_in_progress_reads_entry_only_without_a_career_behind_it():
    school = [{"institution": "State University", "degree": "B.S.", "expected": True, "end": "2027-05"}]
    assert guess.level(resume("Barista", "2026-03", education=school), TODAY) == ("entry", "degree in progress")
    assert guess.level(resume("Senior Software Engineer", "2012-01", education=school), TODAY)[0] == "senior"
    assert guess.level(resume("Accountant", "2016-01", education=school), TODAY)[0] == "senior"
    undated = {"roles": [{"company": "Acme", "title": "Accountant", "bullets": []}]}
    assert guess.level(undated, TODAY)[0] is None


def test_software_kinds_need_the_title_or_two_stack_words_and_software_work():
    kinds = dict(guess.software_kinds(resume("Software Engineer")))
    assert set(kinds) == {"frontend"} and {"React", "TypeScript"} <= set(kinds["frontend"])
    assert guess.software_kinds(resume("Software Engineer", bullets=["Wrote one Python script"])) == []
    assert guess.software_kinds(resume("Marketing Manager")) == []


def test_languages_split_by_how_the_level_is_written():
    assert guess.languages(resume(languages=["Spanish (Fluent)", "French - Conversational", "German"])) == (
        ["Spanish (Fluent)"], ["French - Conversational"], ["German"])


@pytest.mark.parametrize("line,held", [
    ("Active TS/SCI clearance with CI polygraph", True), ("Security clearance: Secret", True),
    ("Handled customs clearance for imports", False), ("Medical clearance on file", False),
])
def test_clearance_reads_a_security_clearance_only(line, held):
    assert (guess.clearance(resume(bullets=[line])) is not None) is held


def test_report_names_every_answer_and_its_reason():
    out = "\n".join(guess.report(resume(other=[{"heading": "Security Clearance", "lines": ["Active TS/SCI"]}]), TODAY))
    for words in ("Software Engineer (latest job, Acme Inc.)", "mid (7 years of dated work", "Springfield, IL",
                  "student    no", "languages  none listed", "front-end (", "clearance  Active TS/SCI"):
        assert words in out
    one = "\n".join(guess.report(resume("Accountant", "2025-06"), TODAY))
    assert "1 year of dated work" in one
    assert "- (no job title: ask)" in "\n".join(guess.report({"roles": [{"company": "A", "title": None}]}, TODAY))
