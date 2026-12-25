"""Tests for step 6: approval, log and exports."""
import copy
import sqlite3
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

import review
from checks import run_all
from commentary import build_package, check_comment, load_comments
from exports import ExportBlocked, collect, make_excel, make_report
from importer import import_files
from review import ReviewError, approve, current, edit, history, open_reviews, reject
from variances import variance_report

ROOT = Path(__file__).resolve().parent.parent
MONTHS = [f"{m:02d}" for m in range(1, 13)]
KEY = ("07", "Maintenance", "budget")


@pytest.fixture
def db():
    return import_files(ROOT / "data")[0]


@pytest.fixture
def log():
    return open_reviews(":memory:")


def package(db, key=KEY):
    return build_package(db, run_all(db), key[1], key[0])


def approve_month(db, log, month):
    found = run_all(db)
    for key, saved in load_comments().items():
        if key[0] == month:
            approve(log, "Tester", saved, build_package(db, found, key[1], month))
    return found


def texts(comment):
    return [(s["en"], s["de"]) for s in comment["statements"]]


# ---- review ----
def test_draft_edit_approve_and_log(db, log):
    saved = load_comments()[KEY]
    assert current(log, saved)["status"] == "draft"
    changed = [(en.replace("main cause", "biggest cause"), de) for en, de in texts(saved)]
    edit(log, "Anna", saved, package(db), changed)
    now = current(log, saved)
    assert now["status"] == "edited" and "biggest cause" in now["statements"][1]["en"]
    approve(log, "Ben", now, package(db))
    assert current(log, saved)["status"] == "approved"
    assert [(h["PERSON"], h["ACTION"]) for h in history(log)] == [("Ben", "approved"), ("Anna", "edited")]


def test_editing_an_approved_comment_removes_the_approval(db, log):
    saved = load_comments()[KEY]
    approve(log, "Ben", saved, package(db))
    edit(log, "Anna", saved, package(db), [(en + " Please check.", de + " Bitte prüfen.") for en, de in texts(saved)])
    assert current(log, saved)["status"] == "edited"


def test_wrong_number_cannot_be_approved(db, log):
    saved = load_comments()[KEY]
    edit(log, "Anna", saved, package(db), [(en.replace("78,400", "78,500"), de.replace("78.400", "78.500"))
                                           for en, de in texts(saved)])
    with pytest.raises(ReviewError, match="fact check"):
        approve(log, "Ben", current(log, saved), package(db))
    assert current(log, saved)["status"] == "edited"


def test_name_and_reason_are_required(db, log):
    saved = load_comments()[KEY]
    with pytest.raises(ReviewError, match="name"):
        approve(log, "  ", saved, package(db))
    with pytest.raises(ReviewError, match="reason"):
        reject(log, "Ben", saved, "")
    with pytest.raises(ReviewError, match="Nothing"):
        edit(log, "Ben", saved, package(db), texts(saved))
    assert history(log) == []


def test_log_cannot_be_changed_or_deleted(db, log):
    approve(log, "Ben", load_comments()[KEY], package(db))
    for command in ("UPDATE log SET person = 'Someone else'", "DELETE FROM log"):
        with pytest.raises(sqlite3.IntegrityError):
            log.execute(command)
    assert history(log)[0]["PERSON"] == "Ben"


# ---- the gate ----
def test_nothing_is_exported_without_approval(db, log):
    found = run_all(db)
    for month in MONTHS:
        needed = any(k[0] == month for k in load_comments())
        if needed or month in ("01", "11"):
            for make in (make_excel, make_report):
                with pytest.raises(ExportBlocked):
                    make(db, found, log, month)


def test_one_open_or_rejected_comment_blocks(db, log):
    found = approve_month(db, log, "07")
    assert collect(db, found, log, "07")[1] == []
    reject(log, "Ben", load_comments()[KEY], "Unclear")
    reasons = collect(db, found, log, "07")[1]
    assert len(reasons) == 1 and "Maintenance" in reasons[0] and "rejected" in reasons[0]


def test_wrong_control_total_blocks_even_if_everything_is_approved(db, log):
    found = approve_month(db, log, "11")
    with pytest.raises(ExportBlocked, match="Control total"):
        make_report(db, found, log, "11")


def test_smuggled_wrong_number_blocks(db, log):
    """Even if a wrong text got into the log as approved, the export checks it again."""
    found = approve_month(db, log, "07")
    fake = copy.deepcopy(load_comments()[KEY])
    fake["statements"][1]["en"] = fake["statements"][1]["en"].replace("78,400", "78,500")
    review.write(log, "Nobody", "approved", fake)
    with pytest.raises(ExportBlocked, match="no longer passes"):
        make_excel(db, found, log, "07")


