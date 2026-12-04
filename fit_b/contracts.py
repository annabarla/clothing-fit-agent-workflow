"""Strict JSON-schema subset validator plus factual/reference checks."""
from .common import *


def schema_errors(obj, schema, path='$'):
    errors = []
    if 'anyOf' in schema:
        if not any(not schema_errors(obj, s, path) for s in schema['anyOf']):
            return [path + ': no allowed type/shape']
        return []
    typ = schema.get('type')
    checks = {'object': lambda x: isinstance(x, dict), 'array': lambda x: isinstance(x, list), 'string': lambda x: isinstance(x, str), 'integer': lambda x: isinstance(x, int) and not isinstance(x, bool), 'number': lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and __import__('math').isfinite(x), 'null': lambda x: x is None}
    if typ and not checks[typ](obj):
        return [path + ': expected ' + typ]
    if 'enum' in schema and obj not in schema['enum']:
        errors.append(path + ': invalid enum')
    if typ == 'object':
        props = schema.get('properties', {})
        for k in schema.get('required', []):
            if k not in obj:
                errors.append(path + '.' + k + ': missing')
        if schema.get('additionalProperties') is False and set(obj) - set(props):
            errors.append(path + ': extra fields')
        for k in set(obj) & set(props):
            errors += schema_errors(obj[k], props[k], path + '.' + k)
    elif typ == 'array':
        for i, val in enumerate(obj):
            errors += schema_errors(val, schema['items'], path + f'[{i}]')
    elif typ == 'string' and len(obj) < schema.get('minLength', 0):
        errors.append(path + ': string too short')
    elif typ in ('integer', 'number') and obj < schema.get('minimum', float('-inf')):
        errors.append(path + ': below minimum')
    return errors


def validate(role, obj, case, bundle=None, manifest=None, config=None):
    errors = schema_errors(obj, read_json(ROOT / 'schemas' / (role + '.json')))
    if errors:
        return errors
    if obj['case_ref'] != case['case_ref']:
        errors.append('case_ref mismatch')
    if role in ('A1', 'A2') and obj['bundle_ref'] != bundle['bundle_ref']:
        errors.append('bundle_ref mismatch')
    if role == 'A1':
        expected = {k: bundle[k] for k in ('policy_ref', 'candidate_count', 'neighbour_count', 'label_counts', 'weighted_support')}
        expected['neighbour_refs'] = [n['review_ref'] for n in bundle['neighbours']]
        expected['status'] = 'ok' if bundle['usable'] else 'insufficient_evidence'
        for key, val in expected.items():
            if key == 'weighted_support':
                if any(abs(obj[key][l] - val[l]) > 1e-9 for l in LABELS):
                    errors.append(key + ' differs from frozen tool result (tolerance 1e-9)')
            elif obj[key] != val:
                errors.append(key + ' differs from frozen tool result')
        if len(obj['summary'].split()) > 80:
            errors.append('summary exceeds 80 words')
    elif role == 'A2':
        records = {r['review_ref']: r for r in bundle['records']}
        refs = [r['review_ref'] for r in obj['review_signals']]
        if len(refs) != len(set(refs)) or set(refs) != set(records):
            errors.append('review_signals must cover each supplied review exactly once')
        count = 0
        for signal in obj['review_signals']:
            source = records.get(signal['review_ref'])
            if source is None:
                errors.append('invalid review reference')
                continue
            for span in signal['spans']:
                text = source[span['field']]
                if not (0 <= span['start'] < span['end'] <= len(text)) or text[span['start']:span['end']] != span['quote']:
                    errors.append('source span does not match supplied string')
            if signal['direction'] != 'unclear' and not signal['spans']:
                errors.append('explicit signal requires source span')
            count += int(signal['direction'] in LABELS and signal['size_context'] == 'selected_size' and signal['applicability'] == 'supported' and bool(signal['spans']))
        if obj['status'] != ('ok' if count >= config['text_branch']['minimum_reviews_with_explicit_applicable_signals'] else 'insufficient_evidence'):
            errors.append('status inconsistent with code-computed explicit applicable review count')
        if len(obj['summary'].split()) > 100:
            errors.append('summary exceeds 100 words')
    elif role == 'A3':
        refs = set(manifest['review_refs'])
        if not set(obj['evidence_refs']) <= refs:
            errors.append('invalid evidence references')
        if obj['status'] == 'answered':
            if obj['predicted_fit'] not in LABELS or not obj['evidence_refs'] or obj['abstention_reason'] is not None:
                errors.append('answered contract violated')
            if not manifest['usable_branches']:
                errors.append('must abstain when neither branch is usable')
        elif obj['predicted_fit'] is not None or not obj['abstention_reason'] or not obj['abstention_reason'].strip():
            errors.append('abstained contract violated')
        if len(obj['rationale'].split()) > 120:
            errors.append('rationale exceeds 120 words')
    return errors
