"""
CloseCheck, step 6b: the Excel workbook and the one-page report (PDF).

Both refuse to work while anything is open: a wrong control total, or a large variance
against budget whose comment is not approved. The test is inside the export itself,
so the screen cannot get around it.

The files are an approved snapshot. They contain finished values from the Python code
and no Excel formulas.
"""
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from commentary import build_package, check_comment, load_comments
from drilldown import bookings
from review import current, history
from variances import check_years, control_total, electricity_split, variance_report

MONTHS = {"en": ["January", "February", "March", "April", "May", "June", "July", "August",
                 "September", "October", "November", "December"],
          "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
                 "September", "Oktober", "November", "Dezember"]}
LINES_DE = {"Electricity revenue": "Stromerlöse",
            "Battery and grid service revenue": "Batterie- und Netzdienstleistungen",
            "Maintenance": "Instandhaltung", "Grid fees": "Netzentgelte", "Land lease": "Pacht",
            "Insurance": "Versicherung", "Personnel": "Personal", "IT": "IT",
            "Other operating costs": "Sonstige Betriebskosten", "Depreciation": "Abschreibungen"}
CHECKS = {"unbalanced_document": ("Debits and credits differ", "Soll und Haben ungleich"),
          "missing_cost_centre": ("Missing cost centre", "Kostenstelle fehlt"),
          "unknown_account": ("Unknown account", "Unbekanntes Konto"),
          "duplicate_invoice": ("Possible duplicate invoice", "Mögliche Doppelbuchung"),
          "wrong_period": ("Wrong period", "Falsche Periode"),
          "missing_accrual": ("Missing accrual", "Fehlende Rückstellung"),
          "unusual_manual_posting": ("Unusual manual posting", "Auffällige manuelle Buchung")}
WORDS = {
    "en": {"title": "Management report", "sample": "Sample data. Musterstrom Solar GmbH is a fictional company.",
           "head": ["EUR", "Actual", "Budget", "Variance", "%", "Prior year", "Variance"],
           "comments": "Large variances against budget", "none": "No variance is large enough to need a comment.",
           "problems": "Open data problems", "no_problems": "None", "fact": "", "cause": "Possible cause: ",
           "question": "Open question: ", "document": "document", "no_document": "no document",
           "control": "Control total OK.", "approved": "Comments drafted by AI, checked by code, approved by",
           "red": "Red: large variance, unfavourable. Blue: large variance, favourable."},
    "de": {"title": "Managementbericht", "sample": "Beispieldaten. Die Musterstrom Solar GmbH ist ein fiktives Unternehmen.",
           "head": ["EUR", "Ist", "Budget", "Abweichung", "%", "Vorjahr", "Abweichung"],
           "comments": "Große Abweichungen zum Budget", "none": "Keine Abweichung ist groß genug für einen Kommentar.",
           "problems": "Offene Datenprobleme", "no_problems": "Keine", "fact": "", "cause": "Mögliche Ursache: ",
           "question": "Offene Frage: ", "document": "Beleg", "no_document": "ohne Beleg",
           "control": "Kontrollsumme stimmt.", "approved": "Kommentare von KI entworfen, per Code geprüft, freigegeben von",
           "red": "Rot: große Abweichung, ungünstig. Blau: große Abweichung, günstig."}}


class ExportBlocked(Exception):
    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__("; ".join(reasons))


# ---------------------------------------------------------------- the gate
def collect(db, findings, reviews, month):
    """Returns (approved comments, reasons why the export is blocked).
    Always uses the standard materiality limits, so changing them on screen cannot skip a comment."""
    approved, reasons, saved = [], [], load_comments()
    control = control_total(db, [month])
    if not control["ok"]:
        reasons.append(f"Control total is wrong: EUR {abs(control['difference']) / 100:,.2f} was imported "
                       "but is not in the report.")
    if not electricity_split(db, [month])["matches"]:
        reasons.append("Volume and price effect do not add up to the booked variance.")
    for row in variance_report(db, [month]):
        if row["COMPARISON"] != "budget" or row["KIND"] == "result" or not row["MATERIAL"]:
            continue
        line = row["LINE"]
        if (month, line, "budget") not in saved:
            reasons.append(f"{line}: there is no comment.")
            continue
        comment = current(reviews, saved[month, line, "budget"])
        if comment["status"] != "approved":
            reasons.append(f"{line}: the comment is not approved (status: {comment['status']}).")
        elif not check_comment(comment, build_package(db, findings, line, month))["ok"]:
            reasons.append(f"{line}: the approved comment no longer passes the fact check.")
        else:
            approved.append(comment)
    return approved, reasons


def approved_or_stop(db, findings, reviews, month):
    approved, reasons = collect(db, findings, reviews, month)
    if reasons:
        raise ExportBlocked(reasons)
    return approved


