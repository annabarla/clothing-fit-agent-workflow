"""Versioned combined-run verification/scoring/reporting; no runtime model calls.

Preflight runs in a gold-blocked process. Only a later authorized scoring command
invokes the unchanged frozen separate Python scorer. All model artifacts stay intact.
"""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fit_b.common import *
from fit_b.evidence import Evidence
from fit_b.score import index_unique, metrics, compare_numbers
from tools.combined_baseline_audit import ExplicitBaselines, METHODS
from tools.score_final_experiment import verify_outputs
from fit_b_final.store import atomic_json

COMBINED=ROOT/'runs/final-150-v2-continuation-v1'
PARENT=ROOT/'runs/final-150-v2-frozen-v1'
PREPARED=ROOT/'artifacts/prepared-v1'
CONTROL=ROOT/'results/final-150-combined-scoring-preflight-v1'
OUTPUT=ROOT/'results/final-150-combined-scoring-v1'
AUTH=ROOT/'docs/student_combined_final_scoring_authorization_v1.json'


def verify_hashes(mapping):
    for path,sha in mapping.items():
        if file_hash(path)!=sha:raise ValueError('Frozen artifact changed: '+path)


def check_outcomes(schedule,predictions):
    scheduled=index_unique(schedule,'scheduled');pred=index_unique(predictions,'predictions')
    if len(scheduled)!=150 or set(scheduled)!=set(pred):raise ValueError('Require exactly the original 150 cases; no missing/extra cases')
    counts=Counter(p['status'] for p in pred.values())
    if counts!={'answered':46,'abstained':103,'error':1}:raise ValueError('Unexpected saved outcome counts')
    for p in pred.values():
        label=p.get('predicted_fit') or None
        if (p['status']=='answered' and label not in LABELS) or (p['status']!='answered' and label is not None):raise ValueError('Status/prediction contradiction')
    failure=pred[schedule[52]['case_ref']]
    if failure['status']!='error' or failure.get('predicted_fit') is not None or failure.get('error_category')!='technical_execution_failure_unknown_consumption':
        raise ValueError('Case 53 must remain the recorded technical failure')
    return [row for row in schedule if pred[row['case_ref']]['status']=='answered']


