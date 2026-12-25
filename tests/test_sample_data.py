"""
Tests for step 1. They read only the finished CSV files, not the generator's
internals, so a mistake in the generator cannot hide itself.

Run with:   python -m pytest
"""
import csv
import hashlib
import re
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def read(name):
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


ACTUALS, PRIOR = read("actuals.csv"), read("prior_year.csv")
BUDGET, VOLUMES = read("budget.csv"), read("volumes.csv")
ACCOUNTS = {r["HKONT"]: r for r in read("accounts.csv")}
CENTRES = {r["KOSTL"] for r in read("cost_centres.csv")}
KEY = read("answer_key.csv")
ERRORS = [k for k in KEY if k["RECORD"] == "error"]


def amount(r):
    return Decimal(r["DMBTR"]) * (1 if r["SHKZG"] == "S" else -1)


def key_docs(kind):
    return {k["BELNR"] for k in ERRORS if k["TYPE"] == kind}


def docs(rows):
    result = defaultdict(list)
    for r in rows:
        result[r["BELNR"]].append(r)
    return result


def unbalanced(rows):
    return {n for n, ls in docs(rows).items() if sum(map(amount, ls)) != 0}


def no_cost_centre(rows):
    return {r["BELNR"] for r in rows if not r["KOSTL"]
            and ACCOUNTS.get(r["HKONT"], {}).get("TYPE") != "balance_sheet"}


def unknown_accounts(rows):
    return {r["BELNR"] for r in rows if r["HKONT"] not in ACCOUNTS}


def duplicates(rows):
    """Second and later documents with the same vendor, amount and invoice number."""
    seen, found = set(), set()
    for r in rows:
        if r["LIFNR"]:
            number = re.sub(r"\W", "", r["SGTXT"].split("inv ")[1])
            k = (r["LIFNR"], r["DMBTR"], number)
            if k in seen:
                found.add(r["BELNR"])
            seen.add(k)
    return found


def period_problems(rows):
    """Vendor invoices whose service month is not the posting month and which
    have no matching accrual reversal. Returns (posted too early, posted late)."""
    reversed_ = {(re.search(r"\d\d/\d{4}", r["SGTXT"])[0], r["HKONT"], r["KOSTL"])
                 for r in rows if r["SGTXT"].startswith("Reversal")}
    early, late = set(), set()
    for r in rows:
        if r["BELNR"].startswith("19") and r["BUZEI"] == "001":
            month, year = re.search(r"(\d\d)/(\d{4})", r["SGTXT"]).groups()
            service, posted = (year, month), (r["GJAHR"], r["MONAT"])
            if service > posted:
                early.add(r["BELNR"])
            elif service < posted and (f"{month}/{year}", r["HKONT"], r["KOSTL"]) not in reversed_:
                late.add(r["BELNR"])
    return early, late


def test_planted_errors_are_there_and_no_accidental_ones():
    assert unbalanced(ACTUALS) == key_docs("unbalanced_document")
    assert no_cost_centre(ACTUALS) == key_docs("missing_cost_centre")
    assert unknown_accounts(ACTUALS) == key_docs("unknown_account")
    assert duplicates(ACTUALS) == key_docs("duplicate_invoice")
    early, late = period_problems(ACTUALS)
    assert early == key_docs("wrong_period")
    assert late == {k["RELATED_BELNR"] for k in ERRORS
                    if k["TYPE"] == "missing_accrual" and k["RELATED_BELNR"]}


def test_large_manual_postings_match_key():
    big = {r["BELNR"] for r in ACTUALS if r["BELNR"].startswith("10") and Decimal(r["DMBTR"]) >= 50000}
    assert big == key_docs("unusual_manual_posting")


def test_missing_accruals_are_really_missing():
    for k in (k for k in ERRORS if k["TYPE"] == "missing_accrual"):
        assert not [r for r in ACTUALS if r["SGTXT"].startswith("Accrual")
                    and (r["MONAT"], r["HKONT"], r["KOSTL"]) == (k["MONAT"], k["HKONT"], k["KOSTL"])]


def test_prior_year_is_clean():
    assert not unbalanced(PRIOR) | no_cost_centre(PRIOR) | unknown_accounts(PRIOR) | duplicates(PRIOR)
    assert period_problems(PRIOR) == (set(), set())
    assert not [r for r in PRIOR if r["BELNR"].startswith("10")]


def test_answer_key_points_to_real_bookings():
    all_docs = docs(ACTUALS)
    for k in KEY:
        for ref in filter(None, (k["BELNR"], k["RELATED_BELNR"])):
            assert ref in all_docs, k["ID"]
        if k["BELNR"]:
            assert any((r["MONAT"], r["HKONT"], r["KOSTL"]) == (k["MONAT"], k["HKONT"], k["KOSTL"])
                       for r in all_docs[k["BELNR"]]), k["ID"]


def test_all_seven_types_and_no_document_with_two_errors():
    assert Counter(k["TYPE"] for k in ERRORS) == {
        "duplicate_invoice": 2, "missing_cost_centre": 3, "wrong_period": 2, "missing_accrual": 2,
        "unbalanced_document": 2, "unusual_manual_posting": 2, "unknown_account": 2}
    numbers = [k["BELNR"] for k in ERRORS if k["BELNR"]]
    assert len(numbers) == len(set(numbers))


def test_electricity_revenue_equals_volume_times_price():
    booked, planned = defaultdict(Decimal), defaultdict(Decimal)
    for r in ACTUALS:
        if r["HKONT"] == "400000":
            booked[r["MONAT"], r["KOSTL"]] -= amount(r)
    for r in BUDGET:
        if r["HKONT"] == "400000":
            planned[r["MONAT"], r["KOSTL"]] += Decimal(r["AMOUNT"])
    assert len(VOLUMES) == 36
    for v in VOLUMES:
        k = v["MONAT"], v["KOSTL"]
        assert booked[k] == Decimal(v["ACTUAL_MWH"]) * Decimal(v["ACTUAL_PRICE"])
        assert planned[k] == Decimal(v["BUDGET_MWH"]) * Decimal(v["BUDGET_PRICE"])


def test_formats():
    for rows, year in ((ACTUALS, "2026"), (PRIOR, "2025")):
        assert {r["MONAT"] for r in rows} == {f"{m:02d}" for m in range(1, 13)}
        for r in rows:
            assert r["GJAHR"] == year and r["BUDAT"][:7] == f"{year}-{r['MONAT']}"
            assert r["BLDAT"] <= r["BUDAT"]
            assert len(r["BELNR"]) == 10 and len(r["SGTXT"]) <= 50 and Decimal(r["DMBTR"]) > 0
            assert r["KOSTL"] in CENTRES | {""}
    assert all(b["HKONT"] in ACCOUNTS and b["KOSTL"] in CENTRES for b in BUDGET)


def test_same_files_on_every_run():
    def prints():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob("*.csv")}
    before = prints()
    subprocess.run([sys.executable, str(ROOT / "generate_sample_data.py")], check=True)
    assert len(before) == 7 and prints() == before
