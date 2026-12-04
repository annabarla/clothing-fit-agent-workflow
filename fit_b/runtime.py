"""OpenAI-compatible HTTP runner. Model contexts have no filesystem/shell access.
Native one-tool rounds for A1/A2; a tool-free final round for each; A3 is tool-free.
"""
import concurrent.futures
import ipaddress
import os
import random
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlparse
from .common import *
from .contracts import validate
from .data import verify_prepared
from .evidence import Evidence, sanitize


class RuntimeFailure(Exception):
    pass


def preflight(config):
    r = config['runtime']
    if r['backend'] == 'codex_cli_chatgpt':
        from .codex_support import requirements
        return requirements(config)
    issues = []
    if r['backend'] not in ('local_openai_compatible', 'hosted_openai_compatible'):
        issues.append('runtime.backend: choose local_openai_compatible or hosted_openai_compatible')
    if not r.get('model_id'):
        issues.append('runtime.model_id is missing')
    endpoint = os.environ.get(r['endpoint_env'], '')
    parsed = urlparse(endpoint)
    if not endpoint:
        issues.append(r['endpoint_env'] + ' is missing (full chat/completions URL)')
    elif parsed.scheme not in ('http', 'https') or parsed.username or parsed.password or parsed.query:
        issues.append('Endpoint must be an HTTP(S) URL without credentials/query')
    if r['backend'] == 'local_openai_compatible' and endpoint:
        try:
            if not ipaddress.ip_address(parsed.hostname).is_loopback:
                raise ValueError()
        except ValueError:
            issues.append('Local endpoint must use a literal loopback IP address, e.g. 127.0.0.1')
    if r['backend'] == 'hosted_openai_compatible':
        if not config['text_branch']['hosted_text_release_authorized'] or not config['text_branch'].get('hosted_data_policy_reference'):
            issues.append('Hosted release requires explicit authorization and hosted_data_policy_reference compatible with course requirements')
        if not os.environ.get(r['api_key_env']):
            issues.append(r['api_key_env'] + ' is missing')
        if parsed.scheme != 'https':
            issues.append('Hosted endpoint requires HTTPS')
    # No tokenizer is inferred from a model name. An explicitly matched tokenizer is required.
    if not r.get('tokenizer_encoding'):
        issues.append('runtime.tokenizer_encoding must identify a tiktoken encoding matching the chosen backend/model')
    try:
        import tiktoken
        if r.get('tokenizer_encoding'):
            tiktoken.get_encoding(r['tokenizer_encoding'])
    except (ImportError, ValueError):
        issues.append('Install tiktoken and make the configured encoding available locally before inference')
    if r.get('network_retries', 0) != 0:
        issues.append('This runner supports network_retries=0 only')
    return issues


