"""Bounded evidence tools. Selection never consumes target outcomes/text."""
import re
from collections import Counter, defaultdict
from .common import *


def sanitize(text):
    # Conservative token redaction; this is not proof of anonymity.
    text = re.sub(r'https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?<!\w)@\w+', '[REDACTED]', text)
    text = re.sub(r'(?<!\w)(?:\+?\d[\d ()-]{6,}\d)(?!\w)', '[REDACTED]', text)
    return text


class Evidence:
    def __init__(self, training, scales, config):
        self.training, self.scales, self.config = training, scales, config
        self.index = defaultdict(list)
        self.users = {r['user_ref'] for r in training}
        for r in training:
            self.index[(r['item_ref'], canonical(r['selected_size_code']))].append(r)
        self.policy_ref = 'policy_' + digest({'similarity': config['similarity'], 'text': config['text_branch'], 'scales': scales})[:24]

    def eligible(self, case):
        # user_ref remains inside code and is removed from model requests.
        t = case['target']
        if case.get('user_ref') in self.users:
            return []
        return [r for r in self.index[(t['item_ref'], canonical(t['selected_size_code']))] if r['date'] < t['evidence_cutoff'] and r['user_ref'] != case.get('user_ref') and r['case_ref'] != case['case_ref']]

    def get_similarity_bundle(self, case):
        cfg, t = self.config['similarity'], case['target']
        candidates = self.eligible(case)
        neighbours, reasons = [], []
        usable_measurement = lambda p: all(p.get(f) is not None for f in ('height_cm', 'weight_kg'))
        if not usable_measurement(t):
            reasons.append('Target height and weight are required; missing or invalid measurements are not imputed')
        else:
            for r in candidates:
                if not usable_measurement(r):
                    continue
                parts, unavailable = {}, []
                for f in cfg['features']:
                    if f in ('height_cm', 'weight_kg'):
                        if self.scales.get(f):
                            parts[f] = abs(t[f] - r[f]) / self.scales[f]
                        else:
                            unavailable.append(f + ': zero_or_undefined_training_IQR')
                    elif f == 'body_type':
                        if t.get(f) and r.get(f):
                            parts[f] = 0.0 if t[f] == r[f] else cfg['optional_body_type_mismatch_cost']
                        else:
                            unavailable.append(f + ': missing')
                    else:
                        raise ValueError('Unsupported feature: ' + f)
                if not parts:
                    continue
                denominator = sum(cfg['feature_weights'][f] for f in parts)
                distance = sum(cfg['feature_weights'][f] * d for f, d in parts.items()) / denominator
                neighbours.append({'review_ref': r['review_ref'], 'distance': distance, 'weight': 1 / (1 + distance), 'label': r['label'], 'compared_features': list(parts), 'feature_differences': parts, 'unavailable_features': unavailable, 'profile': {f: r[f] for f in ('height_cm', 'weight_kg', 'body_type')}, 'selected_size_code': r['selected_size_code'], 'date': r['date']})
        comparable_count = len(neighbours)
        neighbours = sorted(neighbours, key=lambda r: (r['distance'], r['review_ref']))[:cfg['k']]
        counts = {l: sum(n['label'] == l for n in neighbours) for l in LABELS}
        total = sum(n['weight'] for n in neighbours)
        support = {l: sum(n['weight'] for n in neighbours if n['label'] == l) / total if total else 0.0 for l in LABELS}
        usable = len(neighbours) >= cfg['minimum_neighbours_for_usable_branch']
        if not usable:
            reasons.append('Fewer than minimum usable neighbours')
        if any(v is None for v in self.scales.values()):
            reasons.append('At least one numeric training IQR is unavailable; excluded from denominator')
        bundle = {'case_ref': case['case_ref'], 'policy_ref': self.policy_ref, 'candidate_count': len(candidates), 'comparable_count': comparable_count, 'neighbour_count': len(neighbours), 'neighbours': neighbours, 'label_counts': counts, 'weighted_support': support, 'usable': usable, 'limitations': reasons, 'target_feature_flags': t['feature_flags']}
        bundle['bundle_ref'] = 'similarity_' + digest(bundle)[:24]
        return bundle

    def get_text_bundle(self, case):
        cfg = self.config['text_branch']
        eligible = [r for r in self.eligible(case) if r['review_text'].strip() or r['review_summary'].strip()]
        selected = sorted(eligible, key=lambda r: (-int(r['date'].replace('-', '')), r['review_ref']))[:cfg['max_reviews']]
        records = []
        for r in selected:
            record = {'review_ref': r['review_ref'], 'date': r['date'], 'selected_size_code': r['selected_size_code'], 'rented_size_code': r['selected_size_code'], 'profile': {f: r[f] for f in ('height_cm', 'weight_kg', 'body_type', 'feature_flags')}, 'truncated': {}}
            for f, limit in [('review_text', cfg['max_characters_per_review']), ('review_summary', cfg['max_characters_per_heading'])]:
                text = sanitize(r[f])
                record[f] = text[:limit]
                record['truncated'][f] = len(text) > limit
            records.append(record)
        bundle = {'case_ref': case['case_ref'], 'policy_ref': self.policy_ref, 'candidate_count': len(eligible), 'records': records, 'redaction_policy': 'regex-token-redaction-v1; not an anonymity guarantee'}
        bundle['bundle_ref'] = 'text_' + digest(bundle)[:24]
        return bundle

    def baselines(self, case):
        cfg = self.config['evaluation']
        choose = lambda counts: max(cfg['label_tie_breaker'], key=lambda l: counts.get(l, 0))
        majority = choose(Counter(r['label'] for r in self.training))
        eligible = self.eligible(case)
        item = choose(Counter(r['label'] for r in eligible)) if len(eligible) >= cfg['minimum_item_size_records_before_global_fallback'] else majority
        bundle = self.get_similarity_bundle(case)
        similar = choose(bundle['weighted_support']) if bundle['usable'] else majority
        return {'training_majority': majority, 'eligible_item_size_majority': item, 'similarity_only_weighted_vote': similar}
