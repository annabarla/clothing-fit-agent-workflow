"""Meaningful offline contract checks; external process/network use is forbidden."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from portable_fit.core import bundles, load_config, numeric, prepare, read, write
from portable_fit.workflow import execute, resolve_quotes, score

ROOT=Path(__file__).resolve().parents[1]


class PortableChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.config=ROOT/'examples/clothing_metric/config.json'
        self.source=ROOT/'examples/clothing_metric/synthetic_reviews.jsonl'

    def prepared(self,name='clothing_metric'):
        p=self.base/name
        prepare(ROOT/f'examples/{name}/config.json',ROOT/f'examples/{name}/synthetic_reviews.jsonl',p)
        return p

    def test_both_domains_complete_without_provider_calls(self):
        with patch('subprocess.Popen',side_effect=AssertionError('No process')), patch('socket.socket',side_effect=AssertionError('No network')):
            for name in ('clothing_metric','footwear'):
                p=self.prepared(name);run=self.base/(name+'-run')
                execute(p,run)
                self.assertEqual(read(run/'status.json')['state'],'FROZEN')
                result=score(p,run,self.base/(name+'-score'))
                self.assertTrue(result['synthetic'])
                self.assertFalse(read(run/'output_freeze.json')['model_inference'])

    def test_units_and_invalid_values(self):
        self.assertAlmostEqual(numeric('150','lb','kg')[0],68.0388555)
        self.assertAlmostEqual(numeric("5' 6\"",'ft_in','cm')[0],167.64)
        self.assertEqual(numeric(250,'mm','cm'),(25,'valid'))
        for value in ('-1','inf','text',0): self.assertEqual(numeric(value,'cm','cm'),(None,'parse_error'))
        self.assertEqual(numeric(None,'kg','kg'),(None,'missing'))

    def test_csv_mapping_and_size_type_are_explicit(self):
        import csv
        rows=[json.loads(line) for line in self.source.read_text().splitlines()]
        p=self.base/'input.csv'
        with p.open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
        c=read(self.config);c['format']='csv';cfg=self.base/'config.json';write(cfg,c)
        dest=self.base/'csv-prepared';prepare(cfg,p,dest)
        self.assertIsInstance(read(dest/'validation_requests.json')[0]['target']['size_code'],str)
        self.assertEqual(read(dest/'private/history.json')[0]['profile']['height'],160)

    def test_hidden_columns_cannot_be_profile_features(self):
        c=read(self.config); c['features']['shape']['column']='recorded_fit'
        p=self.base/'config.json';write(p,c)
        with self.assertRaises(AssertionError): load_config(p)

    def test_outcome_cannot_be_mapped_as_size(self):
        c=read(self.config);c['columns']['size']=c['columns']['label']
        p=self.base/'config.json';write(p,c)
        with self.assertRaises(AssertionError):load_config(p)

    def test_input_target_text_and_labels_never_enter_role_packets(self):
        p=self.prepared();run=self.base/'run'
        execute(p,run)
        for role in ('A1','A2','A3'):
            packet=read(run/'private'/f'{role}_input.json')
            self.assertEqual(set(packet['target']),{'item_ref','size_code','date','profile','feature_flags'})
            self.assertNotIn('label',packet['target'])
            self.assertNotIn('recorded_fit',packet['target'])
            self.assertNotIn('review_text',packet['target'])
            self.assertNotIn('review_summary',packet['target'])
        a2=read(run/'private/A2_bundle.json')
        self.assertTrue(all('label' not in r and 'reported_fit' not in r for r in a2['records']))
        self.assertNotIn('A1',read(run/'private/A2_input.json'))

    def test_inference_does_not_open_gold_even_for_hashing(self):
        p=self.prepared();original=Path.read_bytes;original_text=Path.read_text
        def guarded(path,*args,**kwargs):
            if str(path).endswith('_gold.json'): raise AssertionError('Gold accessed during inference')
            return original(path,*args,**kwargs)
        def guarded_text(path,*args,**kwargs):
            if str(path).endswith('_gold.json'): raise AssertionError('Gold accessed during inference')
            return original_text(path,*args,**kwargs)
        with patch.object(Path,'read_bytes',guarded),patch.object(Path,'read_text',guarded_text): execute(p,self.base/'run')

    def test_exact_quote_missing_ambiguous_and_raw_preservation(self):
        raw={'review_signals':[{'review_ref':'r','spans':[{'field':'review_text','quote':'fits well'}]}]}
        saved=copy.deepcopy(raw)
        result=resolve_quotes(raw,{'records':[{'review_ref':'r','review_text':'It fits well.'}]})
        self.assertEqual(result['review_signals'][0]['spans'][0]['start'],3)
        self.assertEqual(raw,saved)
        for text in ('No signal.','fits well and fits well'):
            with self.assertRaises(ValueError): resolve_quotes(raw,{'records':[{'review_ref':'r','review_text':text}]})

    def test_output_tampering_stops_before_gold(self):
        p=self.prepared();run=self.base/'run';execute(p,run)
        (run/'decision.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'Frozen output changed'):score(p,run,self.base/'score')
        self.assertFalse((self.base/'score').exists())

    def test_no_overwrite_and_native_authorisation_gate(self):
        p=self.prepared();run=self.base/'run';execute(p,run)
        with self.assertRaisesRegex(ValueError,'Output exists'):execute(p,run)
        ref=read(p/'validation_requests.json')[0]['case_ref']
        with patch('subprocess.Popen',side_effect=AssertionError('Must not dispatch')):
            with self.assertRaisesRegex(ValueError,'authorisation'):execute(p,self.base/'native',ref,backend='codex')
        self.assertFalse((self.base/'native').exists())

    def test_training_dates_users_and_typed_sizes(self):
        p=self.prepared();c=read(p/'config.json');m=read(p/'manifest.json')
        history=read(p/'private/history.json');case=read(p/'validation_requests.json')[0]
        self.assertTrue(all(r['date']<case['target']['date'] for r in history))
        original_count=bundles(case,history,c,m['training_scales'])[0]['candidate_count']
        same_day=copy.deepcopy(history[0]);same_day['date']=case['target']['date'];same_day['review_ref']='same-day'
        wrong_type=copy.deepcopy(history[0]);wrong_type['size_code']=str(wrong_type['size_code']);wrong_type['review_ref']='wrong-size-type'
        self.assertEqual(bundles(case,history+[same_day,wrong_type],c,m['training_scales'])[0]['candidate_count'],original_count)

    def test_no_usable_history_produces_abstention(self):
        p=self.prepared();case=read(p/'validation_requests.json')[0];case['target']['item_ref']='unseen'
        # A new prepared fixture must carry a matching integrity inventory.
        write(p/'validation_requests.json',[case]);m=read(p/'manifest.json')
        import hashlib
        m['files_sha256']['validation_requests.json']=hashlib.sha256((p/'validation_requests.json').read_bytes()).hexdigest()
        write(p/'manifest.json',m)
        result=execute(p,self.base/'run')
        self.assertEqual(result['status'],'abstained');self.assertIsNone(result['predicted_label'])


if __name__=='__main__': unittest.main()
