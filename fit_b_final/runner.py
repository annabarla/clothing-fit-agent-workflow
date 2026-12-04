"""Resumable role checkpoints around unchanged architecture-B case synthesis."""
from pathlib import Path
import json
from fit_b.common import ROOT, canonical, digest, read_json, read_jsonl
from fit_b.contracts import validate
from fit_b.runtime import Runner, RuntimeFailure, validate_packet
from fit_b_v2.contracts import resolve_a2
from .store import atomic_json, Halt, Pause


class CheckpointRunner(Runner):
    def __init__(self, config, evidence, run_dir, ledger, backend_factory, paused=lambda: False):
        super().__init__(config, evidence, None, run_dir)
        self.ledger = ledger; self.backend_factory = backend_factory; self.paused = paused

    def schema(self, role):
        return read_json(ROOT / (self.config['a2_revision']['schema'] if role == 'A2' else 'schemas/' + role + '.json'))

    def parse(self, role, raw, packet, bundle, manifest):
        try:
            obj = json.loads(raw)
        except (ValueError, TypeError): return None, [], ['Response is not a single JSON object']
        if role == 'A2': return resolve_a2(obj, {'case_ref': packet['case_ref']}, bundle, self.config)
        return obj, [], validate(role, obj, {'case_ref': packet['case_ref']}, bundle, manifest, self.config)

    def quota(self, role, attempt_root):
        path = attempt_root / 'usage.live.jsonl'
        if not path.exists(): raise Halt('Completed response lacks durable usage; cannot safely accept/resume')
        events = read_jsonl(path)
        if not events: raise Halt('Completed response lacks durable usage')
        for usage in events:
            last = usage['last']
            if last['inputTokens'] > self.config['runtime']['max_input_tokens_per_call']:
                raise RuntimeFailure('Observed per-request input target exceeded')
            threshold = self.config['a2_revision']['observed_output_tokens_per_request_by_role'][role]
            if last['outputTokens'] > threshold:
                raise RuntimeFailure(f'Observed {role} per-request output target exceeded ({last["outputTokens"]}>{threshold}, includes reasoning)')

    def role(self, role, packet, bundle=None, manifest=None):
        validate_packet(role, packet, bundle)
        schema = self.schema(role); ref = packet['case_ref']
        fingerprint = digest({'role': role, 'packet': packet, 'bundle': bundle, 'manifest': manifest,
                              'prompt': self.prompts[role], 'schema': schema, 'config': self.config})
        directory = self.run_dir / 'checkpoints' / role
        accepted = directory / 'accepted.json'; terminal = directory / 'failure.json'
        if accepted.exists():
            saved = read_json(accepted)
            if saved['fingerprint'] != fingerprint or digest(saved['output']) != saved['output_sha256']:
                self.ledger.stop('CHECKPOINT_INTEGRITY')
                raise Halt('Completed role checkpoint identity/hash mismatch')
            response = read_json(Path(saved['attempt_root']) / 'model_response.json')['content']
            if digest(response) != saved['raw_response_sha256']:
                self.ledger.stop('CHECKPOINT_INTEGRITY'); raise Halt('Raw response checkpoint changed')
            obj, _, errors = self.parse(role, response, packet, bundle, manifest)
            if errors or obj != saved['output']:
                self.ledger.stop('CHECKPOINT_INTEGRITY'); raise Halt('Completed output no longer validates')
            self.ledger.state(saved['attempt_id'], 'ACCEPTED')
            return obj
        if terminal.exists():
            saved = read_json(terminal)
            if saved['fingerprint'] != fingerprint: raise Halt('Failed checkpoint identity changed')
            raise RuntimeFailure(saved['error'])
        repair = None
        atomic_json(self.private / (ref + '_' + role + '_input.json'), {'packet': packet, 'bundle': bundle, 'fingerprint': fingerprint})
        for ordinal in (1, 2):
            existing = {r['ordinal']: r for r in self.ledger.attempts(ref, role)}.get(ordinal)
            if existing and existing['state'] == 'INVALID':
                attempt_root = self.run_dir / 'attempts' / role / str(ordinal)
                invalid = read_json(attempt_root / 'validation.json')
                repair = {'output': read_json(attempt_root / 'model_response.json')['content'], 'errors': invalid['errors']}
                continue
            if existing and existing['state'] in ('FAILED', 'INTERRUPTED_UNKNOWN_USAGE'):
                raise RuntimeFailure(existing['error'] or 'Prior attempt failed; no transport/correctness retry')
            if self.paused(): raise Pause('Graceful pause requested; pending role remains resumable')
            attempt = self.ledger.reserve(ref, role, ordinal)
            identity = attempt['id']; attempt_root = self.run_dir / 'attempts' / role / str(ordinal)
            attempt_root.mkdir(parents=True, exist_ok=True)
            if attempt['state'] == 'DISPATCHED':
                self.ledger.uncertain(identity, 'Ambiguous in-flight attempt; no regeneration')
                raise Halt('Unreconciled in-flight usage')
            try:
                response_path = attempt_root / 'model_response.json'
                if attempt['state'] in ('TRANSPORT_COMPLETE', 'RESPONSE_RECOVERABLE', 'ACCEPTED'):
                    raw = read_json(response_path)['content']
                else:
                    backend = self.backend_factory(self.config, attempt_root, self.ledger, identity)
                    response = backend.invoke_role(role, self.prompts[role], packet, bundle, schema, repair)
                    raw = response.get('content') or ''
                    if not response_path.exists(): atomic_json(response_path, {'content': raw})
                    if response.get('tool_calls'): raise RuntimeFailure('No extra tool calls permitted')
                self.quota(role, attempt_root)
                obj, proofs, errors = self.parse(role, raw, packet, bundle, manifest)
                atomic_json(attempt_root / 'validation.json', {'fingerprint': fingerprint, 'errors': errors,
                    'code_derived_offsets': proofs, 'raw_response_sha256': digest(raw),
                    'source_bundle_sha256': digest(bundle), 'semantic_correctness_assessed': False})
                if not errors:
                    atomic_json(accepted, {'fingerprint': fingerprint, 'output': obj, 'output_sha256': digest(obj),
                        'raw_response_sha256': digest(raw), 'attempt_root': str(attempt_root), 'attempt_id': identity})
                    self.ledger.state(identity, 'ACCEPTED')
                    atomic_json(self.private / (ref + '_' + role + '_output.json'), obj)
                    return obj
                self.ledger.state(identity, 'INVALID')
                repair = {'output': raw, 'errors': errors}
            except Exception as exc:
                message = str(exc) if isinstance(exc, RuntimeFailure) else 'Execution exception: ' + type(exc).__name__
                if isinstance(exc, Halt): self.ledger.stop(message)
                self.ledger.fail(identity, message)
                atomic_json(terminal, {'fingerprint': fingerprint, 'error': message})
                raise RuntimeFailure(message) from None
        error = 'invalid_references_or_output: one mechanical repair exhausted'
        atomic_json(terminal, {'fingerprint': fingerprint, 'error': error})
        raise RuntimeFailure(error)
