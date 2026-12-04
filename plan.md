# Project plan and decision record — delivery reading guide

**Status:** retrospective documentary integration, prepared after the experiment. This page is not a new preregistration or proof that later outcomes were known in advance. Original plans are preserved byte-for-byte; their incomplete states and pending activities are not rewritten.

## Original question, hypothesis and challenge

The [initial draft](docs/history/initial_plan.md) asks whether historical same-garment/rented-size evidence from similar renters improves held-out fit classification over simpler references. It identifies lack of macro-F1 improvement, minority-class failures or sparse evidence as reasons to narrow claims. These are the recorded working hypothesis and challenge conditions, not a newly invented student rationale.

The executed combined workflow did not demonstrate an advantage over item/size majority. That result challenges the proposed usefulness under this protocol; it does not isolate a causal contribution of the text branch because a controlled same-test A3-with/without-text ablation was not established. [Saved method comparison](results/final_experiment/method_comparison.csv).

## From draft to execution

| Stage | Recorded decision and evidence | What is not implied |
| --- | --- | --- |
| Initial planning | [Initial draft](docs/history/initial_plan.md) considers scope, leakage, duplicate handling, temporal/new-user splits and baselines | Choices-to-settle are not completed work |
| Architecture selection | [Implementation addenda](docs/history/implementation_plan_addenda.md) record student selection of B and A3 verification from the handoff | No invented personal reason for preferring B, or measured comparison of alternative architectures |
| Technical defaults | [Implementation decisions](docs/protocols/implementation_decisions.md) document how proposed defaults were implemented | AI/handoff technical defaults are not all attributed to independent student choices |
| Native route and validation | Historical consent/protocols distinguish synthetic checks, bounded real validation and data-release limits | Student consent does not establish professor approval or fresh authority for another run |
| A2 v2 | [v2 protocol](docs/protocols/diagnostic_six_v2_protocol.md) records output budgeting and quote-resolution revision | Engineering acceptance is not improved predictive performance |
| Final execution | [Final protocol](docs/protocols/final_150_protocol.md) and [recovery amendment](docs/protocols/final_recovery_continuation_protocol_v1.md) preserve selection and failure accounting | No replacement of case 53 or unknown-consumption-as-zero assumption |
| Post-test delivery | [Manual synthesis](reports/manual_review.md) and [generalisation](docs/generalisation.md) are retrospective/separately versioned | Neither changes the frozen experiment or constitutes new model performance evidence |

## Read with the historical state intact

The [implementation addenda](docs/history/implementation_plan_addenda.md) stop at an earlier pilot state; their NOT RUN/NOT AUTHORIZED statements describe that time. The completed final result is documented in [analysis](reports/analysis.md) and saved aggregate evidence. These newer records do not edit the historical plan.

See [decision history](docs/decision_history.md) for actors, evidence boundaries and unperformed/unestablished activities. [mistakes.md](mistakes.md) links the original issue logs and current error analysis.
