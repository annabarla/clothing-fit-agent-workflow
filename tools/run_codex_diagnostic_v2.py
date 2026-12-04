"""One authorized same-six-case v2 rerun, strict gold isolation and A1 reuse."""
import argparse
from pathlib import Path
import shutil
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.codex_native import catalog_for_roles, server_settings
from fit_b.codex_support import inspect_local
from fit_b.codex_case import permitted_case
from fit_b.contracts import validate
from fit_b.deidentify import text_release_errors
from fit_b.runtime import RuntimeFailure, tool_spec
from fit_b_v2.runtime import BackendV2, RunnerV2, check_reuse
from tools.run_codex_diagnostic_pilot import (NoGoldDuringInference, StageBudget,
    FrozenEvidence, verify_hashes, error_result, freeze_outputs)

V1 = ROOT / 'runs/codex-diagnostic-six-v1'
CONTROL = ROOT / 'results/codex-diagnostic-six-v2-control'


def scope(config):
    old = read_json(V1 / 'freeze.json')['config']
    for key in ('data', 'split', 'similarity', 'runtime', 'evaluation'):
        if config[key] != old[key]:
            raise RuntimeFailure('Unapproved policy/settings change: ' + key)
    for role in ('A1', 'A3'):
        if config['role_prompts'][role] != old['role_prompts'][role]:
            raise RuntimeFailure('A1/A3 prompt changed')
    for key, value in old['text_branch'].items():
        if key != 'hosted_data_policy_reference' and config['text_branch'].get(key) != value:
            raise RuntimeFailure('Text retrieval/privacy policy changed')
    for key in ('maximum_real_cases', 'maximum_role_turns', 'per_case_role_turn_limit',
                'allow_final_test', 'reasoning_effort', 'text_release_policy'):
        if config['native_codex'][key] != old['native_codex'][key]:
            raise RuntimeFailure('Native safety scope changed')
    auth_path = resolve(config['native_codex']['authorization_file'])
    if file_hash(auth_path) != config['native_codex']['authorization_sha256']:
        raise RuntimeFailure('Student authorization digest mismatch')
    auth = read_json(auth_path)
    if auth['authority'] != 'student' or auth['maximum_reruns'] != 1 or not auth['same_six_cases_only'] or auth['final_test_authorized'] or auth['gold_for_selection_or_runtime'] or not auth['deidentified_inputs_only']:
        raise RuntimeFailure('Not authorized for this exact rerun')
    if config['a2_revision']['observed_output_tokens_per_request_by_role'] != {'A1': 1200, 'A2': 2400, 'A3': 1200}:
        raise RuntimeFailure('Unexpected v2 role budgets')


def original_hashes():
    preservation = read_json(ROOT / 'results/codex-diagnostic-diagnosis-v1/preservation.json')
    hashes = preservation['original_file_sha256'].copy()
    hashes.update(read_json(V1 / 'freeze.json')['source_sha256'])
    hashes[str(ROOT / 'config/project_B.codex-diagnostic-six.json')] = file_hash(ROOT / 'config/project_B.codex-diagnostic-six.json')
    verify_hashes(hashes)
    return hashes


def reuse_plan(config, case, bundle, original_private, cli, catalog):
    ref = case['case_ref']
    metas = list(original_private.glob(ref + '_A1_native_*_metadata.json'))
    if len(metas) != 1:
        raise RuntimeFailure('A1 reuse requires one successful original context')
    metadata_path = metas[0]
    m = read_json(metadata_path)
    source_input = read_json(metadata_path.with_name(metadata_path.name.replace('_metadata.json', '_input.json')))
    original_output_path = original_private / (ref + '_A1_output.json')
    saved = read_json(original_output_path)
    raw = read_json(metadata_path.with_name(metadata_path.name.replace('_metadata.json', '_raw_output.json')))['content']
    if json.loads(raw) != saved or digest(raw) != m['output_sha256'] or m.get('failure') or m['repair'] or m['auth_type'] != 'chatgpt':
        raise RuntimeFailure('Original A1 output provenance is not exact/successful')
    packet = {k: case[k] for k in ('case_ref', 'target')} | {'policy': config['similarity'], 'allowed_tool': tool_spec('A1')[0]}
    expected = {'packet': source_input['packet'], 'bundle': source_input['bundle'],
                'prompt': source_input['role_prompt'], 'schema': source_input['schema'],
                'runtime': read_json(V1 / 'freeze.json')['config']['runtime'],
                'model': m['model_id'], 'cli': m['cli_version'], 'catalog': m['catalog_sha256'],
                'reasoning': m['sampling']['reasoning_effort'], 'settings': m['settings']}
    settings = server_settings(Path('/synthetic-unused-catalog.json'))
    settings = {k: v for k, v in settings.items() if not k.startswith('model_providers.') and k != 'model_catalog_json'}
    actual = {'packet': packet, 'bundle': bundle,
              'prompt': resolve(config['role_prompts']['A1']).read_text(),
              'schema': read_json(ROOT / 'schemas/A1.json'), 'runtime': config['runtime'],
              'model': config['runtime']['model_id'], 'cli': cli,
              'catalog': digest(catalog), 'reasoning': config['native_codex']['reasoning_effort'],
              'settings': settings}
    check_reuse(expected, actual, saved, packet, bundle, config)
    return {'expected_fingerprint': expected, 'actual_fingerprint': actual,
            'packet_sha256': digest(packet), 'bundle_sha256': digest(bundle), 'output': saved,
            'origin': 'exact_cached_A1_v1', 'original_context_id': m['context_id'],
            'original_output_file': str(original_output_path), 'original_output_file_sha256': file_hash(original_output_path),
            'original_metadata_file': str(metadata_path), 'original_metadata_sha256': file_hash(metadata_path)}


