"""Independent explicit training-only baseline reconstruction; no gold/models."""
from collections import Counter, defaultdict
from fit_b.common import LABELS, canonical

METHODS = ('training_majority', 'eligible_item_size_majority', 'similarity_only_weighted_vote')


def winner(counts, order):
    best = order[0]
    for label in order[1:]:
        if counts.get(label, 0) > counts.get(best, 0): best = label
    return best


class ExplicitBaselines:
    """No Evidence class import: reproduce eligibility/distance/ties explicitly."""
    def __init__(self, training, scales, cfg):
        self.scales, self.cfg = scales, cfg
        self.index = defaultdict(list)
        self.users = set()
        self.global_counts = Counter()
        for row in training:
            self.index[(row['item_ref'], canonical(row['selected_size_code']))].append(row)
            self.users.add(row['user_ref']); self.global_counts[row['label']] += 1
        self.majority = winner(self.global_counts, cfg['evaluation']['label_tie_breaker'])

    def compute(self, case):
        target = case['target']; cfg = self.cfg['similarity']; ev = self.cfg['evaluation']
        candidates = [] if case.get('user_ref') in self.users else [r for r in
            self.index[(target['item_ref'], canonical(target['selected_size_code']))]
            if r['date'] < target['evidence_cutoff'] and r['case_ref'] != case['case_ref'] and r['user_ref'] != case.get('user_ref')]
        item_counts = Counter(r['label'] for r in candidates)
        item_usable = len(candidates) >= ev['minimum_item_size_records_before_global_fallback']
        item_label = winner(item_counts, ev['label_tie_breaker']) if item_usable else self.majority
        neighbours = []
        if target.get('height_cm') is not None and target.get('weight_kg') is not None:
            for row in candidates:
                if row.get('height_cm') is None or row.get('weight_kg') is None: continue
                numerator = denominator = 0
                for feature in cfg['features']:
                    difference = None
                    if feature in ('height_cm', 'weight_kg'):
                        if self.scales.get(feature): difference = abs(target[feature] - row[feature]) / self.scales[feature]
                    elif feature == 'body_type':
                        if target.get(feature) and row.get(feature): difference = 0 if target[feature] == row[feature] else cfg['optional_body_type_mismatch_cost']
                    else: raise ValueError('Unexpected frozen feature')
                    if difference is not None:
                        numerator += cfg['feature_weights'][feature] * difference
                        denominator += cfg['feature_weights'][feature]
                if denominator:
                    distance = numerator / denominator
                    neighbours.append((distance, row['review_ref'], row['label'], 1 / (1 + distance)))
        neighbours.sort(key=lambda r: (r[0], r[1])); neighbours = neighbours[:cfg['k']]
        similar_usable = len(neighbours) >= cfg['minimum_neighbours_for_usable_branch']
        total = sum(r[3] for r in neighbours)
        support = {label: sum(r[3] for r in neighbours if r[2] == label) / total if total else 0 for label in LABELS}
        similar_label = winner(support, ev['label_tie_breaker']) if similar_usable else self.majority
        return {METHODS[0]: self.majority, METHODS[1]: item_label, METHODS[2]: similar_label}, {
            'eligible_item_size_records': len(candidates), 'eligible_item_size_counts': dict(item_counts),
            'item_size_global_fallback': not item_usable, 'selected_neighbours': len(neighbours),
            'neighbour_refs': [r[1] for r in neighbours], 'similarity_global_fallback': not similar_usable,
            'weighted_support': support}
