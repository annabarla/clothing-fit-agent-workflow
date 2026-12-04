"""Software-only synthetic checks; no CLI process, runtime agent or real gold."""
import contextlib
from copy import deepcopy
import io
import inspect
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from fit_b.common import *
from fit_b.evidence import Evidence
from fit_b.runtime import RuntimeFailure
from fit_b_final.store import Ledger, RunLock, atomic_json, append_event, Halt
from fit_b_final.runner import CheckpointRunner
from fit_b_final.native import DurableAppServer, FinalBackend
from fit_b.codex_native import CodexBackend
from tools.final_experiment import choose, execute, verify_frozen, NoGold, status
from tools.score_final_experiment import verify_outputs, score
from test_pipeline import row, request, a1, a2


class SimulatedCrash(BaseException): pass


class ScriptedFactory:
    def __init__(self, crash=None, invalid=False, overrun=False):
        self.calls = []; self.crash = crash; self.invalid = invalid; self.overrun = overrun
        self.lock = threading.Lock()

    def __call__(self, config, root, ledger, identity):
        owner = self
        class Scripted:
            def invoke_role(self, role, prompt, packet, bundle, schema, repair=None):
                with owner.lock: owner.calls.append((packet['case_ref'], role, bool(repair)))
                ledger.dispatched(identity)
                if role == 'A1': obj = a1(bundle)
                elif role == 'A2':
                    obj = a2(bundle, config)
                    for signal in obj['review_signals']:
                        for span in signal['spans']: del span['start']; del span['end']
                    if owner.invalid and not repair: obj['review_signals'][0]['spans'][0]['quote'] = 'SYNTHETIC ABSENT'
                else:
                    obj = {'case_ref': packet['case_ref'], 'status': 'answered', 'predicted_fit': 'fit',
                           'evidence_refs': packet['evidence_manifest']['review_refs'][:1],
                           'rationale': 'Synthetic scripted fixture, not real inference.', 'limitations': [], 'abstention_reason': None}
                if role in ('A1', 'A2') and repair is None:
                    usage = {'last': {'inputTokens': 100, 'outputTokens': 20, 'reasoningOutputTokens': 0},
                             'total': {'totalTokens': 120}, 'final_message_seen': False}
                    append_event(root / 'usage.live.jsonl', usage); ledger.observe(identity, usage['total'])
                atomic_json(root / 'model_response.json', {'content': canonical(obj)})
                final_output = 2401 if owner.overrun and role == 'A2' else 60
                final_total = 200 + final_output + (120 if role in ('A1', 'A2') and repair is None else 0)
                usage = {'last': {'inputTokens': 200, 'outputTokens': final_output, 'reasoningOutputTokens': 0},
                         'total': {'totalTokens': final_total}, 'final_message_seen': True}
                append_event(root / 'usage.live.jsonl', usage); ledger.observe(identity, usage['total'], True)
                atomic_json(root / 'transport_completion.json', {'turn': {'status': 'completed'}}); ledger.complete(identity)
                if owner.crash == (packet['case_ref'], role):
                    owner.crash = None; raise SimulatedCrash()
                return {'content': canonical(obj)}
        return Scripted()


class FinalChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = load_config(ROOT / 'config/project_B.final-150-v1.json')
        self.case = request(row(101, date='2018-01-01'))
        self.ev = Evidence([row(i, review_text='Fits well at the waist.') for i in (1, 2, 3)], {'height_cm': 10, 'weight_kg': 10}, self.cfg)

    def ledger(self, config=None): return Ledger(self.root / 'ledger.sqlite3', config or self.cfg)

    def runner(self, factory, ledger=None):
        return CheckpointRunner(self.cfg, self.ev, self.root / 'case', ledger or self.ledger(), factory)

    def packet(self, role):
        return {k: self.case[k] for k in ('case_ref', 'target')} | {
            'policy': self.cfg['text_branch' if role == 'A2' else 'similarity'],
            'allowed_tool': 'get_text_bundle' if role == 'A2' else 'get_similarity_bundle'}

    def test_uniform_selection_fixed_seed_order_independent_no_evidence_filter(self):
        requests = [{'case_ref': f'synthetic_{i:04}', 'gold_sentinel': i % 3, 'evidence_available': i % 2} for i in range(300)]
        chosen = choose(requests)
        self.assertEqual(chosen, choose(list(reversed(requests))))
        changed = [r | {'gold_sentinel': 99, 'evidence_available': False} for r in requests]
        self.assertEqual([r['case_ref'] for r in chosen], [r['case_ref'] for r in choose(changed)])
        self.assertEqual(len({r['case_ref'] for r in chosen}), 150)
        self.assertTrue(any(not r['evidence_available'] for r in chosen))

    def test_duplicate_population_rejected(self):
        with self.assertRaises(ValueError): choose([{'case_ref': 'duplicate'}] * 200)

    def test_cumulative_usage_resume_highwater_duplicates(self):
        ledger = self.ledger(); identity = ledger.reserve('synthetic', 'A2', 1)['id']
        ledger.observe(identity, {'totalTokens': 120}); ledger.observe(identity, {'totalTokens': 380}, True)
        resumed = self.ledger(); resumed.observe(identity, {'totalTokens': 380}, True)
        self.assertEqual(resumed.snapshot()['observed_tokens'], 380)
        self.assertEqual(resumed.snapshot()['observed_usage_updates'], 2)

    def test_uncommitted_usage_journal_replayed_once(self):
        ledger = self.ledger(); identity = ledger.reserve('synthetic', 'A2', 1)['id']; ledger.dispatched(identity)
        directory = self.root / 'cases/synthetic/attempts/A2/1'
        atomic_json(directory / 'model_response.json', {'content': '{}'})
        append_event(directory / 'usage.live.jsonl', {'total': {'totalTokens': 380}, 'final_message_seen': True})
        ledger.replay_journals(self.root); ledger.replay_journals(self.root); ledger.reconcile_orphans()
        self.assertEqual(ledger.snapshot()['observed_tokens'], 380)
        self.assertEqual(ledger.get(identity)['state'], 'RESPONSE_RECOVERABLE')

    def test_ambiguous_inflight_attempt_blocks_without_resend(self):
        ledger = self.ledger(); identity = ledger.reserve('synthetic', 'A1', 1)['id']; ledger.dispatched(identity)
        ledger.reconcile_orphans()
        self.assertEqual(ledger.snapshot()['halt'], 'UNRECONCILED_INFLIGHT_USAGE')
        with self.assertRaises(Halt): ledger.reserve('another', 'A1', 1)

    def test_torn_usage_tail_does_not_invent_consumption(self):
        ledger = self.ledger(); identity = ledger.reserve('synthetic', 'A1', 1)['id']; ledger.dispatched(identity)
        p = self.root / 'cases/synthetic/attempts/A1/1/usage.live.jsonl'; p.parent.mkdir(parents=True)
        p.write_text('{"total":')
        ledger.replay_journals(self.root); ledger.reconcile_orphans()
        self.assertEqual(ledger.snapshot()['observed_tokens'], 0)
        self.assertTrue(ledger.snapshot()['halt'])

    def test_only_mechanical_failure_can_reserve_repair(self):
        ledger = self.ledger()
        with self.assertRaises(Halt): ledger.reserve('synthetic', 'A2', 2)
        first = ledger.reserve('synthetic', 'A2', 1); ledger.state(first['id'], 'FAILED', 'transport')
        with self.assertRaises(Halt): ledger.reserve('synthetic', 'A2', 2)
        ledger.state(first['id'], 'INVALID'); ledger.reserve('synthetic', 'A2', 2)
        with self.assertRaises(Halt): ledger.reserve('synthetic', 'A2', 3)

    def test_900_context_1200_update_reservations_cover_exact_retry_policy(self):
        ledger = self.ledger()
        for i in range(150):
            for role in ('A1', 'A2', 'A3'):
                first = ledger.reserve(str(i), role, 1); ledger.state(first['id'], 'INVALID')
                ledger.reserve(str(i), role, 2)
        self.assertEqual(ledger.snapshot()['reserved_role_attempts'], 900)
        self.assertEqual(ledger.snapshot()['reserved_usage_updates'], 1200)
        with self.assertRaises(Halt): ledger.reserve('extra', 'A1', 1)

    def test_token_overrun_commits_observed_usage_before_stop(self):
        cfg = deepcopy(self.cfg); cfg['runtime']['max_total_tokens'] = 100
        ledger = self.ledger(cfg); identity = ledger.reserve('synthetic', 'A1', 1)['id']
        with self.assertRaises(Halt): ledger.observe(identity, {'totalTokens': 101})
        self.assertEqual(self.ledger(cfg).snapshot()['observed_tokens'], 101)
        with self.assertRaises(Halt): ledger.reserve('other', 'A2', 1)

    def test_lock_rejects_second_runner(self):
        with RunLock(self.root / 'lock'):
            with self.assertRaises(Halt):
                with RunLock(self.root / 'lock'): pass

    def test_valid_outputs_reused_without_regeneration(self):
        factory = ScriptedFactory(); runner = self.runner(factory)
        result = runner.run_case(self.case)
        paths = list((self.root / 'case/checkpoints').glob('*/accepted.json'))
        before = {str(p): file_hash(p) for p in paths}
        repeated = self.runner(factory).run_case(self.case)
        self.assertEqual(result, repeated); self.assertEqual(len(factory.calls), 3)
        self.assertEqual(before, {str(p): file_hash(p) for p in paths})

    def test_raw_complete_response_recovers_after_crash_without_new_call(self):
        factory = ScriptedFactory(crash=(self.case['case_ref'], 'A2'))
        runner = self.runner(factory); packet = self.packet('A2'); bundle = self.ev.get_text_bundle(self.case)
        with self.assertRaises(SimulatedCrash): runner.role('A2', packet, bundle)
        resumed = self.runner(factory); resumed.ledger.replay_journals(self.root / 'unused')
        result = resumed.role('A2', packet, bundle)
        self.assertEqual(result['status'], 'ok'); self.assertEqual(len(factory.calls), 1)

    def test_one_structural_repair_raw_and_derived_remain_separate(self):
        factory = ScriptedFactory(invalid=True); runner = self.runner(factory)
        output = runner.role('A2', self.packet('A2'), self.ev.get_text_bundle(self.case))
        self.assertEqual(len(factory.calls), 2); self.assertEqual(factory.calls[-1][2], True)
        raw = read_json(self.root / 'case/attempts/A2/2/model_response.json')['content']
        self.assertNotIn('start', json.loads(raw)['review_signals'][0]['spans'][0])
        self.assertIn('start', output['review_signals'][0]['spans'][0])

    def test_usage_failure_is_terminal_no_repair(self):
        factory = ScriptedFactory(overrun=True); runner = self.runner(factory)
        with self.assertRaisesRegex(RuntimeFailure, '2401>2400'):
            runner.role('A2', self.packet('A2'), self.ev.get_text_bundle(self.case))
        with self.assertRaises(RuntimeFailure): runner.role('A2', self.packet('A2'), self.ev.get_text_bundle(self.case))
        self.assertEqual(len(factory.calls), 1)

    def test_changed_packet_cannot_reuse_checkpoint(self):
        factory = ScriptedFactory(); runner = self.runner(factory); packet = self.packet('A1'); bundle = self.ev.get_similarity_bundle(self.case)
        runner.role('A1', packet, bundle); changed = deepcopy(packet); changed['target']['weight_kg'] += 1
        with self.assertRaises(Halt): runner.role('A1', changed, bundle)
        self.assertEqual(len(factory.calls), 1)

    def test_source_tampering_and_scoring_before_freeze_rejected(self):
        with self.assertRaises(FileNotFoundError): verify_outputs(self.root)
        with self.assertRaises(ValueError): score(self.root, self.root, self.root / 'scores', False)
        guard = NoGold()
        for p in ('/tmp/test_gold.csv', '/tmp/gold.csv', '/tmp/private/test.jsonl', '/tmp/data/raw/source.json'):
            with self.assertRaises(PermissionError): guard.hook('open', (p, 'r', 0))
        guard.hook('open', ('/tmp/test_requests.jsonl', 'r', 0))

    def make_experiment(self):
        run = self.root / 'experiment'; run.mkdir()
        cases = [request(row(i, date='2018-01-01')) for i in range(101, 251)]
        write_csv(run / 'scheduled.csv', [{'case_ref': c['case_ref']} for c in cases])
        atomic_json(run / 'selection.json', {'selected_case_refs': [c['case_ref'] for c in cases]})
        atomic_json(run / 'experiment.json', {'state': 'PREPARED_NOT_STARTED'})
        plans = []
        for c in cases:
            d = run / 'inputs' / c['case_ref']; d.mkdir(parents=True)
            atomic_json(d / 'request.json', c); atomic_json(d / 'similarity_bundle.json', self.ev.get_similarity_bundle(c)); atomic_json(d / 'text_bundle.json', self.ev.get_text_bundle(c))
            plans.append({'case_ref': c['case_ref'], 'blocked_input': False})
        write_jsonl(run / 'case_plan.jsonl', plans)
        atomic_json(run / 'freeze.json', {'config': self.cfg, 'config_sha256': digest(self.cfg), 'source_sha256': {}, 'input_sha256': {}, 'pilot_sha256': {}, 'permitted_data_sha256': {}})
        return run

    def test_preparation_does_not_authorize_execution(self):
        run = self.make_experiment()
        with self.assertRaisesRegex(Halt, 'authorize-inference'): execute(run, False, ScriptedFactory())
        self.assertFalse((run / 'execution_started.json').exists())

    def test_full_150_resume_preserves_completed_roles_and_usage(self):
        run = self.make_experiment(); ref = read_csv(run / 'scheduled.csv')[0]['case_ref']
        factory = ScriptedFactory(crash=(ref, 'A3'))
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SimulatedCrash): execute(run, True, factory)
        before = {str(p): file_hash(p) for p in (run / 'cases' / ref / 'checkpoints').glob('*/accepted.json')}
        self.assertEqual(len(before), 2)
        with contextlib.redirect_stdout(io.StringIO()): execute(run, False, factory)
        self.assertEqual(len(factory.calls), 450)
        self.assertEqual(len(read_jsonl(run / 'predictions.jsonl')), 150)
        self.assertEqual(read_json(run / 'usage_snapshot.json')['observed_usage_updates'], 750)
        self.assertEqual(read_json(run / 'usage_snapshot.json')['observed_tokens'], 153000)
        self.assertEqual(before, {p: file_hash(p) for p in before})
        self.assertEqual(status(run)['state'], 'COMPLETED'); verify_outputs(run)
        with self.assertRaises(Halt): execute(run, False, factory)

    def test_budget_stop_retains_all_150_denominators(self):
        run = self.make_experiment(); freeze = read_json(run / 'freeze.json')
        freeze['config']['runtime']['max_total_tokens'] = 1020
        freeze['config_sha256'] = digest(freeze['config']); atomic_json(run / 'freeze.json', freeze)
        factory = ScriptedFactory()
        with contextlib.redirect_stdout(io.StringIO()): execute(run, True, factory)
        self.assertEqual(len(read_jsonl(run / 'predictions.jsonl')), 150)
        self.assertEqual(sum(r['status'] == 'error' for r in read_jsonl(run / 'predictions.jsonl')), 149)
        self.assertEqual(len(factory.calls), 3)

    def test_durable_transport_records_raw_usage_before_accounting(self):
        ledger = self.ledger(); identity = ledger.reserve('synthetic', 'A2', 1)['id']; ledger.dispatched(identity)
        server = DurableAppServer.__new__(DurableAppServer)
        server.experiment_ledger = ledger; server.identity = identity; server.journal = self.root / 'wire'; server.final_message_seen = False
        message = {'method': 'item/completed', 'params': {'item': {'type': 'agentMessage', 'text': '{}'}}}
        with patch('fit_b.codex_native.AppServer._wire', return_value=message): server._wire()
        event = {'method': 'thread/tokenUsage/updated', 'params': {'tokenUsage': {'last': {'outputTokens': 10}, 'total': {'totalTokens': 100}}}}
        with patch('fit_b.codex_native.AppServer._wire', return_value=event): server._wire()
        self.assertTrue(read_json(server.journal / 'model_response.json'))
        self.assertEqual(read_jsonl(server.journal / 'usage.live.jsonl')[0]['total']['totalTokens'], 100)
        self.assertEqual(ledger.snapshot()['observed_tokens'], 100)

    def test_native_wire_policy_identical_except_v2_schema_and_durable_transport(self):
        final = inspect.getsource(FinalBackend.invoke_role)
        final = final.replace("        self.role_context.role=role\n        if role=='A2': schema=read_json(ROOT/self.config['a2_revision']['schema'])\n", '')
        final = final.replace('DurableAppServer(work,settings,self.fixture_provider,ledger=self.experiment_ledger,identity=self.attempt_identity,journal=self.attempt_root)',
                              'AppServer(work,settings,self.fixture_provider)')
        self.assertEqual(final, inspect.getsource(CodexBackend.invoke_role))

    def test_source_hash_drift_rejected(self):
        run = self.make_experiment(); p = self.root / 'frozen_source.py'; p.write_text('original')
        f = read_json(run / 'freeze.json'); f['source_sha256'][str(p)] = file_hash(p); atomic_json(run / 'freeze.json', f)
        p.write_text('changed')
        with self.assertRaises(Halt): verify_frozen(run)


if __name__ == '__main__': unittest.main()
