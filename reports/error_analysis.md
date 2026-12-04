# Error analysis: where problems occurred and how they were examined

This document distinguishes observed failures from evidence limitations and unresolved causal explanations. Numeric findings refer to saved artifacts, not new inference or changed scoring. Student explanation reviews were AI-assisted.

## 1. A precise-looking data claim did not match the attachment

An earlier assistant description used 105,508 users from source metadata. Counting the actual attachment produced 105,571 distinct users. Python and the initial SQL verification were used to examine the attachment rather than accept that description. The measured attachment count is retained; the cause of the source discrepancy remains unresolved. [Initial audit](../results/data_preparation/initial_audit.json); generators [01_audit_data.py](../src/01_audit_data.py) and [02_verify_audit.py](../src/02_verify_audit.py). This incident concerns source description, not a model fit prediction.

## 2. A2’s observed output limit was too restrictive for its interface

Four v1 A2 outputs exceeded the configured 1,200-token rejection threshold. Their observed output totals were 1,642, 1,694, 1,303 and 1,230, including reasoning subsets of 703, 834, 511 and 406. The diagnosis compared saved usage components and found correct counting, not a double-counting bug. The visible JSON alone was not the complete output counter. [Public diagnosis projection](../results/engineering_validation/a2_diagnosis_summary.json), generated from the saved diagnosis by [sync_public_evidence.py](../tools/sync_public_evidence.py); original diagnosis script: [diagnose_pilot_a2.py](../tools/diagnose_pilot_a2.py).

V2 raised the rejection threshold to 2,400. It remains an observed post-response acceptance condition; it does not prevent the backend from generating more tokens or hide unknown consumption. This was an engineering revision on validation data, not a correction chosen using final correctness.

## 3. Exact quotation text did not guarantee correct character locations

All four rejected outputs passed schema and reference checks, but only one passed all interval checks. Saved matching intervals were 5/6, 0/6, 2/2 and 1/4. The quotations existed, but model-provided locations could be wrong. The deterministic check compared each interval to the exact sanitised text actually supplied; it did not infer semantic correctness. [Diagnosis projection](../results/engineering_validation/a2_diagnosis_summary.json).

V2 preserves raw model citations and makes code derive offsets only when the exact quotation occurs uniquely in the specified source field. Missing or ambiguous matches fail. The [v2 validator](../fit_b_v2/contracts.py) records this responsibility change. Original v1 outputs and scores were not silently repaired.

## 4. Accepted output still lacked sufficient applicable evidence

On the same six validation cases, A2 acceptance increased from 2/6 to 6/6, but usable A2 branches remained zero and A3’s one correct prediction remained unchanged. A valid JSON object and matching quote are interface checks, not a useful fit signal. Review text may concern another size, a different body or a mixed/unclear fit direction. Masking and insufficient applicability coexist; these observations do not prove that masking caused insufficiency. [v1/v2 summary](../results/engineering_validation/v1_v2_summary.json).

## 5. Execution interruption was not a model abstention

Case 53’s A3 call was interrupted by a usage-limit condition. A later quota display did not reconstruct its consumption. The original run and block were preserved; the student authorised a recovery-only continuation that retained the case as a technical failure without replacement or repetition of that A3 attempt. Its valid A1/A2 and completed cases were reused. [Recovery protocol](../docs/protocols/final_recovery_continuation_protocol_v1.md).

The final resource record retains 2,046,675 known tokens plus unquantified interrupted-call consumption. A missing ledger increment is not evidence of zero use. No exact total is certified. [Resource receipt](../results/final_experiment/resource_use_known_plus_unknown.json).

## 6. Predictive errors and coverage must be analysed separately

The full experiment contains 12 wrong class predictions, 103 abstentions and one technical failure alongside 34 correct predictions. Calling every non-correct case a wrong recommendation would misdescribe behaviour. Conversely, quoting only 73.91% accuracy among answers hides the 30.67% coverage. [Metrics](../results/final_experiment/metrics.json).

Item/size majority performed better on all 150 cases and on the same 46 answered cases. The observed workflow therefore did not establish superiority over the simpler method. Incorrect class predictions do not identify their underlying causes or establish that A3 alone was responsible. [Method comparison](../results/final_experiment/method_comparison.csv).

## 7. Manual explanation review exposed uncertainty, not proven causes

The student reviewed eight original cards in A/B/C stages. The saved support labels do not duplicate machine correctness: card_06 was judged supported before the reveal but was a wrong prediction. The student reported a change during AI-assisted review and later questioned how persuasive the rationale had been; A3 is not isolated as the proven cause. Card_08’s later preference for historical fit reports occurred after the reveal and does not replace the original abstention assessment. [Approved notes](../results/manual_review/student_reviews.csv); [saved outcomes](../results/manual_review/recorded_outcomes.json).

The proposed height explanation in card_04 remains a hypothesis. A recorded large outcome does not identify which fit aspect was unsuitable. Full A1 relevance and A2 semantic ground truth were not independently established. The review does not generalise to the entire experiment or constitute independent human validation. See [manual-review synthesis](manual_review.md).

## Implications

Three observations must remain separate: the final workflow frequently abstained; it showed no observed advantage over item/size majority; and the student identified evidence limitations in eight diagnostic cases. Together they motivate caution, but they do not establish that one role, masking or one evidence threshold caused the final performance. The validation interface revision and the retrospective review do not substitute for a controlled ablation. Sources and scope: [final comparison](../results/final_experiment/method_comparison.csv), [v1/v2 comparison](../results/engineering_validation/v1_v2_summary.json), and [manual review](manual_review.md).

The evidence argues for explicit interface checks, separate semantic review, matched-denominator baseline comparisons and preserved uncertainty. Fluent explanations should not substitute for those checks. The new synthetic demonstrations test safeguards and reuse, not retrospective improvements to frozen predictions. The [verification table](../README.md#what-was-verified-and-what-remains-uncertain) distinguishes what each check establishes from unresolved semantic, causal and business questions. The student's later clarification that Codex is acceptable is recorded in the [decision history](../docs/decision_history.md), without inventing written professor approval or changing data protections. The conditional text-annotation exercise is not treated as an outstanding mandatory project task; this is a documented scope interpretation, not an invented instructor exemption. See the [brief scope note](../docs/brief_scope.md).
