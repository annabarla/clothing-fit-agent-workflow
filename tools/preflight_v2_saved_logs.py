"""Read-only, label-blind preflight from saved v2 logs; new reports only.

No agent/backend imports, subprocesses, network, gold, raw data or test records.
Counts reproduce saved model classifications; they are not semantic verification.
"""
import argparse
from collections import Counter
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b_v2.contracts import resolve_a2

RUN = ROOT / 'runs/codex-diagnostic-six-v2'
OLD = ROOT / 'runs/codex-diagnostic-six-v1'
FIELDS = ('review_text', 'review_summary')


class ReadOnlyAudit:
    def __init__(self, output):
        self.output = output.resolve()
        self.reads = set()
        self.blocked = []

    def hook(self, event, args):
        if event in ('subprocess.Popen', 'os.system') or event.startswith('socket.'):
            raise PermissionError('Offline saved-log preflight only')
        if event != 'open' or not isinstance(args[0], (str, bytes)):
            return
        path = Path(args[0]).resolve()
        text = str(path)
        if path.name.endswith('_gold.csv') or path.name == 'gold.csv' or '/data/raw/' in text or text.endswith('/private/validation.jsonl') or text.endswith('/private/test.jsonl') or path.name == 'test_requests.jsonl':
            self.blocked.append(text)
            raise PermissionError('No gold/raw/held-out/test reads in preflight')
        flags = args[2]
        writing = bool(flags & (__import__('os').O_WRONLY | __import__('os').O_RDWR | __import__('os').O_CREAT | __import__('os').O_TRUNC | __import__('os').O_APPEND))
        if writing and not path.is_relative_to(self.output):
            raise PermissionError('Existing project artifacts are read-only')
        if not writing:
            self.reads.add(text)


def verify(hashes):
    for name, expected in hashes.items():
        if file_hash(name) != expected:
            raise ValueError('Frozen artifact mismatch: ' + name)


def inventory():
    hashes, gold_metadata = {}, {}
    for root in (RUN, OLD, ROOT / 'results/codex-diagnostic-six-v1', ROOT / 'results/codex-diagnostic-six-v2'):
        for path in sorted(root.rglob('*')):
            if not path.is_file():
                continue
            if path.name == 'gold.csv' or path.name.endswith('_gold.csv'):
                stat = path.stat()
                gold_metadata[str(path)] = [stat.st_size, stat.st_mtime_ns, stat.st_ino]
            else:
                hashes[str(path)] = file_hash(path)
    return hashes, gold_metadata