# ---------------------------------------------------------------- Excel
def make_excel(db, findings, reviews, month):
    approved = approved_or_stop(db, findings, reviews, month)
    year = check_years(db)
    title = f"{MONTHS['en'][int(month) - 1]} {year}"
    book = Workbook()
    book.remove(book.active)

    def sheet(name, heading, columns, rows):
        """columns: [(header, width, number format or None)]"""
        ws = book.create_sheet(name)
        ws["A1"], ws["A2"] = f"{heading}, {title}", WORDS["en"]["sample"]
        ws["A1"].font, ws["A2"].font = Font(name="Arial", size=14, bold=True), Font(name="Arial", size=10, italic=True)
        for c, (header, width, _) in enumerate(columns, start=1):
            cell = ws.cell(4, c, header)
            cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F3A5F")
            cell.alignment = Alignment(horizontal="right" if columns[c - 1][2] else "left", vertical="center",
                                       indent=0 if columns[c - 1][2] else 1)
            ws.column_dimensions[get_column_letter(c)].width = width
        for r, values in enumerate(rows, start=5):
            for c, value in enumerate(values, start=1):
                cell = ws.cell(r, c, value)
                if isinstance(value, str):
                    cell.data_type = "s"            # text stays text, even if it starts with =
                cell.font = Font(name="Arial", size=10)
                number = columns[c - 1][2]
                cell.alignment = Alignment(horizontal=None if number else "left", vertical="top",
                                           indent=0 if number else 1, wrap_text=columns[c - 1][1] >= 45)
                if number and not isinstance(value, str):
                    cell.number_format = number
                elif number:
                    cell.alignment = Alignment(horizontal="right", vertical="top")
        ws.freeze_panes = "A5"
        ws.sheet_view.showGridLines = False
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        return ws

    eur, share = "#,##0.00;-#,##0.00;0.00", "0.0%"
    rows = []
    for r in variance_report(db, [month]):
        percent = "n/a" if r["PERCENT"] is None else r["VARIANCE"] / abs(r["COMPARED_WITH"])
        rows.append([r["LINE"], r["COMPARISON"].capitalize(), r["ACTUAL"] / 100, r["COMPARED_WITH"] / 100,
                     r["VARIANCE"] / 100, percent, r["DIRECTION"], "yes" if r["MATERIAL"] else "no"])
    ws = sheet("Variances", "Variances in EUR", [("Line", 36, None), ("Compared with", 15, None), ("Actual", 16, eur),
               ("Comparison", 16, eur), ("Variance", 16, eur), ("%", 11, share), ("Effect on profit", 16, None),
               ("Large", 9, None)], rows)
    for r in range(5, 5 + len(rows)):
        if ws.cell(r, 1).value in ("EBITDA", "EBIT"):
            for c in range(1, 9):
                ws.cell(r, c).font = Font(name="Arial", size=10, bold=True)
        if ws.cell(r, 8).value == "yes":
            blue = ws.cell(r, 7).value == "favourable"
            ws.cell(r, 5).font = Font(name="Arial", size=10, bold=True, color="1757AC" if blue else "C0282A")

    split = electricity_split(db, [month])
    rows = [[s, v / 100, p / 100, (v + p) / 100] for s, (v, p) in split["sites"].items()]
    rows.append(["All sites", split["volume"] / 100, split["price"] / 100, split["booked_variance"] / 100])
    sheet("Volume and price", "Electricity revenue against budget in EUR",
          [("Site", 16, None), ("Volume effect", 16, eur), ("Price effect", 16, eur), ("Total", 16, eur)], rows)

    sheet("Comments", "Approved comments",
          [("Line", 30, None), ("Kind", 11, None), ("English", 60, None), ("Deutsch", 60, None),
           ("Sources", 24, None), ("Approved by", 20, None), ("Approved at", 27, None)],
          [[c["line"], s["kind"], s["en"], s["de"], ", ".join(s["sources"]), c["person"], c["time"]]
           for c in approved for s in c["statements"]])

    lines = [c["line"] for c in approved]
    sheet("Bookings", "Bookings behind the commented lines, in EUR",
          [("Line", 30, None), ("Date", 12, None), ("Document", 14, None), ("Account", 28, None),
           ("Cost centre", 20, None), ("Amount", 16, eur), ("Text", 50, None)],
          [[line, b["DATE"], b["BELNR"], f"{b['HKONT']} {b['ACCOUNT']}", b["COST_CENTRE"], b["AMOUNT"] / 100, b["TEXT"]]
           for line in lines for b in bookings(db, line, [month])])

    sheet("Data problems", "Open data problems",
          [("Problem", 28, None), ("Status", 10, None), ("Document", 14, None), ("Amount", 16, eur), ("What was found", 90, None)],
          [[CHECKS[f["CHECK"]][0], f["CERTAINTY"], f["BELNR"] or "none", f["AMOUNT_CENTS"] / 100, f["MESSAGE"]]
           for f in findings if f["MONAT"] == month])

    sheet("Review log", "Review log, newest first",
          [("Time", 27, None), ("Person", 20, None), ("Action", 12, None), ("Line", 30, None), ("Reason", 45, None),
           ("Text at that time", 90, None)],
          [[h["TIME"], h["PERSON"], h["ACTION"], h["LINE"], h["NOTE"], h["TEXT_EN"]] for h in history(reviews, month)])

    out = BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- one-page report
