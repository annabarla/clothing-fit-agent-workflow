"""Frozen six-case diagnostic orchestration. No gold access or model feedback.

Uses the unchanged native backend, three-role Runner, schemas and evidence tools.
Gold scoring runs only in tools/score_codex_diagnostic_pilot.py, a separate process.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import threading

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fit_b.common import *
from fit_b.codex_native import CodexBackend,catalog_for_roles
from fit_b.codex_case import ReleasedEvidence,permitted_case
from fit_b.codex_support import inspect_local
from fit_b.evidence import Evidence
from fit_b.runtime import Runner,RuntimeFailure
from fit_b.deidentify import text_release_errors

AUDIT=ROOT/'results/validation-coverage-v1'
PREVIOUS=ROOT/'runs/codex-validation-one-v1'
DEFAULT_CONFIG=ROOT/'config/project_B.codex-diagnostic-six.json'


class NoGoldDuringInference:
    def __init__(self):self.read_paths=set();self.blocked=[]
    def hook(self,event,args):
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=str(Path(args[0]).resolve());mode=args[1]
            if mode is None or 'r' in mode or '+' in mode:
                if p.endswith('_gold.csv') or p.endswith('/gold.csv') or '/data/raw/' in p or p.endswith('/private/validation.jsonl') or p.endswith('/private/test.jsonl') or p.endswith('/test_requests.jsonl'):
                    self.blocked.append(p);raise PermissionError('No held-out gold/raw/target records or test requests during diagnostic preparation/inference')
                self.read_paths.add(p)


def select_cases(coverage,previous_ref,seed=20261125):
    groups={'both':[],'A2_retrieval_only':[]}
    seen=set()
    for row in coverage:
        ref=row['case_ref']
        if ref in seen:raise ValueError('Duplicate case reference in coverage table')
        seen.add(ref)
        if ref==previous_ref:continue
        a1=str(row['a1_retrieval_requirement_met']).lower()=='true'
        a2=str(row['a2_retrieval_requirement_met']).lower()=='true'
        if a1 and a2:groups['both'].append(ref)
        elif a2:groups['A2_retrieval_only'].append(ref)
    rng=random.Random(seed);selected=[]
    for group,n in [('both',4),('A2_retrieval_only',2)]:
        population=sorted(groups[group])
        if len(population)<n:raise ValueError('Insufficient cases for frozen diagnostic quota: '+group)
        selected += [{'case_ref':ref,'diagnostic_stratum':group} for ref in rng.sample(population,n)]
    assert len(selected)==len({r['case_ref'] for r in selected})==6
    return selected,{g:len(v) for g,v in groups.items()}


def protected_previous_hashes():
    paths=[PREVIOUS/n for n in ('completion.json','selection.json','scheduled.csv','actual_role_outputs.json','predictions.jsonl','freeze.json')]
    paths.append(ROOT/'results/codex-onecase/authorization_consumption.json')
    return {str(p):file_hash(p) for p in paths}


def verify_hashes(hashes):
    for p,sha in hashes.items():
        if file_hash(p)!=sha:raise RuntimeFailure('Frozen artifact changed: '+str(p))


def authorization_checks(config,authorization):
    native=config['native_codex']
    if authorization.get('authority')!='student' or authorization.get('maximum_additional_validation_cases')!=6 or authorization.get('stratum_quotas')!={'both':4,'A2_retrieval_only':2} or authorization.get('final_test_authorized') is not False:
        raise RuntimeFailure('Authorization does not match six-case diagnostic scope')
    if native.get('maximum_real_cases')!=6 or native.get('maximum_role_turns')!=36 or native.get('per_case_role_turn_limit')!=6 or native.get('allow_final_test') is not False or config['evaluation']['pilot_validation_cases']!=6:
        raise RuntimeFailure('Configuration exceeds the diagnostic authorization')
    if config['runtime']['backend']!='codex_cli_chatgpt' or config['runtime'].get('autorun_when_backend_and_data_policy_configured'):
        raise RuntimeFailure('Wrong backend or unauthorized autorun')
    if not config['text_branch']['hosted_text_release_authorized'] or not authorization.get('deidentified_inputs_only') or authorization.get('gold_for_selection_or_runtime') is not False:
        raise RuntimeFailure('Privacy/gold restrictions changed')


def inference_equivalence(config):
    previous=load_config(ROOT/'config/project_B.codex-one-validation.json')
    for key in ('data','split','similarity','role_prompts','runtime'):
        if config[key]!=previous[key]:raise RuntimeFailure('Existing inference controls changed: '+key)
    for key,value in previous['text_branch'].items():
        if key!='hosted_data_policy_reference' and config['text_branch'].get(key)!=value:
            raise RuntimeFailure('Existing text retrieval/privacy control changed')
    if config['native_codex']['text_release_policy']!=previous['native_codex']['text_release_policy'] or config['native_codex']['reasoning_effort']!=previous['native_codex']['reasoning_effort']:
        raise RuntimeFailure('Existing de-identification/model settings changed')
    proof=read_json(resolve(previous['native_codex']['synthetic_model_proof']))
    if not proof.get('all_three_role_outputs_valid'):raise RuntimeFailure('Missing earlier native synthetic model validation')
    current={p.name:file_hash(p) for p in (ROOT/'fit_b').glob('*.py')}
    if proof['source_code_sha256']!=current:raise RuntimeFailure('Core inference source changed since validated native run')
    return proof


def prepare(config,prepared,run_dir):
    prepared=Path(prepared).resolve();run_dir=Path(run_dir).resolve()
    if run_dir.exists():raise RuntimeFailure('Run version exists; do not overwrite it')
    auth_path=resolve(config['native_codex']['authorization_file'])
    if file_hash(auth_path)!=config['native_codex']['authorization_sha256']:raise RuntimeFailure('Authorization digest mismatch')
    authorization_checks(config,read_json(auth_path));proof=inference_equivalence(config)
    info=inspect_local()
    if info['authentication_type']!='chatgpt' or info['cli_version']!=proof['cli_version']:raise RuntimeFailure('Existing ChatGPT authentication/validated CLI version required')
    previous_hashes=protected_previous_hashes();old_ref=read_json(PREVIOUS/'completion.json')['case_ref']
    audit_manifest=read_json(AUDIT/'delivery_manifest.json')
    if file_hash(AUDIT/'case_coverage.csv')!=audit_manifest['files']['case_coverage.csv']:raise RuntimeFailure('Coverage audit table changed')
    prepared_manifest=read_json(prepared/'manifest.json')
    for relative in ('validation_requests.jsonl','private/train.jsonl'):
        if file_hash(prepared/relative)!=prepared_manifest['files'][relative]:raise RuntimeFailure('Allowed prepared input digest mismatch')
    coverage=read_csv(AUDIT/'case_coverage.csv')
    selected,populations=select_cases(coverage,old_ref,config['native_codex']['selection_seed'])
    requests={r['case_ref']:r for r in read_jsonl(prepared/'validation_requests.jsonl')}
    expected_count=next(w['retained_rows'] for w in prepared_manifest['split']['windows'] if w['window']=='validation')
    audit_provenance=read_json(AUDIT/'provenance.json')
    if audit_provenance['prepared_manifest_sha256']!=file_hash(prepared/'manifest.json'):
        raise RuntimeFailure('Coverage audit refers to another prepared manifest')
    if len(requests)!=expected_count or len(coverage)!=len(requests):raise RuntimeFailure('Validation/audit coverage differs from prepared version')
    training=read_jsonl(prepared/'private/train.jsonl')
    ordinary=Evidence(training,prepared_manifest['training_scales'],config)
    released=ReleasedEvidence(ordinary)
    coverage_map={r['case_ref']:r for r in coverage}
    run_dir.mkdir(parents=True);private=private_dir(run_dir/'private');frozen=private_dir(private/'frozen_sources')
    write_csv(run_dir/'scheduled.csv',selected,['case_ref','diagnostic_stratum'])
    write_json(run_dir/'selection.json',{'stage':'diagnostic_validation_six','seed':config['native_codex']['selection_seed'],'method':'Sort opaque refs then random.sample without replacement within fixed retrieval strata','quotas':{'both':4,'A2_retrieval_only':2},'population_counts':populations,'scheduled_cases':selected,'excluded_previous_case':old_ref,'uses_gold':False,'new_cases':6,'test_cases':0,'representative_population_performance_estimate':False})
    plans=[];baselines=[];audit_rows=[]
    for index,selection in enumerate(selected,1):
        ref=selection['case_ref'];case_dir=private_dir(run_dir/'cases'/ref)
        source=requests[ref]
        plan={'case_ref':ref,'diagnostic_stratum':selection['diagnostic_stratum'],'order':index,'blocked_input':False}
        baseline_case=source
        try:
            case=permitted_case(source)
            baseline_case=case
            a1=released.get_similarity_bundle(case);a2=released.get_text_bundle(case)
            source_a2_count=int(coverage_map[ref]['a2_selected_nonempty_count'])
            if bool(a1['usable'])!=(selection['diagnostic_stratum']=='both') or source_a2_count<config['text_branch']['minimum_reviews_with_explicit_applicable_signals'] or len(a2['records'])!=source_a2_count:
                raise RuntimeFailure('Selected stratum no longer agrees with unchanged retrieval rules')
            if text_release_errors(a2):raise RuntimeFailure('De-identification release gate rejected input')
            write_json(case_dir/'permitted_request.json',case)
            write_json(case_dir/'similarity_bundle.json',a1);write_json(case_dir/'text_bundle.json',a2)
            plan.update({'request_sha256':digest(case),'A1_bundle_sha256':digest(a1),'A2_bundle_sha256':digest(a2),'A1_retrieval_met':a1['usable'],'A1_neighbours':a1['neighbour_count'],'A2_selected_reviews':len(a2['records'])})
        except Exception as exc:
            plan.update({'blocked_input':True,'block_type':type(exc).__name__,'block_reason':str(exc) if isinstance(exc,RuntimeFailure) else 'Input validation failed; no model dispatch'})
        # Deterministic baseline source is training only, independent of gold.
        baselines.append({'case_ref':ref}|ordinary.baselines(baseline_case))
        audit_rows.append(plan.copy());plans.append(plan)
    write_jsonl(private/'case_plan.jsonl',plans)
    write_csv(run_dir/'input_check_log.csv',audit_rows)
    write_csv(run_dir/'baselines.csv',baselines)
    write_json(run_dir/'deidentification_audit.json',{'policy':config['native_codex']['text_release_policy'],'fields':released.audit,'masked_tokens':sum(r['masked_tokens'] for r in released.audit),'reviews_selected_across_cases':sum(p.get('A2_selected_reviews',0) for p in plans),'blocked_inputs':sum(p['blocked_input'] for p in plans),'limitation':'Mechanical lexical minimization; no formal anonymity or semantic-correctness guarantee'})
    source_paths=list((ROOT/'fit_b').glob('*.py'))+[Path(__file__).resolve(),ROOT/'tools/score_codex_diagnostic_pilot.py',auth_path]
    source_paths += [resolve(p) for p in config['role_prompts'].values()]+list((ROOT/'schemas').glob('*.json'))
    hashes={str(p):file_hash(p) for p in source_paths}
    for p in source_paths:
        target=frozen/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    write_json(frozen/'configuration.json',config)
    # File digest inventory freezes exact inputs/baselines before any model call.
    input_hashes={str(p):file_hash(p) for p in run_dir.rglob('*') if p.is_file()}
    write_json(run_dir/'freeze.json',{'stage':'diagnostic_validation_six','config':config,'config_sha256':digest(config),'source_sha256':hashes,'input_sha256':input_hashes,'previous_case_sha256':previous_hashes,'prepared_manifest_sha256':file_hash(prepared/'manifest.json'),'validation_requests_sha256':file_hash(prepared/'validation_requests.jsonl'),'training_sha256':file_hash(prepared/'private/train.jsonl'),'created_at':now(),'gold_read_before_freeze':False,'student_authorization_only':True,'final_test_authorized':False,'cli_version':info['cli_version']})
    verify_hashes(previous_hashes)
    return {'prepared_cases':6,'strata':{'both':4,'A2_retrieval_only':2},'blocked_inputs':sum(p['blocked_input'] for p in plans),'seed':config['native_codex']['selection_seed']}


class StageBudget:
    def __init__(self,config,run_dir):
        self.config=config;self.run_dir=Path(run_dir);self.lock=threading.Lock();self.reserved_turns=0;self.tokens=0;self.updates=0;self.stopped=False;self.save()
    def reserve(self):
        with self.lock:
            if self.stopped or self.reserved_turns>=36:raise RuntimeFailure('Diagnostic stage budget prevents another role turn')
            self.reserved_turns+=1;self.save()
    def observe(self,delta):
        if delta<=0:return
        with self.lock:
            self.tokens+=delta;self.updates+=1
            self.stopped |= self.tokens>self.config['runtime']['max_total_tokens'] or self.updates>self.config['runtime']['max_model_calls_total']
            self.save()
            if self.stopped:raise RuntimeFailure('Observed diagnostic stage usage target exceeded; no further dispatch')
    def save(self):
        write_json(self.run_dir/'stage_usage.json',{'reserved_role_attempts':self.reserved_turns,'maximum_role_attempts':36,'observed_total_tokens':self.tokens,'observed_usage_updates':self.updates,'stop_after_observed_overrun':self.stopped,'unsupported_guarantees':'No hard pre-request backend token cap or certified hidden request count'})


class DiagnosticBackend(CodexBackend):
    def __init__(self,config,run_dir,budget):super().__init__(config,run_dir);self.stage_budget=budget
    def invoke_role(self,*args,**kwargs):
        self.stage_budget.reserve()
        return super().invoke_role(*args,**kwargs)
    def _account_usage(self,previous,total,last):
        delta=max(0,total.get('totalTokens',0)-previous.get('totalTokens',0))
        try:return super()._account_usage(previous,total,last)
        finally:self.stage_budget.observe(delta)


class FrozenEvidence:
    def __init__(self,case_dir):self.case_dir=Path(case_dir)
    def get_similarity_bundle(self,case):return read_json(self.case_dir/'similarity_bundle.json')
    def get_text_bundle(self,case):return read_json(self.case_dir/'text_bundle.json')


def error_result(ref,category,reason):
    return {'case_ref':ref,'status':'error','predicted_fit':None,'evidence_refs':[],'branch_failures':{},'error_category':category,'error':reason}


def predict(run_dir):
    run_dir=Path(run_dir).resolve()
    if (run_dir/'outputs_frozen.json').exists() or (run_dir/'scoring_started.json').exists():raise RuntimeFailure('Outputs already frozen/scoring started; no further model calls allowed')
    freeze=read_json(run_dir/'freeze.json');config=freeze['config']
    authorization_checks(config,read_json(resolve(config['native_codex']['authorization_file'])))
    verify_hashes(freeze['source_sha256']);verify_hashes(freeze['input_sha256']);verify_hashes(freeze['previous_case_sha256'])
    info=inspect_local()
    if info['authentication_type']!='chatgpt' or info['cli_version']!=freeze['cli_version']:raise RuntimeFailure('Validated CLI/authentication changed')
    plans=read_jsonl(run_dir/'private/case_plan.jsonl')
    if len(plans)!=6:raise RuntimeFailure('Exactly six frozen case plans required')
    ledger=resolve(config['native_codex']['consumption_ledger']);ledger.parent.mkdir(parents=True,exist_ok=True)
    claim={'authority':'student','case_refs':[p['case_ref'] for p in plans],'run_dir':str(run_dir),'maximum_new_cases':6,'claimed_at':now(),'state':'CLAIMED_BEFORE_FIRST_MODEL_CALL','previous_case_unchanged':True,'final_test_authorized':False}
    try:
        with ledger.open('x') as f:f.write(canonical(claim)+'\n')
    except FileExistsError:raise RuntimeFailure('Six-case authorization already claimed; do not repeat or replace cases') from None
    budget=StageBudget(config,run_dir);results=[]
    for plan in plans:
        ref=plan['case_ref'];case_dir=run_dir/'cases'/ref
        if plan['blocked_input']:
            result=error_result(ref,'blocked_input',plan.get('block_reason','Input blocked before dispatch'))
        elif budget.stopped:
            result=error_result(ref,'budget_blocked','Stage observed-usage stop reached before this case')
        else:
            backend=None
            try:
                case=read_json(case_dir/'permitted_request.json')
                backend=DiagnosticBackend(config,case_dir,budget)
                result=Runner(config,FrozenEvidence(case_dir),backend,case_dir).run_case(case)
            except Exception as exc:
                result=error_result(ref,'runtime_error',str(exc) if isinstance(exc,RuntimeFailure) else 'Runtime exception: '+type(exc).__name__)
            finally:
                if backend:
                    write_json(case_dir/'case_usage.json',{'started_role_turns':backend.calls,'observed_total_tokens':backend.tokens,'observed_usage_updates':backend.observed_requests,'model_id':backend.selected_model,'cli_version':backend.cli_version})
        result['diagnostic_stratum']=plan['diagnostic_stratum'];results.append(result)
        write_json(case_dir/'case_result.json',result)
        write_jsonl(run_dir/'predictions.jsonl',results)
        write_csv(run_dir/'predictions.csv',[{k:r.get(k) for k in ('case_ref','status','predicted_fit')} for r in results])
        print(canonical({'case_number':plan['order'],'of':6,'stratum':plan['diagnostic_stratum'],'A3_status':result['status'],'predicted_fit':result.get('predicted_fit'),'branch_failures':result.get('branch_failures',{}),'observed_stage_tokens':budget.tokens}),flush=True)
    verify_hashes(freeze['previous_case_sha256'])
    write_json(run_dir/'completion.json',{'stage':'diagnostic_validation_six','all_scheduled_cases_recorded':len(results)==6,'new_validation_cases':6,'test_cases':0,'answered':sum(r['status']=='answered' for r in results),'abstained':sum(r['status']=='abstained' for r in results),'runtime_or_blocked_errors':sum(r['status']=='error' for r in results),'observed_total_tokens':budget.tokens,'reserved_role_attempts':budget.reserved_turns,'gold_read':False,'completed_at':now()})
    write_json(ledger,claim|{'state':'COMPLETED_SIX_CASE_ATTEMPT','completion_sha256':file_hash(run_dir/'completion.json')})
    freeze_outputs(run_dir)


def freeze_outputs(run_dir):
    run_dir=Path(run_dir).resolve()
    if (run_dir/'outputs_frozen.json').exists():raise RuntimeFailure('Output freeze already exists; do not overwrite it')
    freeze=read_json(run_dir/'freeze.json');verify_hashes(freeze['previous_case_sha256'])
    scheduled=read_csv(run_dir/'scheduled.csv');predictions=read_jsonl(run_dir/'predictions.jsonl')
    if len(scheduled)!=6 or {r['case_ref'] for r in scheduled}!={r['case_ref'] for r in predictions} or len(predictions)!=6:
        raise RuntimeFailure('All six scheduled cases, including failures, must be saved before output freeze')
    hashes={str(p):file_hash(p) for p in run_dir.rglob('*') if p.is_file() and p.name not in ('outputs_frozen.json','scoring_started.json')}
    write_json(run_dir/'outputs_frozen.json',{'phase':'ALL_SIX_OUTPUTS_FROZEN_BEFORE_GOLD_SCORING','scheduled_cases':6,'gold_read_during_inference':False,'files_sha256':hashes,'frozen_at':now(),'no_further_model_calls':True})
    print('All six outputs frozen; gold scoring may now run in the separate verifier.',flush=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','predict','freeze-outputs']);p.add_argument('--run',type=Path,required=True);p.add_argument('--prepared',type=Path,default=ROOT/'artifacts/prepared-v1');p.add_argument('--config',type=Path,default=DEFAULT_CONFIG);a=p.parse_args()
    guard=NoGoldDuringInference();sys.addaudithook(guard.hook)
    if a.stage=='prepare':print(canonical(prepare(load_config(a.config),a.prepared,a.run)))
    elif a.stage=='predict':predict(a.run)
    else:freeze_outputs(a.run)
    # Trace is outside immutable run outputs so it cannot invalidate their freeze.
    path=ROOT/'results/codex-diagnostic-six'/('access_'+a.stage+'.json')
    write_json(path,{'read_paths':sorted(guard.read_paths),'forbidden_attempts':guard.blocked,'gold_reads':0,'stage':a.stage})


if __name__=='__main__':
    try:main()
    except (RuntimeFailure,ValueError) as exc:raise SystemExit(str(exc))
