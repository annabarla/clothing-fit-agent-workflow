# Selected architecture B: parallel evidence branches

Selected by the student on 25 November 2026. Verification target: A3's final fit predictions, using automated comparison with held-out recorded fit labels.

This is a design and implementation handoff. No runtime agents or prediction experiments have been executed to produce this document.

## Business and evaluation questions

Business question: How can a renter use previous customers' body profiles and reviews to assess whether a garment in a selected size is likely to feel small, fit, or large?

Evaluation question: How well does A3 combine structured similarity evidence and historical text evidence to predict recorded fit on held-out rentals, compared with simple reference methods?

The target is a self-reported outcome for the size actually rented. Predicting it does not establish an ideal alternative size or guarantee future fit.

## Architecture diagram

```mermaid
flowchart TD
    R["Prospective renter, garment and selected size"] --> A1["A1 Similarity Agent"]
    R --> A2["A2 Review Evidence Agent"]
    H["Eligible historical evidence"] --> A1
    H --> A2
    A1 -->|"Neighbour and structured fit evidence"| A3["A3 Fit Decision Agent"]
    A2 -->|"Source-linked text evidence"| A3
    A3 --> P["Saved prediction or abstention"]
    P --> V["Python verifier: ordinary code"]
    G["Hidden recorded fit labels"] --> V
    V --> O["Scores, confusion matrix and error log"]
```

A3 also receives the target request. Hidden answers have no path into any runtime role. The verifier is not a fourth model agent.

The architecture follows a fixed parallelization/sectioning workflow inspired by Anthropic's article. A1 and A2 do not see each other's results; A3 receives both only after their outputs are validated. They may use the same approved model in separate contexts. The branches are independent in execution, not statistically independent evidence.

## Inputs, key activities and outputs

| Role | Required input | Key activities | Required output |
| --- | --- | --- | --- |
| A1 Similarity Agent | Target profile, garment reference, selected size code, profile-matching policy, allowed retrieval tool | Retrieve same-garment/same-size eligible neighbours; request code-computed distances and historical label summaries; explain missingness and comparison limits | Case reference; tool-bundle reference; ordered neighbour references; candidate/selected counts; label counts and weighted support copied from the tool; limitations; concise summary |
| A2 Review Evidence Agent | Same target request; independently selected eligible sanitized historical reviews and reviewer context; no historical fit labels or A1 output | Extract explicit fit direction, body-area and size-context signals; preserve negation; cite exact source spans; distinguish unsupported or mixed evidence | Case reference; source-linked signal records; contradictions and limitations; concise text-evidence summary |
| A3 Fit Decision Agent | Target request, validated A1 output, validated A2 output and supplied evidence manifests | Assess relevance; reconcile agreement/conflict; avoid counting overlapping evidence as independent; classify or abstain; cite evidence | Case reference; answered/abstained status; small/fit/large or null; evidence references; concise rationale and limitations |

## Ordinary software around the roles

The implementation handles unit conversion, data eligibility, numeric ranking, arithmetic, text-release controls, redaction, JSON validation, logging, model-call budgets and scoring. These utilities do not add model roles.

A1 and A2 each have one bounded evidence-tool request. They may summarize the returned evidence but cannot change the configured sampling or distance rule. A3 does not call workers or retrieve more data. This is the substantive difference from architecture D.

## Proposed initial configuration

- Preserve the original file; deduplicate exact records only in derived data, reporting attrition.
- Start with category exactly `dress`, including all recorded rental occasions. Other garment categories require an explicit mapping/configuration change.
- Treat `size` as an uninterpreted code; compare equal codes by default. Do not claim that code 14 is a particular retail size or add/subtract one as advice.
- Fit prediction inputs contain no target fit, target review, target heading or target rating.
- Create chronological train/validation/test windows and exclude users seen in an earlier window from validation/test. Keep the training reference history fixed for both validation and test. Record actual dates, exclusions and remaining counts.
- A1 uses code-computed height/weight similarity, with body type as an optional nominal feature; scaling is fitted on training data only. Bust and age are not primary distance features until a documented mapping/policy is introduced.
- A2 receives a separately selected, bounded same-garment/same-size historical text set ordered by date and a stable tie-breaker. Selection does not depend on hidden fit labels, ratings or keywords. Reviewer profiles provide context for transferability.
- A3 may answer with one usable branch, but must disclose the missing branch. It must abstain when neither branch is usable. Disagreement alone does not mechanically require abstention.
- Begin with a validation pilot; then score a seeded random sample of up to 150 final-test cases. These are automatically scored cases, not a promised manual-labelling requirement.

These are explicit defaults for Codex to implement and document. Their empirical adequacy has not been established. Validation can guide changes before the final test manifest is frozen; final-test results cannot be used to tune the system.

## Generalisability

Use configurable dataset field adapters, categories, label mappings, comparison policies, retrieval sizes, split rules, models and budgets. Do not hard-code record counts, IDs, example body measurements or expected outputs. A new dataset needs a validated adapter; support is not established merely by having similarly named columns.

## Source basis

Anthropic. Building effective agents. 19 December 2024. https://www.anthropic.com/research/building-effective-agents

The article supplies architectural patterns. The clothing-fit contracts, defaults and verification plan are project-specific design choices.
