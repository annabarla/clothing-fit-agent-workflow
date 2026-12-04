import argparse
import sys
import unittest
from pathlib import Path
from .common import *


def main():
    parser = argparse.ArgumentParser(description='Architecture B: separate roles and deterministic A3 verification')
    parser.add_argument('--config', type=Path)
    sub = parser.add_subparsers(dest='command', required=True)
    prepare_p = sub.add_parser('prepare'); prepare_p.add_argument('--out', required=True, type=Path); prepare_p.add_argument('--reference-key', type=Path)
    sub.add_parser('preflight')
    sub.add_parser('software-check')
    for stage in ('pilot','predict'):
        p=sub.add_parser(stage);p.add_argument('--prepared',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
        if stage=='predict': p.add_argument('--pilot-run',required=True,type=Path)
    p=sub.add_parser('score');p.add_argument('--prepared',required=True,type=Path);p.add_argument('--run',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    config=load_config(args.config)
    if args.command=='prepare':
        from .data import prepare
        m=prepare(config,args.out,args.reference_key)
        print(canonical({'state':'PREPARED','counts':m['counts'],'split':m['split']}))
    elif args.command=='preflight':
        from .runtime import preflight
        issues=preflight(config)
        status={'state':'NOT RUN' if issues else 'READY','requirements':issues,'model_calls':0}
        print(canonical(status))
        write_json(ROOT/'results/runtime_status.json',status)
    elif args.command=='software-check':
        suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
        result=unittest.TextTestRunner(verbosity=2).run(suite)
        write_json(ROOT/'results/software_checks/test_summary.json', {'state':'SOFTWARE-TESTED','synthetic_fixtures_only':True,'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'success':result.wasSuccessful(),'model_calls':0,'timestamp':now()})
        if not result.wasSuccessful(): sys.exit(1)
    elif args.command in ('pilot','predict'):
        from .runtime import run
        print(canonical(run(config,args.prepared,args.out,args.command,getattr(args,'pilot_run',None))))
    else:
        from .data import verify_prepared
        from .score import score_files
        m=verify_prepared(args.prepared,config)
        run_dir=args.run.resolve()
        freeze=read_json(run_dir/'freeze.json')
        if freeze['config_sha256']!=digest(config) or freeze['prepared_sha256']!=digest(m):
            raise ValueError('Run/preparation/configuration mismatch')
        if freeze['stage'] not in ('pilot','predict'): raise ValueError('Unknown experiment stage')
        split='validation' if freeze['stage']=='pilot' else 'test'
        print(canonical(score_files(run_dir/'scheduled.csv',run_dir/'predictions.csv',args.prepared.resolve()/'private'/(split+'_gold.csv'),args.out,run_dir/'baselines.csv',run_dir/'predictions.jsonl')))


if __name__=='__main__':
    try:
        main()
    except (ValueError,FileNotFoundError,AssertionError) as exc:
        raise SystemExit(str(exc))
    except Exception as exc:
        from .runtime import RuntimeFailure
        if isinstance(exc,RuntimeFailure): raise SystemExit(str(exc))
        raise