def test_changed_data_cancels_the_approval(db, log):
    approve_month(db, log, "07")
    db.execute("UPDATE actuals SET DMBTR = DMBTR + 100 WHERE BELNR = '1900000180'")
    assert any("Maintenance" in r for r in collect(db, run_all(db), log, "07")[1])


# ---- the files ----
def test_excel_numbers_match_the_report(db, log):
    found = approve_month(db, log, "07")
    book = load_workbook(BytesIO(make_excel(db, found, log, "07")))
    assert book.sheetnames == ["Variances", "Volume and price", "Comments", "Bookings", "Data problems", "Review log"]
    assert all("Sample data" in ws["A2"].value for ws in book)
    in_file = {(r[0], r[1].lower()): r for r in book["Variances"].iter_rows(min_row=5, values_only=True)}
    for r in variance_report(db, ["07"]):
        row = in_file[r["LINE"], r["COMPARISON"]]
        assert [round(v * 100) for v in row[2:5]] == [r["ACTUAL"], r["COMPARED_WITH"], r["VARIANCE"]]
    assert book["Comments"]["F5"].value == "Tester"


def test_text_starting_with_equals_does_not_become_a_formula(db, log):
    saved = load_comments()[KEY]
    found = approve_month(db, log, "07")
    pack = package(db)
    edit(log, "Anna", saved, pack, [("=" + en, de) for en, de in texts(saved)])
    approve(log, "Anna", current(log, saved), pack)
    book = load_workbook(BytesIO(make_excel(db, found, log, "07")))
    assert all(c.data_type != "f" for ws in book for row in ws.iter_rows() for c in row)


@pytest.mark.parametrize("language, words", [("en", ["Management report, July 2026", "-100,452", "Sample data"]),
                                             ("de", ["Managementbericht, Juli 2026", "-100.452", "Beispieldaten"])])
def test_report_content(db, log, language, words):
    found = approve_month(db, log, "07")
    pdf = PdfReader(BytesIO(make_report(db, found, log, "07", language)))
    text = " ".join(pdf.pages[0].extract_text().split())
    assert len(pdf.pages) == 1 and all(w in text for w in words + ["1900000180", "Tester"])


def test_report_is_one_page_for_every_month_that_can_be_exported(db, log):
    for month in MONTHS:
        if month not in ("01", "11"):
            found = approve_month(db, log, month)
            for language in ("en", "de"):
                assert len(PdfReader(BytesIO(make_report(db, found, log, month, language))).pages) == 1


def test_too_long_report_is_refused(db, log):
    found = approve_month(db, log, "07")
    saved, pack = load_comments()[KEY], package(db)
    edit(log, "A", saved, pack, [(en + " More words." * 400, de + " Mehr Text." * 400) for en, de in texts(saved)])
    approve(log, "A", current(log, saved), pack)
    with pytest.raises(ExportBlocked, match="longer than one page"):
        make_report(db, found, log, "07")


# ---- the screen ----
def test_review_and_export_on_screen(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review.open_reviews, "__defaults__", (path,))     # keep the real log untouched
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.sidebar.selectbox[0].set_value("07").run()
    assert any("Export blocked" in e.value for e in app.error)
    button = lambda: next(b for b in app.button if b.label == "Approve")
    button().click().run()
    assert any("enter your name" in e.value for e in app.error)
    app.text_input(key="person").set_value("Abdullah").run()
    for _ in range(3):
        button().click().run()
        app.run()                         # the test browser needs one more refresh than a real one
        assert not app.exception
    assert not any(b.label == "Approve" for b in app.button)
    assert not any("Export blocked" in e.value for e in app.error)
    assert any("Ready" in s.value for s in app.success)
    assert len(history(open_reviews(path))) == 3


def test_demo_visitors_do_not_share_a_log(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review.open_reviews, "__defaults__", (path,))
    monkeypatch.setenv("CLOSECHECK_DEMO", "1")

    def visitor():
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
        app.sidebar.selectbox[0].set_value("07").run()
        return app
    approvals = lambda app: sum(b.label == "Approve" for b in app.button)
    first, second = visitor(), visitor()
    first.text_input(key="person").set_value("Visitor").run()
    next(b for b in first.button if b.label == "Approve").click().run()
    first.run()
    second.run()
    assert not first.exception and not second.exception
    assert approvals(first) == 2 and approvals(second) == 3
    assert not path.exists()


def test_guide_appears_only_in_the_demo(tmp_path, monkeypatch):
    monkeypatch.setattr(review.open_reviews, "__defaults__", (tmp_path / "reviews.db",))
    guide = lambda app: any("New here?" in e.label for e in app.expander)
    normal = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not guide(normal) and normal.sidebar.selectbox[0].value == "12"
    monkeypatch.setenv("CLOSECHECK_DEMO", "1")
    demo = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not demo.exception and guide(demo) and demo.sidebar.selectbox[0].value == "07"