def prepare(config, run):
    scope(config)
    if run.exists():
        raise RuntimeFailure('New v2 run directory must not exist')
    checks = read_json(CONTROL / 'software_checks.json')
    fixture = read_json(CONTROL / 'fixture/fixture_result.json')
    if not checks['passed'] or not fixture['passed'] or not fixture['synthetic_only'] or fixture['external_model_calls'] != 0:
        raise RuntimeFailure('Passing v2 software/native local fixture checks required')
    for p, expected in checks['tested_source_sha256'].items():
        if file_hash(p) != expected:
            raise RuntimeFailure('V2 changed after software validation')
    old_hashes = original_hashes()
    old = read_json(V1 / 'freeze.json')
    verify_hashes(read_json(V1 / 'outputs_frozen.json')['files_sha256'])
    info = inspect_local()
    if info['authentication_type'] != 'chatgpt' or info['cli_version'] != old['cli_version']:
        raise RuntimeFailure('Existing validated CLI/ChatGPT authentication changed')
    if fixture['cli_version'] != info['cli_version']:
        raise RuntimeFailure('Native fixture CLI differs')
    catalog = catalog_for_roles()
    run.mkdir(parents=True)
    private = private_dir(run / 'private')
    for name in ('scheduled.csv', 'baselines.csv', 'selection.json'):
        shutil.copyfile(V1 / name, run / name)
    rows = read_csv(run / 'scheduled.csv')
    if len(rows) != 6 or len({r['case_ref'] for r in rows}) != 6:
        raise RuntimeFailure('Exactly the original six cases required')
    plans = []
    for number, row in enumerate(rows, 1):
        ref = row['case_ref']
        previous = V1 / 'cases' / ref
        case_dir = private_dir(run / 'cases' / ref)
        for name in ('permitted_request.json', 'similarity_bundle.json', 'text_bundle.json'):
            shutil.copyfile(previous / name, case_dir / name)
        case = read_json(case_dir / 'permitted_request.json')
        if permitted_case(case) != case or text_release_errors(read_json(case_dir / 'text_bundle.json')):
            raise RuntimeFailure('Unchanged de-identification/input gate failed')
        a1 = read_json(case_dir / 'similarity_bundle.json')
        reuse = reuse_plan(config, case, a1, previous / 'private', info['cli_version'], catalog)
        write_json(case_dir / 'A1_reuse_plan.json', reuse)
        plans.append(dict(row, order=number, blocked_input=False, A1_exact_reuse=True))
    write_jsonl(private / 'case_plan.jsonl', plans)
    write_json(run / 'v2_selection_receipt.json', {'source_run': str(V1), 'same_order_and_case_refs': True,
        'new_sampling': False, 'source_selection_sha256': file_hash(V1 / 'selection.json'),
        'source_schedule_sha256': file_hash(V1 / 'scheduled.csv'), 'A1_exact_reuse_cases': 6,
        'gold_for_selection_or_runtime': False, 'final_test_cases': 0})
    paths = list((ROOT / 'fit_b').glob('*.py')) + list((ROOT / 'fit_b_v2').glob('*.py'))
    paths += [ROOT / p for p in ('tools/run_codex_diagnostic_v2.py', 'tools/score_codex_diagnostic_v2.py',
              'tools/run_codex_diagnostic_pilot.py', 'tools/score_codex_diagnostic_pilot.py',
              'schemas/A1.json', 'schemas/A2.json', 'schemas/A3.json', 'schemas/v2/A2.json',
              'docs/diagnostic_six_v2_protocol.md', 'config/project_B.codex-diagnostic-six-v2.json')]
    paths += [resolve(p) for p in config['role_prompts'].values()]
    paths += [resolve(config['native_codex']['authorization_file'])]
    frozen = private_dir(private / 'frozen_sources')
    for path in paths:
        dest = frozen / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(path.read_bytes())
    write_json(frozen / 'configuration.json', config)
    write_json(run / 'software_gate.json', {'software_checks': checks, 'native_fixture': fixture})
    input_hashes = {str(p): file_hash(p) for p in run.rglob('*') if p.is_file()}
    write_json(run / 'freeze.json', {'stage': 'same_six_diagnostic_v2', 'config': config,
        'config_sha256': digest(config), 'source_sha256': {str(p): file_hash(p) for p in paths},
        'input_sha256': input_hashes, 'previous_case_sha256': old_hashes,
        'prepared_manifest_sha256': old['prepared_manifest_sha256'], 'created_at': now(),
        'gold_read_before_freeze': False, 'student_authorization_only': True,
        'final_test_authorized': False, 'cli_version': info['cli_version']})
    verify_hashes(old_hashes)
    print(canonical({'prepared_v2': 6, 'same_cases': True, 'A1_exact_reuse': 6, 'model_calls': 0}))


