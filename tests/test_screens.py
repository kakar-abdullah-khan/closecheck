"""Tests for step 4: the bookings behind each number, and the screens."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from checks import run_all
from drilldown import bookings, breakdown, findings_for_line, profit_effects
from importer import import_files
from variances import is_material, variance_report

ROOT = Path(__file__).resolve().parent.parent
MONTHS = [f"{m:02d}" for m in range(1, 13)]


@pytest.fixture(scope="module")
def db():
    return import_files(ROOT / "data")[0]


def test_bookings_and_breakdown_add_up_to_the_report(db):
    for months in [[m] for m in MONTHS] + [MONTHS]:
        for r in variance_report(db, months):
            if r["KIND"] != "result":
                assert sum(b["AMOUNT"] for b in bookings(db, r["LINE"], months)) == r["ACTUAL"]
                parts = breakdown(db, r["LINE"], months, r["COMPARISON"])
                assert sum(p["COMPARED_WITH"] for p in parts) == r["COMPARED_WITH"]
                assert sum(p["VARIANCE"] for p in parts) == r["VARIANCE"]


def test_profit_effects_add_up_to_ebit(db):
    for month in MONTHS:
        rows = [r for r in variance_report(db, [month]) if r["COMPARISON"] == "budget"]
        ebit = next(r["VARIANCE"] for r in rows if r["LINE"] == "EBIT")
        assert sum(e["EFFECT"] for e in profit_effects(rows)) == ebit


def test_july_maintenance_leads_to_the_inverter(db):
    assert "Inverter replacement" in bookings(db, "Maintenance", ["07"])[0]["TEXT"]
    assert breakdown(db, "Maintenance", ["07"], "budget")[0]["COST_CENTRE"] == "Solar park Mitte"


def test_problems_are_shown_at_the_right_line(db):
    found = run_all(db)
    where = lambda line, month: [f["CHECK"] for f in findings_for_line(db, found, line, [month])]
    assert where("Other operating costs", "07") == ["unusual_manual_posting"]
    assert where("Maintenance", "07") == []
    assert where("Maintenance", "04") == ["duplicate_invoice"]
    assert where("Other operating costs", "12") == ["missing_accrual"]


def test_changed_limits():
    assert not is_material(120, 100) and is_material(120, 100, (10, 5, 1000))


def open_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    return app


@pytest.mark.parametrize("period", ["Month only", "Year to date"])
@pytest.mark.parametrize("comparison", ["budget", "prior year"])
def test_every_month_opens_without_an_error(period, comparison):
    app = open_app()
    app.sidebar.radio[0].set_value(period)
    app.sidebar.radio[1].set_value(comparison)
    for month in MONTHS:
        app.sidebar.selectbox[0].set_value(month).run()
        assert not app.exception
        blocked = any("Control total blocked" in e.value for e in app.error)
        assert blocked == (month in ("01", "11") if period == "Month only" else True)


def test_july_figures_on_the_overview():
    app = open_app()
    app.sidebar.selectbox[0].set_value("07").run()
    assert [m.value for m in app.metric] == ["467,794", "-62,077", "-162,577"]
    assert any("Sample data" in i.value for i in app.info)
