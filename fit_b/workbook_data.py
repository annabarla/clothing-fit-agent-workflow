"""Typed JSON intermediates for the bundled Artifact Tool workbook builder."""
import argparse
from pathlib import Path
from .common import *


def export_tables(directory):
    directory=Path(directory).resolve()
    mapping={'Summary':'split_summary.csv','Attrition':'attrition.csv','Measurements':'measurement_checks.csv','Cases':'scored_cases.csv' if (directory/'scored_cases.csv').exists() else 'evaluation_cases.csv','Metrics':'metrics.csv','Baselines':'baselines.csv','Confusion':'confusion.csv','Dictionary':'data_dictionary.csv','Checks':'check_log.csv'}
    numbers={'rows','window_rows','retained_rows','excluded_rows_prior_users','excluded_users','small','fit','large','abstained','error','count','support','precision','recall','f1'}
    result={}
    for name,file in mapping.items():
        path=directory/file
        if not path.exists():continue
        rows=read_csv(path)
        with path.open(newline='') as f:
            import csv
            headers=next(csv.reader(f))
        matrix=[headers]
        for row in rows:
            values=[]
            for k in headers:
                value=row[k]
                if k in numbers or (name=='Metrics' and k=='value'):
                    try:value=float(value) if '.' in value else int(value)
                    except (ValueError,TypeError):pass
                values.append(None if value=='' else value)
            matrix.append(values)
        result[name]={'source':file,'values':matrix}
    write_json(directory/'workbook_data.json',result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('directory');a=p.parse_args();export_tables(a.directory)
