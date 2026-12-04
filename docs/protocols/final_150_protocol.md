# Frozen final 150-case experiment — preparation version 1

## State, authority and unchanged scientific policy

The student asked to prepare this experiment, **not execute inference or score
test gold yet**. The initial metadata audit found no final inference/scoring
already started. This protocol records preparation only; no model calls or test
gold reads are part of preparation. A future operator must explicitly invoke
`run --authorize-inference` to record separate student execution consent for
the frozen 150 cases and de-identified release through existing ChatGPT sign-in.
Resuming that same authorized experiment does not require repeat consent. Scoring
is separate and requires `--authorize-scoring` after all outputs are frozen.
Neither consent establishes a professor-approved exception or waives course or
manual-labelling restrictions. No API-key billing fallback is permitted.

V2 prompts, exact model `gpt-6.1-sol`, low reasoning effort, account/CLI/catalog
identifiers, native tool restrictions, de-identification, training-only retrieval,
same-item/typed-size/date rules, k/minimum neighbours, A2 applicability threshold,
unique quote resolution, A3 partial-evidence and abstention policies, schemas and
scoring/baseline policies are unchanged. All pilot artifacts remain intact. New
code lives in `fit_b_final/`; old native/v2 code is not edited. Runtime rejects
source/config/input/pilot hash drift and CLI/catalog/native-settings changes.

## Selection and input freeze

Use only the prepared `test_requests.jsonl` (9,518 retained request projections),
sort by opaque case reference and use `random.Random(20261125).sample(...,150)`.
This is uniform without replacement; no selection/eligibility filtering by gold,
review text, evidence availability or prediction is allowed. Record sampling
method/order, all 150 references, source hashes and Python version in the delivery.
Only after selection, retrieve and freeze permitted training evidence and apply
the unchanged sanitization gate. A blocked input remains in the selected schedule,
with an error outcome and no replacement. Baselines are computed from permitted
training evidence and saved before inference. Raw held-out records, reviews,
ratings and fit labels are never read by preparation/runtime. Models have only
the isolated allowed tool (initial A1/A2), no retrieval on repairs/A3 and no shell,
project-file access, browser/MCP/delegation/memory access. Hidden-label protections
and exact model-facing packet shapes are unchanged.

`freeze.json` binds source/schema/prompt/configuration snapshots, source data,
the complete 150-case selection/inputs/baselines and prior pilot artifact hashes.
`experiment.json` is immutable PREPARED_NOT_STARTED metadata; live execution state
is separate in `runtime_status.json`. Authentication inspection is local and does
not display credentials. Preparation records model identifiers, not a guarantee
that account/service availability will persist until the operator starts.

## Monitored budget and retry reconciliation

The new final-experiment token target is **3,000,000 observed tokens**, covering
fresh A1/A2/A3, repairs and observed consumption of failed calls. It accumulates
across all starts/resumptions and is never reset. Completed historical pilot
consumption is outside this new experiment's allowance and remains disclosed
separately: v1 pilot 96,353; v2 new A2/A3 69,680, with A1 cached. The six-case
all-fresh proxy was 99,390 tokens, implying about 2,484,750 for 150 cases. This is
an uncertain workload extrapolation from evidence-enriched diagnostic cases,
not a completion guarantee or permission to change the budget later.

One case uses 3 fresh role contexts and normally 5 observed backend usage updates
(initial A1/A2 each use 2, A3 uses 1). Keep at most one mechanical schema/reference
repair per role, in a fresh context without retrieval; no transport or
correctness-driven retries. Each repair adds one context/update. Therefore:

| Pattern for 150 cases | Role-attempt contexts | Planned usage updates |
| --- | ---: | ---: |
| No repairs | 450 | 750 |
| One repair per role | 900 | 1,200 |

Set the hard application role-attempt cap to 900, per-case cap to 6, per-role cap
to 2, and monitored/reserved update cap to **1,200**. Reserve two expected updates
for initial A1/A2 and one for A3/repairs; never release a consumed reservation to
manufacture more attempts. A repair is permitted only after a durably recorded
mechanical validation failure, not after a transport/usage failure or wrong
prediction. The former 1,000 update target was insufficient for the existing
maximum repair policy; this explicit reconciliation changes no repair policy.

