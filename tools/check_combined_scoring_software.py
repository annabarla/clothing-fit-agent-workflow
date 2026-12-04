"""Synthetic scoring checks; never opens real test gold or starts a provider."""
import io
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fit_b.common import write_json,file_hash


def main():
    out=ROOT/'results/final-150-combined-scoring-software-v1'
    if out.exists():raise ValueError('Software-check version exists')
    out.mkdir()
    suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern='test_combined_scoring.py')
    def guard(event,args):
        if event in ('subprocess.Popen','os.system') or event.startswith('socket.'):raise PermissionError('Synthetic software checks only')
        if event=='open' and isinstance(args[0],(str,bytes)):
            p=str(Path(args[0]).resolve())
            if p.endswith('/artifacts/prepared-v1/private/test_gold.csv') or p.endswith('/private/test.jsonl') or '/data/raw/' in p:raise PermissionError('No actual final gold/raw in software checks')
    sys.addaudithook(guard)
    text=io.StringIO();r=unittest.TextTestRunner(stream=text,verbosity=2).run(suite)
    (out/'software_checks.txt').write_text(text.getvalue());print(text.getvalue())
    sources=[ROOT/p for p in ['tools/score_combined_final.py','tools/combined_baseline_audit.py','tests/test_combined_scoring.py',
        'tools/check_combined_scoring_software.py','docs/student_combined_final_scoring_authorization_v1.json']]
    write_json(out/'software_checks.json',{'passed':r.wasSuccessful(),'tests_run':r.testsRun,'failures':len(r.failures),
        'errors':len(r.errors),'runtime_model_calls':0,'actual_final_gold_read':False,
        'source_sha256':{str(p):file_hash(p) for p in sources}})
    if not r.wasSuccessful():raise SystemExit(1)


if __name__=='__main__':main()
