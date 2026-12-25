"""
CloseCheck, step 2b: the seven data checks.

Each check looks at the database and returns a list of findings.
This file must never read answer_key.csv. That would be like
seeing the solutions before an exam.

certainty:  "error"  = certainly wrong
            "review" = suspicious, a person has to decide
"""
import re
from collections import defaultdict

# Settings a controller may change
MANUAL_LIMIT = 10_000_00          # cents: manual postings from EUR 10,000 are reviewed
MANUAL_PREFIX = "10"              # document numbers starting with 10 are manual postings
ACCRUED_LIABILITIES = "170000"    # account used on the other side of an accrual

PERIOD = re.compile(r"\b(0[1-9]|1[0-2])/(\d{4})\b")            # finds 04/2026 in a text
INVOICE = re.compile(r"\binv\b\s*(.+)$", re.IGNORECASE)        # finds the invoice number


def euro(cents):
    return f"EUR {cents // 100:,}.{cents % 100:02d}"


def finding(check, certainty, month, belnr, item, account, cost_centre, cents, message, related=""):
    return {"CHECK": check, "CERTAINTY": certainty, "MONAT": month, "BELNR": belnr, "BUZEI": item,
            "HKONT": account, "KOSTL": cost_centre, "AMOUNT_CENTS": cents,
            "RELATED_BELNR": related, "MESSAGE": message}


def check_unbalanced(db):
    """Debits and credits of each document must be equal."""
    rows = db.execute("""
        SELECT MONAT, BELNR,
               SUM(CASE WHEN SHKZG = 'S' THEN DMBTR ELSE 0 END) AS debit,
               SUM(CASE WHEN SHKZG = 'H' THEN DMBTR ELSE 0 END) AS credit
        FROM actuals
        GROUP BY BUKRS, GJAHR, BELNR
        HAVING debit <> credit""")
    return [finding("unbalanced_document", "error", month, belnr, "", "", "", abs(debit - credit),
                    f"Debits {euro(debit)}, credits {euro(credit)}, "
                    f"difference {euro(abs(debit - credit))}")
            for month, belnr, debit, credit in rows]


def check_missing_cost_centre(db):
    """Revenue and cost lines need a cost centre. Balance sheet lines do not."""
    rows = db.execute("""
        SELECT p.MONAT, p.BELNR, p.BUZEI, p.HKONT, p.DMBTR, a.NAME
        FROM actuals p JOIN accounts a ON a.HKONT = p.HKONT
        WHERE p.KOSTL = '' AND a.TYPE IN ('revenue', 'cost')""")
    return [finding("missing_cost_centre", "error", month, belnr, item, account, "", cents,
                    f"{name}: {euro(cents)} has no cost centre")
            for month, belnr, item, account, cents, name in rows]


def check_unknown_account(db):
    """Every account must be in the account list, or the amount falls out of the report."""
    rows = db.execute("""
        SELECT p.MONAT, p.BELNR, p.BUZEI, p.HKONT, p.KOSTL, p.DMBTR
        FROM actuals p LEFT JOIN accounts a ON a.HKONT = p.HKONT
        WHERE a.HKONT IS NULL""")
    return [finding("unknown_account", "error", month, belnr, item, account, cc, cents,
                    f"Account {account} is not in the account list; "
                    f"{euro(cents)} would be missing from the report")
            for month, belnr, item, account, cc, cents in rows]


def check_duplicate_invoice(db):
    """Same vendor, same amount and same invoice number. Spaces, dashes and
    capital letters in the invoice number are ignored."""
    seen, found = {}, []
    rows = db.execute("""
        SELECT MONAT, BELNR, LIFNR, DMBTR, SGTXT FROM actuals
        WHERE LIFNR <> '' ORDER BY BUDAT, BELNR""")
    for month, belnr, vendor, cents, text in rows:
        match = INVOICE.search(text)
        if not match:
            continue                    # no invoice number: cannot be compared safely
        number = re.sub(r"[^A-Z0-9]", "", match[1].upper())
        key = (vendor, cents, number)
        if key in seen and seen[key] != belnr:
            found.append(finding("duplicate_invoice", "review", month, belnr, "", "", "", cents,
                                 f"Vendor {vendor}, {euro(cents)}, invoice {number} was "
                                 f"already booked in document {seen[key]}", related=seen[key]))
        else:
            seen[key] = belnr
    return found


