"""Separate Python verifier: v2 frozen outputs first, gold second; no model imports."""
import argparse
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.score import score_files, compare_numbers
from fit_b.contracts import validate
from fit_b_v2.contracts import resolve_a2
from tools.score_codex_diagnostic_pilot import verify_output_freeze

V1 = ROOT / 'runs/codex-diagnostic-six-v1'
SCORES1 = ROOT / 'results/codex-diagnostic-six-v1'


def mechanical(run):
    receipt, freeze = verify_output_freeze(run)
    config = freeze['config']
    contexts, checks, usages = [], [], []
    for row in read_csv(run / 'scheduled.csv'):
        ref = row['case_ref']
        directory = run / 'cases' / ref
        private = directory / 'private'
        bundle = read_json(directory / 'text_bundle.json')
        reused = read_json(directory / 'A1_reuse_plan.json')
        if reused['expected_fingerprint'] != reused['actual_fingerprint']:
            raise ValueError('A1 reuse settings differ')
        a1path = private / (ref + '_A1_output.json')
        if a1path.exists():
            if read_json(a1path) != reused['output'] or validate('A1', read_json(a1path), {'case_ref': ref},
                    bundle=read_json(directory / 'similarity_bundle.json'), config=config):
                raise ValueError('Invalid A1 reuse output')
        a2path = private / (ref + '_A2_output.json')
        if a2path.exists():
            raw = read_json(private / (ref + '_A2_model_output.json'))
            normalized, proofs, errors = resolve_a2(raw, {'case_ref': ref}, bundle, config)
            if errors or normalized != read_json(a2path):
                raise ValueError('A2 raw/derived/source mismatch')
            checks.append({'case_ref': ref, 'A2_accepted': True, 'derived_exact_unique_spans': len(proofs),
                           'raw_separate_from_offsets': True, 'semantic_correctness_verified': False})
        else:
            checks.append({'case_ref': ref, 'A2_accepted': False, 'derived_exact_unique_spans': 0,
                           'raw_separate_from_offsets': True, 'semantic_correctness_verified': False})
        for mp in sorted(private.glob('*_native_*_metadata.json')):
            m = read_json(mp)
            contexts.append(m['context_id'])
            ip = read_json(mp.with_name(mp.name.replace('_metadata.json', '_input.json')))
            role = m['role']
            if ip['role_prompt'] != resolve(config['role_prompts'][role]).read_text():
                raise ValueError('Actual prompt differs from frozen version')
            packet = ip['packet']
            if set(packet['target']) != {'item_ref', 'selected_size_code', 'height_cm', 'weight_kg',
                    'body_type', 'feature_flags', 'evidence_cutoff'}:
                raise ValueError('Forbidden target field')
            if role in ('A1', 'A2') and set(packet) != {'case_ref', 'target', 'policy', 'allowed_tool'}:
                raise ValueError('Role isolation violated')
            if role == 'A3' and m['tool_releases']:
                raise ValueError('A3 tool use')
            if role == 'A2' and ip['bundle'] != bundle:
                raise ValueError('A2 actual source differs from frozen sanitized source')
            if role == 'A2' and ip['schema'] != read_json(ROOT / config['a2_revision']['schema']):
                raise ValueError('Wrong model-facing A2 schema')
            ep = mp.with_name(mp.name.replace('_metadata.json', '_events.jsonl'))
            last_total = 0
            for event in read_jsonl(ep):
                if event.get('method') != 'thread/tokenUsage/updated':
                    continue
                usage = event['params']['tokenUsage']
                if usage['total']['totalTokens'] <= last_total:
                    continue
                last_total = usage['total']['totalTokens']
                threshold = config['a2_revision']['observed_output_tokens_per_request_by_role'][role]
                usages.append({'case_ref': ref, 'role': role, 'repair': m['repair'],
                    'context_id': m['context_id'], 'last_input_tokens': usage['last']['inputTokens'],
                    'last_output_tokens_including_reasoning': usage['last']['outputTokens'],
                    'last_reasoning_tokens_subset': usage['last']['reasoningOutputTokens'],
                    'threshold': threshold, 'output_overrun': usage['last']['outputTokens'] > threshold,
                    'failure': m.get('failure', '')})
    if len(contexts) != len(set(contexts)):
        raise ValueError('Context reused across attempts')
    return checks, usages, {'distinct_new_contexts': len(contexts), 'mechanical_checks_passed': True,
        'semantic_correctness_verified': False, 'no_model_calls_by_verifier': True}


