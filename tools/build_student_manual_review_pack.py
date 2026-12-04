"""Prepare staged student-review materials from saved frozen results only.

No inference, scoring, retrieval, gold-file access, semantic judge or student
judgement completion. Sampling uses the already-scored case comparison CSV.
"""
import argparse
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import re
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fit_b.common import *
from fit_b.deidentify import text_release_errors

RESULTS=ROOT/'results/final-150-combined-scoring-v1'
PARENT=ROOT/'runs/final-150-v2-frozen-v1'
COMBINED=ROOT/'runs/final-150-v2-continuation-v1'
SAMPLING_SEED=20261126
SHUFFLE_SEED=20261127
STUDENT_FIELDS=('student_initial_assessment','student_initial_reasoning','student_initial_uncertainty',
    'student_support_label','student_evidence_support_judgement','student_source_references',
    'student_uncertainty_assessment','student_possible_error_cause','student_alternative_explanation',
    'student_learning','student_optional_A2_context_notes')
SUPPORT_DEFINITIONS={
    'supported':'The supplied sources adequately justify the main claim, its size/target relevance and stated qualifications.',
    'partly supported':'Some material claims have source support, but other claims, qualifications or transfers to the target are incomplete.',
    'unsupported':'A material claim lacks adequate support in the supplied sources or conflicts with them.',
    'unclear':'The available material does not allow a defensible support judgement.'}


def select(rows,seed=SAMPLING_SEED,shuffle_seed=SHUFFLE_SEED):
    ordered=lambda rs:sorted(rs,key=lambda r:r['case_ref'])
    wrong=[r for r in rows if r['A3_status']=='answered' and r['A3_correct']=='False']
    correct=[r for r in rows if r['A3_status']=='answered' and r['A3_correct']=='True']
    abstained=[r for r in rows if r['A3_status']=='abstained']
    if len(wrong)<4 or len(correct)<2 or len(abstained)<2:raise ValueError('Predeclared quota unavailable; do not substitute another group')
    rng=random.Random(seed)
    kinds=sorted({(r['actual_fit'],r['A3_predicted_fit']) for r in wrong})
    covered=kinds if len(kinds)<=4 else rng.sample(kinds,4)
    selected_wrong=[]
    for kind in covered:
        selected_wrong+=rng.sample(ordered([r for r in wrong if (r['actual_fit'],r['A3_predicted_fit'])==kind]),1)
    used={r['case_ref'] for r in selected_wrong}
    selected_wrong+=rng.sample(ordered([r for r in wrong if r['case_ref'] not in used]),4-len(selected_wrong))
    nonfit=[r for r in correct if r['A3_predicted_fit']!='fit']
    selected_correct=rng.sample(ordered(nonfit),1) if nonfit else rng.sample(ordered(correct),1)
    selected_correct+=rng.sample(ordered([r for r in correct if r['case_ref']!=selected_correct[0]['case_ref']]),1)
    picked=[(r,'wrong_class_prediction') for r in selected_wrong]+[(r,'correct_prediction') for r in selected_correct]+[(r,'abstention') for r in rng.sample(ordered(abstained),2)]
    random.Random(shuffle_seed).shuffle(picked)
    if len({r['case_ref'] for r,_ in picked})!=8:raise ValueError('Sampling was not without replacement')
    return picked,{'wrong_class_prediction':len(wrong),'correct_prediction':len(correct),'abstention':len(abstained)},kinds


def rel(path):return str(Path(path).resolve().relative_to(ROOT))


def codeblock(obj):
    text=json.dumps(obj,indent=2,ensure_ascii=False)
    length=max([len(s) for s in re.findall(r'`+',text)]+[2])+1
    fence='`'*length
    return fence+'json\n'+text+'\n'+fence+'\n'


def blank_fields(names):
    return '\n'.join('**'+name.removeprefix('student_').replace('_',' ').capitalize()+':**\n\n' for name in names)


def private_dir_new(path):
    path.mkdir(parents=True,exist_ok=True);path.chmod(0o700)


