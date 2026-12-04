"""Deterministic full-manifest scorer. No role calls are made here."""
from collections import Counter
from pathlib import Path
from .common import *


def index_unique(rows, name):
    result = {}
    for row in rows:
        ref = row['case_ref']
        if not ref or ref in result:
            raise ValueError(name + ': missing or duplicate case_ref')
        result[ref] = row
    return result


def join_cases(scheduled, predictions, gold):
    schedule = index_unique(scheduled, 'scheduled')
    if not schedule:
        raise ValueError('Cannot score an empty scheduled manifest')
    pred = index_unique(predictions, 'predictions')
    truth = index_unique(gold, 'gold')
    if set(pred) - set(schedule):
        raise ValueError('Predictions contain unscheduled cases')
    if not set(schedule) <= set(truth):
        raise ValueError('Gold coverage missing scheduled cases')
    rows = []
    for ref in schedule:
        p = pred.get(ref, {'case_ref': ref, 'status': 'error', 'predicted_fit': None, 'error_category': 'missing_saved_prediction'})
        actual = truth[ref]['actual_fit']
        if actual not in LABELS:
            raise ValueError('Invalid gold fit label')
        status, label = p.get('status'), p.get('predicted_fit') or None
        if status not in ('answered', 'abstained', 'error'):
            raise ValueError('Invalid prediction status')
        if (status == 'answered' and label not in LABELS) or (status != 'answered' and label is not None):
            raise ValueError('Prediction status/label contradiction')
        rows.append(p | {'case_ref': ref, 'actual_fit': actual, 'status': status, 'predicted_fit': label})
    return rows, {'scheduled': len(schedule), 'saved_predictions': len(pred), 'missing_predictions_counted_as_error': len(set(schedule)-set(pred)), 'gold_covered': len(schedule)}


def metrics(rows):
    n = len(rows)
    if not n:
        raise ValueError('Empty scheduled sample')
    table = {l: {p: 0 for p in (*LABELS, 'abstained', 'error')} for l in LABELS}
    for r in rows:
        column = r['predicted_fit'] if r['status'] == 'answered' else r['status']
        table[r['actual_fit']][column] += 1
    per_class = {}
    for l in LABELS:
        tp = table[l][l]
        actual = sum(table[l].values())
        predicted = sum(table[a][l] for a in LABELS)
        precision = tp / predicted if predicted else 0.0
        recall = tp / actual if actual else 0.0
        per_class[l] = {'precision': precision, 'recall': recall, 'f1': 2*tp/(actual+predicted) if actual+predicted else 0.0, 'support': actual}
    correct = sum(table[l][l] for l in LABELS)
    answered = sum(r['status'] == 'answered' for r in rows)
    return {'scheduled': n, 'correct': correct, 'full_sample_accuracy': correct/n, 'full_sample_macro_f1': sum(p['f1'] for p in per_class.values())/3, 'coverage': answered/n, 'abstention_rate': sum(r['status']=='abstained' for r in rows)/n, 'runtime_failure_rate': sum(r['status']=='error' for r in rows)/n, 'answered_case_accuracy': correct/answered if answered else None, 'per_class': per_class, 'confusion': table}


def error_categories(row):
    actual, predicted = row['actual_fit'], row['predicted_fit']
    categories = []
    if row['status'] == 'error':
        categories.append('runtime_error')
    elif row['status'] == 'abstained':
        categories.append('abstention')
    if actual != predicted:
        if predicted == 'small': categories.append('false_small')
        if actual == 'small': categories.append('missed_small')
        if predicted == 'large': categories.append('false_large')
        if actual == 'large': categories.append('missed_large')
    if 'reference' in row.get('error_category', ''):
        categories.append('invalid_references')
    return categories


