"""Prepare/execute the explicitly authorized recovery-only continuation.

No gold/scoring route. Original frozen inference config and implementation remain
unchanged. The original ledger is never opened writable or recovery-cleared.
"""
import argparse
import fcntl
import json
from pathlib import Path
import shutil
import signal
import sqlite3
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b_final.store import atomic_json, RunLock, Halt
from fit_b_final.runner import CheckpointRunner
from fit_b_continuation.ledger import ContinuationLedger
from fit_b.codex_support import inspect_local
from fit_b.codex_native import catalog_for_roles, server_settings
from tools.final_experiment import NoGold, verify_frozen, verify_hashes, FrozenEvidence, save_predictions

PARENT = ROOT / 'runs/final-150-v2-frozen-v1'
DEFAULT = ROOT / 'runs/final-150-v2-continuation-v1'
CONTROL = ROOT / 'results/final-continuation-preparation-v1'
FAILED_REF = 'case_ef37c2cb5d5c8e1d4a47d758'


class ParentReadLock:
    def __init__(self, parent): self.parent = parent
    def __enter__(self):
        self.file = (self.parent / '.execution.lock').open('r')
        try: fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.file.close(); raise Halt('Original experiment process owns the lock') from None
        return self
    def __exit__(self, *args): self.file.close()


def guard_original(event, args):
    if event == 'sqlite3.connect':
        name = str(args[0])
        if str(PARENT) in name and not ('mode=ro' in name and name.startswith('file:')):
            raise PermissionError('Original ledger may only be opened read-only')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        import os
        path = Path(args[0]).resolve()
        if path.is_relative_to(PARENT) and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise PermissionError('Original experiment is preserved read-only')


def inventory(directory): return {str(p): file_hash(p) for p in directory.rglob('*') if p.is_file()}


