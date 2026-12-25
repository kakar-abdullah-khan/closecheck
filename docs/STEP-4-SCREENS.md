# CloseCheck: screens (step 4)

## Result (25 December 2026)
- 77 automatic tests pass (all steps together) on Python 3.9 with Streamlit 1.50.
- The tests open the app for all 12 months, for month and year to date, against budget and prior year.
- For every line and period, the bookings shown add up to the figure in the report.
- The click on a line was tried in Chrome on the July data. It is not covered by an automatic test.

## Files
| File | Job |
|---|---|
| `app.py` | The screens. Only displays, does no variance calculations |
| `drilldown.py` | Finds the bookings, accounts and cost centres behind a number |
| `variances.py` | Changed: the materiality limits can now be set on screen |
| `tests/test_screens.py` | Tests |

## Screens
1. **Overview:** control total, number of data problems, revenue, EBITDA, EBIT, what moved the profit.
2. **Variances and bookings:** the table; clicking a line shows its data problems, where the
   difference comes from, and every booking.
3. **Data problems:** all findings, with a filter by type.

## Limits
- Runs only on the user's own computer so far. Publishing is step 7.
- Reads the files in the `data` folder. There is no upload button yet.
- Problems cannot be corrected or marked as done in the app.
