"""Explicit staged native run. Synthetic validation first; one claimed real case only."""
import argparse
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from fit_b.common import *
from fit_b.runtime import Runner,RuntimeFailure
from fit_b.codex_native import CodexBackend,AppServer,catalog_for_roles,server_settings
from fit_b.codex_case import ReleasedEvidence,run_single
from fit_b.evidence import Evidence
from fit_b.data import request


def synthetic(config,output):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    from test_pipeline import row
    history=[row(i,label=l,review_text='It was tight at the waist.',review_summary='Tight at the waist.') for i,l in enumerate(LABELS,1)]
    target=request(row(9,date='2018-01-01',height_cm=167,weight_kg=62))
    evidence=ReleasedEvidence(Evidence(history,{'height_cm':10,'weight_kg':10},config))
    backend=CodexBackend(config,output)
    result=Runner(config,evidence,backend,output).run_case(target)
    valid=all((output/'private'/(target['case_ref']+'_'+r+'_output.json')).exists() for r in ('A1','A2','A3'))
    summary={'synthetic_only':True,'actual_codex_model_inference':backend.observed_requests>0,'native_model_requests_attempted':True,'all_three_role_outputs_valid':valid,'model_id':backend.selected_model,'cli_version':backend.cli_version,'started_role_turns':backend.calls,'observed_total_tokens':backend.tokens,'observed_usage_updates':backend.observed_requests,'prediction':result,'completed_at':now(),'not_model_performance':True,'config_sha256':digest(config),'source_code_sha256':{p.name:file_hash(p) for p in (ROOT/'fit_b').glob('*.py')}}
    write_json(output/'completion.json',summary)
    print(canonical({k:v for k,v in summary.items() if k!='prediction'}))
    if not valid:raise SystemExit('Synthetic native role validation failed; real case must not run')


def main():
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['inspect-model','synthetic','validation-one'],required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--prepared',type=Path,default=ROOT/'artifacts/prepared-v1');p.add_argument('--fixture-proof',type=Path,default=ROOT/'results/codex-adapter-local-fixture-v6/fixture_result.json');p.add_argument('--config',type=Path,default=ROOT/'config/project_B.codex-one-validation.json');a=p.parse_args()
    c=load_config(a.config)
    if a.mode=='inspect-model':
        import tempfile
        a.out.mkdir(parents=True,exist_ok=False)
        with tempfile.TemporaryDirectory(prefix='fit-b-model-inspection-') as temp:
            work=Path(temp);write_json(work/'catalog.json',catalog_for_roles())
            client=AppServer(work,server_settings(work/'catalog.json'))
            try:
                models=client.request('model/list',{'limit':100,'includeHidden':False})
                thread=client.request('thread/start',{'modelProvider':'openai','cwd':str(work),'approvalPolicy':'never','sandbox':'read-only','ephemeral':True,'environments':[],'baseInstructions':'Synthetic metadata inspection only. No turn will be started.','developerInstructions':'','dynamicTools':[]})
                data={'model_catalog':models,'default_thread_model':thread['model'],'provider':thread['modelProvider'],'model_calls':0,'auth_type':client.auth_type}
                write_json(a.out/'model_inspection.json',data)
                print(canonical({k:v for k,v in data.items() if k!='model_catalog'}))
            finally:client.close()
    elif a.mode=='synthetic':synthetic(c,a.out)
    else:print(canonical(run_single(c,a.prepared,a.out,a.fixture_proof)))


if __name__=='__main__':
    try:main()
    except RuntimeFailure as exc:raise SystemExit(str(exc))
