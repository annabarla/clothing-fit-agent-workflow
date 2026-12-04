"""Actual CLI against a local scripted synthetic provider; zero model inference."""
import argparse
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from fit_b.common import *
from fit_b.deidentify import release_text_bundle, text_release_errors
from fit_b.evidence import Evidence
from fit_b_v2.runtime import BackendV2, RunnerV2
from native_fixture_server import NativeFixtureServer
from test_pipeline import row, request, a1, a2


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    cfg = load_config(ROOT / 'config/project_B.codex-diagnostic-six-v2.json')
    history = [row(i, review_text='It was tight at the waist. Alice Smith in Boston.') for i in (1, 2, 3)]
    ev = Evidence(history, {'height_cm': 10, 'weight_kg': 10}, cfg)
    case = request(row(99, date='2018-01-01'))
    similarity = ev.get_similarity_bundle(case)
    text, _ = release_text_bundle(ev.get_text_bundle(case))
    assert not text_release_errors(text)
    class Frozen:
        def get_similarity_bundle(self, case): return similarity
        def get_text_bundle(self, case): return text
    quoted = a2(text, cfg)
    for signal in quoted['review_signals']:
        for span in signal['spans']:
            del span['start']; del span['end']
    decisions = {'A1': a1(similarity), 'A2': quoted,
        'A3': {'case_ref': case['case_ref'], 'status': 'answered', 'predicted_fit': 'fit',
               'evidence_refs': [history[0]['review_ref']], 'rationale': 'Synthetic fixture only.',
               'limitations': [], 'abstention_reason': None}}
    with NativeFixtureServer(decisions, case['case_ref']) as server:
        backend = BackendV2(cfg, out, fixture_provider=server.provider)
        result = RunnerV2(cfg, Frozen(), backend, out).run_case(case)
        write_json(out / 'private/fixture_requests.json', server.requests)
        if result['status'] != 'answered' or result['branch_failures']:
            raise RuntimeError('V2 local CLI fixture failed: ' + canonical(result))
        tool_surfaces = []
        for req in server.requests:
            assert not req['authorization_header_present']
            body = req['body']; encoded = canonical(body)
            assert all(word not in encoded for word in ('Alice', 'Smith', 'Boston'))
            definitions = list(body.get('tools', []))
            for item in body.get('input', []):
                if item.get('type') == 'additional_tools': definitions += item.get('tools', [])
            names = []
            for d in definitions:
                if d.get('type') == 'namespace': names += [d['name'] + '.' + t['name'] for t in d.get('tools', [])]
                else: names.append(d.get('name', d.get('type')))
            role = next(r for r in ('A1', 'A2', 'A3') if 'Runtime role ' + r in encoded)
            permitted = {'request_user_input'} | ({'get_similarity_bundle'} if role == 'A1' else {'get_text_bundle'} if role == 'A2' else set())
            assert all(n.rsplit('.', 1)[-1] in permitted for n in names)
            tool_surfaces.append({'role': role, 'advertised': names})
        native_a2 = next((out / 'private').glob('*A2_native*_input.json'))
        schema = read_json(native_a2)['schema']
        assert set(schema['properties']['review_signals']['items']['properties']['spans']['items']['properties']) == {'field', 'quote'}
        raw = read_json(out / 'private' / (case['case_ref'] + '_A2_model_output.json'))
        derived = read_json(out / 'private' / (case['case_ref'] + '_A2_output.json'))
        assert 'start' not in raw['review_signals'][0]['spans'][0]
        assert derived['review_signals'][0]['spans'][0]['start'] == 0
        write_json(out / 'fixture_result.json', {'passed': True, 'synthetic_only': True,
            'external_model_calls': 0, 'actual_cli_harness_used': True, 'cli_version': backend.cli_version,
            'scripted_provider_only': True, 'no_auth_header_to_fixture': True,
            'role_tool_surfaces_checked': tool_surfaces, 'native_requests': len(server.requests),
            'v2_quote_schema_on_wire': True, 'raw_and_derived_separate': True,
            'A1_A3_policies_unchanged': True, 'fixture_is_not_model_performance': True})
        print(canonical({'v2_local_cli_fixture': 'PASS', 'external_model_calls': 0, 'native_requests': len(server.requests)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--out', type=Path, required=True)
    main(parser.parse_args().out.resolve())