class Backend:
    def __init__(self, config, run_dir, initial_budget=None):
        issues = preflight(config)
        if issues:
            raise RuntimeFailure('; '.join(issues))
        import tiktoken
        self.enc = tiktoken.get_encoding(config['runtime']['tokenizer_encoding'])
        self.config, self.r = config, config['runtime']
        self.path = Path(run_dir) / 'private' / 'calls.jsonl'
        self.ledger = Path(run_dir) / 'budget.json'
        self.lock = threading.Lock()
        initial_budget = initial_budget or {}
        self.calls = initial_budget.get('model_calls', 0)
        self.tokens = initial_budget.get('tokens_reserved', 0)
        self.poisoned = False
        # Budget reservations are persisted before requests, including failed requests.

    def call(self, role, messages, tools=None, force=None):
        payload = {'model': self.r['model_id'], 'messages': messages, 'max_tokens': self.r['max_output_tokens_per_call']}
        if self.r.get('temperature') is not None:
            payload['temperature'] = self.r['temperature']
        if tools:
            payload['tools'] = tools
            payload['tool_choice'] = {'type': 'function', 'function': {'name': force}}
        else:
            payload['response_format'] = {'type': 'json_object'}
        # Conservative explicit framing allowance. Actual server usage is checked.
        input_tokens = len(self.enc.encode(canonical(payload))) + 256 + 32 * len(messages)
        if input_tokens > self.r['max_input_tokens_per_call']:
            raise RuntimeFailure('Input token budget exceeded before model call')
        reserve = input_tokens + self.r['max_output_tokens_per_call']
        with self.lock:
            if getattr(self, 'poisoned', False):
                raise RuntimeFailure('Backend stopped after token reservation mismatch')
            if self.calls >= self.r['max_model_calls_total'] or self.tokens + reserve > self.r['max_total_tokens']:
                raise RuntimeFailure('Total model-call or token budget exhausted')
            self.calls += 1
            self.tokens += reserve
            call_id = self.calls
            write_json(self.ledger, {'calls_reserved': self.calls, 'tokens_reserved': self.tokens, 'reservation_policy': 'Configured tokenizer plus framing allowance plus maximum completion; failed calls retain reservation'})
        entry = {'call_id': call_id, 'role': role, 'timestamp': now(), 'input_sha256': digest(payload), 'backend': self.r['backend'], 'model': self.r['model_id'], 'estimated_input_tokens_with_margin': input_tokens, 'reserved_tokens': reserve}
        try:
            headers = {'Content-Type': 'application/json'}
            api_key = os.environ.get(self.r['api_key_env'])
            if api_key:
                headers['Authorization'] = 'Bearer ' + api_key
            req = urllib.request.Request(os.environ[self.r['endpoint_env']], canonical(payload).encode(), headers)
            # Redirects are disabled to prevent local/data-policy bypass.
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):
                    return None
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            with opener.open(req, timeout=self.r.get('timeout_seconds', 90)) as response:
                result = json.loads(response.read())
            entry['usage'] = result.get('usage')
            entry['output_sha256'] = digest(result)
            usage = result.get('usage') or {}
            if usage.get('prompt_tokens', 0) > input_tokens or usage.get('completion_tokens', 0) > self.r['max_output_tokens_per_call']:
                entry['failure_reason'] = 'token_usage_exceeded_reservation'
                with self.lock:
                    self.poisoned = True
                raise RuntimeFailure('Backend token usage exceeds reservation; stop run and correct tokenizer contract')
            message = result['choices'][0]['message']
            if not isinstance(message, dict) or message.get('role') != 'assistant' or not isinstance(message.get('content', ''), (str, type(None))):
                raise ValueError('Malformed assistant message')
            calls = message.get('tool_calls') or []
            if not isinstance(calls, list) or any(not isinstance(c, dict) or not isinstance(c.get('id'), str) or not isinstance(c.get('function'), dict) or not isinstance(c['function'].get('name'), str) or not isinstance(c['function'].get('arguments'), str) for c in calls):
                raise ValueError('Malformed native tool call')
            return message
        except Exception as exc:
            # Do not log exception strings: remote error messages may echo secrets/text.
            entry['failure_type'] = type(exc).__name__
            raise RuntimeFailure('Model transport/protocol failure: ' + type(exc).__name__) from None
        finally:
            with self.lock:
                with self.path.open('a') as f:
                    f.write(canonical(entry) + '\n')