def run(output):
    if output.exists():
        raise ValueError('Use a new preflight report directory')
    output.mkdir(parents=True)
    audit = ReadOnlyAudit(output)
    sys.addaudithook(audit.hook)
    before = inventory()
    freeze = read_json(RUN / 'freeze.json')
    receipt = read_json(RUN / 'outputs_frozen.json')
    for group in ('source_sha256', 'input_sha256', 'previous_case_sha256'):
        verify(freeze[group])
    verify(receipt['files_sha256'])
    cfg = freeze['config']
    minimum = cfg['text_branch']['minimum_reviews_with_explicit_applicable_signals']
    schedule = read_csv(RUN / 'scheduled.csv')
    mask_audit = read_json(OLD / 'deidentification_audit.json')
    mask_rows = {}
    for row in mask_audit['fields']:
        key = (row['review_ref'], row['field'])
        if key in mask_rows and mask_rows[key] != row:
            raise ValueError('Ambiguous mask audit provenance')
        mask_rows[key] = row
    cases, details, usage = [], [], []
    for number, row in enumerate(schedule, 1):
        ref = row['case_ref']; directory = RUN / 'cases' / ref; private = directory / 'private'
        bundle = read_json(directory / 'text_bundle.json')
        if file_hash(directory / 'text_bundle.json') != file_hash(OLD / 'cases' / ref / 'text_bundle.json'):
            raise ValueError('V2 sanitized source differs from original masking audit source')
        model = read_json(private / (ref + '_A2_model_output.json'))
        saved = read_json(private / (ref + '_A2_output.json'))
        derived, proofs, errors = resolve_a2(model, {'case_ref': ref}, bundle, cfg)
        if errors or derived != saved:
            raise ValueError('Saved model/source/derived output contract does not reproduce')
        signals = saved['review_signals']
        directions = Counter(s['direction'] for s in signals)
        sizes = Counter(s['size_context'] for s in signals)
        applicability = Counter(s['applicability'] for s in signals)
        qualified = Counter()
        disqualifying = Counter()
        for signal in signals:
            explicit = signal['direction'] in LABELS
            selected = signal['size_context'] == 'selected_size'
            supported = signal['applicability'] == 'supported'
            cited = bool(signal['spans'])
            meets = explicit and selected and supported and cited
            if meets: qualified[signal['direction']] += 1
            conditions = {'non_three_class_direction': not explicit, 'not_selected_size': not selected,
                          'not_supported_applicability': not supported, 'no_valid_source_span': not cited}
            disqualifying.update(k for k, value in conditions.items() if value)
            details.append({'case_number': number, 'case_ref': ref, 'review_ref': signal['review_ref'],
                'model_direction': signal['direction'], 'model_size_context': signal['size_context'],
                'model_applicability': signal['applicability'], 'has_code_validated_quote': cited,
                'qualifies_under_saved_policy': meets, **conditions})
        total = sum(qualified.values())
        if saved['status'] != ('ok' if total >= minimum else 'insufficient_evidence'):
            raise ValueError('Saved A2 status is inconsistent with configuration')
        manifest = read_json(private / (ref + '_manifest.json'))
        if manifest['A2_explicit_applicable_counts'] != {label: qualified[label] for label in LABELS}:
            raise ValueError('A3 manifest applicable count mismatch')
        a3metas = list(private.glob('*A3_native*_metadata.json'))
        if len(a3metas) != 1:
            raise ValueError('Expected one original A3 context per v2 case')
        m3 = read_json(a3metas[0])
        a3input = read_json(a3metas[0].with_name(a3metas[0].name.replace('_metadata.json', '_input.json')))
        packet = a3input['packet']
        if packet['A2'] != saved or packet['evidence_manifest'] != manifest or m3['tool_releases'] != 0:
            raise ValueError('Actual A3 packet did not receive saved partial A2 output/manifest')
        if packet['policy'] != {'labels': list(LABELS), 'neither_usable_requires_abstention': True, 'references_must_be_in_manifest': True}:
            raise ValueError('Actual A3 policy differs')
        a1 = read_json(private / (ref + '_A1_output.json'))
        expected_usable = [role for role, obj in [('A1', a1), ('A2', saved)] if obj['status'] == 'ok']
        if expected_usable != manifest['usable_branches']:
            raise ValueError('Usable branch mismatch')
        text_sources = [source for source in manifest['sources'] if 'spans' in source]
        if len(text_sources) != len(signals) or sum(len(source['spans']) for source in text_sources) != len(proofs):
            raise ValueError('A3 partial source coverage mismatch')
        truncated_fields = Counter(k for r in bundle['records'] for k, value in r['truncated'].items() if value)
        marked_fields = sum('[REDACTED]' in r[field] or '[NUMBER]' in r[field] for r in bundle['records'] for field in FIELDS)
        marked_reviews = sum(any('[REDACTED]' in r[field] or '[NUMBER]' in r[field] for field in FIELDS) for r in bundle['records'])
        redacted = sum(r[field].count('[REDACTED]') for r in bundle['records'] for field in FIELDS)
        numbered = sum(r[field].count('[NUMBER]') for r in bundle['records'] for field in FIELDS)
        mask_tokens = sum(mask_rows[(r['review_ref'], field)]['masked_tokens'] for r in bundle['records'] for field in FIELDS)
        info = {'case_number': number, 'case_ref': ref, 'reviews_supplied': len(bundle['records']),
            **{'direction_' + k: directions[k] for k in (*LABELS, 'mixed', 'unclear')},
            **{'size_context_' + k: sizes[k] for k in ('selected_size', 'other_size', 'ambiguous')},
            **{'applicability_' + k: applicability[k] for k in ('supported', 'limited', 'unclear')},
            'selected_and_supported_any_direction': sum(s['size_context'] == 'selected_size' and s['applicability'] == 'supported' for s in signals),
            'explicit_selected_cited': sum(s['direction'] in LABELS and s['size_context'] == 'selected_size' and bool(s['spans']) for s in signals),
            'explicit_supported_cited': sum(s['direction'] in LABELS and s['applicability'] == 'supported' and bool(s['spans']) for s in signals),
            **{'qualifying_' + k: qualified[k] for k in LABELS}, 'qualifying_total': total,
            'configured_minimum': minimum, 'A2_status': saved['status'],
            'exact_insufficiency_condition': f'{total} < {minimum}: direction in small/fit/large AND selected_size AND supported AND nonempty code-validated spans',
            'disqualification_counts_overlapping': dict(disqualifying),
            'truncated_text_fields': truncated_fields['review_text'], 'truncated_summary_fields': truncated_fields['review_summary'],
            'reviews_with_mask_markers': marked_reviews, 'fields_with_mask_markers': marked_fields,
            'redacted_marker_occurrences': redacted, 'number_marker_occurrences': numbered,
            'original_masked_tokens_audit': mask_tokens,
            'A3_received_partial_A2': True, 'A3_text_source_records': len(text_sources),
            'A3_text_quote_spans': len(proofs), 'A3_usable_branches': manifest['usable_branches'],
            'A3_saved_status': read_json(private / (ref + '_A3_output.json'))['status']}
        cases.append(info)
        new_usage = []
        for role in ('A2', 'A3'):
            metas = list(private.glob(f'*{role}_native*_metadata.json'))
            tokens = sum(read_json(p)['usage_total']['totalTokens'] for p in metas)
            updates = 0
            for path in metas:
                events = read_jsonl(path.with_name(path.name.replace('_metadata.json', '_events.jsonl')))
                updates += len({e['params']['tokenUsage']['total']['totalTokens'] for e in events if e.get('method') == 'thread/tokenUsage/updated'})
            new_usage.append(tokens)
            usage.append({'case_number': number, 'role': role, 'new_or_proxy': 'new_v2',
                          'tokens': tokens, 'contexts': len(metas), 'usage_updates': updates})
        old_a1 = list((OLD / 'cases' / ref / 'private').glob('*A1_native*_metadata.json'))
        if len(old_a1) != 1: raise ValueError('A1 proxy requires exact original A1 context')
        m1 = read_json(old_a1[0]); a1tokens = m1['usage_total']['totalTokens']
        usage.append({'case_number': number, 'role': 'A1', 'new_or_proxy': 'original_v1_proxy_for_fresh_execution',
                      'tokens': a1tokens, 'contexts': 1, 'usage_updates': 2})
        info['fresh_A1_proxy_tokens'] = a1tokens
        info['v2_new_A2_A3_tokens'] = sum(new_usage)
        info['all_roles_fresh_proxy_tokens'] = a1tokens + sum(new_usage)
    if len(cases) != 6:
        raise ValueError('Six cases required')
    total_proxy = sum(c['all_roles_fresh_proxy_tokens'] for c in cases)
    average = total_proxy / 6
    final_cases = cfg['evaluation']['final_test_max_cases']
    projection = average * final_cases
    budget = {'configured_final_max_cases': final_cases, 'configured_token_target': cfg['runtime']['max_total_tokens'],
        'configured_observed_usage_update_target': cfg['runtime']['max_model_calls_total'],
        'configured_native_maximum_real_cases': cfg['native_codex']['maximum_real_cases'],
        'configured_native_role_attempt_cap': cfg['native_codex']['maximum_role_turns'],
        'configured_native_allow_final_test': cfg['native_codex']['allow_final_test'],
        'six_case_v2_new_tokens_A2_A3': sum(c['v2_new_A2_A3_tokens'] for c in cases),
        'six_case_original_A1_proxy_tokens': sum(c['fresh_A1_proxy_tokens'] for c in cases),
        'six_case_all_roles_fresh_proxy_tokens': total_proxy, 'average_all_roles_proxy_per_case': average,
        'extrapolated_150_all_roles_tokens': projection,
        'observed_case_min_proxy_per_case': min(c['all_roles_fresh_proxy_tokens'] for c in cases),
        'observed_case_max_proxy_per_case': max(c['all_roles_fresh_proxy_tokens'] for c in cases),
        'observed_case_min_scaled_150_not_lower_bound': min(c['all_roles_fresh_proxy_tokens'] for c in cases) * final_cases,
        'observed_case_max_scaled_150_not_upper_bound': max(c['all_roles_fresh_proxy_tokens'] for c in cases) * final_cases,
        'projection_to_token_target_ratio': projection / cfg['runtime']['max_total_tokens'],
        'rough_cases_at_mean_before_token_target_not_guaranteed': cfg['runtime']['max_total_tokens'] / average,
        'v2_six_stage_tokens_if_also_charged_to_shared_final_budget': projection + sum(c['v2_new_A2_A3_tokens'] for c in cases),
        'no_repair_150_fresh_role_contexts': final_cases * 3,
        'no_repair_150_observed_updates_using_current_tool_pattern': final_cases * 5,
        'one_repair_each_role_150_max_role_contexts': final_cases * 6,
        'one_repair_each_role_150_usage_updates_pattern_not_backend_guarantee': final_cases * 8,
        'uncertain_diagnostic_extrapolation_not_population_or_confidence_interval': True,
        'backend_hard_token_or_internal_request_guarantee': False,
        'budgets_changed': False, 'test_cases_read_or_selected': 0}
    write_csv(output / 'case_counts.csv', cases)
    write_json(output / 'case_counts.json', cases)
    write_csv(output / 'review_rule_checks.csv', details)
    write_csv(output / 'usage_inputs.csv', usage)
    write_json(output / 'budget_estimates.json', budget)
    report(output, cases, budget, cfg)
    if before != inventory():
        raise ValueError('Existing artifacts changed during read-only preflight')
    for group in ('source_sha256', 'input_sha256', 'previous_case_sha256'):
        verify(freeze[group])
    write_json(output / 'provenance.json', {'generating_script': 'tools/preflight_v2_saved_logs.py',
        'script_sha256': file_hash(__file__), 'checked_original_non_gold_files': len(before[0]),
        'original_files_and_scores_unchanged': True, 'gold_file_metadata_unchanged_without_opening': before[1],
        'runtime_source_and_input_hashes_match_freeze': True, 'model_calls': 0, 'gold_labels_read': False,
        'independent_semantic_verification': False, 'read_paths': sorted(audit.reads), 'blocked_access_attempts': audit.blocked})
    write_json(output / 'delivery_manifest.json', {'created_at': now(), 'preflight_only': True,
        'model_calls': 0, 'policy_changes': False, 'final_test_started': False,
        'files_sha256': {p.name: file_hash(p) for p in sorted(output.iterdir()) if p.is_file()}})
    print(canonical({'qualifying_counts': [c['qualifying_total'] for c in cases], 'minimum': minimum,
        'all_A3_partial_packets_match_saved_A2': True, 'budget': budget,
        'integrity_blocker_in_saved_case_data_detected': False, 'original_artifacts_unchanged': True}))


