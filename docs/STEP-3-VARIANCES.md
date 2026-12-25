# CloseCheck: variance calculations (step 3)

## Result (25 December 2026)
- 67 automatic tests pass (all steps together), run on Python 3.9.
- The worked example from the brief gives -3,500 = volume -8,000 + price +4,500.
- All 288 monthly comparisons (12 months, 12 lines, budget and prior year) match a second,
  separate calculation.
- 16 report lines are flagged against budget over the year, and 16 against prior year
  (month by month, without EBITDA and EBIT).

## Files
| File | Job |
|---|---|
| `variances.py` | Rules and calculations |
| `run_report.py` | Shows the report for a month (`7`) or the year to date (`7 ytd`) |
| `tests/test_variances.py` | Tests |

## Decisions the brief left open
- If the comparison is zero there is no percentage, so EUR 10,000 alone flags the line.
- Volume and price effects are calculated per site and month, then added up. Budget only, because
  there is no prior-year volume file.
- The report uses the bookings as imported. It does not correct errors by itself.

## Control total
January (EUR 2,088.11) and November (EUR 1,660.57) are BLOCKED, because these costs sit on accounts
missing from the account list. This is intended. They pass once the accounts are added. The block
is only shown for now; the export it must stop is built in step 6.

## Limits
- The control total does not catch wrong amounts, duplicates or wrong periods. The data checks do.
- A favourable variance can come from an error: November maintenance looks EUR 99,117 better than
  budget, mainly because of the unexplained manual posting of EUR 96,000.
