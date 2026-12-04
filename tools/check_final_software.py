"""Run only synthetic offline final-runner checks; prohibit process/network use."""
from pathlib import Path
import io
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import write_json, file_hash


def main():
    control = ROOT / 'results/final-experiment-preparation-v1'
    control.mkdir(exist_ok=True)
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'), pattern='test_final_experiment.py')
    def offline(event, args):
        if event in ('subprocess.Popen', 'os.system') or event.startswith('socket.'):
            raise PermissionError('Software checks must not instantiate a CLI/provider/model')
        if event == 'open' and isinstance(args[0], (str, bytes)):
            path = str(args[0])
            if path.endswith('/artifacts/prepared-v1/private/test_gold.csv') or path.endswith('/artifacts/prepared-v1/private/test.jsonl'):
                raise PermissionError('Never inspect actual final labels in software checks')
    sys.addaudithook(offline)
    stream = io.StringIO(); result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    (control / 'software_checks.txt').write_text(stream.getvalue()); print(stream.getvalue())
    sources = list((ROOT / 'fit_b_final').glob('*.py')) + [ROOT / p for p in (
        'tools/final_experiment.py', 'tools/score_final_experiment.py', 'tools/check_final_software.py',
        'tests/test_final_experiment.py', 'config/project_B.final-150-v1.json', 'docs/final_150_protocol.md')]
    write_json(control / 'software_checks.json', {'passed': result.wasSuccessful(), 'tests_run': result.testsRun,
        'failures': len(result.failures), 'errors': len(result.errors), 'synthetic_only': True,
        'runtime_agents_called': False, 'external_model_calls': 0, 'actual_test_gold_read': False,
        'tested_source_sha256': {str(p): file_hash(p) for p in sources}})
    if not result.wasSuccessful(): raise SystemExit(1)


if __name__ == '__main__': main()
