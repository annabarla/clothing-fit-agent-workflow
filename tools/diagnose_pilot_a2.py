"""Offline, label-blind diagnosis of saved native A2 responses (version 1).

Never calls a model; writes a fresh diagnosis directory only. Original pilot,
selection, scores, authorization ledgers and adapter remain unchanged.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fit_b.contracts import schema_errors, validate


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2) + '\n')


def write_csv(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def guard(event, args):
    if event == 'open':
        path = str(args[0])
        if Path(path).name in ('gold.csv', 'validation_gold.csv', 'test_gold.csv') or '/data/raw/' in path:
            raise PermissionError('Diagnosis must not open gold/raw data')
        if path.endswith('/private/validation.jsonl') or path.endswith('/private/test.jsonl'):
            raise PermissionError('Diagnosis must not open held-out records')
    if event in ('subprocess.Popen', 'os.system') or event.startswith('socket.'):
        raise PermissionError('No subprocess/network/model calls in offline diagnosis')


def snapshot(roots):
    hashes, metadata_only = {}, {}
    for root in roots:
        for path in sorted(root.rglob('*')) if root.is_dir() else [root]:
            if not path.is_file():
                continue
            if path.name in ('gold.csv', 'validation_gold.csv', 'test_gold.csv'):
                st = path.stat()
                metadata_only[str(path)] = [st.st_size, st.st_mtime_ns, st.st_ino]
            else:
                hashes[str(path)] = sha(path)
    return hashes, metadata_only


def usage_steps(events):
    """Keep native last and cumulative counters separate; never add reasoning twice."""
    result, previous = [], {}
    for index, event in enumerate(events):
        if event.get('method') != 'thread/tokenUsage/updated':
            continue
        usage = event['params']['tokenUsage']
        total, last = usage['total'], usage['last']
        delta = total['totalTokens'] - previous.get('totalTokens', 0)
        if delta <= 0:
            continue
        result.append({'event_index': index, 'last': last, 'total': total, 'total_delta': delta,
                       'non_reasoning_remainder': last['outputTokens'] - last['reasoningOutputTokens']})
        previous = total
    return result


def span_checks(obj, bundle):
    sources = {r['review_ref']: r for r in bundle['records']}
    rows = []
    for signal_index, signal in enumerate(obj['review_signals']):
        source = sources.get(signal['review_ref'])
        for span_index, span in enumerate(signal['spans']):
            text = source[span['field']] if source else ''
            start, end, quote = span['start'], span['end'], span['quote']
            positions = [i for i in range(len(text)) if text.startswith(quote, i)]
            rows.append({'signal_index': signal_index, 'span_index': span_index,
                         'review_ref': signal['review_ref'], 'field': span['field'],
                         'start': start, 'end': end, 'source_characters': len(text),
                         'quote_characters': len(quote),
                         'bounds_pass': 0 <= start < end <= len(text),
                         'exact_match': 0 <= start < end <= len(text) and text[start:end] == quote,
                         'exact_quote_occurrence_offsets': positions})
    return rows


def diagnose(output):
    sys.addaudithook(guard)
    run = ROOT / 'runs/codex-diagnostic-six-v1'
    scores = ROOT / 'results/codex-diagnostic-six-v1'
    roots = [run, scores, ROOT / 'runs/codex-validation-one-v1',
             ROOT / 'results/codex-diagnostic-six', ROOT / 'results/codex-onecase',
             ROOT / 'results/codex-diagnostic-six-execution-v1']
    before = snapshot(roots)
    freeze = read(run / 'freeze.json')
    receipt = read(run / 'outputs_frozen.json')
    for name, expected in receipt['files_sha256'].items():
        assert sha(name) == expected, name
    for name, expected in freeze['source_sha256'].items():
        assert sha(name) == expected, name
    if output.exists():
        raise ValueError('Use a fresh diagnosis directory')
    output.mkdir(parents=True)
    private = output / 'private'
    private.mkdir(mode=0o700)
    config = freeze['config']
    contexts, requests, rejected, spans = [], [], [], []
    selected = read(run / 'selection.json')['scheduled_cases']
    for number, case in enumerate(selected, 1):
        path = run / 'cases' / case['case_ref'] / 'private'
        role_attempts = Counter()
        metadata = sorted(path.glob('*_metadata.json'), key=lambda p: read(p)['started_at'])
        for mp in metadata:
            m = read(mp)
            role = m['role']
            role_attempts[role] += 1
            stem = mp.name.removesuffix('_metadata.json')
            events = [json.loads(line) for line in (path / (stem + '_events.jsonl')).read_text().splitlines()]
            steps = usage_steps(events)
            repair_errors = []
            ip = read(path / (stem + '_input.json'))
            if ip.get('repair'):
                repair_errors = ip['repair']['errors']
            contexts.append({'case_number': number, 'case_ref': case['case_ref'], 'role': role,
                             'role_attempt': role_attempts[role], 'context_id': m['context_id'],
                             'turn_id': m['turn_id'], 'repair': m['repair'],
                             'repair_trigger': '; '.join(repair_errors),
                             'tool_releases': m['tool_releases'], 'usage_updates': len(steps),
                             'observed_output_total': m['usage_total']['outputTokens'],
                             'observed_reasoning_total': m['usage_total']['reasoningOutputTokens'],
                             'observed_tokens_total': m['usage_total']['totalTokens'],
                             'failure': m.get('failure', ''), 'metadata_file': str(mp.relative_to(ROOT))})
            for request_number, step in enumerate(steps, 1):
                last = step['last']
                requests.append({'case_number': number, 'role': role, 'role_attempt': role_attempts[role],
                                 'context_id': m['context_id'], 'request_observation': request_number,
                                 'input_tokens': last['inputTokens'], 'output_including_reasoning': last['outputTokens'],
                                 'reasoning_subset': last['reasoningOutputTokens'],
                                 'non_reasoning_remainder_not_exact_visible': step['non_reasoning_remainder'],
                                 'cumulative_output': step['total']['outputTokens'],
                                 'exceeded_1200': last['outputTokens'] > 1200})
            if role != 'A2' or not m.get('failure', '').startswith('Observed native per-request'):
                continue
            messages = [e['params']['item'] for e in events if e.get('method') == 'item/completed'
                        and e.get('params', {}).get('item', {}).get('type') == 'agentMessage']
            assert len(messages) == 1
            raw = messages[0]['text']
            obj = json.loads(raw)
            write(private / (stem + '_recovered_from_saved_events.json'), obj)
            schema_issues = schema_errors(obj, ip['schema'])
            contract_issues = validate('A2', obj, ip['packet'], ip['bundle'], config=config)
            checks = span_checks(obj, ip['bundle'])
            spans.extend([{'case_number': number, **row} for row in checks])
            refs = [r['review_ref'] for r in obj['review_signals']]
            required_refs = [r['review_ref'] for r in ip['bundle']['records']]
            last = steps[-1]['last']
            rejected.append({'case_number': number, 'case_ref': case['case_ref'],
                             'context_id': m['context_id'], 'schema_pass': not schema_issues,
                             'schema_errors': schema_issues,
                             'case_bundle_review_references_pass': obj['case_ref'] == case['case_ref']
                             and obj['bundle_ref'] == ip['bundle']['bundle_ref']
                             and len(refs) == len(set(refs)) and set(refs) == set(required_refs),
                             'reviews': len(refs), 'spans': len(checks),
                             'matching_spans': sum(x['exact_match'] for x in checks),
                             'all_contract_checks_pass': not contract_issues,
                             'contract_errors': contract_issues,
                             'enforced_counter': 'last.outputTokens',
                             'output_tokens_including_reasoning': last['outputTokens'],
                             'reasoning_tokens_subset': last['reasoningOutputTokens'],
                             'non_reasoning_remainder_not_exact_visible': last['outputTokens'] - last['reasoningOutputTokens'],
                             'threshold': 1200, 'excess': last['outputTokens'] - 1200,
                             'preceding_tool_request_output_tokens': steps[0]['last']['outputTokens'],
                             'context_cumulative_output_tokens': m['usage_total']['outputTokens'],
                             'app_turns_in_context': len({e['params']['turnId'] for e in events
                                 if e.get('method') == 'thread/tokenUsage/updated'}),
                             'usage_observations': len(steps),
                             'visible_json_characters': len(raw),
                             'summary_words': len(obj['summary'].split()),
                             'recovered_output_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                             'semantic_correctness_assessed': False})
    assert len(contexts) == len({r['context_id'] for r in contexts}) == 19
    assert len(rejected) == 4 and len(requests) == 31
    assert sum(r['observed_tokens_total'] for r in contexts) == 96353
    assert sum(r['repair'] for r in contexts) == 1
    write(output / 'rejected_a2_diagnosis.json', rejected)
    write_csv(output / 'context_map.csv', contexts)
    write_csv(output / 'request_components.csv', requests)
    write(output / 'span_checks.json', spans)
    after = snapshot(roots)
    assert before == after, 'Original artifact changed during diagnosis'
    write(output / 'preservation.json', {
        'all_original_non_gold_hashes_unchanged': True, 'checked_files': len(before[0]),
        'gold_files_not_opened_metadata_unchanged': before[1],
        'original_file_sha256': before[0], 'executed_sources_match_freeze': True,
        'model_calls': 0, 'gold_labels_parsed': False,
        'script_sha256': sha(__file__), 'diagnosis_version': 1})
    print(json.dumps({'rejected': rejected, 'contexts': len(contexts), 'observed_requests': len(requests),
                      'original_files_unchanged': len(before[0])}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    diagnose(parser.parse_args().out.resolve())
