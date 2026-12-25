"""
CloseCheck, step 3: compare actual results with budget and prior year.

SQL adds up the bookings. Python applies the rules. AI is not involved.
All amounts are whole cents. Revenue and cost are both shown as positive numbers.
"""

# Materiality limits a controller may change
SMALL_LIMIT = 10_000_00       # cents: EUR 10,000 ...
SMALL_PERCENT = 5             # ... together with at least 5 %
LARGE_LIMIT = 50_000_00       # cents: EUR 50,000 is always flagged

DEPRECIATION = "Depreciation"
ELECTRICITY = "Electricity revenue"
COMPARISONS = {"budget": "budget", "prior year": "prior_year"}


# ------------------------------------------------ the rules from the brief
def variance(actual, comparison):
    return actual - comparison


def percent(actual, comparison):
    """Variance in % of the comparison. None (shown as n/a) if the comparison is zero."""
    if comparison == 0:
        return None
    return round((actual - comparison) / abs(comparison) * 100, 1)


def direction(difference, kind):
    """More revenue or profit is favourable, more cost is unfavourable."""
    if difference == 0:
        return "none"
    good = difference < 0 if kind == "cost" else difference > 0
    return "favourable" if good else "unfavourable"


def is_material(actual, comparison, limits=(SMALL_LIMIT, SMALL_PERCENT, LARGE_LIMIT)):
    """At least EUR 10,000 and 5 %, or at least EUR 50,000 (the limits can be changed).
    If the comparison is zero there is no percentage, so EUR 10,000 alone is enough."""
    small, small_percent, large = limits
    size = abs(actual - comparison)
    if size >= large:
        return True
    return size >= small and size * 100 >= small_percent * abs(comparison)


def volume_and_price(budget_mwh, actual_mwh, budget_price, actual_price):
    """Split a revenue variance. Volume effect + price effect = total variance."""
    volume_effect = (actual_mwh - budget_mwh) * budget_price
    price_effect = (actual_price - budget_price) * actual_mwh
    return volume_effect, price_effect


# ------------------------------------------------ reading the database
def marks(months):
    return ",".join("?" * len(months))


def check_years(db):
    """Budget must be for the same year as the actuals, prior year for the year before."""
    years = {t: [r[0] for r in db.execute(f"SELECT DISTINCT GJAHR FROM {t}")]
             for t in ("actuals", "budget", "volumes", "prior_year")}
    this = years["actuals"]
    if len(this) != 1 or years["budget"] != this or years["volumes"] != this \
            or years["prior_year"] != [str(int(this[0]) - 1)]:
        raise ValueError(f"The files do not cover matching years: {years}")
    return this[0]


def report_lines(db):
    """Report lines in the order of the account list: [(name, 'revenue' or 'cost')]."""
    return list(dict.fromkeys(db.execute(
        "SELECT REPORT_LINE, TYPE FROM accounts WHERE TYPE <> 'balance_sheet' ORDER BY rowid")))


def totals(db, table, months):
    """{report line: cents}. In postings, revenue is a credit (H) and cost is a debit (S)."""
    if table == "budget":
        amount = "t.AMOUNT"
    else:
        amount = """CASE WHEN (a.TYPE = 'cost') = (t.SHKZG = 'S')
                         THEN t.DMBTR ELSE -t.DMBTR END"""
    return dict(db.execute(f"""
        SELECT a.REPORT_LINE, SUM({amount})
        FROM {table} t JOIN accounts a ON a.HKONT = t.HKONT
        WHERE a.TYPE <> 'balance_sheet' AND t.MONAT IN ({marks(months)})
        GROUP BY a.REPORT_LINE""", months))


def add_results(lines, amounts):
    """EBITDA = revenue - all costs except depreciation. EBIT = EBITDA - depreciation."""
    full = {name: amounts.get(name, 0) for name, _ in lines}
    revenue = sum(full[name] for name, kind in lines if kind == "revenue")
    costs = sum(full[name] for name, kind in lines if kind == "cost" and name != DEPRECIATION)
    full["EBITDA"] = revenue - costs
    full["EBIT"] = full["EBITDA"] - full.get(DEPRECIATION, 0)
    return full


# ------------------------------------------------ the report
def variance_report(db, months, limits=(SMALL_LIMIT, SMALL_PERCENT, LARGE_LIMIT)):
    """One row per report line and comparison, for one month or several together."""
    lines = report_lines(db)
    order = [(n, k) for n, k in lines if n != DEPRECIATION] + [("EBITDA", "result")] \
        + [(n, k) for n, k in lines if n == DEPRECIATION] + [("EBIT", "result")]
    actual = add_results(lines, totals(db, "actuals", months))
    rows = []
    for label, table in COMPARISONS.items():
        other = add_results(lines, totals(db, table, months))
        for name, kind in order:
            a, c = actual[name], other[name]
            rows.append({"LINE": name, "KIND": kind, "COMPARISON": label, "ACTUAL": a, "COMPARED_WITH": c,
                         "VARIANCE": variance(a, c), "PERCENT": percent(a, c),
                         "DIRECTION": direction(a - c, kind), "MATERIAL": is_material(a, c, limits)})
    return rows


def electricity_split(db, months):
    """Volume and price effect against budget, calculated per site and month, then added up."""
    sites = {}
    for site, *numbers in db.execute(f"""
            SELECT SITE, BUDGET_MWH, ACTUAL_MWH, BUDGET_PRICE, ACTUAL_PRICE
            FROM volumes WHERE MONAT IN ({marks(months)}) ORDER BY rowid""", months):
        effects = volume_and_price(*numbers)
        old = sites.get(site, (0, 0))
        sites[site] = (old[0] + effects[0], old[1] + effects[1])
    volume = sum(v for v, _ in sites.values())
    price = sum(p for _, p in sites.values())
    booked = totals(db, "actuals", months).get(ELECTRICITY, 0) - totals(db, "budget", months).get(ELECTRICITY, 0)
    return {"sites": sites, "volume": volume, "price": price, "booked_variance": booked,
            "matches": volume + price == booked}


def control_total(db, months):
    """Everything imported must arrive in the report. The left side is added up straight
    from the postings, without using the report lines. An account that is missing from the
    account list is therefore included on the left but not on the right."""
    imported = db.execute(f"""
        SELECT COALESCE(SUM(CASE WHEN SHKZG = 'H' THEN DMBTR ELSE -DMBTR END), 0)
        FROM actuals
        WHERE MONAT IN ({marks(months)})
          AND HKONT NOT IN (SELECT HKONT FROM accounts WHERE TYPE = 'balance_sheet')""",
                          months).fetchone()[0]
    reported = add_results(report_lines(db), totals(db, "actuals", months))["EBIT"]
    return {"imported": imported, "reported": reported, "difference": imported - reported,
            "ok": imported == reported}
