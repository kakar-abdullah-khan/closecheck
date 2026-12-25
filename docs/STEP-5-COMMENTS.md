# CloseCheck: AI comments and fact check (step 5)

## Decision (25 December 2026)
Option A: saved example comments, no API, no cost. Live AI is not built. It could be added later
using the same data packages, instructions and fact check.

## Result
- 16 comments in English and German, one for each large monthly variance against budget.
- 91 automatic tests pass (all steps together) on Python 3.9.
- Fact check test: 202 amounts, percentages and document numbers were falsified one at a time.
  All 202 were caught.

**Say this openly:** Claude drafted the comments in a chat, from the data packages. The app shows
saved text and does not generate anything live. Claude also wrote the fact check, so the comments
were written with its rules in mind.

## Files
| File | Job |
|---|---|
| `commentary.py` | Builds the data package, holds the rules for the AI, runs the fact check |
| `comments.json` | The 16 saved comments |
| `app.py` | Changed: new Comments tab with a "Try to fool the fact check" box |
| `drilldown.py` | Changed: a late invoice now also shows its data problem in the month it was booked |
| `tests/test_commentary.py` | Tests |

## What the fact check does
- Every amount must be in the source the statement names, exact or rounded to whole euros.
- Every document number must be in the package and named as a source.
- A cause needs a document. Without a cause, the text must say "cause not visible in the data"
  and ask a question.
- A data problem in the line must be mentioned.
- English and German must contain the same numbers.
- If the data changes, the comment is marked as outdated.

## Known limits
- It checks numbers, not meaning. "Below budget" instead of "above budget" is not caught.
  That is why a person has to approve each comment (step 6).
- One month can be swapped for another if both are in the data for that line. The full check
  notices this only if the two languages differ.
- Numbers written as words are not checked.
- The package covers one report line. The comment on July revenue therefore asks about an outage at
  Mitte, although the inverter invoice is visible under Maintenance.
- No saved comments for prior year, for year to date, or for changed limits.