A1/A3 observed output threshold remains 1,200; A2 remains 2,400 including
reasoning. Input target remains 8,000, payload 60,000 characters and native
per-role deadline 120 seconds. These token/update numbers are **monitored after
notifications**, not hard backend pre-generation token caps or proof of every
internal retry/request. An in-flight response can overshoot. Persist observed
usage before applying a stop; never add reasoning twice. On monitored exhaustion,
stop further dispatch and retain all 150 cases, marking unexecuted scheduled
cases as budget errors when usage is reconciled. If stopping leaves an ambiguous
in-flight request, use the fail-closed reconciliation procedure below instead of
claiming complete usage or prematurely freezing results. Never increase budgets
automatically or drop failures.

## Durable checkpoints and recovery

A single-process execution lock prevents concurrent runs/resumes. A SQLite
FULL-synchronous ledger atomically reserves attempts and stores per-attempt token
high-water marks, observed update counts and global cumulative totals. Each
incoming sanitized native event and usage notification is journaled/fsynced as
it arrives. A dispatch marker is durable before turn/start request bytes. Raw
model responses are stored atomically and separately from deterministic A2
offset proofs/derived outputs. Successful role checkpoints bind exact packet,
bundle, manifest, prompt, schema, model/config, raw and derived digests.

On resume, replay journaled usage above ledger high-water marks exactly once;
never count duplicate notifications twice. Revalidate saved valid role outputs
and reuse them without model calls. Recover a complete durable raw response if
execution stopped before its validation/checkpoint; apply the same usage/schema
checks. Reconstruct any required mechanical repair from the original raw invalid
response and saved mechanical errors only. Completed case checkpoints are never
replaced or regenerated. No pilot A1 cache is used for the final test: all final
cases execute fresh A1 unless that exact final-experiment role already completed.

SIGINT/SIGTERM requests a graceful pause: allow already active contexts to finish
within their original deadlines, checkpoint them, then avoid dispatching pending
roles. A partially completed case resumes from its valid role outputs. A pause
can therefore take an in-flight role deadline/cleanup period to finish.

For a hard crash: if a dispatched final response and its usage were durably saved,
recover them without reinference. If an in-flight turn's consumption cannot be
reconciled, stop in **UNRECONCILED_INFLIGHT_USAGE**. Preserve all cases/checkpoints
and known usage; do not resend the ambiguous attempt, silently assign zero,
invent a token estimate or clear the halt. This exceptional condition requires
external evidence and a separately documented reconciliation; no automatic
override/reset is implemented. Faulty checkpoint/source integrity similarly
blocks further calls. Perfect exactly-once remote delivery or complete usage
after power/network loss is not guaranteed by the backend. This fail-closed
limitation is explicit, not an excuse to regenerate completed valid outputs.

## Completion and scoring isolation

Every selected case remains in the denominator, including errors/abstentions.
After all 150 outcomes exist, export the cumulative ledger summary and hash-freeze
raw/derived outputs, actual inputs, contexts/usage, failures and baseline
predictions. No further inference is allowed after output freeze or scoring start.
Only the separate `tools/score_final_experiment.py --authorize-scoring` can then
open test gold. It uses unchanged `fit_b.score.score_files` and training-only
baselines, counts abstention/errors as missed true classes, and compares a
separate-process `fit_b.recompute` implementation. No fourth model judge or gold
feedback to runtime; quote/schema checks are not semantic/explanation verification.
No final scoring is performed as part of current preparation/software checks.

## Operator commands (not executed during preparation)

Run from `<LOCAL_PROJECT_ROOT>`:

```sh
python3 tools/final_experiment.py run --run runs/final-150-v2-frozen-v1 --authorize-inference
```

That explicit command starts model inference and records student operator consent;
it must not be run merely to check readiness. Inspect without inference:

```sh
python3 tools/final_experiment.py status --run runs/final-150-v2-frozen-v1
```

After a graceful interruption, resume the identical frozen experiment:

```sh
python3 tools/final_experiment.py resume --run runs/final-150-v2-frozen-v1
```

Final scoring is a later separate decision, never part of `run` or `resume`.
Software-only checks use scripted in-process transport/backend fixtures and
synthetic labels only; they do not instantiate runtime agents or contact a model.
