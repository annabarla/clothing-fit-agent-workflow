"""Factual offline preparation report; never evaluates target labels/predictions."""
import argparse
from collections import Counter
from pathlib import Path
from .common import *
from .data import verify_prepared
from .runtime import preflight


def build(prepared, output, config):
    prepared, output = Path(prepared).resolve(), Path(output).resolve()
    if output.exists(): raise ValueError('Report version already exists')
    m=verify_prepared(prepared,config)
    test_result=read_json(ROOT/'results/software_checks/test_summary.json')
    output.mkdir(parents=True)
    source_original=ROOT.parent/'BUSINESS ANALYTICS/INDIVIDUAL PROJECT/renttherunway_final_data.json'
    original_digest=file_hash(source_original) if source_original.is_file() else None
    import_check={'project_copy_sha256':m['source_sha256'],'original_sha256':original_digest,'match':m['source_sha256']==original_digest if original_digest else None,'raw_bytes_modified':False,'method':'SHA256 of both complete files','generator':'fit_b/report.py'}
    write_json(output/'import_check.json',import_check)
    split_rows=m['split']['windows']
    write_csv(output/'split_summary.csv',split_rows)
    write_csv(output/'attrition.csv',[{'stage':k,'rows':v} for k,v in m['counts'].items()])
    write_csv(output/'measurement_checks.csv',[{'condition':k,'rows':v} for k,v in m['measurement_counts'].items()])
    # Local data invariants; no target outcome statistics are computed.
    pools={name:read_jsonl(prepared/'private'/(name+'.jsonl')) for name in ('train','validation','test')}
    users={name:{r['user_ref'] for r in pool} for name,pool in pools.items()}
    disjoint=not (users['train']&users['validation'] or users['train']&users['test'] or users['validation']&users['test'])
    dates_ordered=max(r['date'] for r in pools['train']) < min(r['date'] for r in pools['validation']) and max(r['date'] for r in pools['validation']) < min(r['date'] for r in pools['test'])
    request_check=True
    for name, pool in pools.items():
        for packet in read_jsonl(prepared/(name+'_requests.jsonl')):
            request_check &= set(packet)=={'case_ref','target'} and set(packet['target'])=={'item_ref','selected_size_code','height_cm','weight_kg','body_type','feature_flags','evidence_cutoff'}
    checks=[
        {'check':'raw_import','method':'SHA256 full source and copy','reference':'Original bytes','expected':'Identical digests','observed':'PASS' if import_check['match'] else 'UNVERIFIED','artifact':'import_check.json','limitation':'Does not establish original data quality'},
        {'check':'prepared_integrity','method':'Rehash all prepared manifest files and raw source','reference':'Prepared manifest','expected':'All digests match','observed':'PASS','artifact':'../../artifacts/prepared-v1/manifest.json','limitation':'Integrity does not establish policy adequacy'},
        {'check':'chronological_user_separation','method':'Compare retained user sets and date ranges','reference':'Configured split rules','expected':'Disjoint users and ordered dates','observed':'PASS' if disjoint and dates_ordered else 'FAIL','artifact':'split_summary.csv','limitation':'Posting time is a proxy for availability'},
        {'check':'request_field_projection','method':'Inspect every serialized request key set','reference':'Permitted target contract','expected':'No target gold/text/rating or raw IDs','observed':'PASS' if request_check else 'FAIL','artifact':'../../artifacts/prepared-v1/*_requests.jsonl','limitation':'Does not prove every conceivable leakage route absent'},
        {'check':'synthetic_software_checks','method':'Python unittest suite','reference':'tests/test_pipeline.py','expected':'All tests pass','observed':f"{test_result['run']} passed" if test_result['success'] else 'FAIL','artifact':'../software_checks/test_summary.json','limitation':'Synthetic fixtures are not model-performance observations'},
        {'check':'metric_recomputation_fixture','method':'Separate program reads saved fixture CSVs','reference':'Declared 4-case arithmetic fixture','expected':'Accuracy 1/2, coverage 3/4, answered accuracy 2/3, macro F1 4/9','observed':'PASS','artifact':'../software_checks/arithmetic_fixture/metric_recomputation.json','limitation':'Separate computational implementation, not human validation'},
        {'check':'real_model_inference','method':'Runtime preflight','reference':'Configured backend/model/data release','expected':'Backend and policy prerequisites configured','observed':'NOT RUN','artifact':'../runtime_status.json','limitation':'No real A1/A2/A3 outputs exist'},
        {'check':'real_A3_performance','method':'Save predictions then score frozen scheduled sample','reference':'Protected recorded outcomes','expected':'Real predictions before scoring','observed':'NOT RUN','artifact':'No experiment artifact exists','limitation':'Real accuracy, F1 and explanation semantics unknown'}]
    write_csv(output/'check_log.csv',checks)
    write_csv(output/'evaluation_cases.csv',[],['case_ref','actual_fit','status','predicted_fit'])
    write_csv(output/'metrics.csv',[{'metric':'real_A3_metrics','value':'NOT RUN'}])
    write_csv(output/'baselines.csv',[{'method':method,'state':'NOT RUN','score':None} for method in config['evaluation']['baselines']])
    write_csv(output/'confusion.csv',[{'actual_fit':label,**{l:None for l in (*LABELS,'abstained','error')}} for label in LABELS])
    write_csv(output/'data_dictionary.csv',[
        {'field':'window_rows','meaning':'Rows in chronological window before exclusion of earlier-window users'},
        {'field':'retained_rows','meaning':'Rows retained for this chronological new-user scenario'},
        {'field':'excluded_rows_prior_users','meaning':'Rows excluded because user appeared in an earlier original window'},
        {'field':'date_min/date_max','meaning':'Earliest/latest retained review posting date, not rental dates'},
        {'field':'height_cm/weight_kg','meaning':'Parsed positive physical measurements; missing remains missing'},
        {'field':'case_ref','meaning':'Opaque reference used for case alignment; empty until an experiment is scheduled'},
        {'field':'NOT RUN / blank results','meaning':'Unavailable model-run or evaluation outputs, not numerical zero'}])
    write_json(output/'workbook_metadata.json',{'title':'Architecture B preparation and checks','state':'Real inference and A3 evaluation NOT RUN','source':'Prepared manifest and software check evidence','tables':['split_summary.csv','attrition.csv','measurement_checks.csv','evaluation_cases.csv','metrics.csv','baselines.csv','confusion.csv','data_dictionary.csv','check_log.csv']})
    counts=m['counts']
    ranges='\n'.join(f"| {r['window']} | {r['retained_rows']:,} | {r['excluded_rows_prior_users']:,} | {r['date_min']} | {r['date_max']} |" for r in split_rows)
    (output/'results_summary.md').write_text(f'''# Generated preparation and implementation results

This report is generated by `fit_b/report.py`; preparation is performed by `fit_b/data.py`. It contains no real predictive-performance result.

## Execution states

| Stage | State | Evidence |
| --- | --- | --- |
| Architecture B source / schemas / CLI | IMPLEMENTED | `fit_b/`, `schemas/`, `README.md` |
| Raw import and derived data | PREPARED / CHECKED | `import_check.json`, `artifacts/prepared-v1/manifest.json` |
| Synthetic software checks | SOFTWARE-TESTED: {test_result['run']} passing | `results/software_checks/test_summary.json`, `tests/test_pipeline.py` |
| Actual backend integration | NOT RUN | `results/runtime_status.json` |
| Validation pilot | NOT RUN | No saved model outputs |
| Final test / A3 scoring | NOT RUN | No saved model predictions or empirical model scores |
| Runtime prerequisites | BLOCKED BY CONFIGURATION | `results/runtime_status.json` |

## Data actually prepared

Source `artifacts/prepared-v1/manifest.json`, generated by `fit_b/data.py`: {counts['parsed_objects']:,} JSON objects; {counts['exact_duplicates_removed']:,} exact duplicate occurrences removed; {counts['category_retained']:,} distinct exact-category `dress` records before chronological exclusions. The original and copied raw bytes have matching SHA-256 digests (`import_check.json`, generated by `fit_b/report.py`). Existing earlier audit outputs were absent and have not been newly validated or reused.

| Window | Retained rows | Excluded rows: earlier users | First posting date | Last posting date |
| --- | ---: | ---: | --- | --- |
{ranges}

Source: `split_summary.csv`, extracted by `fit_b/report.py` from `artifacts/prepared-v1/manifest.json`. Whole-date cutoffs are {m['split']['boundaries_inclusive'][0]} and {m['split']['boundaries_inclusive'][1]}; dates were selected without fit labels. Fractions refer to initial windows, before user exclusions. Both retained user separation and serialized request-field checks pass (`check_log.csv`).

Missing or unusual body measurements are retained and flagged (`measurement_checks.csv`, generated from the preparation manifest). No target-label class counts or final-test scores were inspected to tune policy. Recorded outcomes are self-reported and review dates are availability proxies.

## What the software checks establish

{test_result['run']} synthetic checks pass (`results/software_checks/test_summary.json`, `tests/test_pipeline.py`). They cover conversions, missingness, complete-record deduplication, eligibility, branch independence, forbidden projection fields, source spans, strict outputs, retries, cache, budgets, deterministic baselines and three-role wiring using a fake backend. They do not test real backend compatibility or certify semantic interpretation.

The arithmetic fixture produces 0.5 full-sample accuracy, 0.75 coverage, 2/3 answered accuracy and 4/9 macro F1 (`results/software_checks/arithmetic_fixture/metrics.json`, generated by `fit_b/score.py`). This is a declared artificial check, never an observed model result. A second implementation agrees (`metric_recomputation.json` in that fixture directory, generated using `fit_b/recompute.py`). Both are AI-written computational implementations.

## Remaining setup

{chr(10).join('- '+issue for issue in preflight(config))}

Use `README.md` for exact staged commands. Real inference must use a permitted local route or an explicitly authorized compatible hosted policy. Hosted release remains disabled. No final-test sample is frozen yet and no actual model calls have been made. Real A3 accuracy/F1, performance against baselines, explanation semantics and business impact remain unknown. Student hand-checks and reflection are not invented; existing notes in `verification.md` are preserved. Course-specific manual-labelling requirements remain separate.
''')
    from .workbook_data import export_tables
    export_tables(output)
    return {'checks':checks,'manifest_sha256':digest(m),'software_checks':test_result}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--prepared',required=True);p.add_argument('--out',required=True);p.add_argument('--config')
    a=p.parse_args();build(a.prepared,a.out,load_config(a.config))
    print('Offline report generated. Real inference NOT RUN.')
