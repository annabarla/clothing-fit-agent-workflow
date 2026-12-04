"""Synthetic fixtures only. No runtime model results are created by these tests."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fit_b.common import *
from fit_b.data import measurement, parse_date, prepare, request, split_records
from fit_b.evidence import Evidence, sanitize
from fit_b.contracts import validate
from fit_b.runtime import Runner, RuntimeFailure, Backend, preflight
from fit_b.score import metrics, join_cases, score_files, compare_numbers
from fit_b.recompute import recompute


def row(n=1, **kwargs):
    r={'case_ref':f'case_synthetic_{n}','review_ref':f'review_synthetic_{n}','user_ref':f'user_synthetic_{n}','item_ref':'item_synthetic','selected_size_code':14,'height_cm':165.0+n,'weight_kg':60.0+n,'body_type':'hourglass','feature_flags':{'height_cm':'valid','weight_kg':'valid'},'date':'2017-01-01','label':'fit','review_text':'Fits well at the waist.','review_summary':'Good fit','occasion':'party'}
    return r|kwargs


def case():
    return request(row(99,date='2018-01-01')) | {'user_ref':'new_synthetic_user'}


def a1(bundle):
    return {'case_ref':bundle['case_ref'],'status':'ok' if bundle['usable'] else 'insufficient_evidence','bundle_ref':bundle['bundle_ref'],'policy_ref':bundle['policy_ref'],'neighbour_refs':[n['review_ref'] for n in bundle['neighbours']], 'candidate_count':bundle['candidate_count'],'neighbour_count':bundle['neighbour_count'],'label_counts':bundle['label_counts'],'weighted_support':bundle['weighted_support'],'limitations':[],'summary':'Synthetic software fixture.'}


def a2(bundle, cfg):
    signals=[]
    for r in bundle['records']:
        signals.append({'review_ref':r['review_ref'],'direction':'fit','size_context':'selected_size','applicability':'supported','body_areas':['overall'],'spans':[{'field':'review_text','start':0,'end':4,'quote':r['review_text'][:4]}],'limitations':[]})
    return {'case_ref':bundle['case_ref'],'bundle_ref':bundle['bundle_ref'],'status':'ok' if len(signals)>=cfg['text_branch']['minimum_reviews_with_explicit_applicable_signals'] else 'insufficient_evidence','review_signals':signals,'contradictions':[],'limitations':[],'summary':'Synthetic software fixture.'}


class SoftwareChecks(unittest.TestCase):
    def setUp(self):
        self.cfg=load_config()
        self.history=[row(i,label=l) for i,l in enumerate(LABELS,1)]
        self.ev=Evidence(self.history, {'height_cm':10,'weight_kg':10}, self.cfg)
        self.case=case()

    def test_unit_parsing_missing_invalid_unusual(self):
        self.assertAlmostEqual(measurement("5' 6\"",'height')[0],167.64)
        self.assertAlmostEqual(measurement('150lbs','weight')[0],68.0388555)
        for v in (None,'','null'):
            self.assertEqual(measurement(v,'weight'),(None,'missing'))
        for v in ('abc','inf','-1','NaNkg'):
            self.assertIsNone(measurement(v,'weight')[0])
        self.assertEqual(measurement('0lbs','weight')[1],'invalid_nonpositive_or_nonfinite')
        self.assertEqual(measurement('10lbs','weight')[1],'unusual')
        self.assertEqual(measurement("5' 12\"",'height')[1],'parse_error')

    def test_dates(self):
        self.assertEqual(parse_date('April 15, 2017'),'2017-04-15')
        self.assertIsNone(parse_date('2017-02-30'))
        self.assertIsNone(parse_date(None))

    def test_exact_dedup_and_source_preservation(self):
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'raw.jsonl'
            raw={'category':'dress','height':"5' 6\"",'weight':'150lbs','user_id':'fixture','item_id':'fixture_item','size':14,'fit':'fit','review_date':'2016-01-01','review_text':'Synthetic text'}
            rows=[raw,copy.deepcopy(raw),raw|{'review_text':'Nonidentical same user/item'},raw|{'user_id':'fixture2','review_date':'2017-01-01'},raw|{'user_id':'fixture3','review_date':'2018-01-01'},raw|{'review_date':'bad'},raw|{'category':'gown'}]
            write_jsonl(source,rows)
            sha=file_hash(source)
            c=copy.deepcopy(self.cfg);c['data']['source']=str(source);c['split']['train_cumulative_fraction']=.5;c['split']['validation_cumulative_fraction']=.75
            manifest=prepare(c,Path(temp)/'prepared')
            self.assertEqual(file_hash(source),sha)
            self.assertEqual(manifest['counts']['exact_duplicates_removed'],1)
            self.assertEqual(manifest['counts']['quarantine_missing_or_unparseable_date'],1)
            self.assertEqual(manifest['counts']['outside_exact_category'],1)
            self.assertEqual(manifest['counts']['eligible_before_split'],4)

    def test_windows_whole_dates_and_users(self):
        records=[row(i,date=f'201{d}-01-01',user_ref=u) for i,(d,u) in enumerate([(5,'a'),(5,'b'),(6,'a'),(6,'c'),(7,'c'),(7,'d'),(8,'e')])]
        cfg={'train_cumulative_fraction':.3,'validation_cumulative_fraction':.6}
        splits,m=split_records(records,cfg)
        self.assertLess(max(r['date'] for r in splits['train']),min(r['date'] for r in splits['validation']))
        self.assertLess(max(r['date'] for r in splits['validation']),min(r['date'] for r in splits['test']))
        us=[{r['user_ref'] for r in splits[k]} for k in ('train','validation','test')]
        self.assertFalse(us[0]&us[1] or us[0]&us[2] or us[1]&us[2])
        flipped=[r|{'label':'large'} for r in records]
        self.assertEqual(split_records(flipped,cfg)[1],m)
        with self.assertRaises(ValueError):split_records([row(1)],cfg)

    def test_item_size_date_user_eligibility(self):
        bad=[row(10,date='2018-01-01'),row(11,date='2019-01-01'),row(12,item_ref='other'),row(13,selected_size_code=15),row(14,selected_size_code='14'),row(15,user_ref='new_synthetic_user')]
        ev=Evidence(self.history+bad,self.ev.scales,self.cfg)
        # A target user appearing anywhere in training is prohibited.
        self.assertEqual(ev.eligible(self.case),[])
        ev=Evidence(self.history+bad[:-1],self.ev.scales,self.cfg)
        self.assertEqual(len(ev.eligible(self.case)),3)

    def test_missing_measurements_and_zero_scales(self):
        c=copy.deepcopy(self.case);c['target']['height_cm']=None
        self.assertFalse(self.ev.get_similarity_bundle(c)['usable'])
        ev=Evidence(self.history,{'height_cm':None,'weight_kg':None},self.cfg)
        c['target']['height_cm']=165;c['target']['body_type']=None
        b=ev.get_similarity_bundle(c)
        self.assertEqual(b['neighbour_count'],0)
        self.assertTrue(b['limitations'])
        c['target']['body_type']='hourglass'
        self.assertTrue(ev.get_similarity_bundle(c)['usable'])

    def test_distance_weights_missing_optional(self):
        c=copy.deepcopy(self.case);c['target'].update(height_cm=167,weight_kg=62,body_type=None)
        b=self.ev.get_similarity_bundle(c)
        self.assertAlmostEqual(sum(b['weighted_support'].values()),1)
        self.assertEqual(b['neighbours'][0]['distance'],0)
        self.assertNotIn('body_type',b['neighbours'][0]['compared_features'])
        self.assertEqual(b['neighbours'][0]['weight'],1)

    def test_separate_branch_selection_and_label_blind_text(self):
        history=[row(1,height_cm=167,weight_kg=62,date='2016-01-01'),row(2,height_cm=200,weight_kg=150,date='2017-01-01')]
        cfg=copy.deepcopy(self.cfg);cfg['similarity']['k']=1;cfg['text_branch']['max_reviews']=1
        c=copy.deepcopy(self.case);c['target'].update(height_cm=167,weight_kg=62)
        ev=Evidence(history,self.ev.scales,cfg)
        self.assertNotEqual(ev.get_similarity_bundle(c)['neighbours'][0]['review_ref'],ev.get_text_bundle(c)['records'][0]['review_ref'])
        altered=Evidence([r|{'label':'large','rating':'1'} for r in history],self.ev.scales,cfg)
        self.assertEqual(ev.get_text_bundle(c),altered.get_text_bundle(c))
        self.assertNotIn('label',canonical(ev.get_text_bundle(c)))

    def test_gold_target_text_projection_invariance(self):
        r=row(9)
        forbidden=r|{'label':'small','review_text':'SECRET TARGET TEXT','review_summary':'SECRET HEADING','rating':'0'}
        self.assertEqual(request(r),request(forbidden))
        self.assertEqual(self.ev.get_similarity_bundle(request(r)),self.ev.get_similarity_bundle(request(forbidden)))
        self.assertEqual(self.ev.get_text_bundle(request(r)),self.ev.get_text_bundle(request(forbidden)))

    def test_redaction_truncation_span_checks(self):
        self.assertNotIn('person@example.org',sanitize('Email person@example.org'))
        history=[row(1,review_text='Fits well. Contact person@example.org')]
        cfg=copy.deepcopy(self.cfg);cfg['text_branch']['max_characters_per_review']=8
        ev=Evidence(history,self.ev.scales,cfg);b=ev.get_text_bundle(self.case)
        self.assertEqual(b['records'][0]['review_text'],'Fits wel')
        self.assertTrue(b['records'][0]['truncated']['review_text'])
        output=a2(b,cfg)
        self.assertEqual(validate('A2',output,self.case,bundle=b,config=cfg),[])
        output['review_signals'][0]['spans'][0]['quote']='fake'
        self.assertTrue(validate('A2',output,self.case,bundle=b,config=cfg))

    def test_a1_factual_validation(self):
        b=self.ev.get_similarity_bundle(self.case);output=a1(b)
        self.assertEqual(validate('A1',output,self.case,bundle=b,config=self.cfg),[])
        output['candidate_count']+=1
        self.assertTrue(validate('A1',output,self.case,bundle=b,config=self.cfg))

    def test_a2_refs_status_schema(self):
        b=self.ev.get_text_bundle(self.case);out=a2(b,self.cfg)
        self.assertFalse(validate('A2',out,self.case,bundle=b,config=self.cfg))
        for change in ('ref','span','enum','extra','status'):
            obj=copy.deepcopy(out)
            if change=='ref':obj['review_signals'][0]['review_ref']='invented'
            if change=='span':obj['review_signals'][0]['spans']=[]
            if change=='enum':obj['review_signals'][0]['direction']='unknown'
            if change=='extra':obj['confidence']=1
            if change=='status':obj['status']='insufficient_evidence'
            self.assertTrue(validate('A2',obj,self.case,bundle=b,config=self.cfg),change)

    def test_a3_source_and_abstention(self):
        manifest={'review_refs':['review_synthetic_1'],'usable_branches':['A1']}
        out={'case_ref':self.case['case_ref'],'status':'answered','predicted_fit':'fit','evidence_refs':['review_synthetic_1'],'rationale':'Synthetic fixture','limitations':[],'abstention_reason':None}
        self.assertFalse(validate('A3',out,self.case,manifest=manifest,config=self.cfg))
        self.assertTrue(validate('A3',out,self.case,manifest=manifest|{'usable_branches':[]},config=self.cfg))
        self.assertTrue(validate('A3',out|{'evidence_refs':['fake']},self.case,manifest=manifest,config=self.cfg))
        abstain=out|{'status':'abstained','predicted_fit':None,'evidence_refs':[],'abstention_reason':'No usable evidence'}
        self.assertFalse(validate('A3',abstain,self.case,manifest=manifest|{'usable_branches':[]},config=self.cfg))

    def test_baselines_test_gold_invariance_and_ties(self):
        a=self.ev.baselines(self.case)
        changed=copy.deepcopy(self.case);changed['actual_fit']='large';changed['target_label']='small'
        self.assertEqual(a,self.ev.baselines(changed))
        self.assertEqual(a['training_majority'],'small')
        unknown=copy.deepcopy(self.case);unknown['target']['item_ref']='unseen'
        self.assertEqual(set(self.ev.baselines(unknown).values()),{'small'})

    def test_arithmetic_fixture_and_independent_recomputation(self):
        gold=[{'case_ref':str(i),'actual_fit':l} for i,l in enumerate(['small','fit','large','small'])]
        pred=[{'case_ref':str(i),'status':'answered' if l else 'abstained','predicted_fit':l} for i,l in enumerate(['small','fit','fit',None])]
        scheduled=[{'case_ref':str(i)} for i in range(4)]
        joined,_=join_cases(scheduled,pred,gold);m=metrics(joined)
        self.assertEqual(m['full_sample_accuracy'],.5)
        self.assertEqual(m['coverage'],.75)
        self.assertAlmostEqual(m['answered_case_accuracy'],2/3)
        self.assertAlmostEqual(m['full_sample_macro_f1'],4/9)
        self.assertAlmostEqual(m['per_class']['small']['f1'],2/3)
        self.assertEqual(m['per_class']['large']['f1'],0)
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            for name,rows in [('scheduled',scheduled),('predictions',pred),('gold',gold)]:write_csv(tmp/(name+'.csv'),rows)
            result=score_files(tmp/'scheduled.csv',tmp/'predictions.csv',tmp/'gold.csv',tmp/'scored')
            check=recompute(tmp/'scheduled.csv',tmp/'predictions.csv',tmp/'gold.csv')
            self.assertTrue(compare_numbers(result,check))
            # Save only explicitly synthetic arithmetic artifacts for review.
            dest=ROOT/'results/software_checks/arithmetic_fixture'
            dest.mkdir(parents=True,exist_ok=True)
            for p in (tmp/'scored').iterdir():
                if p.is_file():(dest/p.name).write_bytes(p.read_bytes())
            write_json(dest/'fixture_notice.json',{'synthetic':True,'model_calls':0,'not_model_performance':True})

    def test_zero_answers_runtime_failure_missing_prediction(self):
        schedule=[{'case_ref':'a'},{'case_ref':'b'}]
        gold=[{'case_ref':'a','actual_fit':'small'},{'case_ref':'b','actual_fit':'large'}]
        joined,coverage=join_cases(schedule,[{'case_ref':'a','status':'abstained','predicted_fit':None}],gold)
        m=metrics(joined)
        self.assertIsNone(m['answered_case_accuracy'])
        self.assertEqual(m['runtime_failure_rate'],.5)
        self.assertEqual(m['full_sample_macro_f1'],0)
        self.assertEqual(coverage['missing_predictions_counted_as_error'],1)
        for pred in ([{'case_ref':'x','status':'error','predicted_fit':None}], [{'case_ref':'a','status':'answered','predicted_fit':'fit'}]*2):
            with self.assertRaises(ValueError):join_cases(schedule,pred,gold)
        with self.assertRaises(ValueError):join_cases(schedule,[],gold[:1])

    def test_preflight_blocks_unconfigured_backend(self):
        self.assertTrue(preflight(self.cfg))
        c=copy.deepcopy(self.cfg);c['runtime']['backend']='hosted_openai_compatible'
        self.assertTrue(any('Hosted release' in x for x in preflight(c)))

    def test_budget_stops_before_transport(self):
        backend=Backend.__new__(Backend)
        backend.r=self.cfg['runtime']|{'max_model_calls_total':0}
        backend.config=self.cfg;backend.enc=type('Encoder',(),{'encode':lambda self,text:list(text.encode())})()
        backend.calls=0;backend.tokens=0
        import threading
        backend.lock=threading.Lock()
        with self.assertRaisesRegex(RuntimeFailure,'budget exhausted'):
            backend.call('A3',[{'role':'user','content':'fixture'}])
        backend.r=backend.r|{'max_model_calls_total':100,'max_input_tokens_per_call':1}
        with self.assertRaisesRegex(RuntimeFailure,'Input token budget'):
            backend.call('A3',[{'role':'user','content':'fixture'}])

    def test_native_tools_repair_cache_and_invalid_output_preservation(self):
        bundle=self.ev.get_similarity_bundle(self.case)
        correct=a1(bundle)
        class SyntheticBackend:
            def __init__(self):self.count=0;self.packets=[]
            def call(self,role,messages,tools=None,force=None):
                self.count+=1;self.packets.append(copy.deepcopy(messages))
                if tools:return {'role':'assistant','content':None,'tool_calls':[{'id':'synthetic_tool','type':'function','function':{'name':force,'arguments':canonical({'case_ref':self_case['case_ref']})}}]}
                if self.count==2:return {'role':'assistant','content':'{"bad":true}'}
                return {'role':'assistant','content':canonical(correct)}
        self_case=self.case
        with tempfile.TemporaryDirectory() as tmp:
            backend=SyntheticBackend();runner=Runner(self.cfg,self.ev,backend,tmp)
            packet={'case_ref':self.case['case_ref'],'target':self.case['target']}
            out=runner.role('A1',packet,bundle=bundle)
            self.assertEqual(out,correct)
            self.assertEqual(backend.count,3)
            self.assertTrue(list((Path(tmp)/'private').glob('*invalid*')))
            self.assertEqual(runner.role('A1',packet,bundle=bundle),correct)
            self.assertEqual(backend.count,3)
            self.assertNotIn('actual_fit',canonical(backend.packets))
            self.assertTrue(all('A2' not in json.loads(messages[1]['content']) for messages in backend.packets))

    def test_invalid_output_retry_limit_and_tool_scope(self):
        class BadBackend:
            def __init__(self):self.count=0
            def call(self,*args,**kwargs):self.count+=1;return {'content':'{}'}
        with tempfile.TemporaryDirectory() as tmp:
            backend=BadBackend();runner=Runner(self.cfg,self.ev,backend,tmp)
            with self.assertRaises(RuntimeFailure):runner.role('A3',{'case_ref':self.case['case_ref']},manifest={'review_refs':[],'usable_branches':[]})
            self.assertEqual(backend.count,2)
            with self.assertRaisesRegex(RuntimeFailure,'one allowed tool'):runner.role('A1',{'case_ref':self.case['case_ref']},bundle=self.ev.get_similarity_bundle(self.case))

    def test_three_role_integration_contexts_and_saved_decision(self):
        captured=[]
        cfg=self.cfg
        class SyntheticThreeRoleBackend:
            def call(self,role,messages,tools=None,force=None):
                captured.append((role,copy.deepcopy(messages)))
                original=json.loads(messages[1]['content'])
                if tools:
                    return {'role':'assistant','content':None,'tool_calls':[{'id':'fixture_'+role,'type':'function','function':{'name':force,'arguments':canonical({'case_ref':original['case_ref']})}}]}
                if role in ('A1','A2'):
                    bundle=json.loads(next(m['content'] for m in messages if m['role']=='tool'))
                    answer=a1(bundle) if role=='A1' else a2(bundle,cfg)
                else:
                    manifest=original['evidence_manifest']
                    answer={'case_ref':original['case_ref'],'status':'answered','predicted_fit':'fit','evidence_refs':manifest['review_refs'][:1],'rationale':'Synthetic integration fixture.','limitations':[],'abstention_reason':None}
                return {'role':'assistant','content':canonical(answer)}
        with tempfile.TemporaryDirectory() as tmp:
            runner=Runner(self.cfg,self.ev,SyntheticThreeRoleBackend(),tmp)
            result=runner.run_case(self.case)
            self.assertEqual(result['status'],'answered')
            self.assertEqual(len(captured),5)
            self.assertTrue((Path(tmp)/(self.case['case_ref']+'_prediction.json')).exists())
            for role,messages in captured:
                packet=json.loads(messages[1]['content'])
                self.assertNotIn('actual_fit',packet)
                if role in ('A1','A2'):
                    self.assertNotIn('A1',packet)
                    self.assertNotIn('A2',packet)
                if role=='A3':
                    self.assertIn('A1',packet);self.assertIn('A2',packet)
                    self.assertIn('A2_explicit_applicable_counts',packet['evidence_manifest'])

    def test_forbidden_packet_fields_blocked(self):
        from fit_b.runtime import validate_packet
        with self.assertRaises(RuntimeFailure):
            validate_packet('A1',self.case|{'actual_fit':'fit'},None)
        c=request(row(9));c['target']['review_text']='PROHIBITED'
        with self.assertRaises(RuntimeFailure):validate_packet('A2',c,None)

    def test_baseline_full_manifest_scoring_and_order_invariance(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            scheduled=[{'case_ref':'a'},{'case_ref':'b'}]
            pred=[{'case_ref':'b','status':'error','predicted_fit':None},{'case_ref':'a','status':'answered','predicted_fit':'small'}]
            gold=[{'case_ref':'b','actual_fit':'fit'},{'case_ref':'a','actual_fit':'small'}]
            base=[{'case_ref':r['case_ref']}|{k:'small' for k in self.ev.baselines(self.case)} for r in scheduled]
            for name,rows in [('scheduled',scheduled),('predictions',pred),('gold',gold),('baselines',base)]:write_csv(tmp/(name+'.csv'),rows)
            score_files(tmp/'scheduled.csv',tmp/'predictions.csv',tmp/'gold.csv',tmp/'scored',tmp/'baselines.csv')
            self.assertTrue(all(read_json(tmp/'scored/metric_recomputation.json')['baseline_matches'].values()))
            self.assertEqual(read_json(tmp/'scored/metrics.json')['full_sample_accuracy'],.5)

    def test_http_client_protocol_logging_and_failure_stop(self):
        # HTTP is mocked; no real model/service is called.
        import threading
        responses=[]
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self):return canonical(responses.pop(0)).encode()
        class Opener:
            def open(self,req,timeout):return Response()
        with tempfile.TemporaryDirectory() as tmp:
            backend=Backend.__new__(Backend)
            backend.r=self.cfg['runtime']|{'model_id':'synthetic','max_model_calls_total':4}
            backend.config=self.cfg;backend.enc=type('Encoder',(),{'encode':lambda self,text:list(text.encode())})()
            backend.calls=0;backend.tokens=0;backend.poisoned=False;backend.lock=threading.Lock()
            backend.path=Path(tmp)/'calls.jsonl';backend.ledger=Path(tmp)/'budget.json'
            with patch('fit_b.runtime.urllib.request.build_opener',return_value=Opener()),patch.dict('os.environ',{'FIT_MODEL_ENDPOINT':'http://127.0.0.1:8000/fake'}):
                responses.append({'choices':[{'message':{'role':'assistant','content':'{}'}}],'usage':None})
                self.assertEqual(backend.call('A3',[{'role':'user','content':'Synthetic fixture'}])['content'],'{}')
                responses.append({'choices':[{'message':{'role':'assistant','content':{'bad':'type'}}}]})
                with self.assertRaises(RuntimeFailure):backend.call('A3',[{'role':'user','content':'Synthetic fixture'}])
                responses.append({'choices':[{'message':{'role':'assistant','content':'{}'}}],'usage':{'prompt_tokens':9999999}})
                with self.assertRaises(RuntimeFailure):backend.call('A3',[{'role':'user','content':'Synthetic fixture'}])
                self.assertTrue(backend.poisoned)
                with self.assertRaisesRegex(RuntimeFailure,'Backend stopped'):backend.call('A3',[{'role':'user','content':'Synthetic fixture'}])
                logs=read_jsonl(backend.path)
                self.assertEqual(len(logs),3)
                self.assertEqual(logs[2]['failure_reason'],'token_usage_exceeded_reservation')
                self.assertEqual(read_json(backend.ledger)['calls_reserved'],3)

    def test_config_rejects_ignored_policy_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=copy.deepcopy(self.cfg);c['data']['size_policy']='adjacent_numeric_sizes'
            path=Path(tmp)/'config.json';write_json(path,c)
            with self.assertRaisesRegex(ValueError,'size_policy'):load_config(path)