def make_report(db, findings, reviews, month, language="en"):
    approved = approved_or_stop(db, findings, reviews, month)
    year, w = check_years(db), WORDS[language]

    def swap(text):                                     # 1,234.5 -> 1.234,5
        return text.translate(str.maketrans(",.", ".,")) if language == "de" else text

    def whole(cents, plus=False):
        text = f"{cents / 100:+,.0f}" if plus else f"{cents / 100:,.0f}"
        return swap("0" if text in ("+0", "-0") else text)

    def name(line):
        return LINES_DE.get(line, line) if language == "de" else line

    font = lambda size, **more: ParagraphStyle("s", fontName="Helvetica", fontSize=size, leading=size * 1.25, **more)
    body, small = font(10, spaceAfter=2), font(8, textColor=colors.HexColor("#555555"))
    heading = font(11.5, spaceBefore=7, spaceAfter=3, textColor=colors.HexColor("#1F3A5F"))

    story = [Paragraph(f"<b>{w['title']}, {MONTHS[language][int(month) - 1]} {year}</b>", font(16, spaceAfter=3)),
             Paragraph(w["sample"], small), Spacer(1, 6)]

    rows = variance_report(db, [month])
    budget = [r for r in rows if r["COMPARISON"] == "budget"]
    prior = {r["LINE"]: r for r in rows if r["COMPARISON"] == "prior year"}
    cells, style = [w["head"]], [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("LINEBELOW", (0, 1), (-1, -1), .25, colors.HexColor("#D0D0D0")),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    for i, r in enumerate(budget, start=1):
        p = prior[r["LINE"]]
        share = "n/a" if r["PERCENT"] is None else swap(f"{r['PERCENT']:+,.1f}") if r["PERCENT"] else swap("0.0")
        cells.append([name(r["LINE"]), whole(r["ACTUAL"]), whole(r["COMPARED_WITH"]), whole(r["VARIANCE"], True),
                      share, whole(p["COMPARED_WITH"]), whole(p["VARIANCE"], True)])
        if r["KIND"] == "result":
            style += [("FONT", (0, i), (-1, i), "Helvetica-Bold", 9),
                      ("BACKGROUND", (0, i), (-1, i), colors.HexColor("#EEF2F7"))]
        if r["MATERIAL"]:
            colour = "#1757AC" if r["DIRECTION"] == "favourable" else "#C0282A"
            style += [("TEXTCOLOR", (3, i), (4, i), colors.HexColor(colour)),
                      ("FONT", (3, i), (4, i), "Helvetica-Bold", 9)]
    story += [Table(cells, colWidths=[62 * mm] + [x * mm for x in (21, 21, 22, 17, 21, 22)], style=TableStyle(style)),
              Paragraph(w["red"], small), Paragraph(f"<b>{w['comments']}</b>", heading)]

    if not approved:
        story.append(Paragraph(w["none"], body))
    for c in approved:
        text = " ".join(f"{w[s['kind']] and '<i>' + w[s['kind']] + '</i>'}{escape(s[language])}" for s in c["statements"])
        story.append(Paragraph(f"<b>{name(c['line'])}.</b> {text}", font(10, spaceAfter=4)))

    story.append(Paragraph(f"<b>{w['problems']}</b>", heading))
    problems = [f for f in findings if f["MONAT"] == month]
    for f in problems:
        where = f"{w['document']} {f['BELNR']}" if f["BELNR"] else w["no_document"]
        story.append(Paragraph(f"{CHECKS[f['CHECK']][language == 'de']}: {whole(f['AMOUNT_CENTS'])} EUR, {where}", body))
    if not problems:
        story.append(Paragraph(w["no_problems"], body))
    people = ", ".join(sorted({c["person"] for c in approved}))
    story += [Spacer(1, 6), Paragraph(w["control"] + (f" {w['approved']} {escape(people)}." if people else ""), small)]

    out, pages = BytesIO(), []
    pdf = SimpleDocTemplate(out, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=13 * mm,
                            bottomMargin=11 * mm, title=f"{w['title']} {month}/{year}", author="CloseCheck")
    count = lambda canvas, document: pages.append(document.page)
    pdf.build(story, onFirstPage=count, onLaterPages=count)
    if len(pages) > 1:
        raise ExportBlocked(["The report is longer than one page. Please shorten the comments."])
    return out.getvalue()
