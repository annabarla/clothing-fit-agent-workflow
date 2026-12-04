# Frozen diagnostic pilot protocol: six additional validation cases

## Authorization and purpose

The student explicitly authorized six additional de-identified validation cases using existing ChatGPT/Codex sign-in. `docs/student_diagnostic_six_authorization.json` records this as **student authorization**, not a professor-approved exception. The original course brief is unavailable; no conditional manual-labelling requirement is waived.

This is a diagnostic sample selected for retrieval availability, not a random population-performance estimate. It does not replace or pool the earlier one-case result. The existing consumed one-case ledger is preserved; this pilot has its own six-case ledger. No final-test case or final-test inference is authorized.

## Selection, frozen before model calls

Use the existing label-free validation coverage audit, bound by hashes to `artifacts/prepared-v1`. Exclude the earlier executed opaque case reference. Sort references within each of the two predefined groups, then use Python `random.Random(20261125).sample` without replacement: four from `both`, then two from `A2_retrieval_only`. Membership means A1 >=3 selected comparable neighbours and A2 >=2 nonempty source review/heading records, or A2 availability alone. It does not imply that A2 will find usable fit signals.

Freeze all six references, group membership, seed, input packets/bundles, training-only baseline predictions, current three prompts, schemas, model/sampling settings, configuration, authorization and executed source before any role call. The original data preparation, exact item/typed-size matching, strict dates, new-user split and training-only history do not change. Validation gold, target post-rental text/rating and test requests are blocked from the model-run process, including during preparation. Training labels are permitted evidence for A1 and training-only baselines.

## Inference and privacy

Reuse the unchanged `fit_b/codex_native.py`, `fit_b/runtime.py`, `fit_b/contracts.py`, evidence and controlled-fit-vocabulary de-identification. Model: explicitly `gpt-6.1-sol`; native ChatGPT sign-in, no API-key/provider fallback; low supported reasoning effort; no unsupported temperature setting. A1 and A2 have separate ephemeral processes/contexts and one permitted bound evidence release each. A3 has a third context and no project retrieval tool. Native administrative helpers remain subject to the existing deny/invalid-output handling. No file/shell/browser/MCP/delegation capability is added.

Each case retains the original hard six-role-turn cap, at most one schema repair per role, 60,000-character payload cap, per-role deadline, wrong-case/repeated-tool rejection and source/schema checks. The six-case orchestration has an additional hard 36-attempt stage cap and an exclusive six-reference consumption ledger. Aggregate observed usage is checked after each server update against the original 1,000,000-token/1,000-observed-update targets. Native backend-internal request counts and pre-request hard token ceilings remain unsupported; no stronger guarantee is claimed. Per-request 8,000/1,200 token targets remain observed checks, not promises preventing already consumed tokens.

Record blocked inputs, branch failures, abstentions and A3 runtime errors. No difficult/failed case is replaced. No prediction is forced. A schema repair may use only the original permitted context and structural/reference errors, never correctness feedback. Model contexts are not reused across cases. Cases run sequentially; A1/A2 can run concurrently within each case.

## Output freeze and separate scoring

Only after all six scheduled results are saved, hash-freeze the full run inputs, outputs, baseline predictions and logs in `outputs_frozen.json`. The model-run command then ends. The separate Python program `tools/score_codex_diagnostic_pilot.py` first verifies that receipt and all hashes, writes a scoring phase marker, and only then opens validation gold. It invokes the existing deterministic `fit_b/score.py`, preserving all six cases in every method's denominator. No score or label is passed back to a runtime context; prediction is prohibited once outputs are frozen or scoring begins.

Global majority, eligible exact-item/size majority (minimum 3, global fallback), and A1 similarity-weighted vote (global fallback if unusable) are calculated from training only and scored on the same six-case manifest. Existing deterministic class ties remain small, fit, large. Report full-sample accuracy/macro F1, per-class values/support, confusion including abstention/error, coverage, abstentions/runtime failures and answered-case accuracy separately. A zero-answer conditional accuracy is null. Execute `fit_b.recompute` in a separate Python process over saved CSVs and compare it with the main scorer; this is a separate computational implementation, not human validation.

Mechanical JSON/reference/substring checks certify structure and exact source matching, not the semantics of direction, negation, size context, applicability or explanations. No human semantic check or fourth model judge is invented. De-identification can remove useful meaning. Do not attribute an incorrect final answer solely to A3; upstream evidence/extraction may contribute. Do not interpret these six evidence-enriched cases as population performance or business value.

## Reproducible staged commands

```sh
python3 tools/run_codex_diagnostic_pilot.py prepare --run runs/codex-diagnostic-six-v1
python3 tools/run_codex_diagnostic_pilot.py predict --run runs/codex-diagnostic-six-v1
python3 tools/score_codex_diagnostic_pilot.py --run runs/codex-diagnostic-six-v1 --out results/codex-diagnostic-six-v1
```

These commands describe the authorized stage. Existing versions and authorization claims cannot be silently overwritten or rerun. The old one-case runner remains unchanged and cannot be repurposed by deleting its ledger. No `predict` final-test command is used.
