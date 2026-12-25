"""
CloseCheck, steps 4 to 6: the screens.

Run with:   python -m streamlit run app.py

This file only displays. Every number comes from variances.py, drilldown.py and checks.py.
"""
import os
import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from checks import run_all
from commentary import build_package, check_comment, check_statement, load_comments
from drilldown import bookings, breakdown, findings_for_line, profit_effects
from evaluate import compare
from exports import ExportBlocked, collect, make_excel, make_report
from importer import ImportFailed, import_files
from review import ReviewError, approve, current, edit, history, open_reviews, reject
from variances import (LARGE_LIMIT, SMALL_LIMIT, SMALL_PERCENT, check_years, control_total,
                       electricity_split, variance_report)

ROOT = Path(__file__).resolve().parent
DATA, DATABASE = ROOT / "data", ROOT / "output" / "closecheck.db"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
CHECK_NAMES = {"unbalanced_document": "Debits and credits differ", "missing_cost_centre": "Missing cost centre",
               "unknown_account": "Unknown account", "duplicate_invoice": "Duplicate invoice",
               "wrong_period": "Wrong period", "missing_accrual": "Missing accrual",
               "unusual_manual_posting": "Unusual manual posting"}
BLUE, RED = "#257de0", "#ec4647"        # good / bad for profit; safe for colour-blind readers

st.set_page_config(page_title="CloseCheck", layout="wide")


# ---------------------------------------------------------------- helpers
@st.cache_resource(show_spinner="Importing the data ...")
def load(file_times):
    """Import once. Runs again by itself when a data file changes."""
    DATABASE.parent.mkdir(exist_ok=True)
    db, _ = import_files(DATA, DATABASE)
    year = check_years(db)
    found = run_all(db)
    db.close()
    return year, found


def euros(cents):
    return f"{cents / 100:,.0f}"


def signed(cents):
    text = f"{cents / 100:+,.0f}"
    return "0" if text in ("+0", "-0") else text


def table(rows, columns, money=(), change=(), colour_by=None, **options):
    """Show rows as a table. columns: {field: heading}. colour_by: field with the direction."""
    frame = pd.DataFrame(rows)
    shown = frame[list(columns)].rename(columns=columns)
    style = shown.style.format({**{columns[c]: euros for c in money}, **{columns[c]: signed for c in change}})
    if colour_by:
        colours = {"favourable": f"color: {BLUE}; font-weight: 600",
                   "unfavourable": f"color: {RED}; font-weight: 600"}
        style = style.apply(lambda column: [colours.get(d, "") for d in frame[colour_by]],
                            subset=[columns[c] for c in change])
    return st.dataframe(style, hide_index=True, width="stretch", **options)


# ---------------------------------------------------------------- load data
try:
    year, findings = load(tuple(sorted((p.name, p.stat().st_mtime) for p in DATA.glob("*"))))
except (ImportFailed, ValueError) as error:
    st.error("The data could not be imported.")
    st.code(str(error))
    st.stop()
db = sqlite3.connect(f"file:{DATABASE}?mode=ro", uri=True)       # read only

# On the public demo each visitor gets a private log that disappears with the visit.
# It is switched on by the setting CLOSECHECK_DEMO = 1. On your own computer the log is kept.
DEMO = os.environ.get("CLOSECHECK_DEMO") == "1"
if DEMO:
    if "reviews" not in st.session_state:
        st.session_state["reviews"] = open_reviews(":memory:")
    reviews = st.session_state["reviews"]
else:
    reviews = open_reviews()

