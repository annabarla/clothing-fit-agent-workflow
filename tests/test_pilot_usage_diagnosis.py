"""Synthetic regression checks for existing native usage semantics; no model calls."""
import importlib.util
import tempfile
import threading
import unittest
from pathlib import Path

from fit_b.codex_native import CodexBackend
from fit_b.runtime import RuntimeFailure

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pilot_diagnosis', ROOT / 'tools/diagnose_pilot_a2.py')
diagnosis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnosis)


class UsageDiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        b = self.backend = CodexBackend.__new__(CodexBackend)
        b.lock = threading.Lock()
        b.tokens = b.observed_requests = 0
        b.calls = 1
        b.poisoned = False
        b.run_dir = Path(self.temp.name)
        b.r = {'max_total_tokens': 1000000, 'max_model_calls_total': 1000,
               'max_input_tokens_per_call': 8000, 'max_output_tokens_per_call': 1200}

    def account(self, previous, total, output, reasoning=0, input_tokens=100):
        self.backend._account_usage({'totalTokens': previous}, {'totalTokens': total},
                                    {'inputTokens': input_tokens, 'outputTokens': output,
                                     'reasoningOutputTokens': reasoning})

    def test_exact_1200_is_allowed(self):
        self.account(0, 1300, 1200, 700)
        self.assertEqual(self.backend.tokens, 1300)

    def test_reasoning_is_included_not_subtracted_or_added_twice(self):
        with self.assertRaisesRegex(RuntimeFailure, 'per-request'):
            self.account(0, 1742, 1642, 703)
        self.assertEqual(self.backend.tokens, 1742)

    def test_tool_and_final_request_not_combined_for_per_request_limit(self):
        self.account(0, 1000, 900)
        self.account(1000, 2000, 900)
        self.assertEqual(self.backend.observed_requests, 2)
        self.assertEqual(self.backend.tokens, 2000)

    def test_repeated_cumulative_notification_not_double_counted(self):
        self.account(0, 1000, 900)
        self.account(1000, 1000, 900)
        self.assertEqual(self.backend.tokens, 1000)
        self.assertEqual(self.backend.observed_requests, 1)

    def test_input_overrun_is_distinct_from_output(self):
        with self.assertRaisesRegex(RuntimeFailure, 'per-request'):
            self.account(0, 8102, 101, input_tokens=8001)

    def test_total_limit_stops_further_role_turns(self):
        self.backend.r['max_total_tokens'] = 100
        with self.assertRaisesRegex(RuntimeFailure, 'total usage'):
            self.account(0, 101, 1)
        self.assertTrue(self.backend.poisoned)

    def test_no_reasoning_double_count_in_saved_step_analysis(self):
        last = {'inputTokens': 4259, 'outputTokens': 1642,
                'reasoningOutputTokens': 703, 'totalTokens': 5901}
        event = {'method': 'thread/tokenUsage/updated', 'params': {'tokenUsage': {
            'last': last, 'total': last}}}
        rows = diagnosis.usage_steps([event, event])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['non_reasoning_remainder'], 939)
        self.assertEqual(rows[0]['total_delta'], 5901)

    def test_span_occurrence_does_not_repair_wrong_offsets(self):
        obj = {'review_signals': [{'review_ref': 'synthetic_review', 'spans': [
            {'field': 'review_text', 'start': 0, 'end': 4, 'quote': 'tight'}]}]}
        bundle = {'records': [{'review_ref': 'synthetic_review', 'review_text': 'tight'}]}
        check = diagnosis.span_checks(obj, bundle)[0]
        self.assertFalse(check['exact_match'])
        self.assertEqual(check['exact_quote_occurrence_offsets'], [0])
        self.assertEqual(obj['review_signals'][0]['spans'][0]['end'], 4)


if __name__ == '__main__':
    unittest.main()
