# Architecture B: A2 v2 same-six-case diagnostic rerun

## Authority and scope

Student explicitly authorized one diagnostic rerun of the same six validation
cases after software checks. Record: `student_diagnostic_six_rerun_v2_authorization.json`.
This is student consent, not a professor-approved exception or waiver of original
course instructions/manual-labelling requirements. Existing ChatGPT sign-in only;
no API-key billing fallback. Exactly the v1 schedule/order/strata/baselines; no new
sampling, replacements or correctness-driven retries. No final test is authorized.

All original v1 sources, schemas, prompts, configuration, runs, scores and
authorization ledgers remain intact. New implementation: `fit_b_v2/`, new schema
`schemas/v2/A2.json`, prompt `prompts/v2/A2.md`, configuration
`config/project_B.codex-diagnostic-six-v2.json`. Changes are based on native usage
and offset-error engineering evidence in the label-blind v1 diagnosis, not gold
correctness. The A1/A3 prompts, model, native harness, tool surface, thresholds,
decision/abstention/aggregation policies and training evidence rules are unchanged.

## V2 A2 contract and deterministic resolution

The model returns every supplied review reference and, for each citation, exactly
`field` and `quote`; model-generated start/end offsets are prohibited by schema.
Code searches only that record's exact, frozen, already-sanitized/truncated source
field, with literal Python string matching. Zero matches rejects as missing; more
than one, including overlapping occurrences, rejects as ambiguous. No whitespace,
case, Unicode or punctuation normalization, source expansion or guessing occurs.
For a unique match, code calculates Python character start inclusive/end exclusive
and verifies the exact slice. Model output remains unmodified; derived spans and
source/quote hashes are separate, explicitly marked as code-derived. The unchanged
A2 reference/coverage/status rules validate the derived representation, then A3
receives the same evidence shape used in v1. Source matching is mechanical, not
evidence of semantic correctness.

## Usage and privacy controls

A2's observed per-native-request output rejection threshold is 2,400, including
reported reasoning; A1/A3 remain 1,200. This is **not** a backend-enforced generation
limit. Usage is checked after notifications and consumption can already have
occurred. Do not add reasoning twice, estimate with tiktoken or claim exact visible
token counts. Keep input target 8,000, stage target 1,000,000 observed tokens/1,000
observed updates, maximum 36 new role attempts, per-case maximum six, one structural
repair per role, bounded single evidence-tool release and existing payload/deadline
controls. Repairs receive only raw invalid output, mechanical errors and the same
sanitized bundle, in a fresh context without retrieval. No correctness feedback.

Exact sanitized permitted requests and A1/A2 evidence are copied byte-for-byte from
v1; the de-identification/target-field gate is rechecked. No raw dataset, target
review/heading, target rating/fit, historical A2 label/rating or held-out records are
read by runtime. Fresh A2/A3 contexts cannot read the project or gold; inherited
native shell/browser/MCP/skills/memory/delegation restrictions remain unchanged.

## A1 exact reuse

Reuse only if original output provenance and validation pass and the effective
packet, evidence bundle, prompt, schema, runtime/model, reasoning effort, CLI,
catalog and native settings match exactly. Original harness source hashes must
match. Each reuse has a receipt linking original output/context and fingerprints;
it contributes zero new A1 calls/tokens. Original usage is reported separately.
If preparation cannot establish these conditions it fails before inference; do
not silently reuse an incompatible output. No A2/A3 or cross-case cache is reused.

## Execution and verification order

First pass meaningful offline tests and an actual CLI wire test against a local
scripted synthetic provider (zero external model calls). Freeze the tested source
hashes, all six inputs, exact A1 reuse receipts, prompts/schema/config and original
artifact hashes. Claim a new exclusive one-rerun authorization ledger before the
first model call. Run the six scheduled cases, saving all outcomes including
abstentions/failures and usage. Never replace a failed case. Preserve raw native
events even for usage-rejected outputs. Freeze all new artifacts before scoring.

Only the separate `tools/score_codex_diagnostic_v2.py` process may then open
validation gold, on all six cases. Recompute with the separate unchanged Python
metric implementation; do not return results to runtime agents. Report v1/v2 A2
acceptance, rejection/repair reasons, A3 outcomes/correctness/abstentions, identical
training-only baselines, incremental usage and reused A1 provenance. The sample
remains an evidence-enriched diagnostic sample, not a population estimate. No
semantic/human explanation audit or final 150-case test is implied.
