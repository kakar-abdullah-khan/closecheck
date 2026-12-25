# CloseCheck: import and data checks (step 2)

## Result on the sample data (25 December 2026)
- 15 of 15 planted errors found, 0 false alarms, 0 of 6 lookalikes wrongly flagged.
- Same result on 186 other randomly generated data sets (2,790 of 2,790 errors, 0 false alarms).
- 48 automatic tests pass.

**How to read this honestly:** the same author wrote the sample data and the checks, and all data
sets come from the same generator. This shows that the checks work as designed. It does not show
that they would find every error in real company data.

## Files
| File | Job |
|---|---|
| `importer.py` | Reads CSV or Excel, refuses unreadable data, stores it in SQLite, compares totals |
| `checks.py` | The seven checks. Never reads the answer key |
| `evaluate.py` | Compares findings with the answer key |
| `run_checks.py` | Runs everything and writes `output/findings.csv` |

## The seven checks
| Check | Rule | Certainty |
|---|---|---|
| Unbalanced document | Debits and credits of a document differ | error |
| Missing cost centre | Revenue or cost line without cost centre | error |
| Unknown account | Account is not in `accounts.csv` | error |
| Duplicate invoice | Same vendor, amount and invoice number | review |
| Wrong period | Invoice booked before the service month named in the text | error |
| Missing accrual | Late invoice without accrual, or accrual existed last year but not this year | error / review |
| Unusual manual posting | Manual posting of EUR 10,000 or more (adjustable) | review |

`review` means suspicious: a person decides.

## Known limits
- Duplicates are missed if the invoice number is absent from the text or the amount differs.
- Period checks need the service month in the text, written like 04/2026.
- An accrual that is missing this year, was never booked before and has no later invoice is not found.
- A document with the same wrong amount on both sides balances, so it is not found.
- Manual postings are recognised only by the document number range (10...).
