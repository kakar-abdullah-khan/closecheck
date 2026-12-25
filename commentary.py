"""
CloseCheck, step 5: comments written by AI, checked by code.

1. build_package   collects the few figures and bookings the AI may see for one line
2. INSTRUCTIONS    the rules the AI has to follow
3. check_comment   compares every number and document number in the text with the package

In this version the comments are SAVED EXAMPLES in comments.json. They were written by Claude
from these packages. The app does not contact any AI, so it needs no key and costs nothing.
The fact check runs again every time a comment is shown.
"""
import hashlib
import json
import re
from pathlib import Path

from drilldown import bookings, breakdown, findings_for_line
from variances import ELECTRICITY, electricity_split, variance_report

SAVED = Path(__file__).resolve().parent / "comments.json"
MAX_BOOKINGS = 12
NO_CAUSE = {"en": "cause not visible in the data", "de": "ursache in den daten nicht sichtbar"}

INSTRUCTIONS = """You draft month-end variance comments for a controller.
Use only the figures and bookings in the package. Rules:
- Never calculate. Copy amounts exactly or rounded to whole euros. No totals, shares or estimates of your own.
- Every statement names its sources: document numbers, or "report" for calculated figures,
  or "finding" for a data problem.
- Mark each statement as "fact", "cause" (a possible cause) or "question".
- A cause must rest on bookings. If the bookings do not show one, write "cause not visible in the data"
  ("Ursache in den Daten nicht sichtbar") and add a question for the cost centre owner.
- If there is a data problem, say so and ask for it to be cleared up.
- Write one or two plain sentences per statement, in English and in German with the same numbers.
- Do not write dates, and write small counts as words."""


# ---------------------------------------------------------------- 1. what the AI may see
def build_package(db, findings, line, month, comparison="budget"):
    """Everything the AI gets for one line in one month. Amounts are in cents."""
    row = next(r for r in variance_report(db, [month])
               if r["LINE"] == line and r["COMPARISON"] == comparison)
    parts = breakdown(db, line, [month], comparison)
    largest = max(abs(p["VARIANCE"]) for p in parts)
    parts = [p for p in parts if p["VARIANCE"] and abs(p["VARIANCE"]) * 10 >= largest][:4]
    problems = findings_for_line(db, findings, line, [month])

    # Only bookings from the parts with a large difference, and those with a data problem
    places = {(p["ACCOUNT"], p["COST_CENTRE"]) for p in parts}
    problem_documents = {d for f in problems for d in (f["BELNR"], f["RELATED_BELNR"]) if d}
    relevant = [b for b in bookings(db, line, [month])
                if (b["ACCOUNT"], b["COST_CENTRE"] or "(no cost centre)") in places
                or b["BELNR"] in problem_documents]
    relevant.sort(key=lambda b: b["BELNR"] not in problem_documents)      # problems first

    package = {
        "line": line, "month": month, "comparison": comparison, "type": row["KIND"],
        "report": {k.lower(): row[k] for k in ("ACTUAL", "COMPARED_WITH", "VARIANCE")},
        "percent": row["PERCENT"], "direction": row["DIRECTION"],
        "parts": parts,
        "bookings": [{k: b[k] for k in ("BELNR", "ACCOUNT", "COST_CENTRE", "AMOUNT", "TEXT")}
                     for b in relevant[:MAX_BOOKINGS]],
        "findings": [{k: f[k] for k in ("CHECK", "CERTAINTY", "BELNR", "RELATED_BELNR",
                                        "AMOUNT_CENTS", "MESSAGE")} for f in problems],
    }
    if line == ELECTRICITY and comparison == "budget":
        split = electricity_split(db, [month])
        package["volume_effect"], package["price_effect"] = split["volume"], split["price"]
        package["sites"] = [{"site": s, "volume_effect": v, "price_effect": p}
                            for s, (v, p) in split["sites"].items()]
    return package


