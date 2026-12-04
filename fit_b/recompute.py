"""Second metric implementation. Does not import the main scorer or its metrics."""
import csv
import json
import sys
from pathlib import Path


def recompute(schedule_file, prediction_file, gold_file):
    def read(path):
        with open(path, newline='') as handle:
            rows = list(csv.DictReader(handle))
        result = {r['case_ref']:r for r in rows}
        if len(result)!=len(rows) or '' in result:
            raise ValueError('Duplicate/missing case reference')
        return result
    schedule, pred, gold = read(schedule_file), read(prediction_file), read(gold_file)
    if not schedule or not set(schedule)<=set(gold) or not set(pred)<=set(schedule):
        raise ValueError('Invalid manifest coverage')
    labels = ['small','fit','large']
    pairs = []
    for key in schedule:
        p = pred.get(key, {'status':'error','predicted_fit':''})
        actual = gold[key]['actual_fit']
        if actual not in labels or p['status'] not in ('answered','abstained','error'):
            raise ValueError('Invalid class/status')
        if p['status']=='answered':
            if p['predicted_fit'] not in labels:
                raise ValueError('Invalid answered class')
            outcome = p['predicted_fit']
        else:
            if p['predicted_fit']:
                raise ValueError('Nonanswer has a class')
            outcome = p['status']
        pairs.append((actual,outcome))
    n = len(pairs)
    correct = sum(a==p for a,p in pairs)
    answered = sum(p in labels for _,p in pairs)
    detail = {}
    for label in labels:
        tp = sum(a==label and p==label for a,p in pairs)
        fp = sum(a!=label and p==label for a,p in pairs)
        fn = sum(a==label and p!=label for a,p in pairs)
        detail[label] = {'precision':tp/(tp+fp) if tp+fp else 0.0,'recall':tp/(tp+fn) if tp+fn else 0.0,'f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.0,'support':tp+fn}
    return {'scheduled':n,'correct':correct,'full_sample_accuracy':correct/n,'full_sample_macro_f1':sum(d['f1'] for d in detail.values())/3,'coverage':answered/n,'abstention_rate':sum(p=='abstained' for _,p in pairs)/n,'runtime_failure_rate':sum(p=='error' for _,p in pairs)/n,'answered_case_accuracy':correct/answered if answered else None,'per_class':detail,'confusion':{a:{p:sum(x==a and y==p for x,y in pairs) for p in labels+['abstained','error']} for a in labels}}


if __name__=='__main__':
    if len(sys.argv)!=5:
        raise SystemExit('Usage: python -m fit_b.recompute SCHEDULED.csv PREDICTIONS.csv GOLD.csv OUTPUT.json')
    result=recompute(*sys.argv[1:4])
    Path(sys.argv[4]).write_text(json.dumps(result,indent=2)+'\n')
