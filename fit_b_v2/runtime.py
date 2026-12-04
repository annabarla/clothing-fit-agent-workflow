"""Isolated v2 extensions; original A1/A3 policies and native harness unchanged."""
from copy import deepcopy
import json
import threading
from fit_b.common import ROOT, canonical, digest, read_json, write_json
from fit_b.codex_native import CodexBackend
from fit_b.contracts import validate
from fit_b.runtime import Runner, RuntimeFailure, validate_packet
from .contracts import resolve_a2


def check_reuse(expected, actual, output, packet, bundle, config):
    if expected != actual:
        raise RuntimeFailure('A1 exact reuse fingerprint differs')
    errors = validate('A1', output, {'case_ref': packet['case_ref']}, bundle=bundle, config=config)
    if errors:
        raise RuntimeFailure('A1 saved output fails unchanged validator')
    return deepcopy(output)


class BackendV2(CodexBackend):
    def __init__(self, config, run_dir, budget=None, fixture_provider=None):
        super().__init__(config, run_dir, fixture_provider)
        self.stage_budget = budget
        self.role_context = threading.local()
        thresholds = config['a2_revision']['observed_output_tokens_per_request_by_role']
        if thresholds != {'A1': 1200, 'A2': 2400, 'A3': 1200}:
            raise RuntimeFailure('Unexpected v2 role thresholds')
        write_json(self.run_dir / 'v2_limit_contract.json', {
            'adapter_version': 'B-native-A2-v2', 'observed_output_thresholds': thresholds,
            'includes_reasoning': True, 'backend_enforced_generation_limit': False,
            'enforcement': 'Reject after observed per-request overrun; cannot prevent already consumed tokens',
            'other_controls': 'Inherited unchanged native tool/context/payload/time/turn/privacy controls'})

    def invoke_role(self, role, prompt, packet, bundle, schema, repair=None):
        self.role_context.role = role
        if self.stage_budget:
            self.stage_budget.reserve()
        # Only A2's model-facing schema changes. Base harness/security is reused.
        if role == 'A2':
            schema = read_json(ROOT / self.config['a2_revision']['schema'])
        return super().invoke_role(role, prompt, packet, bundle, schema, repair)

    def _account_usage(self, previous, total, last):
        delta = max(0, total.get('totalTokens', 0) - previous.get('totalTokens', 0))
        if not delta:
            return
        role = self.role_context.role
        threshold = self.config['a2_revision']['observed_output_tokens_per_request_by_role'][role]
        with self.lock:
            self.tokens += delta
            self.observed_requests += 1
            if self.tokens > self.r['max_total_tokens'] or self.observed_requests > self.r['max_model_calls_total']:
                self.poisoned = True
            write_json(self.run_dir / 'native_usage.json', {
                'started_role_turns': self.calls, 'observed_usage_updates': self.observed_requests,
                'observed_total_tokens': self.tokens, 'stop_after_observed_total_overrun': self.poisoned,
                'request_count_limitation': 'Observed notifications, not a guarantee of hidden backend request counts'})
        if self.stage_budget:
            self.stage_budget.observe(delta)
        if self.poisoned:
            raise RuntimeFailure('Observed native total usage target exceeded; no further role turns allowed')
        if last.get('inputTokens', 0) > self.r['max_input_tokens_per_call']:
            raise RuntimeFailure(f'Observed native {role} input target exceeded ({last["inputTokens"]}>8000)')
        if last.get('outputTokens', 0) > threshold:
            raise RuntimeFailure(f'Observed native {role} output target exceeded ({last["outputTokens"]}>{threshold}, includes reasoning)')


class RunnerV2(Runner):
    def __init__(self, config, evidence, backend, run_dir, reuse=None):
        super().__init__(config, evidence, backend, run_dir)
        self.reuse = reuse

    def role(self, role, packet, bundle=None, manifest=None):
        if role == 'A1' and self.reuse:
            validate_packet(role, packet, bundle)
            reuse = self.reuse
            if digest(packet) != reuse['packet_sha256'] or digest(bundle) != reuse['bundle_sha256']:
                raise RuntimeFailure('Frozen A1 reuse packet/bundle differs')
            obj = check_reuse(reuse['expected_fingerprint'], reuse['actual_fingerprint'],
                              reuse['output'], packet, bundle, self.config)
            write_json(self.private / (packet['case_ref'] + '_A1_input.json'),
                       {'packet': packet, 'bundle': bundle, 'origin': 'exact_v1_cache_reuse'})
            write_json(self.private / (packet['case_ref'] + '_A1_output.json'), obj)
            write_json(self.private / (packet['case_ref'] + '_A1_reuse_receipt.json'),
                       {k: v for k, v in reuse.items() if k != 'output'} |
                       {'reused_output_sha256': digest(obj), 'new_model_calls': 0})
            return obj
        if role != 'A2':
            return super().role(role, packet, bundle, manifest)
        validate_packet(role, packet, bundle)
        ref = packet['case_ref']
        write_json(self.private / (ref + '_A2_input.json'), {'packet': packet, 'bundle': bundle})
        repair = None
        for attempt in range(self.config['runtime']['max_schema_retries_per_role'] + 1):
            response = self.backend.invoke_role(role, self.prompts[role], packet, bundle,
                read_json(ROOT / self.config['a2_revision']['schema']), repair)
            raw_text = response.get('content') or ''
            # Preserve exact model text before parsing/resolution, including invalid
            # outputs. No offsets are injected into these original text files.
            raw_path = self.private / f'{ref}_A2_model_attempt_{attempt + 1}.txt'
            raw_path.write_text(raw_text)
            try:
                raw = json.loads(raw_text)
                derived, proofs, errors = resolve_a2(raw, {'case_ref': ref}, bundle, self.config)
            except (ValueError, TypeError):
                raw, derived, proofs, errors = None, None, [], ['Response is not a single JSON object']
            if response.get('tool_calls'):
                errors.append('No further tool calls allowed')
            write_json(self.private / f'{ref}_A2_resolution_attempt_{attempt + 1}.json', {
                'raw_text_sha256': digest(raw_text), 'source_bundle_sha256': digest(bundle),
                'offsets_origin': 'deterministic_code_v2', 'proofs': proofs, 'errors': errors,
                'semantic_correctness_assessed': False})
            if not errors:
                write_json(self.private / (ref + '_A2_model_output.json'), raw)
                write_json(self.private / (ref + '_A2_output.json'), derived)
                return derived
            write_json(self.private / f'{ref}_A2_invalid_{attempt}.json',
                       {'invalid_output': raw_text, 'errors': errors})
            repair = {'output': raw_text, 'errors': errors}
        category = 'invalid_references' if any('quote_' in e or 'reference' in e for e in errors) else 'invalid_output'
        raise RuntimeFailure(category + ': v2 A2 validation repairs exhausted: ' + '; '.join(errors))
