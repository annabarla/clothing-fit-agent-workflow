"""Read-only CLI account/workspace metadata. No model thread/turn, login or reset.

Only allowlisted metadata RPCs are sent. No credentials or raw account identifiers
are printed or persisted. Existing runtime settings/source/ledger are untouched.
"""
import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.codex_native import child_environment, server_settings, DISABLED_FEATURES
from fit_b.common import canonical, write_json, now


def fingerprint(value):
    if not value: return None
    n = 14695981039346656037
    for byte in str(value).encode(): n = ((n ^ byte) * 1099511628211) & ((1 << 64) - 1)
    return format(n, '016x')


def main(output, expected):
    if output.exists(): raise ValueError('Use a fresh metadata report file')
    cli = shutil.which('codex')
    if not cli: raise ValueError('Validated CLI is unavailable')
    version = subprocess.run([cli, '--version'], capture_output=True, text=True, timeout=15).stdout.strip()
    login = subprocess.run([cli, 'login', 'status'], capture_output=True, text=True, timeout=15)
    login_text = (login.stdout + login.stderr).lower()
    login_mode = 'chatgpt' if login.returncode == 0 and 'chatgpt' in login_text else 'unconfirmed'
    settings = server_settings(Path('/not-used-by-account-metadata.json'))
    settings.pop('model_catalog_json', None)  # no model catalog/thread is requested
    command = [cli, 'app-server', '--stdio']
    for key, value in settings.items(): command += ['-c', key + '=' + canonical(value)]
    for feature in DISABLED_FEATURES: command += ['--disable', feature]
    process = subprocess.Popen(command, cwd=ROOT, env=child_environment(), stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    inbox = queue.Queue()
    def read_stdout():
        for line in process.stdout:
            try: inbox.put(json.loads(line))
            except ValueError: inbox.put({'protocol_error': 'non_json'})
        inbox.put({'protocol_error': 'eof'})
    thread = threading.Thread(target=read_stdout, daemon=True); thread.start()
    methods = []
    allowed = {'initialize', 'account/read', 'accountSession/list', 'account/rateLimits/read'}
    counter = 0
    def request(method, params):
        nonlocal counter
        if method not in allowed: raise ValueError('Only read-only account metadata allowed')
        methods.append(method); counter += 1; rid = counter
        process.stdin.write(canonical({'id': rid, 'method': method, 'params': params}) + '\n'); process.stdin.flush()
        deadline = time.monotonic() + 25
        while True:
            event = inbox.get(timeout=max(.01, deadline-time.monotonic()))
            if event.get('protocol_error'): raise RuntimeError('Metadata transport error')
            if event.get('id') == rid and 'method' not in event:
                if 'error' in event: return {'metadata_rpc_error_code': event['error'].get('code')}
                return event.get('result', {})
            if 'id' in event and event.get('method'): raise RuntimeError('Unexpected server request during metadata-only probe')
    try:
        request('initialize', {'clientInfo': {'name': 'final_readonly_recovery_probe', 'version': '1.0'},
                               'capabilities': {'experimentalApi': True}})
        process.stdin.write(canonical({'method': 'initialized', 'params': {}}) + '\n'); process.stdin.flush()
        account = request('account/read', {'refreshToken': False})
        sessions = request('accountSession/list', {'refreshWorkspaceMetadata': False})
        rates = request('account/rateLimits/read', None)
        a = account.get('account') or {}; routing = account.get('workspaceRouting') or {}
        active = [s for s in sessions.get('sessions', []) if s.get('isActive')]
        selected = active[0] if len(active) == 1 else {}
        workspace_id = routing.get('chatgptAccountId') or selected.get('selectedWorkspaceAccountId')
        rate_id = rates.get('accountId')
        selected_workspace = next((w for w in selected.get('workspaces', [])
            if w.get('accountId') == selected.get('selectedWorkspaceAccountId')), {})
        info = {'inspected_at': now(), 'cli_version': version, 'login_status_mode': login_mode,
            'account_authentication_type': a.get('type'), 'plan_type': a.get('planType'),
            'workspace_kind': selected_workspace.get('kind'), 'workspace_name_available': bool(a.get('workspaceName') or selected_workspace.get('name')),
            'workspace_id_fingerprint': fingerprint(workspace_id), 'rate_account_id_fingerprint': fingerprint(rate_id),
            'desktop_account_fingerprint': expected,
            'CLI_workspace_matches_desktop_account': fingerprint(workspace_id) == expected if workspace_id and expected else None,
            'CLI_rate_account_matches_desktop_account': fingerprint(rate_id) == expected if rate_id and expected else None,
            'CLI_workspace_and_rate_account_match': workspace_id == rate_id if workspace_id and rate_id else None,
            'active_session_count': len(active),
            'active_session_user_matches_account_read': selected.get('userId') == account.get('userId') if selected.get('userId') and account.get('userId') else None,
            'ordinaryUsageAllowed': rates.get('ordinaryUsageAllowed'), 'rateLimits': rates.get('rateLimits'),
            'rateLimitsByLimitId': rates.get('rateLimitsByLimitId'), 'metadata_rpc_errors': {
                label: result['metadata_rpc_error_code'] for label, result in [('account', account), ('sessions', sessions), ('rates', rates)]
                if 'metadata_rpc_error_code' in result},
            'RPC_methods_sent': methods, 'thread_or_turn_start_sent': False, 'runtime_model_calls': 0,
            'credentials_read_directly_or_displayed': False, 'login_or_workspace_switch_requested': False,
            'api_key_fallback': False, 'fingerprint_note': 'FNV-1a64 pseudonyms for local non-adversarial equality comparison; no credential fingerprints',
            'historical_identity_limitation': 'Frozen runtime logs intentionally omitted account/workspace identity; current desktop/CLI match cannot retroactively certify historical identity'}
        write_json(output, info); print(canonical(info))
    finally:
        process.stdin.close()
        try: process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
        process.stdout.close()


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--out', required=True, type=Path); p.add_argument('--expected-workspace-fingerprint', required=True)
    a = p.parse_args(); main(a.out.resolve(), a.expected_workspace_fingerprint)
