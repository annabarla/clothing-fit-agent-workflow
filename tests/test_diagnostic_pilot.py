"""Offline synthetic checks of six-case scope, selection, budgets and freeze gates."""
import unittest
import tempfile
from pathlib import Path
from copy import deepcopy
from fit_b.common import *
from tools.run_codex_diagnostic_pilot import select_cases,StageBudget,authorization_checks,NoGoldDuringInference,freeze_outputs,RuntimeFailure
from tools.score_codex_diagnostic_pilot import verify_output_freeze


class DiagnosticPilotChecks(unittest.TestCase):
    def setUp(self):self.config=load_config(ROOT/'config/project_B.codex-diagnostic-six.json')
    def test_seeded_stratified_selection_without_replacement(self):
        rows=[{'case_ref':f'b{i}','a1_retrieval_requirement_met':True,'a2_retrieval_requirement_met':True} for i in range(10)]+[{'case_ref':f't{i}','a1_retrieval_requirement_met':False,'a2_retrieval_requirement_met':True} for i in range(10)]
        result,pops=select_cases(rows,'b0')
        self.assertEqual(len(result),6);self.assertEqual(len({r['case_ref'] for r in result}),6)
        self.assertNotIn('b0',{r['case_ref'] for r in result})
        self.assertEqual([r['diagnostic_stratum'] for r in result].count('both'),4)
        self.assertEqual([r['diagnostic_stratum'] for r in result].count('A2_retrieval_only'),2)
        self.assertEqual(result,select_cases(list(reversed(rows)),'b0')[0])
    def test_gold_fields_do_not_affect_selection(self):
        rows=[{'case_ref':str(i),'a1_retrieval_requirement_met':i<10,'a2_retrieval_requirement_met':True} for i in range(20)]
        first=select_cases(rows,'old')[0]
        changed=[r|{'actual_fit':'large','target_review':'SYNTHETIC_FORBIDDEN_SENTINEL'} for r in rows]
        self.assertEqual(first,select_cases(changed,'old')[0])
    def test_no_fallback_to_wrong_stratum(self):
        rows=[{'case_ref':str(i),'a1_retrieval_requirement_met':True,'a2_retrieval_requirement_met':True} for i in range(10)]
        with self.assertRaises(ValueError):select_cases(rows,'old')
    def test_student_authorization_and_scope(self):
        auth=read_json(resolve(self.config['native_codex']['authorization_file']))
        authorization_checks(self.config,auth)
        bad=deepcopy(self.config);bad['native_codex']['maximum_real_cases']=150
        with self.assertRaises(RuntimeFailure):authorization_checks(bad,auth)
    def test_gold_file_reads_blocked_in_model_stage(self):
        guard=NoGoldDuringInference()
        for name in ['validation_gold.csv','gold.csv','test_requests.jsonl','private/validation.jsonl']:
            with self.assertRaises(PermissionError):guard.hook('open',('/synthetic/'+name,'r',0))
    def test_stage_role_budget_has_hard_36_attempt_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget=StageBudget(self.config,tmp)
            for _ in range(36):budget.reserve()
            with self.assertRaises(RuntimeFailure):budget.reserve()
    def test_observed_usage_stop_is_explicit_not_pre_request_guarantee(self):
        with tempfile.TemporaryDirectory() as tmp:
            config=deepcopy(self.config);config['runtime']['max_total_tokens']=100
            budget=StageBudget(config,tmp)
            with self.assertRaises(RuntimeFailure):budget.observe(101)
            self.assertTrue(budget.stopped)
            with self.assertRaises(RuntimeFailure):budget.reserve()
            self.assertEqual(read_json(Path(tmp)/'stage_usage.json')['observed_total_tokens'],101)
    def test_scoring_rejected_before_all_outputs_are_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):verify_output_freeze(tmp)
    def test_freeze_rejects_dropping_a_failed_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);write_json(root/'freeze.json',{'previous_case_sha256':{}})
            write_csv(root/'scheduled.csv',[{'case_ref':str(i)} for i in range(6)])
            write_jsonl(root/'predictions.jsonl',[{'case_ref':str(i),'status':'error','predicted_fit':None} for i in range(5)])
            with self.assertRaises(RuntimeFailure):freeze_outputs(root)
    def test_six_error_records_stay_in_frozen_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);write_json(root/'freeze.json',{'previous_case_sha256':{}})
            write_csv(root/'scheduled.csv',[{'case_ref':str(i)} for i in range(6)])
            write_jsonl(root/'predictions.jsonl',[{'case_ref':str(i),'status':'error','predicted_fit':None} for i in range(6)])
            freeze_outputs(root)
            receipt,_=verify_output_freeze(root)
            self.assertEqual(receipt['scheduled_cases'],6)
            with self.assertRaises(RuntimeFailure):freeze_outputs(root)
