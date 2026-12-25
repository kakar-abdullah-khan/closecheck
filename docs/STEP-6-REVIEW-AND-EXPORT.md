# CloseCheck: approval, log and exports (step 6)

## Result (25 December 2026)
- 108 automatic tests pass (all steps together) on Python 3.9.
- Tried in Chrome for July: approve three comments, put in a wrong number (approval was refused),
  correct it, approve again, download both files.

## Files
| File | Job |
|---|---|
| `review.py` | Approve, edit, reject, and the log |
| `exports.py` | The export block, the Excel workbook and the one-page PDF |
| `app.py` | Changed: buttons in the Comments tab, new Export tab |
| `requirements.txt` | Changed: adds reportlab (below version 5, because version 5 needs Python 3.10) and pypdf |
| `tests/test_review_and_export.py` | Tests |
| `tests/test_commentary.py` | Changed: adjusted to the new screen |

## Rules
- A name is required for every action, and a reason for a rejection.
- An edited comment goes through the fact check again and needs a new approval.
- A comment that fails the fact check cannot be approved.
- The log only grows. The database refuses to change or delete entries.
- The export is blocked if the control total is wrong, volume and price do not add up, or a large
  variance against budget has no approved comment. The fact check runs once more at export.
- The export always uses the standard materiality limits, so changing them on screen skips nothing.

## Decisions
- Open data problems do not block the export, but both files list them.
- The Excel file contains finished values, no formulas: it is a snapshot of what was approved.
- January and November stay blocked, because their control totals are wrong. Adding the two missing
  accounts to `accounts.csv` fixes this. The November maintenance comment then fails the fact check,
  because its figures change. That is intended.

## Known limits
- There is no login. Anyone can type any name, so the log shows what was entered, not proof of who it was.
- The same person may edit and approve. A real company would often require two people.
- Someone with access to the computer could delete the whole log file (`output/reviews.db`).
- Large variances against prior year only do not need a comment.
- On the public demo (setting `CLOSECHECK_DEMO` = 1) each visitor gets a private log, which is deleted
  after the visit. Without this setting, everyone using the same installation shares one log.
