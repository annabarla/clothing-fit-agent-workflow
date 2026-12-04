"""Produce concise English delivery from saved read-only preflight counts."""
from pathlib import Path
import json
import hashlib

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/v2-readonly-preflight-v1'


def main():
    destination = OUT / 'summary.md'
    if destination.exists():
        raise ValueError('Summary version already exists')
    cases = json.loads((OUT / 'case_counts.json').read_text())
    counts = '\n'.join('| ' + ' | '.join(str(c[k]) for k in ('case_number', 'reviews_supplied',
        'direction_small', 'direction_fit', 'direction_large', 'direction_mixed', 'direction_unclear')) + ' |' for c in cases)
    rules = '\n'.join('| ' + ' | '.join(str(c[k]) for k in ('case_number', 'size_context_selected_size',
        'applicability_supported', 'selected_and_supported_any_direction', 'qualifying_total')) + ' |' for c in cases)
    text = f'''# Read-only v2 preflight: concise findings

No A1/A2/A3 calls, gold/test-label reads, policy/budget changes, rescoring or final
test. The preflight checked 535 original non-gold file hashes without modification;
gold-copy metadata was checked without opening the copies. Source/inputs still
match their freeze. These are counts of saved model classifications, **not
independent semantic verification**.

## A2 saved signals

| Case | Reviews supplied | small | fit | large | mixed | unclear |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
{counts}

The exact configured usability condition is at least **2 distinct supplied reviews**
with `direction in {{small, fit, large}}`, `size_context == selected_size`,
`applicability == supported` and a nonempty validated citation. All predicates
must hold together; `mixed` and `unclear` do not qualify.

| Case | selected_size, any direction | supported, any direction | Both, any direction | Full conjunction |
| --- | ---: | ---: | ---: | ---: |
{rules}

Consequently the exact insufficiency tests are **1<2, 1<2, 0<2, 1<2, 1<2, 0<2**.
In case 5 one of the two selected/supported signals is `mixed`; case 6's three
`small` signals all have `limited` applicability. Case 3 has no `supported` signal.
In cases 1, 2 and 4 only one review satisfies every predicate. All four qualifying
signals across the six cases are classified `fit` by A2. Full marginal/joint
counts and overlapping disqualification predicates: `case_counts.csv/json` and
`review_rule_checks.csv`.

## Partial evidence, truncation and masking

All six actual A3 inputs contained the validated partial A2 outputs and matching
manifests, including **5, 7, 7, 7, 3, 5** exact sanitized quote spans respectively.
The policy passes partial valid evidence; it excludes failed branches. A3 may
consider partial text alongside a usable A1 branch, while disclosing limitations.
Partial A2 does not qualify as a usable branch. A1 alone was usable in cases 1–4;
neither branch was usable in 5–6, requiring abstention. Packet/manifest consistency
was checked; actual semantic weighting and rationale adequacy were not verified.

Truncation flags are **false for every supplied body and heading**. Mask markers
occur in all **8/8, 7/7, 7/7, 7/7, 2/2, 3/3** review records by case and all 68 source
fields. Original audited masked-token occurrences by case are
**162, 164, 147, 136, 20, 83** (712 total); adjacent masked tokens can collapse
into fewer markers. This does not establish that masking caused insufficiency
or that meaning was preserved. Sources are byte-identical to the original
sanitized bundles; no unredacted text was inspected.

## Budget and freeze recommendation

Configured targets: **1,000,000 observed tokens / 1,000 observed usage updates**.
V2's 69,680 new A2/A3 tokens omitted fresh A1. Adding the original A1 usage as an
uncertain proxy (29,710) gives **99,390/6 = 16,565 per case** and **2,484,750 for
150 cases**. Scaling observed per-case extremes gives 2,017,500–2,744,550, an
illustrative range, **not bounds or a confidence interval**. This deliberately
enriched six-case workload may differ from the final workload. A shared allowance
including this pilot would need its 69,680 new tokens accounted for too; current
diagnostic stage counters reset per run, so final accounting scope must be explicit.

The current no-repair native pattern suggests 450 fresh role contexts / 750
observed usage updates for 150 cases. One repair per role could mean 900 / 1,200;
1,200 exceeds the configured update target. Usage targets remain observed,
not hard backend generation/internal-request guarantees. No budgets were raised.

**Retain v2 as a frozen, tested software candidate; do not freeze the final-run
protocol as ready.** No saved-log integrity mismatch was found. Genuine execution
blockers are the diagnostic-only scope (six cases/36 attempts, consumed student
authorization, `allow_final_test=false`), absence of an authorized native-v2
150-case entrypoint, and the unreconciled projected token budget. Low diagnostic
accuracy or A2 insufficiency alone is not an artifact-integrity bug. Any final
protocol must resolve scope, cumulative budgeting and scheduled-case failure
accounting explicitly, without final-label tuning or hidden-label weakening.

Detailed evidence and assumptions: `report.md`, `budget_estimates.json`,
`usage_inputs.csv`, `provenance.json`. The final test remains **NOT RUN**.
'''
    destination.write_text(text)
    files = [destination, Path(__file__).resolve(), OUT / 'delivery_manifest.json',
             OUT / 'case_counts.json', OUT / 'budget_estimates.json']
    receipt = {'model_calls': 0, 'source': 'existing preflight counts only',
               'original_artifacts_or_scores_modified': False,
               'files_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (OUT / 'summary_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print('Concise English preflight saved; no existing artifacts modified.')


if __name__ == '__main__': main()
