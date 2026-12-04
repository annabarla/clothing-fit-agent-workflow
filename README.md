| Required submission item | Direct access | Current status |
| --- | --- | --- |
| **Code of the agents** | [Evaluated workflow](fit_b/), [final runner](fit_b_final/), [versioned prompts](prompts/), [portable extension](portable_fit/) | Source included; evaluated study and later extension distinguished |
| **README** | [This project overview](README.md) | Main reading path, results and reproduction limits |
| **Error analysis** | [Error analysis](reports/error_analysis.md), [historical issue index](mistakes.md) | Source-linked account of errors, diagnosis and corrections |
| **One-page reflection** | [PDF](reports/reflection.pdf), [Markdown](reports/reflection.md) | Completed; student-approved on 3 December 2026 |

*These four items follow the final submission instructions supplied by the student. The original brief separately sets the analysis, reflection and verification criteria. The repository was published and its first ZIP downloaded on 4 December 2026. This local documentation revision must be uploaded before downloading a replacement ZIP; Blackboard submission is not confirmed. [Current delivery status](docs/remaining_work.md).*

| Table of contents | What you will find |
| --- | --- |
| [1. Overview](#1-overview) | Question, contribution and main finding |
| [2. Main findings](#2-main-findings) | Predictive agreement, coverage and operational outcomes |
| [3. Architecture](#3-architecture) | A1/A2/A3 and the Python verifier |
| [4. Data and evaluation](#4-data-and-evaluation) | Preparation, temporal availability and hidden labels |
| [5. Results and baselines](#5-results-and-baselines) | Confusion matrix and equal-denominator comparisons |
| [6. Errors and revisions](#6-errors-and-revisions) | Diagnosis, interface changes and recovery |
| [7. Manual review](#7-manual-review) | Staged student judgements and reflection |
| [8. Generalisation](#8-generalisation) | Reusable implementation and synthetic examples |
| [9. Reproduce the work](#9-reproduce-the-work) | Offline checks, demos, figures and optional new inference |
| [10. Repository map](#10-repository-map) | Code, reports and supporting evidence |
| [11. Limits and disclosure](#11-limits-and-disclosure) | Privacy, resources and AI assistance |
| [12. References](#12-references) | Research sources and empirical provenance |

# Can a three-role workflow predict clothing fit from historical evidence?

**An evaluated clothing-fit study, an error analysis, and a separately versioned reusable workflow.**

## 1. Overview

A renter chooses a garment and size without trying it on. This project asks whether structured comparisons with previous renters, combined with their review text, can help predict whether the selected size will be reported as `small`, `fit` or `large`.

The system has two evidence branches and a final decision role. Its value must be tested against simpler alternatives, not assumed from the number of agents or the fluency of their explanations. **The final experiment did not demonstrate an advantage over the item/size-majority baseline.** The most informative findings concern coverage, evidence limitations, interface failures and the difference between a plausible explanation and a verified outcome.

For a focused reading, continue through this README, then open the [error analysis](reports/error_analysis.md) and [one-page reflection](reports/reflection.md) ([PDF](reports/reflection.pdf)). The one-page reflection was approved by the student on 3 December 2026. Its personal account and interpretation were developed with AI assistance, as disclosed in [AI assistance and authorship](docs/ai_assistance.md). The [full analysis](reports/analysis.md) and [manual-review synthesis](reports/manual_review.md) provide additional detail.

## 2. Main findings

![Final operational outcomes](figures/final_outcomes.svg)

*All scheduled cases are retained. Abstentions and the execution failure are distinct from wrong class predictions. Source: [saved metrics](results/final_experiment/metrics.json); figure generator: [make_figures.py](tools/make_figures.py).*

| Measure | Saved result | Interpretation |
| --- | ---: | --- |
| Correct predictions / all scheduled cases | 34/150 = **22.67%** | Operational correct-prediction yield |
| Accuracy among answered cases | 34/46 = **73.91%** | Conditional accuracy; excludes unanswered cases |
| Coverage | 46/150 = **30.67%** | How often A3 supplied a class |
| Abstentions | 103/150 = **68.67%** | No class prediction |
| Technical failures | 1/150 = **0.67%** | Interrupted execution, not abstention |
| Full-sample macro F1 | **0.275245** | Mean F1 across the three fit classes |

These are different denominators, not competing descriptions of the same accuracy. A system can answer selectively and still provide few correct predictions across all requests. [Metrics CSV](results/final_experiment/metrics.csv); original scoring entry point: [score_combined_final.py](tools/score_combined_final.py).

## 3. Architecture

![Architecture B](figures/architecture.svg)

| Role | Activity | Output and boundary |
| --- | --- | --- |
| **A1 — Similarity** | Retrieves eligible same-item/same-size training records; code computes profile distances and support | Comparisons, counts and limitations; target outcome hidden |
| **A2 — Text evidence** | Independently retrieves historical text and extracts fit signals | References, exact quotes, applicability and uncertainty; historical structured fit labels hidden |
| **A3 — Decision** | Receives validated branch outputs and a permitted source manifest | A class or abstention; no retrieval/file tools |
| **Python verifier** | Compares frozen predictions with protected labels after execution | Metrics and baseline comparisons; not a fourth model judge |

Architecture B follows the parallel-evidence pattern: A1 and A2 have separate contexts and neither sees the other's output. Parallel evidence branches describe logical independence; native scheduling need not be simultaneous and no speedup is claimed. Separate contexts do not make shared reviews independent observations. A3 may use one usable branch with limitations and must abstain if neither is usable. Numerical preparation, retrieval and validation are ordinary code.

This predefined path is an **LLM workflow**, rather than an autonomous coordinator. See the [design](B_codex_handoff/architecture_B.md), [base role prompts](B_codex_handoff/prompts/01_similarity_agent.md), [A2 v2 prompt](prompts/v2/A2.md) and [final configuration](config/project_B.final-150-v1.json). Architectural alternatives were considered during design; they were not benchmarked as competing systems.

The [preserved initial plan](docs/history/initial_plan.md) records the working hypothesis: relevant profile/text evidence might improve held-out classification over simpler references. Lack of improvement, minority-class failures or sparse evidence would challenge that claim. The combined result did challenge it; a controlled ablation isolating A2’s causal contribution was not established. [Current plan and decision record](plan.md) separates original questions, handoff defaults, student selections and later engineering changes without inventing personal reasons or completed activities.

## 4. Data and evaluation

The supplied Rent the Runway file contained **192,544 records**. Preparation removed **189 exact duplicate occurrences** and retained **92,752 distinct records** with category exactly `dress`. Missing profiles remained flagged; size codes were preserved without retail conversion. Posting dates proxy evidence availability and are not known rental dates.

| Partition | Retained records | Posting-date range |
| --- | ---: | --- |
| Training | 64,899 | 2011-02-14 to 2017-04-15 |
| Validation | 9,771 | 2017-04-16 to 2017-08-29 |
| Test candidates | 9,518 | 2017-08-30 to 2018-01-05 |

Whole-date windows were formed before excluding users seen in earlier windows. Scaling used training only. Runtime history was training-only, same item and exact typed size, strictly earlier than the target cutoff. The final **150 cases were sampled uniformly without replacement, seed 20261125**, without selecting for evidence availability or gold labels.

Sources: [preparation summary](results/data_preparation/preparation_summary.json), generated by [data.py](fit_b/data.py); [initial audit](results/data_preparation/initial_audit.json), generated by [01_audit_data.py](src/01_audit_data.py). Public projections and hashes are in [evidence_sources.json](provenance/evidence_sources.json). Selection rules are in the [final protocol](docs/protocols/final_150_protocol.md).

**Hidden-label isolation:** target fit, review text, review summary and rating were not supplied to runtime agents. Decisions were frozen before separate Python scoring. A1 required at least three comparable neighbours; A2 required at least two explicit directional, selected-size signals with supported applicability and valid citations. Text availability alone is not usable fit evidence.

The [validation coverage audit](results/data_preparation/validation_coverage.json), generated by [audit_validation_coverage.py](tools/audit_validation_coverage.py), found 2,842/9,771 cases with no retrievable history in either branch. This motivates reporting coverage rather than removing difficult cases from evaluation.

## 5. Results and baselines

![Confusion matrix](figures/confusion_matrix.svg)

*Rows are actual self-reported outcomes. Full-sample F1 retains missed true labels from abstentions/errors. Source: [metrics.json](results/final_experiment/metrics.json).*

Among wrong class predictions, actual `small` and `large` cases were often called `fit`. The two `large` predictions were correct, producing precision 1.0, but only two of 18 actual `large` cases were identified. That small prediction count is not evidence of broadly reliable class detection. [Per-class results](results/final_experiment/per_class.csv).

![Baseline comparisons](figures/baseline_comparison.svg)

*Each panel compares methods on exactly the same cases. Source: [method_comparison.csv](results/final_experiment/method_comparison.csv).*

Baselines were frozen from training-only rules: global majority; eligible item/size majority with a global fallback; and similarity-weighted vote with a global fallback. Item/size majority obtained **108/150** correct overall and **36/46** on A3's answered subset, compared with A3's **34/150** and **34/46**. A3 demonstrated no advantage over that baseline, even on its selected answered subset. Numerical differences are not claimed to be statistically significant.

The saved [separate computational check](results/final_experiment/separate_recomputation_agreement.csv) records agreement across methods and scopes. Both implementations were AI-assisted; computational separation is not independent human validation. Frozen predictions, original metrics and baseline decisions were not changed while preparing this repository.

### Business decision and next evidence

**These results do not justify preferring this workflow to item/size majority for customer-facing fit prediction.** A3 supplied a class in only 46/150 cases and did not improve predictive agreement even on those same 46 cases: 34 correct versus the baseline's 36. The workflow offers an inspectable evidence trail, but its added value to customers was not measured. Neither fewer returns nor a better alternative size was established. This is a decision about the evaluated workflow, not proof that the baseline is ready for deployment. Sources: [saved method comparison](results/final_experiment/method_comparison.csv), generated by [score_combined_final.py](tools/score_combined_final.py), and the [study scope](reports/analysis.md).

A future evaluation would need to demonstrate a useful balance of predictive agreement and coverage against the same baselines, together with evidence of customer benefit, before relying on the workflow in practice. That is a proposed next step, not a completed experiment or permission to revise this frozen test.

### What was verified and what remains uncertain

| Check and saved evidence | What it establishes | What it does not establish |
| --- | --- | --- |
| Schema, reference and exact-quote checks: [A2 diagnosis](results/engineering_validation/a2_diagnosis_summary.json), [v2 validator](fit_b_v2/contracts.py), [diagnosis script](tools/diagnose_pilot_a2.py) | Mechanical contract compliance and uniquely resolved quotation locations where checks pass | Correct interpretation of a quote, sufficient applicability or a reliable fit prediction |
| Post-freeze scoring and separate implementation: [agreement receipt](results/final_experiment/separate_recomputation_verification.json), [scorer](tools/score_combined_final.py), [recomputation code](fit_b/recompute.py) | Agreement of the two computational implementations on the saved A3/baseline comparisons with recorded labels | Independent human validation, error-free self-reports or customer benefit |
| Staged eight-card review: [approved notes](results/manual_review/student_reviews.csv), [synthesis and method](reports/manual_review.md) | A saved record of student support judgements, uncertainty and changes during AI-assisted review | Representative performance, independent human validation or established causes of prediction errors |
| Synthetic clothing/footwear checks: [clean-copy receipt](provenance/clean_copy_checks.json), [test code](tests/test_portable_fit.py) | Demonstrated software behaviour and safeguards on the included synthetic inputs | Predictive effectiveness on a new real dataset or live validation of the new native prompts |

The 150-case comparison was computational; the eight-card review was the separate manual diagnostic activity. Neither mechanical acceptance nor a correct recorded outcome proves that an explanation is well supported.

## 6. Errors and revisions

![Engineering revision](figures/engineering_revision.svg)

*Same six validation cases, before final-test execution. Source: [v1/v2 comparison](results/engineering_validation/v1_v2_summary.json), generated by [score_codex_diagnostic_v2.py](tools/score_codex_diagnostic_v2.py). Acceptance is mechanical, not semantic correctness.*

The initial A2 interface rejected four outputs above an observed 1,200-token threshold. Diagnosis found correct counting, including reasoning tokens, rather than a counting bug. Model-generated character offsets also failed source checks. V2 increased the observed threshold to 2,400 and moved offset resolution to deterministic code: quotes must match uniquely in the exact sanitised source; missing or ambiguous matches are rejected.

A2 acceptance improved from **2/6 to 6/6**, but all six outputs remained insufficient and the A3 result stayed **1/6 correct**. Engineering success did not imply predictive improvement. V2 reused A1, so its new-token total is not an uncached full-workflow cost comparison.

The final run suffered a usage-limit interruption. Under a documented [recovery amendment](docs/protocols/final_recovery_continuation_protocol_v1.md), case 53 remained a technical failure: its interrupted A3 call was not repeated, the case was not replaced, and its valid A1/A2 outputs were preserved. The combined experiment retained all 150 cases.

Known final consumption is **2,046,675 tokens plus unquantified consumption of the interrupted call**. Backend usage is observed after responses; the configured budget is not a guaranteed backend generation cap. [Resource receipt](results/final_experiment/resource_use_known_plus_unknown.json). The [error analysis](reports/error_analysis.md) distinguishes interface problems, evidence limitations, predictive errors and execution failure without inventing causal explanations.

**What explains the result remains partly unresolved.** The final metrics establish high abstention and no observed advantage over item/size majority. The manual review records sparse comparisons, missing profiles and limited textual applicability in the reviewed cases. Those observations do not attribute all final errors or abstentions to one cause. The six-case A2 revision tested an engineering interface change; it did not isolate the causal contribution of text or identify a better evidence threshold. No controlled final-test ablation or threshold experiment was performed. [Saved review](reports/manual_review.md); [decision history](docs/decision_history.md).

## 7. Manual review

The student reviewed eight saved cards in three stages: **A**, inspect permitted evidence and record an initial assessment; **B**, reveal A3 and judge support without the target outcome; **C**, reveal the outcome and save a separate reflection. AI assistance included explanations, suggested interpretations and English wording.

![Saved manual-review summary](figures/manual_review_summary.svg)

*Only these eight retrospective diagnostic cards: two correct class predictions, four wrong class predictions and two abstentions counted as misses. This is not a representative performance sample. Sources: [approved notes](results/manual_review/student_reviews.csv) and [saved outcomes](results/manual_review/recorded_outcomes.json).*

Support and correctness are different judgements. The student supported abstentions in card_01 and card_03, rejected `fit` in card_02, and retained reservations despite correct predictions in card_05 and card_07. Profile differences, missing body type, sparse comparisons and insufficient textual applicability recurred.

In **card_06**, the student reported changing from abstention to accepting `fit` while reviewing A3 with AI assistance, then reflected after the reveal that the rationale had been more persuasive than the evidence justified. This does not isolate A3 as the proven cause. In **card_08**, the student maintained abstention before the reveal; the later preference for historical `fit` reports was explicitly post-reveal reconsideration, not an earlier correct prediction.

Read the [manual-review synthesis](reports/manual_review.md) and [one-page reflection](reports/reflection.md) ([PDF](reports/reflection.pdf)). Structural completeness does not establish semantic quality or independence. This exercise reviews the support for saved fit decisions; it is not presented as a pre-model text-annotation dataset.

## 8. Generalisation

The evaluated experiment is preserved. A separate **portable-fit v0.2** module adds a configuration-driven path for similar selected-size fit data. It supports CSV/JSONL, renamed columns, explicit physical units, configurable numeric/categorical features, chronological new-user splits, training-only evidence, separate role packets, raw versus code-derived citations, output freezing and post-freeze comparison.

| Application | Implemented adaptation | Evidence level |
| --- | --- | --- |
| [Metric clothing](examples/clothing_metric/README.md) | Height in cm, weight in kg and renamed columns | Synthetic end-to-end software demonstration |
| [Footwear](examples/footwear/README.md) | Foot length/width in mm and categorical arch profile | Synthetic end-to-end software demonstration |
| Hotels or support tickets | New target semantics, retrieval criteria, prompts and contracts required | Conceptual extensions only |

The default fixture backend produces **scripted Python outputs, not model responses**. It demonstrates data flow and protections, not predictive performance on another real dataset. A native Codex path reuses the bounded-context adapter but has not been exercised with the new prompts/domains. No new runtime inference was authorised or run for this extension.

The reusable scope is similar **fit classification**, not arbitrary datasets or objectives. See the [data contract](docs/data_contract.md), [generalisation guide](docs/generalisation.md), [new source](portable_fit/core.py) and [offline tests](tests/test_portable_fit.py).

## 9. Reproduce the work

### A. Choose the reproduction level

| Level | What a public clone supports | Evidence / limit |
| --- | --- | --- |
| Inspect the actual study | Read saved metrics, figures, configuration and approved notes without model calls | Published aggregates are copies/projections of saved artifacts |
| Repeat offline software behaviour | Run the focused tests and both synthetic prepare/run/score examples | Verified from a relocated temporary copy; fixture outputs are scripted, not LLM responses |
| Rebuild figures | Render SVGs from the included saved aggregates with the optional dependency | Does not rescore original predictions; editable installation itself was not executed in the recorded clean-copy check |
| Run a new real-data case | Code path is present; requires permitted data, explicit case/model/release authority and compatible native backend | New domains/prompts were not live-validated; no fresh inference is implied |
| Replay the original 150-case experiment exactly | Not available from the public clone alone | Requires retained private archive/data, frozen environment and legitimate access; identical stochastic responses or exact interrupted-call consumption are not guaranteed |

The [evidence index](results/README.md) maps artifacts to generators. Protected raw data, full gold files and private runs remain excluded. This is inspection plus demonstrated offline software reproducibility, not a claim that the complete original inference can be replayed publicly. The [reproducibility guide](docs/reproducibility.md) lists prerequisites and unperformed checks.

### B. Run offline software checks

Use Python **3.11+** from the repository root:

```sh
python3 -B -m unittest discover -s tests -p test_portable_fit.py -v
python3 -B tools/check_delivery.py
```

These commands do not call runtime agents or need API keys. Twelve focused new tests cover both domains, units, hidden-field exclusion, no gold access during inference, exact/ambiguous citations, typed sizes, date eligibility, abstention, output tampering and authorisation gates. Historical check receipts are preserved separately and are not added into a misleading total.

### C. Run a synthetic end-to-end example

```sh
python3 -m portable_fit prepare --config examples/clothing_metric/config.json --input examples/clothing_metric/synthetic_reviews.jsonl --out artifacts/clothing-demo-v1
python3 -m portable_fit run --prepared artifacts/clothing-demo-v1 --backend fixture --out runs/clothing-demo-v1
python3 -m portable_fit score --prepared artifacts/clothing-demo-v1 --run runs/clothing-demo-v1 --out results/local-clothing-demo-v1
```

The score belongs only to that artificial demonstration. Repeat using fresh output names; completed folders are never overwritten. The [footwear guide](examples/footwear/README.md) supplies corresponding commands.

### D. Rebuild the visual evidence

```sh
python3 -m venv .venv
# macOS/Linux; on Windows use .venv/Scripts/activate
. .venv/bin/activate
python -m pip install -e '.[figures]'
python tools/make_figures.py
```

Source-checkout execution is supported; an independently installed wheel containing all historical resources is not claimed. ReportLab is optional for figures; legacy HTTP tokenizer dependencies are separate from native Codex. [Full instructions and native opt-in controls](docs/reproducibility.md).

## 10. Repository map

| Location | Purpose |
| --- | --- |
| `reports/` | Full analysis, errors, manual review and approved one-page reflection |
| `figures/` | Source-linked SVG visuals, including the architecture |
| `fit_b*/`, `tools/`, `src/`, `tests/` | Historical implementation, utilities, initial audit and tests |
| `portable_fit/`, `examples/` | Separately versioned reuse layer and synthetic inputs |
| `B_codex_handoff/`, `prompts/`, `schemas/`, `config/` | Historical design, contracts and configurations |
| `results/` | Public aggregates, approved notes and verification receipts |
| `plan.md`, `mistakes.md`, `docs/history/` | Current reading guides plus byte-identical historical plans and issue logs |
| `data/README.md` | Original-field dictionary, derived fields, units and runtime visibility |
| `docs/` | Decision history, data contract, reproducibility, privacy, AI disclosure and protocols |
| `provenance/` | Source hashes, public-copy transformations and packaging checks |

Historical documents describe the state when written. This README and final results supersede earlier NOT RUN statements. Private working data, complete runtime logs and the manual-card selection key are not included.

## 11. Limits and disclosure

Recorded fit is self-reported; body-type labels do not establish matching proportions. Quotation matching and valid JSON establish mechanical traceability, not interpretation correctness. Predictive errors do not establish which role caused them. This study does not demonstrate causal business impact, guaranteed fit or a verified alternative size.

The saved native experiment used `gpt-6.1-sol`, low reasoning effort and ChatGPT sign-in. Availability and compatibility can change. New inference is never started by offline demos, never silently falls back to API-key billing, and requires explicit model/data-release authority. On 4 December 2026 the student clarified that Codex is acceptable for this submission. This is recorded as the student's clarification, not a written professor approval; the backend difference from the supplied brief and the historical data-release protections remain documented. [Decision record](docs/decision_history.md).

AI assisted coding, tests, documentation, explanations, suggested interpretations and English wording. The student supplied and approved saved manual judgements. This review is not independent human validation. See [AI assistance](docs/ai_assistance.md) and [privacy/publication boundaries](docs/privacy_and_publication.md).

The reflection is student-approved, and an earlier complete snapshot has been published and downloaded as a ZIP. After this documentation update, upload the revised files, download a replacement ZIP from that same final repository version, and use the matching link/archive for Blackboard. Submission is not confirmed by an attachment screenshot alone. Licensing original code remains optional and does not license the dataset. The brief’s conditional 200-item text-labelling exercise is not listed as an outstanding mandatory task for this fit-prediction project; this scope interpretation does not claim professor approval, an exemption or completion. [Brief scope note](docs/brief_scope.md); [current checklist](docs/remaining_work.md).

## 12. References

- **Dataset:** Misra, Wan and McAuley, *Decomposing fit semantics for product size recommendation in metric spaces*; [UCSD catalogue](https://cseweb.ucsd.edu/~jmcauley/datasets.html). Source linked, not redistributed. The supplied attachment's digest and counts are recorded locally. [Data availability](data/README.md).
- **Architecture:** Anthropic, [*Building effective agents*](https://www.anthropic.com/research/building-effective-agents), 2024. The project applies workflow principles, not inherited performance claims.
- **Design exploration:** Zhang et al., [*Verbalized Sampling*](https://arxiv.org/abs/2510.01171). Architecture proposal weights were subjective elicitation aids, not measured success probabilities.
- **Backend:** OpenAI, [Codex app-server protocol](https://github.com/openai/codex/blob/main/codex-rs/app-server/README.md). Historical adapter details are documented locally; current compatibility must be rechecked before a new live run.
- **Empirical trail:** [evidence index](results/README.md), [publication manifest](provenance/publication_manifest.json), [additional source projections](provenance/evidence_sources.json) and [figure source hashes](provenance/figure_sources.json). Public copies are distinguished from unchanged local frozen artifacts.
