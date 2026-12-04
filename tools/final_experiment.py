"""Prepare/start/resume/status a frozen final experiment; no gold/scoring route.

Preparation is local data/software work only. The first real execution requires
an explicit operator --authorize-inference flag, never supplied during preparation.
"""
import argparse
import json
import os
from pathlib import Path
import random
import signal
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.codex_case import ReleasedEvidence, permitted_case
from fit_b.codex_support import inspect_local
from fit_b.codex_native import catalog_for_roles, server_settings
from fit_b.deidentify import text_release_errors
from fit_b.evidence import Evidence
from fit_b.runtime import RuntimeFailure
from fit_b_final.store import Ledger, RunLock, atomic_json, Halt
from fit_b_final.runner import CheckpointRunner

CONTROL = ROOT / 'results/final-experiment-preparation-v1'
DEFAULT_RUN = ROOT / 'runs/final-150-v2-frozen-v1'


class NoGold:
    def __init__(self): self.reads = set(); self.blocked = []
    def hook(self, event, args):
        if event != 'open' or not isinstance(args[0], (str, bytes)): return
        path = str(Path(args[0]).resolve())
        name = Path(path).name
        if name == 'gold.csv' or name.endswith('_gold.csv') or '/data/raw/' in path or path.endswith('/private/test.jsonl') or path.endswith('/private/validation.jsonl'):
            self.blocked.append(path); raise PermissionError('No gold/raw/held-out record access in final preparation/runtime')
        self.reads.add(path)


def detect_final_started():
    found = []
    for base in (ROOT / 'runs', ROOT / 'results'):
        for path in base.rglob('*.json'):
            if path.name not in ('freeze.json', 'selection.json', 'experiment.json', 'completion.json', 'provenance.json'): continue
            if '/frozen_sources/' in str(path) or '/source_snapshot/' in str(path): continue
            try: value = read_json(path)
            except (ValueError, OSError): continue
            final = value.get('stage') in ('test', 'final', 'final_test', 'final_test_150', 'final_150') or value.get('split') == 'test' or value.get('experiment_kind') == 'final_test_150'
            if path.name == 'provenance.json': final |= any(str(k).endswith('/test_gold.csv') for k in value.get('inputs', {}))
            if not final: continue
            directory = path.parent
            started = path.name == 'provenance.json' or any((directory / n).exists() for n in
                ('execution_started.json', 'execution_authorization.json', 'scoring_started.json', 'scoring_completed.json'))
            prediction = directory / 'predictions.jsonl'
            started |= prediction.exists() and prediction.stat().st_size > 0
            if started: found.append({'metadata': str(path), 'directory': str(directory), 'status': 'INFERENCE_OR_SCORING_ALREADY_STARTED'})
    return found


def choose(requests, seed=20261125, count=150):
    ordered = sorted(requests, key=lambda c: c['case_ref'])
    if len(ordered) < count or len({c['case_ref'] for c in ordered}) != len(ordered):
        raise ValueError('Insufficient test requests or duplicate opaque references')
    return random.Random(seed).sample(ordered, count)


def check_policy(config):
    old = read_json(ROOT / 'runs/codex-diagnostic-six-v2/freeze.json')['config']
    for key in ('architecture', 'role_prompts', 'data', 'split', 'similarity', 'a2_revision', 'evaluation'):
        if config[key] != old[key]: raise ValueError('V2 policy changed: ' + key)
    for key, value in old['text_branch'].items():
        if key != 'hosted_data_policy_reference' and config['text_branch'][key] != value: raise ValueError('Text evidence/privacy changed')
    for key, value in old['runtime'].items():
        expected = 3000000 if key == 'max_total_tokens' else 1200 if key == 'max_model_calls_total' else value
        if config['runtime'][key] != expected: raise ValueError('Model or runtime policy changed: ' + key)
    for key in ('reasoning_effort', 'text_release_policy', 'per_case_role_turn_limit'):
        if config['native_codex'][key] != old['native_codex'][key]: raise ValueError('Native v2 setting changed')
    if config['native_codex']['maximum_real_cases'] != 150 or config['native_codex']['maximum_role_turns'] != 900:
        raise ValueError('Final scope/cap mismatch')
    for path, expected in read_json(ROOT / 'runs/codex-diagnostic-six-v2/freeze.json')['source_sha256'].items():
        if file_hash(path) != expected: raise ValueError('V2 pilot source/prompt/schema changed')


