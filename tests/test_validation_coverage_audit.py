"""Synthetic checks for the label-blind validation coverage audit. No models."""
import unittest
from copy import deepcopy
from pathlib import Path
from fit_b.common import load_config
from fit_b.evidence import Evidence
from tools.audit_validation_coverage import audit_case,aggregate,sql_recompute,measurement_issues,AccessGuard,forbidden_read,propose


def history(n,item='item_fixture',text=True,measurements=True,date='2017-01-01',size=14):
    return {'case_ref':f'case_history_fixture_{n}','review_ref':f'review_fixture_{n}','user_ref':f'user_history_fixture_{n}','item_ref':item,'selected_size_code':size,'height_cm':167.64 if measurements else None,'weight_kg':68.0388555 if measurements else None,'body_type':'hourglass','feature_flags':{'height_cm':'valid' if measurements else 'missing','weight_kg':'valid' if measurements else 'missing'},'date':date,'label':'fit','has_nonempty_text':text,'has_nonempty_body':text,'has_nonempty_heading':False}


def case(n,item='item_fixture',height=167.64,size=14,date='2018-01-01'):
    return {'case_ref':f'case_target_fixture_{n}','user_ref':f'user_target_fixture_{n}','target':{'item_ref':item,'selected_size_code':size,'height_cm':height,'weight_kg':68.0388555,'body_type':'hourglass','feature_flags':{'height_cm':'valid' if height is not None else 'missing','weight_kg':'valid'},'evidence_cutoff':date}}


class CoverageAuditChecks(unittest.TestCase):
    def setUp(self):self.config=load_config();self.scales={'height_cm':10,'weight_kg':10}
    def test_denominators_empty_vs_insufficient_and_strata(self):
        train=[history(i) for i in (1,2,3)]+[history(4,item='thin')]+[history(i,item='bare',text=False,measurements=False) for i in (5,6,7)]+[history(i,item='silent',text=False) for i in (8,9,10)]
        cases=[case(1),case(2,height=None),case(3,item='unseen'),case(4,item='thin'),case(5,item='bare'),case(6,item='silent')]
        engine=Evidence(train,self.scales,self.config)
        rows=[audit_case(engine,c) for c in cases];counts,strata=aggregate(rows)
        self.assertEqual(counts['validation_cases'],6)
        self.assertEqual(counts['no_retrievable_evidence_either_branch'],2)
        self.assertEqual(counts['no_eligible_same_item_same_size_history'],1)
        self.assertEqual(counts['neither_retrieval_requirement_met'],3)
        self.assertEqual((counts['a1_neighbour_requirement_met'],counts['a2_nonempty_text_retrieval_requirement_met'],counts['both_retrieval_requirements_met']),(2,2,1))
        self.assertEqual(strata,{'both':1,'A1_only':1,'A2_retrieval_only':1,'neither':3})
        sql,_=sql_recompute(train,cases,self.config,self.scales)
        for row in rows:
            self.assertEqual(sql[row['case_ref']],{k:row[k] for k in ('eligible_history_count','a1_comparable_count','a2_eligible_nonempty_count')})
    def test_dates_users_and_typed_size_are_not_broadened(self):
        train=[history(i,date='2018-01-01') for i in (1,2,3)]
        engine=Evidence(train,self.scales,self.config)
        self.assertEqual(audit_case(engine,case(1))['eligible_history_count'],0)
        self.assertEqual(audit_case(engine,case(2,date='2019-01-01',size='14'))['eligible_history_count'],0)
        prohibited=case(3,date='2019-01-01');prohibited['user_ref']=train[0]['user_ref']
        self.assertEqual(audit_case(engine,prohibited)['eligible_history_count'],0)
        check,_=sql_recompute(train,[case(1),case(2,date='2019-01-01',size='14'),prohibited],self.config,self.scales)
        self.assertTrue(all(r['eligible_history_count']==0 for r in check.values()))
    def test_counts_do_not_depend_on_fit_labels(self):
        train=[history(i) for i in (1,2,3)]
        target=case(1)
        expected=audit_case(Evidence(train,self.scales,self.config),target)
        changed=[r|{'label':'small'} for r in train]
        self.assertEqual(expected,audit_case(Evidence(changed,self.scales,self.config),target))
        _,sql=sql_recompute(train,[target],self.config,self.scales)
        self.assertNotIn('label',sql.lower())
    def test_unavailable_scales_match_existing_optional_feature_rule(self):
        train=[history(i) for i in (1,2,3)];target=case(1)
        scales={'height_cm':None,'weight_kg':None}
        self.assertTrue(audit_case(Evidence(train,scales,self.config),target)['a1_retrieval_requirement_met'])
        target['target']['body_type']=None
        row=audit_case(Evidence(train,scales,self.config),target)
        self.assertEqual(row['a1_comparable_count'],0)
        independent,_=sql_recompute(train,[target],self.config,scales)
        self.assertEqual(independent[target['case_ref']]['a1_comparable_count'],0)
    def test_nonempty_heading_matches_existing_A2_retrieval_contract(self):
        train=[history(i,text=False) for i in (1,2,3)]
        for r in train:r['has_nonempty_text']=True;r['has_nonempty_heading']=True
        result=audit_case(Evidence(train,self.scales,self.config),case(1))
        self.assertTrue(result['a2_retrieval_requirement_met']);self.assertEqual(result['a2_body_only_nonempty_count'],0)
    def test_prepared_measurement_consistency(self):
        profile=case(1)['target'];self.assertFalse(measurement_issues(profile))
        self.assertTrue(measurement_issues(profile|{'height_cm':float('nan')}))
        self.assertTrue(measurement_issues(profile|{'height_cm':None}))
        self.assertFalse(measurement_issues(case(2,height=None)['target']))
    def test_gold_raw_target_process_and_network_access_are_blocked(self):
        guard=AccessGuard()
        for path in ('/fixture/private/validation_gold.csv','/fixture/private/validation.jsonl','/fixture/private/test.jsonl','/fixture/data/raw/source.json','/fixture/test_requests.jsonl'):
            self.assertTrue(forbidden_read(path))
            with self.assertRaises(PermissionError):guard.hook('open',(path,'r',0))
        self.assertFalse(forbidden_read('/fixture/validation_requests.jsonl'))
        for event in ('subprocess.Popen','socket.connect','socket.bind'):
            with self.assertRaises(PermissionError):guard.hook(event,())
    def test_diagnostic_proposal_does_not_select_or_authorize_cases(self):
        result=propose({'both':3989,'A1_only':0,'A2_retrieval_only':1750,'neither':4032})
        self.assertEqual(result['proposed_quotas'],{'both':4,'A1_only':0,'A2_retrieval_only':2})
        self.assertEqual(result['case_refs_selected'],[])
        self.assertFalse(result['final_test_authorized']);self.assertEqual(result['model_calls_executed'],0)
        self.assertIn('NOT a random',result['estimand'])
