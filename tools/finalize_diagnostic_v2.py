"""Post-score delivery checks only. No models, retries or artifact rewriting."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from datetime import datetime


def check_hashes(hashes):
    for name, expected in hashes.items():
        if file_hash(resolve(name)) != expected:
            raise ValueError('Artifact changed: ' + name)
    return len(hashes)


def main():
    run = ROOT / 'runs/codex-diagnostic-six-v2'
    out = ROOT / 'results/codex-diagnostic-six-v2'
    destination = out / 'delivery_manifest.json'
    if destination.exists():
        raise ValueError('Delivery receipt already exists')
    freeze = read_json(run / 'freeze.json')
    output_freeze = read_json(run / 'outputs_frozen.json')
    counts = {group: check_hashes(freeze[group]) for group in ('source_sha256', 'input_sha256', 'previous_case_sha256')}
    counts['v2_outputs'] = check_hashes(output_freeze['files_sha256'])
    # Verify older delivery inventories too, including hashes of old gold copies
    # only in this post-score trusted process, never in runtime/model selection.
    for name in ('results/codex-diagnostic-six-v1/delivery_manifest.json',
                 'results/codex-diagnostic-diagnosis-v1/diagnosis_manifest.json'):
        counts[name] = check_hashes(read_json(ROOT / name)['files_sha256'])
    start = read_json(run / 'scoring_started.json')
    if datetime.fromisoformat(output_freeze['frozen_at']) >= datetime.fromisoformat(start['started_at']):
        raise ValueError('Scoring preceded complete output freeze')
    for name in ('scheduled.csv', 'selection.json', 'baselines.csv'):
        if file_hash(run / name) != file_hash(ROOT / 'runs/codex-diagnostic-six-v1' / name):
            raise ValueError('V1 selection/baseline changed')
    rows = read_csv(run / 'scheduled.csv')
    if len(rows) != 6 or len(read_jsonl(run / 'predictions.jsonl')) != 6:
        raise ValueError('Incomplete six-case manifest')
    reuse = []
    for row in rows:
        private = run / 'cases' / row['case_ref'] / 'private'
        rp = private / (row['case_ref'] + '_A1_reuse_receipt.json')
        if rp.exists():
            receipt = read_json(rp)
            assert receipt['new_model_calls'] == 0
            assert receipt['expected_fingerprint'] == receipt['actual_fingerprint']
            reuse.append(receipt['original_context_id'])
        assert not list(private.glob('*A1_native*_metadata.json'))
    assert len(reuse) == 6
    completed = read_json(run / 'scoring_completed.json')
    assert completed['model_calls_after_scoring'] == 0
    assert completed['metrics_sha256'] == file_hash(out / 'metrics.json')
    control = ROOT / 'results/codex-diagnostic-six-v2-control'
    for phase in ('prepare', 'predict'):
        trace = read_json(control / ('access_' + phase + '.json'))
        assert trace['gold_reads'] == 0 and not trace['forbidden_attempts']
    summary = read_json(out / 'v1_v2_summary.json')
    files = [p for p in out.rglob('*') if p.is_file()]
    files += [p for p in control.rglob('*') if p.is_file()]
    files += [Path(__file__).resolve()]
    result = {'status': 'AUTHORIZED_SAME_SIX_V2_RERUN_COMPLETE', 'created_at': now(),
        'verified_hash_counts': counts, 'all_v1_artifacts_and_scores_unchanged': True,
        'same_six_in_same_order': True, 'A1_exact_reuse': 6,
        'all_v2_outputs_frozen_before_gold_scoring': True,
        'gold_reads_in_runtime': 0, 'correctness_feedback_to_agents': False,
        'semantic_correctness_verified': False, 'student_authorization_only': True,
        'professor_exception_established': False, 'final_test_run': False,
        'v2_new_observed_tokens': summary['v2_new_observed_tokens'],
        'v2_new_role_attempts': summary['v2_new_role_attempts'],
        'files_sha256': {str(p.relative_to(ROOT)): file_hash(p) for p in sorted(files)}}
    write_json(destination, result)
    print(canonical({k: v for k, v in result.items() if k != 'files_sha256'}))


if __name__ == '__main__': main()