def score(run, prepared, output):
    if output.exists() or (run / 'scoring_started.json').exists():
        raise ValueError('Do not overwrite/restart a score version')
    receipt, freeze = verify_output_freeze(run)
    for path, sha in freeze['source_sha256'].items():
        if file_hash(path) != sha:
            raise ValueError('Frozen v2 source changed')
    checks, usages, execution = mechanical(run)
    if file_hash(prepared / 'manifest.json') != freeze['prepared_manifest_sha256']:
        raise ValueError('Prepared manifest differs')
    write_json(run / 'scoring_started.json', {'phase': 'SCORING_AFTER_ALL_OUTPUTS_FROZEN',
        'started_at': now(), 'outputs_frozen_sha256': file_hash(run / 'outputs_frozen.json'), 'model_calls_allowed': False})
    gold = prepared / 'private/validation_gold.csv'
    if file_hash(gold) != read_json(prepared / 'manifest.json')['files']['private/validation_gold.csv']:
        raise ValueError('Gold digest mismatch')
    metrics = score_files(run / 'scheduled.csv', run / 'predictions.csv', gold, output,
                          run / 'baselines.csv', run / 'predictions.jsonl')
    child = subprocess.run([sys.executable, '-m', 'fit_b.recompute', str(output / 'scheduled.csv'),
        str(output / 'predictions.csv'), str(output / 'gold.csv'), str(output / 'recomputed_separate_process.json')],
        cwd=ROOT, capture_output=True, text=True, timeout=30)
    if child.returncode or not compare_numbers(metrics, read_json(output / 'recomputed_separate_process.json')):
        raise ValueError('Separate metric recomputation failed')
    write_csv(output / 'mechanical_source_checks.csv', checks)
    write_csv(output / 'request_usage_components.csv', usages)
    write_json(output / 'execution_audit.json', execution)
    write_json(output / 'scoring_phase_evidence.json', {'output_freeze_timestamp': receipt['frozen_at'],
        'scoring_started': read_json(run / 'scoring_started.json'), 'gold_opened_only_after_all_six_outputs_frozen': True,
        'separate_recomputation_matches': True, 'correctness_feedback_to_agents': False,
        'semantic_review_performed': False, 'test_cases': 0})
    report(run, output, metrics)
    write_json(run / 'scoring_completed.json', {'completed_at': now(), 'score_directory': str(output),
        'metrics_sha256': file_hash(output / 'metrics.json'), 'model_calls_after_scoring': 0})
    verify_output_freeze(run)
    print(canonical({'A3_metrics': {k: v for k, v in metrics.items() if k not in ('per_class', 'confusion')},
                     'separate_recomputation_matches': True}))


