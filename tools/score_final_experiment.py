"""Separately authorized post-freeze scoring; never imported by runtime agents."""
import argparse
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.score import score_files, compare_numbers
from fit_b_final.store import atomic_json, RunLock


def verify_outputs(run):
    receipt = read_json(run / 'outputs_frozen.json')
    if receipt.get('phase') != 'ALL_150_OUTPUTS_FROZEN_BEFORE_GOLD' or receipt.get('scheduled') != 150 or not receipt.get('no_further_model_calls'):
        raise ValueError('All 150 scheduled outcomes must be frozen before any test-gold access')
    for path, sha in receipt['files_sha256'].items():
        if file_hash(path) != sha: raise ValueError('Frozen final output/input changed')
    schedule = read_csv(run / 'scheduled.csv'); predictions = read_jsonl(run / 'predictions.jsonl')
    if len(schedule) != 150 or len(predictions) != 150 or len({p['case_ref'] for p in predictions}) != 150 or {p['case_ref'] for p in predictions} != {p['case_ref'] for p in schedule}:
        raise ValueError('All 150 cases, including abstentions/errors, must remain in scoring')
    return receipt


def score(run, prepared, output, authorize):
    if not authorize: raise ValueError('Separate explicit --authorize-scoring required; preparation does not authorize scoring')
    if output.exists() or (run / 'scoring_started.json').exists(): raise ValueError('Existing scoring must be preserved')
    with RunLock(run / '.execution.lock'):
        receipt = verify_outputs(run)
        freeze = read_json(run / 'freeze.json')
        for group in ('source_sha256', 'pilot_sha256'):
            for path, sha in freeze[group].items():
                if file_hash(path) != sha: raise ValueError('Frozen source or pilot changed')
        manifest = read_json(prepared / 'manifest.json')
        if file_hash(prepared / 'manifest.json') != freeze['prepared_manifest_sha256']: raise ValueError('Prepared manifest differs')
        atomic_json(run / 'scoring_started.json', {'phase': 'SCORING_AFTER_ALL_150_FROZEN', 'started_at': now(),
            'operator_authorized_scoring': True, 'output_freeze_sha256': file_hash(run / 'outputs_frozen.json'), 'model_calls_allowed': False})
        gold = prepared / 'private/test_gold.csv'
        if file_hash(gold) != manifest['files']['private/test_gold.csv']: raise ValueError('Test-gold file integrity failure')
        result = score_files(run / 'scheduled.csv', run / 'predictions.csv', gold, output,
                             run / 'baselines.csv', run / 'predictions.jsonl')
        child = subprocess.run([sys.executable, '-m', 'fit_b.recompute', str(output / 'scheduled.csv'),
            str(output / 'predictions.csv'), str(output / 'gold.csv'), str(output / 'recomputed_separate_process.json')],
            cwd=ROOT, capture_output=True, text=True, timeout=30)
        if child.returncode or not compare_numbers(result, read_json(output / 'recomputed_separate_process.json')):
            raise ValueError('Separate computational recomputation disagrees')
        atomic_json(output / 'phase_evidence.json', {'all_150_frozen_before_test_gold': True,
            'frozen_at': receipt['frozen_at'], 'correctness_feedback_to_agents': False, 'semantic_verification': False})
        atomic_json(run / 'scoring_completed.json', {'completed_at': now(), 'metrics_sha256': file_hash(output / 'metrics.json'),
            'model_calls_after_scoring': 0})
        verify_outputs(run)


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--run', type=Path, required=True)
    p.add_argument('--prepared', type=Path, default=ROOT / 'artifacts/prepared-v1')
    p.add_argument('--out', type=Path, required=True); p.add_argument('--authorize-scoring', action='store_true')
    a = p.parse_args(); score(a.run.resolve(), a.prepared.resolve(), a.out.resolve(), a.authorize_scoring)