def pilot_inventory():
    hashes = {}
    for directory in (ROOT / 'runs').iterdir():
        if directory.is_dir() and directory.name.startswith(('codex-',)):
            for path in directory.rglob('*'):
                if path.is_file() and path.name != 'gold.csv' and not path.name.endswith('_gold.csv'): hashes[str(path)] = file_hash(path)
    for name in ('codex-diagnostic-six-v1', 'codex-diagnostic-six-v2', 'codex-diagnostic-six-v2-control',
                 'codex-diagnostic-six', 'codex-onecase', 'codex-diagnostic-diagnosis-v1', 'v2-readonly-preflight-v1'):
        for path in (ROOT / 'results' / name).rglob('*'):
            if path.is_file() and path.name != 'gold.csv' and not path.name.endswith('_gold.csv'): hashes[str(path)] = file_hash(path)
    return hashes


def verify_hashes(values):
    for name, expected in values.items():
        if file_hash(name) != expected: raise Halt('Frozen input/source/pilot changed: ' + name)


class FrozenEvidence:
    def __init__(self, directory): self.directory = directory
    def get_similarity_bundle(self, case): return read_json(self.directory / 'similarity_bundle.json')
    def get_text_bundle(self, case): return read_json(self.directory / 'text_bundle.json')


def prepare(config, prepared, run):
    started = detect_final_started()
    if started: raise Halt('An existing final experiment has started; preserve it: ' + canonical(started))
    if run.exists(): raise ValueError('Frozen experiment directory exists; never overwrite/reselect')
    check_policy(config)
    checks = read_json(CONTROL / 'software_checks.json')
    if not checks['passed']: raise ValueError('Final software checks must pass')
    verify_hashes(checks['tested_source_sha256'])
    preserved = pilot_inventory()
    manifest = read_json(prepared / 'manifest.json')
    for relative in ('test_requests.jsonl', 'private/train.jsonl'):
        if file_hash(prepared / relative) != manifest['files'][relative]: raise Halt('Prepared permitted source changed')
    requests = read_jsonl(prepared / 'test_requests.jsonl')
    selected = choose(requests)
    info = inspect_local()
    if info['authentication_type'] != 'chatgpt': raise Halt('Existing ChatGPT sign-in not available; no API fallback')
    pilot = read_json(ROOT / 'runs/codex-diagnostic-six-v2/freeze.json')
    if info['cli_version'] != pilot['cli_version']: raise Halt('CLI changed since validated v2')
    catalog = catalog_for_roles()
    run.mkdir(parents=True); private = private_dir(run / 'private')
    schedule = [{'case_ref': c['case_ref']} for c in selected]
    write_csv(run / 'scheduled.csv', schedule)
    atomic_json(run / 'selection.json', {'stage': 'final_test_150', 'split': 'test', 'seed': 20261125,
        'population': len(requests), 'scheduled': 150, 'method': 'Uniform random.sample from sorted opaque references without replacement',
        'selected_case_refs': [c['case_ref'] for c in selected], 'uses_gold': False,
        'filters_for_evidence_or_labels': False, 'test_request_source_sha256': file_hash(prepared / 'test_requests.jsonl')})
    ordinary = Evidence(read_jsonl(prepared / 'private/train.jsonl'), manifest['training_scales'], config)
    release = ReleasedEvidence(ordinary)
    plans, baselines = [], []
    for number, source in enumerate(selected, 1):
        ref = source['case_ref']; directory = private_dir(run / 'inputs' / ref)
        plan = {'case_ref': ref, 'order': number, 'blocked_input': False}
        try:
            case = permitted_case(source)
            a1 = release.get_similarity_bundle(case); a2 = release.get_text_bundle(case)
            if text_release_errors(a2): raise RuntimeFailure('Existing de-identification gate failed')
            atomic_json(directory / 'request.json', case)
            atomic_json(directory / 'similarity_bundle.json', a1)
            atomic_json(directory / 'text_bundle.json', a2)
        except Exception as exc:
            plan.update({'blocked_input': True, 'reason': str(exc) if isinstance(exc, RuntimeFailure) else type(exc).__name__})
        plans.append(plan)
        baselines.append({'case_ref': ref, **ordinary.baselines(source)})
    write_jsonl(run / 'case_plan.jsonl', plans)
    write_csv(run / 'baselines.csv', baselines)
    atomic_json(private / 'deidentification_audit.json', {'policy': config['native_codex']['text_release_policy'],
        'records': release.audit, 'limitation': 'Lexical minimization, not formal anonymity or semantic validation'})
    source_paths = list((ROOT / 'fit_b').glob('*.py')) + list((ROOT / 'fit_b_v2').glob('*.py')) + list((ROOT / 'fit_b_final').glob('*.py'))
    source_paths += [ROOT / p for p in ('tools/final_experiment.py', 'tools/score_final_experiment.py',
        'tools/check_final_software.py', 'tests/test_final_experiment.py', 'config/project_B.final-150-v1.json',
        'docs/final_150_protocol.md', 'docs/final_experiment_preparation_authorization.json',
        'schemas/A1.json', 'schemas/A2.json', 'schemas/A3.json', 'schemas/v2/A2.json')]
    source_paths += [resolve(p) for p in config['role_prompts'].values()]
    frozen = private_dir(private / 'frozen_sources')
    for path in source_paths:
        target = frozen / path.relative_to(ROOT); target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(path.read_bytes())
    atomic_json(frozen / 'configuration.json', config)
    atomic_json(run / 'software_gate.json', checks)
    settings = {k: v for k, v in server_settings(Path('/unused-catalog.json')).items() if k != 'model_catalog_json'}
    atomic_json(run / 'experiment.json', {'experiment_kind': 'final_test_150', 'state': 'PREPARED_NOT_STARTED',
        'student_preparation_only': True, 'runtime_agents_called': False, 'gold_read_or_scored': False,
        'model_id': config['runtime']['model_id'], 'reasoning_effort': config['native_codex']['reasoning_effort'],
        'cli_version': info['cli_version'], 'catalog_sha256': digest(catalog), 'native_settings': settings,
        'created_at': now(), 'blocked_inputs': sum(p['blocked_input'] for p in plans)})
    input_hashes = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file()}
    atomic_json(run / 'freeze.json', {'stage': 'final_test_150', 'config': config, 'created_at': now(),
        'config_sha256': digest(config), 'source_sha256': {str(p): file_hash(p) for p in source_paths},
        'input_sha256': input_hashes, 'pilot_sha256': preserved, 'prepared_manifest_sha256': file_hash(prepared / 'manifest.json'),
        'permitted_data_sha256': {str(prepared / r): file_hash(prepared / r) for r in ('test_requests.jsonl', 'private/train.jsonl')},
        'inference_authorized': False, 'scoring_authorized': False, 'gold_read': False})
    verify_hashes(preserved)
    print(canonical({'prepared': 150, 'population': len(requests), 'seed': 20261125,
        'blocked_inputs_retained': sum(p['blocked_input'] for p in plans), 'inference_calls': 0, 'scoring_calls': 0}))