# ---------------------------------------------------------------- choices on the left
available = [m for (m,) in db.execute("SELECT DISTINCT MONAT FROM actuals ORDER BY MONAT")]
with st.sidebar:
    st.title("CloseCheck")
    st.caption("Month-end variance analysis")
    # The demo opens on July, because it shows the most. Otherwise the newest month is shown.
    start = available.index("07") if DEMO and "07" in available else len(available) - 1
    chosen = st.selectbox("Month", available, index=start,
                          format_func=lambda m: f"{MONTHS[int(m) - 1]} {year}")
    period = st.radio("Period", ["Month only", "Year to date"])
    comparison = st.radio("Compare with", ["budget", "prior year"], format_func=str.capitalize)
    with st.expander("When does a difference matter?"):
        small = st.number_input("From this amount (EUR) ...", 0, value=SMALL_LIMIT // 100, step=1000)
        share = st.number_input("... if it is also at least (%)", 0, value=SMALL_PERCENT)
        large = st.number_input("Always from (EUR)", 0, value=LARGE_LIMIT // 100, step=5000)

months = [m for m in available if m <= chosen] if period == "Year to date" else [chosen]
name = MONTHS[int(chosen) - 1]
title = f"January to {name} {year}" if len(months) > 1 else f"{name} {year}"
report = [r for r in variance_report(db, months, (small * 100, share, large * 100))
          if r["COMPARISON"] == comparison]
by_line = {r["LINE"]: r for r in report}
control = control_total(db, months)
problems = [f for f in findings if f["MONAT"] in months]

st.info("Sample data. Musterstrom Solar GmbH is a fictional company."
        + (" Demo: your reviews are private and are deleted when you leave." if DEMO else ""))
if DEMO:
    with st.expander("New here? See the main idea in 2 minutes", expanded=True):
        st.markdown("""
CloseCheck helps a controller explain why results differ from budget. Stay on **July 2026** and try this:

1. **Overview:** see what hurt the profit most.
2. **Variances and bookings:** click **Maintenance** and scroll down to find the invoice behind it.
3. **Comments:** scroll to the end, change a number under **Try to fool the fact check** and press
   Cmd + Enter (Ctrl + Enter on Windows). The check catches it.
4. **Export:** the report is blocked until a person has approved every comment.

Code calculates all numbers. AI only drafted the comments, and a person has to approve them.
[Read the code on GitHub](https://github.com/kakar-abdullah-khan/closecheck)
""")
st.header(f"{title}, actual against {comparison}")
overview, variances, comments, data_problems, export = st.tabs(
    ["Overview", "Variances and bookings", "Comments", "Data problems", "Export"])

# ---------------------------------------------------------------- screen 1
with overview:
    if control["ok"]:
        st.success("Control total OK: every imported booking is in the report.")
    else:
        st.error(f"Control total blocked: EUR {abs(control['difference']) / 100:,.2f} was imported but is not "
                 "in the report, because an account is missing from the account list. See Data problems.")
    if problems:
        st.warning(f"{len(problems)} data problem{'s' if len(problems) > 1 else ''} in this period. "
                   "Check the Data problems tab before explaining the numbers.")

    revenue = [r for r in report if r["KIND"] == "revenue"]
    figures = [("Revenue", sum(r["ACTUAL"] for r in revenue), sum(r["VARIANCE"] for r in revenue))]
    figures += [(n, by_line[n]["ACTUAL"], by_line[n]["VARIANCE"]) for n in ("EBITDA", "EBIT")]
    for column, (label, actual, change) in zip(st.columns(3), figures):
        column.metric(f"{label} (EUR)", euros(actual), f"{signed(change)} against {comparison}",
                      delta_color="off" if change == 0 else "normal")

    st.subheader("What moved the profit?")
    st.caption(f"Effect of each line on EBIT compared with {comparison}, in EUR. Right is good for profit, "
               "left is bad.")
    effects = pd.DataFrame(profit_effects(report))
    effects["Effect"] = effects["EFFECT"] / 100
    effects["Label"] = effects["EFFECT"].map(signed)
    effects["Result"] = effects["Effect"].map(lambda v: "Favourable" if v > 0 else "Unfavourable")
    effects = effects[effects["EFFECT"] != 0].sort_values("Effect")
    if effects.empty:
        st.write("No differences in this period.")
    else:
        reach = effects["Effect"].abs().max() * 1.25
        base = alt.Chart(effects, height=alt.Step(30)).encode(
            y=alt.Y("LINE:N", sort=list(effects["LINE"]), title=None,
                    axis=alt.Axis(labelLimit=260, labelOverlap=False, ticks=False, domain=False)),
            x=alt.X("Effect:Q", title=None, scale=alt.Scale(domain=[-reach, reach]),
                    axis=alt.Axis(format="~s", tickCount=5)),
            tooltip=[alt.Tooltip("LINE:N", title="Line"), alt.Tooltip("Label:N", title="Effect in EUR"),
                     alt.Tooltip("Result:N")])
        bars = base.mark_bar(size=16).encode(
            color=alt.Color("Result:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=["Favourable", "Unfavourable"], range=[BLUE, RED])))
        right = base.transform_filter("datum.Effect > 0").mark_text(align="left", dx=6)
        left = base.transform_filter("datum.Effect < 0").mark_text(align="right", dx=-6)
        st.altair_chart(bars + right.encode(text="Label:N") + left.encode(text="Label:N"))

# ---------------------------------------------------------------- screen 2
with variances:
    st.caption("Click any cell in a row to see the bookings behind it. Blue is good for profit, red is bad. "
               "Coloured lines are large enough to need an explanation.")
    shown = [{**r, "SHARE": "n/a" if r["PERCENT"] is None else ("0.0 %" if r["PERCENT"] == 0 else f"{r['PERCENT']:+,.1f} %"),
              "MARK": r["DIRECTION"] if r["MATERIAL"] else ""} for r in report]
    event = table(shown, {"LINE": "Line", "ACTUAL": "Actual", "COMPARED_WITH": comparison.capitalize(),
                          "VARIANCE": "Variance", "SHARE": "%", "MARK": "Needs explanation"},
                  money=["ACTUAL", "COMPARED_WITH"], change=["VARIANCE"], colour_by="MARK",
                  on_select="rerun", selection_mode="single-cell", key="variance_table", height=458)
    cells = event.selection.cells
    if not cells:
        st.info("No line chosen yet. Click a row in the table, for example Maintenance.")
    else:
        row = report[cells[0][0]]
        line = row["LINE"]
        st.subheader(f"{line}: {signed(row['VARIANCE'])} EUR against {comparison}")
        if row["KIND"] == "result":
            st.write(f"{line} is calculated from other lines, so it has no bookings of its own. "
                     "These lines caused the difference:")
            parts = [e for e in profit_effects(report) if line == "EBIT" or e["LINE"] != "Depreciation"]
            table(sorted(parts, key=lambda e: e["EFFECT"]),
                  {"LINE": "Line", "EFFECT": "Effect on profit"}, change=["EFFECT"])
        else:
            for f in findings_for_line(db, findings, line, months):
                st.warning(f"Data problem: {CHECK_NAMES[f['CHECK']]}. {f['MESSAGE']}")
            if line == "Electricity revenue" and comparison == "budget":
                split = electricity_split(db, months)
                st.write("**Volume or price?**")
                sites = [{"SITE": s, "V": v, "P": p, "T": v + p} for s, (v, p) in split["sites"].items()]
                sites.append({"SITE": "All sites", "V": split["volume"], "P": split["price"],
                              "T": split["volume"] + split["price"]})
                table(sites, {"SITE": "Site", "V": "Volume effect", "P": "Price effect", "T": "Total"},
                      change=["V", "P", "T"])
                if not split["matches"]:
                    st.error("Volume and price do not add up to the booked variance.")
            st.write("**Where does the difference come from?**")
            table(breakdown(db, line, months, comparison),
                  {"ACCOUNT": "Account", "COST_CENTRE": "Cost centre", "ACTUAL": "Actual",
                   "COMPARED_WITH": comparison.capitalize(), "VARIANCE": "Variance"},
                  money=["ACTUAL", "COMPARED_WITH"], change=["VARIANCE"])
            found = bookings(db, line, months)
            st.write(f"**Bookings** ({len(found)}, largest first)")
            if found:
                table(found, {"DATE": "Date", "BELNR": "Document", "AMOUNT": "Amount", "TEXT": "Text",
                              "ACCOUNT": "Account", "COST_CENTRE": "Cost centre"}, money=["AMOUNT"])
                total = sum(b["AMOUNT"] for b in found)
                st.caption(f"Sum of the bookings: EUR {total / 100:,.2f}. "
                           + ("Matches the report." if total == row["ACTUAL"] else "DOES NOT MATCH THE REPORT."))

# ---------------------------------------------------------------- screen 3
KINDS = {"en": {"fact": "Fact", "cause": "Possible cause", "question": "Question"},
         "de": {"fact": "Fakt", "cause": "Mögliche Ursache", "question": "Frage"}}


def source_names(sources):
    names = {"report": "report figures", "finding": "data problem"}
    return ", ".join(names.get(s, f"document {s}") for s in sources)


STATUS = {"draft": "AI draft, not reviewed yet", "edited": "Edited, needs approval",
          "approved": "Approved", "rejected": "Rejected"}


def act(function, *arguments):
    """Carry out a review action and show the result."""
    try:
        function(reviews, *arguments)
    except ReviewError as problem:
        st.error(str(problem))
    else:
        st.rerun()


def review_buttons(comment, package, key):
    """Approve, edit or reject one comment."""
    left, middle, right = st.columns(3)
    if comment["status"] != "approved":
        if left.button("Approve", key=f"approve_{key}", type="primary", width="stretch",
                       disabled=not check_comment(comment, package)["ok"]):
            act(approve, person, comment, package)
    with middle.popover("Edit", width="stretch"):
        st.caption("Change both languages. Leave both empty to remove a statement. "
                   "After saving, the comment needs a new approval.")
        version = len(history(reviews))             # fresh boxes after every logged action
        texts = [(st.text_area(f"Statement {n}, English", s["en"], key=f"en_{key}_{n}_{version}"),
                  st.text_area(f"Statement {n}, Deutsch", s["de"], key=f"de_{key}_{n}_{version}"))
                 for n, s in enumerate(comment["statements"], start=1)]
        if st.button("Save changes", key=f"save_{key}"):
            act(edit, person, comment, package, texts)
    if comment["status"] != "rejected":
        with right.popover("Reject", width="stretch"):
            reason = st.text_input("Reason", key=f"reason_{key}")
            if st.button("Reject comment", key=f"reject_{key}"):
                act(reject, person, comment, reason)


with comments:
    st.caption("Saved example comments, drafted by Claude. The app does not contact any AI. "
               "Code checks every number and document number each time a comment is shown.")
    person = st.text_input("Your name (for the review log)", key="person", max_chars=60)
    language = {"English": "en", "Deutsch": "de"}[
        st.radio("Language", ["English", "Deutsch"], horizontal=True)]
    saved = load_comments()
    to_explain = [r for r in report if r["MATERIAL"] and r["KIND"] != "result"]
    if len(months) > 1:
        st.info("Comments are written per month. Choose Month only on the left.")
    elif not to_explain:
        st.success("No difference in this month is large enough to need an explanation.")
    else:
        examples = []
        for r in to_explain:
            st.subheader(f"{r['LINE']}: {signed(r['VARIANCE'])} EUR against {comparison}")
            comment = saved.get((chosen, r["LINE"], comparison))
            if comment is None:
                st.info("There is no saved comment for this line. Saved examples cover the comparison with "
                        "budget at the standard limits.")
                continue
            comment = current(reviews, comment)
            package = build_package(db, findings, r["LINE"], chosen, comparison)
            result = check_comment(comment, package)
            for s in comment["statements"]:
                st.markdown(f"**{KINDS[language][s['kind']]}:** {s[language]}")
                st.caption(f"Source: {source_names(s['sources'])}")
                examples.append((r["LINE"], s, package))
            signed_by = f" by {comment['person']}, {comment['time'][:16].replace('T', ' ')}" if comment["person"] else ""
            st.write(f"Status: **{STATUS[comment['status']]}**{signed_by}"
                     + (f". Reason: {comment['note']}" if comment["note"] else ""))
            if result["ok"]:
                st.success("Fact check passed: every number and document number is in the data.")
            else:
                st.error("Fact check failed. This comment cannot be approved:\n\n- "
                         + "\n- ".join(result["problems"]))
            review_buttons(comment, package, f"{chosen}_{r['LINE']}")
        if examples:
            st.divider()
            st.subheader("Try to fool the fact check")
            st.write("Change a number below and press Cmd + Enter (Ctrl + Enter on Windows).")
            pick = st.selectbox("Statement", range(len(examples)), key=f"pick_{chosen}",
                                format_func=lambda i: f"{examples[i][0]}: {examples[i][1][language][:70]} ...")
            _, s, package = examples[pick]
            text = st.text_area("Text", s[language], key=f"try_{chosen}_{language}_{pick}")
            wrong = check_statement(text, s["sources"], package, language)
            if wrong:
                st.error("Caught:\n\n- " + "\n- ".join(wrong))
            else:
                st.success("Passed: every number is in the sources of this statement.")

# ---------------------------------------------------------------- screen 4
with data_problems:
    everything = st.toggle("Show the whole year", value=False)
    pool = findings if everything else problems
    wanted = st.multiselect("Type of problem", sorted({CHECK_NAMES[f["CHECK"]] for f in pool}),
                            placeholder="All types")
    listed = [f for f in pool if not wanted or CHECK_NAMES[f["CHECK"]] in wanted]
    st.caption("Error means a rule is clearly broken. Review means it looks suspicious and a person must decide.")
    if listed:
        table([{**f, "MONTH": MONTHS[int(f["MONAT"]) - 1], "TYPE": CHECK_NAMES[f["CHECK"]],
                "SURE": f["CERTAINTY"].capitalize(), "DOC": f["BELNR"] or "none"} for f in listed],
              {"MONTH": "Month", "SURE": "Status", "TYPE": "Problem", "DOC": "Document",
               "AMOUNT_CENTS": "Amount", "MESSAGE": "What was found"}, money=["AMOUNT_CENTS"])
    else:
        st.success("No data problems in this selection.")
    if (DATA / "answer_key.csv").exists():
        with st.expander("How good are the checks? (test with planted errors)"):
            result = compare(findings, DATA / "answer_key.csv")
            st.write(f"The sample data contains {result['planted']} errors planted on purpose. The checks found "
                     f"{len(result['found'])} of them, with {len(result['false_alarms'])} false alarms. The data and "
                     "the checks have the same author, so real company data would be harder.")

# ---------------------------------------------------------------- screen 5
with export:
    month_name = f"{name} {year}"
    st.write(f"**Export for {month_name}**, compared with budget. The standard limits always apply here "
             "(EUR 10,000 and 5 %, or EUR 50,000).")
    approved, reasons = collect(db, findings, reviews, chosen)
    if reasons:
        st.error("Export blocked:\n\n- " + "\n- ".join(reasons))
    else:
        st.success("Ready: the control total is right and every needed comment is approved.")
        if any(f["MONAT"] == chosen for f in findings):
            st.warning("There are open data problems in this month. They are listed in both files.")
        report_language = {"English": "en", "Deutsch": "de"}[
            st.radio("Language of the one-page report", ["English", "Deutsch"], horizontal=True)]
        try:
            st.download_button("Download Excel workbook", make_excel(db, findings, reviews, chosen),
                               f"CloseCheck_{year}-{chosen}_variances.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            st.download_button("Download one-page report (PDF)",
                               make_report(db, findings, reviews, chosen, report_language),
                               f"CloseCheck_{year}-{chosen}_report_{report_language}.pdf", "application/pdf")
        except ExportBlocked as problem:
            st.error(str(problem))
    st.subheader("Review log")
    log = history(reviews, chosen)
    if log:
        table([{**h, "TIME": h["TIME"][:19].replace("T", " ")} for h in log],
              {"TIME": "Time", "PERSON": "Person", "ACTION": "Action", "LINE": "Line", "NOTE": "Reason",
               "TEXT_EN": "Text at that time"})
    else:
        st.write("Nothing has been reviewed for this month yet.")
if not DEMO:
    reviews.close()
db.close()
