# Codex build handoff — architecture B and automated verification of A3

You are the coding agent for an individual AI/business analytics project. Build a reproducible three-role clothing-fit workflow and a separate deterministic verifier. Explain progress and results to the student in plain Italian; write project documents, prompts, tables and report material in English.

The student has selected architecture B and automated verification of A3's predictions. Implement this choice. Do not substitute an autonomous coordinator, add a fourth model judge, or turn the three roles into a single combined prompt.

## 1. Read these files first

Find the project root containing `AGENTS.md`, `plan.md`, `data/` and this `B_codex_handoff/` folder. Resolve tool and file paths to absolute paths at runtime.

Read:

- `AGENTS.md`, `plan.md` and `data/README.md` if present;
- `B_codex_handoff/architecture_B.md`;
- `B_codex_handoff/config/project_B.json`;
- `B_codex_handoff/prompts/01_similarity_agent.md`;
- `B_codex_handoff/prompts/02_review_evidence_agent.md`;
- `B_codex_handoff/prompts/03_fit_decision_agent.md`;
- `B_codex_handoff/verification_plan_A3.md` and the report templates.

Preserve the student's existing verification/reflection notes. Append attributed new entries rather than overwriting them. Record the architecture selection as an addendum to the draft plan. The provided configuration contains explicit proposed technical defaults; document their meaning and any justified implementation changes before final-test inference. Ask only for genuinely missing information or a change to an already approved substantive decision.

## 2. Definition of done

Create working source code, schemas, configuration loading, reproducible commands and documentation. Implement three real, separately scoped inference roles with the supplied prompts and a separate Python scorer. Do not claim completion of model inference unless real model calls produced saved outputs. Synthetic mocks are software-test fixtures, not agent results.

Use a lightweight implementation whose control flow is visible. Ordinary concurrency such as asyncio or a thread executor is sufficient for A1/A2. Do not create extra coding sub-agents unless the student separately requests them. Runtime role calls are the project application, not delegation of this coding task.

## 3. Data preparation and split

1. Read `data/raw/renttherunway_final_data.json` with Python as JSON Lines. Never print raw IDs or identifying review text to the coding conversation. Never change raw bytes.
2. Reuse existing audit outputs only after verifying that their source digest matches the input. Preserve their provenance.
3. Build derived data using configurable field mappings. Retain only the selected scope, initially category exactly `dress`; log row counts and reasons after every filter, merge, drop or quarantine. Retain all rental occasions. Do not silently broaden the category taxonomy.
4. Deduplicate exact complete records in derived data before splitting. Retain the first occurrence deterministically and log the fingerprint rule. Do not treat non-identical reviews as duplicates merely because they share an item or user.
5. Parse height in feet/inches and weight in pounds to numeric centimetres/kilograms. Accept explicit missing values, distinguish parse errors, require finite positive values and flag unusual measurements. Do not silently impute, winsorize or drop profile-missing cases. A1 may lack sufficient comparable features for them.
6. Preserve size as the original code. Use exact code equality; no undocumented US/EU conversion or numeric adjacent-size assumption.
7. Parse review dates. Quarantine undated/unparseable records from a date-dependent experiment, logging counts. Review posting time is a proxy for evidence availability, not a known rental time.
8. Use chronological windows. Choose date boundaries from sorted observed dates to approximate the configured cumulative fractions; keep each date entirely within one window. Determine boundaries without using fit labels.
9. Training is the early window. Validation contains later-window users not seen in training. Test contains final-window users not seen in the earlier windows. Document excluded records/users and final date ranges. Keep every user's assigned records consistent with this scenario. If a usable split cannot be formed, report the concrete blocker rather than switching to a random row split silently.
10. Fit distance scaling on training data only. Reference evidence for validation and test comes exclusively from training and must be strictly earlier than the target cutoff. Same-day evidence is excluded. Never include target records, duplicates, prohibited users or other test/validation records in runtime history.
11. Separate inference requests from protected gold answers. The runtime role interface receives only permitted request/history projections; it has no arbitrary shell/file tool, access to gold files or access to target post-rental text. Raw-ID mappings remain local. Use opaque references in model packets and shareable outputs.
12. Save split/data/configuration manifests and hashes. Do not change test membership or tune a policy after examining final-test results.