def verify_frozen(run):
    freeze = read_json(run / 'freeze.json')
    if digest(freeze['config']) != freeze['config_sha256']: raise Halt('Configuration receipt mismatch')
    for group in ('source_sha256', 'input_sha256', 'pilot_sha256', 'permitted_data_sha256'): verify_hashes(freeze[group])
    rows = read_csv(run / 'scheduled.csv')
    selection = read_json(run / 'selection.json')
    if len(rows) != 150 or len({r['case_ref'] for r in rows}) != 150 or [r['case_ref'] for r in rows] != selection['selected_case_refs']:
        raise Halt('Frozen schedule changed')
    return freeze


def status(run):
    state = read_json(run / 'experiment.json')
    checkpoints = list((run / 'cases').glob('*/case_checkpoint.json')) if (run / 'cases').exists() else []
    result = {'experiment': str(run), 'state': state['state'], 'scheduled': 150,
              'completed_case_checkpoints': len(checkpoints), 'inference_started': (run / 'execution_started.json').exists(),
              'outputs_frozen': (run / 'outputs_frozen.json').exists(), 'scoring_started': (run / 'scoring_started.json').exists()}
    if (run / 'runtime_status.json').exists(): result['state'] = read_json(run / 'runtime_status.json')['state']
    if (run / 'usage.sqlite3').exists():
        import sqlite3
        with sqlite3.connect('file:' + str(run / 'usage.sqlite3') + '?mode=ro', uri=True) as db:
            meta = dict(db.execute('SELECT key,value FROM meta'))
        result['cumulative_observed_tokens'] = int(meta['tokens']); result['cumulative_observed_updates'] = int(meta['updates']); result['halt'] = meta['halt']
    else: result.update({'cumulative_observed_tokens': 0, 'cumulative_observed_updates': 0, 'halt': ''})
    return result


