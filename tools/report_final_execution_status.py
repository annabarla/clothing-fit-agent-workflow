"""Read-only final execution status and preservation report; no scoring or models."""
import argparse
from collections import Counter
from pathlib import Path
import sqlite3
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *


def main(run, output):
    if output.exists(): raise ValueError('Use a fresh status report directory')
    # Do not open any gold file even for hashing in this status tool.
    def guard(event, args):
        if event == 'open' and isinstance(args[0], (str, bytes)):
            p = str(args[0]); name = Path(p).name
            if name == 'gold.csv' or name.endswith('_gold.csv') or p.endswith('/private/test.jsonl') or '/data/raw/' in p:
                raise PermissionError('Execution status must not open gold/raw/held-out data')
        if event in ('subprocess.Popen', 'os.system') or event.startswith('socket.'):
            raise PermissionError('Status report only, no agent/provider activity')
    sys.addaudithook(guard)
    schedule = read_csv(run / 'scheduled.csv')
    freeze = read_json(run / 'freeze.json')
    for group in ('source_sha256', 'input_sha256', 'pilot_sha256', 'permitted_data_sha256'):
        for path, sha in freeze[group].items():
            if file_hash(path) != sha: raise ValueError('Frozen artifact/pilot changed: ' + path)
    rows, pending = [], []
    for number, case in enumerate(schedule, 1):
        path = run / 'cases' / case['case_ref'] / 'case_checkpoint.json'
        if not path.exists():
            pending.append(case['case_ref']); continue
        checkpoint = read_json(path)
        if digest(checkpoint['result']) != checkpoint['result_sha256']: raise ValueError('Case checkpoint changed')
        result = checkpoint['result']
        rows.append({'case_number': number, 'case_ref': case['case_ref'], 'status': result['status'],
            'predicted_fit': result.get('predicted_fit'), 'branch_failures': result.get('branch_failures', {}),
            'error_category': result.get('error_category', ''), 'error': result.get('error', '')})
    ledger = run / 'usage.sqlite3'
    with sqlite3.connect('file:' + str(ledger) + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row; db.execute('BEGIN')
        meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
        attempts = [dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY rowid')]
    states = dict(Counter(r['state'] for r in attempts))
    roles = {role: {'attempts': sum(r['role'] == role for r in attempts),
                    'observed_tokens': sum(r['tokens'] for r in attempts if r['role'] == role),
                    'accepted': sum(r['role'] == role and r['state'] == 'ACCEPTED' for r in attempts)}
             for role in ('A1', 'A2', 'A3')}
    if sum(r['tokens'] for r in attempts) != int(meta['tokens']): raise ValueError('Cumulative usage mismatch')
    if sum(r['updates'] for r in attempts) != int(meta['updates']): raise ValueError('Usage update mismatch')
    status_path = run / 'runtime_status.json'
    live = read_json(status_path) if status_path.exists() else {}
    receipt_path = run / 'outputs_frozen.json'
    if receipt_path.exists():
        receipt = read_json(receipt_path)
        for path, sha in receipt['files_sha256'].items():
            if file_hash(path) != sha: raise ValueError('Frozen output changed: ' + path)
    for name in ('scoring_started.json', 'scoring_completed.json'):
        if (run / name).exists(): raise ValueError('Scoring started unexpectedly; preserve it and report')
    access = ROOT / 'results/final-experiment-preparation-v1/access_run.json'
    trace = read_json(access) if access.exists() else None
    if trace and (trace['gold_reads'] or trace['blocked_attempts']): raise ValueError('Unexpected forbidden-read attempt')
    summary = {'reported_at': now(), 'run': str(run), 'scheduled': len(schedule), 'completed': len(rows),
        'pending': len(pending), 'case_status_counts': dict(Counter(r['status'] for r in rows)),
        'cases_with_branch_failures': sum(bool(r['branch_failures']) for r in rows),
        'observed_tokens': int(meta['tokens']), 'token_budget': freeze['config']['runtime']['max_total_tokens'],
        'observed_usage_updates': int(meta['updates']), 'usage_update_cap': freeze['config']['runtime']['max_model_calls_total'],
        'role_attempts': len(attempts), 'role_attempt_cap': freeze['config']['native_codex']['maximum_role_turns'],
        'role_attempt_states': states, 'per_role': roles, 'halt_reason': meta['halt'] or None,
        'runtime_state': live.get('state', 'NO_FINAL_RUNTIME_STATUS'), 'outputs_frozen': receipt_path.exists(),
        'unknown_usage_attempts': [r['id'] for r in attempts if r['state'] == 'INTERRUPTED_UNKNOWN_USAGE'],
        'frozen_inputs_sources_and_pilots_unchanged': True, 'gold_read': False, 'scoring_performed': False,
        'inference_access_trace_available': bool(trace), 'semantic_or_correctness_review': False,
        'additional_model_calls_by_status_tool': 0}
    output.mkdir(parents=True)
    write_json(output / 'execution_status.json', summary)
    write_json(output / 'pending_case_refs.json', pending)
    write_csv(output / 'case_execution_outcomes.csv', rows)
    write_csv(output / 'attempts_usage.csv', attempts)
    text = f'''# Frozen final experiment: execution status only

Reported: {summary['reported_at']}. **{summary['runtime_state']}**.
Completed **{len(rows)}/{len(schedule)}**; pending **{len(pending)}**.
Saved case statuses: {summary['case_status_counts']}.
Cases with an upstream branch failure: {summary['cases_with_branch_failures']}.
Exact durable halt reason: **{summary['halt_reason'] or 'none'}**.
Unknown-usage attempts: {summary['unknown_usage_attempts']}.

Observed cumulative tokens: **{summary['observed_tokens']:,} / {summary['token_budget']:,}**;
observed usage updates: **{summary['observed_usage_updates']} / {summary['usage_update_cap']}**;
role-attempt contexts: **{summary['role_attempts']} / {summary['role_attempt_cap']}**.
These are observed backend counters, including reasoning, not hard pre-generation
caps or certified counts of every internal request. Per-attempt and per-role
breakdowns are in the saved CSV/JSON. Known consumption is reconciled against
all attempt high-water marks; unknown consumption, if flagged above, is not zero.

The selected 150-case schedule, source/prompt/configuration hashes, input bundles
and earlier pilot artifacts were checked against their original freezes.
All completed case checkpoints passed hash checks. All-output freeze present:
**{summary['outputs_frozen']}**. No cases or completed valid outputs were replaced.
No model/provider call was made by this reporting program.

**No gold labels were read or scored.** Predicted labels and abstentions are
execution outcomes only, not correctness/performance results. No independent
semantic verification is claimed. If execution stopped, preserve the exact halt
and pending manifest; ambiguous in-flight calls must not be automatically repeated.
'''
    (output / 'execution_report.md').write_text(text)
    write_json(output / 'delivery_manifest.json', {'script_sha256': file_hash(__file__),
        'run_freeze_sha256': file_hash(run / 'freeze.json'), 'gold_read': False,
        'files_sha256': {p.name: file_hash(p) for p in output.iterdir() if p.is_file()}})
    print(canonical(summary))


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--run', type=Path, required=True); p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(); main(a.run.resolve(), a.out.resolve())