def parent_state(parent):
    with sqlite3.connect('file:' + str(parent / 'usage.sqlite3') + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row; db.execute('BEGIN')
        meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
        rows = [dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY rowid')]
    return meta, rows


def prepare(parent, run):
    if run.exists(): raise Halt('Continuation version exists; do not replace or reseed it')
    checks = read_json(CONTROL / 'software_checks.json')
    if not checks['passed']: raise Halt('Software-only continuation checks must pass first')
    verify_hashes(checks['tested_source_sha256'])
    auth_path = ROOT / 'docs/student_final_recovery_amendment_v1.json'; auth = read_json(auth_path)
    if auth['authority'] != 'student' or auth['gold_read_or_scoring_authorized'] or not auth['preserve_all_150_cases']:
        raise Halt('Wrong recovery authorization scope')
    precheck = read_json(CONTROL / 'process_precheck.json')
    if precheck['original_runner_or_continuation_processes'] or not precheck['original_execution_lock_available']:
        raise Halt('Duplicate process/lock precheck failed')
    with ParentReadLock(parent):
        original = verify_frozen(parent); meta, attempts = parent_state(parent)
        # The previous read-only audit mechanically revalidated all 158 saved
        # roles. Bind to those exact bytes rather than merely trusting today's
        # self-declared checkpoint digest.
        recovery_proof = read_json(ROOT / 'results/final-recovery-readonly-v1/readonly_preservation.json')
        verify_hashes(recovery_proof['experiment_file_sha256'])
        unknown = [r for r in attempts if r['state'] == 'INTERRUPTED_UNKNOWN_USAGE']
        if meta['halt'] != 'UNRECONCILED_INFLIGHT_USAGE' or len(unknown) != 1 or unknown[0]['case_ref'] != FAILED_REF or unknown[0]['role'] != 'A3':
            raise Halt('Parent state changed; reassess original recovery requirements before amendment')
        u = unknown[0]; failed_root = parent / 'cases' / FAILED_REF / 'attempts/A3/1'
        if any((failed_root / n).exists() for n in ('transport_completion.json', 'usage.live.jsonl', 'model_response.json')):
            raise Halt('Potential new reconciliation evidence exists; inspect before proceeding')
        schedule = read_csv(parent / 'scheduled.csv')
        if len(schedule) != 150 or schedule[52]['case_ref'] != FAILED_REF: raise Halt('Original schedule or case 53 changed')
        completed = [r for r in schedule if (parent / 'cases' / r['case_ref'] / 'case_checkpoint.json').exists()]
        if [r['case_ref'] for r in completed] != [r['case_ref'] for r in schedule[:52]]:
            raise Halt('Expected original 52 completed cases; no silent protocol adaptation')
        parent_hashes = inventory(parent)
        run.mkdir(parents=True); private_dir(run / 'private')
        for name in ('scheduled.csv', 'selection.json', 'baselines.csv', 'case_plan.jsonl'):
            shutil.copy2(parent / name, run / name)
        shutil.copytree(parent / 'inputs', run / 'inputs')
        carried = []
        for refrow in schedule[:53]:
            ref = refrow['case_ref']; src = parent / 'cases' / ref
            for role in ('A1', 'A2', 'A3'):
                accepted = src / 'checkpoints' / role / 'accepted.json'
                if accepted.exists():
                    cached = read_json(accepted)
                    if digest(cached['output']) != cached['output_sha256']: raise Halt('Original completed output digest mismatch')
                    carried.append({'case_ref': ref, 'role': role, 'original_checkpoint': str(accepted),
                        'original_checkpoint_sha256': file_hash(accepted), 'original_attempt_root': cached['attempt_root'],
                        'original_raw_response_sha256': cached['raw_response_sha256'], 'reused_without_new_model_call': True})
            if ref != FAILED_REF:
                dest = run / 'cases' / ref; dest.mkdir(parents=True)
                shutil.copy2(src / 'case_checkpoint.json', dest / 'case_checkpoint.json')
        if len(carried) != 158: raise Halt('All 158 valid original roles must remain referenced')
        failure = {'case_ref': FAILED_REF, 'status': 'error', 'predicted_fit': None, 'evidence_refs': [],
            'branch_failures': {'A3': 'Original usageLimitExceeded; consumption unknown; no retry under recovery amendment'},
            'error_category': 'technical_execution_failure_unknown_consumption',
            'error': 'Case 53 retained as technical failure under explicit recovery-only amendment; original A3 never repeated',
            'original_valid_A1_A2_preserved': True, 'unknown_actual_A3_consumption': None,
            'original_interrupted_attempt_id': u['id'], 'recovery_amendment': 'student-final-recovery-only-continuation-1'}
        atomic_json(run / 'cases' / FAILED_REF / 'case_checkpoint.json', {'case_ref': FAILED_REF,
            'result': failure, 'result_sha256': digest(failure)})
        atomic_json(run / 'carried_valid_outputs.json', carried)
        seed = {'original_run': str(parent), 'original_ledger_sha256': file_hash(parent / 'usage.sqlite3'),
            'known_tokens': int(meta['tokens']), 'known_updates': int(meta['updates']), 'original_attempts': attempts,
            'original_halt': meta['halt'], 'unknown_attempt_id': u['id'], 'unknown_reason': u['error'],
            'unknown_actual_tokens': None, 'unknown_is_not_zero': True,
            'remaining_case_refs': [r['case_ref'] for r in schedule[53:]], 'carried_terminal_case_refs': [r['case_ref'] for r in schedule[:53]]}
        if sum(r['tokens'] for r in attempts) != seed['known_tokens']: raise Halt('Known parent usage does not reconcile')
        atomic_json(run / 'carried_usage_seed.json', seed)
        atomic_json(run / 'recovery_amendment.json', {'version': 1, 'authority': 'student',
            'authorization_sha256': file_hash(auth_path), 'parent_run': str(parent), 'parent_freeze_sha256': file_hash(parent / 'freeze.json'),
            'parent_block_not_cleared': True, 'interrupted_call_not_repeated': True,
            'case_53_status': 'technical_error_in_full_150_denominator', 'new_case_refs': seed['remaining_case_refs'],
            'scientific_inference_config_unchanged': True, 'unknown_actual_consumption': None,
            'deviation': 'Continue only unstarted cases despite an explicitly retained historical unknown; original recovery block stays intact',
            'another_unresolved_condition': 'Stop without another automatic amendment/repetition', 'gold_or_scoring_authorized': False})
        original_identity = read_json(parent / 'experiment.json')
        atomic_json(run / 'experiment.json', original_identity | {'state': 'CONTINUATION_PREPARED_NOT_STARTED',
            'experiment_kind': 'final_test_150', 'parent_run': str(parent), 'recovery_only_version': 1})
        sources = [ROOT / p for p in ('fit_b_continuation/__init__.py', 'fit_b_continuation/ledger.py',
            'tools/final_continuation.py', 'tools/check_continuation_software.py', 'tests/test_final_continuation.py',
            'docs/student_final_recovery_amendment_v1.json', 'docs/final_recovery_continuation_protocol_v1.md')]
        source_hashes = original['source_sha256'] | {str(p): file_hash(p) for p in sources}
        frozen = private_dir(run / 'private/frozen_sources')
        for source in sources:
            target = frozen / source.relative_to(ROOT); target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(source, target)
        atomic_json(frozen / 'unchanged_inference_configuration.json', original['config'])
        atomic_json(run / 'software_gate.json', checks)
        initial_inputs = inventory(run)
        atomic_json(run / 'freeze.json', {'stage': 'final_test_150_continuation', 'config': original['config'],
            'config_sha256': original['config_sha256'], 'created_at': now(), 'source_sha256': source_hashes,
            'input_sha256': initial_inputs, 'pilot_sha256': original['pilot_sha256'] | parent_hashes,
            'permitted_data_sha256': original['permitted_data_sha256'], 'prepared_manifest_sha256': original['prepared_manifest_sha256'],
            'parent_run': str(parent), 'parent_artifact_sha256': parent_hashes, 'recovery_only_amendment': True,
            'actual_total_tokens_exact': None, 'scoring_authorized': False})
        ledger = ContinuationLedger(run / 'usage.sqlite3', original['config'], seed)
        atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
        save_predictions(run, schedule)
        verify_hashes(parent_hashes)
        print(canonical({'continuation_prepared': True, 'original_block_preserved': True, 'carried_completed_cases': 52,
            'case_53_technical_error_retained': True, 'remaining_new_cases': 97, 'known_tokens': seed['known_tokens'],
            'unknown_consumption': 'U_A3_case53_unquantified', 'actual_total_tokens_exact': None, 'new_runtime_calls': 0}))


def finish(run, schedule, ledger):
    predictions = save_predictions(run, schedule)
    if len(predictions) != 150: raise Halt('All 150 cases must remain in output freeze')
    verify_frozen(run)
    atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
    atomic_json(run / 'completion.json', {'stage': 'final_test_150_continuation', 'scheduled': 150, 'completed_at': now(),
        'model_completed_original_cases': 52, 'original_case_53_technical_failure': True,
        'continued_case_refs': ledger.seed['remaining_case_refs'], 'actual_total_tokens_exact': None,
        'known_plus_unknown_usage': ledger.snapshot(), 'gold_read': False})
    hashes = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file() and p.name not in
              ('outputs_frozen.json', '.execution.lock', 'usage.sqlite3', 'usage.sqlite3-journal')}
    atomic_json(run / 'outputs_frozen.json', {'phase': 'ALL_150_OUTPUTS_FROZEN_BEFORE_GOLD', 'scheduled': 150,
        'frozen_at': now(), 'no_further_model_calls': True, 'files_sha256': hashes,
        'unknown_consumption_retained': True, 'actual_total_tokens_exact': None})


def execute(run, backend_factory=None, verify=True):
    if (run / 'outputs_frozen.json').exists() or (run / 'scoring_started.json').exists(): raise Halt('Outputs frozen/scoring started; no inference')
    freeze = verify_frozen(run) if verify else read_json(run / 'freeze.json')
    cfg = freeze['config']; seed = read_json(run / 'carried_usage_seed.json'); parent = Path(seed['original_run'])
    if backend_factory is None:
        info = inspect_local(); identity = read_json(run / 'experiment.json')
        settings = {k: v for k, v in server_settings(Path('/unused-catalog.json')).items() if k != 'model_catalog_json'}
        if info['authentication_type'] != 'chatgpt' or info['cli_version'] != identity['cli_version'] or digest(catalog_for_roles()) != identity['catalog_sha256'] or settings != identity['native_settings']:
            raise Halt('Frozen account/model/CLI/native settings changed')
        from fit_b_final.native import FinalBackend
        backend_factory = FinalBackend
    with ParentReadLock(parent), RunLock(run / '.execution.lock'):
        if verify: verify_hashes(freeze['parent_artifact_sha256'])
        ledger = ContinuationLedger(run / 'usage.sqlite3', cfg, seed)
        ledger.replay_journals(run); ledger.reconcile_orphans()
        if ledger.new_unknown() or ledger.snapshot()['halt'] == 'UNRECONCILED_INFLIGHT_USAGE':
            raise Halt('Another unresolved recovery condition: stop, do not repeat or amend automatically')
        if not (run / 'execution_started.json').exists():
            atomic_json(run / 'execution_started.json', {'started_at': now(), 'authority': 'student_recovery_only_amendment',
                'freeze_sha256': file_hash(run / 'freeze.json'), 'parent_block_stays_unchanged': True,
                'interrupted_A3_case53_never_repeated': True, 'gold_or_scoring_authorized': False})
        paused = [False]; handlers = {}
        def pause(*args): paused[0] = True
        if __import__('threading').current_thread() is __import__('threading').main_thread():
            for sig in (signal.SIGINT, signal.SIGTERM): handlers[sig] = signal.signal(sig, pause)
        schedule = read_csv(run / 'scheduled.csv'); plans = read_jsonl(run / 'case_plan.jsonl')
        if [p['case_ref'] for p in plans] != [p['case_ref'] for p in schedule]: raise Halt('Original schedule changed')
        try:
            for plan in plans:
                ref = plan['case_ref']; directory = run / 'cases' / ref; checkpoint = directory / 'case_checkpoint.json'
                if checkpoint.exists(): continue
                if ref not in ledger.allowed_refs: raise Halt('Carried terminal case must never be executed')
                if paused[0] or ledger.new_unknown() or ledger.snapshot()['halt'] in ('UNRECONCILED_INFLIGHT_USAGE', 'CHECKPOINT_INTEGRITY'): break
                state = ledger.snapshot()
                if state['halt'] or state['observed_tokens'] >= cfg['runtime']['max_total_tokens']:
                    result = {'case_ref': ref, 'status': 'error', 'predicted_fit': None, 'evidence_refs': [],
                        'branch_failures': {}, 'error_category': 'budget_blocked', 'error': state['halt'] or 'Known-token monitored budget exhausted; unknown consumption remains additional'}
                elif plan['blocked_input']:
                    result = {'case_ref': ref, 'status': 'error', 'predicted_fit': None, 'evidence_refs': [],
                        'branch_failures': {}, 'error_category': 'blocked_input', 'error': plan['reason']}
                else:
                    inputs = run / 'inputs' / ref
                    runner = CheckpointRunner(cfg, FrozenEvidence(inputs), directory, ledger, backend_factory, lambda: paused[0])
                    result = runner.run_case(read_json(inputs / 'request.json'))
                if paused[0] or ledger.new_unknown() or ledger.snapshot()['halt'] in ('UNRECONCILED_INFLIGHT_USAGE', 'CHECKPOINT_INTEGRITY'): break
                atomic_json(checkpoint, {'case_ref': ref, 'result': result, 'result_sha256': digest(result)})
                predictions = save_predictions(run, schedule)
                atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
                print(canonical({'accounted_cases': len(predictions), 'of': 150, 'new_cases_completed': len(predictions)-53,
                    'carried_technical_failures': 1, 'known_cumulative_tokens': ledger.snapshot()['observed_tokens'],
                    'unknown_consumption': 'U_A3_case53_unquantified', 'actual_total_tokens_exact': None,
                    'status': result['status']}), flush=True)
            predictions = save_predictions(run, schedule)
            atomic_json(run / 'runtime_status.json', {'state': 'COMPLETED_WITH_HISTORICAL_UNKNOWN' if len(predictions) == 150 else 'PAUSED',
                'accounted_cases': len(predictions), 'pending_cases': 150-len(predictions), 'usage': ledger.snapshot(), 'updated_at': now()})
            if len(predictions) == 150: finish(run, schedule, ledger)
        finally:
            atomic_json(run / 'usage_snapshot.json', ledger.snapshot())
            for sig, previous in handlers.items(): signal.signal(sig, previous)
            if verify: verify_hashes(freeze['parent_artifact_sha256'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('command', choices=['prepare', 'run', 'resume'])
    parser.add_argument('--run', type=Path, default=DEFAULT); parser.add_argument('--parent', type=Path, default=PARENT)
    args = parser.parse_args(); guard = NoGold(); sys.addaudithook(guard.hook); sys.addaudithook(guard_original)
    try:
        if args.command == 'prepare': prepare(args.parent.resolve(), args.run.resolve())
        else: execute(args.run.resolve())
    finally:
        atomic_json(CONTROL / ('access_' + args.command + '.json'), {'read_paths': sorted(guard.reads),
            'forbidden_attempts': guard.blocked, 'gold_reads': 0, 'command': args.command})
