"""JSONL preparation. No raw identifiers or review strings are printed."""
import bisect
import hmac
import math
import re
import secrets
from collections import Counter
from datetime import datetime
from pathlib import Path
from .common import *

MISSING = {'', 'none', 'null', 'nan', 'n/a', 'na'}

def missing(value):
    return value is None or str(value).strip().lower() in MISSING

def measurement(value, kind):
    if missing(value):
        return None, 'missing'
    s = str(value).strip().lower()
    if kind == 'height':
        m = re.fullmatch(r"(\d+)\s*(?:'|ft)\s*(\d+(?:\.\d+)?)\s*(?:\"|in)?", s)
        if not m or float(m[2]) >= 12:
            return None, 'parse_error'
        n = (float(m[1]) * 12 + float(m[2])) * 2.54
        bounds = (120, 220)
    else:
        m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)?', s)
        if not m:
            return None, 'parse_error'
        n = float(m[1]) * 0.45359237
        bounds = (30, 250)
    if not math.isfinite(n) or n <= 0:
        return None, 'invalid_nonpositive_or_nonfinite'
    return n, 'unusual' if not bounds[0] <= n <= bounds[1] else 'valid'

def parse_date(value):
    if missing(value):
        return None
    for fmt in ('%B %d, %Y', '%b %d, %Y', '%Y-%m-%d', '%m/%d/%Y'):
        try:
            return datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None

def quantile(values, q):
    if not values:
        return None
    s = sorted(values)
    x = (len(s) - 1) * q
    lo, hi = math.floor(x), math.ceil(x)
    return s[lo] + (s[hi] - s[lo]) * (x - lo)

def split_records(rows, config):
    dates = sorted(r['date'] for r in rows)
    unique = sorted(set(dates))
    if len(unique) < 3:
        raise ValueError('At least three distinct observed dates are required; no random split substituted')
    # Nearest cumulative whole-date count, constrained to leave three nonempty windows.
    cumulative = [bisect.bisect_right(dates, d) for d in unique]
    a = min(range(len(unique)-2), key=lambda i: (abs(cumulative[i]/len(dates)-config['train_cumulative_fraction']), i))
    b = min(range(a+1, len(unique)-1), key=lambda i: (abs(cumulative[i]/len(dates)-config['validation_cumulative_fraction']), i))
    boundaries = (unique[a], unique[b])
    windows = [[r for r in rows if (0 if r['date'] <= boundaries[0] else 1 if r['date'] <= boundaries[1] else 2) == i] for i in range(3)]
    seen, splits, exclusions = set(), {}, []
    for name, window in zip(('train', 'validation', 'test'), windows):
        accepted = [r for r in window if r['user_ref'] not in seen]
        rejected = [r for r in window if r['user_ref'] in seen]
        splits[name] = accepted
        exclusions.append({'window': name, 'window_rows': len(window), 'retained_rows': len(accepted), 'excluded_rows_prior_users': len(rejected), 'excluded_users': len({r['user_ref'] for r in rejected}), 'date_min': min((r['date'] for r in accepted), default=None), 'date_max': max((r['date'] for r in accepted), default=None)})
        # Even users excluded from validation count as earlier-window users for test.
        seen.update(r['user_ref'] for r in window)
    if any(not r for r in splits.values()):
        raise ValueError('New-user chronological split has an empty window; no random split substituted')
    return splits, {'boundaries_inclusive': boundaries, 'windows': exclusions}

def request(row):
    return {'case_ref': row['case_ref'], 'target': {k: row[k] for k in ('item_ref', 'selected_size_code', 'height_cm', 'weight_kg', 'body_type', 'feature_flags')} | {'evidence_cutoff': row['date']}}

