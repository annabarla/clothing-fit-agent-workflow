"""Separate deterministic post-freeze verifier and factual diagnostic report.

No Codex backend/runner is imported. Gold is opened only after all six saved
outputs and baseline predictions are checked against their freeze receipt.
"""
import argparse
from collections import Counter
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fit_b.common import *
from fit_b.score import score_files,compare_numbers


def verify_output_freeze(run_dir):
    run_dir=Path(run_dir).resolve()
    receipt=read_json(run_dir/'outputs_frozen.json')
    if receipt.get('phase')!='ALL_SIX_OUTPUTS_FROZEN_BEFORE_GOLD_SCORING' or receipt.get('scheduled_cases')!=6 or receipt.get('no_further_model_calls') is not True:
        raise ValueError('All six model outputs must be frozen before gold scoring')
    for path,sha in receipt['files_sha256'].items():
        if file_hash(path)!=sha:raise ValueError('Frozen output/input changed: '+path)
    manifest=read_json(run_dir/'freeze.json')
    for path,sha in manifest['previous_case_sha256'].items():
        if file_hash(path)!=sha:raise ValueError('Previous case or authorization changed')
    schedule=read_csv(run_dir/'scheduled.csv');pred=read_jsonl(run_dir/'predictions.jsonl')
    if len(schedule)!=6 or len(pred)!=6 or len({r['case_ref'] for r in pred})!=6 or {r['case_ref'] for r in schedule}!={r['case_ref'] for r in pred}:
        raise ValueError('Scoring must retain all six scheduled cases')
    return receipt,manifest


def score(run_dir,prepared,output):
    run_dir=Path(run_dir).resolve();prepared=Path(prepared).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Scoring version exists; choose a new --out')
    receipt,freeze=verify_output_freeze(run_dir)
    manifest=read_json(prepared/'manifest.json')
    if file_hash(prepared/'manifest.json')!=freeze['prepared_manifest_sha256']:raise ValueError('Prepared manifest changed')
    # The phase marker is durable before any gold file is opened, even for hashing.
    if (run_dir/'scoring_started.json').exists():raise ValueError('Scoring was already started; do not overwrite original score version')
    write_json(run_dir/'scoring_started.json',{'phase':'SCORING_AFTER_ALL_OUTPUTS_FROZEN','started_at':now(),'outputs_frozen_sha256':file_hash(run_dir/'outputs_frozen.json'),'model_calls_allowed':False})
    gold=prepared/'private/validation_gold.csv'
    if file_hash(gold)!=manifest['files']['private/validation_gold.csv']:raise ValueError('Validation gold digest mismatch')
    result=score_files(run_dir/'scheduled.csv',run_dir/'predictions.csv',gold,output,run_dir/'baselines.csv',run_dir/'predictions.jsonl')
    # Execute the second implementation as a separate program over saved selected CSVs.
    command=[sys.executable,'-m','fit_b.recompute',str(output/'scheduled.csv'),str(output/'predictions.csv'),str(output/'gold.csv'),str(output/'recomputed_separate_process.json')]
    child=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=30)
    if child.returncode:raise ValueError('Separate recomputation program failed')
    if not compare_numbers(result,read_json(output/'recomputed_separate_process.json')):raise ValueError('Separate metric implementation mismatch')
    write_json(output/'scoring_phase_evidence.json',{'gold_opened_only_after_output_freeze':True,'all_six_cases_retained':True,'output_freeze_timestamp':receipt['frozen_at'],'scoring_started':read_json(run_dir/'scoring_started.json'),'separate_recompute_process_succeeded':True,'correctness_feedback_to_agents':False,'runtime_contexts_closed_before_scoring':True,'population_performance_estimate':False})
    generate_report(run_dir,output,result)
    write_json(run_dir/'scoring_completed.json',{'completed_at':now(),'score_directory':str(output),'metrics_sha256':file_hash(output/'metrics.json'),'model_calls_after_scoring':0})
    # Recheck every originally frozen file after scoring; only phase markers were added.
    verify_output_freeze(run_dir)
    print(canonical({'scheduled':6,'A3_metrics':{k:v for k,v in result.items() if k not in ('per_class','confusion')},'separate_recomputation_matches':True}))


