"""Read-only post-score consistency checks; writes only the delivery manifest.

No inference, raw records, gold CSV, private held-out records or credentials read.
"""
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/codex-diagnostic-six-v1'
OUT = ROOT / 'results/codex-diagnostic-six-v1'


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    frozen = read(RUN / 'outputs_frozen.json')
    pre = read(RUN / 'freeze.json')
    checked = {}
    for group, hashes in [('outputs', frozen['files_sha256']),
                          ('sources', pre['source_sha256']),
                          ('inputs', pre['input_sha256']),
                          ('previous_case', pre['previous_case_sha256'])]:
        for name, expected in hashes.items():
            assert digest(Path(name)) == expected, (group, name)
        checked[group] = len(hashes)
    scoring = read(RUN / 'scoring_started.json')
    assert datetime.fromisoformat(frozen['frozen_at']) < datetime.fromisoformat(scoring['started_at'])
    assert digest(RUN / 'outputs_frozen.json') == scoring['outputs_frozen_sha256']
    assert scoring['model_calls_allowed'] is False
    assert frozen['gold_read_during_inference'] is False
    selection = read(RUN / 'selection.json')
    selected = selection['scheduled_cases']
    assert len({r['case_ref'] for r in selected}) == 6
    assert Counter(r['diagnostic_stratum'] for r in selected) == {'both': 4, 'A2_retrieval_only': 2}
    assert selection['excluded_previous_case'] not in {r['case_ref'] for r in selected}
    assert selection['uses_gold'] is False and selection['test_cases'] == 0
    # Check partition membership against the saved label-free audit.
    with (ROOT / 'results/validation-coverage-v1/case_coverage.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    assert {r['case_ref'] for r in selected} <= {r['case_ref'] for r in rows}
    metrics = read(OUT / 'metrics.json')
    recomputed = read(OUT / 'recomputed_separate_process.json')
    for key in ['scheduled', 'correct', 'full_sample_accuracy', 'full_sample_macro_f1',
                'coverage', 'abstention_rate', 'runtime_failure_rate', 'answered_case_accuracy']:
        assert metrics[key] == recomputed[key], key
    assert metrics['scheduled'] == 6
    coverage = read(OUT / 'coverage_assertions.json')
    assert coverage['saved_predictions'] == coverage['gold_covered'] == 6
    completed = read(RUN / 'scoring_completed.json')
    assert completed['model_calls_after_scoring'] == 0
    assert completed['metrics_sha256'] == digest(OUT / 'metrics.json')
    audit = read(ROOT / 'results/codex-diagnostic-six-execution-v1/execution_audit.json')
    assert audit['mechanical_audit_passed'] and audit['previous_case_unchanged']
    paths = [p for p in OUT.iterdir() if p.is_file() and p.name != 'delivery_manifest.json']
    paths += list((ROOT / 'results/codex-diagnostic-six-execution-v1').glob('*'))
    paths += [ROOT / n for n in ['README.md', 'verification.md', 'mistakes.md', 'plan.md',
              'tools/finalize_diagnostic_delivery.py']]
    payload = {
        'created_at': datetime.now(timezone.utc).isoformat(),
        'status': 'SIX_CASE_DIAGNOSTIC_COMPLETE_NO_FURTHER_INFERENCE',
        'frozen_hash_groups_verified': checked,
        'all_six_retained': True,
        'output_freeze_precedes_gold_scoring': True,
        'previous_case_and_authorization_unchanged': True,
        'separate_metric_recomputation_matches': True,
        'student_authorization_only': True,
        'professor_exception_established': False,
        'semantic_review_performed': False,
        'final_150_case_test_run': False,
        'model_calls_by_this_script': 0,
        'generating_script': 'tools/finalize_diagnostic_delivery.py',
        'files_sha256': {str(p.relative_to(ROOT)): digest(p) for p in sorted(paths) if p.is_file()},
    }
    (OUT / 'delivery_manifest.json').write_text(json.dumps(payload, indent=2) + '\n')
    print(json.dumps({k: v for k, v in payload.items() if k != 'files_sha256'}, indent=2))


if __name__ == '__main__':
    main()