## 4. Implement the evidence tools

### A1 tool: `get_similarity_bundle(case_ref)`

Apply the configuration in ordinary code: same garment, same size code, eligible training records and dates; require observed valid height and weight for the target and each numerical comparison. Use training IQR scaling for height/weight, optional nominal body-type mismatch and a weighted mean over observed usable features. Missing optional features do not become zero differences. A zero/undefined training scale makes that feature unavailable; record the consequence instead of dividing by zero.

Rank by distance and stable opaque review reference, select top k, and calculate weights `1/(1+distance)`, historical class counts and normalized class support. Return counts, distances, compared-feature/missingness information, references, policy ID and branch usability. If the configured comparison cannot be computed, return an explicit unusable bundle. Do not broaden item or size scope silently.

A1 makes one bounded tool call and copies the computed factual values. Validate its output against the tool result. Reject invented/altered counts, neighbour lists or numeric support; do not silently "correct" the saved model answer without logging the mismatch.

### A2 tool: `get_text_bundle(case_ref)`

Select independently of A1: same garment and size, eligible training dates/users, nonempty available text, ordered by most recent date and stable review reference. Do not rank on fit labels, ratings, keywords or the target outcome. Return at most the configured number of records and characters, explicit truncation flags, permitted profiles/size context and exact source strings. Exclude structured fit labels and ratings.

Implement the course-compatible text-release policy before inference. Redact identifying tokens locally and keep source versions for span checking; do not describe regex redaction as proof of anonymity. Hosted text release is disabled in the supplied configuration. Without a permitted local inference route or an explicitly configured compatible hosted-data policy, do not send raw reviews externally. Report the missing configuration and keep the runnable pipeline ready; never manufacture a text branch to bypass the issue.

Validate A2's output schema, review references and exact quote offsets against the sanitized/truncated strings actually supplied. Compute explicit-signal counts and branch usability in code. These checks certify structure and source matching, not semantic correctness of every interpretation.

## 5. Implement the three-role runner

- Read the three runtime prompt files without collapsing their scopes.
- A1 and A2 operate in separate contexts and can run concurrently. Neither receives the other's output. If the backend cannot run concurrently, execute separately and log the scheduling limitation; preserve the independence of contexts.
- Each role has only its explicitly permitted tool. A3 has no tools and receives validated outputs plus a source manifest, not the whole database.
- Pass branch failure/unavailability explicitly to A3. A3 may use one usable branch with limitations, and must abstain if neither is usable.
- Validate role outputs with JSON schemas built from the supplied contracts. A schema-repair retry gets only the original permitted context, the invalid output and structural/reference errors; never gold-label feedback.
- Keep original invalid outputs in restricted, sanitized logs. After the retry limit, record a runtime error rather than fabricating a replacement model answer. Deterministic bundle validation/formatting is ordinary code; do not count it as a model call.
- Enforce total model-call, token and per-role retry budgets. Record backend/model identifiers, supported sampling settings, prompt versions/hashes, input/output packet hashes, timestamps, tool results, failures and available usage counters. Do not claim deterministic model output solely because the temperature is zero.
- Cache by role, model/settings, prompt/configuration and exact allowed input digest. Cache entries must not leak labels or results across incompatible experiments.
- Save each A3 decision before scoring. Do not feed final-test gold labels or correctness feedback back into any role or repair loop.

## 6. Runtime setup and staged execution

Discover available legitimate inference backends. Do not assume that access to a coding assistant supplies API credentials, free inference, a particular model or unlimited calls. Do not use the coding conversation to simulate hundreds of runtime role outputs.

If backend, model ID or applicable data-release configuration is missing, finish the offline implementation and software checks, list the exact remaining setup requirement in Italian and mark real inference as NOT RUN. Keep secrets in environment variables or a local ignored file, never source code, prompts, screenshots or logs.

When runtime/data configuration is valid and autorun is enabled:

