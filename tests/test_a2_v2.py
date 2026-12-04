"""Synthetic tests of v2 exact quoting, budget dispatch, isolation and A1 reuse."""
from copy import deepcopy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from fit_b.common import *
from fit_b.evidence import Evidence
from fit_b.contracts import validate
from fit_b.runtime import RuntimeFailure, tool_spec, validate_packet
from fit_b_v2.contracts import resolve_a2, unique_offset
from fit_b_v2.runtime import BackendV2, RunnerV2, check_reuse
from test_pipeline import row, request, a1, a2
from tools.run_codex_diagnostic_pilot import FrozenEvidence, NoGoldDuringInference
from tools.score_codex_diagnostic_pilot import verify_output_freeze


class A2V2Checks(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT / 'config/project_B.codex-diagnostic-six-v2.json')
        self.case = request(row(99, date='2018-01-01'))
        self.ev = Evidence([row(i) for i in (1, 2, 3)], {'height_cm': 10, 'weight_kg': 10}, self.cfg)
        self.bundle = self.ev.get_text_bundle(self.case)
        self.raw = a2(self.bundle, self.cfg)
        for signal in self.raw['review_signals']:
            for span in signal['spans']:
                del span['start']; del span['end']

    def resolve(self, raw=None):
        return resolve_a2(raw or self.raw, self.case, self.bundle, self.cfg)

    def test_unique_quotes_resolve_and_do_not_mutate_raw(self):
        before = deepcopy(self.raw)
        derived, proofs, errors = self.resolve()
        self.assertFalse(errors)
        self.assertEqual(self.raw, before)
        self.assertEqual(len(proofs), 3)
        self.assertEqual(derived['review_signals'][0]['spans'][0]['end'], 4)
        self.assertFalse(validate('A2', derived, self.case, bundle=self.bundle, config=self.cfg))

    def test_missing_quote_is_rejected(self):
        self.raw['review_signals'][0]['spans'][0]['quote'] = 'Synthetic absent quote'
        self.assertIn('quote_missing', ' '.join(self.resolve()[2]))

    def test_ambiguous_quote_is_rejected(self):
        self.bundle['records'][0]['review_text'] = 'Fits Fits'
        self.assertIn('quote_ambiguous', ' '.join(self.resolve()[2]))

    def test_overlapping_occurrences_are_ambiguous(self):
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            unique_offset('aaaa', 'aaa')

    def test_case_whitespace_unicode_not_normalized(self):
        for text, quote in [('Fit', 'fit'), ('fits  well', 'fits well'), ('e\u0301', 'é')]:
            with self.assertRaisesRegex(ValueError, 'missing'):
                unique_offset(text, quote)
        self.assertEqual(unique_offset('😀é fit', 'fit'), (3, 6))

    def test_quote_field_is_not_switched_to_find_match(self):
        self.raw['review_signals'][0]['spans'][0]['field'] = 'review_summary'
        self.assertIn('quote_missing', ' '.join(self.resolve()[2]))

    def test_model_generated_offsets_are_forbidden(self):
        self.raw['review_signals'][0]['spans'][0]['start'] = 0
        self.assertIn('extra fields', ' '.join(self.resolve()[2]))

    def test_duplicate_missing_or_unknown_review_rejected(self):
        for mode in ('duplicate', 'missing', 'unknown'):
            raw = deepcopy(self.raw)
            if mode == 'duplicate': raw['review_signals'].append(deepcopy(raw['review_signals'][0]))
            if mode == 'missing': raw['review_signals'].pop()
            if mode == 'unknown': raw['review_signals'][0]['review_ref'] = 'synthetic_unknown'
            self.assertTrue(self.resolve(raw)[2], mode)

    def test_empty_quote_or_wrong_field_rejected_by_schema(self):
        for value in ({'field': 'review_text', 'quote': ''}, {'field': 'label', 'quote': 'fit'}):
            raw = deepcopy(self.raw); raw['review_signals'][0]['spans'][0] = value
            self.assertTrue(self.resolve(raw)[2])

    def test_status_not_forced_by_matching_quotes(self):
        self.raw['status'] = 'ok'
        for signal in self.raw['review_signals']:
            signal['applicability'] = 'unclear'
        self.assertIn('status inconsistent', ' '.join(self.resolve()[2]))

    def test_empty_or_unclear_evidence_can_abstain(self):
        self.raw.update({'review_signals': [], 'status': 'insufficient_evidence'})
        self.bundle['records'] = []
        self.assertFalse(self.resolve()[2])

    def budget_backend(self, role):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        backend = BackendV2.__new__(BackendV2)
        backend.config = self.cfg; backend.r = self.cfg['runtime']; backend.run_dir = Path(temp.name)
        backend.lock = threading.Lock(); backend.role_context = threading.local(); backend.role_context.role = role
        backend.tokens = backend.observed_requests = 0; backend.calls = 1; backend.poisoned = False
        backend.stage_budget = None
        return backend

    def account(self, b, output, reasoning=0, previous=0, total=None):
        b._account_usage({'totalTokens': previous}, {'totalTokens': total or previous + 100 + output},
            {'inputTokens': 100, 'outputTokens': output, 'reasoningOutputTokens': reasoning})

    def test_a2_threshold_includes_reasoning_and_boundary(self):
        b = self.budget_backend('A2'); self.account(b, 2400, reasoning=1000)
        with self.assertRaisesRegex(RuntimeFailure, '2401>2400'):
            self.account(b, 2401, reasoning=1000)

    def test_a1_a3_threshold_unchanged(self):
        for role in ('A1', 'A3'):
            b = self.budget_backend(role); self.account(b, 1200)
            with self.assertRaisesRegex(RuntimeFailure, '1201>1200'):
                self.account(b, 1201)

    def test_usage_no_double_count_or_cumulative_rejection(self):
        b = self.budget_backend('A2')
        self.account(b, 1500, 500, total=1600)
        self.account(b, 1500, 500, previous=1600, total=3200)
        self.account(b, 1500, 500, previous=3200, total=3200)
        self.assertEqual(b.tokens, 3200); self.assertEqual(b.observed_requests, 2)

    def test_stage_and_input_limits_still_apply(self):
        b = self.budget_backend('A2'); b.r = b.r | {'max_total_tokens': 100}
        with self.assertRaisesRegex(RuntimeFailure, 'total usage'):
            self.account(b, 1)
        self.assertTrue(b.poisoned)
        b = self.budget_backend('A2')
        with self.assertRaisesRegex(RuntimeFailure, 'input target'):
            b._account_usage({}, {'totalTokens': 8002}, {'inputTokens': 8001, 'outputTokens': 1})

    def test_exact_a1_reuse_and_changed_settings_refused(self):
        bundle = self.ev.get_similarity_bundle(self.case)
        packet = {'case_ref': self.case['case_ref'], 'target': self.case['target']}
        out = a1(bundle)
        original = {'model': 'synthetic', 'packet': packet, 'prompt': 'A1', 'bundle': bundle}
        self.assertEqual(check_reuse(original, deepcopy(original), out, packet, bundle, self.cfg), out)
        for key in original:
            changed = deepcopy(original); changed[key] = 'DIFFERENT'
            with self.assertRaisesRegex(RuntimeFailure, 'fingerprint'):
                check_reuse(original, changed, out, packet, bundle, self.cfg)

    def test_runner_reuses_a1_without_backend_dispatch(self):
        bundle = self.ev.get_similarity_bundle(self.case)
        packet = {k: self.case[k] for k in ('case_ref', 'target')} | {'policy': self.cfg['similarity'], 'allowed_tool': 'get_similarity_bundle'}
        out = a1(bundle)
        reuse = {'packet_sha256': digest(packet), 'bundle_sha256': digest(bundle),
                 'expected_fingerprint': {'model': 'synthetic'}, 'actual_fingerprint': {'model': 'synthetic'}, 'output': out}
        class NoCalls:
            def invoke_role(self, *args, **kwargs): raise AssertionError('A1 cache must not call a model')
        with tempfile.TemporaryDirectory() as temp:
            runner = RunnerV2(self.cfg, self.ev, NoCalls(), temp, reuse)
            self.assertEqual(runner.role('A1', packet, bundle), out)
            receipt = read_json(Path(temp) / 'private' / (self.case['case_ref'] + '_A1_reuse_receipt.json'))
            self.assertEqual(receipt['new_model_calls'], 0)

    def test_privacy_and_gold_gates_retained(self):
        packet = {'case_ref': self.case['case_ref'], 'target': self.case['target'] | {'actual_fit': 'synthetic_hidden'}}
        with self.assertRaises(RuntimeFailure): validate_packet('A2', packet, self.bundle)
        guard = NoGoldDuringInference()
        for path in ('/tmp/gold.csv', '/tmp/private/validation_gold.csv', '/tmp/private/validation.jsonl'):
            with self.assertRaises(PermissionError): guard.hook('open', (path, 'r', 0))

    def test_scoring_requires_all_frozen_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            write_json(Path(temp) / 'outputs_frozen.json', {'scheduled_cases': 5})
            with self.assertRaises(ValueError): verify_output_freeze(temp)

    def test_structural_repair_raw_and_derived_remain_separate(self):
        first = deepcopy(self.raw); first['review_signals'][0]['spans'][0]['quote'] = 'absent'
        owner = self
        class FakeBackend:
            def __init__(self): self.requests = []
            def invoke_role(self, role, prompt, packet, bundle, schema, repair=None):
                self.requests.append(repair)
                return {'content': canonical(first if repair is None else owner.raw)}
        with tempfile.TemporaryDirectory() as temp:
            backend = FakeBackend(); runner = RunnerV2(self.cfg, self.ev, backend, temp)
            packet = {k: self.case[k] for k in ('case_ref', 'target')} | {'policy': self.cfg['text_branch'], 'allowed_tool': 'get_text_bundle'}
            output = runner.role('A2', packet, self.bundle)
            self.assertEqual(len(backend.requests), 2)
            self.assertIn('quote_missing', ' '.join(backend.requests[1]['errors']))
            raw = read_json(Path(temp) / 'private' / (self.case['case_ref'] + '_A2_model_output.json'))
            self.assertNotIn('start', raw['review_signals'][0]['spans'][0])
            self.assertIn('start', output['review_signals'][0]['spans'][0])
            self.assertTrue((Path(temp) / 'private' / (self.case['case_ref'] + '_A2_model_attempt_1.txt')).exists())


if __name__ == '__main__': unittest.main()
