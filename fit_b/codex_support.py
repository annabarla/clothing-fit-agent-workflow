"""Credential-safe discovery and fail-closed registration of native Codex.

Authentication/connectivity support is not certification of the experiment's
strict tool and per-model-request budget contract. Do not emulate retrieval
calls or silently reinterpret a Codex turn as one model request.
"""
import importlib.util
import shutil
import subprocess
from pathlib import Path
from .common import ROOT, digest, read_json


def inspect_local():
    cli = shutil.which('codex')
    result = {'cli_path': cli, 'cli_available': bool(cli),
              'authentication_type': 'not_confirmed',
              'python_sdk_installed': importlib.util.find_spec('openai_codex') is not None,
              'typescript_sdk_installed_in_bundled_runtime': (Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@openai/codex-sdk/package.json').is_file(),
              'credentials_read_or_displayed': False,
              'api_key_fallback': False}
    if not cli:
        return result
    version = subprocess.run([cli, '--version'], capture_output=True, text=True, timeout=15)
    login = subprocess.run([cli, 'login', 'status'], capture_output=True, text=True, timeout=15)
    text = (login.stdout + login.stderr).lower()
    result['cli_version'] = version.stdout.strip()
    result['authentication_type'] = ('chatgpt' if 'chatgpt' in text else 'api_key' if 'api key' in text else 'not_confirmed') if login.returncode == 0 else 'not_confirmed'
    result['login_status_exit_code'] = login.returncode
    help_result = subprocess.run([cli, 'exec', '--help'], capture_output=True, text=True, timeout=15)
    result['exec_flags'] = {flag: flag in help_result.stdout for flag in ('--json', '--output-schema', '--ephemeral', '--ignore-user-config')}
    # Inspect the protocol exported by this installed executable, not API assumptions.
    protocol = ROOT / 'results/codex-discovery/protocol/v2'
    if (protocol / 'TurnStartParams.json').is_file():
        turn = read_json(protocol / 'TurnStartParams.json')
        thread = read_json(protocol / 'ThreadStartParams.json')
        fields = set(turn['properties'])
        result['protocol'] = {'turn_start_fields': sorted(fields),
                              'dynamic_tools_available_experimental': 'dynamicTools' in thread['properties'],
                              'output_schema_available': 'outputSchema' in fields,
                              'per_request_max_output_tokens_parameter': bool(fields & {'maxOutputTokens', 'max_output_tokens'}),
                              'exact_builtin_tool_allowlist_parameter': bool(fields & {'allowedTools', 'toolAllowlist'}),
                              'schema_sha256': digest({'turn':turn, 'thread':thread})}
    result['strict_experiment_contract_verified'] = False
    result['contract_limitation'] = ('The inspected CLI/app-server interface supports structured turns and experimental dynamic tools, '
                                    'but this integration has not established an exact per-role builtin-tool whitelist or hard '
                                    'per-model-request input/output/call caps. Turn usage is not a per-request quota. '
                                    'Original per-request hard guarantees remain unsupported; the limited adapter distinguishes application controls from observed usage.')
    return result


def requirements(config, discovery=None):
    discovery = discovery if discovery is not None else inspect_local()
    issues = []
    if not discovery.get('cli_available'):
        issues.append('Install the supported Codex CLI before selecting codex_cli_chatgpt')
    elif discovery.get('authentication_type') != 'chatgpt':
        issues.append('Sign in with ChatGPT using codex login; API-key fallback is disabled')
    text = config['text_branch']
    if not text.get('hosted_text_release_authorized') or not text.get('hosted_data_policy_reference'):
        issues.append('Real dataset release to hosted Codex is disabled: explicit course-compatible permission and a hosted_data_policy_reference are required')
    if config['evaluation']['pilot_validation_cases'] != 1:
        issues.append('This authorization covers exactly one validation case; set pilot_validation_cases=1 in a separate configuration')
    native = config.get('native_codex', {})
    if native.get('adapter_version') != 'B-native-1':
        issues.append('Native Codex role adapter BLOCKED: the current configuration does not select the implemented limited protocol; original hard per-model-request guarantees remain unverified')
        return issues
    authorization_path = ROOT / native.get('authorization_file', '__missing__')
    if not authorization_path.is_file():
        issues.append('Student authorization record missing')
        return issues
    from .common import file_hash
    if file_hash(authorization_path) != native.get('authorization_sha256'):
        issues.append('Student authorization record digest mismatch')
    authorization = read_json(authorization_path)
    if authorization.get('authority') != 'student' or authorization.get('maximum_real_validation_cases') != 1 or authorization.get('final_test_authorized') is not False or authorization.get('deidentified_inputs_only') is not True:
        issues.append('Authorization does not match the single de-identified validation-case protocol')
    if native.get('maximum_real_cases') != 1 or native.get('maximum_role_turns') != 6 or native.get('allow_final_test') is not False or native.get('text_release_policy') != 'controlled-fit-vocabulary-v1':
        issues.append('Native application protections or one-case scope changed')
    if config['runtime'].get('autorun_when_backend_and_data_policy_configured'):
        issues.append('This one-case protocol requires explicit staged execution, not autorun')
    return issues
