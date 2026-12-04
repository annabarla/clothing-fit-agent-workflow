"""One synthetic Codex CLI check. Never loads dataset, gold or credential files."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--native-header', action='store_true', help='Capture the CLI-selected model header instead of JSON events')
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    out.chmod(0o700)
    cli = shutil.which('codex')
    login = subprocess.run([cli, 'login', 'status'], capture_output=True, text=True)
    logged_in = login.returncode == 0 and 'chatgpt' in (login.stdout + login.stderr).lower()
    status = {'synthetic_only': True, 'authentication_type': 'chatgpt' if logged_in else 'not_confirmed', 'dataset_records_sent': 0, 'api_key_fallback': False}
    if not logged_in:
        (out/'result.json').write_text(json.dumps(status | {'state':'BLOCKED_AUTH'}, indent=2)+'\n')
        print(json.dumps(status | {'state':'BLOCKED_AUTH'}))
        return
    with tempfile.TemporaryDirectory(prefix='fit-b-synthetic-') as temporary:
        work = Path(temporary)
        schema = {'type':'object','properties':{'status':{'type':'string','enum':['connected']},'sum':{'type':'integer','enum':[5]}},'required':['status','sum'],'additionalProperties':False}
        (work/'schema.json').write_text(json.dumps(schema))
        (work/'instructions.md').write_text('You are a synthetic connectivity checker. Return only the requested JSON. Do not use tools, inspect files, or perform any other action.\n')
        cmd = [cli, 'exec', '--ignore-user-config', '--ignore-rules', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only', '--json', '--output-schema', str(work/'schema.json'), '--output-last-message', str(work/'answer.json'), '-C', str(work)]
        if args.native_header:
            cmd.remove('--json')
        settings = {'forced_login_method':'"chatgpt"','model_provider':'"openai"','approval_policy':'"never"','project_doc_max_bytes':'0','skills.include_instructions':'false','web_search':'"disabled"','history.persistence':'"none"','model_instructions_file':json.dumps(str(work/'instructions.md')),'analytics.enabled':'false'}
        for key, val in settings.items():
            cmd += ['-c', key+'='+val]
        for feature in ['shell_tool','apps','plugins','remote_plugin','hooks','goals','multi_agent','multi_agent_v2','view_image','image_generation','browser_use','computer_use','shell_snapshot','memories']:
            cmd += ['--disable', feature]
        cmd += ['-']
        env = {k:v for k,v in os.environ.items() if k not in ('OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL','FIT_MODEL_API_KEY','FIT_MODEL_ENDPOINT')}
        started = time.monotonic()
        try:
            r = subprocess.run(cmd, input='Synthetic connectivity check only. Return status connected and the sum of 2 + 3. Use no tools.', capture_output=True, text=True, cwd=work, env=env, timeout=90)
            events = []
            for line in r.stdout.splitlines():
                try:
                    events.append(json.loads(line))
                except ValueError:
                    pass
            # Retain actual synthetic output/events, without copying stderr or auth details.
            (out/'events.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
            if (work/'answer.json').exists():
                (out/'answer.json').write_bytes((work/'answer.json').read_bytes())
            completed = next((e for e in events if e.get('type')=='turn.completed'), None)
            try:
                answer = json.loads((work/'answer.json').read_text())
            except (ValueError, FileNotFoundError):
                answer = None
            text = (r.stderr+r.stdout).lower()
            failure = 'sandbox_or_network' if any(x in text for x in ('operation not permitted','failed to connect','error sending request','connection refused','failed to download','could not resolve')) else 'runtime_or_service'
            status |= {'state':'PASSED' if r.returncode==0 and completed and answer=={'status':'connected','sum':5} else 'FAILED', 'exit_code':r.returncode,'turn_completed':bool(completed),'usage':completed.get('usage') if completed else None,'failure_class':None if completed else failure,'elapsed_seconds':round(time.monotonic()-started,2),'command_settings':settings,'cli_version':subprocess.run([cli,'--version'],capture_output=True,text=True).stdout.strip()}
            if args.native_header:
                import re
                match=re.search(r'^model:\s*(.+)$', r.stderr, flags=re.MULTILINE)
                status['cli_selected_model']=match.group(1).strip() if match else None
                status['state']='PASSED' if r.returncode==0 and answer=={'status':'connected','sum':5} else 'FAILED'
                status['completion_evidence']='CLI exit and exact saved answer, with native model header'
            (out/'stderr.txt').write_text(r.stderr)
        except subprocess.TimeoutExpired:
            status |= {'state':'TIMEOUT','failure_class':'timeout','elapsed_seconds':round(time.monotonic()-started,2)}
    (out/'result.json').write_text(json.dumps(status,indent=2)+'\n')
    print(json.dumps({k:v for k,v in status.items() if k!='command_settings'}))


if __name__=='__main__':
    main()
