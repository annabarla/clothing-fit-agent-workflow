"""Post-run mechanical audit of frozen native logs. No model calls or semantic judge."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fit_b.common import *


def audit(run_dir,output):
    run_dir=Path(run_dir).resolve();output=Path(output).resolve()
    receipt=read_json(run_dir/'outputs_frozen.json');freeze=read_json(run_dir/'freeze.json')
    for p,sha in receipt['files_sha256'].items():
        if file_hash(p)!=sha:raise ValueError('Frozen run changed')
    if output.exists():raise ValueError('Execution audit output exists')
    output.mkdir(parents=True)
    for p,sha in freeze['source_sha256'].items():
        if file_hash(p)!=sha:raise ValueError('Executed source/prompt changed')
    config=freeze['config'];prompts={r:resolve(p).read_text() for r,p in config['role_prompts'].items()}
    violations=[];attempts=[];contexts=[];requests=[];case_rows=read_csv(run_dir/'scheduled.csv')
    for number,case in enumerate(case_rows,1):
        ref=case['case_ref'];private=run_dir/'cases'/ref/'private'
        for mp in sorted(private.glob('*_metadata.json')):
            m=read_json(mp);role=m['role'];stem=mp.name[:-len('_metadata.json')]
            ip=read_json(private/(stem+'_input.json'))
            if ip['role_prompt']!=prompts[role]:raise ValueError('Actual role prompt differs from frozen prompt')
            packet=ip['packet'];target=packet['target']
            if set(target)!={'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}:raise ValueError('Forbidden target fields in actual packet')
            if role in ('A1','A2') and any(k in packet for k in ('A1','A2','actual_fit','gold')):raise ValueError('Cross-role/gold input contamination')
            if role=='A3' and m.get('tool_releases',0)!=0:raise ValueError('A3 retrieval violation')
            if role=='A2' and ip.get('bundle'):
                for source in ip['bundle']['records']:
                    if any(k in source for k in ('label','fit','rating','user_ref','user_id','item_id')):raise ValueError('Forbidden historical A2 fields')
            if m.get('context_id'):contexts.append(m['context_id'])
            attempts.append({'case_number':number,'case_ref':ref,'role':role,'repair':m.get('repair'),'failure':m.get('failure'),'tool_releases':m.get('tool_releases'),'model':m.get('model_id'),'source_prompt_matches_freeze':True,'target_projection_checked':True})
            seen=set()
            ep=private/(stem+'_events.jsonl')
            if ep.exists():
                for e in read_jsonl(ep):
                    if e.get('method')!='thread/tokenUsage/updated':continue
                    usage=e['params']['tokenUsage'];total=usage['total']['totalTokens']
                    if total in seen:continue
                    seen.add(total);last=usage['last']
                    row={'case_number':number,'case_ref':ref,'role':role,'context_ref':m.get('context_id'),'observed_input_tokens':last['inputTokens'],'input_target':config['runtime']['max_input_tokens_per_call'],'observed_output_tokens':last['outputTokens'],'output_target':config['runtime']['max_output_tokens_per_call'],'input_target_exceeded':last['inputTokens']>config['runtime']['max_input_tokens_per_call'],'output_target_exceeded':last['outputTokens']>config['runtime']['max_output_tokens_per_call']}
                    requests.append(row)
                    if row['input_target_exceeded'] or row['output_target_exceeded']:violations.append(row)
    if len(contexts)!=len(set(contexts)):raise ValueError('A native role context was reused')
    for p,sha in freeze['previous_case_sha256'].items():
        if file_hash(p)!=sha:raise ValueError('Previous case changed')
    write_csv(output/'role_attempt_audit.csv',attempts)
    fields=['case_number','case_ref','role','context_ref','observed_input_tokens','input_target','observed_output_tokens','output_target','input_target_exceeded','output_target_exceeded']
    write_csv(output/'observed_request_usage.csv',requests,fields)
    write_csv(output/'token_target_violations.csv',violations,fields)
    summary={'mechanical_audit_passed':True,'checked_native_attempts':len(attempts),'distinct_contexts':len(contexts),'observed_request_usage_records':len(requests),'observed_token_target_violations':len(violations),'input_target_violations':sum(v['input_target_exceeded'] for v in violations),'output_target_violations':sum(v['output_target_exceeded'] for v in violations),'prompt_source_and_target_field_checks_passed':True,'previous_case_unchanged':True,'semantic_correctness_assessed':False,'model_calls':0,'generating_script':'tools/audit_diagnostic_execution.py','script_sha256':file_hash(__file__),'limitation':'Mechanical packet/usage checks do not certify semantic interpretation or hard pre-request backend quotas'}
    write_json(output/'execution_audit.json',summary)
    print(canonical(summary))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--out',required=True);a=p.parse_args();audit(a.run,a.out)