def predict(run):
    if (run / 'outputs_frozen.json').exists() or (run / 'scoring_started.json').exists():
        raise RuntimeFailure('V2 already frozen/scoring started; no further inference')
    freeze = read_json(run / 'freeze.json')
    config = freeze['config']
    scope(config)
    for group in ('source_sha256', 'input_sha256', 'previous_case_sha256'):
        verify_hashes(freeze[group])
    info = inspect_local()
    if info['authentication_type'] != 'chatgpt' or info['cli_version'] != freeze['cli_version']:
        raise RuntimeFailure('CLI/authentication changed')
    plans = read_jsonl(run / 'private/case_plan.jsonl')
    if [p['case_ref'] for p in plans] != [p['case_ref'] for p in read_csv(V1 / 'scheduled.csv')]:
        raise RuntimeFailure('Case substitution/order change detected')
    ledger = resolve(config['native_codex']['consumption_ledger'])
    ledger.parent.mkdir(parents=True, exist_ok=True)
    claim = {'authority': 'student', 'reruns': 1, 'case_refs': [p['case_ref'] for p in plans],
             'run': str(run), 'claimed_at': now(), 'state': 'CLAIMED_BEFORE_FIRST_CALL',
             'final_test_authorized': False}
    try:
        with ledger.open('x') as stream:
            stream.write(canonical(claim) + '\n')
    except FileExistsError:
        raise RuntimeFailure('V2 same-six rerun authorization already claimed') from None
    budget = StageBudget(config, run)
    results = []
    for plan in plans:
        ref = plan['case_ref']
        case_dir = run / 'cases' / ref
        backend = None
        try:
            if budget.stopped:
                result = error_result(ref, 'budget_blocked', 'Stage observed usage stop reached')
            else:
                case = read_json(case_dir / 'permitted_request.json')
                backend = BackendV2(config, case_dir, budget)
                reuse = read_json(case_dir / 'A1_reuse_plan.json')
                result = RunnerV2(config, FrozenEvidence(case_dir), backend, case_dir, reuse).run_case(case)
        except Exception as exc:
            result = error_result(ref, 'runtime_error', str(exc) if isinstance(exc, RuntimeFailure) else type(exc).__name__)
        finally:
            if backend:
                write_json(case_dir / 'case_usage.json', {'started_role_turns': backend.calls,
                    'observed_total_tokens': backend.tokens, 'observed_usage_updates': backend.observed_requests,
                    'model_id': backend.selected_model, 'A1_reused_new_tokens': 0, 'cli_version': backend.cli_version})
        result['diagnostic_stratum'] = plan['diagnostic_stratum']
        results.append(result)
        write_json(case_dir / 'case_result.json', result)
        write_jsonl(run / 'predictions.jsonl', results)
        write_csv(run / 'predictions.csv', [{k: r.get(k) for k in ('case_ref', 'status', 'predicted_fit')} for r in results])
        print(canonical({'case_number': plan['order'], 'of': 6, 'A3_status': result['status'],
            'predicted_fit': result.get('predicted_fit'), 'branch_failures': result.get('branch_failures'),
            'observed_v2_tokens': budget.tokens}), flush=True)
    verify_hashes(freeze['previous_case_sha256'])
    write_json(run / 'completion.json', {'stage': 'same_six_diagnostic_v2', 'all_six_recorded': len(results) == 6,
        'A1_exact_reuse': 6, 'observed_new_tokens': budget.tokens,
        'new_role_attempts': budget.reserved_turns, 'gold_read': False, 'test_cases': 0, 'completed_at': now()})
    write_json(ledger, claim | {'state': 'COMPLETED_ONE_SAME_SIX_RERUN', 'completion_sha256': file_hash(run / 'completion.json')})
    freeze_outputs(run)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['prepare', 'predict', 'freeze-outputs'])
    parser.add_argument('--run', required=True, type=Path)
    parser.add_argument('--config', type=Path, default=ROOT / 'config/project_B.codex-diagnostic-six-v2.json')
    args = parser.parse_args()
    guard = NoGoldDuringInference()
    sys.addaudithook(guard.hook)
    run = args.run.resolve()
    try:
        if args.stage == 'prepare':
            prepare(load_config(args.config), run)
        elif args.stage == 'predict':
            predict(run)
        else:
            freeze_outputs(run)
    finally:
        write_json(CONTROL / ('access_' + args.stage + '.json'), {'read_paths': sorted(guard.read_paths),
            'forbidden_attempts': guard.blocked, 'gold_reads': 0, 'stage': args.stage})
