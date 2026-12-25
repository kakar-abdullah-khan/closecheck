"""
CloseCheck, step 1: create the sample data and the answer key.

ALL DATA IS INVENTED. Musterstrom Solar GmbH does not exist.

Run it with:   python generate_sample_data.py
It writes seven CSV files into the folder "data" next to this script.

How it works
  Part 1  Fixed lists: accounts, cost centres, sites
  Part 2  Volumes and prices (MWh and EUR per MWh)
  Part 3  A completely CLEAN ledger for each year
  Part 4  Errors planted into the 2026 ledger, each written to the answer key
  Part 5  Document numbers assigned, files written

Money is stored as whole cents (integers). Computers store decimals such as
0.10 slightly inexactly; whole cents always add up exactly.
"""

import calendar
import copy
import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 2026            # same seed = same "random" numbers on every run
YEAR = 2026
PRIOR = 2025
COMPANY = "1000"       # BUKRS
OUT = Path(__file__).resolve().parent / "data"

# ---------------------------------------------------------------- Part 1
# number: (name, type, report line)
ACCOUNTS = {
    "400000": ("Electricity sales", "revenue", "Electricity revenue"),
    "401000": ("Battery trading revenue", "revenue", "Battery and grid service revenue"),
    "402000": ("Grid service revenue", "revenue", "Battery and grid service revenue"),
    "500000": ("Maintenance contracts", "cost", "Maintenance"),
    "501000": ("Repairs and spare parts", "cost", "Maintenance"),
    "510000": ("Grid fees", "cost", "Grid fees"),
    "520000": ("Land lease", "cost", "Land lease"),
    "530000": ("Insurance", "cost", "Insurance"),
    "600000": ("Salaries", "cost", "Personnel"),
    "601000": ("Social security, employer share", "cost", "Personnel"),
    "610000": ("IT licences and services", "cost", "IT"),
    "620000": ("Travel", "cost", "Other operating costs"),
    "621000": ("Legal and audit", "cost", "Other operating costs"),
    "622000": ("Office costs", "cost", "Other operating costs"),
    "700000": ("Depreciation", "cost", "Depreciation"),
    # Balance sheet accounts: the other side of each posting, not in the report
    "100000": ("Accumulated depreciation", "balance_sheet", ""),
    "120000": ("Trade receivables", "balance_sheet", ""),
    "160000": ("Trade payables", "balance_sheet", ""),
    "170000": ("Accrued liabilities", "balance_sheet", ""),
    "175000": ("Payroll liabilities", "balance_sheet", ""),
}
RECEIVABLES, PAYABLES, ACCRUED, PAYROLL, ACC_DEPR = (
    "120000", "160000", "170000", "175000", "100000")

COST_CENTRES = {
    "1000": ("Head office", "Head office"),
    "2100": ("Solar park Nord", "Nord"),
    "2200": ("Solar park Mitte", "Mitte"),
    "2300": ("Solar park Sued", "Sued"),
    "2310": ("Battery Sued", "Sued"),
}
SOLAR = {"2100": "Nord", "2200": "Mitte", "2300": "Sued"}

# Fixed monthly amounts in EUR, by cost centre
MAINT_CONTRACT = {"2100": 14000, "2200": 9000, "2300": 20000, "2310": 6000}
LEASE = {"2100": 6500, "2200": 4000, "2300": 9500}
INSURANCE = {"2100": 3000, "2200": 2000, "2300": 4500, "2310": 2500}
SALARIES = {"1000": 62000, "2100": 9000, "2200": 9000, "2300": 9000}
DEPRECIATION = {"1000": 2500, "2100": 24000, "2200": 14000, "2300": 36000, "2310": 24000}
GRID_FIXED = {"2100": 8000, "2200": 5000, "2300": 12000}
GRID_PER_MWH_CENTS = 150
REPAIR_BUDGET = {"2100": 5000, "2200": 4000, "2300": 7000, "2310": 2000}
SOCIAL_PERCENT = 21

