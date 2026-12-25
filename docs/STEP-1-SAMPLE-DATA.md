# CloseCheck: sample data (step 1)

## How the data is built
1. `generate_sample_data.py` builds a clean ledger for 2025 and 2026. Every document balances.
2. It plants 15 errors in 2026 only, and logs each one in the answer key as it is planted.
3. It assigns document numbers last, in date order, so the numbers do not give the errors away.

`answer_key.csv` has 15 rows marked `error` and 6 marked `lookalike`. Lookalikes are correct
bookings that a careless check would flag. They are there to count false alarms.

## Conventions
- SHKZG: S = debit, H = credit. DMBTR is always positive.
- Budget amounts are positive for both revenue and cost.
- COST_EFFECT in the answer key: how much that month's reported cost is too high (+) or too low (-).
- Document numbers: 10... manual, 18... customer invoice, 19... vendor invoice, 30... automatic.
- `accounts.csv` also has the type `balance_sheet`, for the other side of each posting.

## Events built into 2026 (causes of variances, not errors)
- April: little sun. June and July: low prices.
- July: inverter failure at Mitte, so less volume and a EUR 78,400 repair.
- From March: one more employee. From September: higher grid tariff.
- September: legal fees for a lease dispute. October: ERP migration.
- November: high grid service revenue with no visible reason.

## Simplifications
- No VAT, no payments and no opening balances.
- The export has no document type field, so the number range shows what is a manual posting.
- A real SAP system normally refuses a document that does not balance. The two unbalanced ones
  stand for a damaged or hand-edited export file.
