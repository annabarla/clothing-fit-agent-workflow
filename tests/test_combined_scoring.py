"""Synthetic arithmetic, manifest and training-only baseline checks; no final gold."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from fit_b.common import *
from fit_b.evidence import Evidence
from fit_b.score import metrics,compare_numbers
from fit_b.recompute import recompute
from tools.combined_baseline_audit import ExplicitBaselines,winner
from tools.score_combined_final import check_outcomes
from test_pipeline import row,request


class CombinedScoringChecks(unittest.TestCase):
    def setUp(self):
        self.cfg=load_config(ROOT/'config/project_B.final-150-v1.json')
        self.scales={'height_cm':10,'weight_kg':10}
        self.target=request(row(99,date='2018-01-01'))

    def compare_baselines(self,history,target=None,scales=None):
        target=target or self.target;scales=scales or self.scales
        explicit=ExplicitBaselines(history,scales,self.cfg);a,trace=explicit.compute(target)
        self.assertEqual(a,Evidence(history,scales,self.cfg).baselines(target))
        return a,trace

    def test_tie_order_is_small_then_fit_then_large(self):
        self.assertEqual(winner({'small':2,'fit':2,'large':2},['small','fit','large']),'small')
        self.assertEqual(winner({'small':0,'fit':3,'large':3},['small','fit','large']),'fit')

    def test_typed_size_and_strict_date_exclude_noneligible_records(self):
        history=[row(1,selected_size_code='14'),row(2,date='2018-01-01'),row(3,date='2019-01-01')]
        _,t=self.compare_baselines(history)
        self.assertEqual(t['eligible_item_size_records'],0)
        self.assertTrue(t['item_size_global_fallback']);self.assertTrue(t['similarity_global_fallback'])

    def test_minimum_three_for_item_and_similarity_fallback(self):
        history=[row(1,label='large'),row(2,label='large')]+[row(i,label='small',item_ref='other') for i in (3,4,5)]
        a,t=self.compare_baselines(history)
        self.assertEqual(a['training_majority'],'small');self.assertEqual(a['eligible_item_size_majority'],'small')
        self.assertEqual(t['selected_neighbours'],2);self.assertEqual(a['similarity_only_weighted_vote'],'small')

    def test_missing_target_measurement_does_not_invent_distance(self):
        c=deepcopy(self.target);c['target']['height_cm']=None
        _,t=self.compare_baselines([row(i) for i in (1,2,3)],c)
        self.assertEqual(t['selected_neighbours'],0)

    def test_zero_scales_and_missing_body_type_exclude_all_distance_parts(self):
        c=deepcopy(self.target);c['target']['body_type']=None
        _,t=self.compare_baselines([row(i,body_type=None) for i in (1,2,3)],c,{'height_cm':0,'weight_kg':0})
        self.assertEqual(t['selected_neighbours'],0)

    def test_target_user_seen_in_training_disallows_history(self):
        c=deepcopy(self.target);c['user_ref']='user_synthetic_1'
        _,t=self.compare_baselines([row(i) for i in (1,2,3)],c)
        self.assertEqual(t['eligible_item_size_records'],0)

    def test_neighbour_k_ties_use_opaque_ref_sort_not_label(self):
        c=deepcopy(self.target);c['target'].update(height_cm=165,weight_kg=60,body_type='hourglass')
        h=[row(i,label=['small','fit','large'][i%3],height_cm=165,weight_kg=60) for i in range(1,13)]
        _,t=self.compare_baselines(h,c)
        self.assertEqual(t['neighbour_refs'],sorted(r['review_ref'] for r in h)[:8])

    def synthetic_records(self):
        schedule=[{'case_ref':f'synthetic_{i}'} for i in range(150)]
        pred=[];rows=[]
        for i,r in enumerate(schedule):
            status='answered' if i<46 else 'error' if i==52 else 'abstained'
            p={'case_ref':r['case_ref'],'status':status,'predicted_fit':'fit' if status=='answered' else None}
            if status=='error':p['error_category']='technical_execution_failure_unknown_consumption'
            pred.append(p);rows.append(p|{'actual_fit':LABELS[i%3]})
        return schedule,pred,rows

    def test_answered_subset_is_fixed_by_saved_status_not_gold(self):
        s,p,rows=self.synthetic_records();selected=check_outcomes(s,p)
        self.assertEqual(len(selected),46);self.assertEqual(selected,s[:46])
        # Arbitrary synthetic outcome changes cannot change membership.
        for r in rows:r['actual_fit']='large'
        self.assertEqual(check_outcomes(s,p),selected)

    def test_duplicate_missing_or_case53_not_error_rejected(self):
        s,p,_=self.synthetic_records()
        for mode in ('duplicate','missing','case53'):
            x=deepcopy(p)
            if mode=='duplicate':x[-1]['case_ref']=x[0]['case_ref']
            if mode=='missing':x.pop()
            if mode=='case53':x[52]['error_category']='not_frozen_failure'
            with self.assertRaises(ValueError):check_outcomes(s,x)

    def test_full_denominator_and_abstention_error_false_negatives(self):
        _,_,rows=self.synthetic_records();m=metrics(rows)
        self.assertEqual(m['scheduled'],150);self.assertEqual(m['correct'],15)
        self.assertEqual(m['full_sample_accuracy'],.1);self.assertEqual(m['answered_case_accuracy'],15/46)
        self.assertEqual(m['coverage'],46/150);self.assertEqual(m['abstention_rate'],103/150)
        self.assertEqual(m['runtime_failure_rate'],1/150)
        self.assertEqual(m['confusion']['fit']['error'],1)
        self.assertAlmostEqual(m['full_sample_macro_f1'],(30/96)/3)
        self.assertEqual(m['per_class']['small']['support'],50)

    def test_separate_recomputation_matches_full_and_answered_synthetic_sets(self):
        s,p,rows=self.synthetic_records()
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            for filtered in (False,True):
                wanted={r['case_ref'] for r in rows if not filtered or r['status']=='answered'}
                write_csv(d/'schedule.csv',[r for r in s if r['case_ref'] in wanted])
                write_csv(d/'predictions.csv',[{k:r.get(k) for k in ('case_ref','status','predicted_fit')} for r in p if r['case_ref'] in wanted])
                write_csv(d/'synthetic_gold.csv',[{'case_ref':r['case_ref'],'actual_fit':r['actual_fit']} for r in rows if r['case_ref'] in wanted])
                direct=metrics([r for r in rows if r['case_ref'] in wanted])
                self.assertTrue(compare_numbers(direct,recompute(d/'schedule.csv',d/'predictions.csv',d/'synthetic_gold.csv')))


if __name__=='__main__':unittest.main()
