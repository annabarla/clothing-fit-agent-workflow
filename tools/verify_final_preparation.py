"""Read-only final preparation audit; writes only a new delivery report."""
import json
from pathlib import Path
import platform
import random
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.common import *
from fit_b.codex_case import permitted_case
from fit_b.deidentify import text_release_errors
from tools.final_experiment import NoGold, verify_frozen, check_policy, detect_final_started
from fit_b_final.store import atomic_json


def main():
    output = ROOT / 'results/final-experiment-preparation-v1'
    guard = NoGold(); sys.addaudithook(guard.hook)
    run = ROOT / 'runs/final-150-v2-frozen-v1'
    freeze = verify_frozen(run); check_policy(freeze['config'])
    if detect_final_started(): raise ValueError('Final inference/scoring has started; preserve status before further work')
    names = ['execution_started.json', 'execution_authorization.json', 'usage.sqlite3',
             'outputs_frozen.json', 'completion.json', 'scoring_started.json', 'scoring_completed.json']
    for name in names:
        if (run / name).exists(): raise ValueError('Expected preparation only, found ' + name)
    if list(run.glob('cases/*/checkpoints/*/accepted.json')): raise ValueError('Actual runtime checkpoint exists')
    requests = read_jsonl(ROOT / 'artifacts/prepared-v1/test_requests.jsonl')
    ordered_refs = sorted(row['case_ref'] for row in requests)
    expected = random.Random(20261125).sample(ordered_refs, 150)
    scheduled = [row['case_ref'] for row in read_csv(run / 'scheduled.csv')]
    if expected != scheduled or len(set(scheduled)) != 150: raise ValueError('Uniform fixed-seed selection not reproduced')
    for ref in scheduled:
        directory = run / 'inputs' / ref
        case = read_json(directory / 'request.json')
        if permitted_case(case) != case or text_release_errors(read_json(directory / 'text_bundle.json')):
            raise ValueError('Permitted-input/de-identification check failed')
        for source in read_json(directory / 'text_bundle.json')['records']:
            if set(source) - {'review_ref','date','selected_size_code','rented_size_code','profile','truncated','review_text','review_summary'}:
                raise ValueError('Forbidden historical A2 field')
    baselines = read_csv(run / 'baselines.csv')
    if [r['case_ref'] for r in baselines] != scheduled: raise ValueError('Baseline schedule differs')
    report = {'status': 'PREPARED_NOT_STARTED', 'scheduled': 150, 'population': len(requests), 'seed': 20261125,
        'sampling_reproduced': True, 'sampling_without_gold_or_evidence_filtering': True,
        'python_version': platform.python_version(), 'model_id': freeze['config']['runtime']['model_id'],
        'model_reasoning_effort': freeze['config']['native_codex']['reasoning_effort'],
        'cli_version': read_json(run / 'experiment.json')['cli_version'],
        'monitored_token_budget': 3000000, 'monitored_update_cap': 1200, 'role_attempt_cap': 900,
        'per_case_role_cap': 6, 'maximum_mechanical_repairs_per_role': 1,
        'pilot_hashes_preserved': len(freeze['pilot_sha256']), 'frozen_source_files': len(freeze['source_sha256']),
        'frozen_input_files': len(freeze['input_sha256']), 'blocked_inputs_retained': 0,
        'runtime_agents_called': False, 'actual_test_gold_read': False, 'scoring_started': False,
        'known_readiness_blocker': None,
        'limitations': ['Observed budgets are not backend hard generation/internal-request guarantees',
                        'Unknown consumption after an ambiguous in-flight crash blocks further dispatch',
                        'Existing model/service/account availability can change before operator start',
                        'Preparation is not current inference/scoring authorization; explicit operator start required'],
        'start_command': f'python3 {ROOT}/tools/final_experiment.py run --run {run} --authorize-inference',
        'resume_command': f'python3 {ROOT}/tools/final_experiment.py resume --run {run}',
        'freeze_sha256': file_hash(run / 'freeze.json'), 'generating_script_sha256': file_hash(__file__)}
    atomic_json(output / 'prepared_experiment_verification.json', report)
    text = f'''# Final 150-case preparation: readiness report

Status: **PREPARED_NOT_STARTED**. No final inference or scoring existed at the
initial check; no runtime agents or real test-gold scoring were invoked during
this work. Prior pilot hashes ({report['pilot_hashes_preserved']} files) remain
unchanged. Software checks: **22 PASS**, scripted in-process fixtures only; the
software gate prohibits CLI processes/network calls. The initial boundary test
incorrectly assumed usage remained reconciled after stopping an in-flight tool
round; it was corrected to test a reconciled budget boundary. The initial failure
is preserved in `initial_software_checks.*`; genuine unknown in-flight usage stays
fail-closed. No scientific/model policy was changed to pass a test.

Exactly **150 of {len(requests):,} test requests** are frozen in
`runs/final-150-v2-frozen-v1`, uniformly sampled without replacement from sorted
opaque references with seed **20261125**. Selection was independently replayed
from request references, without gold or evidence-availability filtering. Input
sanitization/allowed fields and complete training-only baseline coverage pass.
Zero selected inputs are blocked. Python {report['python_version']}.

V2 role prompts, model **gpt-6.1-sol / low reasoning effort**, retrieval/threshold
policies, A2 unique exact quote resolution, A3 decision rules and deterministic
scoring policies are unchanged. Source/prompt/schema/configuration/model/CLI
identifiers and all 150 sanitized input bundles are frozen before any inference.

Budget: **3,000,000 observed tokens**, counting fresh A1 as well as A2/A3,
repairs and failed-call observations, cumulative across resumptions. Completed
pilots are outside this separately prepared final experiment's allowance. The
update ceiling is explicitly reconciled to **1,200**, with **900 role-attempts**:
450 contexts/750 usage updates without repair, up to 900/1,200 under one mechanical
repair per role/case. This does not guarantee backend-internal request counts or
prevent an in-flight generation overshoot. No transport/correctness retries.

Durable raw/derived role checkpoints prevent regeneration of completed valid
outputs. A SQLite high-water ledger plus fsynced live usage journals prevents
known usage from resetting or being counted twice on resume. Graceful pauses
retain partial-case valid roles. Ambiguous in-flight crashes stop for documented
usage reconciliation instead of resending or assigning zero consumption. All
150 selected cases remain fixed; budget/input/runtime failures cannot be replaced.
Final scoring is separately gated until every scheduled outcome is frozen.

**Ready for a deliberate future operator start; no current integrity blocker was
found.** Preparation itself does not grant inference or scoring permission. The
start flag explicitly records separate student operator consent; no professor
exception or course/data-policy waiver is established. Account/service availability
and severe-crash consumption cannot be guaranteed in advance. Full English
protocol: `docs/final_150_protocol.md`.

## Start (not executed)

```sh
{report['start_command']}
```

## Resume the same authorized experiment

```sh
{report['resume_command']}
```

The start command performs real inference. Do not use it as a readiness check.
Use `python3 tools/final_experiment.py status --run runs/final-150-v2-frozen-v1`
for read-only status. No final score exists and no test gold was read.
'''
    (output / 'readiness_report.md').write_text(text)
    atomic_json(output / 'verification_access.json', {'read_paths': sorted(guard.reads), 'forbidden_attempts': guard.blocked, 'gold_reads': 0})
    # New delivery inventory only; the experiment's immutable freeze is unchanged.
    files = [p for p in output.iterdir() if p.is_file() and p.name != 'delivery_manifest.json']
    files += [Path(__file__).resolve(), run / 'freeze.json', run / 'selection.json', run / 'scheduled.csv', run / 'experiment.json']
    atomic_json(output / 'delivery_manifest.json', {'prepared_only': True, 'created_at': now(),
        'experiment_freeze_sha256': report['freeze_sha256'],
        'files_sha256': {str(p.relative_to(ROOT)): file_hash(p) for p in sorted(files)}})
    print(canonical(report))


if __name__ == '__main__': main()
