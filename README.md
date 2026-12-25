# CloseCheck

A small month-end variance analysis tool for controllers. It checks the bookings, compares actual
results with budget and prior year, and prepares comments that a person has to approve.

**[Try the live demo](https://closecheck.streamlit.app)** (it may need a moment to wake up)

**All data is invented.** Musterstrom Solar GmbH does not exist, and nothing comes from a real employer.

![Overview for July 2026](images/overview.png)

## The idea: use AI for text, never for numbers

- All figures are calculated in Python and SQL.
- AI only drafts the comments. Code then checks every amount, percentage and document number.
- A comment that fails the check cannot be approved.
- Nothing can be exported until a person has approved every comment that is needed.

![A wrong number is refused](images/fact-check.png)

## What it does

1. **Import** an SAP-style export plus budget and prior year (CSV or Excel).
2. **Check** the bookings with seven rules, such as duplicate invoices and missing accruals.
3. **Calculate** variances, and split electricity revenue into a volume and a price effect.
4. **Comment** on large variances in English and German, with the bookings as sources.
5. **Review:** approve, edit or reject, with a log of every action.
6. **Export** an Excel workbook and a one-page PDF report.

## Results on the sample data

| Test | Result |
|---|---|
| Planted booking errors found | 15 of 15 |
| False alarms | 0 |
| Falsified amounts, percentages and document numbers caught in comments | 202 of 202 |
| Automatic tests passed | 110 |

The sample data and the checks have the same author, so real company data would be harder.
The time saving has not been measured yet.

## Run it

You need Python 3.9 or newer. On Windows, type `python` instead of `python3`.

```
python3 -m pip install -r requirements.txt
python3 -m streamlit run app.py
```

To run the tests: `python3 -m pytest`

## Known limits

- **The comments are saved examples.** Claude drafted them in a chat from the prepared figures.
  The app does not contact any AI.
- The fact check compares numbers, not meaning. "Below" instead of "above" budget is not caught.
- There is no login, so the log shows the name that was typed, not proof of who it was.
- No live SAP connection, no VAT, one currency, one company.
- The checks would miss, for example, a duplicate invoice without an invoice number in the text.

## How it was built

I built this with Claude, an AI assistant by Anthropic. I set the goal and the control rules, and I
ran and tested the tool. Claude wrote most of the code. The notes on each step, with decisions and
limits, are in the [docs](docs) folder.

| File | Job |
|---|---|
| `generate_sample_data.py` | Creates the invented data and plants the errors |
| `importer.py`, `checks.py` | Import and data checks |
| `evaluate.py` | Compares the findings with the answer key. The checks never read that key |
| `variances.py`, `drilldown.py` | Calculations, and the bookings behind each number |
| `commentary.py`, `comments.json` | Comments and fact check |
| `review.py`, `exports.py` | Approval, log, Excel and PDF |
| `app.py` | The screens |
| `run_checks.py`, `run_report.py` | The same results in the Terminal |
