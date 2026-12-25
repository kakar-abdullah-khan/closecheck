"""
Compare the findings with the answer key.
Only this file and the tests read answer_key.csv, never the checks.
"""
import csv
from pathlib import Path


def place(check, month, belnr, account, cost_centre):
    """Where an error sits. A missing accrual has no document, so account and
    cost centre are used instead."""
    return (check, month, belnr) if belnr else (check, month, account, cost_centre)


def compare(findings, key_file):
    with open(Path(key_file), encoding="utf-8-sig", newline="") as f:
        key = list(csv.DictReader(f))
    spot = lambda k: place(k["TYPE"], k["MONAT"], k["BELNR"], k["HKONT"], k["KOSTL"])
    errors = {spot(k): k["ID"] for k in key if k["RECORD"] == "error"}
    lookalikes = {spot(k): k["ID"] for k in key if k["RECORD"] == "lookalike"}
    spots = [place(f["CHECK"], f["MONAT"], f["BELNR"], f["HKONT"], f["KOSTL"]) for f in findings]
    return {
        "planted": len(errors),
        "found": sorted(errors[s] for s in set(spots) & set(errors)),
        "missed": sorted(errors[s] for s in set(errors) - set(spots)),
        "false_alarms": [f for f, s in zip(findings, spots) if s not in errors],
        "lookalikes": len(lookalikes),
        "lookalikes_flagged": sorted(lookalikes[s] for s in set(spots) & set(lookalikes)),
    }