def fingerprint(package):
    """A short code that changes as soon as anything in the package changes."""
    return hashlib.sha256(json.dumps(package, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- 3. the fact check
DOCUMENT = re.compile(r"\b\d{10}\b")
PERIOD = re.compile(r"\b(?:0[1-9]|1[0-2])/\d{4}\b")
NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def to_hundredths(text, language):
    """'78,400.00' (English) and '78.400,00' (German) both become 7840000."""
    thousands, point = (",", ".") if language == "en" else (".", ",")
    pattern = rf"(\d{{1,3}}(?:\{thousands}\d{{3}})+|\d+)(?:\{point}(\d{{1,2}}))?"
    match = re.fullmatch(pattern, text)
    if not match:
        return None
    return int(match[1].replace(thousands, "")) * 100 + int((match[2] or "0").ljust(2, "0"))


def with_rounding(amounts):
    """The exact amount and the same amount in whole euros are both allowed."""
    exact = {abs(a) for a in amounts}
    return exact | {round(a / 100) * 100 for a in exact}


def report_amounts(package):
    amounts = list(package["report"].values())
    amounts += [p[k] for p in package["parts"] for k in ("ACTUAL", "COMPARED_WITH", "VARIANCE")]
    amounts += [package[k] for k in ("volume_effect", "price_effect") if k in package]
    amounts += [s[k] for s in package.get("sites", []) for k in ("volume_effect", "price_effect")]
    return amounts


def finding_amounts(package):
    amounts = [f["AMOUNT_CENTS"] for f in package["findings"]]
    for f in package["findings"]:
        amounts += [to_hundredths(m, "en") for m in re.findall(r"EUR ([\d,]+\.\d\d)", f["MESSAGE"])]
    return amounts


def document_amounts(package):
    """{document number: [amounts]} for every document the AI was shown."""
    known = {}
    for b in package["bookings"]:
        known.setdefault(b["BELNR"], []).append(b["AMOUNT"])
    for f in package["findings"]:
        for d in (f["BELNR"], f["RELATED_BELNR"]):
            if d:
                known.setdefault(d, []).append(f["AMOUNT_CENTS"])
    return known


def check_statement(text, sources, package, language):
    """Returns a list of problems. An empty list means the statement passed."""
    problems, documents = [], document_amounts(package)
    if not sources:
        problems.append("No source given")
    allowed = []
    for source in sources:
        if source == "report":
            allowed += report_amounts(package)
        elif source == "finding" and package["findings"]:
            allowed += finding_amounts(package)
        elif source in documents:
            allowed += documents[source]
        else:
            problems.append(f"Source {source} is not in the data for this line")
    allowed = with_rounding(allowed)

    for document in DOCUMENT.findall(text):
        if document not in sources:
            problems.append(f"Document {document} is not one of the sources")
    rest = DOCUMENT.sub(" ", text)

    seen = json.dumps([package["bookings"], package["findings"]])
    for period in PERIOD.findall(rest):
        if period not in seen:
            problems.append(f"Period {period} is not in the data for this line")
    rest = PERIOD.sub(" ", rest)

    for match in NUMBER.finditer(rest):
        number, after = match[0], rest[match.end():].lstrip()
        value = to_hundredths(number, language)
        if after.startswith("%"):
            percent = package["percent"]
            good = "report" in sources and percent is not None and value is not None \
                and value == round(abs(percent) * 100)
        else:
            good = value is not None and value in allowed
        if not good:
            problems.append(f"Number {number}{' %' if after.startswith('%') else ''} "
                            "is not in the sources of this statement")
    return problems


def numbers_in(text, language):
    """All figures in a text, to compare the English and the German version."""
    rest = PERIOD.sub(" ", DOCUMENT.sub(" ", text))
    return sorted([str(to_hundredths(n, language)) for n in NUMBER.findall(rest)]
                  + DOCUMENT.findall(text) + PERIOD.findall(text))


def check_comment(comment, package):
    """Check a whole comment. Returns {"ok": bool, "problems": [...]}."""
    problems = []
    if comment["fingerprint"] != fingerprint(package):
        problems.append("The data has changed since this comment was written")
    statements = comment["statements"]
    for n, s in enumerate(statements, start=1):
        for language in ("en", "de"):
            problems += [f"Statement {n} ({language}): {p}"
                         for p in check_statement(s[language], s["sources"], package, language)]
        if numbers_in(s["en"], "en") != numbers_in(s["de"], "de"):
            problems.append(f"Statement {n}: English and German do not contain the same numbers")
        if s["kind"] == "cause" and not any(DOCUMENT.fullmatch(x) for x in s["sources"]):
            problems.append(f"Statement {n}: a cause needs at least one document as its source")
    kinds = {s["kind"] for s in statements}
    if not kinds <= {"fact", "cause", "question"}:
        problems.append("Unknown kind of statement")
    if "cause" not in kinds:
        for language, words in NO_CAUSE.items():
            if not any(words in s[language].lower() for s in statements):
                problems.append(f"No cause given, but the text ({language}) does not say so")
        if "question" not in kinds:
            problems.append("No cause given and no question asked")
    if package["findings"] and not any("finding" in s["sources"] for s in statements):
        problems.append("The data problem in this line is not mentioned")
    return {"ok": not problems, "problems": problems}


# ---------------------------------------------------------------- saved examples
def load_comments():
    if not SAVED.exists():
        return {}
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    return {(c["month"], c["line"], c["comparison"]): c for c in saved["comments"]}
