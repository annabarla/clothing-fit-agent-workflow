"""Deterministic validation-only evidence coverage; no gold, models or protocol edits.

Run: python3 tools/audit_validation_coverage.py --out results/validation-coverage-v1
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import hmac
import json
import math
from pathlib import Path
import sqlite3
import sys
from datetime import date

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fit_b.common import canonical,digest,file_hash,load_config,read_json,write_json,write_csv,now
from fit_b.evidence import Evidence

ALLOWED_PREPARED = ('validation_requests.jsonl','train_requests.jsonl','private/train.jsonl','private/identity_map.json','private/reference_key.hex')
FORBIDDEN_INPUT_PARTS = ('/data/raw/','/private/validation.jsonl','/private/test.jsonl')


def forbidden_read(path):
    path=str(Path(path).resolve())
    return path.endswith('_gold.csv') or any(part in path for part in FORBIDDEN_INPUT_PARTS) or path.endswith('/test_requests.jsonl')


class AccessGuard:
    def __init__(self):self.read_paths=set();self.blocked=[]
    def hook(self,event,args):
        if event=='open' and isinstance(args[0],(str,bytes)):
            path=Path(args[0]).resolve();mode=args[1]
            reading=mode is None or 'r' in mode or '+' in mode
            if reading:
                if forbidden_read(path):
                    self.blocked.append(str(path));raise PermissionError('Coverage audit cannot open raw data, held-out records or gold')
                self.read_paths.add(str(path))
        elif event in ('subprocess.Popen','socket.connect','socket.bind'):
            self.blocked.append(event);raise PermissionError('Coverage audit cannot start processes or use network/model connections')


def load_jsonl(path):
    with Path(path).open() as handle:
        return [json.loads(line) for line in handle if line.strip()]


def ref(kind,value,key):
    return kind+'_'+hmac.new(key,canonical(value).encode(),'sha256').hexdigest()[:24]


def positive_observed(value):
    return isinstance(value,(float,int)) and not isinstance(value,bool) and math.isfinite(value) and value>0


def measurement_issues(profile):
    errors=[]
    flags=profile.get('feature_flags',{})
    for f in ('height_cm','weight_kg'):
        value=profile.get(f);flag=flags.get(f)
        if value is not None and not positive_observed(value):errors.append(f+': invalid numeric value retained')
        if (value is None)!=(flag in ('missing','parse_error','invalid_nonpositive_or_nonfinite')):
            errors.append(f+': numeric/parse flag inconsistency')
    return errors


def audit_case(engine,case):
    """Primary counts use the existing Evidence implementation, unchanged."""
    eligible=engine.eligible(case)
    similarity=engine.get_similarity_bundle(case)
    nonempty=[r for r in eligible if r['has_nonempty_text']]
    body=[r for r in eligible if r['has_nonempty_body']]
    selected=min(len(nonempty),engine.config['text_branch']['max_reviews'])
    minimum=engine.config['text_branch']['minimum_reviews_with_explicit_applicable_signals']
    return {'case_ref':case['case_ref'],'eligible_history_count':len(eligible),
            'a1_comparable_count':similarity['comparable_count'],'a1_selected_neighbours':similarity['neighbour_count'],
            'a1_retrieval_requirement_met':similarity['usable'],
            'a2_eligible_nonempty_count':len(nonempty),'a2_selected_nonempty_count':selected,
            'a2_body_only_nonempty_count':len(body),'a2_retrieval_requirement_met':selected>=minimum,
            'both_retrieval_requirements_met':similarity['usable'] and selected>=minimum,
            'no_retrievable_evidence_either_branch':similarity['neighbour_count']==0 and selected==0,
            'no_eligible_history':len(eligible)==0,
            'neither_retrieval_requirement_met':not similarity['usable'] and selected<minimum,
            'target_height_observed':positive_observed(case['target']['height_cm']),
            'target_weight_observed':positive_observed(case['target']['weight_kg'])}


def aggregate(rows):
    n=len(rows)
    if not n:raise ValueError('Empty validation partition')
    counts={'validation_cases':n,
            'no_retrievable_evidence_either_branch':sum(r['no_retrievable_evidence_either_branch'] for r in rows),
            'a1_neighbour_requirement_met':sum(r['a1_retrieval_requirement_met'] for r in rows),
            'a2_nonempty_text_retrieval_requirement_met':sum(r['a2_retrieval_requirement_met'] for r in rows),
            'both_retrieval_requirements_met':sum(r['both_retrieval_requirements_met'] for r in rows),
            'no_eligible_same_item_same_size_history':sum(r['no_eligible_history'] for r in rows),
            'neither_retrieval_requirement_met':sum(r['neither_retrieval_requirement_met'] for r in rows)}
    strata={'both':sum(r['a1_retrieval_requirement_met'] and r['a2_retrieval_requirement_met'] for r in rows),
            'A1_only':sum(r['a1_retrieval_requirement_met'] and not r['a2_retrieval_requirement_met'] for r in rows),
            'A2_retrieval_only':sum(not r['a1_retrieval_requirement_met'] and r['a2_retrieval_requirement_met'] for r in rows),
            'neither':sum(not r['a1_retrieval_requirement_met'] and not r['a2_retrieval_requirement_met'] for r in rows)}
    assert sum(strata.values())==n
    return counts,strata


def sql_recompute(training,cases,config,scales):
    """Separate eligibility/count calculation; no fit-label columns or scorer imports."""
    db=sqlite3.connect(':memory:')
    db.executescript('CREATE TABLE h (case_ref TEXT,user_ref TEXT,item_ref TEXT,size_code TEXT,dt TEXT,height REAL,weight REAL,body TEXT,has_text INTEGER); CREATE TABLE c (case_ref TEXT,user_ref TEXT,item_ref TEXT,size_code TEXT,dt TEXT,height REAL,weight REAL,body TEXT); CREATE INDEX hi ON h(item_ref,size_code,dt); CREATE INDEX hu ON h(user_ref);')
    db.executemany('INSERT INTO h VALUES (?,?,?,?,?,?,?,?,?)',[(r['case_ref'],r['user_ref'],r['item_ref'],canonical(r['selected_size_code']),r['date'],r['height_cm'],r['weight_kg'],r['body_type'],int(r['has_nonempty_text'])) for r in training])
    db.executemany('INSERT INTO c VALUES (?,?,?,?,?,?,?,?)',[(r['case_ref'],r['user_ref'],r['target']['item_ref'],canonical(r['target']['selected_size_code']),r['target']['evidence_cutoff'],r['target']['height_cm'],r['target']['weight_kg'],r['target']['body_type']) for r in cases])
    features=config['similarity']['features']
    numeric_available=any(f in features and scales.get(f) is not None and scales[f]>0 for f in ('height_cm','weight_kg'))
    has_optional_body='body_type' in features
    sql=f'''SELECT c.case_ref, COUNT(h.case_ref) AS eligible,
    SUM(CASE WHEN h.case_ref IS NOT NULL AND c.height IS NOT NULL AND c.weight IS NOT NULL
      AND h.height IS NOT NULL AND h.weight IS NOT NULL
      AND ({int(numeric_available)}=1 OR ({int(has_optional_body)}=1 AND c.body IS NOT NULL AND c.body<>'' AND h.body IS NOT NULL AND h.body<>''))
      THEN 1 ELSE 0 END) AS comparable,
    SUM(CASE WHEN h.case_ref IS NOT NULL AND h.has_text=1 THEN 1 ELSE 0 END) AS nonempty_text
    FROM c LEFT JOIN h ON h.item_ref=c.item_ref AND h.size_code=c.size_code AND h.dt<c.dt
      AND h.user_ref<>c.user_ref AND h.case_ref<>c.case_ref
      AND NOT EXISTS (SELECT 1 FROM h u WHERE u.user_ref=c.user_ref)
    GROUP BY c.case_ref ORDER BY c.case_ref'''
    result={row[0]:{'eligible_history_count':row[1],'a1_comparable_count':row[2],'a2_eligible_nonempty_count':row[3]} for row in db.execute(sql)}
    db.close();return result,sql


def propose(strata):
    # Quotas proposed only; no case references selected or manifest scheduled.
    quota={'both':min(4,strata['both']),'A1_only':min(1,strata['A1_only']),'A2_retrieval_only':min(1,strata['A2_retrieval_only'])}
    remaining=6-sum(quota.values())
    for group in ('A2_retrieval_only','both','A1_only'):
        extra=min(remaining,strata[group]-quota[group]);quota[group]+=extra;remaining-=extra
    return {'status':'PROPOSED_NOT_SELECTED_NOT_EXECUTED','maximum_additional_cases':sum(quota.values()),'proposed_quotas':quota,'available_stratum_counts':strata,'selection_if_later_authorized':'Fixed seed 20261125, sort opaque refs then sample uniformly within the proposed strata; exclude the previously executed case; never replace a failure','estimand':'Diagnostic execution/retrieval/span behavior in purposively chosen evidence strata, NOT a random validation-population performance estimate','A2_caveat':'Text availability does not establish explicit applicable fit signals; A2 has not interpreted these cases','new_authorization_required':True,'previous_case_unchanged':True,'final_test_authorized':False,'model_calls_executed':0,'case_refs_selected':[]}


def run(prepared,output,previous_run):
    prepared=Path(prepared).resolve();output=Path(output).resolve();previous_run=Path(previous_run).resolve()
    if output.exists():raise ValueError('Audit output version exists; choose a new --out')
    config=load_config();manifest=read_json(prepared/'manifest.json')
    if manifest['config_sha256']!=digest(config):raise ValueError('Prepared configuration digest mismatch')
    output.mkdir(parents=True)
    # Do not use verify_prepared(): it would open all gold files for hashing.
    checked={}
    for relative in ALLOWED_PREPARED:
        path=prepared/relative;sha=file_hash(path)
        if sha!=manifest['files'][relative]:raise ValueError('Allowed input digest mismatch: '+relative)
        checked[str(path)]=sha
    previous_files=[previous_run/name for name in ('completion.json','selection.json','scheduled.csv','actual_role_outputs.json','predictions.jsonl','freeze.json')]
    ledger=ROOT/'results/codex-onecase/authorization_consumption.json'
    if ledger.is_file():previous_files.append(ledger)
    previous_hashes={str(p):file_hash(p) for p in previous_files}
    previous=read_json(previous_run/'completion.json');previous_ref=previous['case_ref']
    raw_train=load_jsonl(prepared/'private/train.jsonl')
    training=[]
    for raw in raw_train:
        fields=('case_ref','review_ref','user_ref','item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','date','label')
        record={k:raw[k] for k in fields}
        record['has_nonempty_body']=bool(raw['review_text'].strip())
        record['has_nonempty_heading']=bool(raw['review_summary'].strip())
        record['has_nonempty_text']=record['has_nonempty_body'] or record['has_nonempty_heading']
        training.append(record)
    del raw_train,raw
    validation=load_jsonl(prepared/'validation_requests.jsonl')
    train_requests=load_jsonl(prepared/'train_requests.jsonl')
    train_by_ref={r['case_ref']:r for r in training}
    target_refs={r['case_ref'] for r in validation};wanted=set(train_by_ref)|target_refs
    if len(train_by_ref)!=len(training) or len(target_refs)!=len(validation) or set(train_by_ref)&target_refs:
        raise ValueError('Duplicate/overlapping train/validation case references')
    key=bytes.fromhex((prepared/'private/reference_key.hex').read_text().strip())
    # Identity map contains no outcome/text; only train/validation entries are used.
    identities={r['case_ref']:r for r in read_json(prepared/'private/identity_map.json') if r['case_ref'] in wanted}
    if set(identities)!=wanted:raise ValueError('Missing train/validation identity-map coverage')
    ref_errors=Counter();raw_item_types={'train':Counter(),'validation':Counter()}
    train_raw_item_text=defaultdict(set)
    for record in training:
        identity=identities[record['case_ref']]
        ref_errors['training_item_reference_mismatches']+=record['item_ref']!=ref('item',identity['item_id'],key)
        ref_errors['training_user_reference_mismatches']+=record['user_ref']!=ref('user',identity['user_id'],key)
        raw_item_types['train'][type(identity['item_id']).__name__]+=1
        train_raw_item_text[str(identity['item_id'])].add(canonical(identity['item_id']))
    for case in validation:
        identity=identities[case['case_ref']]
        ref_errors['validation_item_reference_mismatches']+=case['target']['item_ref']!=ref('item',identity['item_id'],key)
        case['user_ref']=ref('user',identity['user_id'],key)
        raw_item_types['validation'][type(identity['item_id']).__name__]+=1
    del key
    train_projection_errors=0
    for req in train_requests:
        row=train_by_ref[req['case_ref']];t=req['target']
        expected={k:row[k] for k in ('item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags')}|{'evidence_cutoff':row['date']}
        train_projection_errors+=t!=expected
    train_users={r['user_ref'] for r in training}
    validation_users={r['user_ref'] for r in validation}
    metric_issues={name:Counter() for name in ('training','validation')}
    flags={name:Counter() for name in ('training','validation')}
    for name,profiles in [('training',training),('validation',[r['target'] for r in validation])]:
        for profile in profiles:
            metric_issues[name].update(measurement_issues(profile))
            for feature,flag in profile['feature_flags'].items():flags[name][feature+'_'+flag]+=1
    if any(metric_issues.values()):
        write_json(output/'measurement_blocker.json',metric_issues)
        raise ValueError('Prepared measurement inconsistencies found; no silent cleaning or protocol change')
    for r in training:date.fromisoformat(r['date'])
    for c in validation:date.fromisoformat(c['target']['evidence_cutoff'])
    by_item=defaultdict(list);by_item_size=defaultdict(list);by_item_size_string=defaultdict(list)
    for r in training:
        by_item[r['item_ref']].append(r)
        by_item_size[(r['item_ref'],canonical(r['selected_size_code']))].append(r)
        by_item_size_string[(r['item_ref'],str(r['selected_size_code']))].append(r)
    engine=Evidence(training,manifest['training_scales'],config)
    rows=[];empty_causes=Counter();diag=Counter();sizes={'train':Counter(),'validation':Counter()}
    for r in training:sizes['train'][type(r['selected_size_code']).__name__]+=1
    for case in validation:
        t=case['target'];same_item=by_item[t['item_ref']]
        exact=by_item_size[(t['item_ref'],canonical(t['selected_size_code']))]
        before=[r for r in exact if r['date']<t['evidence_cutoff']]
        same_day=sum(r['date']==t['evidence_cutoff'] for r in exact)
        later=sum(r['date']>t['evidence_cutoff'] for r in exact)
        item_id=identities[case['case_ref']]['item_id']
        textual_alias=(not same_item) and bool(train_raw_item_text[str(item_id)]-{canonical(item_id)})
        size_alias=[r for r in by_item_size_string[(t['item_ref'],str(t['selected_size_code']))] if canonical(r['selected_size_code'])!=canonical(t['selected_size_code']) and r['date']<t['evidence_cutoff']]
        row=audit_case(engine,case)
        row.update({'same_item_training_count':len(same_item),'same_item_exact_size_before_date_filter':len(exact),'same_day_history_excluded':same_day,'later_history_excluded':later,'potential_item_id_type_alias':bool(textual_alias),'potential_size_code_type_alias':bool(size_alias),'size_code_type':type(t['selected_size_code']).__name__})
        no_user={k:v for k,v in case.items() if k!='user_ref'}
        diag['cases_with_different_eligibility_if_user_ref_omitted']+=len(engine.eligible(no_user))!=row['eligible_history_count']
        diag['cases_with_no_item_reference_in_training']+=not same_item
        diag['cases_with_item_but_no_exact_typed_size_in_training']+=bool(same_item) and not exact
        diag['cases_emptied_by_strict_date_filter']+=bool(exact) and not before
        diag['same_day_candidate_pairs_excluded']+=same_day
        diag['later_candidate_pairs_excluded']+=later
        diag['cases_with_potential_raw_item_id_type_alias']+=bool(textual_alias)
        diag['cases_with_potential_size_code_type_alias']+=bool(size_alias)
        diag['cases_with_missing_target_height_or_weight']+=not row['target_height_observed'] or not row['target_weight_observed']
        diag['cases_with_history_but_A1_zero_comparables']+=row['eligible_history_count']>0 and row['a1_comparable_count']==0
        diag['cases_with_history_but_A1_below_minimum']+=row['eligible_history_count']>0 and not row['a1_retrieval_requirement_met']
        diag['cases_with_A2_condition_only_due_to_heading_availability']+=row['a2_retrieval_requirement_met'] and min(row['a2_body_only_nonempty_count'],config['text_branch']['max_reviews'])<config['text_branch']['minimum_reviews_with_explicit_applicable_signals']
        if row['no_retrievable_evidence_either_branch']:
            cause=('item_unseen_in_training' if not same_item else 'item_seen_but_exact_size_unseen' if not exact else 'no_strictly_earlier_history' if not before else 'prohibited_user' if case['user_ref'] in train_users else 'history_but_no_comparables_or_nonempty_text')
            empty_causes[cause]+=1
            row['empty_evidence_primary_cause']=cause
        else:row['empty_evidence_primary_cause']='not_empty'
        sizes['validation'][type(t['selected_size_code']).__name__]+=1
        rows.append(row)
    counts,strata=aggregate(rows)
    independent,sql=sql_recompute(training,validation,config,manifest['training_scales'])
    mismatches=[]
    for row in rows:
        if {k:row[k] for k in ('eligible_history_count','a1_comparable_count','a2_eligible_nonempty_count')}!=independent[row['case_ref']]:mismatches.append(row['case_ref'])
    if mismatches:
        write_json(output/'sql_mismatches.json',mismatches);raise ValueError('Independent SQL recomputation disagrees; counts not released as verified')
    assert sum(empty_causes.values())==counts['no_retrievable_evidence_either_branch']
    previous_row=next(r for r in rows if r['case_ref']==previous_ref)
    for path,sha in previous_hashes.items():
        assert file_hash(path)==sha,'Previously executed case/ledger changed'
    rules={'scope':'Retained validation rentals only; training used only as reference history','denominator':'All validation request records, not unique users or answered cases','validation_gold':'Never opened or parsed','raw_data_and_private_validation_test_records':'Never opened','eligible_history':'Training only; identical opaque item ref; exact typed original size code via canonical JSON; strictly earlier posting date; prohibited training users and target case excluded','A1':config['similarity'],'A1_requirement':'selected neighbours >= minimum_neighbours_for_usable_branch; both height/weight observed; at least one configured comparable feature with available scale or optional observed body type','training_scales':manifest['training_scales'],'A2':config['text_branch'],'A2_availability_requirement':'min(max_reviews, eligible records with nonempty review_text OR review_summary) >= minimum_reviews_with_explicit_applicable_signals','A2_usability':'UNKNOWN; no interpretation or explicit applicable fit-signal check performed','no_evidence_definition':'A1 selected neighbour count is zero AND A2 selected nonempty text-record count is zero; distinct from neither meeting minimum thresholds','secondary_no_history_definition':'Zero eligible same-item/same-size strictly earlier training records','source_checks':'Only allowlisted prepared inputs rehashed. verify_prepared() deliberately not called because it would open gold files.','measurement_check_limitation':'Numeric/flag consistency and existing parser source only; no raw target measurement re-parsing, since raw target records contain gold','counterfactual_diagnostics':'Item-ID spelling/type and size-code string-equality checks are diagnostic only; no records are admitted under these comparisons','protocol_changed':False,'model_calls':0,'previous_case_replaced':False,'test_partition_audited':False}
    diagnostics={'reference_consistency':dict(ref_errors),'training_request_projection_mismatches':train_projection_errors,'raw_item_id_types_used_locally':{k:dict(v) for k,v in raw_item_types.items()},'size_code_types':{k:dict(v) for k,v in sizes.items()},'train_validation_user_overlap':len(train_users&validation_users),'validation_unique_users':len(validation_users),'measurement_flags':{k:dict(v) for k,v in flags.items()},'measurement_inconsistencies':{k:dict(v) for k,v in metric_issues.items()},'training_date_range':[min(r['date'] for r in training),max(r['date'] for r in training)],'validation_date_range':[min(r['target']['evidence_cutoff'] for r in validation),max(r['target']['evidence_cutoff'] for r in validation)],'diagnostic_counts':dict(diag),'empty_evidence_causes':dict(empty_causes),'training_records_with_empty_body_and_heading':sum(not r['has_nonempty_text'] for r in training),'training_records_missing_height_or_weight':sum(r['height_cm'] is None or r['weight_kg'] is None for r in training)}
    summary={'denominator':len(rows),'unit':'retained validation rental record','counts':counts,'strata':strata,'percentages':{k:100*v/len(rows) for k,v in counts.items()},'A2_interpretation_performed':False,'model_calls':0,'rules_file':'rules.json'}
    write_json(output/'counts.json',summary)
    write_csv(output/'counts.csv',[{'metric':k,'count':v,'denominator':len(rows),'percent':100*v/len(rows)} for k,v in counts.items()])
    write_csv(output/'case_coverage.csv',rows)
    write_json(output/'rules.json',rules)
    write_json(output/'diagnostics.json',diagnostics)
    write_json(output/'previous_case_audit.json',{'case_ref':previous_ref,'audit':previous_row,'original_run':str(previous_run),'original_result_and_authorization_unchanged':True,'previous_files_sha256':previous_hashes,'replacement_or_rerun':False})
    write_json(output/'independent_recomputation.json',{'method':'Separate SQLite left-join/conditional counts, no gold or fit-label columns','all_validation_cases_compared':len(rows),'mismatches':len(mismatches),'matches':not mismatches,'limitations':'Separate computational implementation, not independent human validation'})
    (output/'independent_recomputation.sql').write_text(sql+';\n')
    proposal=propose(strata);write_json(output/'diagnostic_pilot_proposal.json',proposal)
    (output/'diagnostic_pilot_proposal.md').write_text(f'''# Additional validation pilot: proposal only

**PROPOSED, NOT SELECTED, NOT EXECUTED.** Up to {proposal['maximum_additional_cases']} additional validation cases, with quotas {proposal['proposed_quotas']}. Available counts: {strata} (`counts.json`). Select using fixed seed 20261125 within these explicitly chosen retrieval strata only after new authorization; exclude the previously executed case and preserve it unchanged. No case references have been chosen and no model call or final-test selection has occurred.

This is a **diagnostic pilot**, not a random validation-population performance estimate. Purposive quotas favor cases with retrievable evidence. Inspect execution, independent A1/A2 contexts, exact copied A1 values, A2 source spans/size context, effect of text minimization and A3 source/abstention behavior. Retain every scheduled failure or abstention; never replace a case. Available A2 text may contain no explicit applicable fit signal, so a text-available case may still yield an unusable A2 branch. Do not invent conflict or enable optional creative tests.

Keep current eligibility, schemas, protected-label isolation, model identity and declared native limit limitations. New pilot authorization/protocol and a distinct frozen run manifest would be required. The old one-case permission is consumed. Any later outcome scores would describe this diagnostic sample only, with complete-denominator failure/abstention accounting; they would not estimate overall validation/test performance. The 150-case final test remains NOT AUTHORIZED and NOT RUN.
''')
    checks=[{'check':'allowed_prepared_input_hashes','observed':'PASS','artifact':'provenance.json','limitation':'Raw/gold files deliberately not reopened'}, {'check':'independent_SQL_counts','observed':'PASS; all '+str(len(rows))+' cases agree','artifact':'independent_recomputation.json','limitation':'Both implementations are AI-written ordinary code'}, {'check':'item_and_user_reference_consistency','observed':dict(ref_errors),'artifact':'diagnostics.json','limitation':'Local identity metadata only; no raw reviews/gold read'}, {'check':'size_code_and_date_diagnostics','observed':{'size_type_alias_cases':diag['cases_with_potential_size_code_type_alias'],'date_emptied_cases':diag['cases_emptied_by_strict_date_filter']},'artifact':'diagnostics.json','limitation':'Counterfactual checks do not change eligibility'}, {'check':'measurement_numeric_flag_consistency','observed':metric_issues,'artifact':'diagnostics.json','limitation':'No independent raw target string re-parsing'}, {'check':'prior_case_unchanged','observed':'PASS','artifact':'previous_case_audit.json','limitation':'No rerun/replacement permitted'}]
    write_csv(output/'checks.csv',checks)
    table='\n'.join(f'| {name} | {counts[key]:,} | {100*counts[key]/len(rows):.2f}% |' for name,key in [('Validation cases','validation_cases'),('No retrievable evidence in either branch','no_retrievable_evidence_either_branch'),('A1 neighbour requirement met','a1_neighbour_requirement_met'),('A2 nonempty-text retrieval requirement met','a2_nonempty_text_retrieval_requirement_met'),('Both retrieval requirements met','both_retrieval_requirements_met')])
    actual_issues=[]
    if any(ref_errors.values()):actual_issues.append('Item/user reference mismatches were observed; see diagnostics.json. No references were repaired.')
    if train_projection_errors:actual_issues.append('Training request/history projections differ; see diagnostics.json. No records were changed.')
    if diag['cases_with_potential_raw_item_id_type_alias'] or diag['cases_with_potential_size_code_type_alias']:actual_issues.append('Potential representation aliases were observed; they remain excluded under the exact-code protocol.')
    if not actual_issues:actual_issues.append('No inconsistent item references, size-type aliases, prepared measurement/flag contradictions or train/validation user overlap were observed in the checked inputs. This does not independently validate raw measurement parsing.')
    (output/'report.md').write_text(f'''# Deterministic validation evidence-coverage audit

Scope: all {len(rows):,} retained **validation rental records**; training is the fixed evidence pool only. No validation gold, private validation/test target records, raw source or test requests were opened. No model calls, rule changes, case replacements or new pilot/final-test runs occurred. The audit uses `tools/audit_validation_coverage.py`, the unchanged `fit_b/evidence.py` and prepared version `artifacts/prepared-v1`.

## Requested counts

Denominator for every percentage: **{len(rows):,} validation cases**.

| Measure | Count | Share of all validation cases |
| --- | ---: | ---: |
{table}

Source: `counts.json`, `counts.csv` and `case_coverage.csv`, generated by the audit script. A1 requires at least {config['similarity']['minimum_neighbours_for_usable_branch']} selected comparable neighbours out of top k={config['similarity']['k']}. A2 availability requires at least {config['text_branch']['minimum_reviews_with_explicit_applicable_signals']} eligible nonempty records out of at most {config['text_branch']['max_reviews']}, with nonempty `review_text` **or** `review_summary`, exactly as the current retrieval tool. **A2 has not interpreted these texts. Availability is not a claim of explicit applicable fit signals or a usable A2 branch.**

No evidence means zero A1 selected neighbours and zero A2 nonempty text records. It is distinct from neither branch meeting its minimum threshold. The latter count is {counts['neither_retrieval_requirement_met']:,}; zero eligible item/size history is {counts['no_eligible_same_item_same_size_history']:,} (`counts.json`). Retrieval strata: {strata}.

## Why evidence is empty and diagnostic checks

Empty-evidence causes: {dict(empty_causes)} (`diagnostics.json`). Cases with an unseen training item: {diag['cases_with_no_item_reference_in_training']:,}; cases with a seen item but no exact typed size in training: {diag['cases_with_item_but_no_exact_typed_size_in_training']:,}. These are consequences of the fixed evidence scope; other items/sizes were never borrowed.

Training dates: {diagnostics['training_date_range']}; validation dates: {diagnostics['validation_date_range']}. Strict date filtering alone emptied {diag['cases_emptied_by_strict_date_filter']:,} cases; same-day/future candidate pairs excluded were {diag['same_day_candidate_pairs_excluded']:,}/{diag['later_candidate_pairs_excluded']:,}. Date strings were checked as ISO dates. Posting date remains only an availability proxy.

Item/user HMAC references were recomputed locally from the prepared key/identity metadata for train/validation records; mismatches: {dict(ref_errors)}. Raw IDs and the key were never exported. Size types: {diagnostics['size_code_types']}. Potential item-ID type aliases: {diag['cases_with_potential_raw_item_id_type_alias']:,}; potential size-code type aliases: {diag['cases_with_potential_size_code_type_alias']:,}. String-based alias comparisons were diagnostic only and did not admit extra evidence.

Validation cases missing observed height or weight: {diag['cases_with_missing_target_height_or_weight']:,}. Cases with eligible history but zero A1 comparables: {diag['cases_with_history_but_A1_zero_comparables']:,}. Missing profiles remain in the denominator and are not imputed. Prepared numeric values and missing/invalid/unusual flags were checked for consistency. Training IQR scales: {manifest['training_scales']}. No raw target measurements were re-parsed because those raw records also contain held-out gold. Training/validation user overlap: {len(train_users&validation_users)}.

Actual issues/findings: {' '.join(actual_issues)}

Source: `diagnostics.json`, `rules.json`, `checks.csv`; source parser is `fit_b/data.py`. No protocol correction was silently applied. A separate SQLite implementation matched eligibility, comparable-neighbour and text-availability counts for every validation case (`independent_recomputation.json` and `.sql`); this is a separate computational check, not independent human validation.

## Previously executed case

The original case remains unchanged. Its primary empty-evidence cause is **{previous_row['empty_evidence_primary_cause']}**; same-item training rows: {previous_row['same_item_training_count']}; same-item/exact-size rows before date filtering: {previous_row['same_item_exact_size_before_date_filter']}; eligible history: {previous_row['eligible_history_count']}; A1 selected neighbours: {previous_row['a1_selected_neighbours']}; A2 selected nonempty texts: {previous_row['a2_selected_nonempty_count']}. No model result was recomputed and no replacement was selected (`previous_case_audit.json`).

## Proposed diagnostic pilot — NOT EXECUTED

Up to {proposal['maximum_additional_cases']} additional validation cases with retrieval-stratum quotas {proposal['proposed_quotas']}. This purposely includes available evidence and is **diagnostic, not a random population-performance estimate**. No case IDs are selected. See `diagnostic_pilot_proposal.md` for the predeclared selection and stopping rules. The previous one-case authorization is consumed; a new diagnostic run would need new authorization. No pilot or final test was executed by this audit.

Reproduce in a new output version:

```sh
python3 tools/audit_validation_coverage.py --out results/validation-coverage-v2
```

Inputs, denominators, rules, script/dependency hashes, access restrictions and the earlier-case artifact hashes are saved in `provenance.json` and related files. All case-level exported references are opaque; no review text, raw IDs or outcome labels are exported.
''')
    write_json(output/'provenance.json',{'created_at':now(),'partition':'validation_only','training_reference_rows':len(training),'validation_denominator':len(validation),'generating_script':str(Path(__file__).resolve()),'script_sha256':file_hash(__file__),'dependency_sha256':{'fit_b/evidence.py':file_hash(ROOT/'fit_b/evidence.py'),'fit_b/common.py':file_hash(ROOT/'fit_b/common.py'),'fit_b/data.py':file_hash(ROOT/'fit_b/data.py')},'config_sha256':digest(config),'prepared_manifest_sha256':file_hash(prepared/'manifest.json'),'allowed_inputs_sha256':checked,'forbidden_reads':'No raw source, gold CSV, private validation/test records or test requests; no full-manifest verifier','identity_map_scope':'Only train/validation references used; all other mapping entries ignored','model_calls':0,'protocol_changed':False,'previous_case_replaced':False,'pilot_status':'PROPOSED_NOT_EXECUTED','final_test_status':'NOT_RUN'})
    return summary,diagnostics


def main():
    p=argparse.ArgumentParser();p.add_argument('--prepared',type=Path,default=ROOT/'artifacts/prepared-v1');p.add_argument('--out',type=Path,required=True);p.add_argument('--previous-run',type=Path,default=ROOT/'runs/codex-validation-one-v1');a=p.parse_args()
    guard=AccessGuard();sys.addaudithook(guard.hook)
    summary,diagnostics=run(a.prepared,a.out,a.previous_run)
    write_json(a.out.resolve()/'access_trace.json',{'opened_read_paths':sorted(guard.read_paths),'blocked_attempts':guard.blocked,'forbidden_gold_or_target_reads':0,'network_or_model_calls':0,'guard':'Python audit hook forbids gold/raw/held-out target opens, subprocesses and socket connections'})
    print(canonical(summary))
    print(canonical({'empty_evidence_causes':diagnostics['empty_evidence_causes'],'diagnostic_counts':diagnostics['diagnostic_counts'],'reference_consistency':diagnostics['reference_consistency']}))


if __name__=='__main__':main()
