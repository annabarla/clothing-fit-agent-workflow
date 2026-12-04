# Reflection and mistakes record

Status: initial audit only. No fit-prediction agent has been evaluated.

## E001 — A published headline count did not match the attached file

- Earlier assistant statement: 105,508 distinct users, repeated from the laboratory dataset overview.
- Check: count distinct nonmissing user IDs in the actual attachment, then recount using SQL in `src/02_verify_audit.py`.
- Result: see `unique_users` in `results/01_audit_summary.json` and the SQL agreement in `results/02_verification.json`.
- Conclusion: the quoted source count must not be presented as the measured count for this attachment. The reason for the difference has not been established.
- Correction: base this project's sample description on the attached bytes and document the discrepancy. Retain published counts only with attribution and context.
- Implication: even an apparently precise dataset description needs a check against the exact file used.

## Risks identified, not observed model errors

- Leakage: the target review or rating could reveal the outcome after the rental. Hiding the `fit` column alone would be insufficient for a before-rental prediction.
- Accuracy can conceal minority-class failures. The full-file majority share is descriptive, not a test-set score.
- Exact repeated records could appear on both sides of an ordinary row split. Deduplication or grouping must precede splitting.
- Similar body profiles across different garments, or without considering the rented size, may produce irrelevant evidence.
- The `size` code is not yet mapped to retail sizes. A size recommendation cannot be validated by simply adding or subtracting one.
- Category `dress` does not cover every dress-like category in the file. A taxonomy needs an explicit mapping before any broader claim about all dresses.

## Pending student reflection

After each check, record: what I expected; what I observed; what I checked myself; what changed; what I would require from the agent next time. Do not report the student's checks as completed by the AI.
