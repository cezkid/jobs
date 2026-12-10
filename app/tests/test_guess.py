from datetime import date

import pytest

from resume import guess

TODAY = date(2026, 12, 10)


def resume(title="Software Engineer", start="2019-06", **extra):
    master = {"contact": {"name": "Jane Doe", "location": "Springfield, IL"},
              "roles": [{"company": "Acme Inc.", "title": title, "start": start, "end": "present",
                         "bullets": [{"claim": "Built checkout UI in React and TypeScript"}]}]}
    master.update(extra)
    return master


@pytest.mark.parametrize("title,start,want", [
    ("Director of Finance", "2024-01", "leader"),
    ("Senior Accountant", "2025-01", "senior"),
    ("Accountant", "2016-01", "senior"),
    ("Accountant", "2022-01", "mid"),
    ("Accountant", "2026-01", "entry"),
    ("Shift Lead", "2022-01", "mid"),  # a shop's shift lead names no level (rank.ENTRY_TITLE_KEEP)
])
def test_level_from_title_then_dated_years(title, start, want):
    assert guess.level(resume(title, start), TODAY)[0] == want


def test_degree_in_progress_reads_entry_and_undated_asks():
    student = resume(education=[{"institution": "State University", "degree": "B.S.", "expected": True, "end": "2027-05"}])
    assert guess.level(student, TODAY) == ("entry", "degree in progress")
    undated = {"roles": [{"company": "Acme", "title": "Accountant", "bullets": []}]}
    assert guess.level(undated, TODAY)[0] is None


def test_software_kinds_from_title_and_stack_only_for_software_work():
    kinds = dict(guess.software_kinds(resume("Software Engineer")))
    assert set(kinds) == {"frontend"} and "React" in kinds["frontend"]
    assert guess.software_kinds(resume("Marketing Manager")) == []


def test_languages_without_a_level_are_named_for_the_level_question():
    leveled, unleveled = guess.languages(resume(languages=["Spanish (Fluent)", "French"]))
    assert leveled == ["Spanish (Fluent)"] and unleveled == ["French"]


def test_report_names_every_answer_and_its_reason():
    out = "\n".join(guess.report(resume(other=[{"heading": "Security Clearance", "lines": ["Active TS/SCI"]}]), TODAY))
    for words in ("Software Engineer (latest job, Acme Inc.)", "mid (7 years of dated work)", "Springfield, IL",
                  "student    no", "languages  none listed", "front-end (", "clearance  Active TS/SCI"):
        assert words in out
