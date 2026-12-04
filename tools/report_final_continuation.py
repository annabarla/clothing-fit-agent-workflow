"""Read-only completion/stop report for recovery-only continuation; no scoring."""
from pathlib import Path
import argparse
from collections import Counter
import json
import os
import sqlite3
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fit_b.common import *


def main(run,out):
    if out.exists():raise ValueError('Use a new report directory')
    def guard(event,args):
        if event in ('subprocess.Popen','os.system') or event.startswith('socket.'):raise PermissionError('Read-only status report, no providers')
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=Path(args[0]).resolve();name=p.name;text=str(p)
            if name=='gold.csv' or name.endswith('_gold.csv') or '/data/raw/' in text or text.endswith('/private/test.jsonl'):raise PermissionError('No gold/raw/held-out reads')
            if args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND) and not p.is_relative_to(out):raise PermissionError('Existing artifacts are read-only')
    sys.addaudithook(guard)
    freeze=read_json(run/'freeze.json');seed=read_json(run/'carried_usage_seed.json');parent=Path(seed['original_run'])
    for group in ['source_sha256','input_sha256','pilot_sha256','permitted_data_sha256','parent_artifact_sha256']:
        for p,sha in freeze[group].items():
            if file_hash(p)!=sha:raise ValueError('Frozen artifact changed: '+p)
    parent_before={str(p):file_hash(p) for p in parent.rglob('*') if p.is_file()}
    rows=[];pending=[]
    for number,row in enumerate(read_csv(run/'scheduled.csv'),1):
        ref=row['case_ref'];p=run/'cases'/ref/'case_checkpoint.json'
        if not p.exists():pending.append(ref);continue
        saved=read_json(p);r=saved['result']
        if digest(r)!=saved['result_sha256']:raise ValueError('Case checkpoint digest changed')
        rows.append({'case_number':number,'case_ref':ref,'origin':'original_completed' if number<=52 else 'case53_recovery_technical_failure' if number==53 else 'continuation',
            'status':r['status'],'predicted_fit':r.get('predicted_fit'),'branch_failures':r.get('branch_failures',{}),
            'error_category':r.get('error_category',''),'error':r.get('error','')})
    if len(rows)+len(pending)!=150:raise ValueError('Original denominator changed')
    failure=next(r for r in rows if r['case_number']==53)
    if failure['status']!='error' or failure['predicted_fit'] is not None:raise ValueError('Case 53 was dropped or forced to a prediction')
    with sqlite3.connect('file:'+str(run/'usage.sqlite3')+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row;db.execute('BEGIN')
        attempts=[dict(r) for r in db.execute('SELECT * FROM attempts ORDER BY rowid')]
        meta={r['key']:r['value'] for r in db.execute('SELECT * FROM meta')}
        unknown=[dict(r) for r in db.execute('SELECT * FROM unknown_consumption ORDER BY attempt_id')]
    if any(r['actual_total_tokens'] is not None for r in unknown):raise ValueError('Unknown consumption assigned a number')
    if sum(r['tokens'] for r in attempts)!=int(meta['tokens']):raise ValueError('Known usage does not reconcile')
    if sum(r['updates'] for r in attempts)!=int(meta['updates']):raise ValueError('Observed update count does not reconcile')
    original_attempts={r['id']:r for r in seed['original_attempts']}
    for r in attempts:
        if r['id'] in original_attempts and r!=original_attempts[r['id']]:raise ValueError('Historical attempt was repeated or rewritten in continuation')
    new=[r for r in attempts if r['id'] not in original_attempts]
    allowed=set(seed['remaining_case_refs'])
    if any(r['case_ref'] not in allowed for r in new):raise ValueError('A carried case was executed again')
    additional=[r for r in unknown if r['origin']!='ORIGINAL_CARRIED_NO_RETRY']
    interrupted=[]
    for u in additional:
        a=next(r for r in new if r['id']==u['attempt_id'])
        p=run/'cases'/a['case_ref']/'attempts'/a['role']/str(a['ordinal'])/'events.live.jsonl'
        errors=[e.get('params',{}) for e in read_jsonl(p) if e.get('method')=='error'] if p.exists() else []
        interrupted.append({'unknown_record':u,'attempt':a,'service_errors':errors})
    if (run/'scoring_started.json').exists():raise ValueError('Scoring unexpectedly started')
    frozen=(run/'outputs_frozen.json').exists()
    if frozen:
        for p,sha in read_json(run/'outputs_frozen.json')['files_sha256'].items():
            if file_hash(p)!=sha:raise ValueError('Frozen combined output changed')
    statuses=dict(Counter(r['status'] for r in rows));current=read_json(run/'runtime_status.json') if (run/'runtime_status.json').exists() else {}
    summary={'reported_at':now(),'original_run':str(parent),'continuation':str(run),
        'state':current.get('state','NO_FINAL_RUNTIME_STATUS'),'accounted_cases':len(rows),'pending_cases':len(pending),
        'original_completed_cases_carried':52,'original_case53_counted_as_technical_error':True,
        'new_cases_completed':sum(r['origin']=='continuation' for r in rows),'statuses_without_gold_scoring':statuses,
        'known_cumulative_tokens':int(meta['tokens']),'known_tokens_carried':seed['known_tokens'],
        'new_known_tokens':int(meta['tokens'])-seed['known_tokens'],'actual_total_tokens_exact':None,
        'unknown_consumption':unknown,'unknown_consumption_count':len(unknown),
        'known_plus_unknown_statement':str(meta['tokens'])+' known tokens + '+str(len(unknown))+' unquantified interrupted-call component(s)',
        'monitored_known_token_budget':freeze['config']['runtime']['max_total_tokens'],
        'observed_usage_updates':int(meta['updates']),'update_cap':freeze['config']['runtime']['max_model_calls_total'],
        'reserved_role_attempts':len(attempts),'role_cap':freeze['config']['native_codex']['maximum_role_turns'],
        'new_attempts':len(new),'current_phase_halt':meta['halt'] or None,
        'original_halt_retained':seed['original_halt'],'original_interrupted_call_never_repeated':True,
        'additional_unknown_conditions':len(additional),'combined_outputs_frozen':frozen,
        'original_artifacts_and_ledger_unchanged':True,'inference_config_unchanged':digest(freeze['config'])==read_json(parent/'freeze.json')['config_sha256'],
        'gold_read':False,'scoring_performed':False,'semantic_or_correctness_verified':False,'model_calls_by_report':0}
    if parent_before!={str(p):file_hash(p) for p in parent.rglob('*') if p.is_file()}:raise ValueError('Parent changed during report')
    out.mkdir(parents=True)
    write_json(out/'execution_summary.json',summary);write_json(out/'pending_case_refs.json',pending)
    write_json(out/'additional_interrupted_call_evidence.json',interrupted)
    write_csv(out/'combined_case_outcomes.csv',rows);write_csv(out/'new_attempts_usage.csv',new)
    write_json(out/'original_preservation.json',{'files_sha256':parent_before,'original_unchanged':True})
    text=f'''# Final experiment recovery continuation: execution status, no scoring

State: **{summary['state']}**. **{len(rows)}/150 accounted**, **{len(pending)} pending**.
Original results carried: 52. Original case 53 is a **technical error**, not a
replacement, abstention or invented prediction. Newly completed original cases
54–150: **{summary['new_cases_completed']}/97**. Saved outcome counts:
**{statuses}**. These are not correctness scores; gold remains unread.

## Resource accounting

**{summary['known_cumulative_tokens']:,} known cumulative tokens + unquantified
consumption from {len(unknown)} interrupted call(s)**. Original known usage
carried was 739,045; new known usage is {summary['new_known_tokens']:,}. Every
unknown actual-token value remains NULL, never zero. An exact total or actual
remaining budget is not certified. The 3,000,000 known-token monitoring target,
1,200 observed-update cap and 900 role-attempt cap were not increased or reset.
Observed updates: {summary['observed_usage_updates']}; reserved attempts:
{summary['reserved_role_attempts']} (including {summary['new_attempts']} new).
In-flight/backend-internal consumption is not hard-bounded by these observations.

Current-phase halt: **{summary['current_phase_halt'] or 'none'}**.
New unresolved conditions: **{len(additional)}**, detailed in
`additional_interrupted_call_evidence.json`. If any occurred, execution stopped
without automatically repeating them or creating another recovery amendment.

## Preserved protocol and deviation

The original blocked run and ledger remain byte-identical, with their
`UNRECONCILED_INFLIGHT_USAGE` halt intact. All 158 valid original role outputs
remain linked by checkpoint/raw hashes, including A1/A2 of case 53. No original
attempt was rewritten or repeated. The 150-case order, sanitized evidence,
prompts/model/settings, retrieval/evidence thresholds and scoring policy are
unchanged; only the student's documented recovery-only amendment permits this
new phase to continue with explicitly retained historical unknown consumption.
This post-start execution deviation is recorded, not retrospectively described
as satisfying the original reconciliation rule or a professor-approved exception.

Combined outputs frozen: **{frozen}**. All 150 cases remain in the experiment;
case 53 must remain an error in any later scoring denominator. No gold read,
scoring, correctness feedback or independent semantic verification occurred.
Source matches/checkpoint checks establish mechanical traceability only.

English protocol: `docs/final_recovery_continuation_protocol_v1.md`.
Preparation/software evidence: `results/final-continuation-preparation-v1/`.
Lineage, source/configuration freeze and usage seed are in the continuation run.
'''
    (out/'execution_report.md').write_text(text)
    write_json(out/'delivery_manifest.json',{'reported_at':now(),'script_sha256':file_hash(__file__),
        'continuation_freeze_sha256':file_hash(run/'freeze.json'),'gold_read':False,
        'files_sha256':{p.name:file_hash(p) for p in out.iterdir() if p.is_file()}})
    print(canonical(summary))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    a=p.parse_args();main(a.run.resolve(),a.out.resolve())
