"""
Show the variance report for one month.

Run with:   python run_report.py 7         (July)
            python run_report.py 7 ytd     (January to July)
Also saves  output/variances.csv  with all months.
"""
import csv
import sys
from pathlib import Path

from checks import run_all
from importer import ImportFailed, import_files
from variances import check_years, control_total, electricity_split, variance_report

ROOT = Path(__file__).resolve().parent
NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
         "September", "October", "November", "December"]


def whole(cents):
    """Whole euros for the screen. The CSV file keeps the cents."""
    return f"{round(cents / 100):,}"


def exact(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def show(db, months, title):
    print(f"\nVARIANCE REPORT {title} in EUR")
    print("SAMPLE DATA - Musterstrom Solar GmbH is a fictional company")
    rows = variance_report(db, months)
    for label in ("budget", "prior year"):
        print(f"\n{'Actual against ' + label:<34}{'Actual':>11}{label.capitalize():>12}{'Variance':>11}{'%':>8}")
        for r in (r for r in rows if r["COMPARISON"] == label):
            share = "n/a" if r["PERCENT"] is None else f"{r['PERCENT']:.1f}"
            mark = "  <-- " + r["DIRECTION"] if r["MATERIAL"] else ""
            print(f"{r['LINE']:<34}{whole(r['ACTUAL']):>11}{whole(r['COMPARED_WITH']):>12}"
                  f"{whole(r['VARIANCE']):>11}{share:>8}{mark}")

    split = electricity_split(db, months)
    print(f"\n{'Electricity revenue against budget':<34}{'Volume':>11}{'Price':>12}{'Total':>11}")
    for site, (volume, price) in split["sites"].items():
        print(f"{site:<34}{whole(volume):>11}{whole(price):>12}{whole(volume + price):>11}")
    print(f"{'All sites':<34}{whole(split['volume']):>11}{whole(split['price']):>12}"
          f"{whole(split['volume'] + split['price']):>11}")
    print("Volume + price = booked variance:", "OK" if split["matches"] else "DOES NOT MATCH")

    control = control_total(db, months)
    if control["ok"]:
        print("Control total: OK, every imported booking is in the report")
    else:
        print(f"Control total: BLOCKED, EUR {exact(control['difference'])} was imported but is not in the report")

    problems = [f for f in run_all(db) if f["MONAT"] in months]
    print(f"\nData problems in this period: {len(problems)}")
    for f in problems:
        print(f"  {f['MONAT']}  {f['CHECK']}: {f['MESSAGE']}")


def save_all_months(db, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["MONAT", "LINE", "COMPARISON", "ACTUAL", "COMPARED_WITH", "VARIANCE",
                         "PERCENT", "DIRECTION", "MATERIAL", "CONTROL_TOTAL"])
        for (month,) in db.execute("SELECT DISTINCT MONAT FROM actuals ORDER BY MONAT").fetchall():
            status = "OK" if control_total(db, [month])["ok"] else "BLOCKED"
            for r in variance_report(db, [month]):
                writer.writerow([month, r["LINE"], r["COMPARISON"], exact(r["ACTUAL"]),
                                 exact(r["COMPARED_WITH"]), exact(r["VARIANCE"]),
                                 "n/a" if r["PERCENT"] is None else r["PERCENT"],
                                 r["DIRECTION"], "yes" if r["MATERIAL"] else "no", status])


def main():
    words = sys.argv[1:]
    if not words or words[0] not in [str(m) for m in range(1, 13)] or words[1:] not in ([], ["ytd"]):
        sys.exit("Please add a month from 1 to 12, for example:  python3 run_report.py 7")
    month = int(words[0])
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    try:
        db, _ = import_files(ROOT / "data", output / "closecheck.db")
        year = check_years(db)
    except (ImportFailed, ValueError) as error:
        sys.exit(str(error))
    if words[1:]:
        show(db, [f"{m:02d}" for m in range(1, month + 1)], f"January to {NAMES[month - 1]} {year}")
    else:
        show(db, [f"{month:02d}"], f"{NAMES[month - 1]} {year}")
    save_all_months(db, output / "variances.csv")
    print("\nAll months are saved in output/variances.csv")


if __name__ == "__main__":
    main()