VENDOR = {"500000": "100101", "501000": "100102", "510000": "100103",
          "520000": "100104", "530000": "100105", "610000": "100106",
          "620000": "100107", "621000": "100108", "622000": "100109"}

# ---------------------------------------------------------------- Part 2
YEARLY_MWH = {"2100": 20000, "2200": 12000, "2300": 30000}
SUN_SHARE = [.025, .045, .085, .115, .135, .140, .140, .120, .090, .055, .030, .020]
BUDGET_PRICE = [78, 74, 66, 60, 57, 56, 57, 60, 66, 72, 78, 80]    # EUR per MWh


def make_volumes(rng, year):
    """Return {(month, cost centre): (budget MWh, actual MWh, budget price, actual price)}.
    Prices are in cents. The year's stories are switched on for 2026 only."""
    result = {}
    for m in range(1, 13):
        price_factor = rng.uniform(.97, 1.04)
        if year == YEAR and m in (6, 7):
            price_factor = .88                      # story: low summer prices
        for cc, yearly in YEARLY_MWH.items():
            budget_mwh = round(yearly * SUN_SHARE[m - 1])
            sun = rng.uniform(.95, 1.05)
            if year == YEAR and m == 4:
                sun = rng.uniform(.80, .84)         # story: cloudy April
            if year == YEAR and m == 7 and cc == "2200":
                sun = .55                           # story: inverter failure Mitte
            budget_price = BUDGET_PRICE[m - 1] * 100
            result[m, cc] = (budget_mwh, round(budget_mwh * sun),
                             budget_price, round(budget_price * price_factor))
    return result


# ---------------------------------------------------------------- Part 3
def eur(amount):
    """Euros to whole cents."""
    return round(amount * 100)


def day(year, month, d):
    return date(year, month, d)


