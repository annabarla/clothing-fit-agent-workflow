# AI-assisted synthesis of saved student judgements

## Method

The completed review used eight saved cards from the frozen combined final experiment. In Part A the student recorded an assessment from permitted evidence before seeing A3. Part B revealed A3’s saved response but not the target outcome. Part C revealed the recorded self-reported fit and existing machine-scored outcome, followed by separate reflections. The original Part A/B entries were preserved.

AI assistance included explanations, suggested interpretations and English wording. The student supplied and approved saved judgements. This is retrospective diagnostic review, not independent human validation, prospective blind labelling or a representative accuracy estimate. No selection groups are reproduced.

## Outcomes and support judgements

The saved cards contain two correct class predictions (card_05, card_07), four wrong class predictions (card_02, card_04, card_06, card_08) and two abstentions counted as misses (card_01, card_03). These counts concern only the reviewed cards. Sources: [approved notes](../results/manual_review/student_reviews.csv), [saved outcomes](../results/manual_review/recorded_outcomes.json); original card generator: [build_student_manual_review_pack.py](../tools/build_student_manual_review_pack.py).

![Saved summary](../figures/manual_review_summary.svg)

Student support labels assess the justification of A3’s reasoning/decision, not whether its prediction matches the recorded label. The student marked card_01, card_03, card_05, card_06 and card_07 supported; card_02 unsupported; card_04 and card_08 partially supported. Saved wording is retained. An abstention can be supported while counted as a miss; card_06 was supported before the reveal despite being wrong. Neither outcome establishes explanation quality.

## Recurring observations

The student supported abstention in card_01 with a single relevant historical review and in card_03 with no usable history, maintaining those views after the reveal. In card_02, profile differences and missing body type sustained disagreement with fit. Historical majorities informed initial fit preferences in card_04/card_05 and small in card_07, but did not remove reservations.

Partial comparability recurred: heights and weights differed, body type could differ or be missing, and category matches did not establish identical proportions. A2 insufficiency meant there was not a second usable branch in several cases. The student recognised that shared A1/A2 reviews add textual context, not independent observations, in card_05, card_06 and card_08. All observations here summarise the saved notes; they are not additional student judgements.

## Preserved changes and disagreement

**Card_06:** the student first preferred abstention, then reported changing their assessment while reviewing A3 with AI assistance and considering fit reasonable. After the reveal they reflected that the rationale had been more persuasive than the evidence justified. That does not isolate A3 as the proven cause. Both pre-reveal positions remain in the record.

**Card_08:** the student maintained abstention before and after viewing A3. Only after the reveal did the historical fit reports become more persuasive. This was explicitly recorded as post-reveal reconsideration, not an earlier fit prediction.

The student kept reservations after correct outcomes in card_05/card_07. Card_02’s actual small outcome did not establish that small had been better supported beforehand. Card_04’s height explanation remained a hypothesis because large does not specify which fit aspect was unsuitable.

## Limits

The exercise supports case-specific reflection. It does not establish semantic ground truth for A2, optimal neighbour relevance for A1, causal error explanations or overall model performance. Valid JSON and matching quotations are mechanical checks. Staging and structural completeness do not make assisted judgements independent. This exercise evaluates evidence support for saved fit decisions and is not presented as a pre-model text-annotation dataset. The conditional annotation exercise is not listed as an outstanding mandatory task for this project; see the [brief scope note](../docs/brief_scope.md).
