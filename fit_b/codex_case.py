"""Single-case authorized native workflow. No test sampling or gold parsing."""
import random
import re
from copy import deepcopy
from pathlib import Path
from .common import *
from .codex_native import CodexBackend
from .codex_support import requirements,inspect_local
from .data import verify_prepared
from .deidentify import release_text_bundle,text_release_errors
from .evidence import Evidence
from .runtime import Runner, RuntimeFailure,validate_packet

BODY_TYPES={'athletic','full bust','hourglass','pear','petite','straight & narrow','apple'}


def permitted_profile(profile):
    p=deepcopy(profile)
    if p.get('body_type') not in BODY_TYPES:p['body_type']=None
    return p


def permitted_case(case,synthetic=False):
    validate_packet('A1',case,None)
    out=deepcopy(case);out['target']=permitted_profile(out['target'])
    if not synthetic:
        if not re.fullmatch(r'case_[a-f0-9]{24}',out['case_ref']) or not re.fullmatch(r'item_[a-f0-9]{24}',out['target']['item_ref']):
            raise RuntimeFailure('Real case references must be opaque prepared references')
        if set(out['target']['feature_flags'])!={'height_cm','weight_kg'} or any(v not in {'valid','missing','parse_error','unusual','invalid_nonpositive_or_nonfinite'} for v in out['target']['feature_flags'].values()):
            raise RuntimeFailure('Unexpected target missingness flag')
        if not isinstance(out['target']['selected_size_code'],(str,int,float)):
            raise RuntimeFailure('Unexpected size code type')
        if isinstance(out['target']['selected_size_code'],str) and not re.fullmatch(r'[A-Za-z0-9 .+-]{1,12}',out['target']['selected_size_code']):
            raise RuntimeFailure('Unexpected free text in size code')
    return out


class ReleasedEvidence:
    def __init__(self,ordinary):
        self.ordinary=ordinary
        self.audit=[]
    def get_similarity_bundle(self,case):
        b=self.ordinary.get_similarity_bundle(case)
        for n in b['neighbours']:n['profile']=permitted_profile(n['profile'])
        b['bundle_ref']='similarity_'+digest({k:v for k,v in b.items() if k!='bundle_ref'})[:24]
        return b
    def get_text_bundle(self,case):
        b=self.ordinary.get_text_bundle(case)
        for r in b['records']:r['profile']=permitted_profile(r['profile'])
        released,audit=release_text_bundle(b)
        if text_release_errors(released):raise RuntimeFailure('Local de-identification release gate failed')
        self.audit+=audit
        return released


def protect_data_policy(config):
    issues=requirements(config)
    if issues:raise RuntimeFailure('; '.join(issues))


def prepare_single(config,prepared,output):
    output=Path(output).resolve();prepared=Path(prepared).resolve()
    if output.exists():raise RuntimeFailure('Output version exists; never overwrite a previous run')
    protect_data_policy(config)
    original=load_config()
    # Native protocol changes runtime/release only, never split or case membership.
    for key in ('data','split','similarity'):
        if config[key]!=original[key]:raise RuntimeFailure('Prepared data/selection policy must remain unchanged')
    for key,val in original['text_branch'].items():
        if key!='hosted_text_release_authorized' and config['text_branch'].get(key)!=val:
            raise RuntimeFailure('Original text retrieval policy changed')
    manifest=verify_prepared(prepared,original)
    requests=read_jsonl(prepared/'validation_requests.jsonl')
    selected=random.Random(config['evaluation']['seed']).sample(requests,1)[0]
    selected=permitted_case(selected)
    training=read_jsonl(prepared/'private/train.jsonl')
    evidence=ReleasedEvidence(Evidence(training,manifest['training_scales'],config))
    # Freeze and inspect the complete permitted outgoing bundles locally, without gold.
    similarity=evidence.get_similarity_bundle(selected)
    text=evidence.get_text_bundle(selected)
    output.mkdir(parents=True);private=private_dir(output/'private')
    write_csv(output/'scheduled.csv',[{'case_ref':selected['case_ref']}],['case_ref'])
    write_json(output/'selection.json',{'split':'validation','seed':config['evaluation']['seed'],'population':len(requests),'scheduled':1,'sample_without_replacement':True,'uses_target_labels':False,'case_ref':selected['case_ref'],'request_sha256':digest(selected),'source_manifest_sha256':digest(manifest),'test_cases_scheduled':0})
    write_json(private/'permitted_request.json',selected)
    write_json(private/'similarity_bundle.json',similarity)
    write_json(private/'text_bundle.json',text)
    write_json(output/'deidentification_audit.json',{'policy':'controlled-fit-vocabulary-v1','checks_passed':not text_release_errors(text),'reviews_selected':len(text['records']),'fields':evidence.audit,'limitation':'Minimization removes direct identifiers and unapproved vocabulary; no formal anonymity guarantee, and fit meaning/context can be lost'})
    write_json(output/'freeze.json',{'stage':'validation_one','config':config,'config_sha256':digest(config),'prepared_sha256':digest(manifest),'selection_sha256':digest(selected),'prompt_hashes':{r:file_hash(resolve(p)) for r,p in config['role_prompts'].items()},'source_code_sha256':{p.name:file_hash(p) for p in (ROOT/'fit_b').glob('*.py')},'authorization_sha256':config['native_codex']['authorization_sha256'],'created_at':now(),'test_authorized':False})
    return selected,evidence