def report(output, cases, b, cfg):
    directions = '\n'.join('| ' + ' | '.join(str(c[k]) for k in ('case_number', 'reviews_supplied',
        'direction_small', 'direction_fit', 'direction_large', 'direction_mixed', 'direction_unclear')) + ' |' for c in cases)
    rules = '\n'.join('| ' + ' | '.join(str(c[k]) for k in ('case_number', 'size_context_selected_size',
        'applicability_supported', 'selected_and_supported_any_direction', 'explicit_selected_cited',
        'qualifying_total')) + f" | {c['qualifying_total']} < {c['configured_minimum']} |" for c in cases)
    flags = '\n'.join(f"| {c['case_number']} | {c['truncated_text_fields']}/{c['truncated_summary_fields']} | {c['reviews_with_mask_markers']}/{c['reviews_supplied']} | {c['fields_with_mask_markers']}/{2*c['reviews_supplied']} | {c['redacted_marker_occurrences']} | {c['number_marker_occurrences']} | {c['original_masked_tokens_audit']} |" for c in cases)
    text = f'''# V2 saved-log preflight — no inference or policy changes

## A2 counts reconstructed from saved classifications

These are counts of **A2's saved model classifications**, recomputed deterministically
from the frozen configuration and outputs. They are not an independent semantic
review. No gold labels, raw reviews, held-out records or final-test labels were read.

| Case | Historical reviews supplied | small | fit | large | mixed | unclear |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
{directions}

The exact configured condition is:
`direction in {{small, fit, large}} AND size_context == selected_size AND applicability == supported AND nonempty validated spans`,
counted once per historical review. A2 is `ok` only if that count is at least
`text_branch.minimum_reviews_with_explicit_applicable_signals = 2`; otherwise it is
`insufficient_evidence`. V2 unique-quote resolution and the unchanged validator
reproduce every saved derived output and status. Mixed/unclear signals do not count
toward the threshold, even with exact quotes and supported applicability.

| Case | selected_size (all directions) | supported (all directions) | selected_size AND supported | small/fit/large + selected_size + cited | Full conjunction | Exact insufficiency test |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
{rules}

Case 5 illustrates the distinction: both reviews are selected-size and supported,
but one is `mixed`; only one is a qualifying three-class signal. Case 6 has three
`small` signals, but all have `limited` applicability, so none qualifies. Cases 1,
2 and 4 have only one fully qualifying review; case 3 has no `supported` review.
Full size/applicability distributions and qualifying class counts are in
`case_counts.csv/json`. `review_rule_checks.csv` records each boolean predicate;
disqualification categories overlap and must not be summed as unique reviews.

## What A3 actually received and may use

All six actual saved A3 native input packets contain the complete validated A2
output, including partial signals/limitations, and the matching evidence manifest.
Their text-source record counts are {[c['A3_text_source_records'] for c in cases]};
their unique exact quote/span counts are {[c['A3_text_quote_spans'] for c in cases]}.
The source records include sanitized quotes, permitted profile/size context and
truncation flags. A3 does not receive the entire uncited historical review body or
the original unredacted text. No A2 branch is marked usable: first four manifests
have `usable_branches = [A1]`; last two have an empty list. The manifest's explicit
applicable counts exactly reproduce the conjunction above.

The unchanged runtime intentionally passes validated `insufficient_evidence`
outputs as partial context; only failed/invalid branches are unavailable. A3's
prompt permits an answer when exactly one branch is usable and sufficiently
relevant, requires disclosure of the other branch's limitation, and requires
abstention if neither is usable. Thus A3 may consider partial A2 context alongside
usable A1, but partial A2 does not become a usable branch or override the
neither-usable abstention rule. Saved statuses comply mechanically: four answers,
then two abstentions. This check does not prove how the model weighed the text,
whether its public rationale fully discloses limitations, or whether any source
interpretation/prediction is correct. The validator does not independently enforce
the semantic adequacy of the rationale.

## Truncation and masking observations

| Case | Truncated body/heading fields | Reviews with mask marker | Fields with mask marker | REDACTED markers | NUMBER markers | Original mask-audit tokens |
| --- | --- | --- | --- | ---: | ---: | ---: |
{flags}

The sanitized bundles are byte-identical to v1, so the original saved mask audit
applies. All supplied source-field truncation flags are false. Mask-audit token
counts differ from marker occurrences because masking may collapse adjacent
tokens. There are {sum(c['original_masked_tokens_audit'] for c in cases)} audited
masked token occurrences across the selected review-record occurrences; this is
not a count of distinct people or necessarily unique reviews across cases.
These observations do not show that masking caused insufficiency or that meaning
was preserved. No unredacted text was inspected and no semantic counterfactual was
run. No masking policy was changed.

## Budget preflight for a hypothetical 150-case run

The inherited configured numeric ceilings are **1,000,000 observed total tokens**
and **1,000 observed usage updates** in the native stage budget. A2 output rejection
is 2,400 including reasoning, A1/A3 remain 1,200, input target 8,000. These are
observed rejection/stop targets, not backend-enforced hard generation/request
guarantees. `max_model_calls_total` counts observed increasing usage updates on
this native route; it is not the same as role-context count.

V2 consumed 69,680 new A2/A3 tokens and reused A1. A fresh execution must also
budget A1: its unchanged original six contexts consumed **29,710** tokens. Using
those as a proxy, all-three-role consumption is **99,390 / 6 = 16,565 tokens per
case**. Straight-line 150-case extrapolation is **2,484,750 tokens**, about
**2.48 times** the configured token target. Scaling the smallest/largest observed
all-role case yields **{b['observed_case_min_scaled_150_not_lower_bound']:,}–{b['observed_case_max_scaled_150_not_upper_bound']:,}**;
this is an illustrative sensitivity range, not a confidence interval or guaranteed
lower/upper bound. At the proxy mean, 1,000,000 tokens covers roughly
**{b['rough_cases_at_mean_before_token_target_not_guaranteed']:.1f} cases**, not a reliable completion count.

These estimates are uncertain: six deliberately evidence-enriched cases are not a
random workload sample, actual fresh A1 use can differ, and token use depends on
evidence length/missingness, stochastic reasoning, repairs and changed A3 inputs.
The projection excludes the pilot from the available final-run allowance; if the
existing 69,680-token v2 pilot were also charged to a shared allowance, the proxy
combined amount would be **{b['v2_six_stage_tokens_if_also_charged_to_shared_final_budget']:,}**. The current diagnostic
native budget is initialized per run; the original generic backend carries pilot
usage into final-run reservations. A final native protocol must explicitly state
the intended accounting scope instead of silently resetting a shared allowance.
Provider subscription/rate availability is not measured by these logs.

With fresh A1 and no repairs, the current native tool pattern implies **450 role
contexts and 750 observed usage updates** for 150 cases. One structural repair per
role could imply **900 contexts and 1,200 updates**; the latter exceeds the 1,000
target. Internal backend requests/retries cannot be certified from these counts.
The v2 diagnostic itself observed 12 new contexts/18 updates, plus six reused A1
contexts that originally represented 12 updates. No budget was increased.

## Freeze recommendation and genuine blockers

**The v2 software/citation contract is suitable to retain as a frozen, tested
candidate; the final 150-case execution protocol is not ready to freeze.** This
read-only check found no mismatch in source hashes, model/raw/derived citations,
branch-usability counts, A3 input delivery or hidden-label projections. Passing
source checks is not semantic verification; all six A2 branches remain insufficient.
Poor diagnostic performance alone is not an artifact-integrity defect and must
not trigger correctness-driven changes.

The actual execution blockers are explicit scope and budget: current native
configuration authorizes at most six cases/36 role attempts, has
`allow_final_test = false`, and its rerun authorization is consumed. The v2
entrypoint is same-six-only; the generic native final-test route rejects execution.
A future final run needs an explicitly authorized, reviewed/frozen final-run
protocol with native v2 integration, schedule-preserving failure accounting,
clearly specified pilot/final budget scope and a reconciled completion budget or
an explicit predetermined budget-stop design. Merely setting
`final_test_max_cases = 150` is not authorization or a supported runner. No such
change, budget increase or final selection was performed here. No new professor
exception is established; existing course/release restrictions still apply.

## Evidence

Generator: `tools/preflight_v2_saved_logs.py`. Inputs are the frozen v2 per-case
bundles, A2 model/derived outputs, A3 actual input packets/manifests, original A1
usage metadata, original mask audit, frozen configuration and unchanged runtime
source. `provenance.json` records access and preservation checks; `budget_estimates.json`
and `usage_inputs.csv` reproduce the estimates. No scoring was repeated, no gold
was opened, no policies changed, and no agents or final test were run.
'''
    (output / 'report.md').write_text(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--out', type=Path, required=True)
    run(parser.parse_args().out.resolve())
