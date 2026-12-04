# Project plan

The earlier draft plan was not present in this workspace. This document records an addendum without reconstructing that missing draft.

## Addendum — 25 November 2026

Selection recorded from the supplied handoff: architecture B, with separately scoped A1 similarity and A2 review-evidence roles running in parallel, followed by tool-free A3 synthesis. Verification target: A3 predictions compared automatically with protected recorded fit labels by Python code. There is no fourth model judge or autonomous coordinator.

The handoff's proposed configuration is adopted. `docs/implementation_decisions.md` records its interpretation and implementation constraints before any final-test inference. Optional creative experiments stay disabled. No student rationale or personal reaction is inferred.

Stages: preserve/import input; prepare chronological new-user splits; implement bounded evidence tools; implement separate role contexts and contracts; validate software using synthetic fixtures; configure legitimate inference and data policy; validation pilot; freeze final test selection; save decisions; score A3 and training-only baselines; recompute metrics separately; review explanation support and write analysis/reflection.

Current empirical and execution states are generated in `results/preparation-v2/results_summary.md`. Real inference is NOT RUN until runtime prerequisites are satisfied.

## Student authorization addendum — native one-case validation

The student explicitly authorized existing Codex/ChatGPT sign-in for one de-identified validation case, with no professor-approved exception established. The separate configuration is `config/project_B.codex-one-validation.json`; the protocol records all deviations and unsupported limits in `docs/codex_one_validation_protocol.md`. The adapter was completed and validated with software/native-wire fixtures and actual synthetic model calls. The single real case completed with all three actual outputs valid; A3 abstained because no eligible evidence was available. No case was substituted or repeated. The authorization is consumed and no final test is authorized. Evidence: `runs/codex-validation-one-v1/results_summary.md`.


## Completed authorized six-case diagnostic pilot — 25 November 2026

The student subsequently authorized six additional de-identified validation cases through existing ChatGPT/Codex sign-in. The recorded protocol (`docs/diagnostic_six_protocol.md`) preserves architecture B, separate contexts and hidden-label isolation. Selection/freeze, six-case execution, complete-output freeze, and separate gold verification are complete, in that order. Four cases met both retrieval conditions; two met only A2 text availability. Fixed seed 20261125, no replacement, no gold-based selection. The earlier case remains unchanged.

A3 produced four `fit` predictions and two abstentions, with 1/6 correct overall. Four A2 outputs were rejected for observed output-token overruns; the remaining two A2 results were insufficient. Full diagnostic results, baselines and usage are saved in `results/codex-diagnostic-six-v1/diagnostic_report.md`. Mechanical traceability checks passed; semantic review is not complete and no population-performance claim is supported. The authorization is consumed; it does not establish a professor-approved exception. The final 150-case test remains NOT RUN and NOT AUTHORIZED.