def claim_authorization(config,case_ref,run_dir):
    file=resolve(config['native_codex']['consumption_ledger'])
    file.parent.mkdir(parents=True,exist_ok=True)
    claim={'authorization_sha256':config['native_codex']['authorization_sha256'],'case_ref':case_ref,'run_dir':str(Path(run_dir).resolve()),'claimed_at':now(),'maximum_cases':1,'state':'CLAIMED_BEFORE_FIRST_REAL_ROLE_CALL','no_case_replacement_or_automatic_rerun':True}
    try:
        with file.open('x') as handle:handle.write(canonical(claim)+'\n')
    except FileExistsError:
        raise RuntimeFailure('The one-case authorization is already consumed/claimed; inspect the original run, do not rerun or replace the case') from None
    return file


def run_single(config,prepared,output,synthetic_protection_evidence):
    output=Path(output).resolve()
    proof=read_json(synthetic_protection_evidence)
    if not proof.get('passed') or not proof.get('synthetic_only') or not proof.get('actual_codex_harness_used') or not proof.get('review_identifiers_removed'):
        raise RuntimeFailure('Successful native protection fixture required before real inference')
    # A real model synthetic run must also have validated all three roles.
    model_proof=read_json(resolve(config['native_codex']['synthetic_model_proof']))
    if not model_proof.get('all_three_role_outputs_valid') or not model_proof.get('synthetic_only'):
        raise RuntimeFailure('Three-role synthetic model validation required')
    if model_proof.get('config_sha256') != digest(config):
        raise RuntimeFailure('Configuration changed since synthetic model validation')
    current_hashes={p.name:file_hash(p) for p in (ROOT/'fit_b').glob('*.py')}
    if model_proof.get('source_code_sha256') != current_hashes:
        raise RuntimeFailure('Source code changed since synthetic model validation')
    actual_cli=inspect_local()['cli_version']
    if proof.get('cli_version')!=actual_cli or model_proof.get('cli_version')!=actual_cli:
        raise RuntimeFailure('Installed CLI version differs from validated native protections')
    selected,evidence=prepare_single(config,prepared,output)
    ledger=claim_authorization(config,selected['case_ref'],output)
    backend=CodexBackend(config,output)
    runner=Runner(config,evidence,backend,output)
    result=runner.run_case(selected)
    write_jsonl(output/'predictions.jsonl',[result])
    write_csv(output/'predictions.csv',[{k:result[k] for k in ('case_ref','status','predicted_fit')}])
    role_paths={r:list((output/'private').glob(selected['case_ref']+'_'+r+'_output.json')) for r in ('A1','A2','A3')}
    completion={'stage':'validation_one','actual_real_cases':1,'all_three_role_outputs_valid':all(role_paths.values()),'case_ref':selected['case_ref'],'A3_status':result['status'],'predicted_fit':result['predicted_fit'],'started_role_turns':backend.calls,'observed_total_tokens':backend.tokens,'observed_usage_updates':backend.observed_requests,'model_id':backend.selected_model,'cli_version':backend.cli_version,'completed_at':now(),'target_gold_parsed':False,'test_cases_scheduled':0,'student_authorization_only':True,'professor_exception_established':False}
    write_json(output/'completion.json',completion)
    write_json(ledger,read_json(ledger)|{'state':'COMPLETED_SINGLE_CASE_ATTEMPT','completion_sha256':digest(completion)})
    return completion
