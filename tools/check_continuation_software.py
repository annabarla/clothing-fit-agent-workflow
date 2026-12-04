"""Software-only continuation tests; no provider process, network or gold."""
import io
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fit_b.common import write_json,file_hash


def main():
    out=ROOT/'results/final-continuation-preparation-v1';out.mkdir(exist_ok=True)
    suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern='test_final_continuation.py')
    def guard(event,args):
        if event in ('subprocess.Popen','os.system') or event.startswith('socket.'):raise PermissionError('Software-only checks: no CLI/provider process or network')
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=str(args[0])
            if p.endswith('/private/test_gold.csv') or p.endswith('/private/test.jsonl') or '/data/raw/' in p:raise PermissionError('No actual held-out labels/raw in software tests')
    sys.addaudithook(guard)
    stream=io.StringIO();r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (out/'software_checks.txt').write_text(stream.getvalue());print(stream.getvalue())
    sources=list((ROOT/'fit_b_continuation').glob('*.py'))+[ROOT/p for p in
        ['tools/final_continuation.py','tools/check_continuation_software.py','tests/test_final_continuation.py',
         'docs/student_final_recovery_amendment_v1.json','docs/final_recovery_continuation_protocol_v1.md']]
    write_json(out/'software_checks.json',{'passed':r.wasSuccessful(),'tests_run':r.testsRun,'failures':len(r.failures),
        'errors':len(r.errors),'external_model_calls':0,'gold_read':False,'synthetic_only':True,
        'tested_source_sha256':{str(p):file_hash(p) for p in sources}})
    if not r.wasSuccessful():raise SystemExit(1)


if __name__=='__main__':main()
