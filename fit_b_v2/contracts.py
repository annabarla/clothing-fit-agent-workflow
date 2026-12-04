"""V2 model quotes -> deterministic derived spans; no inference or gold access."""
from copy import deepcopy
from fit_b.common import ROOT, digest, read_json
from fit_b.contracts import schema_errors, validate


def unique_offset(text, quote):
    # str.find is literal and case/Unicode/whitespace sensitive. Overlaps count.
    first = text.find(quote)
    if first < 0:
        raise ValueError('quote_missing_exact_match')
    if text.find(quote, first + 1) >= 0:
        raise ValueError('quote_ambiguous_exact_match')
    return first, first + len(quote)


def resolve_a2(raw, case, bundle, config):
    errors = schema_errors(raw, read_json(ROOT / config['a2_revision']['schema']))
    if errors:
        return None, [], errors
    derived = deepcopy(raw)
    records = {r['review_ref']: r for r in bundle['records']}
    proofs = []
    for index, signal in enumerate(derived['review_signals']):
        source = records.get(signal['review_ref'])
        if source is None:
            errors.append('invalid review reference')
            continue
        for span_index, quote in enumerate(signal['spans']):
            text = source[quote['field']]
            try:
                start, end = unique_offset(text, quote['quote'])
            except ValueError as exc:
                errors.append(f'review_signals[{index}].spans[{span_index}]: {exc}')
                continue
            quote.update({'start': start, 'end': end})
            proofs.append({'review_ref': signal['review_ref'], 'field': quote['field'],
                           'signal_index': index, 'span_index': span_index,
                           'source_string_sha256': digest(text), 'quote_sha256': digest(quote['quote']),
                           'start': start, 'end': end, 'match_count': 1,
                           'origin': 'deterministic_code_v2_not_model',
                           'exact_python_slice_verified': text[start:end] == quote['quote']})
    if errors:
        return None, proofs, errors
    # Reuse unchanged structural/reference/applicability-count policy on derived
    # spans. These checks never certify semantic correctness.
    errors = validate('A2', derived, case, bundle=bundle, config=config)
    return (None if errors else derived), proofs, errors