def preflight():
    if CONTROL.exists():raise ValueError('Do not overwrite a preflight version')
    if (COMBINED/'scoring_started.json').exists() or OUTPUT.exists():raise ValueError('Scoring already started; preserve existing version')
    software=read_json(ROOT/'results/final-150-combined-scoring-software-v1/software_checks.json')
    if not software['passed']:raise ValueError('Combined scoring software checks must pass')
    verify_hashes(software['source_sha256'])
    reads=set();blocked=[]
    def no_gold(event,args):
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=Path(args[0]).resolve();text=str(p)
            if p.name=='gold.csv' or p.name.endswith('_gold.csv') or '/data/raw/' in text or text.endswith('/private/test.jsonl'):
                blocked.append(text);raise PermissionError('Preflight cannot open gold/raw/held-out records')
            reads.add(text)
        if event in ('subprocess.Popen','os.system') or event.startswith('socket.'):raise PermissionError('Preflight is local deterministic file work only')
    sys.addaudithook(no_gold)
    receipt=verify_outputs(COMBINED);freeze=read_json(COMBINED/'freeze.json')
    for group in ('source_sha256','input_sha256','pilot_sha256','permitted_data_sha256','parent_artifact_sha256'):verify_hashes(freeze[group])
    if digest(freeze['config'])!=freeze['config_sha256']:raise ValueError('Frozen configuration digest mismatch')
    if (PARENT/'scoring_started.json').exists():raise ValueError('Unexpected partial-run scoring marker; preserve and investigate')
    for name in ('scheduled.csv','selection.json','baselines.csv'):
        if file_hash(COMBINED/name)!=file_hash(PARENT/name):raise ValueError('Combined and original manifest/baseline differ')
    schedule=read_csv(COMBINED/'scheduled.csv');predictions=read_jsonl(COMBINED/'predictions.jsonl')
    answered=check_outcomes(schedule,predictions)
    if [p['case_ref'] for p in predictions]!=[r['case_ref'] for r in schedule]:raise ValueError('Saved outcome order differs from frozen order')
    csv_pred=index_unique(read_csv(COMBINED/'predictions.csv'),'predictions.csv')
    for p in predictions:
        q=csv_pred[p['case_ref']]
        if p['status']!=q['status'] or (p.get('predicted_fit') or None)!=(q.get('predicted_fit') or None):raise ValueError('CSV/JSONL prediction mismatch')
    prepared=read_json(PREPARED/'manifest.json')
    if file_hash(PREPARED/'manifest.json')!=freeze['prepared_manifest_sha256']:raise ValueError('Prepared manifest changed')
    for rel in ['private/train.jsonl','test_requests.jsonl']:
        if file_hash(PREPARED/rel)!=prepared['files'][rel]:raise ValueError('Permitted baseline data digest mismatch')
    training=read_jsonl(PREPARED/'private/train.jsonl')
    requests=index_unique(read_jsonl(PREPARED/'test_requests.jsonl'),'test requests')
    cfg=freeze['config'];standard=Evidence(training,prepared['training_scales'],cfg)
    explicit=ExplicitBaselines(training,prepared['training_scales'],cfg)
    baseline=index_unique(read_csv(COMBINED/'baselines.csv'),'saved baselines')
    if set(baseline)!={r['case_ref'] for r in schedule}:raise ValueError('Baseline denominator differs')
    checks=[];traces=[]
    for row in schedule:
        ref=row['case_ref'];source=requests[ref]
        # Same original request projection used to create frozen baselines;
        # target labels/reviews/ratings do not exist in this permitted projection.
        if set(source)-{'case_ref','target'} or set(source['target'])!={'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}:
            raise ValueError('Forbidden field in baseline request projection')
        a=standard.baselines(source);b,trace=explicit.compute(source)
        traces.append({'case_ref':ref,**trace})
        for method in METHODS:
            saved=baseline[ref][method]
            checks.append({'case_ref':ref,'method':method,'saved_prediction':saved,
                'unchanged_Evidence_recomputation':a[method],'independent_explicit_rule_recomputation':b[method],
                'match':saved==a[method]==b[method]})
    if not all(r['match'] for r in checks):raise ValueError('Baseline rule verification failed before gold; do not score')
    CONTROL.mkdir(parents=True)
    write_json(CONTROL/'software_gate.json',software)
    write_csv(CONTROL/'baseline_rule_checks.csv',checks);write_json(CONTROL/'baseline_rule_traces.json',traces)
    write_csv(CONTROL/'answered_46_schedule.csv',answered)
    selected={r['case_ref'] for r in answered}
    write_csv(CONTROL/'answered_46_A3_predictions.csv',[{k:p.get(k) for k in ('case_ref','status','predicted_fit')} for p in predictions if p['case_ref'] in selected])
    for method in METHODS:
        write_csv(CONTROL/('answered_46_'+method+'_predictions.csv'),[
            {'case_ref':r['case_ref'],'status':'answered','predicted_fit':baseline[r['case_ref']][method]} for r in answered])
    write_json(CONTROL/'baseline_rules.json',{'training_only':True,'training_rows':len(training),
        'training_sha256':file_hash(PREPARED/'private/train.jsonl'),'training_label_counts':dict(explicit.global_counts),
        'global_majority':explicit.majority,'tie_order':cfg['evaluation']['label_tie_breaker'],
        'item_size_minimum':cfg['evaluation']['minimum_item_size_records_before_global_fallback'],
        'similarity':cfg['similarity'],'exact_typed_size':True,'strict_before_cutoff':True,
        'baselines_already_saved_and_frozen':True,'baseline_source_request':'Frozen prepared test request projection, no target outcome/text/rating',
        'both_recomputations_match_saved_450_predictions':True,'rules_not_changed':True})
    write_json(CONTROL/'access_trace.json',{'read_paths':sorted(reads),'forbidden_attempts':blocked,'gold_reads':0,'model_calls':0})
    sources=[Path(__file__).resolve(),ROOT/'tools/combined_baseline_audit.py',AUTH,ROOT/'tests/test_combined_scoring.py']
    write_json(CONTROL/'pre_gold_verification.json',{'verified_at':now(),'combined_run':str(COMBINED),
        'original_run':str(PARENT),'scheduled_unique':150,'answered':46,'abstained':103,'technical_failures':1,'pending':0,
        'case_53_preserved_as_error':True,'combined_freeze_sha256':file_hash(COMBINED/'outputs_frozen.json'),
        'original_schedule_sha256':file_hash(PARENT/'scheduled.csv'),'combined_predictions_sha256':file_hash(COMBINED/'predictions.jsonl'),
        'saved_baselines_sha256':file_hash(COMBINED/'baselines.csv'),'answered_subset_fixed_before_gold':True,
        'baseline_checks_passed':450,'gold_opened':False,'runtime_model_calls':0,
        'scoring_authorization_sha256':file_hash(AUTH),'new_scoring_source_sha256':{str(p):file_hash(p) for p in sources}})
    write_json(CONTROL/'pre_gold_freeze.json',{'frozen_at':now(),'phase':'PREFLIGHT_AND_BASELINES_VERIFIED_BEFORE_GOLD',
        'files_sha256':{str(p):file_hash(p) for p in CONTROL.iterdir() if p.is_file()}})
    print(canonical({'pre_gold_checks':'PASS','unique_cases':150,'outcomes':{'answered':46,'abstained':103,'technical_failure':1},
        'pending':0,'saved_baseline_predictions_verified':450,'independent_baseline_rule_checks':True,'gold_reads':0,'runtime_agent_calls':0}))


def recompute_process(schedule,prediction,gold,path):
    child=subprocess.run([sys.executable,'-m','fit_b.recompute',str(schedule),str(prediction),str(gold),str(path)],
        cwd=ROOT,capture_output=True,text=True,timeout=30)
    if child.returncode:raise ValueError('Separate recomputation failed: '+path.name)
    return read_json(path)


def score(authorize):
    if not authorize:raise ValueError('Explicit authorized combined scoring required')
    proof=read_json(CONTROL/'pre_gold_verification.json')
    verify_hashes(read_json(CONTROL/'pre_gold_freeze.json')['files_sha256'])
    verify_hashes(proof['new_scoring_source_sha256'])
    if file_hash(COMBINED/'outputs_frozen.json')!=proof['combined_freeze_sha256']:raise ValueError('Combined output freeze changed')
    if OUTPUT.exists() or (COMBINED/'scoring_started.json').exists():raise ValueError('Preserve existing scoring; do not restart/overwrite')
    verify_outputs(COMBINED)
    atomic_json(CONTROL/'scoring_authorized_after_preflight.json',{'authorized_at':now(),
        'authority':'student_explicit_combined_150_scoring','authorization_sha256':file_hash(AUTH),
        'pre_gold_verification_sha256':file_hash(CONTROL/'pre_gold_verification.json'),
        'combined_only_not_original_partial_run':True,'no_runtime_calls':True})
    child=subprocess.run([sys.executable,str(ROOT/'tools/score_final_experiment.py'),
        '--run',str(COMBINED),'--prepared',str(PREPARED),'--out',str(OUTPUT),'--authorize-scoring'],
        cwd=ROOT,capture_output=True,text=True,timeout=120)
    write_json(CONTROL/'frozen_scorer_process.json',{'exit_code':child.returncode,'stdout':child.stdout,'stderr':child.stderr,
        'scorer':'Unchanged frozen tools/score_final_experiment.py','combined_run':str(COMBINED)})
    if child.returncode:raise ValueError('Frozen scorer failed; preserve artifacts and diagnose, do not change model outputs')
    supplementary_and_report()


def supplementary_and_report():
    full=read_json(OUTPUT/'metrics.json');baseline_full=read_json(OUTPUT/'baselines.json')
    refs=read_csv(CONTROL/'answered_46_schedule.csv');selected={r['case_ref'] for r in refs}
    gold=index_unique(read_csv(OUTPUT/'gold.csv'),'selected gold');scored=index_unique(read_csv(OUTPUT/'scored_cases.csv'),'scored cases')
    if len(selected)!=46:raise ValueError('Answered-case denominator changed')
    subset=OUTPUT/'answered_46';subset.mkdir()
    write_csv(subset/'scheduled.csv',refs)
    write_csv(subset/'gold.csv',[gold[r['case_ref']] for r in refs])
    subset_metrics={};comparisons=[];agreement=[];per_class_rows=[]
    scalar=('scheduled','correct','full_sample_accuracy','full_sample_macro_f1','coverage','abstention_rate','runtime_failure_rate','answered_case_accuracy')
    all_full={'A3':full,**baseline_full}
    for method in ('A3',*METHODS):
        pred_source=CONTROL/('answered_46_'+method+'_predictions.csv')
        predictions=read_csv(pred_source);index=index_unique(predictions,'subset predictions')
        if set(index)!=selected:raise ValueError('Method compared on a different answered-case subset')
        path=subset/(method+'_predictions.csv');path.write_bytes(pred_source.read_bytes())
        rows=[{'actual_fit':gold[r['case_ref']]['actual_fit'],**index[r['case_ref']]} for r in refs]
        value=metrics(rows);subset_metrics[method]=value
        independent=recompute_process(subset/'scheduled.csv',path,subset/'gold.csv',subset/(method+'_recomputed.json'))
        match=compare_numbers(value,independent)
        agreement.append({'scope':'answered_46','method':method,'denominator':46,'match':match})
        full_path=OUTPUT/'predictions.csv' if method=='A3' else OUTPUT/(method+'_predictions.csv')
        independent_full=recompute_process(OUTPUT/'scheduled.csv',full_path,OUTPUT/'gold.csv',OUTPUT/(method+'_recomputed_separate.json'))
        match_full=compare_numbers(all_full[method],independent_full)
        agreement.append({'scope':'full_150','method':method,'denominator':150,'match':match_full})
        for scope,data in [('full_150',all_full[method]),('answered_46',value)]:
            comparisons.append({'scope':scope,'method':method,**{k:data[k] for k in scalar}})
            for label,item in data['per_class'].items():per_class_rows.append({'scope':scope,'method':method,'label':label,**item})
    write_json(subset/'metrics_by_method.json',subset_metrics)
    write_csv(OUTPUT/'method_comparison.csv',comparisons)
    write_csv(OUTPUT/'all_methods_per_class.csv',per_class_rows)
    write_csv(OUTPUT/'separate_recomputation_agreement.csv',agreement)
    write_json(OUTPUT/'separate_recomputation_verification.json',{'checks':agreement,
        'all_eight_method_scope_comparisons_agree':all(r['match'] for r in agreement),
        'implementation':'Unchanged fit_b/recompute.py, separate Python processes',
        'scope':'A3 and three baselines on full 150 and same fixed 46 cases',
        'limitation':'Separate deterministic implementation, not independent human/semantic verification'})
    baseline_saved=index_unique(read_csv(COMBINED/'baselines.csv'),'saved baselines')
    scheduled=read_csv(COMBINED/'scheduled.csv');diag=index_unique(read_jsonl(COMBINED/'predictions.jsonl'),'frozen outcomes')
    case_rows=[]
    for number,r in enumerate(scheduled,1):
        ref=r['case_ref'];p=scored[ref];row={'case_number':number,'case_ref':ref,
            'origin':'original_completed' if number<=52 else 'recovery_technical_failure' if number==53 else 'continuation',
            'actual_fit':p['actual_fit'],'A3_status':p['status'],'A3_predicted_fit':p['predicted_fit'],
            'A3_correct':p['status']=='answered' and p['predicted_fit']==p['actual_fit'],
            'in_fixed_answered_46_subset':ref in selected,'error_category':diag[ref].get('error_category','')}
        for method in METHODS:
            row[method+'_prediction']=baseline_saved[ref][method]
            row[method+'_correct']=baseline_saved[ref][method]==p['actual_fit']
        case_rows.append(row)
    write_csv(OUTPUT/'case_level_comparisons.csv',case_rows)
    if not all(r['match'] for r in agreement):
        raise ValueError('Metric discrepancy recorded; preserve both results and do not alter frozen predictions')
    usage=read_json(COMBINED/'usage_snapshot.json')
    resource={'known_cumulative_tokens':usage['known_cumulative_tokens'],'actual_total_tokens_exact':None,
        'unknown_consumption':usage['unknown_consumption'],'total_usage_statement':usage['total_usage_statement'],
        'observed_usage_updates':usage['observed_usage_updates'],'reserved_role_attempts':usage['reserved_role_attempts'],
        'monitored_known_token_budget':3000000,'unknown_not_assumed_zero':True,
        'scoring_model_calls':0,'resource_scope':'Original final run plus authorized continuation; historical pilots excluded'}
    write_json(OUTPUT/'resource_use_known_plus_unknown.json',resource)
    verify_outputs(COMBINED)
    freeze=read_json(COMBINED/'freeze.json')
    for group in ('source_sha256','input_sha256','pilot_sha256','parent_artifact_sha256'):verify_hashes(freeze[group])
    verification={'pre_gold_verification':read_json(CONTROL/'pre_gold_verification.json'),
        'frozen_scorer_phase_evidence':read_json(OUTPUT/'phase_evidence.json'),
        'scoring_started':read_json(COMBINED/'scoring_started.json'),
        'all_frozen_prediction_input_prompt_source_and_parent_hashes_still_match':True,
        'case_53_included_as_error':case_rows[52]['A3_status']=='error',
        'all_150_unique_cases_retained':len(case_rows)==len({r['case_ref'] for r in case_rows})==150,
        'same_46_answered_cases_for_all_supplementary_methods':True,
        'eight_separate_process_metric_checks_match':True,'runtime_agent_calls':0,
        'correctness_feedback_to_agents':False,'prediction_prompt_threshold_retry_changes_after_gold':False,
        'semantic_correctness_verified':False,'verified_at':now()}
    write_json(OUTPUT/'combined_scoring_verification.json',verification)
    report(full,all_full,subset_metrics,resource)
    files=[p for p in OUTPUT.rglob('*') if p.is_file() and p.name!='delivery_manifest.json']
    write_json(OUTPUT/'delivery_manifest.json',{'scoring_completed':now(),'combined_output_freeze_sha256':file_hash(COMBINED/'outputs_frozen.json'),
        'new_reporting_source_sha256':read_json(CONTROL/'pre_gold_verification.json')['new_scoring_source_sha256'],
        'runtime_agent_calls':0,'files_sha256':{str(p.relative_to(OUTPUT)):file_hash(p) for p in sorted(files)}})
    print(canonical({'A3_full_150':{k:full[k] for k in scalar},'A3_per_class':full['per_class'],
        'A3_confusion':full['confusion'],'baselines_full':{m:{k:d[k] for k in scalar} for m,d in all_full.items() if m!='A3'},
        'same_46_answered_subset':{m:{k:d[k] for k in scalar} for m,d in subset_metrics.items()},
        'eight_separate_recomputations_agree':True,'resource_use':resource}))


def report(a3,full,subset,resource):
    perclass='\n'.join(f"| {l} | {v['precision']:.4f} | {v['recall']:.4f} | {v['f1']:.4f} | {v['support']} |" for l,v in a3['per_class'].items())
    confusion='\n'.join('| '+l+' | '+' | '.join(str(v[k]) for k in (*LABELS,'abstained','error'))+' |' for l,v in a3['confusion'].items())
    method_table='\n'.join(f"| {m} | {v['correct']}/150 | {v['full_sample_accuracy']:.4f} | {v['full_sample_macro_f1']:.4f} | {v['coverage']:.4f} |" for m,v in full.items())
    subset_table='\n'.join(f"| {m} | {v['correct']}/46 | {v['full_sample_accuracy']:.4f} | {v['full_sample_macro_f1']:.4f} |" for m,v in subset.items())
    text=f'''# Combined frozen final 150-case experiment: Python scoring results

## Scope and verification before gold

Only `runs/final-150-v2-continuation-v1` was scored, incorporating the unchanged
52 original completed cases, documented case-53 technical failure, and 97 later
cases. The original partial run was not scored alone. Before any gold access,
all combined freeze/source/input/pilot/parent hashes passed, exactly 150 unique
case references/order matched the original manifest, and saved outcomes were
46 answered, 103 abstained, one technical error, zero pending. Case 53 remains
an error in the full denominator. Its interrupted A3 was never repeated.

All 450 saved baseline labels were verified before gold against both the frozen
Evidence implementation and an independent explicit rule implementation using
only permitted training data and outcome-free request projections. Global
training majority, eligible exact-item/typed-size majority (minimum 3, global
fallback), and A1 weighted-similarity vote (k=8, minimum 3, global fallback) retain
the fixed small/fit/large tie order and strict historical date eligibility.
Predictions/baselines were already frozen; none was replaced. The identical
46-case answered subset and each method's subset predictions were frozen before
gold, selected only by saved A3 `status == answered`.

Student scoring authorization is recorded separately in
`docs/student_combined_final_scoring_authorization_v1.json`; it does not establish
a professor-approved exception or waive any manual-labelling course requirement.
The recovery-only amendment is a documented post-start execution deviation, not
an inference-policy change selected using gold correctness.

## A3 headline results — all 150 cases retained

- Correct valid predictions / all cases: **{a3['correct']}/150 = {100*a3['full_sample_accuracy']:.2f}%**.
- Correct among the 46 answered cases: **{a3['correct']}/46 = {100*a3['answered_case_accuracy']:.2f}%**.
- Coverage: **46/150 = {100*a3['coverage']:.2f}%**.
- Abstention: **103/150 = {100*a3['abstention_rate']:.2f}%**.
- Technical failure: **1/150 = {100*a3['runtime_failure_rate']:.2f}%** (case 53).
- Full-sample three-class macro F1: **{a3['full_sample_macro_f1']:.6f}**.

Under the frozen policy, precision is TP/(TP+FP), recall TP/(TP+FN), and F1
2TP/(2TP+FP+FN), with zero for undefined denominators. Abstentions/errors count
as missed true classes; they are not dropped and are not a fourth target class.
Macro F1 is the unweighted mean across small, fit and large.

| Class | Precision | Recall | F1 | Support among all 150 |
| --- | ---: | ---: | ---: | ---: |
{perclass}

Confusion rows are protected actual rented-size fit; columns are saved decisions.

| Actual | small | fit | large | abstained | error |
| --- | ---: | ---: | ---: | ---: | ---: |
{confusion}

## Full-sample baselines — same 150 cases

| Method | Correct | Accuracy | Three-class macro F1 | Coverage |
| --- | ---: | ---: | ---: | ---: |
{method_table}

Baseline predictions exist for every case, including A3 abstentions and case 53.
`all_methods_per_class.csv` and `baselines.json` contain class metrics/confusion
tables for each baseline. These use the same protected outcomes and denominator.

## Supplementary paired comparison — same fixed 46 answered cases

| Method | Correct | Accuracy on the same 46 | Three-class macro F1 |
| --- | ---: | ---: | ---: |
{subset_table}

This is conditional on where A3 answered. It is not a new random sample, not a
population-wide performance estimate, and cannot replace full-sample evaluation.
All four methods use exactly the same pre-gold 46 references; no correctness,
class support or baseline success was used to select them. `answered_46/`
contains each method's predictions, selected gold and separate recomputations.

## Recalculation, preservation and resource uncertainty

The unchanged frozen Python scorer was executed as a separate process after
pre-gold verification. The separate `fit_b.recompute` implementation was then
executed in separate Python processes for all eight method/scope pairs. All
scalar metrics, per-class metrics and confusion cells agree within 1e-12.
This is computational agreement, not independent human/semantic validation.
Full agreement records: `separate_recomputation_verification.json/csv` (CSV file
named `separate_recomputation_agreement.csv`).

Resources remain **{resource['known_cumulative_tokens']:,} known tokens + unresolved
consumption of the original interrupted A3/53 call**. Exact total is NULL, not
certified; unknown consumption is not zero. There were
{resource['observed_usage_updates']} observed usage updates and
{resource['reserved_role_attempts']} reserved role attempts across original plus
continuation. Scoring made **zero runtime-agent calls**. No correctness feedback
returned to agents, and no outputs/prompts/thresholds/retry decisions changed
after gold. Original/pilot/frozen prediction hashes were rechecked after scoring.

## Interpretation limits and saved evidence

The target is recorded self-reported fit for the selected rented size, not an
objective best-size recommendation. Exact quote matches establish traceability,
not semantic interpretation, explanation quality or business value. Chronological
new-user/category restrictions define this evaluation population; the result is
not automatically transferable to other users/items/time periods. Abstention,
technical failure and the post-start recovery amendment must remain visible.
Conditional answered-case accuracy should not conceal the unanswered majority.

`case_level_comparisons.csv` contains actual fit, saved A3 status/prediction,
correctness, all baseline predictions/correctness and answered-subset membership
for every original case. `combined_scoring_verification.json` records phase order,
freeze checks and no feedback. `../final-150-combined-scoring-preflight-v1/`
contains baseline rules/traces, the pre-gold subset/freeze and access trace.
`delivery_manifest.json` hashes the English results. Generating code:
`tools/score_combined_final.py`, `tools/combined_baseline_audit.py`, unchanged
`tools/score_final_experiment.py`, `fit_b/score.py`, `fit_b/recompute.py`.
'''
    (OUTPUT/'combined_results_report.md').write_text(text)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['preflight','score']);p.add_argument('--authorize-scoring',action='store_true')
    args=p.parse_args()
    if args.stage=='preflight':preflight()
    else:score(args.authorize_scoring)
