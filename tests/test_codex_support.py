"""Offline native-backend checks. These tests never invoke a real model."""
import copy
import unittest
from unittest.mock import patch
from fit_b.common import load_config, ROOT
from fit_b.codex_support import requirements, inspect_local
from fit_b.runtime import preflight, run, RuntimeFailure


class CodexSupportChecks(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT/'config/project_B.codex-investigation.json')
        self.discovery = {'cli_available':True, 'authentication_type':'chatgpt'}

    def test_no_http_endpoint_or_tokenizer_assumed(self):
        with patch('fit_b.codex_support.inspect_local', return_value=self.discovery):
            issues = preflight(self.config)
        self.assertFalse(any('endpoint' in x.lower() or 'tiktoken' in x.lower() or 'api_key_env' in x for x in issues))
        self.assertTrue(any('release' in x for x in issues))

    def test_data_permission_cannot_be_inferred_from_chatgpt_login(self):
        issues = requirements(self.config, self.discovery)
        self.assertTrue(any('course-compatible' in x for x in issues))

    def test_permission_alone_does_not_silently_relax_native_contract(self):
        c = copy.deepcopy(self.config)
        c['text_branch']['hosted_text_release_authorized'] = True
        c['text_branch']['hosted_data_policy_reference'] = 'SYNTHETIC permission fixture only'
        c['runtime']['strict_experiment_contract_verified'] = True
        issues = requirements(c, self.discovery)
        self.assertTrue(any('per-model-request' in x for x in issues))
        self.assertEqual(len(issues), 1)

    def test_api_key_authentication_never_used_as_fallback(self):
        issues = requirements(self.config, self.discovery | {'authentication_type':'api_key'})
        self.assertTrue(any('API-key fallback is disabled' in x for x in issues))

    def test_missing_cli_and_multicase_scope_are_blocked(self):
        c = copy.deepcopy(self.config); c['evaluation']['pilot_validation_cases'] = 6
        issues = requirements(c, {'cli_available':False})
        self.assertTrue(any('Install' in x for x in issues))
        self.assertTrue(any('exactly one validation case' in x for x in issues))

    def test_final_test_guard_precedes_data_access(self):
        with patch('fit_b.runtime.verify_prepared', side_effect=AssertionError('Should not open prepared files')):
            with self.assertRaisesRegex(RuntimeFailure, 'Final-test inference is not authorized'):
                run(self.config, '/unreadable-prepared', '/unused-output', 'predict')

    def test_real_pilot_blocked_before_data_loading_or_http_backend(self):
        with patch('fit_b.codex_support.inspect_local', return_value=self.discovery), patch('fit_b.runtime.verify_prepared', side_effect=AssertionError('Should not open prepared files')), patch('fit_b.runtime.Backend', side_effect=AssertionError('Should not choose HTTP')):
            with self.assertRaisesRegex(RuntimeFailure, 'Real inference NOT RUN'):
                run(self.config, '/unreadable-prepared', '/unused-output', 'pilot')

    def test_auth_status_is_reduced_without_exposing_credentials(self):
        class Result:
            def __init__(self, stdout, stderr='', returncode=0):
                self.stdout=stdout;self.stderr=stderr;self.returncode=returncode
        responses=[Result('codex-cli synthetic-version'),Result('Logged in using ChatGPT\nSYNTHETIC_CREDENTIAL_SENTINEL'),Result('--json --output-schema --ephemeral --ignore-user-config')]
        with patch('fit_b.codex_support.shutil.which', return_value='/synthetic/codex'), patch('fit_b.codex_support.subprocess.run', side_effect=responses):
            result=inspect_local()
        self.assertEqual(result['authentication_type'],'chatgpt')
        self.assertNotIn('SYNTHETIC_CREDENTIAL_SENTINEL',str(result))
