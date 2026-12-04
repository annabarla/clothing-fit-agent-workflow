"""Offline protection tests. No remote model is called."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fit_b.common import *
from fit_b.codex_case import permitted_case,claim_authorization,ReleasedEvidence
from fit_b.codex_native import CodexBackend,child_environment,catalog_for_roles
from fit_b.codex_support import requirements
from fit_b.deidentify import minimize_text,release_text_bundle,text_release_errors
from fit_b.runtime import RuntimeFailure,Runner
from test_pipeline import row,request,a1,a2
from fit_b.evidence import Evidence


class NativeProtectionChecks(unittest.TestCase):
    def setUp(self):self.cfg=load_config(ROOT/'config/project_B.codex-one-validation.json')
    def test_names_contact_location_dates_ids_removed(self):
        text,_=minimize_text('Alice Smith in Boston at 123 Main St, 2026-11-25. @alice https://example.org alice@example.org 555-123-4567. It was not tight at the waist.')
        for word in ['Alice','Smith','Boston','123','Main','2026','alice@example','example.org','555']:
            self.assertNotIn(word,text)
        self.assertIn('not tight at the waist',text)
    def test_all_released_words_are_approved(self):
        b={'bundle_ref':'original','records':[{'review_ref':'synthetic_ref','review_text':'Alice Jones said it was tight.','review_summary':'Event in Boston'}]}
        released,audit=release_text_bundle(b)
        self.assertFalse(text_release_errors(released));self.assertGreater(sum(r['masked_tokens'] for r in audit),0)
        released['records'][0]['review_text']+=' alice@example.com'
        self.assertTrue(text_release_errors(released))
    def test_target_forbidden_fields_cannot_enter_native_case(self):
        c=request(row(9))
        for key in ['review_text','review_summary','rating','actual_fit','label']:
            bad=copy.deepcopy(c);bad['target'][key]='SYNTHETIC_HIDDEN_SENTINEL'
            with self.assertRaises(RuntimeFailure):permitted_case(bad,synthetic=True)
    def test_arbitrary_profile_strings_removed(self):
        c=request(row(9,body_type='Alice Smith in Boston'))
        self.assertIsNone(permitted_case(c,synthetic=True)['target']['body_type'])
    def test_single_case_authorization_cannot_be_claimed_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=copy.deepcopy(self.cfg);c['native_codex']['consumption_ledger']=str(Path(tmp)/'ledger.json')
            claim_authorization(c,'case_synthetic','synthetic_run')
            with self.assertRaises(RuntimeFailure):claim_authorization(c,'different_case','other_run')
    def test_current_student_authorization_passes_without_professor_claim(self):
        self.assertFalse(requirements(self.cfg,{'cli_available':True,'authentication_type':'chatgpt'}))
        auth=read_json(resolve(self.cfg['native_codex']['authorization_file']))
        self.assertEqual(auth['authority'],'student');self.assertFalse(auth['professor_approved_exception_established'])
    def test_child_environment_has_no_api_fallback(self):
        with patch.dict('os.environ',{'OPENAI_API_KEY':'SYNTHETIC_SECRET','CODEX_API_KEY':'SYNTHETIC_SECRET','FIT_MODEL_API_KEY':'SYNTHETIC_SECRET'}):
            env=child_environment()
            self.assertNotIn('OPENAI_API_KEY',env);self.assertNotIn('CODEX_API_KEY',env);self.assertNotIn('FIT_MODEL_API_KEY',env)
    def test_usage_is_observed_and_exceedance_stops_next_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend=CodexBackend.__new__(CodexBackend)
            backend.lock=__import__('threading').Lock();backend.tokens=0;backend.observed_requests=0;backend.calls=1;backend.poisoned=False;backend.run_dir=Path(tmp)
            backend.r=self.cfg['runtime']|{'max_total_tokens':100}
            with self.assertRaisesRegex(RuntimeFailure,'Observed native total'):
                backend._account_usage({}, {'totalTokens':101}, {'inputTokens':100,'outputTokens':1})
            self.assertTrue(backend.poisoned)
            self.assertEqual(read_json(Path(tmp)/'native_usage.json')['observed_total_tokens'],101)
    def test_catalog_removes_all_file_capable_model_tools(self):
        class Result:
            returncode=0
            stdout='{"models":[{"slug":"synthetic","tool_mode":"code_mode_only","shell_type":"unified_exec","apply_patch_tool_type":"freeform","experimental_supported_tools":["clock"],"supports_search_tool":true}]}'
        with patch('fit_b.codex_native.subprocess.run',return_value=Result()):
            model=catalog_for_roles()['models'][0]
        self.assertEqual(model['tool_mode'],'direct');self.assertEqual(model['shell_type'],'disabled');self.assertIsNone(model['apply_patch_tool_type']);self.assertFalse(model['experimental_supported_tools']);self.assertFalse(model['supports_search_tool'])
    def test_released_evidence_excludes_labels_in_text_and_preserves_span_source(self):
        ev=ReleasedEvidence(Evidence([row(i,review_text='It was tight at the waist. Alice Smith.') for i in (1,2,3)],{'height_cm':10,'weight_kg':10},self.cfg))
        case=request(row(9,date='2018-01-01'))
        bundle=ev.get_text_bundle(case)
        self.assertNotIn('Alice',canonical(bundle));self.assertNotIn('"label"',canonical(bundle))
        self.assertTrue(bundle['records'][0]['review_text'].startswith('it was tight at the waist.'))

    def test_account_control_metadata_does_not_log_identity(self):
        from fit_b.codex_native import safe_event
        event={'id':2,'result':{'account':{'type':'chatgpt','email':'SYNTHETIC_EMAIL','accountId':'SYNTHETIC_ACCOUNT'}}}
        cleaned=safe_event(event)
        self.assertNotIn('SYNTHETIC_EMAIL',canonical(cleaned));self.assertNotIn('SYNTHETIC_ACCOUNT',canonical(cleaned))
        self.assertEqual(cleaned['result']['account']['type'],'chatgpt')
