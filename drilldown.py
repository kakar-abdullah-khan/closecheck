"""
CloseCheck, step 4a: find the bookings behind a number.

The amounts have the same sign as in the report, so the bookings of a line
always add up exactly to the "Actual" of that line.
"""
from variances import COMPARISONS, marks

# A booking on the normal side of its account counts as plus, on the other side as minus
SIGNED = "CASE WHEN (a.TYPE = 'cost') = (t.SHKZG = 'S') THEN t.DMBTR ELSE -t.DMBTR END"


def bookings(db, line, months):
    """Every booking in one report line, largest first."""
    rows = db.execute(f"""
        SELECT t.BUDAT, t.BELNR, t.HKONT, a.NAME, t.KOSTL, COALESCE(c.NAME, ''), {SIGNED}, t.SGTXT
        FROM actuals t JOIN accounts a ON a.HKONT = t.HKONT
        LEFT JOIN cost_centres c ON c.KOSTL = t.KOSTL
        WHERE a.REPORT_LINE = ? AND a.TYPE <> 'balance_sheet' AND t.MONAT IN ({marks(months)})
        ORDER BY t.DMBTR DESC, t.BELNR, t.BUZEI""", [line, *months])
    names = ["DATE", "BELNR", "HKONT", "ACCOUNT", "KOSTL", "COST_CENTRE", "AMOUNT", "TEXT"]
    return [dict(zip(names, r)) for r in rows]


def breakdown(db, line, months, comparison):
    """Split one line by account and cost centre, largest difference first."""
    def add_up(table):
        amount = "t.AMOUNT" if table == "budget" else SIGNED
        return {(account, centre): cents for account, centre, cents in db.execute(f"""
            SELECT a.NAME, COALESCE(c.NAME, '(no cost centre)'), SUM({amount})
            FROM {table} t JOIN accounts a ON a.HKONT = t.HKONT
            LEFT JOIN cost_centres c ON c.KOSTL = t.KOSTL
            WHERE a.REPORT_LINE = ? AND a.TYPE <> 'balance_sheet' AND t.MONAT IN ({marks(months)})
            GROUP BY 1, 2""", [line, *months])}
    actual, other = add_up("actuals"), add_up(COMPARISONS[comparison])
    rows = [{"ACCOUNT": k[0], "COST_CENTRE": k[1], "ACTUAL": actual.get(k, 0),
             "COMPARED_WITH": other.get(k, 0), "VARIANCE": actual.get(k, 0) - other.get(k, 0)}
            for k in set(actual) | set(other)]
    return sorted(rows, key=lambda r: (-abs(r["VARIANCE"]), r["ACCOUNT"], r["COST_CENTRE"]))


def profit_effects(rows):
    """How much each line moves the profit. Higher cost lowers profit, so its sign is turned.
    Without depreciation the effects add up to the EBITDA variance, with it to EBIT."""
    return [{"LINE": r["LINE"], "EFFECT": -r["VARIANCE"] if r["KIND"] == "cost" else r["VARIANCE"]}
            for r in rows if r["KIND"] != "result"]


def findings_for_line(db, findings, line, months):
    """Data problems that touch the bookings or accounts of one report line. A problem of
    another month is included if one of its documents is booked here (a late invoice)."""
    documents = {b["BELNR"] for b in bookings(db, line, months)}
    accounts = {a for (a,) in db.execute("SELECT HKONT FROM accounts WHERE REPORT_LINE = ?", (line,))}
    return [f for f in findings
            if (f["MONAT"] in months and (f["BELNR"] in documents or f["HKONT"] in accounts))
            or f["RELATED_BELNR"] in documents]