def vendor_costs(db):
    """Cost lines of vendor invoices together with the service period named in the text."""
    rows = db.execute("""
        SELECT p.GJAHR, p.MONAT, p.BELNR, p.BUZEI, p.HKONT, p.KOSTL, p.DMBTR, p.SGTXT
        FROM actuals p JOIN accounts a ON a.HKONT = p.HKONT
        WHERE a.TYPE = 'cost' AND p.SHKZG = 'S'
          AND EXISTS (SELECT 1 FROM actuals v WHERE v.BUKRS = p.BUKRS AND v.GJAHR = p.GJAHR
                      AND v.BELNR = p.BELNR AND v.LIFNR <> '')""")
    for year, month, belnr, item, account, cc, cents, text in rows:
        match = PERIOD.search(text)
        if match:
            service = (match[2], match[1])
            yield service, (year, month), belnr, item, account, cc, cents


def check_wrong_period(db):
    """The invoice was booked before the month in which the service takes place."""
    return [finding("wrong_period", "error", posted[1], belnr, item, account, cc, cents,
                    f"Service is for {service[1]}/{service[0]} but was posted in "
                    f"{posted[1]}/{posted[0]}")
            for service, posted, belnr, item, account, cc, cents in vendor_costs(db)
            if service > posted]


def accruals(db, table):
    """{(year, month, account, cost centre): cents} for every accrual in a table."""
    result = defaultdict(int)
    for *key, cents in db.execute(f"""
            SELECT c.GJAHR, c.MONAT, c.HKONT, c.KOSTL, c.DMBTR
            FROM {table} c JOIN {table} l
              ON l.BUKRS = c.BUKRS AND l.GJAHR = c.GJAHR AND l.BELNR = c.BELNR
            JOIN accounts a ON a.HKONT = c.HKONT
            WHERE a.TYPE = 'cost' AND c.SHKZG = 'S'
              AND l.HKONT = '{ACCRUED_LIABILITIES}' AND l.SHKZG = 'H'"""):
        result[tuple(key)] += cents
    return result


def check_missing_accrual(db):
    """Two signs of a missing accrual:
    1. An invoice arrives late and its service month has no accrual.
    2. The same month of last year had an accrual, this year has none."""
    this_year, last_year = accruals(db, "actuals"), accruals(db, "prior_year")
    booked = {**this_year, **last_year}
    months_in = lambda table: {tuple(r) for r in db.execute(f"SELECT DISTINCT GJAHR, MONAT FROM {table}")}
    current, known = months_in("actuals"), months_in("actuals") | months_in("prior_year")
    found = {}

    for service, posted, belnr, _, account, cc, cents in vendor_costs(db):
        place = (*service, account, cc)
        if service < posted and service in known and place not in booked:
            found[place] = finding(
                "missing_accrual", "error", service[1], "", "", account, cc, cents,
                f"Invoice {belnr} for {service[1]}/{service[0]} was posted in {posted[1]}/{posted[0]}, "
                f"but {service[1]}/{service[0]} has no accrual", related=belnr)

    for (year, month, account, cc), cents in last_year.items():
        place = (str(int(year) + 1), month, account, cc)
        if place[:2] in current and place not in this_year and place not in found:
            found[place] = finding(
                "missing_accrual", "review", month, "", "", account, cc, cents,
                f"{month}/{year} had an accrual of {euro(cents)}, but {month}/{place[0]} has none")
    return list(found.values())


def check_unusual_manual(db):
    """Large manual postings. The amount limit can be changed at the top of this file."""
    rows = db.execute("""
        SELECT p.MONAT, p.BELNR, p.BUZEI, p.HKONT, p.KOSTL, p.DMBTR, p.SGTXT
        FROM actuals p LEFT JOIN accounts a ON a.HKONT = p.HKONT
        WHERE p.BELNR LIKE ? AND p.DMBTR >= ? AND COALESCE(a.TYPE, '') <> 'balance_sheet'""",
                      (MANUAL_PREFIX + "%", MANUAL_LIMIT))
    return [finding("unusual_manual_posting", "review", month, belnr, item, account, cc, cents,
                    f"Manual posting of {euro(cents)} with the text '{text}'")
            for month, belnr, item, account, cc, cents, text in rows]


ALL_CHECKS = [check_unbalanced, check_missing_cost_centre, check_unknown_account,
              check_duplicate_invoice, check_wrong_period, check_missing_accrual,
              check_unusual_manual]


def run_all(db):
    found = [f for check in ALL_CHECKS for f in check(db)]
    return sorted(found, key=lambda f: (f["MONAT"], f["CHECK"], f["BELNR"], f["BUZEI"]))