def prepare(config, output, reference_key=None):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Preparation version already exists; choose a new --out')
    source = resolve(config['data']['source'])
    if not source.is_file():
        raise FileNotFoundError(f'Missing source: {source}')
    source_hash = file_hash(source)
    output.mkdir(parents=True)
    private = private_dir(output / 'private')
    key = bytes.fromhex(Path(reference_key).resolve().read_text().strip()) if reference_key else secrets.token_bytes(32)
    if len(key) != 32:
        raise ValueError('Reference key must contain exactly 32 bytes as hexadecimal')
    (private / 'reference_key.hex').write_text(key.hex())
    def ref(kind, value):
        return kind + '_' + hmac.new(key, canonical(value).encode(), 'sha256').hexdigest()[:24]
    counts, parse_counts, seen, rows, quarantined, mapping = Counter(), Counter(), set(), [], [], []
    fm = config['data']['field_map']
    with source.open() as f:
        for line_number, line in enumerate(f, 1):
            counts['lines'] += 1
            if not line.strip():
                counts['blank_lines'] += 1
                continue
            try:
                raw = json.loads(line)
                if not isinstance(raw, dict):
                    raise ValueError()
            except (ValueError, TypeError):
                counts['invalid_json_records'] += 1
                quarantined.append({'line': line_number, 'reason': 'invalid_json_object'})
                continue
            counts['parsed_objects'] += 1
            fp = digest(raw)
            if fp in seen:
                counts['exact_duplicates_removed'] += 1
                continue
            seen.add(fp)
            counts['deduplicated_objects'] += 1
            get = lambda field: raw.get(fm[field])
            if get('category') not in config['data']['category_values']:
                counts['outside_exact_category'] += 1
                continue
            counts['category_retained'] += 1
            reason = None
            date = parse_date(get('date'))
            if date is None:
                reason = 'missing_or_unparseable_date'
            elif get('target') not in LABELS:
                reason = 'invalid_target_label'
            elif any(missing(get(k)) for k in ('item', 'user', 'size')):
                reason = 'missing_identity_or_size'
            if reason:
                counts['quarantine_' + reason] += 1
                quarantined.append({'line': line_number, 'reason': reason})
                continue
            h, hf = measurement(get('height'), 'height')
            w, wf = measurement(get('weight'), 'weight')
            parse_counts['height_' + hf] += 1
            parse_counts['weight_' + wf] += 1
            case_ref = ref('case', fp)
            row = {'case_ref': case_ref, 'review_ref': ref('review', fp), 'user_ref': ref('user', get('user')), 'item_ref': ref('item', get('item')), 'selected_size_code': get('size'), 'height_cm': h, 'weight_kg': w, 'body_type': None if missing(get('body_type')) else get('body_type'), 'feature_flags': {'height_cm': hf, 'weight_kg': wf}, 'date': date, 'label': get('target'), 'review_text': str(get('review') or ''), 'review_summary': str(get('heading') or ''), 'occasion': get('occasion')}
            rows.append(row)
            mapping.append({'case_ref': case_ref, 'user_id': get('user'), 'item_id': get('item'), 'line': line_number})
    counts['eligible_before_split'] = len(rows)
    splits, split_manifest = split_records(rows, config['split'])
    train = splits['train']
    scales = {}
    for field in ('height_cm', 'weight_kg'):
        vals = [r[field] for r in train if r[field] is not None]
        q1, q3 = quantile(vals, .25), quantile(vals, .75)
        scales[field] = None if q1 is None or q3 <= q1 else q3 - q1
    write_json(private / 'identity_map.json', mapping)
    write_json(private / 'quarantine.json', quarantined)
    for name, records in splits.items():
        write_jsonl(private / (name + '.jsonl'), records)
        write_jsonl(output / (name + '_requests.jsonl'), [request(r) for r in records])
        write_csv(private / (name + '_gold.csv'), [{'case_ref': r['case_ref'], 'actual_fit': r['label']} for r in records], ['case_ref', 'actual_fit'])
    assert source_hash == file_hash(source), 'Raw bytes changed during preparation'
    manifest = {'source': str(source), 'source_sha256': source_hash, 'config_sha256': digest(config), 'created_at': now(), 'counts': dict(counts), 'measurement_counts': dict(parse_counts), 'split': split_manifest, 'training_scales': scales, 'duplicate_rule': 'SHA256 of canonical JSON complete object; first input occurrence retained', 'date_limitation': 'Posting date is an availability proxy, not rental time', 'files': {str(p.relative_to(output)): file_hash(p) for p in output.rglob('*') if p.is_file()}}
    write_json(output / 'manifest.json', manifest)
    return manifest

def verify_prepared(prepared, config):
    p = Path(prepared).resolve()
    m = read_json(p / 'manifest.json')
    if m['config_sha256'] != digest(config):
        raise ValueError('Configuration differs from prepared version')
    for name, sha in m['files'].items():
        if file_hash(p / name) != sha:
            raise ValueError('Prepared artifact hash mismatch: ' + name)
    if file_hash(m['source']) != m['source_sha256']:
        raise ValueError('Raw source hash mismatch')
    return m
