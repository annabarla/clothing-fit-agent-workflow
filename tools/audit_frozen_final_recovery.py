"""Read-only recovery proof for the existing final experiment. Never resumes it.

Validate only saved outputs, journal usage, frozen sources and metadata probes.
No backend/runner constructors, ledger writes, unknown-usage overrides or gold.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sqlite3
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.contracts import validate
from fit_b_v2.contracts import resolve_a2


def main(run, output):
    if (output / 'recovery_report.md').exists(): raise ValueError('Do not overwrite an existing recovery report')
    def readonly(event, args):
        if event in ('subprocess.Popen', 'os.system') or event.startswith('socket.'):
            raise PermissionError('Offline recovery audit only')
        if event == 'open' and isinstance(args[0], (str, bytes)):
            path = Path(args[0]).resolve(); text = str(path)
            if path.name == 'gold.csv' or path.name.endswith('_gold.csv') or '/data/raw/' in text or text.endswith('/private/test.jsonl') or text.endswith('/private/validation.jsonl'):
                raise PermissionError('Recovery audit must not read gold/raw/held-out records')
            flags = args[2]
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                if not path.is_relative_to(output): raise PermissionError('Experiment and prior artifacts are read-only')
    sys.addaudithook(readonly)
    # All files inside the final experiment are label-free; preserve even mutable
    # checkpoint/ledger bytes across this read-only audit.
    before = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file()}
    freeze = read_json(run / 'freeze.json'); cfg = freeze['config']
    groups = {}
    for group in ('source_sha256', 'input_sha256', 'pilot_sha256', 'permitted_data_sha256'):
        for path, sha in freeze[group].items():
            if file_hash(path) != sha: raise ValueError('Frozen artifact mismatch: ' + path)
        groups[group] = len(freeze[group])
    if digest(cfg) != freeze['config_sha256']: raise ValueError('Frozen configuration mismatch')
    if cfg['runtime']['max_total_tokens'] != 3000000 or cfg['runtime']['max_model_calls_total'] != 1200: raise ValueError('Budget changed')
    schedule = read_csv(run / 'scheduled.csv')
    if len(schedule) != 150 or [r['case_ref'] for r in schedule] != read_json(run / 'selection.json')['selected_case_refs']:
        raise ValueError('Frozen 150-case selection changed')
    with sqlite3.connect('file:' + str(run / 'usage.sqlite3') + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row; db.execute('BEGIN')
        meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
        attempts = [dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY rowid')]
    index = {r['id']: r for r in attempts}
    valid_roles, unfinished, case_rows, errors = [], [], [], []
    for number, row in enumerate(schedule, 1):
        ref = row['case_ref']; directory = run / 'cases' / ref; inputs = run / 'inputs' / ref
        roles = []
        for role in ('A1', 'A2', 'A3'):
            accepted = directory / 'checkpoints' / role / 'accepted.json'
            if not accepted.exists():
                found = [r for r in attempts if r['case_ref'] == ref and r['role'] == role]
                state = found[-1]['state'] if found else 'NOT_STARTED'
                roles.append(state)
                unfinished.append({'case_number': number, 'case_ref': ref, 'role': role, 'state': state})
                continue
            cached = read_json(accepted)
            source = read_json(directory / 'private' / (ref + '_' + role + '_input.json'))
            packet, bundle = source['packet'], source['bundle']
            manifest = read_json(directory / 'private' / (ref + '_manifest.json')) if role == 'A3' else None
            schema = read_json(ROOT / (cfg['a2_revision']['schema'] if role == 'A2' else 'schemas/' + role + '.json'))
            fingerprint = digest({'role': role, 'packet': packet, 'bundle': bundle, 'manifest': manifest,
                                  'prompt': resolve(cfg['role_prompts'][role]).read_text(), 'schema': schema, 'config': cfg})
            if fingerprint != cached['fingerprint'] or digest(cached['output']) != cached['output_sha256']:
                raise ValueError('Valid-output checkpoint fingerprint mismatch')
            if set(packet['target']) != {'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}:
                raise ValueError('Unexpected target projection')
            root = Path(cached['attempt_root'])
            if not root.is_relative_to(directory / 'attempts'): raise ValueError('Attempt path outside case')
            raw = read_json(root / 'model_response.json')['content']
            if digest(raw) != cached['raw_response_sha256']: raise ValueError('Raw checkpoint digest mismatch')
            if role == 'A2':
                derived, _, issues = resolve_a2(json.loads(raw), {'case_ref': ref}, bundle, cfg)
            else:
                derived = json.loads(raw); issues = validate(role, derived, {'case_ref': ref}, bundle, manifest, cfg)
            if issues or derived != cached['output']: raise ValueError('Saved accepted output fails unchanged mechanical validator')
            attempt = index[cached['attempt_id']]
            if attempt['state'] != 'ACCEPTED': raise ValueError('Checkpoint and ledger disagree')
            usage = read_jsonl(root / 'usage.live.jsonl')
            unique = []; previous = 0
            for u in usage:
                value = u['total']['totalTokens']
                if value < previous: raise ValueError('Usage counter regression')
                if value == previous: continue
                previous = value; unique.append(u)
                if u['last']['inputTokens'] > cfg['runtime']['max_input_tokens_per_call'] or u['last']['outputTokens'] > cfg['a2_revision']['observed_output_tokens_per_request_by_role'][role]:
                    raise ValueError('Accepted output exceeds unchanged observed request target')
            if previous != attempt['tokens'] or len(unique) != attempt['updates']: raise ValueError('Accepted usage journal/ledger mismatch')
            valid_roles.append({'case_number': number, 'case_ref': ref, 'role': role,
                'attempt_id': attempt['id'], 'state': 'ACCEPTED_MECHANICALLY_REVALIDATED',
                'known_tokens': attempt['tokens'], 'observed_updates': attempt['updates'],
                'semantic_correctness_verified': False})
            roles.append('ACCEPTED')
        checkpoint = directory / 'case_checkpoint.json'
        complete = checkpoint.exists()
        if complete:
            checkpoint = read_json(checkpoint)
            if digest(checkpoint['result']) != checkpoint['result_sha256']: raise ValueError('Case checkpoint changed')
            if roles != ['ACCEPTED'] * 3: raise ValueError('Completed case lacks accepted role output')
        case_rows.append({'case_number': number, 'case_ref': ref, 'case_complete': complete,
            'case_state': 'COMPLETE' if complete else 'PARTIAL_INTERRUPTED' if any(s != 'NOT_STARTED' for s in roles) else 'NOT_STARTED',
            'A1_state': roles[0], 'A2_state': roles[1], 'A3_state': roles[2],
            'saved_A3_status': checkpoint['result']['status'] if complete else None})
    for attempt in attempts:
        if attempt['state'] == 'INTERRUPTED_UNKNOWN_USAGE':
            root = run / 'cases' / attempt['case_ref'] / 'attempts' / attempt['role'] / str(attempt['ordinal'])
            error_rows = []
            for event in read_jsonl(root / 'events.live.jsonl'):
                if event.get('method') == 'error': error_rows.append(event['params'])
            errors.append({'attempt_id': attempt['id'], 'case_ref': attempt['case_ref'], 'role': attempt['role'],
                'raw_final_response_saved': (root / 'model_response.json').exists(),
                'final_usage_saved': (root / 'usage.live.jsonl').exists(),
                'transport_completion_saved': (root / 'transport_completion.json').exists(),
                'observed_tokens': attempt['tokens'], 'actual_total_consumption': 'UNKNOWN_NOT_ASSUMED_ZERO',
                'original_service_errors': error_rows})
    if sum(r['tokens'] for r in attempts) != int(meta['tokens']) or sum(r['updates'] for r in attempts) != int(meta['updates']):
        raise ValueError('Cumulative known usage differs from attempts')
    processes = read_json(output / 'process_check.json'); account = read_json(output / 'account_probe.json')
    model = read_json(output / 'model_settings_check.json')
    if any((run / n).exists() for n in ('scoring_started.json', 'scoring_completed.json')): raise ValueError('Scoring unexpectedly started')
    eligible = not meta['halt'] and not errors and processes['final_runner_count'] == processes['experiment_app_server_count'] == 0 and processes['existing_execution_lock_available']
    eligible = eligible and account['CLI_workspace_matches_desktop_account'] and account['CLI_rate_account_matches_desktop_account'] and all(model[k] for k in ('cli_version_matches','catalog_identifier_matches','native_settings_match_frozen'))
    summary = {'reported_at': now(), 'cases_completed': sum(c['case_complete'] for c in case_rows),
        'cases_pending_total': sum(not c['case_complete'] for c in case_rows),
        'cases_partial_interrupted': sum(c['case_state'] == 'PARTIAL_INTERRUPTED' for c in case_rows),
        'cases_not_started': sum(c['case_state'] == 'NOT_STARTED' for c in case_rows),
        'completed_case_statuses': dict(Counter(c['saved_A3_status'] for c in case_rows if c['case_complete'])),
        'roles_accepted_and_mechanically_revalidated': len(valid_roles),
        'roles_interrupted_unknown_usage': len(errors), 'roles_not_started': sum(r['state'] == 'NOT_STARTED' for r in unfinished),
        'known_cumulative_tokens': int(meta['tokens']), 'monitored_token_budget': cfg['runtime']['max_total_tokens'],
        'known_observed_usage_updates': int(meta['updates']), 'observed_update_cap': cfg['runtime']['max_model_calls_total'],
        'reserved_role_attempts': len(attempts), 'maximum_role_attempts': cfg['native_codex']['maximum_role_turns'],
        'reserved_usage_updates': sum(r['expected_updates'] for r in attempts),
        'durable_recovery_block': meta['halt'], 'resume_checks_pass': bool(eligible), 'runner_resumed': False,
        'new_runtime_calls': 0, 'gold_read': False, 'scoring_started': False,
        'frozen_hash_groups_verified': groups, 'account_probe_current_workspace_matches_desktop': account['CLI_workspace_matches_desktop_account'],
        'historical_account_identity_not_recorded': True, 'process_check_passes': processes['final_runner_count'] == processes['experiment_app_server_count'] == 0,
        'credentials_displayed': False, 'recovery_block_cleared': False, 'counters_reset': False,
        'exact_remaining_blocker': 'A3 case 53 was dispatched and rejected with usageLimitExceeded, but no per-turn final usage/completion was captured; no evidence certifies actual zero consumption. Frozen protocol requires external reconciliation before resume.' if errors else None}
    after = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file()}
    if before != after: raise ValueError('Experiment bytes changed during read-only audit')
    summary['all_experiment_file_bytes_unchanged'] = True
    summary['experiment_files_checked'] = len(before)
    write_json(output / 'recovery_summary.json', summary)
    write_json(output / 'interrupted_call_evidence.json', errors)
    write_csv(output / 'case_recovery_states.csv', case_rows)
    write_csv(output / 'validated_completed_roles.csv', valid_roles)
    write_csv(output / 'pending_or_interrupted_roles.csv', unfinished)
    write_json(output / 'readonly_preservation.json', {'experiment_file_sha256': before,
        'experiment_unchanged': True, 'ledger_opened_read_only': True, 'gold_read': False})
    write_report(output, summary, account)
    files = [p for p in output.iterdir() if p.is_file() and p.name != 'delivery_manifest.json'] + [Path(__file__).resolve(), ROOT / 'tools/probe_final_recovery_account.py']
    write_json(output / 'delivery_manifest.json', {'created_at': now(), 'resume_performed': False,
        'files_sha256': {str(p.relative_to(ROOT)): file_hash(p) for p in files}})
    print(canonical(summary))


def write_report(output, s, account):
    primary = account['rateLimits'].get('primary') or {}; secondary = account['rateLimits'].get('secondary') or {}
    text = f'''# Frozen final experiment: read-only recovery check

Status: **BLOCKED — NOT RESUMED**. No new runtime calls, gold reads, scoring,
counter reset, policy/source edit, account/workspace switch or block clearing.

## Actual progress and liveness

- **52/150 complete**, with 19 answers and 33 abstentions (not correctness scores).
- **98 pending**: case 53 is partly complete/interrupted; 97 cases have not started.
- **158 valid saved roles mechanically revalidated**: 53 A1, 53 A2, 52 A3.
- One interrupted A3, 291 unstarted role slots. A1/A2 for case 53 are retained.
- No final-runner process or experiment app-server is active. The one desktop
  app-server has a different working directory and is not the experiment.
  Existing execution lock is available. No experiment process was started/killed.

## Known usage and exact blocker

Known cumulative usage remains **739,045 / 3,000,000 observed tokens**, with
**264 / 1,200 observed usage updates**, **159 / 900 reserved role attempts** and
265 reserved update slots. These known observations include case-53 A1/A2.
The A3 zero in the ledger means **no usage notification received**, not certified
zero actual consumption.

Interrupted call: case 53 `case_ef37c2cb5d5c8e1d4a47d758`, A3 attempt 1.
Original service code: **`usageLimitExceeded`**, `willRetry: false`.
The original service message said usage was exhausted and to try again at
“Nov 26th, 2026 2:32 AM”; its timezone was not recorded in that message.
No final model response, usage journal or transport-completion receipt exists.
The durable state is **`INTERRUPTED_UNKNOWN_USAGE`** and global halt is
**`UNRECONCILED_INFLIGHT_USAGE`**.

The documented recovery rule requires externally verifiable reconciliation of
this specific dispatched turn, rather than inference from remaining percentages.
Current capacity, a reset time, or the generic limit error does not supply an
auditable per-turn consumption/completion record. The original runner would
therefore refuse to resume; it was not invoked as a trial. The affected call was
not repeated. No rate-limit retry loop was started.

## Frozen integrity and account/workspace

All source/prompt/configuration/input/data/pilot hash groups pass:
{s['frozen_hash_groups_verified']}. The 150-case selection/order, model
`gpt-6.1-sol`, low reasoning effort, CLI version, catalog identifier, native
settings and budgets match their frozen values. All {s['experiment_files_checked']}
current experiment files, including ledger/checkpoints, remained byte-identical
during this audit. Completed output fingerprints, raw/derived relationships,
unique exact quotes, mechanical status rules and per-attempt known usage were
revalidated without model calls. These checks are not semantic verification.

CLI account metadata confirms **ChatGPT sign-in, Edu plan**, one active session,
and current workspace/rate-account equality with the desktop account. No token,
key, email or raw identity is stored in this report; comparison uses pseudonymous
metadata fingerprints. No credential file was read directly, no login/refresh or
workspace switch was requested. Frozen historical logs intentionally omitted
account/workspace identifiers, so current agreement cannot retroactively prove
which workspace was active at the historical failing turn.

The current account-metadata read returned `ordinaryUsageAllowed = true`, about
**{100-primary.get('usedPercent', 100)}% remaining** in the five-hour window and
**{100-secondary.get('usedPercent', 100)}% remaining** weekly at its timestamp.
These are later observations than the student's 98%/64% UI snapshot and may
change with other account use. They establish current reported capacity only;
they neither clear the experiment's own recovery block nor reconcile that call.

## Required next step

Obtain provider/account-support evidence tying the failed context/turn to its
actual consumption or a verified pre-generation rejection, then record a
separate reviewed reconciliation under the frozen protocol. The context/turn
identifiers and original error are retained locally in
`interrupted_call_evidence.json` / original restricted metadata. Do not clear the
halt, assign zero usage or repeat the call simply because capacity is now
available. No automatic reconciliation override exists in the frozen runner.
Until this is resolved, preserve all outputs and leave the experiment paused.

## Sources and evidence

Read-only methods `account/read`, `accountSession/list`, `account/rateLimits/read`
and the installed protocol schemas were used, with no thread/turn start.
Official authentication and account metadata documentation:
[Authentication](https://learn.chatgpt.com/docs/auth),
[App server account methods](https://learn.chatgpt.com/docs/app-server).
The local frozen protocol is `docs/final_150_protocol.md` (durable recovery).
`case_recovery_states.csv` and role CSVs list every completed/pending slot.
`readonly_preservation.json` records pre/post hashes. No gold or scores were read.
'''
    (output / 'recovery_report.md').write_text(text)


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--run', type=Path, required=True); p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(); main(a.run.resolve(), a.out.resolve())