def generate_report(run_dir,output,metrics):
    scheduled=read_csv(run_dir/'scheduled.csv');predictions={r['case_ref']:r for r in read_jsonl(run_dir/'predictions.jsonl')}
    scored={r['case_ref']:r for r in read_csv(output/'scored_cases.csv')}
    case_rows=[];usage_rows=[];mechanical=[];role_failures=Counter();span_count=0;valid_a2_reviews=0;models=set();contexts=[]
    for number,schedule in enumerate(scheduled,1):
        ref=schedule['case_ref'];case_dir=run_dir/'cases'/ref;prediction=predictions[ref];gold=scored[ref]
        row={'case_number':number,'case_ref':ref,'diagnostic_stratum':schedule['diagnostic_stratum'],'actual_fit':gold['actual_fit'],'A3_status':prediction['status'],'A3_predicted_fit':prediction.get('predicted_fit'),'A3_correct':prediction['status']=='answered' and prediction.get('predicted_fit')==gold['actual_fit'],'error_category':prediction.get('error_category','')}
        for role in ('A1','A2','A3'):
            path=case_dir/'private'/(ref+'_'+role+'_output.json')
            valid=read_json(path) if path.exists() else None
            status=valid['status'] if valid else 'blocked_input' if prediction.get('error_category')=='blocked_input' else 'unavailable_or_runtime_error'
            row[role+'_validated_status']=status
            if not valid:role_failures[role]+=1
            invalid=list((case_dir/'private').glob(ref+'_'+role+'_invalid_*.json'))
            mechanical.append({'case_ref':ref,'role':role,'validated_output_saved':bool(valid),'invalid_schema_reference_attempts':len(invalid),'mechanical_check':'Existing JSON schema and case/bundle/reference checks; A1 exact facts; A2 exact Python quote offsets; A3 source/abstention consistency','semantic_verification':'NOT PERFORMED by these checks'})
            if role=='A2' and valid:
                valid_a2_reviews+=len(valid['review_signals']);span_count+=sum(len(s['spans']) for s in valid['review_signals'])
            for metadata_path in sorted((case_dir/'private').glob(ref+'_'+role+'_native_*_metadata.json')):
                m=read_json(metadata_path);u=m.get('usage_total',{})
                if m.get('model_id'):models.add(m['model_id'])
                if m.get('context_id'):contexts.append(m['context_id'])
                usage_rows.append({'case_ref':ref,'role':role,'repair':m.get('repair'),'model':m.get('model_id'),'auth':m.get('auth_type'),'context_ref':m.get('context_id'),'tool_releases':m.get('tool_releases'),'input_tokens':u.get('inputTokens'),'output_tokens':u.get('outputTokens'),'total_tokens':u.get('totalTokens'),'failure':m.get('failure'),'usage_available':m.get('usage_available'),'artifact':str(metadata_path.relative_to(ROOT))})
        row['branch_failures']=prediction.get('branch_failures',{})
        case_rows.append(row)
    write_csv(output/'diagnostic_case_results.csv',case_rows)
    write_csv(output/'usage_by_role_attempt.csv',usage_rows)
    write_csv(output/'mechanical_source_checks.csv',mechanical)
    stage=read_json(run_dir/'stage_usage.json')
    observed=sum(u['total_tokens'] or 0 for u in usage_rows)
    if observed!=stage['observed_total_tokens']:raise ValueError('Stage usage disagrees with role metadata')
    if len(contexts)!=len(set(contexts)):raise ValueError('Role contexts were reused')
    baselines=read_json(output/'baselines.json')
    comparison=[{'method':'A3',**{k:metrics[k] for k in ('scheduled','correct','full_sample_accuracy','full_sample_macro_f1','coverage','abstention_rate','runtime_failure_rate','answered_case_accuracy')}}]
    comparison += [{'method':method,**{k:m[k] for k in ('scheduled','correct','full_sample_accuracy','full_sample_macro_f1','coverage','abstention_rate','runtime_failure_rate','answered_case_accuracy')}} for method,m in baselines.items()]
    write_csv(output/'method_comparison.csv',comparison)
    write_json(output/'semantic_check_status.json',{'semantic_verification_of_A2_interpretation':'NOT_PERFORMED','human_review_of_explanations':'NOT_PERFORMED','mechanically_validated_A2_reviews':valid_a2_reviews,'mechanically_matched_quote_spans':span_count,'what_source_matching_establishes':'Quote text occurs at the stated Python character offsets in the exact minimized source supplied','what_it_does_not_establish':'Correct fit direction, preserved negation/size context, applicability or causal attribution of an incorrect A3 answer','upstream_attribution':'Errors may arise in retrieval, text minimization, A2 interpretation, evidence sparsity or A3 synthesis; do not attribute exclusively to A3'})
    summary={'diagnostic_cases':6,'stratum_counts':dict(Counter(r['diagnostic_stratum'] for r in case_rows)),'A3_answered':sum(r['A3_status']=='answered' for r in case_rows),'A3_abstained':sum(r['A3_status']=='abstained' for r in case_rows),'A3_errors_or_blocked':sum(r['A3_status']=='error' for r in case_rows),'blocked_inputs':sum(predictions[r['case_ref']].get('error_category')=='blocked_input' for r in case_rows),'unavailable_role_outputs':dict(role_failures),'cases_with_upstream_branch_failure':sum(bool(r['branch_failures']) for r in case_rows),'observed_tokens':observed,'reserved_role_attempts':stage['reserved_role_attempts'],'observed_usage_updates':stage['observed_usage_updates'],'unique_contexts':len(contexts),'models':sorted(models),'A2_validated_reviews':valid_a2_reviews,'A2_matched_spans':span_count,'semantic_checks_performed':False,'previous_case_preserved':True,'test_cases':0,'student_authorization_only':True,'professor_exception_established':False,'generalizable_population_performance_estimate':False}
    write_json(output/'diagnostic_summary.json',summary)
    cases_table='\n'.join(f"| {r['case_number']} | {r['diagnostic_stratum']} | {r['A3_predicted_fit'] or r['A3_status']} | {r['actual_fit']} | {r['A1_validated_status']} | {r['A2_validated_status']} |" for r in case_rows)
    comparison_table='\n'.join(f"| {r['method']} | {r['correct']}/{r['scheduled']} | {r['full_sample_accuracy']:.4f} | {r['full_sample_macro_f1']:.4f} | {r['coverage']:.4f} |" for r in comparison)
    (output/'diagnostic_report.md').write_text(f'''# Six additional validation cases: diagnostic pilot results

## Scope and authority

Exactly six additional validation cases were selected, four from the both-retrieval group and two from A2-text-availability-only, using fixed seed 20261125 and sampling without replacement within sorted opaque-reference strata. Selection used the saved label-free coverage audit, never gold. The earlier executed case and its consumed authorization remain unchanged. This is student authorization (`docs/student_diagnostic_six_authorization.json`), not evidence of a professor-approved course exception. The 150-case final test remains **NOT RUN and NOT AUTHORIZED**.

This is an evidence-enriched **diagnostic sample**, not a random population-performance estimate. The results below do not estimate overall validation/test accuracy, demonstrate business impact or waive any manual-labelling course requirement.

## Actual outcomes

| Case | Retrieval stratum | A3 prediction / status | Recorded gold | A1 validated status | A2 validated status |
| --- | --- | --- | --- | --- | --- |
{cases_table}

All six scheduled cases are retained, including abstentions, errors and blocked inputs. A3 answered {summary['A3_answered']}, abstained on {summary['A3_abstained']} and had {summary['A3_errors_or_blocked']} runtime/blocked errors. Blocked inputs: {summary['blocked_inputs']}; cases with an upstream branch failure: {summary['cases_with_upstream_branch_failure']}. Unavailable validated role outputs: {dict(role_failures)}. Source: `diagnostic_case_results.csv`, generated by `tools/score_codex_diagnostic_pilot.py` from frozen `predictions.jsonl` and the separate verifier's saved selected gold CSV.

## Same-manifest baseline comparison

| Method | Correct / all scheduled | Full-sample accuracy | Three-label macro F1 | Coverage |
| --- | ---: | ---: | ---: | ---: |
{comparison_table}

Source: `metrics.json`, `baselines.json` and `method_comparison.csv`, generated using `fit_b/score.py`. Every method is scored on all six scheduled cases. Abstention/error contributes a missed true class in full-sample metrics. Answered-case accuracy is recorded separately and is null if no cases are answered. Training-only baselines are global majority, eligible exact-item/exact-size majority (minimum 3, global fallback), and A1 similarity-weighted vote (global fallback if unusable), using the unchanged small/fit/large tie order. Baseline predictions were saved before inference/gold scoring. Per-class precision/recall/F1/support, confusion columns including abstained/error and error categories are in `per_class.csv`, `confusion.csv` and `case_error_log.csv`.

## Freeze, isolation and usage

All six outputs, case failures, permitted inputs, prompts, configuration, baselines and logs were saved and hash-frozen in the run's `outputs_frozen.json` before the separate scoring program opened validation gold. All original frozen hashes were rechecked after scoring. No correctness feedback was supplied to any role, no cases were replaced and no output was rerun after scoring. Evidence: `scoring_phase_evidence.json`, the run's freeze receipts and separate process metric recomputation (`recomputed_separate_process.json`). The second computational implementation agrees; it is not independent human validation.

Models: {sorted(models)} using existing ChatGPT sign-in, no API-key billing fallback. Distinct native contexts: {len(contexts)}; reserved role attempts including repairs: {stage['reserved_role_attempts']} of maximum 36; observed usage updates: {stage['observed_usage_updates']}; observed total tokens: **{observed:,}**. Source: `usage_by_role_attempt.csv`, run `stage_usage.json` and each restricted native metadata file. The existing per-case six-turn, bounded evidence-tool, payload, timeout, privacy and schema-repair controls were retained. Server per-request tokens/internal request counts remain observed after responses, not guaranteed hard pre-request caps; no unsupported sampling or token guarantees are claimed.

## Mechanical traceability versus semantics

Successful JSON/reference checks and {span_count} exact source-span matches across {valid_a2_reviews} validated A2 review records establish structure, traceability and substring identity in the **minimized supplied text**. They do not establish that fit direction, negation, size context or applicability were interpreted correctly. No human semantic/explanation check or fourth model judge was performed. Source: `mechanical_source_checks.csv` and `semantic_check_status.json`.

Available review text did not automatically make A2 usable; the unchanged validator computes explicit applicable selected-size signal counts from its validated output. Conservative de-identification may remove useful words/numerals and alter context. A wrong A3 prediction can reflect retrieval, missingness, redaction, A2 interpretation and/or A3 synthesis. Do not attribute an error exclusively to A3 reasoning. The recorded target is self-reported fit for the rented size, not objectively ideal fit or an alternative-size recommendation.

## Interpretation limits

Six deliberately stratified evidence-available cases, with potentially tiny or absent class supports, cannot support population performance or superiority claims. Baseline differences here describe these six cases only. Mechanical checks do not prove semantic correctness, formal anonymity or business value. The previous single-case result is separate and has not been replaced, pooled into this diagnostic denominator, rerun or modified. No final-test sample was created.

Generating programs: `tools/run_codex_diagnostic_pilot.py` for selection/inference/freezing; `tools/score_codex_diagnostic_pilot.py`, `fit_b/score.py` and `fit_b/recompute.py` for post-freeze verification/reporting. Exact frozen source and prompts are in the run's restricted `private/frozen_sources/` directory.
''')


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--prepared',type=Path,default=ROOT/'artifacts/prepared-v1');p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    score(a.run,a.prepared,a.out)


if __name__=='__main__':main()