def report(run, output, metrics):
    rows = []
    old = {r['case_ref']: r for r in read_csv(SCORES1 / 'diagnostic_case_results.csv')}
    scored = {r['case_ref']: r for r in read_csv(output / 'scored_cases.csv')}
    pred = {r['case_ref']: r for r in read_jsonl(run / 'predictions.jsonl')}
    usage_rows = []
    for number, schedule in enumerate(read_csv(run / 'scheduled.csv'), 1):
        ref = schedule['case_ref']
        d = run / 'cases' / ref / 'private'
        result = pred[ref]
        a2path = d / (ref + '_A2_output.json')
        a2 = read_json(a2path) if a2path.exists() else None
        invalids = [read_json(p)['errors'] for p in sorted(d.glob(ref + '_A2_invalid_*.json'))]
        rows.append({'case_number': number, 'case_ref': ref, 'stratum': schedule['diagnostic_stratum'],
            'actual_fit': scored[ref]['actual_fit'], 'v1_A2_accepted': old[ref]['A2_validated_status'] != 'unavailable_or_runtime_error',
            'v1_A2_status': old[ref]['A2_validated_status'], 'v1_branch_failures': old[ref]['branch_failures'],
            'v2_A2_accepted': bool(a2), 'v2_A2_status': a2['status'] if a2 else 'unavailable_or_runtime_error',
            'v2_A2_invalid_attempt_reasons': invalids, 'v2_branch_failures': result.get('branch_failures', {}),
            'A1_source': 'exact_v1_cache_reuse' if (d / (ref + '_A1_reuse_receipt.json')).exists() else 'unavailable',
            'v1_A3_status': old[ref]['A3_status'], 'v1_A3_prediction': old[ref]['A3_predicted_fit'],
            'v1_A3_correct': old[ref]['A3_correct'], 'v2_A3_status': result['status'],
            'v2_A3_prediction': result.get('predicted_fit'),
            'v2_A3_correct': result['status'] == 'answered' and result.get('predicted_fit') == scored[ref]['actual_fit']})
        for mp in sorted(d.glob('*_native_*_metadata.json')):
            m = read_json(mp)
            usage_rows.append({'case_ref': ref, 'role': m['role'], 'repair': m['repair'],
                'context_id': m['context_id'], 'model': m['model_id'], 'auth': m['auth_type'],
                'input_tokens': m['usage_total']['inputTokens'], 'output_tokens_including_reasoning': m['usage_total']['outputTokens'],
                'reasoning_subset': m['usage_total']['reasoningOutputTokens'], 'total_tokens': m['usage_total']['totalTokens'],
                'failure': m.get('failure', ''), 'source': str(mp.relative_to(ROOT))})
    write_csv(output / 'v1_v2_case_comparison.csv', rows)
    write_csv(output / 'new_usage_by_attempt.csv', usage_rows)
    if file_hash(run / 'baselines.csv') != file_hash(V1 / 'baselines.csv'):
        raise ValueError('Baseline predictions changed')
    baseline_metrics = read_json(output / 'baselines.json')
    old_baselines = read_json(SCORES1 / 'baselines.json')
    if not compare_numbers(baseline_metrics, old_baselines):
        raise ValueError('Identical baseline predictions did not produce identical metrics')
    scalar_keys = ['scheduled', 'correct', 'full_sample_accuracy', 'full_sample_macro_f1',
                   'coverage', 'abstention_rate', 'runtime_failure_rate', 'answered_case_accuracy']
    methods = [{'method': name, **{k: value[k] for k in scalar_keys}}
               for name, value in [('A3', metrics)] + list(baseline_metrics.items())]
    write_csv(output / 'method_comparison.csv', methods)
    write_csv(output / 'v1_v2_baseline_comparison.csv', [{'method': name,
        'v1_correct': old_baselines[name]['correct'], 'v2_correct': value['correct'],
        'v1_accuracy': old_baselines[name]['full_sample_accuracy'],
        'v2_accuracy': value['full_sample_accuracy'], 'all_metrics_identical': True}
        for name, value in baseline_metrics.items()])
    stage = read_json(run / 'stage_usage.json')
    if sum(r['total_tokens'] for r in usage_rows) != stage['observed_total_tokens']:
        raise ValueError('Native usage total mismatch')
    v1usage = read_csv(SCORES1 / 'usage_by_role_attempt.csv')
    old_a1 = sum(int(r['total_tokens']) for r in v1usage if r['role'] == 'A1')
    summary = {'same_six_cases': True, 'A1_reused': sum(r['A1_source'] == 'exact_v1_cache_reuse' for r in rows),
        'v1_A2_accepted': sum(r['v1_A2_accepted'] for r in rows), 'v2_A2_accepted': sum(r['v2_A2_accepted'] for r in rows),
        'v2_A2_usable': sum(r['v2_A2_status'] == 'ok' for r in rows),
        'v2_A3_answered': sum(r['v2_A3_status'] == 'answered' for r in rows),
        'v2_A3_abstained': sum(r['v2_A3_status'] == 'abstained' for r in rows),
        'v2_A3_errors': sum(r['v2_A3_status'] == 'error' for r in rows),
        'v1_total_observed_tokens': 96353, 'v1_A1_tokens_reused_not_rebilled': old_a1,
        'v1_A2_A3_observed_tokens': 96353 - old_a1,
        'v2_new_observed_tokens': stage['observed_total_tokens'], 'v2_new_role_attempts': stage['reserved_role_attempts'],
        'v2_observed_usage_updates': stage['observed_usage_updates'], 'model': sorted({r['model'] for r in usage_rows}),
        'v1_A3_metrics': read_json(SCORES1 / 'metrics.json'), 'v2_A3_metrics': metrics,
        'semantic_correctness_verified': False, 'population_performance_estimate': False,
        'student_authorization_only': True, 'professor_exception_established': False, 'test_cases': 0}
    write_json(output / 'v1_v2_summary.json', summary)
    case_table = '\n'.join(f"| {r['case_number']} | {r['actual_fit']} | {r['v1_A2_status']} | {r['v2_A2_status']} | {r['v1_A3_prediction'] or r['v1_A3_status']} | {r['v2_A3_prediction'] or r['v2_A3_status']} | {r['v2_A3_correct']} |" for r in rows)
    method_table = '\n'.join(f"| {r['method']} | {r['correct']}/6 | {float(r['full_sample_accuracy']):.4f} | {float(r['full_sample_macro_f1']):.4f} | {float(r['coverage']):.4f} |" for r in methods)
    oldmetrics = summary['v1_A3_metrics']
    text = f'''# Same-six-case v2 diagnostic rerun: observed results

## Scope, authority and preservation

One student-authorized rerun of the exact original six validation cases, in the same order and strata. No new sampling, substitution, correctness-driven retry or final test. The original v1 run, scores, diagnosis and previous single-case run remain unchanged. Original A1 outputs were exactly reused in {summary['A1_reused']} cases after packet/bundle/prompt/schema/model/CLI/catalog/effective-settings checks; receipts identify their original contexts. A1/A3 decision policies are unchanged. Student consent is not a professor-approved course exception or a manual-labelling waiver.

V2 changes are engineering-driven: observed A2 output threshold 2,400 including reasoning (not a backend generation limit); model-facing source quotes omit offsets; deterministic code accepts only unique exact matches in the identical sanitized field and derives offsets. Raw model text/JSON remains separate from derived output/proofs. Missing or ambiguous quotes fail validation; at most one structural repair is permitted without new retrieval or correctness feedback. No quote normalization, location guessing or silent rewriting occurs.

## Per-case v1 versus v2

| Case | Gold (scorer only) | v1 A2 status | v2 A2 status | v1 A3 | v2 A3 | v2 correct |
| --- | --- | --- | --- | --- | --- | --- |
{case_table}

V1 accepted A2 outputs: {summary['v1_A2_accepted']}/6; v2: {summary['v2_A2_accepted']}/6, of which {summary['v2_A2_usable']} are usable under the unchanged explicit-applicable-signal rule. Acceptance is not semantic verification. Full per-case rejection/repair reasons and both correctness columns are in `v1_v2_case_comparison.csv`. Native rejected text, if any, remains in restricted native event logs; raw accepted and invalid responses are retained separately from derived spans.

V1 A3: {oldmetrics['correct']}/6 correct, coverage {oldmetrics['coverage']:.4f}, macro F1 {oldmetrics['full_sample_macro_f1']:.4f}. V2 A3: {metrics['correct']}/6 correct, coverage {metrics['coverage']:.4f}, macro F1 {metrics['full_sample_macro_f1']:.4f}. V2 abstentions: {summary['v2_A3_abstained']}; A3 errors: {summary['v2_A3_errors']}. All six remain in the denominator; abstentions/errors are missed true classes. Answered-case accuracy is in `metrics.json` and is conditional on answering.

## V2 baseline comparison on the identical schedule

| Method | Correct | Full-sample accuracy | Macro F1 | Coverage |
| --- | ---: | ---: | ---: | ---: |
{method_table}

Baseline predictions are byte-identical to those saved before v1 inference, derived from permitted training data only. Gold and tie/fallback policies are unchanged; baseline scores must therefore agree across versions. These six deliberately enriched diagnostic cases cannot establish population performance, superiority or business value.

## Usage and cache accounting

Model(s): {summary['model']}, existing ChatGPT sign-in, no API-key fallback. V1 consumed 96,353 observed tokens, including {old_a1:,} for A1 and {96353-old_a1:,} for A2/A3. V2 consumed **{stage['observed_total_tokens']:,} new observed tokens**, {stage['reserved_role_attempts']} new role contexts/attempts and {stage['observed_usage_updates']} observed usage updates. Reusing six A1 outputs consumed zero new A1 tokens; original A1 usage is provenance, not additional v2 consumption. The A2/A3-only v1 total is provided for a closer engineering comparison; stochastic generation, repairs and changed evidence supplied to A3 still prevent a controlled performance attribution.

`new_usage_by_attempt.csv` maps every new context, role, repair, model and native counter; `request_usage_components.csv` separates final/request output and reasoning subsets. Reasoning is included once in output and total. Hard application attempt/tool/payload/deadline controls remain; per-request input/output and stage token/request targets are observed after generation, not guaranteed backend pre-request caps. No temperature or deterministic-generation guarantee is claimed.

## Freeze, hidden labels and verification limits

All six new outcomes, failures, raw outputs, derived offsets, exact sanitized inputs, prompt/config/source snapshots, cached A1 provenance, baselines and usage were hash-frozen before this separate Python verifier opened validation gold. No correctness feedback returned to agents. `scoring_phase_evidence.json` records phase order; separate-process `fit_b.recompute` agrees with the unchanged scorer. Frozen hashes are rechecked after scoring, including all recorded original v1 artifacts. The inference access trace is saved outside immutable run outputs.

`execution_audit.json` and `mechanical_source_checks.csv` establish actual prompt/target projection checks, source identity, unique exact quote matches and separate contexts. They do not establish semantic fit direction, preservation of meaning after minimization, applicability or explanation correctness. No human semantic audit or fourth model judge was performed. Available text need not produce a usable signal. The target is self-reported rented-size fit, not objective ideal size.

The final 150-case test remains **NOT RUN and NOT AUTHORIZED**. Generators: `tools/run_codex_diagnostic_v2.py`, `fit_b_v2/contracts.py`, `fit_b_v2/runtime.py`, this separate scoring program and unchanged `fit_b/score.py` / `fit_b/recompute.py`. English protocol: `docs/diagnostic_six_v2_protocol.md`.
'''
    (output / 'diagnostic_report.md').write_text(text)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--run', type=Path, required=True)
    p.add_argument('--prepared', type=Path, default=ROOT / 'artifacts/prepared-v1')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    score(a.run.resolve(), a.prepared.resolve(), a.out.resolve())