def save_predictions(run, schedule):
    predictions = []
    for row in schedule:
        path = run / 'cases' / row['case_ref'] / 'case_checkpoint.json'
        if path.exists():
            item = read_json(path)
            if digest(item['result']) != item['result_sha256']: raise Halt('Case checkpoint hash mismatch')
            predictions.append(item['result'])
    temporary = run / 'predictions.jsonl.tmp'
    write_jsonl(temporary, predictions); os.replace(temporary, run / 'predictions.jsonl')
    write_csv(run / 'predictions.csv', [{k: r.get(k) for k in ('case_ref', 'status', 'predicted_fit')} for r in predictions])
    return predictions


def freeze_outputs(run, schedule, ledger):
    predictions = save_predictions(run, schedule)
    if len(predictions) != 150: raise Halt('All 150 scheduled outcomes, including errors, must be recorded')
    verify_frozen(run)
    atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
    atomic_json(run / 'completion.json', {'stage': 'final_test_150', 'scheduled': 150, 'completed_at': now(),
        'answered': sum(r['status'] == 'answered' for r in predictions), 'abstained': sum(r['status'] == 'abstained' for r in predictions),
        'errors': sum(r['status'] == 'error' for r in predictions), 'gold_read': False})
    # Do not hash mutable lock / SQLite journal sidecars. Exported cumulative
    # usage is immutable in the receipt; ledger itself must match it on review.
    hashes = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file()
              and p.name not in ('outputs_frozen.json', '.execution.lock', 'usage.sqlite3', 'usage.sqlite3-journal')}
    atomic_json(run / 'outputs_frozen.json', {'phase': 'ALL_150_OUTPUTS_FROZEN_BEFORE_GOLD',
        'scheduled': 150, 'frozen_at': now(), 'no_further_model_calls': True, 'files_sha256': hashes})


