"""Tests for step 3. Expected numbers are worked out by hand or recalculated
from the CSV files in a different way (Decimal, no SQL)."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from importer import import_files
from variances import (check_years, control_total, direction, electricity_split, is_material,
                       percent, variance, variance_report, volume_and_price)

DATA = Path(__file__).resolve().parent.parent / "data"
MONTHS = [f"{m:02d}" for m in range(1, 13)]


@pytest.fixture
def db():
    return import_files(DATA)[0]


def read(name):
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_worked_example_from_the_brief():
    budget, actual = 1000 * 80_00, 900 * 85_00
    volume, price = volume_and_price(1000, 900, 80_00, 85_00)
    assert (budget, actual) == (80_000_00, 76_500_00)
    assert variance(actual, budget) == -3_500_00
    assert (volume, price) == (-8_000_00, 4_500_00)
    assert volume + price == -3_500_00


def test_percent():
    assert percent(110, 100) == 10.0
    assert percent(50, -100) == 150.0          # uses the absolute value
    assert percent(500, 0) is None


def test_direction():
    assert direction(1, "revenue") == "favourable" and direction(-1, "revenue") == "unfavourable"
    assert direction(1, "cost") == "unfavourable" and direction(-1, "cost") == "favourable"
    assert direction(-1, "result") == "unfavourable" and direction(0, "cost") == "none"


@pytest.mark.parametrize("actual, comparison, expected", [
    (110_000_00, 100_000_00, True),            # exactly 10,000 and 10 %
    (109_999_99, 100_000_00, False),           # one cent below 10,000
    (210_000_00, 200_000_00, True),            # exactly 5 %
    (210_000_00, 200_000_01, False),           # just below 10,000 and 5 %
    (510_000_00, 500_000_00, False),           # 10,000 but only 2 %
    (2_050_000_00, 2_000_000_00, True),        # 50,000 although only 2.5 %
    (90_000_00, 100_000_00, True),             # lower counts the same as higher
    (10_000_00, 0, True), (9_999_99, 0, False)])
def test_materiality_limits(actual, comparison, expected):
    assert is_material(actual, comparison) is expected


def test_every_number_against_a_second_calculation(db):
    accounts = {r["HKONT"]: r for r in read("accounts.csv")}
    second = {"actual": defaultdict(Decimal), "budget": defaultdict(Decimal), "prior year": defaultdict(Decimal)}

    def add(where, r, amount):
        a = accounts.get(r["HKONT"])
        if a and a["TYPE"] != "balance_sheet":
            sign = 1 if a["TYPE"] == "revenue" else -1
            second[where][r["MONAT"], a["REPORT_LINE"]] += amount * sign     # profit effect
            second[where][r["MONAT"], "EBIT"] += amount * sign
            if a["REPORT_LINE"] != "Depreciation":
                second[where][r["MONAT"], "EBITDA"] += amount * sign

    for where, name in (("actual", "actuals.csv"), ("prior year", "prior_year.csv")):
        for r in read(name):
            a = accounts.get(r["HKONT"])
            normal_side = "H" if a and a["TYPE"] == "revenue" else "S"
            add(where, r, Decimal(r["DMBTR"]) * (1 if r["SHKZG"] == normal_side else -1))
    for r in read("budget.csv"):
        add("budget", r, Decimal(r["AMOUNT"]))

    checked = 0
    for month in MONTHS:
        for r in variance_report(db, [month]):
            sign = -1 if r["KIND"] == "cost" else 1
            assert Decimal(r["ACTUAL"]) / 100 == sign * second["actual"][month, r["LINE"]]
            assert Decimal(r["COMPARED_WITH"]) / 100 == sign * second[r["COMPARISON"]][month, r["LINE"]]
            assert r["VARIANCE"] == r["ACTUAL"] - r["COMPARED_WITH"]
            checked += 1
    assert checked == 12 * 12 * 2                 # 12 months, 12 lines, 2 comparisons


def test_volume_and_price_explain_the_booked_variance(db):
    for months in [[m] for m in MONTHS] + [MONTHS]:
        split = electricity_split(db, months)
        assert split["matches"] and split["volume"] + split["price"] == split["booked_variance"]


def test_split_reports_a_mismatch(db):
    db.execute("UPDATE volumes SET ACTUAL_MWH = ACTUAL_MWH + 1 WHERE MONAT = '07'")
    assert not electricity_split(db, ["07"])["matches"]


def test_months_add_up_to_the_year(db):
    year = variance_report(db, MONTHS)
    single = [variance_report(db, [m]) for m in MONTHS]
    for i, row in enumerate(year):
        assert row["VARIANCE"] == sum(month[i]["VARIANCE"] for month in single)


def test_control_total_blocks_exactly_the_months_with_unknown_accounts(db):
    blocked = {m: control_total(db, [m])["difference"] for m in MONTHS if not control_total(db, [m])["ok"]}
    assert blocked == {"01": -2088_11, "11": -1660_57}


def test_control_total_is_ok_once_the_accounts_are_added(db):
    db.executemany("INSERT INTO accounts VALUES (?, ?, 'cost', ?)",
                   [("625000", "Added", "Other operating costs"), ("519000", "Added", "Maintenance")])
    assert all(control_total(db, [m])["ok"] for m in MONTHS)


def test_wrong_year_is_refused(db):
    assert check_years(db) == "2026"
    db.execute("UPDATE budget SET GJAHR = '2025'")
    with pytest.raises(ValueError):
        check_years(db)
