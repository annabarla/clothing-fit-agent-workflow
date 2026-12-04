"""Audit the original JSON Lines file; export aggregates, never raw reviews or IDs.

Run from any directory: python3 src/01_audit_data.py
Uses the Python standard library only. No model or network calls.
"""

import csv
import hashlib
import json
import platform
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/renttherunway_final_data.json"
OUT = ROOT / "results"
EXPECTED_FIELDS = [
    "fit", "user_id", "bust size", "item_id", "weight", "rating", "rented for",
    "review_text", "body type", "review_summary", "category", "height", "size",
    "age", "review_date",
]


def missing(value):
    return value is None or (isinstance(value, str) and not value.strip())


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_csv(name, fieldnames, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    digest_before = file_digest(RAW)
    total = blank_lines = invalid_json = non_object_rows = duplicate_rows = 0
    fields = Counter()
    explicit_missing = Counter()
    types = defaultdict(Counter)
    distributions = {key: Counter() for key in ["fit", "category", "rented for", "body type"]}
    identifiers = {key: set() for key in ["user_id", "item_id"]}
    seen_rows = set()
    dates = []
    invalid_dates = nonnumeric_sizes = 0
    sizes = []
    dress_rows = dress_wedding_rows = 0
    complete_profiles = 0
    profile_fields = ["height", "weight", "bust size", "body type"]
    with RAW.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                blank_lines += 1
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                invalid_json += 1
                continue
            if not isinstance(row, dict):
                non_object_rows += 1
                continue
            total += 1
            fingerprint = hashlib.sha256(
                json.dumps(row, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).digest()
            if fingerprint in seen_rows:
                duplicate_rows += 1
            seen_rows.add(fingerprint)
            for key, value in row.items():
                fields[key] += 1
                types[key][type(value).__name__] += 1
                if missing(value):
                    explicit_missing[key] += 1
            for key, counter in distributions.items():
                value = row.get(key)
                counter["<missing>" if missing(value) else str(value)] += 1
            for key, values in identifiers.items():
                if not missing(row.get(key)):
                    values.add(str(row[key]))
            if all(not missing(row.get(key)) for key in profile_fields):
                complete_profiles += 1
            if row.get("category") == "dress":
                dress_rows += 1
                dress_wedding_rows += int(row.get("rented for") == "wedding")
            if not missing(row.get("review_date")):
                try:
                    dates.append(datetime.strptime(row["review_date"], "%B %d, %Y").date())
                except (ValueError, TypeError):
                    invalid_dates += 1
            if not missing(row.get("size")):
                if isinstance(row["size"], (int, float)) and not isinstance(row["size"], bool):
                    sizes.append(row["size"])
                else:
                    nonnumeric_sizes += 1

    # A second pass uses a different counting route; it does not call the audit loop.
    with RAW.open(encoding="utf-8") as source:
        independent_rows = [json.loads(line) for line in source if line.strip()]
    independent_fit = Counter(row.get("fit", "<missing>") for row in independent_rows)
    independent_total = len(independent_rows)
    independent_missing = {
        key: sum(key not in row or missing(row[key]) for row in independent_rows)
        for key in EXPECTED_FIELDS
    }
    del independent_rows

    schema = []
    for key in sorted(set(EXPECTED_FIELDS) | set(fields)):
        absent = total - fields[key]
        count_missing = absent + explicit_missing[key]
        schema.append({
            "column": key,
            "present_rows": fields[key],
            "absent_keys": absent,
            "null_or_blank": explicit_missing[key],
            "total_missing": count_missing,
            "missing_pct": round(100 * count_missing / total, 4) if total else None,
            "python_types": json.dumps(dict(types[key]), sort_keys=True),
        })
    write_csv("01_column_audit.csv", list(schema[0]), schema)
    for field, counter in distributions.items():
        write_csv("01_" + field.replace(" ", "_") + "_counts.csv",
                  ["value", "count", "share_pct"],
                  [{"value": value, "count": count, "share_pct": round(100 * count / total, 4)}
                   for value, count in counter.most_common()])
    digest_after = file_digest(RAW)
    validation = [
        {"check": "Original bytes unchanged by audit", "passed": digest_before == digest_after},
        {"check": "All nonblank lines parse as JSON objects",
         "passed": invalid_json == 0 and non_object_rows == 0},
        {"check": "Second pass agrees on record count", "passed": total == independent_total},
        {"check": "Second pass agrees on fit label counts",
         "passed": dict(distributions["fit"]) == dict(independent_fit)},
        {"check": "Second pass agrees on missingness",
         "passed": all(x["total_missing"] == independent_missing[x["column"]]
                       for x in schema if x["column"] in EXPECTED_FIELDS)},
        {"check": "Fit labels restricted to small, fit, large",
         "passed": set(distributions["fit"]).issubset({"small", "fit", "large"})},
        {"check": "Observed field set equals the 15 documented fields",
         "passed": set(fields) == set(EXPECTED_FIELDS)},
    ]
    summary = {
        "source": "data/raw/renttherunway_final_data.json",
        "script": "src/01_audit_data.py",
        "format": "JSON Lines (one JSON object per nonblank line), not a JSON array",
        "rows": total,
        "columns": len(fields),
        "unique_users": len(identifiers["user_id"]),
        "unique_items": len(identifiers["item_id"]),
        "raw_bytes": RAW.stat().st_size,
        "sha256_before": digest_before,
        "sha256_after": digest_after,
        "blank_lines": blank_lines,
        "invalid_json_lines": invalid_json,
        "non_object_rows": non_object_rows,
        "exact_duplicate_rows_beyond_first": duplicate_rows,
        "fit_counts": dict(distributions["fit"]),
        "full_file_majority_label_share": max(distributions["fit"].values()) / total,
        "majority_share_warning": "Descriptive full-file share; NOT held-out model performance.",
        "dress_rows_exact_category": dress_rows,
        "dress_wedding_rows_exact_category_and_occasion": dress_wedding_rows,
        "rows_with_all_four_profile_fields_present": complete_profiles,
        "profile_fields": profile_fields,
        "profile_warning": "Nonmissing is not the same as valid or suitable for prediction.",
        "review_date_min": str(min(dates)) if dates else None,
        "review_date_max": str(max(dates)) if dates else None,
        "invalid_nonmissing_dates": invalid_dates,
        "numeric_size_min": min(sizes) if sizes else None,
        "numeric_size_max": max(sizes) if sizes else None,
        "nonnumeric_nonmissing_sizes": nonnumeric_sizes,
        "size_warning": "Numeric dataset encoding; mapping to retail sizes has not been verified.",
        "rows_removed": 0,
        "cleaning_status": "No rows filtered, dropped, merged, imputed or recoded.",
        "runtime": {"python": platform.python_version(), "network_or_model_calls": 0},
        "validation": validation,
    }
    (OUT / "01_audit_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [
        "# Initial data audit — Rent the Runway", "",
        "Status: data inspection only. No prediction model, agent pipeline or train/test split has been run.", "",
        "Source: `data/raw/renttherunway_final_data.json`. All counts below are generated by `src/01_audit_data.py`.", "",
        "| Measure | Observed value |", "| --- | ---: |",
        f"| Review records | {total:,} |", f"| Columns in the union of observed keys | {len(fields)} |",
        f"| Distinct user IDs, counted without printing them | {summary['unique_users']:,} |",
        f"| Distinct item IDs, counted without printing them | {summary['unique_items']:,} |",
        f"| Exact duplicate records beyond the first | {duplicate_rows:,} |",
        f"| Records with category exactly `dress` | {dress_rows:,} |",
        f"| Of these, occasion exactly `wedding` | {dress_wedding_rows:,} |",
        f"| All four profile fields present | {complete_profiles:,} |", "",
        f"Review dates: {summary['review_date_min']} to {summary['review_date_max']}. These are review dates, not necessarily rental dates.", "",
        "## Outcome distribution", "", "| Label | Records | Share |", "| --- | ---: | ---: |",
    ]
    for value, count in distributions["fit"].most_common():
        lines.append(f"| {value} | {count:,} | {100 * count / total:.2f}% |")
    lines += ["", "These are full-dataset descriptive statistics. Predicting the majority class on all rows is not an evaluated model. Compute baselines again after freezing the split, using training data only to choose the label.", "",
              "## Missing values", "", "An absent key, null, or blank string counts as missing. No missing values have been filled.", "",
              "| Column | Missing records | Share |", "| --- | ---: | ---: |"]
    for entry in schema:
        lines.append(f"| `{entry['column']}` | {entry['total_missing']:,} | {entry['missing_pct']:.2f}% |")
    lines += ["", "## Interpretation and next steps", "",
        "- Each row is one review record; a person can appear more than once.",
        "- `fit` is self-reported fit satisfaction for the size actually rented, not an objective body measurement.",
        "- Predicting a new rental must exclude that rental's own review_text, review_summary, rating and fit label.",
        "- Other renters' reviews can become evidence after the split is fixed and temporal availability is controlled.",
        "- Preserve item identity and rented size when matching evidence. Similar bodies across unrelated garments are not enough.",
        "- The numeric size field needs a documented mapping before it can become a retail size recommendation.",
        "- Self-reported profile fields require parsing and range checks. Four fields being present does not establish validity.",
        "- No filtering to dresses or weddings has been applied; those counts only describe feasible scope.", "",
        "## Automated verification completed", ""]
    lines.extend(f"- {'PASS' if item['passed'] else 'FAIL'}: {item['check']}." for item in validation)
    lines += ["", "The second pass is a programmatic cross-check written in the same coding session. It does not replace a student hand-check or an independent audit.", "",
              "No raw IDs, profile records or review text are included in this report. No records have been sent by this script to a model or network service.", ""]
    (OUT / "01_data_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if not all(item["passed"] for item in validation):
        raise SystemExit("Audit validation failed; inspect results before continuing.")


if __name__ == "__main__":
    main()