def validate_packet(role, packet, bundle):
    allowed = {'case_ref', 'target', 'policy', 'allowed_tool'} if role in ('A1', 'A2') else {'case_ref', 'target', 'A1', 'A2', 'evidence_manifest', 'policy'}
    if set(packet) - allowed:
        raise RuntimeFailure('Forbidden fields in role input')
    if 'target' in packet:
        fields = {'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}
        if set(packet['target']) != fields:
            raise RuntimeFailure('Target projection violates permitted fields')
    if role == 'A2' and bundle:
        for record in bundle['records']:
            if set(record) - {'review_ref','date','selected_size_code','rented_size_code','profile','truncated','review_text','review_summary'}:
                raise RuntimeFailure('Forbidden historical fields in text bundle')


def tool_spec(role):
    name = 'get_similarity_bundle' if role == 'A1' else 'get_text_bundle'
    return name, {'type': 'function', 'function': {'name': name, 'description': 'Retrieve the single frozen evidence bundle for the supplied case', 'parameters': {'type': 'object', 'properties': {'case_ref': {'type': 'string'}}, 'required': ['case_ref'], 'additionalProperties': False}}}


class Runner:
    def __init__(self, config, evidence, backend, run_dir):
        self.config, self.evidence, self.backend = config, evidence, backend
        self.run_dir = Path(run_dir)
        self.private = private_dir(self.run_dir / 'private')
        self.cache = private_dir(self.run_dir / 'cache')
        self.prompts = {role: resolve(path).read_text() for role, path in config['role_prompts'].items()}

    def role(self, role, packet, bundle=None, manifest=None):
        case = {'case_ref': packet['case_ref']}
        validate_packet(role, packet, bundle)
        key = digest({'role': role, 'model_settings': self.config['runtime'], 'prompt': self.prompts[role], 'config': self.config, 'packet': packet, 'bundle': bundle})
        cache = self.cache / (key + '.json')
        if cache.exists():
            saved = read_json(cache)
            errors = validate(role, saved, case, bundle, manifest, self.config)
            if errors:
                raise RuntimeFailure('Cached output no longer validates')
            return saved
        messages = [{'role': 'system', 'content': self.prompts[role]}, {'role': 'user', 'content': canonical(packet)}]
        write_json(self.private / f'{case["case_ref"]}_{role}_input.json', {'packet': packet, 'bundle': bundle, 'cache_key': key})
        native_roles = getattr(self.backend, 'native_roles', False)
        repair = None
        if not native_roles and role in ('A1', 'A2'):
            name, spec = tool_spec(role)
            tool_message = self.backend.call(role, messages, [spec], name)
            write_json(self.private / f'{case["case_ref"]}_{role}_tool_call.json', {'message': sanitize(canonical(tool_message))})
            calls = tool_message.get('tool_calls', [])
            if len(calls) != 1 or calls[0].get('function', {}).get('name') != name:
                raise RuntimeFailure('Expected exactly one allowed tool call')
            try:
                arguments = json.loads(calls[0]['function']['arguments'])
            except (ValueError, KeyError):
                raise RuntimeFailure('Invalid tool arguments') from None
            if arguments != {'case_ref': case['case_ref']}:
                raise RuntimeFailure('Tool case reference/arguments mismatch')
            messages += [tool_message, {'role': 'tool', 'tool_call_id': calls[0]['id'], 'content': canonical(bundle)}]
        for attempt in range(self.config['runtime']['max_schema_retries_per_role'] + 1):
            response = (self.backend.invoke_role(role, self.prompts[role], packet, bundle, read_json(ROOT/'schemas'/(role+'.json')), repair) if native_roles else self.backend.call(role, messages))
            raw = response.get('content') or ''
            try:
                obj = json.loads(raw)
                errors = validate(role, obj, case, bundle, manifest, self.config)
                if response.get('tool_calls'):
                    errors.append('No further tool calls allowed')
            except (ValueError, TypeError):
                obj, errors = None, ['Response is not a single JSON object']
            if not errors:
                write_json(cache, obj)
                write_json(self.private / f'{case["case_ref"]}_{role}_output.json', obj)
                return obj
            # Original invalid model answer is retained, token-redacted, in restricted logs.
            write_json(self.private / f'{case["case_ref"]}_{role}_invalid_{attempt}.json', {'invalid_output': sanitize(raw), 'errors': errors})
            repair = {'output': raw, 'errors': errors}
            messages += [{'role': 'assistant', 'content': raw}, {'role': 'user', 'content': canonical({'structural_reference_errors': errors, 'instruction': 'Return a repaired JSON object using only the original allowed evidence. No more tools.'})}]
        category = 'invalid_references' if any('reference' in e or 'span' in e or 'bundle_ref' in e for e in errors) else 'invalid_output'
        raise RuntimeFailure(category + ': validation retries exhausted')

    def run_case(self, case):
        allowed = {k: case[k] for k in ('case_ref', 'target')}
        bundles = {'A1': self.evidence.get_similarity_bundle(case), 'A2': self.evidence.get_text_bundle(case)}
        outputs, failures = {}, {}
        def branch(role):
            policy = self.config['similarity'] if role == 'A1' else self.config['text_branch']
            packet = allowed | {'policy': policy, 'allowed_tool': tool_spec(role)[0]}
            return self.role(role, packet, bundle=bundles[role])
        # Separate contexts; scheduling is logged in freeze.json.
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            futures = {role: executor.submit(branch, role) for role in ('A1', 'A2')}
            for role, future in futures.items():
                try:
                    outputs[role] = future.result()
                except RuntimeFailure as exc:
                    failures[role] = str(exc)
                    outputs[role] = {'case_ref': case['case_ref'], 'status': 'runtime_error', 'reason': str(exc)}
        usable = [role for role, output in outputs.items() if output['status'] == 'ok']
        # Only validated outputs contribute sources. Do not pass failed branch bundles to A3.
        sources = []
        if 'A1' not in failures:
            sources += [{k: n[k] for k in ('review_ref', 'profile', 'selected_size_code', 'date', 'compared_features', 'unavailable_features')} for n in bundles['A1']['neighbours']]
        explicit_counts = {l: 0 for l in LABELS}
        if 'A2' not in failures:
            by_ref = {r['review_ref']: r for r in bundles['A2']['records']}
            for signal in outputs['A2']['review_signals']:
                r = by_ref[signal['review_ref']]
                sources.append({k: r[k] for k in ('review_ref', 'profile', 'selected_size_code', 'rented_size_code', 'date', 'truncated')} | {'spans': signal['spans']})
                if signal['direction'] in LABELS and signal['size_context'] == 'selected_size' and signal['applicability'] == 'supported' and signal['spans']:
                    explicit_counts[signal['direction']] += 1
        manifest = {'case_ref': case['case_ref'], 'review_refs': sorted({r['review_ref'] for r in sources}), 'usable_branches': usable, 'sources': sources, 'bundle_refs': {role: bundles[role]['bundle_ref'] for role in outputs if role not in failures}, 'A2_explicit_applicable_counts': explicit_counts}
        packet = allowed | outputs | {'evidence_manifest': manifest, 'policy': {'labels': list(LABELS), 'neither_usable_requires_abstention': True, 'references_must_be_in_manifest': True}}
        write_json(self.private / (case['case_ref'] + '_manifest.json'), manifest)
        try:
            decision = self.role('A3', packet, manifest=manifest)
            result = {'case_ref': case['case_ref'], 'status': decision['status'], 'predicted_fit': decision['predicted_fit'], 'evidence_refs': decision['evidence_refs'], 'branch_failures': failures, 'A1_bundle_ref': bundles['A1']['bundle_ref'], 'A2_bundle_ref': bundles['A2']['bundle_ref'], 'manifest_sha256': digest(manifest), 'error_category': 'invalid_references' if any('invalid_references' in f for f in failures.values()) else ''}
        except RuntimeFailure as exc:
            result = {'case_ref': case['case_ref'], 'status': 'error', 'predicted_fit': None, 'evidence_refs': [], 'branch_failures': failures, 'A1_bundle_ref': bundles['A1']['bundle_ref'], 'A2_bundle_ref': bundles['A2']['bundle_ref'], 'manifest_sha256': digest(manifest), 'error_category': 'invalid_references' if 'invalid_references' in str(exc) or any('invalid_references' in f for f in failures.values()) else 'runtime_error', 'error': str(exc)}
        write_json(self.run_dir / (case['case_ref'] + '_prediction.json'), result)
        return result


def run(config, prepared, output, stage, pilot_run=None):
    if config['runtime']['backend'] == 'codex_cli_chatgpt' and stage != 'pilot':
        raise RuntimeFailure('Final-test inference is not authorized for the native Codex investigation; only one validation case may be considered')
    issues = preflight(config)
    if issues:
        raise RuntimeFailure('Real inference NOT RUN: ' + '; '.join(issues))
    if config['runtime']['backend'] == 'codex_cli_chatgpt':
        from .codex_case import run_single
        return run_single(config, prepared, output, resolve(config['native_codex']['local_fixture_proof']))
    prepared = Path(prepared).resolve()
    m = verify_prepared(prepared, config)
    output = Path(output).resolve()
    if output.exists():
        raise RuntimeFailure('Run version exists; choose a new output. Frozen test cases are never automatically rerun.')
    prompts = {r: resolve(p).read_text() for r, p in config['role_prompts'].items()}
    code_hashes = {str(p.relative_to(ROOT)): file_hash(p) for p in sorted((ROOT/'fit_b').glob('*.py'))}
    schema_hashes = {p.name: file_hash(p) for p in sorted((ROOT/'schemas').glob('*.json'))}
    pilot = {}
    if stage == 'predict':
        if not pilot_run:
            raise RuntimeFailure('A completed pilot run is required before final-test inference')
        pilot = read_json(Path(pilot_run).resolve() / 'completion.json')
        pilot_freeze = read_json(Path(pilot_run).resolve() / 'freeze.json')
        if pilot_freeze['prompts'] != prompts or pilot_freeze['source_code_sha256'] != code_hashes or pilot_freeze.get('schema_hashes') != schema_hashes:
            raise RuntimeFailure('Prompts/source/schemas differ from pilot; validate the changed version before final inference')
        if pilot['stage'] != 'pilot' or pilot['config_sha256'] != digest(config) or pilot['prepared_sha256'] != digest(m) or not pilot['all_cases_recorded']:
            raise RuntimeFailure('Pilot must be complete and match frozen configuration/data')
    split = 'validation' if stage == 'pilot' else 'test'
    # Runtime parses only request projections, not target labels/text. Integrity verification rehashes prepared files locally.
    cases = read_jsonl(prepared / (split + '_requests.jsonl'))
    count = config['evaluation']['pilot_validation_cases' if stage == 'pilot' else 'final_test_max_cases']
    selected = random.Random(config['evaluation']['seed']).sample(cases, min(count, len(cases)))
    output.mkdir(parents=True)
    private_dir(output / 'private')
    write_csv(output / 'scheduled.csv', [{'case_ref': r['case_ref']} for r in selected], ['case_ref'])
    write_json(output / 'selection.json', {'stage': stage, 'seed': config['evaluation']['seed'], 'population': len(cases), 'scheduled': len(selected), 'selected_request_sha256': digest(selected), 'selection_uses_labels': False})
    freeze = {'stage': stage, 'config': config, 'config_sha256': digest(config), 'prepared_sha256': digest(m), 'prompts': prompts, 'prompt_hashes': {r: digest(p) for r, p in prompts.items()}, 'source_code_sha256': code_hashes, 'schema_hashes': schema_hashes, 'timestamp': now(), 'scheduling': 'A1 and A2 thread concurrency, separate contexts; A3 follows validation', 'sampling_caveat': 'temperature=0 does not guarantee deterministic generation'}
    write_json(output / 'freeze.json', freeze)
    training = read_jsonl(prepared / 'private/train.jsonl')
    evidence = Evidence(training, m['training_scales'], config)
    runner = Runner(config, evidence, Backend(config, output, pilot), output)
    predictions = []
    baselines = [{'case_ref': c['case_ref']} | evidence.baselines(c) for c in selected]
    write_csv(output / 'baselines.csv', baselines)
    write_csv(output / 'predictions.csv', [], ['case_ref', 'status', 'predicted_fit'])
    write_jsonl(output / 'predictions.jsonl', [])
    for case in selected:
        try:
            prediction = runner.run_case(case)
        except RuntimeFailure as exc:
            prediction = {'case_ref': case['case_ref'], 'status': 'error', 'predicted_fit': None, 'error_category': 'runtime_error', 'error': str(exc)}
            write_json(output / (case['case_ref'] + '_prediction.json'), prediction)
        predictions.append(prediction)
        # Baselines use training labels only; none is passed to an agent as correctness feedback.
        write_jsonl(output / 'predictions.jsonl', predictions)
        write_csv(output / 'predictions.csv', [{k: r.get(k) for k in ('case_ref', 'status', 'predicted_fit')} for r in predictions])
        write_csv(output / 'baselines.csv', baselines)
    write_json(output / 'completion.json', {'stage': stage, 'config_sha256': digest(config), 'prepared_sha256': digest(m), 'all_cases_recorded': len(predictions) == len(selected), 'scheduled': len(selected), 'model_calls': runner.backend.calls, 'tokens_reserved': runner.backend.tokens, 'created_at': now()})
    return {'stage': stage, 'scheduled': len(selected), 'model_calls': runner.backend.calls}
