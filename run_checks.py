"""
Import the data, run all checks and save the findings.

Run with:   python run_checks.py
Result:     output/findings.csv  and  output/closecheck.db
"""
import csv
import sys
from pathlib import Path

from checks import euro, run_all
from evaluate import compare
from importer import ImportFailed, import_files

ROOT = Path(__file__).resolve().parent


def main():
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    try:
        db, totals = import_files(ROOT / "data", output / "closecheck.db")
    except ImportFailed as error:
        sys.exit(str(error))

    print("SAMPLE DATA - Musterstrom Solar GmbH is a fictional company\n")
    for name in ("actuals", "prior_year"):
        t = totals[name]
        print(f"{name}: {t['rows']} rows, debits {euro(t['S'])}, credits {euro(t['H'])}")

    findings = run_all(db)
    with open(output / "findings.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["CHECK", "CERTAINTY", "MONAT", "BELNR", "BUZEI", "HKONT", "KOSTL",
                         "AMOUNT", "RELATED_BELNR", "MESSAGE"])
        for x in findings:
            cents = x["AMOUNT_CENTS"]
            writer.writerow([x["CHECK"], x["CERTAINTY"], x["MONAT"], x["BELNR"], x["BUZEI"],
                             x["HKONT"], x["KOSTL"], f"{cents // 100}.{cents % 100:02d}",
                             x["RELATED_BELNR"], x["MESSAGE"]])
    print(f"\n{len(findings)} findings:")
    for x in findings:
        print(f"  {x['MONAT']}  {x['CERTAINTY']:<6}  {x['CHECK']:<23} {x['BELNR'] or '(no document)':<14} {x['MESSAGE']}")

    key = ROOT / "data" / "answer_key.csv"
    if key.exists():
        r = compare(findings, key)
        print(f"\nAgainst the answer key: {len(r['found'])} of {r['planted']} planted errors found, "
              f"{len(r['false_alarms'])} false alarms, "
              f"{len(r['lookalikes_flagged'])} of {r['lookalikes']} lookalikes wrongly flagged")
        if r["missed"]:
            print("Missed:", ", ".join(r["missed"]))


if __name__ == "__main__":
    main()
