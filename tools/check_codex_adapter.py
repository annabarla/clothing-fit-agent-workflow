"""Native harness integration check against a LOCAL scripted fixture, no real model."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
import argparse
from fit_b.common import *
from fit_b.runtime import Runner
from fit_b.codex_native import CodexBackend
from fit_b.evidence import Evidence
from fit_b.deidentify import release_text_bundle,text_release_errors
from native_fixture_server import NativeFixtureServer
from test_pipeline import row, request, a1, a2


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path);args=p.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    cfg=load_config(ROOT/'config/project_B.codex-one-validation.json')
    cfg['runtime']['model_id']='gpt-6.1-sol'
    history=[row(i,label=l,review_text='It was tight at the waist. Alice Smith in Boston.') for i,l in enumerate(LABELS,1)]
    ev=Evidence(history,{'height_cm':10,'weight_kg':10},cfg)
    target=request(row(99,date='2018-01-01'))
    sim=ev.get_similarity_bundle(target);txt,audit=release_text_bundle(ev.get_text_bundle(target))
    assert not text_release_errors(txt)
    class ReleasedEvidence:
        def get_similarity_bundle(self,case):return sim
        def get_text_bundle(self,case):return txt
    decisions={'A1':a1(sim),'A2':a2(txt,cfg),'A3':{'case_ref':target['case_ref'],'status':'answered','predicted_fit':'fit','evidence_refs':[history[0]['review_ref']],'rationale':'Synthetic local fixture only.','limitations':[],'abstention_reason':None}}
    with NativeFixtureServer(decisions,target['case_ref']) as server:
        backend=CodexBackend(cfg,out,server.provider)
        runner=Runner(cfg,ReleasedEvidence(),backend,out)
        result=runner.run_case(target)
        if result['status']!='answered':
            write_json(out/'fixture_result.json',{'synthetic_only':True,'external_model_calls':0,'passed':False,'prediction':result})
            raise SystemExit('Local native fixture failed; inspect restricted logs')
        def tool_names(tools):
            names=[]
            for tool in tools:
                if tool.get('type')=='namespace':names += [tool['name']+'.'+t['name'] for t in tool.get('tools',[])]
                else:names.append(tool.get('name',tool.get('type')))
            return names
        write_json(out/'private/fixture_requests.json',server.requests)
        observed=[]
        for r in server.requests:
            assert not r['authorization_header_present'], 'Authentication header must not reach a fixture server'
            body=r['body'];encoded=canonical(body)
            assert 'Alice' not in encoded and 'Smith' not in encoded and 'Boston' not in encoded
            definitions=list(body.get('tools',[]))
            for item in body.get('input',[]):
                if item.get('type')=='additional_tools': definitions.extend(item.get('tools',[]))
            names=tool_names(definitions);observed.append(names)
            unsafe=[n for n in names if n.rsplit('.',1)[-1] not in {'update_plan','request_user_input','get_similarity_bundle','get_text_bundle'}]
            assert not unsafe, 'Unexpected native tool surface: '+str(unsafe)
            if 'Runtime role A1' in encoded:
                assert any(n.rsplit('.',1)[-1]=='get_similarity_bundle' for n in names)
            if 'Runtime role A2' in encoded:
                assert any(n.rsplit('.',1)[-1]=='get_text_bundle' for n in names)
            if 'Runtime role A3' in encoded:
                assert not any(n.rsplit('.',1)[-1] in {'get_similarity_bundle','get_text_bundle'} for n in names)
        write_json(out/'fixture_result.json',{'passed':True,'synthetic_only':True,'external_model_calls':0,'actual_codex_harness_used':True,'scripted_local_provider':True,'cli_version':backend.cli_version,'model_profile_tested':'gpt-6.1-sol','native_http_requests':len(server.requests),'observed_tool_surfaces':observed,'no_auth_header_sent_to_fixture':True,'review_identifiers_removed':True,'native_outputs':'Scripted fixtures, NOT observed model performance','prediction':result})
    print(canonical({'local_native_fixture':'PASS','real_model_calls':0,'roles':['A1','A2','A3']}))


if __name__=='__main__':main()