def score_files(scheduled_path, predictions_path, gold_path, output, baseline_path=None, diagnostics_path=None):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Score version exists; choose a new --out')
    scheduled, predictions, gold = read_csv(scheduled_path), read_csv(predictions_path), read_csv(gold_path)
    rows, coverage = join_cases(scheduled, predictions, gold)
    if diagnostics_path:
        details = index_unique(read_jsonl(diagnostics_path), 'diagnostics')
        rows = [details.get(r['case_ref'], {}) | r for r in rows]
    result = metrics(rows)
    output.mkdir(parents=True)
    write_json(output/'metrics.json', result)
    write_json(output/'coverage_assertions.json', coverage)
    fields = ['case_ref','actual_fit','status','predicted_fit']
    write_csv(output/'scored_cases.csv', [{k:r[k] for k in fields} for r in rows], fields)
    write_csv(output/'gold.csv', [{'case_ref':r['case_ref'],'actual_fit':r['actual_fit']} for r in rows])
    write_csv(output/'predictions.csv', [{k:r[k] for k in ('case_ref','status','predicted_fit')} for r in rows])
    write_csv(output/'scheduled.csv', scheduled)
    write_csv(output/'metrics.csv', [{'metric':k,'value':v} for k,v in result.items() if not isinstance(v,dict)])
    write_csv(output/'per_class.csv', [{'label':l}|v for l,v in result['per_class'].items()])
    write_csv(output/'confusion.csv', [{'actual_fit':l}|v for l,v in result['confusion'].items()])
    errors = []
    for r in rows:
        errors.append({k:r.get(k) for k in ('case_ref','actual_fit','status','predicted_fit','A1_bundle_ref','A2_bundle_ref','manifest_sha256','branch_failures','evidence_refs')} | {'categories':error_categories(r)})
    write_csv(output/'case_error_log.csv', errors)
    write_csv(output/'error_categories.csv', [{'category':k,'count':v} for k,v in Counter(c for r in rows for c in error_categories(r)).items()], ['category','count'])
    baseline_results, baseline_predictions = {}, []
    if baseline_path:
        baseline = index_unique(read_csv(baseline_path), 'baselines')
        if set(baseline) != {r['case_ref'] for r in rows}:
            raise ValueError('Baseline coverage differs from complete scheduled manifest')
        for method in ('training_majority','eligible_item_size_majority','similarity_only_weighted_vote'):
            pred = [{'case_ref':r['case_ref'],'status':'answered','predicted_fit':baseline[r['case_ref']][method]} for r in rows]
            joined, _ = join_cases(scheduled, pred, gold)
            baseline_results[method] = metrics(joined)
            baseline_predictions += [{'method':method}|p for p in pred]
    write_json(output/'baselines.json', baseline_results)
    write_csv(output/'baselines.csv', baseline_predictions, ['method','case_ref','status','predicted_fit'])
    write_json(output/'provenance.json', {'created_at':now(),'inputs':{str(Path(p).resolve()):file_hash(p) for p in (scheduled_path,predictions_path,gold_path) + ((baseline_path,) if baseline_path else ())}, 'scorer':file_hash(Path(__file__)), 'states':'Saved predictions scored after inference; no feedback to roles'})
    write_csv(output/'data_dictionary.csv', [
        {'field':'case_ref','meaning':'Opaque local case reference; join key'},
        {'field':'actual_fit','meaning':'Protected recorded self-reported outcome for rented size'},
        {'field':'status','meaning':'answered, abstained, error; missing predictions become error'},
        {'field':'predicted_fit','meaning':'small, fit, large; empty for abstention/error'},
        {'field':'full_sample_accuracy','meaning':'Correct valid labels / all scheduled cases'},
        {'field':'full_sample_macro_f1','meaning':'Mean F1 over small/fit/large; abstention/error contribute false negatives'},
        {'field':'coverage','meaning':'Answered / all scheduled cases'},
        {'field':'answered_case_accuracy','meaning':'Correct / answered; null when no answers'},
        {'field':'categories','meaning':'Overlapping diagnostic categories; upstream failures may contribute'}])
    # Independent implementation reads saved CSVs and does not import metrics().
    from .recompute import recompute
    check = recompute(output/'scheduled.csv', output/'predictions.csv', output/'gold.csv')
    matches = compare_numbers(result, check)
    baseline_checks = {}
    for method, expected in baseline_results.items():
        p = output/(method+'_predictions.csv')
        write_csv(p, [{k:r[k] for k in ('case_ref','status','predicted_fit')} for r in baseline_predictions if r['method']==method])
        baseline_checks[method] = compare_numbers(expected, recompute(output/'scheduled.csv',p,output/'gold.csv'))
    write_json(output/'metric_recomputation.json', {'matches':matches,'baseline_matches':baseline_checks,'result':check,'limitation':'Separate computational implementation, not independent human validation'})
    write_csv(output/'check_log.csv', [{'check':'metric_recomputation','method':'Separate program over saved CSVs','reference':'metrics.json and recompute.py','expected':'Exact counts and rates within 1e-12','observed':'PASS' if matches and all(baseline_checks.values()) else 'FAIL','artifact':'metric_recomputation.json','limitation':'Both implementations are AI-written; shared design errors remain possible'}])
    if not matches or not all(baseline_checks.values()):
        raise ValueError('Metric recomputation mismatch; inspect saved artifacts')
    (output/'results_summary.md').write_text(f'# Generated scoring summary\n\nSource: `metrics.json`, generated by `fit_b/score.py`.\n\nScheduled: {result["scheduled"]}. Full-sample accuracy: {result["full_sample_accuracy"]:.6f}; macro F1: {result["full_sample_macro_f1"]:.6f}; coverage: {result["coverage"]:.6f}.\n\nSee `baselines.json` for same-sample references and `case_error_log.csv` for diagnostics. Correctness errors may originate in upstream evidence. Outcome scoring does not certify explanation semantics or business impact. Separate recomputation agrees (`metric_recomputation.json`).\n')
    from .workbook_data import export_tables
    export_tables(output)
    return result


def compare_numbers(a,b):
    if isinstance(a,dict):
        return isinstance(b,dict) and set(a)==set(b) and all(compare_numbers(a[k],b[k]) for k in a)
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):
        return abs(a-b)<1e-12
    return a==b
