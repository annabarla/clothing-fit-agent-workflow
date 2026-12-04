import csv
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
LABELS = ('small', 'fit', 'large')

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()

def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def read_json(path):
    return json.loads(Path(path).read_text())

def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n')

def read_jsonl(path):
    with Path(path).open() as f:
        return [json.loads(line) for line in f if line.strip()]

def write_jsonl(path, rows):
    Path(path).write_text(''.join(canonical(row) + '\n' for row in rows))

def write_csv(path, rows, fields=None):
    rows = list(rows)
    fields = fields or (list(rows[0]) if rows else ['case_ref'])
    with Path(path).open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: canonical(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})

def read_csv(path):
    with Path(path).open(newline='') as f:
        return list(csv.DictReader(f))

def load_config(path=None):
    p = Path(path or ROOT / 'B_codex_handoff/config/project_B.json').resolve()
    c = read_json(p)
    checks = {
        'architecture': c['architecture'] == 'B_parallel_evidence',
        'data_format': c['data']['format'] == 'jsonl',
        'labels': c['data']['labels'] == list(LABELS),
        'deduplication': c['data']['deduplicate_exact_records'] is True,
        'size_policy': c['data']['size_policy'] == 'exact_code_only_no_retail_conversion',
        'split_strategy': c['split']['strategy'] == 'chronological_windows_excluding_previously_seen_users',
        'split_fractions': 0 < c['split']['train_cumulative_fraction'] < c['split']['validation_cumulative_fraction'] < 1,
        'new_user_policy': c['split']['exclude_users_seen_in_earlier_windows'] is True,
        'reference_pool': c['split']['reference_pool'] == 'training_only',
        'strict_dates': c['split']['require_reference_date_strictly_before_target'] is True,
        'numeric_scale': c['similarity']['numeric_scale'] == 'training_IQR',
        'required_measurements': c['similarity']['require_both_height_and_weight_for_comparison'] is True,
        'features': bool(c['similarity']['features']) and set(c['similarity']['features']) <= {'height_cm','weight_kg','body_type'},
        'distance': c['similarity']['distance'] == 'weighted_mean_of_absolute_scaled_numeric_differences_and_nominal_mismatch',
        'neighbour_weight': c['similarity']['neighbour_weight'] == '1 / (1 + distance)',
        'missing_features': c['similarity']['missing_features'] == 'exclude_from_distance_denominator_not_zero_fill',
        'k': c['similarity']['k'] > 0,
        'weights': all(v > 0 for v in c['similarity']['feature_weights'].values()),
        'text_selection': c['text_branch']['selection'] == 'same_item_same_size_most_recent_eligible_with_stable_tie_breaker',
        'hidden_historical_fields': not c['text_branch']['historical_fit_labels_visible'] and not c['text_branch']['historical_ratings_visible'],
        'label_ties': set(c['evaluation']['label_tie_breaker']) == set(LABELS) and len(c['evaluation']['label_tie_breaker']) == 3,
        'retries': c['runtime']['max_schema_retries_per_role'] in (0,1),
        'sampling': c['evaluation']['sample_without_replacement'] and c['evaluation']['sampling'] == 'uniform_random_test_rows_without_using_labels',
        'protected_test': not c['evaluation']['test_labels_available_to_runtime_agents'] and not c['evaluation']['test_driven_prompt_tuning'],
        'positive_budgets': all(c['runtime'][k]>0 for k in ('max_input_tokens_per_call','max_output_tokens_per_call','max_model_calls_total','max_total_tokens')),
        'positive_retrieval_limits': c['text_branch']['max_reviews']>0 and c['text_branch']['max_characters_per_review']>0 and c['text_branch']['max_characters_per_heading']>0,
    }
    invalid = [key for key, valid in checks.items() if not valid]
    if invalid:
        raise ValueError('Unsupported or invalid configuration policy: ' + ', '.join(invalid))
    return c

def resolve(path):
    return (ROOT / path).resolve()

def now():
    return datetime.now(timezone.utc).isoformat()

def private_dir(path):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    return path