def execute(run, authorize=False, backend_factory=None, verify=True):
    if (run / 'outputs_frozen.json').exists() or (run / 'scoring_started.json').exists(): raise Halt('Experiment already frozen/scoring started; no inference')
    freeze = verify_frozen(run) if verify else read_json(run / 'freeze.json')
    config = freeze['config']
    auth = run / 'execution_authorization.json'
    if not auth.exists() and not authorize: raise Halt('Preparation does not authorize inference; operator must explicitly use --authorize-inference')
    if backend_factory is None:
        info = inspect_local(); model = read_json(run / 'experiment.json')
        settings = {k: v for k, v in server_settings(Path('/unused-catalog.json')).items() if k != 'model_catalog_json'}
        if info['authentication_type'] != 'chatgpt' or info['cli_version'] != model['cli_version'] or digest(catalog_for_roles()) != model['catalog_sha256'] or settings != model['native_settings']:
            raise Halt('Frozen native authentication/version/catalog/settings changed')
        from fit_b_final.native import FinalBackend
        backend_factory = FinalBackend
    with RunLock(run / '.execution.lock'):
        if not auth.exists():
            atomic_json(auth, {'authority': 'student_operator_explicit_execution', 'flag': '--authorize-inference',
                'case_refs_sha256': digest(read_csv(run / 'scheduled.csv')), 'freeze_sha256': file_hash(run / 'freeze.json'),
                'deidentified_inputs_only': True, 'api_key_fallback': False, 'professor_exception_established': False,
                'authorized_at': now(), 'scoring_authorized': False})
            atomic_json(run / 'execution_started.json', {'stage': 'final_test_150', 'started_at': now()})
        elif read_json(auth)['freeze_sha256'] != file_hash(run / 'freeze.json'): raise Halt('Execution authorization refers to another freeze')
        ledger = Ledger(run / 'usage.sqlite3', config); ledger.replay_journals(run); ledger.reconcile_orphans()
        if ledger.snapshot()['halt'] == 'UNRECONCILED_INFLIGHT_USAGE': raise Halt('In-flight usage is uncertain; preserve checkpoints and reconcile externally; do not resend')
        paused = [False]
        def request_pause(*args): paused[0] = True
        previous_handlers = {}
        if __import__('threading').current_thread() is __import__('threading').main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM): previous_handlers[sig] = signal.signal(sig, request_pause)
        schedule = read_csv(run / 'scheduled.csv'); plans = read_jsonl(run / 'case_plan.jsonl')
        if [p['case_ref'] for p in plans] != [r['case_ref'] for r in schedule]: raise Halt('Plan differs from frozen schedule')
        save_predictions(run, schedule)  # verify all completed case hashes before further dispatch
        try:
            for plan in plans:
                ref = plan['case_ref']; case_dir = run / 'cases' / ref; checkpoint = case_dir / 'case_checkpoint.json'
                if checkpoint.exists(): continue
                if paused[0]: break
                halt = ledger.snapshot()['halt']
                if halt == 'UNRECONCILED_INFLIGHT_USAGE' or halt == 'CHECKPOINT_INTEGRITY': break
                if halt or ledger.snapshot()['observed_tokens'] >= config['runtime']['max_total_tokens']:
                    result = {'case_ref': ref, 'status': 'error', 'predicted_fit': None, 'evidence_refs': [], 'branch_failures': {}, 'error_category': 'budget_blocked', 'error': halt or 'Monitored experiment token budget exhausted'}
                elif plan['blocked_input']:
                    result = {'case_ref': ref, 'status': 'error', 'predicted_fit': None, 'evidence_refs': [], 'branch_failures': {}, 'error_category': 'blocked_input', 'error': plan['reason']}
                else:
                    source = run / 'inputs' / ref
                    runner = CheckpointRunner(config, FrozenEvidence(source), case_dir, ledger, backend_factory, lambda: paused[0])
                    result = runner.run_case(read_json(source / 'request.json'))
                if paused[0] or ledger.snapshot()['halt'] in ('UNRECONCILED_INFLIGHT_USAGE', 'CHECKPOINT_INTEGRITY'): break
                atomic_json(checkpoint, {'case_ref': ref, 'result': result, 'result_sha256': digest(result)})
                predictions = save_predictions(run, schedule)
                atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
                print(canonical({'completed_cases': len(predictions), 'scheduled': 150, 'case_ref': ref,
                    'status': result['status'], 'observed_tokens': ledger.snapshot()['observed_tokens']}), flush=True)
            predictions = save_predictions(run, schedule)
            atomic_json(run / 'runtime_status.json', {'state': 'COMPLETED' if len(predictions) == 150 else 'PAUSED',
                'completed_cases': len(predictions), 'usage': ledger.snapshot(), 'updated_at': now()})
            if len(predictions) == 150: freeze_outputs(run, schedule, ledger)
        finally:
            atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
            for sig, handler in previous_handlers.items(): signal.signal(sig, handler)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['prepare', 'run', 'resume', 'status'])
    p.add_argument('--run', type=Path, default=DEFAULT_RUN)
    p.add_argument('--prepared', type=Path, default=ROOT / 'artifacts/prepared-v1')
    p.add_argument('--config', type=Path, default=ROOT / 'config/project_B.final-150-v1.json')
    p.add_argument('--authorize-inference', action='store_true')
    args = p.parse_args(); run = args.run.resolve()
    guard = NoGold(); sys.addaudithook(guard.hook)
    try:
        if args.command == 'prepare': prepare(load_config(args.config), args.prepared.resolve(), run)
        elif args.command == 'status': print(canonical(status(run)))
        else: execute(run, args.authorize_inference)
    finally:
        atomic_json(CONTROL / ('access_' + args.command + '.json'), {'read_paths': sorted(guard.reads), 'blocked_attempts': guard.blocked,
            'gold_reads': 0, 'command': args.command})
