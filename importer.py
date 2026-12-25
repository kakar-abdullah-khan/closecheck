"""
CloseCheck, step 2a: read the files and store them in a SQLite database.

Rules
  - Every value is read as text first, so nothing is silently changed
    (Excel, for example, likes to turn 01 into 1).
  - If any row cannot be read, NOTHING is imported and all problems are listed.
    Skipping bad rows quietly would make the totals wrong.
  - Money is stored in whole cents.
  - After loading, the totals in the database are compared with the file.
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd

POSTING_COLUMNS = ["BUKRS", "GJAHR", "MONAT", "BELNR", "BUZEI", "BLDAT", "BUDAT",
                   "HKONT", "KOSTL", "SHKZG", "DMBTR", "LIFNR", "SGTXT"]
COLUMNS = {
    "actuals": POSTING_COLUMNS,
    "prior_year": POSTING_COLUMNS,
    "budget": ["GJAHR", "MONAT", "HKONT", "KOSTL", "AMOUNT"],
    "volumes": ["GJAHR", "MONAT", "SITE", "KOSTL", "BUDGET_MWH", "ACTUAL_MWH",
                "BUDGET_PRICE", "ACTUAL_PRICE"],
    "accounts": ["HKONT", "NAME", "TYPE", "REPORT_LINE"],
    "cost_centres": ["KOSTL", "NAME", "SITE"],
}
MONEY = {"DMBTR", "AMOUNT", "BUDGET_PRICE", "ACTUAL_PRICE"}
WHOLE = {"BUDGET_MWH", "ACTUAL_MWH"}
DATES = {"BLDAT", "BUDAT"}
ACCOUNT_TYPES = {"revenue", "cost", "balance_sheet"}


class ImportFailed(Exception):
    """Raised with a list of every problem found in the files."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("Import stopped:\n" + "\n".join(f"  - {p}" for p in problems))


def to_cents(text):
    """'14800.00', '14800,00', '14.800,00' and '14,800.00' all become 1480000.
    '14.800' is refused: it could mean 14800 or 14.80."""
    t = text.strip()
    negative, t = t.startswith("-"), t.lstrip("-")
    if re.fullmatch(r"\d+([.,]\d{1,2})?", t):
        t = t.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+,\d{2}", t):         # German style
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+\.\d{2}", t):         # English style
        t = t.replace(",", "")
    else:
        raise ValueError(f"cannot read amount '{text}'")
    euros, _, cents = t.partition(".")
    value = int(euros) * 100 + int(cents.ljust(2, "0") or 0)
    return -value if negative else value


def to_date(text):
    """Accepts 2026-04-09 and 09.04.2026, returns 2026-04-09."""
    t = text.strip()[:10]
    style = "%d.%m.%Y" if "." in t else "%Y-%m-%d"
    return pd.to_datetime(t, format=style).strftime("%Y-%m-%d")


def to_whole(text):
    if not re.fullmatch(r"\d+(\.0)?", text.strip()):
        raise ValueError(f"'{text}' is not a whole number")
    return int(float(text))


def to_month(text):
    if not re.fullmatch(r"0?[1-9]|1[0-2]", text.strip()):
        raise ValueError(f"'{text}' is not a month")
    return text.strip().zfill(2)


def read_table(path):
    """Read a CSV or Excel file with every cell as text."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        return pd.read_excel(path, dtype=str, keep_default_na=False)
    with open(path, encoding="utf-8-sig") as f:
        header = f.readline()
    separator = ";" if header.count(";") > header.count(",") else ","
    return pd.read_csv(path, sep=separator, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def clean(name, table, problems):
    """Convert text to proper values. Each unreadable cell goes on the problem list."""
    missing = [c for c in COLUMNS[name] if c not in table.columns]
    if missing:
        problems.append(f"{name}: missing column(s) {', '.join(missing)}")
        return None
    table = table[COLUMNS[name]].apply(lambda column: column.str.strip())

    def convert(column, function):
        values = []
        for row, text in enumerate(table[column], start=2):      # row 1 is the header
            try:
                values.append(function(text))
            except ValueError as error:
                problems.append(f"{name}, row {row}, {column}: {error}")
                values.append(None)
        table[column] = values

    for column in table.columns:
        if column in MONEY:
            convert(column, to_cents)
        elif column in WHOLE:
            convert(column, to_whole)
        elif column in DATES:
            convert(column, to_date)
        elif column == "MONAT":
            convert(column, to_month)

    def reject(mask, message):
        for i in table.index[mask]:
            problems.append(f"{name}, row {i + 2}: {message}")

    if name in ("actuals", "prior_year"):
        table["BUZEI"] = table["BUZEI"].str.zfill(3)
        reject(~table["SHKZG"].isin(["S", "H"]), "SHKZG must be S or H")
        reject(table["DMBTR"].fillna(0) < 0, "DMBTR must not be negative")
        reject(table["BELNR"] == "", "document number is empty")
        reject(table["HKONT"] == "", "account is empty")
        reject(table.duplicated(["BUKRS", "GJAHR", "BELNR", "BUZEI"]),
               "same document number and line item appears twice in the file")
    if name == "accounts":
        reject(~table["TYPE"].isin(ACCOUNT_TYPES), "TYPE must be revenue, cost or balance_sheet")
        reject(table.duplicated("HKONT"), "account is listed twice")
    if name == "cost_centres":
        reject(table.duplicated("KOSTL"), "cost centre is listed twice")
    return table


def import_files(folder, database=":memory:"):
    """Load all six files. Returns (database connection, control totals)."""
    folder, problems, tables = Path(folder), [], {}
    for name in COLUMNS:
        path = next((p for ending in (".csv", ".xlsx", ".xlsm")
                     if (p := folder / (name + ending)).exists()), None)
        if path is None:
            problems.append(f"{name}: file not found in {folder}")
        else:
            tables[name] = clean(name, read_table(path), problems)
    if problems:
        raise ImportFailed(problems)

    db = sqlite3.connect(database)
    totals = {}
    for name, table in tables.items():
        table.to_sql(name, db, index=False, if_exists="replace")
        loaded = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        totals[name] = {"rows": loaded}
        same = loaded == len(table)
        if "DMBTR" in table:
            for side in "SH":
                in_file = int(table.loc[table["SHKZG"] == side, "DMBTR"].sum())
                in_db = db.execute(f"SELECT COALESCE(SUM(DMBTR), 0) FROM {name} WHERE SHKZG = ?",
                                   (side,)).fetchone()[0]
                totals[name][side] = in_db
                same = same and in_file == in_db
        if not same:
            raise ImportFailed([f"{name}: totals in the database do not match the file"])
    db.commit()
    return db, totals
