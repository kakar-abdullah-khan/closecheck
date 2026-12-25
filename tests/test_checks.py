"""Tests for step 2: the import and the data checks."""
import csv
import shutil
from pathlib import Path

import pandas as pd
import pytest

import generate_sample_data as generator
from checks import run_all
from evaluate import compare
from importer import ImportFailed, import_files, to_cents

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


@pytest.fixture
def folder(tmp_path):
    """A private copy of the data that a test may damage."""
    return Path(shutil.copytree(DATA, tmp_path / "data"))


def change(folder, name, edit):
    path = folder / f"{name}.csv"
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    table = edit(table)
    table.to_csv(path, index=False)


# ---- the main result ----
def test_all_planted_errors_found_without_false_alarms():
    result = compare(run_all(import_files(DATA)[0]), DATA / "answer_key.csv")
    assert result["planted"] == 15
    assert result["missed"] == [] and result["false_alarms"] == []
    assert result["lookalikes_flagged"] == []


@pytest.mark.parametrize("seed", range(1, 21))
def test_other_random_data(seed, tmp_path, monkeypatch):
    """The checks must also work on data they were not written for."""
    monkeypatch.setattr(generator, "SEED", seed)
    monkeypatch.setattr(generator, "OUT", tmp_path)
    generator.main()
    result = compare(run_all(import_files(tmp_path)[0]), tmp_path / "answer_key.csv")
    assert result["missed"] == [] and result["false_alarms"] == []


def test_prior_year_has_no_findings(folder):
    """2025 has no planted errors, so checking it must find nothing."""
    shutil.copy(folder / "prior_year.csv", folder / "actuals.csv")
    change(folder, "prior_year", lambda t: t.head(0))
    assert run_all(import_files(folder)[0]) == []


def test_checks_never_mention_the_answer_key_in_code():
    code = (ROOT / "checks.py").read_text().split('"""', 2)[2]
    assert "answer_key" not in code and "evaluate" not in code


def test_unfinished_year_does_not_raise_accrual_alarms(folder):
    """With data only up to June, July to December must not be reported as missing."""
    change(folder, "actuals", lambda t: t[t["MONAT"] <= "06"])
    assert {f["MONAT"] for f in run_all(import_files(folder)[0])} <= {"01", "02", "03", "04", "05", "06"}


# ---- the import ----
def test_control_totals_match_the_file():
    _, totals = import_files(DATA)
    with open(DATA / "actuals.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert totals["actuals"]["rows"] == len(rows)
    for side in "SH":
        assert totals["actuals"][side] == sum(int(r["DMBTR"].replace(".", ""))
                                              for r in rows if r["SHKZG"] == side)


@pytest.mark.parametrize("text", ["14800.00", "14800,00", "14.800,00", "14,800.00", "14800", "14800.0"])
def test_amount_formats(text):
    assert to_cents(text) == 1480000


@pytest.mark.parametrize("text", ["14.800", "", "abc", "1.2.3", "12,34,56"])
def test_unclear_amounts_are_refused(text):
    with pytest.raises(ValueError):
        to_cents(text)


def test_excel_and_german_csv_give_the_same_findings(folder):
    expected = run_all(import_files(DATA)[0])
    table = pd.read_csv(folder / "actuals.csv", dtype=str, keep_default_na=False)
    numbers = table.assign(DMBTR=table["DMBTR"].astype(float), MONAT=table["MONAT"].astype(int),
                           BUDAT=pd.to_datetime(table["BUDAT"]), BELNR=table["BELNR"].astype(int))
    numbers.to_excel(folder / "actuals.xlsx", index=False)
    (folder / "actuals.csv").unlink()
    assert run_all(import_files(folder)[0]) == expected
    (folder / "actuals.xlsx").unlink()
    table.assign(DMBTR=table["DMBTR"].str.replace(".", ",")).to_csv(
        folder / "actuals.csv", index=False, sep=";", encoding="utf-8-sig")
    assert run_all(import_files(folder)[0]) == expected


def test_all_problems_are_listed_and_nothing_is_imported(folder):
    def damage(t):
        t.loc[0, "DMBTR"], t.loc[1, "BUDAT"], t.loc[2, "SHKZG"] = "abc", "2026-13-45", "X"
        return t
    change(folder, "actuals", damage)
    database = folder / "test.db"
    with pytest.raises(ImportFailed) as error:
        import_files(folder, database)
    text = str(error.value)
    assert "row 2" in text and "row 3" in text and "row 4" in text
    assert not database.exists()


def test_missing_column_missing_file_and_file_pasted_twice(folder):
    change(folder, "budget", lambda t: t.drop(columns="AMOUNT"))
    (folder / "volumes.csv").unlink()
    change(folder, "actuals", lambda t: pd.concat([t, t.head(1)]))
    with pytest.raises(ImportFailed) as error:
        import_files(folder)
    text = str(error.value)
    assert "missing column(s) AMOUNT" in text and "volumes: file not found" in text
    assert "appears twice" in text
