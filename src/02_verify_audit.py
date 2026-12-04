"""Recompute headline audit counts using an in-memory SQLite database.

This is a second computational implementation, not an independent human check.
Only aggregate counts are exported. No model or network calls.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/raw/renttherunway_final_data.json'
RESULTS = ROOT / 'results'


def records():
    with RAW.open(encoding='utf-8') as source:
        for line in source:
            if line.strip():
                row = json.loads(line)
                canonical = json.dumps(row, sort_keys=True, ensure_ascii=False)
                yield (row.get('user_id'), row.get('item_id'), row.get('fit'),
                       hashlib.sha256(canonical.encode()).hexdigest())


def main():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE reviews (person TEXT, garment TEXT, fit TEXT, fingerprint TEXT)')
        db.executemany('INSERT INTO reviews VALUES (?, ?, ?, ?)', records())
        total, users, items, distinct_rows = db.execute(
            'SELECT COUNT(*), COUNT(DISTINCT person), COUNT(DISTINCT garment), '
            'COUNT(DISTINCT fingerprint) FROM reviews'
        ).fetchone()
        fit = dict(db.execute('SELECT fit, COUNT(*) FROM reviews GROUP BY fit'))
    audit = json.loads((RESULTS / '01_audit_summary.json').read_text())
    observed = {'rows': total, 'unique_users': users, 'unique_items': items,
                'exact_duplicate_rows_beyond_first': total - distinct_rows, 'fit_counts': fit}
    checks = [{'measure': key, 'audit': audit[key], 'sql_recount': value,
               'passed': audit[key] == value} for key, value in observed.items()]
    report = {'script': 'src/02_verify_audit.py', 'method': 'Second implementation: SQLite COUNT and GROUP BY',
              'checks': checks, 'all_passed': all(c['passed'] for c in checks),
              'limitation': 'Both scripts were written in the same AI-assisted session; student checks remain pending.'}
    (RESULTS / '02_verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    if not report['all_passed']:
        raise SystemExit('The audit and SQL recount disagree.')


if __name__ == '__main__':
    main()
