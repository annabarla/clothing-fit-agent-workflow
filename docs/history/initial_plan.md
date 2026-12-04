# Project plan — draft for discussion

## Business question

Can historical reviews from renters with similar body measurements help a customer assess whether a particular garment in a selected size is likely to feel small, fit, or feel large?

## AI evaluation question

Does an agent workflow combining relevant review retrieval and text evidence improve held-out fit classification compared with simple reference methods?

The target is the original self-reported `fit` label for the size actually rented. It does not identify an objectively ideal size. A size-up/down suggestion is an interpretation to assess separately, not a verified counterfactual outcome.

## Current status

The attached file has been audited without filtering or prediction. See `results/01_data_report.md` and `results/02_verification.json`. No train/validation/test split exists. No model labels, predictions or scores exist. The 15-field data dictionary is in `data/README.md`.

## Working hypothesis and what would challenge it

Using similar renters for the same garment, with rented size accounted for, may improve classification over an overall or garment-level majority label. If the text stage adds no held-out macro F1 improvement, if failures concentrate in `small`/`large`, or if retrieval often finds insufficient evidence, we must narrow the claim of usefulness.

## Choices to settle before prediction

- Scope: start with category exactly `dress`, or explicitly map additional dress-like categories. A wedding customer does not require discarding all useful non-wedding reviews.
- Data quality: decide duplicate handling, parse measurement units, check plausible values, preserve flags for missing data, and document sample attrition.
- Sizes: verify the encoding. Until then, preserve its raw code and do not call it a US or EU retail size.
- Evaluation design: freeze training, validation and test membership before modelling. Consider new-user evaluation with no shared users and a date-based evaluation with evidence posted strictly before the target review. Specify which scenario is primary and report retrieval coverage.
- Train-only reference methods: overall majority class, garment/size majority when evidence exists with a documented fallback, and a numerical similarity method. Use validation data for choices and keep test labels inaccessible to the agent runner.
- Roles: evidence retrieval, fit-signal extraction from eligible historical reviews, and final classification. Distinguish deterministic code from model calls; actual orchestration is not implemented yet.
- Model access: the student selected Codex for coding. Confirm any course-specific substitution. Choose and record the inference model before running it and implement local de-identification before any eligible text leaves Python. An audit script makes no inference model calls.
- Fixed seeds, budgets and a small pilot before any large inference run.

## Evaluation and verification

Report macro F1, per-class precision/recall, accuracy, confusion matrix and coverage, computed in code. Select the majority baseline from training only. Report how well abstention performs using both coverage and performance on the answered cases; do not treat missing predictions as correct.

Keep the label dictionary small/fit/large distinct from any later direction-of-size advice. Audit evidence relevance and explanation support separately from label accuracy. Any benefit from changing size would need additional outcome data.

Compare versions with and without text and similar-body retrieval on the same test cases. If the brief's text-measurement exercise applies, prepare the required blind hand-labelled sample before showing AI labels. Repeat the main analysis in a fresh session and compare a guided workflow with an autonomous run as requested by the brief.

## Deliverables

1. English analysis: question, data, methods, results, interpretation and limits.
2. Verification and reflection record: checks and reference evidence, actual mistakes, corrections and implications.

Support files: raw data kept intact, derived datasets, numbered Python scripts, tables/figures, data dictionary and a taxonomy based on the actual categories. An Excel version of the agreed analysis data is planned; it has not been generated yet.

## Decisions made in this first step

Use only Python standard-library code for the initial audit; return aggregate statistics; retain every row; treat null, blank strings and absent keys as missing; audit exact duplicates using a canonical record fingerprint; make a second count using SQL. These choices do not select a prediction model or evaluation split.
