import argparse
import json
from .core import prepare


def main():
    p=argparse.ArgumentParser(description='Portable fit workflow v0.2; historical experiment untouched')
    sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('prepare');q.add_argument('--config',required=True);q.add_argument('--input',required=True);q.add_argument('--out',required=True)
    q=sub.add_parser('run');q.add_argument('--prepared',required=True);q.add_argument('--out',required=True)
    q.add_argument('--case-ref');q.add_argument('--split',choices=['validation','test'],default='validation')
    q.add_argument('--backend',choices=['fixture','codex'],default='fixture');q.add_argument('--model')
    q.add_argument('--authorize-inference',action='store_true');q.add_argument('--data-release-reference')
    q=sub.add_parser('score');q.add_argument('--prepared',required=True);q.add_argument('--run',required=True);q.add_argument('--out',required=True)
    a=p.parse_args()
    try:
        if a.command=='prepare': result=prepare(a.config,a.input,a.out)
        elif a.command=='run':
            from .workflow import execute
            result=execute(a.prepared,a.out,a.case_ref,a.split,a.backend,a.model,a.authorize_inference,a.data_release_reference)
        else:
            from .workflow import score
            result=score(a.prepared,a.run,a.out)
        print(json.dumps(result,indent=2))
    except (ValueError,AssertionError,KeyError,FileNotFoundError) as e:
        raise SystemExit('Stopped: '+str(e))


if __name__=='__main__': main()