1. Freeze and save the current model/prompt/configuration versions before the first role call.
2. Run the configured small pilot on validation data. Use it to check parsing, tool calls, schema adherence and budget use. Do not call this final-test performance. Make any justified changes on training/validation only and record them.
3. Freeze the final experiment. Select up to the configured number of test rows uniformly without replacement using the fixed seed, without looking at labels. Save the selection manifest; it must include all scheduled cases even if some later fail.
4. Run the three roles and record every selected case, including abstentions, schema failures and budget/connection errors. Never replace difficult or failed cases to obtain a preferred sample size or score.
5. Run the separate verifier after predictions are saved. Do not change prompts or rerun selected test cases to improve reported correctness. A new experimental version requires a documented new protocol rather than overwriting the original run.

This handoff authorizes routine implementation and the configured primary run when prerequisites are present. Do not add repetitive permission prompts for these steps. Optional creative verification experiments remain disabled until the student chooses them. Do not attempt a full-dataset inference run beyond the configured budget.

## 7. Automated verification of A3

Use protected recorded fit labels as the scoring reference. Join predictions and gold by opaque case ID with explicit uniqueness/coverage assertions. Do not rely on row order or an inner join that drops failures.

Report:

- full-sample accuracy: correct valid class predictions divided by all scheduled cases;
- full-sample macro F1 over the three real fit labels, with abstentions/errors contributing missed true labels rather than disappearing;
- per-class precision, recall, F1 and support;
- a confusion table with actual small/fit/large rows and predicted small/fit/large/abstained/error columns;
- coverage, abstention rate, runtime-failure rate and answered-case accuracy separately. If no cases are answered, answered-case accuracy is null, not zero or 100%.

Calculate simple baselines from training data only: global training majority; eligible same-item/same-size majority with the documented global fallback; and A1-tool similarity-weighted vote with the documented global fallback if the branch is unusable. Use the configured deterministic class tie-breaker. Score all methods on the same complete scheduled manifest; do not give A3 a favorable answered-only comparison against full-coverage baselines.

Implement a second metric recomputation program reading saved prediction/gold CSVs without importing the main scorer's metric function. Compare results and log any mismatch. Both programs may have been AI-written; describe this as a separate computational implementation, not independent human validation.

Generate a case-level error log and aggregate error categories such as false small, missed small, false large, missed large, abstention, runtime error and invalid references. Do not attribute an incorrect A3 prediction exclusively to A3's reasoning when upstream evidence may be responsible. Preserve A1/A2/manifest references for diagnosis.

## 8. Meaningful software checks before real inference

Use clearly labelled synthetic fixtures to check unit parsing, missingness, exact duplicate handling, date/user/item/size eligibility, separation of the branches, forbidden target-field exclusion, source-span matching, invalid-output handling and budget stops. These checks are software validation, not observed model-performance results.

Include an arithmetic fixture: gold `[small, fit, large, small]`; predictions `[small, fit, fit, null]` with the final case abstained. Expected full accuracy is 2/4; coverage is 3/4; answered-case accuracy is 2/3; the three class F1 values are 2/3, 2/3 and 0, giving macro F1 4/9. Also check zero-answer and runtime-failure cases. Keep fixture outputs separate from real experiment tables.

Test that baselines use training labels and remain unchanged when only test labels change. Test that gold/reference projection changes do not alter the runtime packets. Do not treat passing tests as proof that every design choice or text interpretation is valid.

## 9. Deliverables and communication

Use numbered source scripts after the existing audit scripts, or a documented package/CLI. Provide exact commands for prepare, software-check, pilot, predict and score. Make stages restartable without overwriting previous experiment versions.

Export analysis-ready CSVs and an Excel workbook if the available environment supports it. The workbook should contain evaluation cases/results, metrics, baselines, confusion table, data dictionary and check log, not identifying raw reviews. If a dependency is unavailable, provide CSVs and state that Excel export remains incomplete.

Produce English tables/figures, a generated factual results summary and a verification record containing check, method, reference, expected condition, observed result, artifact and limitation. Every empirical statement must cite its generating file/script. Update `mistakes.md` with actual observed issues, separating them from anticipated risks.

Use the templates for an analysis outline and a separate reflection worksheet. Do not invent the student's decisions, reactions, hand-checks or learning. Explain the real outputs in Italian, one stage at a time. Clearly distinguish implemented, software-tested, model-run, scored, blocked and not-run states. Do not promise a grade or claim that this pipeline resolves any course-specific manual-labelling requirement.

At completion or a genuine blocker, summarize what was built, what actually ran, where the evidence is, what the results establish and what remains uncertain.
