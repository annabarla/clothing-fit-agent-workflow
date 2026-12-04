# Reproducibility guide

## Reproduction levels and evidence

| Level | Included and demonstrated | Conditions / what is not claimed |
| --- | --- | --- |
| Read original findings | Public aggregate CSV/JSON, figures, code and approved notes | Does not independently recover excluded raw evidence or every private log |
| Re-run software safeguards | Focused tests and two synthetic CLI examples in a relocated copy | Scripted fixture, no real model/semantic performance claim |
| Re-render figures/reflection | Source scripts and optional dependency; supplied outputs were rendered and visually checked | Editable installation command was not itself exercised in the recorded clean-copy check |
| New real-data inference | Explicit opt-in single-case code path | Compatible account/model/CLI, eligible authorised data and fresh release authority needed; not live-tested for new prompts/domains |
| Exact historical inference replay | Historical source and protocols are inspectable | Full replay needs excluded private archive and data; no identical future responses or exact missing-call usage promised |

The [clean-copy receipt](../provenance/clean_copy_checks.json) lists the commands actually executed. These are source-checkout checks, not a fresh provider run or unchanged-experiment replication. The new generalised workflow is versioned separately from the evaluated system. Original code/output freezes are not rewritten to make a public path appear executable.

The README's [verification table](../README.md#what-was-verified-and-what-remains-uncertain) distinguishes mechanical source checks, computational scoring, AI-assisted manual review and synthetic software demonstrations. None is claimed to validate every semantic interpretation or prove customer benefit. The final 150-case comparison was computational; only the eight diagnostic cards received the recorded manual review.

## Matching the repository and submission ZIP

The first published snapshot was checked against the local delivery at commit `c26a04ecfe493877bcc4fb2d89e5925f6ac28d4f`; its 200 files matched. The first downloaded ZIP predates this documentation revision. Upload all revised files with their existing relative paths, including the refreshed publication manifest and new revision receipt. After committing, download the repository again using GitHub's **Code → Download ZIP**, and retain that final commit identifier with the submission. Do not mix the earlier ZIP with a later repository version. Run `python3 -B tools/check_delivery.py` on the extracted final archive to check included hashes and links; this is a packaging check, not new scoring. This revision does not confirm Blackboard submission or publish files automatically. [Current checklist](remaining_work.md).

## 1. Read saved empirical evidence

Start at the README and results/README.md. Aggregate CSV/JSON, figures, original generator code and public-copy hashes are included. Full protected labels, data and raw runtime logs are intentionally excluded. Therefore the public repository supports inspection and selected arithmetic/software checks, not unrestricted replay of the exact 150-case inference experiment. The original run includes a recovery amendment and unresolved consumption, not a fully identical repeatable execution.

## 2. Standard-library software checks

Use a source checkout with Python 3.11+ (historical native code imports tomllib):

```sh
python3 -B -m unittest discover -s tests -p test_portable_fit.py -v
python3 -B tools/check_delivery.py
```

The first command tests the new reusable contracts with synthetic input and blocked external calls. The second checks public artifacts, syntax, links and source hashes without a model. Historical test modules may require omitted archive files or synthetic wire servers; they are retained for traceability and are not the public quick-start.

## 3. Complete offline demonstrations

Follow [clothing](../examples/clothing_metric/README.md) or [footwear](../examples/footwear/README.md). Prepare, run with `--backend fixture`, then score in a separate command. The score is a synthetic contract demonstration, not experimental performance. Choose new output directories each time. The fixture is rejected for non-synthetic configurations. No credentials, account probe, model call or network access are needed.

## 4. Optional figure/reflection rendering

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[figures]'
python tools/make_figures.py
python tools/render_reflection.py
```

Windows uses `.venv/Scripts/activate`. ReportLab 4.4.9 was used for the supplied SVGs/PDF. Figure generation reads saved aggregate metrics; it does not rescore the original experiment. The optional legacy HTTP dependency is separate: native Codex does not assume an HTTP endpoint or a tiktoken encoding. Editable/source-checkout installation is supported; historical resource files are not packaged into a standalone wheel.

## 5. New native inference: implemented, not run for the extension

The original bounded app-server adapter is reused, not replaced with an assumed HTTP API. The new prompts/domains have only been software-tested. Recheck installed CLI compatibility, supported model and legitimate ChatGPT authentication using the [official protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md) before obtaining fresh execution authority. No API-key fallback or copied historical consent grants a new run.

After preparing an authorised dataset, choose an explicit request reference from its permitted validation/test requests. A new one-case run would use:

```sh
python3 -m portable_fit run --prepared artifacts/NEW_PREPARATION --case-ref CASE_REF --backend codex --model EXACT_AVAILABLE_MODEL_ID --authorize-inference --data-release-reference APPROVED_POLICY_REFERENCE --out runs/NEW_ONE_CASE_RUN
```

This is an opt-in template, not an instruction to spend quota now. It does not query gold to select a case. Do not retry a stopped run automatically. Preserve native usage metadata and treat missing/in-flight consumption as unknown; budget observation cannot certify an exact hard cap. Score only after a successful output freeze:

```sh
python3 -m portable_fit score --prepared artifacts/NEW_PREPARATION --run runs/NEW_ONE_CASE_RUN --out results/NEW_ONE_CASE_SCORE
```

The wrapper rejects overwrite and preserves failed raw outputs. No model call was made while developing this delivery. A live test would require a separately authorised validation case and would not modify the original experiment.

## Historical decisions and unperformed activities

[plan.md](../plan.md), [mistakes.md](../mistakes.md) and [decision history](decision_history.md) distinguish the original draft, later addenda, execution amendments and post-test delivery work. Controlled guided-versus-autonomous execution, unchanged-question fresh-session/model replication and a causal text ablation are not established by the saved checks. Neither separate role contexts nor synthetic demonstrations should be described as those activities. The student's clarification that Codex is acceptable is recorded without inferring written professor approval or changing release safeguards. The brief’s conditional text-annotation exercise is not an outstanding mandatory step in these reproduction instructions. See the [brief scope note](brief_scope.md); no completion of that exercise or professor-approved exemption is claimed.
