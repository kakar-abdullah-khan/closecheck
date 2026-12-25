"""Tests for step 5: the saved comments and the fact check."""
import copy
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from checks import run_all
from commentary import (DOCUMENT, NUMBER, PERIOD, build_package, check_comment, check_statement,
                        load_comments, to_hundredths)
from importer import import_files
from variances import variance_report

ROOT = Path(__file__).resolve().parent.parent
MONTHS = [f"{m:02d}" for m in range(1, 13)]


@pytest.fixture(scope="module")
def db():
    return import_files(ROOT / "data")[0]


@pytest.fixture(scope="module")
def pairs(db):
    """Every saved comment with its data package."""
    findings = run_all(db)
    return [(c, build_package(db, findings, line, month, comparison))
            for (month, line, comparison), c in load_comments().items()]


def pick(pairs, month, line):
    c, p = next(x for x in pairs if (x[0]["month"], x[0]["line"]) == (month, line))
    return copy.deepcopy(c), copy.deepcopy(p)


def test_every_large_budget_variance_has_a_comment(db):
    needed = {(m, r["LINE"], "budget") for m in MONTHS for r in variance_report(db, [m])
              if r["MATERIAL"] and r["KIND"] != "result" and r["COMPARISON"] == "budget"}
    assert set(load_comments()) == needed and len(needed) == 16


def test_all_saved_comments_pass(pairs):
    for comment, package in pairs:
        assert check_comment(comment, package) == {"ok": True, "problems": []}


def test_falsified_numbers_are_caught(pairs):
    """Raise the last digit of every number, in both languages, one at a time.
    Amounts, percentages and document numbers must always be caught by the statement check.
    Known limit: one month can be swapped for another that is also in the data. The full check
    still notices it if only one language is changed, because the two texts then differ."""
    amounts, months_missed = 0, 0
    for comment, package in pairs:
        for i, s in enumerate(comment["statements"]):
            for language in ("en", "de"):
                text = s[language]
                periods = {m.start() + 1 for m in PERIOD.finditer(text)}      # last digit of the month
                periods |= {m.end() - 1 for m in PERIOD.finditer(text)}       # last digit of the year
                numbers = {m.end() - 1 for p in (DOCUMENT, NUMBER) for m in p.finditer(text)}
                for spot in numbers | periods:
                    fake = text[:spot] + str((int(text[spot]) + 1) % 10) + text[spot + 1:]
                    caught = bool(check_statement(fake, s["sources"], package, language))
                    if spot in periods:
                        months_missed += not caught
                        whole = copy.deepcopy(comment)
                        whole["statements"][i][language] = fake
                        assert not check_comment(whole, package)["ok"]
                    else:
                        assert caught, fake
                        amounts += 1
    assert amounts > 150 and months_missed == 10
    print(amounts, "falsified amounts, percentages and document numbers, all caught")


def test_number_from_another_booking_is_caught(pairs):
    """EUR 1,749.60 exists in the data, but not in the document the statement cites."""
    _, package = pick(pairs, "07", "Maintenance")
    text = "The inverter cost EUR 1,749.60 (document 1900000180)."
    assert check_statement(text, ["1900000180"], package, "en")
    assert not check_statement(text.replace("1,749.60", "78,400"), ["1900000180"], package, "en")


def test_invented_document_is_caught(pairs):
    _, package = pick(pairs, "07", "Maintenance")
    assert check_statement("See document 1900009999.", ["1900009999"], package, "en")


def test_statement_without_source_is_caught(pairs):
    _, package = pick(pairs, "07", "Maintenance")
    assert check_statement("Costs were high.", [], package, "en")


def test_cause_without_document_and_missing_question_are_caught(pairs):
    comment, package = pick(pairs, "07", "Maintenance")
    comment["statements"][1]["sources"] = ["report"]
    assert any("needs at least one document" in p for p in check_comment(comment, package)["problems"])
    comment, package = pick(pairs, "11", "Battery and grid service revenue")
    comment["statements"].pop()
    text = " ".join(check_comment(comment, package)["problems"])
    assert "does not say so" in text and "no question" in text


def test_ignored_data_problem_is_caught(pairs):
    comment, package = pick(pairs, "07", "Other operating costs")
    comment["statements"] = comment["statements"][:1]
    assert any("data problem" in p for p in check_comment(comment, package)["problems"])


def test_languages_must_agree(pairs):
    comment, package = pick(pairs, "07", "Maintenance")
    comment["statements"][1]["de"] = "Hauptursache ist ein Wechselrichtertausch (Beleg 1900000180)."
    assert any("same numbers" in p for p in check_comment(comment, package)["problems"])


def test_changed_data_is_noticed(pairs):
    comment, package = pick(pairs, "07", "Maintenance")
    package["bookings"][0]["TEXT"] += "x"
    assert any("data has changed" in p for p in check_comment(comment, package)["problems"])


def test_known_weakness_wrong_words_are_not_caught(pairs):
    """Honest limit: the check compares numbers, not meaning. A person must read the text."""
    _, package = pick(pairs, "07", "Maintenance")
    assert not check_statement("Maintenance was EUR 77,770 below budget.", ["report"], package, "en")


def test_number_formats():
    assert to_hundredths("78,400.5", "en") == to_hundredths("78.400,5", "de") == 7840050
    assert to_hundredths("78.400", "en") is None and to_hundredths("7,84,00", "en") is None


def test_package_is_small(pairs):
    assert max(len(p["bookings"]) for _, p in pairs) <= 12


def test_comments_screen():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.sidebar.selectbox[0].set_value("07").run()
    assert not app.exception
    assert sum("Fact check passed" in s.value for s in app.success) == 3
    box = next(b for b in app.text_area if b.key.startswith("try_"))
    box.set_value(box.value.replace("100,452", "100,453")).run()
    assert any("Number 100,453 is not in the sources" in e.value for e in app.error)
    next(r for r in app.radio if r.label == "Language").set_value("Deutsch").run()
    assert not app.exception and any("Stromerlöse" in m.value for m in app.markdown)