def privacy_errors(packet):
    target=packet.get('target',{})
    if set(target)!={'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}:
        return ['Target request has an unexpected field']
    forbidden={'actual_fit','gold','target_review','target_rating','rating','user_id','user_ref','item_id'}
    errors=[]
    def visit(value):
        if isinstance(value,dict):
            if set(value)&forbidden:errors.append('Unexpected forbidden/identifying field')
            for v in value.values():visit(v)
        elif isinstance(value,list):
            for v in value:visit(v)
    visit(packet)
    # Do not silently redact the exact saved packet. A failed gate blocks material.
    text=canonical(packet)
    if re.search(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://|www\.',text):errors.append('Direct contact/link pattern detected')
    return errors


def build(out):
    if out.exists():raise ValueError('Review-pack version exists; never overwrite or resample it')
    original_hashes={};gold_metadata={};reads=set()
    def guard(event,args):
        if event in ('subprocess.Popen','os.system') or event.startswith('socket.'):
            raise PermissionError('Manual-review preparation cannot call a process/model/network')
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=Path(args[0]).resolve();text=str(p)
            if '/artifacts/prepared-' in text or '/data/raw/' in text or p.name=='gold.csv' or p.name.endswith('_gold.csv'):
                raise PermissionError('Use frozen comparisons/source packets only, never protected gold/raw datasets')
            if args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
                if not p.is_relative_to(out):raise PermissionError('All existing artifacts are read-only')
            else:reads.add(text)
    sys.addaudithook(guard)
    for base in (PARENT,COMBINED,RESULTS):
        for p in base.rglob('*'):
            if not p.is_file():continue
            if p.name=='gold.csv' or p.name.endswith('_gold.csv'):
                s=p.stat();gold_metadata[str(p)]=[s.st_size,s.st_mtime_ns,s.st_ino]
            else:original_hashes[str(p)]=file_hash(p)
    receipt=read_json(COMBINED/'outputs_frozen.json')
    for path,sha in receipt['files_sha256'].items():
        if file_hash(path)!=sha:raise ValueError('Frozen combined artifact changed')
    case_csv=RESULTS/'case_level_comparisons.csv'
    score_inventory=read_json(RESULTS/'delivery_manifest.json')
    if file_hash(case_csv)!=score_inventory['files_sha256']['case_level_comparisons.csv']:raise ValueError('Saved case comparisons changed')
    rows=read_csv(case_csv)
    schedule=read_csv(COMBINED/'scheduled.csv')
    if len(rows)!=150 or [r['case_ref'] for r in rows]!=[r['case_ref'] for r in schedule]:raise ValueError('Comparison/source-manifest mismatch')
    picked,pools,types=select(rows)
    private_dir_new(out)
    for name in ('cards','data/part_A','data/part_B','optional_A2_context','reveal_key'):
        private_dir_new(out/name)
    key_rows=[]
    for i,(row,stratum) in enumerate(picked,1):
        key_rows.append({'card_id':f'card_{i:02d}','case_ref':row['case_ref'],'original_case_number':int(row['case_number']),
            'selection_stratum':stratum,'actual_fit':row['actual_fit'],'saved_A3_status':row['A3_status'],
            'saved_A3_prediction':row['A3_predicted_fit'] or None,'machine_A3_correct':row['A3_correct']=='True'})
    selection={'selection_kind':'POST_HOC_OUTCOME_STRATIFIED_RETROSPECTIVE_DIAGNOSTIC_REVIEW',
        'not_representative_or_prospective_blind_evaluation':True,'sampling_seed':SAMPLING_SEED,'shuffle_seed':SHUFFLE_SEED,
        'without_replacement':True,'quotas':{'wrong_class_prediction':4,'correct_prediction':2,'abstention':2},
        'pools':pools,'available_error_types':[{'actual':a,'predicted':p} for a,p in types],
        'sampling_algorithm':'Sort refs within pools. One uniform draw per available error type (up to four), fill remaining wrong quota uniformly from remaining wrong cases. Draw one correct non-fit if available, then one uniformly from other correct cases. Draw two abstentions uniformly. Shuffle with separate fixed seed.',
        'source_comparisons':rel(case_csv),'source_comparisons_sha256':file_hash(case_csv),
        'original_selection_manifest':rel(PARENT/'selection.json'),'original_selection_sha256':file_hash(PARENT/'selection.json'),
        'selected_in_shuffled_card_order':key_rows,'selected_at':now(),'no_replacement_for_missing_fields':True}
    # Freeze the selection/key before attempting to build the source cards.
    write_json(out/'reveal_key/selection_manifest.json',selection)
    selection_hash=file_hash(out/'reveal_key/selection_manifest.json')
    write_csv(out/'reveal_key/selection_manifest.csv',key_rows)
    availability=[];sources=[];missing=[];index=[];part_a_csv=[];part_b_csv=[];part_c_csv=[]
    public_payloads=[]
    def record_source(card,stage,field,path):
        sources.append({'card_id':card,'stage':stage,'field':field,'project_relative_source':rel(path),'source_file_sha256':file_hash(path)})
    def found(card,ref,field,value=True,note=''):
        availability.append({'card_id':card,'case_ref':ref,'field':field,'status':'FOUND' if value else 'NOT_FOUND','note':note})
        if not value:missing.append({'card_id':card,'case_ref':ref,'field':field,'reason':note})
    for item,(row,stratum) in zip(key_rows,picked):
        card=item['card_id'];ref=row['case_ref'];number=int(row['case_number'])
        owner=PARENT if number<=52 else COMBINED
        directory=owner/'cases'/ref;private=directory/'private'
        inp=private/(ref+'_A3_input.json');saved=private/(ref+'_A3_output.json');manifest_path=private/(ref+'_manifest.json')
        accepted_path=directory/'checkpoints/A3/accepted.json'
        input_obj=read_json(inp);packet=input_obj['packet'];decision=read_json(saved);accepted=read_json(accepted_path)
        if accepted['output']!=decision or digest(decision)!=accepted['output_sha256']:raise ValueError('Saved A3 output/checkpoint mismatch')
        native_root=Path(accepted['attempt_root'])
        native_files=list((native_root/'native/private').glob(ref+'_A3_native_*_input.json'))
        if len(native_files)!=1:raise ValueError('Ambiguous native A3 source; do not guess')
        native=read_json(native_files[0])
        if packet!=native['packet'] or packet['evidence_manifest']!=read_json(manifest_path):raise ValueError('Actual A3 packet/source-manifest mismatch')
        if packet['case_ref']!=ref or decision['case_ref']!=ref:raise ValueError('Existing case reference mismatch')
        if decision['status']!=row['A3_status'] or (decision['predicted_fit'] or '')!=row['A3_predicted_fit']:raise ValueError('Saved A3 output differs from comparisons')
        issues=privacy_errors(packet)
        if issues:raise ValueError('Privacy gate blocked exact packet; keep frozen selection and investigate: '+','.join(issues))
        if set(decision)!={'case_ref','status','predicted_fit','evidence_refs','rationale','limitations','abstention_reason'}:
            raise ValueError('Unexpected A3 output fields')
        if re.search(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://|www\.',canonical(decision)):
            raise ValueError('Contact/link pattern in saved model output; do not silently rewrite')
        for role in ('A1','A2'):
            path=private/(ref+'_'+role+'_output.json')
            if path.exists():
                if read_json(path)!=packet[role]:raise ValueError('Branch output differs from what A3 received')
                record_source(card,'A',role+'_output',path)
            found(card,ref,role+'_available_to_A3',role in packet,'Saved packet branch value; may be an explicit failure envelope')
        for field in ('target','evidence_manifest','policy'):
            found(card,ref,field,field in packet,'Exact saved A3 input value')
        found(card,ref,'A3_saved_output',True,'Saved JSON, not a reconstruction')
        found(card,ref,'recorded_outcome_and_machine_status',True,'From frozen comparison row; reveal key only')
        for field in ('target_review','target_heading','target_rating'):
            availability.append({'card_id':card,'case_ref':ref,'field':field,'status':'EXCLUDED_BY_DESIGN','note':'Not retrieved or copied; never part of this review packet'})
        if native.get('repair'):
            availability.append({'card_id':card,'case_ref':ref,'field':'prior_invalid_A3_repair_context','status':'WITHHELD_FROM_PART_A_BY_DESIGN','note':'Could expose an A3 conclusion; not inserted into Part A'})
        record_source(card,'A','actual_A3_input_packet',inp)
        record_source(card,'A','actual_native_A3_input',native_files[0]);record_source(card,'A','source_manifest',manifest_path)
        record_source(card,'B','saved_A3_output',saved);record_source(card,'B','accepted_A3_checkpoint',accepted_path)
        write_json(out/'data/part_A'/f'{card}.json',packet)
        write_json(out/'data/part_B'/f'{card}.json',decision)
        public_payloads.append((card,packet,decision,inp,saved))
        a_name=f'cards/{card}_A_evidence.md';b_name=f'cards/{card}_B_saved_A3.md'
        a_text=f'''# {card} — Part A: evidence available to A3

Existing opaque case reference: `{ref}`.
Retrospective diagnostic exercise; not a representative/prospective blind test.
**Review this part before opening Part B or any reveal key.**

The following is the exact saved A3 request packet as a parsed JSON value:
permitted target request, A1/A2 branch outputs, source manifest and decision
policy. Formatting is changed only for readability. It excludes A3's conclusion,
recorded target outcome, target review/heading and rating. Source quotes are the
already minimized strings and offsets that A3 saw; do not reconstruct redactions.
An empty source list is an observed empty list, not a missing-file placeholder.

{codeblock(packet)}
## Student initial assessment — leave for the student

{blank_fields(STUDENT_FIELDS[:3])}
**Source references for the initial assessment:**


Do not open the optional A2 full-context material until you have recorded this
assessment. Those source strings were supplied to A2, not wholesale to A3.
'''
        b_text=f'''# {card} — Part B: saved A3 response

Existing opaque case reference: `{ref}`.
Open after completing your Part A assessment; keep the recorded outcome hidden.
This is the exact saved response, including its references and concise public
rationale. It is model output, not an explanation endorsed by this pack.

{codeblock(decision)}
## Student evidence review — not completed automatically

Choose **supported / partly supported / unsupported / unclear** using README
definitions. Evaluate evidence support and uncertainty separately from eventual
prediction correctness. Cite the exact supplied references/quotes.

{blank_fields(STUDENT_FIELDS[3:7])}
Optional frozen A2 context is separate from the A3 packet. If you open it, mark
that fact and distinguish findings based on that extra context from A3-visible
evidence.

{blank_fields(('student_optional_A2_context_notes',))}
'''
        (out/a_name).write_text(a_text);(out/b_name).write_text(b_text)
        if decision['status']=='answered':machine='correct_class_prediction' if row['A3_correct']=='True' else 'wrong_class_prediction'
        else:machine='abstention_no_class_prediction_counted_as_miss_in_full_sample'
        reveal={'card_id':card,'case_ref':ref,'recorded_self_reported_fit':row['actual_fit'],
            'saved_A3_status':decision['status'],'saved_A3_prediction':decision['predicted_fit'],
            'machine_scored_outcome':machine,'machine_A3_correct':row['A3_correct']=='True',
            'full_sample_denominator_retained':True,'semantic_support_judgement_not_inferred':True}
        write_json(out/'reveal_key'/f'{card}_C_outcome.json',reveal)
        (out/'reveal_key'/f'{card}_C_outcome.md').write_text(f'''# {card} — Part C: recorded outcome and machine status

**Reveal only after recording your initial assessment and evidence-support judgement.**

{codeblock(reveal)}
This outcome is a recorded self-report about the rented size, not an objective
ideal-size fact. A wrong prediction does not automatically mean the explanation
is unsupported; a correct prediction does not establish source support.

## Student reflection — blank

{blank_fields(STUDENT_FIELDS[7:10])}
''')
        part_c_csv.append(reveal)
        bundle_path=owner/'inputs'/ref/'text_bundle.json'
        bundle=read_json(bundle_path)
        if text_release_errors(bundle):raise ValueError('Frozen optional A2 context does not pass the existing minimization gate')
        a2files=list((directory/'attempts/A2/1/native/private').glob(ref+'_A2_native_*_input.json'))
        if len(a2files)!=1 or read_json(a2files[0])['bundle']!=bundle:raise ValueError('Optional context does not match the original A2 tool-source version')
        record_source(card,'OPTIONAL_A2_ONLY','original_sanitized_A2_bundle',bundle_path)
        write_json(out/'optional_A2_context'/f'{card}_original_A2_bundle.json',bundle)
        (out/'optional_A2_context'/f'{card}_original_A2_bundle.md').write_text(f'''# {card} — Optional original A2 context; not the A3 packet

Existing opaque case reference: `{ref}`.
This is an unchanged copy of the **already frozen sanitized bundle supplied to
A2**, with {len(bundle['records'])} historical review records. No new reviews
were retrieved. A3 received the branch output and cited source spans shown in
Part A, not these entire uncited source strings. Material added to a later human
review must not be described as evidence that A3 originally received wholesale.

{codeblock(bundle)}
**Student optional-context notes:**


''')
        entry={'card_id':card,'case_ref':ref,'part_A_file':a_name,'part_B_file':b_name,
            'optional_A2_context_file':f'optional_A2_context/{card}_original_A2_bundle.md',**{k:'' for k in STUDENT_FIELDS}}
        index.append(entry)
        part_a_csv.append({'card_id':card,'case_ref':ref,'exact_A3_input_packet_json':canonical(packet),
                           **{k:'' for k in STUDENT_FIELDS[:3]}})
        part_b_csv.append({'card_id':card,'case_ref':ref,'saved_A3_output_json':canonical(decision),
                           **{k:'' for k in STUDENT_FIELDS[3:]}})
    write_csv(out/'review_cards.csv',index)
    write_csv(out/'part_A_evidence.csv',part_a_csv);write_csv(out/'part_B_saved_A3.csv',part_b_csv)
    write_csv(out/'reveal_key/part_C_outcomes.csv',part_c_csv)
    write_csv(out/'source_trace.csv',sources)
    write_csv(out/'field_availability.csv',availability)
    technical_card(out,rows,found,record_source,missing)
    write_csv(out/'missing_fields.csv',missing,['card_id','case_ref','field','reason'])
    # technical_card adds further factual availability/source entries.
    write_csv(out/'field_availability.csv',availability);write_csv(out/'source_trace.csv',sources)
    readme(out,index,pools)
    # Verify equality/privacy/blank templates, without assigning any support label.
    for card,packet,decision,source_a,source_b in public_payloads:
        if read_json(out/'data/part_A'/f'{card}.json')!=read_json(source_a)['packet']:raise ValueError('Part A changed original A3-visible evidence')
        if read_json(out/'data/part_B'/f'{card}.json')!=read_json(source_b):raise ValueError('Part B changed saved A3 response')
        if privacy_errors(packet):raise ValueError('Privacy gate failed')
    for record in read_csv(out/'review_cards.csv'):
        if any(record[field]!='' for field in STUDENT_FIELDS):raise ValueError('Student field was automatically filled')
    if file_hash(out/'reveal_key/selection_manifest.json')!=selection_hash:raise ValueError('Selection manifest changed during generation')
    actual=Counter(stratum for _,stratum in picked)
    if actual!={'wrong_class_prediction':4,'correct_prediction':2,'abstention':2}:raise ValueError('Selection quotas changed')
    for path,sha in original_hashes.items():
        if file_hash(path)!=sha:raise ValueError('Original artifact changed')
    for path,value in gold_metadata.items():
        s=Path(path).stat()
        if [s.st_size,s.st_mtime_ns,s.st_ino]!=value:raise ValueError('Original scored-gold copy changed')
    write_json(out/'pack_verification.json',{'selected_cards':8,'unique_existing_case_refs':8,
        'technical_failure_card_separate':True,'public_A_and_B_equal_saved_objects':True,
        'student_judgements_all_blank':True,'selection_and_gold_only_in_separate_reveal_key':True,
        'sampling_seed':SAMPLING_SEED,'shuffle_seed':SHUFFLE_SEED,
        'post_hoc_outcome_stratified_not_representative_or_prospective_blind':True,
        'no_new_reviews_retrieved':True,'optional_context_exact_original_A2_bundle':True,
        'protected_gold_file_reads':0,'runtime_agent_or_judge_calls':0,'scoring_repeated':False,
        'original_non_gold_artifact_hashes_checked':len(original_hashes),'original_artifacts_preserved':True,
        'missing_fields_report':'missing_fields.csv','formal_anonymity_claimed':False,
        'conditional_200_item_requirement_satisfied':False,'generator':'tools/build_student_manual_review_pack.py'})
    write_json(out/'source_preservation.json',{'original_file_sha256':{rel(k):v for k,v in original_hashes.items()},
        'existing_gold_copy_metadata_unchanged_without_opening':{rel(k):v for k,v in gold_metadata.items()},
        'read_paths':[rel(p) for p in sorted(reads) if Path(p).is_relative_to(ROOT)],'runtime_calls':0})
    files=[p for p in out.rglob('*') if p.is_file() and p.name!='delivery_manifest.json']
    write_json(out/'delivery_manifest.json',{'created_at':now(),'generator_sha256':file_hash(__file__),
        'files_sha256':{str(p.relative_to(out)):file_hash(p) for p in sorted(files)},
        'student_answers_not_completed':True,'originals_modified':False})
    print(canonical({'pack':str(out),'diagnostic_cards':8,'separate_technical_card':1,'selection_seed':SAMPLING_SEED,
        'shuffle_seed':SHUFFLE_SEED,'judgement_fields':'ALL BLANK','runtime_calls':0,'originals_preserved':True,
        'missing_field_entries':len(missing),'selection_key_kept_separate':True}))


def technical_card(out,rows,found,record_source,missing):
    row=rows[52];ref=row['case_ref'];root=PARENT/'cases'/ref/'attempts/A3/1'
    events=read_jsonl(root/'events.live.jsonl')
    errors=[e['params'] for e in events if e.get('method')=='error']
    metas=list((root/'native/private').glob('*_metadata.json'))
    if len(metas)!=1:raise ValueError('Technical incident metadata unavailable or ambiguous')
    meta=read_json(metas[0]);amendment=read_json(COMBINED/'recovery_amendment.json')
    unknown=read_json(COMBINED/'usage_snapshot.json')['unknown_consumption']
    facts={'original_case_number':53,'case_ref':ref,'role':'A3','attempt':1,
        'started_at':meta['started_at'],'completed_at':meta['completed_at'],
        'context_id':meta.get('context_id'),'turn_id':meta.get('turn_id'),
        'recorded_service_errors':[{'code':e['error'].get('codexErrorInfo'),'message':e['error'].get('message'),
            'willRetry':e.get('willRetry')} for e in errors],
        'final_A3_response_saved':(root/'model_response.json').exists(),
        'final_usage_receipt_saved':(root/'usage.live.jsonl').exists(),
        'original_recovery_block':'UNRECONCILED_INFLIGHT_USAGE',
        'recovery_decision':'Explicit student recovery-only amendment; case 53 retained as technical error; interrupted A3 not repeated; valid A1/A2 and all original outputs preserved; only unstarted 97 cases continued',
        'original_block_remains_unchanged':amendment['parent_block_not_cleared'],
        'actual_interrupted_call_token_consumption':None,'unknown_not_assumed_zero':True,
        'known_final_experiment_tokens':read_json(COMBINED/'usage_snapshot.json')['known_cumulative_tokens'],
        'resource_statement':'2,046,675 known tokens PLUS unresolved original interrupted-call consumption; not an exact total',
        'recorded_gold_not_included_in_this_technical_card':True}
    write_json(out/'technical_failure_case_53_facts.json',facts)
    fields=('student_interpretation','student_resource_uncertainty_assessment','student_possible_error_cause',
            'student_alternative_explanation','student_learning')
    (out/'technical_failure_case_53.md').write_text(f'''# Separate factual card — technical failure case 53

This incident card is additional to the eight shuffled diagnostic cards.
It records execution events and the authorized recovery decision, not a new
explanation of why the service applied a limit. No recorded target outcome,
target review or rating is included. A service reset-time string has no recorded
timezone here; do not infer one from it.

{codeblock(facts)}
No A3 conclusion exists for this interrupted call. Unknown token consumption
must not be interpreted as zero. Mechanical failure accounting is separate from
the student's interpretation and from semantic evidence support.

## Student interpretation — blank

{blank_fields(fields)}
''')
    write_csv(out/'technical_failure_student_review.csv',[{'original_case_number':53,'case_ref':ref,**{field:'' for field in fields}}])
    found('technical_case_53',ref,'original_service_error',bool(errors),'Original saved error event')
    found('technical_case_53',ref,'saved_A3_conclusion',facts['final_A3_response_saved'],'No saved conclusion for the interrupted call; never fabricated')
    found('technical_case_53',ref,'certified_actual_interrupted_call_token_count',False,'Consumption remains unresolved; NULL is not zero')
    record_source('technical_case_53','FACTS','original_A3_error_event',root/'events.live.jsonl')
    record_source('technical_case_53','FACTS','original_A3_metadata',metas[0])
    record_source('technical_case_53','FACTS','documented_recovery_decision',COMBINED/'recovery_amendment.json')


def readme(out,index,pools):
    cards='\n'.join(f"| {r['card_id']} | [Part A]({r['part_A_file']}) | [Part B]({r['part_B_file']}) |" for r in index)
    definitions='\n'.join(f'| {label} | {meaning} |' for label,meaning in SUPPORT_DEFINITIONS.items())
    text=f'''# Student manual-review pack — retrospective diagnostic materials

## Scope: prepared materials, not completed judgements

Eight existing cases were selected **post hoc using frozen scored outcomes**:
four wrong class predictions, two correct predictions (including a non-fit
prediction), and two abstentions. Available pool sizes were {pools}.
Sampling seed **{SAMPLING_SEED}**, separate shuffle seed **{SHUFFLE_SEED}**.
Selection is without replacement and constrained to cover different error types
where available. No case was invented, replaced or rerun, and no new review was
retrieved. The separate reveal key preserves the full algorithm, selected refs,
strata, recorded outcomes and source hashes.

This is an **outcome-stratified retrospective diagnostic review**, not a new
representative sample, prospective blind evaluation or new performance estimate.
It uses the already-scored final experiment and must not be used to tune that
test retrospectively. Staged files reduce spoilers; they are not access controls
or a claim that the student has never seen the results.

**Every student judgement field is blank.** This pack does not establish
compliance with any conditional 200-item requirement, replace required manual
labelling, or claim a professor-approved exception. No agent/model judge was run.

## Review order

1. Open **Part A only**. Read the exact permitted target request, A1/A2 outputs,
   source manifest, cited minimized spans and policy that A3 actually received.
   Record your initial assessment, reasoning, sources and uncertainty before
   seeing A3. Do not reconstruct redacted words or invent missing evidence.
2. Open **Part B**. Read the saved A3 conclusion, references, rationale and
   limitations. Enter your own support label, evidence-support judgement,
   reference/quote citations and uncertainty. Prediction correctness is still
   hidden. No suggested support label or student explanation is supplied.
3. Optional: open the matching `optional_A2_context/` file for a separate A2
   source review. It is the exact already-sanitized historical bundle supplied
   to A2, **not the full A3 packet**. A3 saw only its branch output and manifested
   quotes. Clearly mark whether your later observations rely on this optional
   context and distinguish them from the initial A3-visible evidence review.
4. Only after recording those judgements, open the matching **Part C** in
   `reveal_key/`. It reveals the recorded self-reported fit and machine-scored
   status. Write your own possible error cause, alternative explanation and
   learning. Distinguish observation from interpretation; do not force a cause.
5. Review the separate technical-failure case-53 card. Record your interpretation
   of the event/recovery decision and resource uncertainty in its blank fields.

## Support labels

| Label | Short definition |
| --- | --- |
{definitions}

A wrong prediction does **not** automatically establish an unsupported
explanation. A correct prediction does **not** establish support. Exact source
matching verifies traceability, not semantic validity, transfer to the target,
negation handling or explanation completeness. Use `unclear` when the visible
material does not permit a defensible judgement.

## Shuffled cards — no selection strata here

| Card | Evidence first | Saved response second |
| --- | --- | --- |
{cards}

Open the corresponding `reveal_key/card_XX_C_outcome.md` only at step 4. Selection
strata and the original case numbers for these eight cards exist only in
`reveal_key/selection_manifest.*`; do not open them in advance. Opaque case
references in cards are authentic experiment IDs. Card numbers are display/order
labels only, not invented experiment case IDs.

## CSVs, missing fields and traceability

- `review_cards.csv`: eight-row navigation and central blank student worksheet;
  no A3 conclusion or gold is included, so it is safe for the initial stage.
- `part_A_evidence.csv` and `data/part_A/`: exact parsed A3 input packets.
- `part_B_saved_A3.csv` and `data/part_B/`: saved A3 outputs, no gold.
- `reveal_key/part_C_outcomes.csv`: separate recorded outcomes/machine statuses.
- `technical_failure_student_review.csv`: blank technical-event reflection.
- `source_trace.csv`: project-relative original input/output/manifest paths and
  hashes; no filesystem username is inserted into student-facing trace paths.
- `field_availability.csv` / `missing_fields.csv`: distinguish missing records
  from target review/heading/rating deliberately excluded by design. Empty
  historical arrays remain genuine empty arrays and were not replaced.
- `pack_verification.json`, `source_preservation.json`, `delivery_manifest.json`:
  equality, blank-field, privacy-pattern and preservation checks. No semantic
  support judgement was generated. These checks are not formal anonymity proof.

Store this folder locally with the existing data restrictions. It contains
permitted de-identified/quasi-identifying profiles and separate outcome reveals;
it is not a whole-dataset export. The source experiment's original artifacts,
selection, outputs and scores remain unchanged. English project files are
materials only; the student must supply all judgements and personal learning.
'''
    (out/'README.md').write_text(text)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=ROOT/'outputs/manual-review-pack-v1')
    build(p.parse_args().out.resolve())