def month_end(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def line(account, cost_centre, side, cents, vendor=""):
    """One line item. side: S = debit (Soll), H = credit (Haben)."""
    return {"HKONT": account, "KOSTL": cost_centre, "SHKZG": side,
            "cents": cents, "LIFNR": vendor}


def document(kind, posting_date, text, lines, doc_date=None):
    """One accounting document. kind decides the document number range."""
    return {"kind": kind, "BUDAT": posting_date, "BLDAT": doc_date or posting_date,
            "SGTXT": text, "lines": lines}


class Ledger:
    """Collects the documents of one year."""

    def __init__(self, rng, year):
        self.rng, self.year, self.docs, self.invoice_no = rng, year, [], 0

    def vendor_invoice(self, account, cc, cents, month, what, period=None, d=None):
        """Debit the cost, credit trade payables."""
        self.invoice_no += 1
        period = period or f"{month:02d}/{self.year}"
        posted = day(self.year, month, d or self.rng.randint(5, 24))
        vendor = VENDOR[account]
        text = f"{what} {period} inv RE{vendor[-3:]}-{self.year % 100}{self.invoice_no:04d}"
        doc = document("vendor", posted, text,
                       [line(account, cc, "S", cents),
                        line(PAYABLES, "", "H", cents, vendor)],
                       doc_date=posted - timedelta(days=self.rng.randint(1, 4)))
        self.docs.append(doc)
        return doc

    def customer_invoice(self, account, cc, cents, month, what):
        """Debit receivables, credit revenue."""
        self.docs.append(document(
            "customer", month_end(self.year, month), f"{what} {month:02d}/{self.year}",
            [line(RECEIVABLES, "", "S", cents), line(account, cc, "H", cents)]))

    def general(self, kind, posted, text, lines):
        doc = document(kind, posted, text, lines)
        self.docs.append(doc)
        return doc

    def accrual(self, account, cc, cents, month, what):
        """Cost belongs to this month but the invoice is not here yet."""
        return self.general("automatic", month_end(self.year, month),
                            f"Accrual {what} {month:02d}/{self.year}",
                            [line(account, cc, "S", cents), line(ACCRUED, "", "H", cents)])

    def reversal(self, account, cc, cents, month, what, period):
        """Undo last month's accrual, so the real invoice is not counted twice."""
        return self.general("automatic", day(self.year, month, 1),
                            f"Reversal accrual {what} {period}",
                            [line(ACCRUED, "", "S", cents), line(account, cc, "H", cents)])


def grid_fee(year, month, cc, mwh):
    cents = eur(GRID_FIXED[cc]) + GRID_PER_MWH_CENTS * mwh
    if year == YEAR and month >= 9:
        cents = round(cents * 1.35)                 # story: new grid tariff
    return cents


def rounded_estimate(cents):
    """Accruals are estimates, so round to the nearest 100 euros."""
    return round(cents / 10000) * 10000


def build_clean_ledger(rng, year, volumes, previous_december):
    """All postings of one year, without any error.
    previous_december: {cost centre: grid fee of last December in cents}."""
    led = Ledger(rng, year)
    level = 1.0 if year == YEAR else .97            # prior-year costs about 3% lower

    for m in range(1, 13):
        # Revenue
        for cc, site in SOLAR.items():
            _, mwh, _, price = volumes[m, cc]
            led.customer_invoice("400000", cc, mwh * price, m, f"Electricity sales {site}")
        led.customer_invoice("401000", "2310", eur(rng.randint(40000, 48000) * level), m,
                             "Battery trading")
        service = rng.randint(27000, 32000)
        if year == YEAR and m == 11:
            service += 38000        # story WITHOUT a visible reason in the bookings
        led.customer_invoice("402000", "2310", eur(service * level), m, "Grid services")

        # Fixed monthly costs
        for cc, amount in MAINT_CONTRACT.items():
            led.vendor_invoice("500000", cc, eur(amount * level), m, "Maintenance contract")
        for cc, amount in LEASE.items():
            led.vendor_invoice("520000", cc, eur(amount * level), m, "Land lease")
        for cc, amount in INSURANCE.items():
            led.vendor_invoice("530000", cc, eur(amount * level), m, "Insurance premium")

        # Small repairs
        for cc, budget in REPAIR_BUDGET.items():
            for _ in range(2):
                led.vendor_invoice("501000", cc,
                                   eur(round(budget / 2 * level * rng.uniform(.7, 1.25), 2)),
                                   m, rng.choice(["Spare parts", "Module repair", "Cable repair"]))

        # Grid fees: the invoice always arrives one month late. So: estimate at
        # month-end, reverse on the 1st, then book the real invoice.
        for cc in SOLAR:
            if m == 1:
                last_fee, period = previous_december[cc], f"12/{year - 1}"
            else:
                last_fee = grid_fee(year, m - 1, cc, volumes[m - 1, cc][1])
                period = f"{m - 1:02d}/{year}"
            led.reversal("510000", cc, rounded_estimate(last_fee), m, "grid fees", period)
            led.vendor_invoice("510000", cc, last_fee, m, "Grid fees", period=period)
            this_fee = grid_fee(year, m, cc, volumes[m, cc][1])
            led.accrual("510000", cc, rounded_estimate(this_fee), m, "grid fees")

        # Personnel
        for cc, salary in SALARIES.items():
            pay = eur(salary * level)
            if year == YEAR and cc == "1000" and m >= 3:
                pay += eur(5500)                    # story: new employee from March
            social = pay * SOCIAL_PERCENT // 100
            led.general("automatic", day(year, m, 25), f"Payroll {m:02d}/{year}",
                        [line("600000", cc, "S", pay), line("601000", cc, "S", social),
                         line(PAYROLL, "", "H", pay + social)])

        # IT and other operating costs, all head office
        led.vendor_invoice("610000", "1000", eur(5200 * level), m, "ERP licences")
        led.vendor_invoice("610000", "1000",
                           eur(round(3300 * level * rng.uniform(.9, 1.1), 2)), m, "IT support")
        led.vendor_invoice("621000", "1000",
                           eur(round(3000 * level * rng.uniform(.8, 1.2), 2)), m, "Legal advice")
        for _ in range(2):
            led.vendor_invoice("622000", "1000",
                               eur(round(2000 * level * rng.uniform(.8, 1.2), 2)), m, "Office costs")
        if m != 8:                                  # nobody travels in August
            for _ in range(2):
                led.vendor_invoice("620000", "1000", eur(round(rng.uniform(450, 1000), 2)),
                                   m, "Business trip")

        # Depreciation
        for cc, amount in DEPRECIATION.items():
            led.general("automatic", month_end(year, m), f"Depreciation {m:02d}/{year}",
                        [line("700000", cc, "S", eur(amount)), line(ACC_DEPR, "", "H", eur(amount))])

    # Year-end audit: cost of December, invoice arrives the next March
    led.reversal("621000", "1000", eur(45000), 3, "audit fee", f"12/{year - 1}")
    led.vendor_invoice("621000", "1000", eur(46200), 3, "Audit fee", period=f"12/{year - 1}")
    led.accrual("621000", "1000", eur(45000), 12, "audit fee")

    # One-off events of 2026
    if year == YEAR:
        led.vendor_invoice("501000", "2300", eur(14800), 4, "Module cleaning", d=9)
        led.vendor_invoice("501000", "2200", eur(78400), 7, "Inverter replacement")
        led.vendor_invoice("621000", "1000", eur(16500), 9, "Legal fees lease dispute")
        led.vendor_invoice("610000", "1000", eur(28000), 10, "ERP migration project", d=8)
    return led


def make_budget(volumes):
    """Rows: (month, account, cost centre, cents). Budget amounts are always positive."""
    rows = []
    for m in range(1, 13):
        for cc in SOLAR:
            mwh, _, price, _ = volumes[m, cc]
            rows.append((m, "400000", cc, mwh * price))
            # The budget was made before the new grid tariff was known
            rows.append((m, "510000", cc, eur(GRID_FIXED[cc]) + GRID_PER_MWH_CENTS * mwh))
        rows += [(m, "401000", "2310", eur(44000)), (m, "402000", "2310", eur(30000))]
        for account, table in [("500000", MAINT_CONTRACT), ("501000", REPAIR_BUDGET),
                               ("520000", LEASE), ("530000", INSURANCE),
                               ("600000", SALARIES), ("700000", DEPRECIATION)]:
            rows += [(m, account, cc, eur(v)) for cc, v in table.items()]
        rows += [(m, "601000", cc, eur(v) * SOCIAL_PERCENT // 100) for cc, v in SALARIES.items()]
        rows += [(m, "610000", "1000", eur(8500)), (m, "620000", "1000", eur(1500)),
                 (m, "621000", "1000", eur(3000 + (45000 if m == 12 else 0))),
                 (m, "622000", "1000", eur(4000))]
    return sorted(rows)


# ---------------------------------------------------------------- Part 4
class Planter:
    """Plants errors in a clean ledger and writes each one to the answer key."""

    def __init__(self, ledger):
        self.led, self.key, self.touched = ledger, [], set()

    def find(self, month, account, cc, words):
        """First untouched document that matches. Stops the script if there is none."""
        for doc in self.led.docs:
            if (id(doc) not in self.touched and doc["BUDAT"].month == month
                    and words in doc["SGTXT"]
                    and any(l["HKONT"] == account and l["KOSTL"] == cc for l in doc["lines"])):
                self.touched.add(id(doc))
                return doc
        raise LookupError(f"No document found: {month} {account} {cc} {words}")

    def note(self, record, kind, month, account, cc, cents, effect, why, fix,
             doc=None, item=None, related=None):
        """effect: by how many cents that month's reported cost is too high (+)
        or too low (-). None means it cannot be stated as one number."""
        self.key.append(dict(record=record, kind=kind, month=month, account=account, cc=cc,
                             cents=cents, effect=effect, why=why, fix=fix,
                             doc=doc, item=item, related=related))

    # ---- the seven error types ----
    def duplicate(self, month, account, cc, words, days_later, reformat=False):
        original = self.find(month, account, cc, words)
        copy_doc = copy.deepcopy(original)
        copy_doc["BUDAT"] += timedelta(days=days_later)
        if reformat:            # typed differently the second time: RE106-260123 -> RE 106 260123
            head, number = copy_doc["SGTXT"].split("inv RE")
            copy_doc["SGTXT"] = f"{head}inv RE {number.replace('-', ' ')}"
        self.led.docs.append(copy_doc)
        self.touched.add(id(copy_doc))
        cents = copy_doc["lines"][0]["cents"]
        self.note("error", "duplicate_invoice", month, account, cc, cents, cents,
                  "Same vendor, amount and invoice number booked twice"
                  + (", invoice number typed differently" if reformat else ""),
                  "Reverse the second document", copy_doc, related=original)

    def missing_cost_centre(self, month, account, cc, words):
        doc = self.find(month, account, cc, words)
        doc["lines"][0]["KOSTL"] = ""
        self.note("error", "missing_cost_centre", month, account, "", doc["lines"][0]["cents"], 0,
                  f"Cost line has no cost centre (should be {cc}); no site carries this cost",
                  f"Add cost centre {cc}", doc, item=1)

    def wrong_period(self, month, account, cc, words):
        """Move a document one month earlier than the service it is for."""
        doc = self.find(month, account, cc, words)
        for field in ("BUDAT", "BLDAT"):
            doc[field] = doc[field].replace(month=month - 1, day=min(doc[field].day, 28))
        cents = doc["lines"][0]["cents"]
        self.note("error", "wrong_period", month - 1, account, cc, cents, cents,
                  f"Service is for {month:02d}/{YEAR} but it was posted in {month - 1:02d}/{YEAR}; "
                  f"cost in {month:02d} is too low by the same amount",
                  f"Move the cost to period {month:02d}", doc, item=1)

    def missing_accrual(self, month, account, cc, what, has_later_invoice):
        """Delete the accrual and, if there is one, its reversal in the next month."""
        accrual = self.find(month, account, cc, f"Accrual {what}")
        cents = accrual["lines"][0]["cents"]
        self.led.docs.remove(accrual)
        invoice = None
        if has_later_invoice:
            self.led.docs.remove(self.find(month + 1, account, cc, f"Reversal accrual {what}"))
            invoice = self.find(month + 1, account, cc, what.capitalize())
        self.note("error", "missing_accrual", month, account, cc, cents, -cents,
                  "Cost belongs to this month but nothing was booked"
                  + ("; next month carries two months of cost" if invoice else ""),
                  "Post the accrual", related=invoice)

    def unbalanced(self, month, account, cc, words, item):
        """Swap the first two digits of one line, a typical typing mistake."""
        doc = self.find(month, account, cc, words)
        target = doc["lines"][item - 1]
        right = target["cents"]
        digits = str(right)
        target["cents"] = int(digits[1] + digits[0] + digits[2:])
        assert target["cents"] != right
        difference = target["cents"] - right
        on_cost = ACCOUNTS[target["HKONT"]][1] == "cost"
        self.note("error", "unbalanced_document", month, target["HKONT"], target["KOSTL"],
                  abs(difference), difference if on_cost else 0,
                  f"Digits swapped: {right / 100:.2f} was typed as {target['cents'] / 100:.2f}, "
                  "so debits and credits differ",
                  "Correct the amount", doc, item=item)

    def unusual_manual(self, month, account, cc, amount, side, text):
        other = "H" if side == "S" else "S"
        doc = self.led.general("manual", month_end(YEAR, month), text,
                               [line(account, cc, side, eur(amount)),
                                line(ACCRUED, "", other, eur(amount))])
        self.touched.add(id(doc))
        self.note("error", "unusual_manual_posting", month, account, cc, eur(amount),
                  eur(amount) if side == "S" else -eur(amount),
                  "Large round manual posting at month-end with no invoice and no clear reason",
                  "Ask who posted it and for supporting documents", doc, item=1)

    def unknown_account(self, month, account, cc, words, wrong_account):
        doc = self.find(month, account, cc, words)
        doc["lines"][0]["HKONT"] = wrong_account
        cents = doc["lines"][0]["cents"]
        self.note("error", "unknown_account", month, wrong_account, cc, cents, -cents,
                  f"Account {wrong_account} is not in accounts.csv, so the cost falls out of the report",
                  f"Post to {account} or add the account to the list", doc, item=1)


def plant_everything(led):
    p = Planter(led)
    # ---- 15 errors ----
    p.unknown_account(1, "622000", "1000", "Office costs", "625000")
    p.unbalanced(2, "621000", "1000", "Legal advice", item=2)               # vendor side
    p.missing_cost_centre(3, "610000", "1000", "IT support")
    p.duplicate(4, "501000", "2300", "Module cleaning", days_later=9)
    p.missing_cost_centre(5, "501000", "2300", "")
    p.missing_accrual(5, "510000", "2300", "grid fees", has_later_invoice=True)
    p.unbalanced(6, "500000", "2100", "Maintenance contract", item=1)       # cost side
    p.unusual_manual(7, "622000", "1000", 185000, "S", "Correction misc")
    p.wrong_period(9, "501000", "2100", "")                                 # lands in August
    p.wrong_period(10, "520000", "2200", "Land lease")                      # lands in September
    p.duplicate(10, "610000", "1000", "ERP migration", days_later=12, reformat=True)
    p.missing_cost_centre(10, "620000", "1000", "Business trip")
    p.unusual_manual(11, "500000", "2300", 96000, "H", "Adjustment")
    p.unknown_account(11, "501000", "2200", "", "519000")
    p.missing_accrual(12, "621000", "1000", "audit fee", has_later_invoice=False)

    # ---- 6 harmless lookalikes: correct bookings that a careless check would flag ----
    first = led.vendor_invoice("501000", "2300", eur(3250), 9, "Cable repair", d=10)
    second = led.vendor_invoice("501000", "2300", eur(3250), 9, "Cable repair", d=17)
    p.note("lookalike", "duplicate_invoice", 9, "501000", "2300", eur(3250), 0,
           "Same vendor and amount, but two different invoice numbers", "None", second, related=first)

    big = p.find(7, "501000", "2200", "Inverter replacement")
    p.note("lookalike", "unusual_manual_posting", 7, "501000", "2200", eur(78400), 0,
           "Large, but a normal vendor invoice with a clear reason", "None", big, item=1)

    reclass = led.general("manual", day(YEAR, 8, 20), "Reclass battery service Sued 08/2026",
                          [line("500000", "2310", "S", eur(1200)), line("500000", "2300", "H", eur(1200))])
    p.note("lookalike", "unusual_manual_posting", 8, "500000", "2310", eur(1200), 0,
           "Manual, but small and it only moves cost between two cost centres", "None", reclass)

    p.note("lookalike", "missing_accrual", 8, "620000", "1000", eur(1500), 0,
           "Travel is budgeted but nothing is booked, because nobody travelled", "None")

    late = p.find(10, "510000", "2100", "Grid fees")
    p.note("lookalike", "wrong_period", 10, "510000", "2100", late["lines"][0]["cents"], 0,
           "Invoice for 09/2026 posted in October, but September has an accrual that was reversed",
           "None", late, item=1)

    payroll = p.find(6, "600000", "1000", "Payroll")
    p.note("lookalike", "unbalanced_document", 6, "600000", "1000", payroll["lines"][0]["cents"], 0,
           "Three lines: no single debit equals the credit, but the totals match", "None", payroll)
    return p.key


# ---------------------------------------------------------------- Part 5
NUMBER_RANGE = {"manual": 1000000000, "customer": 1800000000,
                "vendor": 1900000000, "automatic": 3000000000}
POSTING_FIELDS = ["BUKRS", "GJAHR", "MONAT", "BELNR", "BUZEI", "BLDAT", "BUDAT",
                  "HKONT", "KOSTL", "SHKZG", "DMBTR", "LIFNR", "SGTXT"]


def money(cents):
    """Whole cents to text with two decimals, without using decimals in between."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def number_documents(docs):
    """Numbers are given after planting, in date order, so they do not reveal the errors."""
    docs.sort(key=lambda d: d["BUDAT"])
    counters = dict(NUMBER_RANGE)
    for doc in docs:
        counters[doc["kind"]] += 1
        doc["BELNR"] = str(counters[doc["kind"]])


def write_csv(name, header, rows):
    OUT.mkdir(exist_ok=True)
    with open(OUT / name, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def posting_rows(docs):
    for doc in docs:
        for i, l in enumerate(doc["lines"], start=1):
            yield [COMPANY, doc["BUDAT"].year, f"{doc['BUDAT'].month:02d}", doc["BELNR"], f"{i:03d}",
                   doc["BLDAT"], doc["BUDAT"], l["HKONT"], l["KOSTL"], l["SHKZG"],
                   money(l["cents"]), l["LIFNR"], doc["SGTXT"]]


def key_rows(key):
    counters = {"error": 0, "lookalike": 0}
    for e in key:
        counters[e["record"]] += 1
        yield [f"{e['record'][0].upper()}{counters[e['record']]:02d}", e["record"], e["kind"],
               "actuals.csv", YEAR, f"{e['month']:02d}",
               e["doc"]["BELNR"] if e["doc"] else "", f"{e['item']:03d}" if e["item"] else "",
               e["account"], e["cc"], money(e["cents"]), money(e["effect"]),
               e["related"]["BELNR"] if e["related"] else "", e["why"], e["fix"]]


def main():
    # Separate random streams: changing one year does not change the other
    rng_prior, rng_actual = random.Random(SEED - 1), random.Random(SEED)
    vol_prior, vol_actual = make_volumes(rng_prior, PRIOR), make_volumes(rng_actual, YEAR)

    december_2024 = {cc: grid_fee(2024, 12, cc, round(YEARLY_MWH[cc] * SUN_SHARE[11])) for cc in SOLAR}
    december_2025 = {cc: grid_fee(PRIOR, 12, cc, vol_prior[12, cc][1]) for cc in SOLAR}
    prior = build_clean_ledger(rng_prior, PRIOR, vol_prior, december_2024)
    actual = build_clean_ledger(rng_actual, YEAR, vol_actual, december_2025)

    key = plant_everything(actual)                  # only 2026 gets errors
    number_documents(prior.docs)
    number_documents(actual.docs)

    write_csv("actuals.csv", POSTING_FIELDS, posting_rows(actual.docs))
    write_csv("prior_year.csv", POSTING_FIELDS, posting_rows(prior.docs))
    write_csv("budget.csv", ["GJAHR", "MONAT", "HKONT", "KOSTL", "AMOUNT"],
              [[YEAR, f"{m:02d}", a, cc, money(c)] for m, a, cc, c in make_budget(vol_actual)])
    write_csv("volumes.csv", ["GJAHR", "MONAT", "SITE", "KOSTL", "BUDGET_MWH", "ACTUAL_MWH",
                              "BUDGET_PRICE", "ACTUAL_PRICE"],
              [[YEAR, f"{m:02d}", SOLAR[cc], cc, bm, am, money(bp), money(ap)]
               for (m, cc), (bm, am, bp, ap) in vol_actual.items()])
    write_csv("accounts.csv", ["HKONT", "NAME", "TYPE", "REPORT_LINE"],
              [[a, *v] for a, v in ACCOUNTS.items()])
    write_csv("cost_centres.csv", ["KOSTL", "NAME", "SITE"],
              [[c, *v] for c, v in COST_CENTRES.items()])
    write_csv("answer_key.csv", ["ID", "RECORD", "TYPE", "FILE", "GJAHR", "MONAT", "BELNR", "BUZEI",
                                 "HKONT", "KOSTL", "AMOUNT", "COST_EFFECT", "RELATED_BELNR",
                                 "WHY", "CORRECTION"], key_rows(key))
    print(f"Wrote 7 files to {OUT}")


if __name__ == "__main__":
    main()
