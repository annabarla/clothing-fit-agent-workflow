"""Recovery amendment tests use synthetic rows/in-process fixtures only."""
import contextlib
from copy import deepcopy
import io
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fit_b.common import *
from fit_b.evidence import Evidence
from fit_b_final.store import Ledger, atomic_json, Halt
from fit_b_continuation.ledger import ContinuationLedger
from tools.final_continuation import execute, ParentReadLock, guard_original, inventory
from tools.final_experiment import save_predictions
from test_final_experiment import FinalChecks, ScriptedFactory
from test_pipeline import row


class ContinuationChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = load_config(ROOT / 'config/project_B.final-150-v1.json')
        self.ev = Evidence([row(i) for i in (1,2,3)], {'height_cm':10,'weight_kg':10}, self.cfg)
        self.parent = FinalChecks.make_experiment(self)
        (self.parent / '.execution.lock').touch()
        self.schedule = read_csv(self.parent / 'scheduled.csv')
        old = Ledger(self.parent / 'usage.sqlite3', self.cfg)
        for i, c in enumerate(self.schedule[:53]):
            for role in ('A1','A2','A3'):
                entry = old.reserve(c['case_ref'], role, 1)
                if i == 52 and role == 'A3': old.dispatched(entry['id']); old.uncertain(entry['id'], 'SCRIPTED_USAGE_LIMIT_FAILURE')
                else:
                    old.observe(entry['id'], {'totalTokens':100}, True)
                    with old.db() as db: db.execute('UPDATE attempts SET updates=? WHERE id=?', (2 if role in ('A1','A2') else 1, entry['id']))
                    old.state(entry['id'], 'ACCEPTED')
            if i < 52:
                result = {'case_ref':c['case_ref'],'status':'answered','predicted_fit':'fit','evidence_refs':['synthetic'], 'branch_failures':{}}
                atomic_json(self.parent/'cases'/c['case_ref']/'case_checkpoint.json', {'result':result,'result_sha256':digest(result)})
        with old.db() as db:
            db.execute("UPDATE meta SET value='264' WHERE key='updates'")
            db.row_factory=sqlite3.Row
            rows=[dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY rowid')]
        self.seed={'original_run':str(self.parent),'known_tokens':15800,'known_updates':264,
            'original_attempts':rows,'original_halt':'UNRECONCILED_INFLIGHT_USAGE',
            'unknown_attempt_id':rows[-1]['id'],'unknown_reason':rows[-1]['error'],
            'unknown_actual_tokens':None,'unknown_is_not_zero':True,
            'remaining_case_refs':[c['case_ref'] for c in self.schedule[53:]],
            'carried_terminal_case_refs':[c['case_ref'] for c in self.schedule[:53]]}
        self.child=self.root/'child';self.child.mkdir()
        for n in ['scheduled.csv','selection.json','case_plan.jsonl','experiment.json']:shutil.copy2(self.parent/n,self.child/n)
        shutil.copytree(self.parent/'inputs',self.child/'inputs')
        for c in self.schedule[:52]:
            dest=self.child/'cases'/c['case_ref'];dest.mkdir(parents=True)
            shutil.copy2(self.parent/'cases'/c['case_ref']/'case_checkpoint.json',dest/'case_checkpoint.json')
        self.failed_ref=self.schedule[52]['case_ref']
        failure={'case_ref':self.failed_ref,'status':'error','predicted_fit':None,'evidence_refs':[],
            'branch_failures':{'A3':'historical unknown no retry'},'error_category':'technical_execution_failure_unknown_consumption',
            'unknown_actual_A3_consumption':None}
        atomic_json(self.child/'cases'/self.failed_ref/'case_checkpoint.json', {'result':failure,'result_sha256':digest(failure)})
        atomic_json(self.child/'carried_usage_seed.json',self.seed)
        atomic_json(self.child/'freeze.json',{'config':self.cfg,'config_sha256':digest(self.cfg),
            'source_sha256':{},'input_sha256':{},'pilot_sha256':{},'permitted_data_sha256':{},'parent_artifact_sha256':inventory(self.parent)})

    def ledger(self):return ContinuationLedger(self.child/'usage.sqlite3',self.cfg,self.seed)

    def test_seed_carries_usage_attempts_and_null_unknown(self):
        s=self.ledger().snapshot()
        self.assertEqual(s['observed_tokens'],15800);self.assertEqual(s['observed_usage_updates'],264)
        self.assertEqual(s['reserved_role_attempts'],159);self.assertEqual(s['reserved_usage_updates'],265)
        self.assertIsNone(s['actual_total_tokens_exact'])
        self.assertIsNone(s['unknown_consumption'][0]['actual_total_tokens'])
        self.assertEqual(s['historical_parent_halt'],'UNRECONCILED_INFLIGHT_USAGE')

    def test_reopening_never_resets_or_duplicates_seed(self):
        ledger=self.ledger();identity=ledger.reserve(self.seed['remaining_case_refs'][0],'A1',1)['id']
        ledger.observe(identity,{'totalTokens':500},True)
        self.assertEqual(self.ledger().snapshot()['observed_tokens'],16300)
        self.assertEqual(self.ledger().snapshot()['reserved_role_attempts'],160)

    def test_carried_cases_rejected_even_existing_attempt_ids(self):
        ledger=self.ledger()
        for ref in [self.schedule[0]['case_ref'],self.failed_ref]:
            for role in ['A1','A2','A3']:
                with self.assertRaises(Halt):ledger.reserve(ref,role,1)

    def test_original_block_and_bytes_unchanged(self):
        before=inventory(self.parent);self.ledger()
        self.assertEqual(inventory(self.parent),before)
        with sqlite3.connect('file:'+str(self.parent/'usage.sqlite3')+'?mode=ro',uri=True) as db:
            self.assertEqual(db.execute("SELECT value FROM meta WHERE key='halt'").fetchone()[0],'UNRECONCILED_INFLIGHT_USAGE')

    def test_unknown_sql_value_cannot_be_filled_with_zero(self):
        ledger=self.ledger()
        with self.assertRaises(sqlite3.IntegrityError):
            with ledger.db() as db:db.execute('UPDATE unknown_consumption SET actual_total_tokens=0')

    def test_new_unknown_stops_additional_dispatch_without_dropping_old_unknown(self):
        ledger=self.ledger();a=ledger.reserve(self.seed['remaining_case_refs'][0],'A1',1)
        ledger.dispatched(a['id']);ledger.uncertain(a['id'],'SCRIPTED SECOND UNKNOWN')
        self.assertEqual(len(ledger.snapshot()['unknown_consumption']),2)
        self.assertEqual(len(ledger.new_unknown()),1)
        with self.assertRaises(Halt):ledger.reserve(self.seed['remaining_case_refs'][1],'A2',1)

    def test_budget_counts_original_tokens_before_new_work(self):
        cfg=deepcopy(self.cfg);cfg['runtime']['max_total_tokens']=15801
        ledger=ContinuationLedger(self.child/'usage.sqlite3',cfg,self.seed)
        a=ledger.reserve(self.seed['remaining_case_refs'][0],'A1',1)
        with self.assertRaises(Halt):ledger.observe(a['id'],{'totalTokens':2})
        self.assertEqual(ledger.snapshot()['observed_tokens'],15802)
        self.assertIsNone(ledger.snapshot()['actual_total_tokens_exact'])

    def test_seed_drift_is_rejected(self):
        self.ledger();changed=deepcopy(self.seed);changed['known_tokens']=0
        with self.assertRaises(Halt):ContinuationLedger(self.child/'usage.sqlite3',self.cfg,changed)

    def test_parent_lock_prevents_duplicate_original_execution(self):
        with ParentReadLock(self.parent):
            with self.assertRaises(Halt):
                with ParentReadLock(self.parent):pass

    def test_guard_refuses_original_writes_and_writable_sqlite(self):
        from tools.final_continuation import PARENT
        import os
        with self.assertRaises(PermissionError):guard_original('open',(str(PARENT/'usage_snapshot.json'),'w',os.O_WRONLY))
        with self.assertRaises(PermissionError):guard_original('sqlite3.connect',(str(PARENT/'usage.sqlite3'),))
        guard_original('sqlite3.connect',('file:'+str(PARENT/'usage.sqlite3')+'?mode=ro',))

    def test_only_97_new_cases_complete_and_all_150_freeze_with_case53_error(self):
        before=inventory(self.parent);factory=ScriptedFactory()
        with contextlib.redirect_stdout(io.StringIO()):execute(self.child,factory)
        self.assertEqual(len(factory.calls),291)
        self.assertEqual({c[0] for c in factory.calls},set(self.seed['remaining_case_refs']))
        predictions=read_jsonl(self.child/'predictions.jsonl')
        self.assertEqual(len(predictions),150)
        failure=next(r for r in predictions if r['case_ref']==self.failed_ref)
        self.assertEqual(failure['status'],'error');self.assertIsNone(failure['predicted_fit'])
        self.assertEqual(self.ledger().snapshot()['observed_tokens'],15800+97*1020)
        self.assertEqual(self.ledger().snapshot()['observed_usage_updates'],264+97*5)
        self.assertEqual(self.ledger().snapshot()['reserved_role_attempts'],450)
        self.assertIsNone(read_json(self.child/'outputs_frozen.json')['actual_total_tokens_exact'])
        self.assertEqual(before,inventory(self.parent))
        with self.assertRaises(Halt):execute(self.child,factory)

    def test_partial_complete_new_role_recovers_without_regeneration(self):
        from test_final_experiment import SimulatedCrash
        ref=self.seed['remaining_case_refs'][0];factory=ScriptedFactory(crash=(ref,'A3'))
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SimulatedCrash):execute(self.child,factory)
        with contextlib.redirect_stdout(io.StringIO()):execute(self.child,factory)
        self.assertEqual(len(factory.calls),291)
        self.assertEqual(self.ledger().snapshot()['observed_tokens'],15800+97*1020)
        self.assertEqual(len(self.ledger().snapshot()['unknown_consumption']),1)

    def test_another_unresolved_condition_does_not_finalize_or_retry(self):
        class UnknownFactory:
            def __init__(self):self.calls=[]
            def __call__(owner,config,root,ledger,identity):
                class Fake:
                    def invoke_role(self,*args,**kwargs):
                        owner.calls.append(identity);ledger.dispatched(identity)
                        raise RuntimeFailure('SCRIPTED usageLimitExceeded without final usage')
                return Fake()
        from fit_b.runtime import RuntimeFailure
        factory=UnknownFactory()
        with contextlib.redirect_stdout(io.StringIO()):execute(self.child,factory)
        self.assertEqual(len(read_jsonl(self.child/'predictions.jsonl')),53)
        self.assertFalse((self.child/'outputs_frozen.json').exists())
        calls=len(factory.calls)
        with self.assertRaises(Halt):execute(self.child,factory)
        self.assertEqual(len(factory.calls),calls)


if __name__=='__main__':unittest.main()
