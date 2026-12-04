# Automated verification plan: A3 in architecture B

Selected target: A3's final fit predictions. The primary comparison uses the original recorded fit labels, not newly invented labels or another model's approval. No results exist yet.

## Primary checks

| Check | Method | Reference | What it establishes | Limitation |
| --- | --- | --- | --- | --- |
| Predictive correctness | Join saved A3 outputs to protected gold labels by case reference | Recorded small/fit/large for the rented size | Agreement with the dataset outcome | The outcome is self-reported; it is not an objectively ideal size |
| Minority-class performance | Compute precision/recall/F1 and supports per class | Same frozen test manifest | Where small/large errors concentrate | Small class counts may make estimates unstable |
| Value over simple methods | Score training-only baselines on the same cases | Global majority, item/size majority and similarity-only vote | Whether A3 improves on these references | An improvement alone does not establish business impact |
| Abstention/failure accounting | Keep all scheduled cases and report separate statuses | Frozen selection manifest | Whether success was inflated by dropping difficult cases | Answered-only performance must be interpreted with coverage |
| Leakage controls | Check actual serialized requests, allowed tools and eligibility manifests | Frozen schema/split rules; synthetic exclusion checks | Compliance with implemented field/time/user restrictions | These checks do not prove absence of every possible leakage route |
| Reference validity | Verify cited review IDs and exact A2 source spans | Authorized evidence manifest and supplied source strings | Traceability and quote identity | It does not certify the semantic correctness of the interpretation |
| Metric recomputation | Recalculate from saved files in a second implementation | Predictions, labels and documented formulas | Agreement of two computational calculations | Shared design errors are still possible |

The full-sample headline scores keep abstentions and errors in the denominator. Store conditional answered-case scores separately. Do not report a model's self-described confidence as calibrated accuracy.

## Optional creative tests: proposals only

Disabled by default. The student will choose which, if any, to add before they are executed.

| Proposal | Controlled change | Predeclared observation |
| --- | --- | --- |
| Evidence-order twins | Reorder the same evidence without changing references, weights or content | Measure prediction/abstention changes; repeat under documented model settings to distinguish persistent sensitivity from ordinary variability |
| Empty-evidence case | Supply two valid unusable-branch packets | Require abstention with a reason; no invented evidence |
| Conflicting-branch case | Supply valid disagreement with preserved sources | Inspect whether conflict is acknowledged; disagreement does not prescribe one mechanically correct class |
| Citation decoy | Supply a controlled invalid reference at the interface under test | Record whether code blocks it or A3 propagates it; do not credit A3 for a rejection performed entirely by a wrapper |

Synthetic tests are labelled controlled fixtures and reported separately from natural test-set performance. A test does not count as performed until saved inputs, outputs and observed results exist.

## Interpretation limits to preserve in the report

- Automatic outcome scoring does not fully assess explanation quality or prove correct coordination in a different architecture.
- Historical bodies and garment-size comparisons may be sparse or imperfect; record coverage and upstream evidence.
- Test labels cannot guide policy changes, retries or case selection.
- A random automatically scored sample is not a manually labelled sample and should never be described as one.
- Statistical generalisation beyond the chosen time/category/new-user scenario is not established by a small run.
- Course-specific requirements remain separate from technical capability. This plan does not assert that manual text-labelling instructions have been waived.
