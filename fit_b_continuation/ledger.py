"""New ledger projection with carried known usage and explicit unknown consumption.

Original ledger is only read during preparation. The original halt is retained
as historical evidence, never cleared or relabelled as reconciled. New unresolved
conditions still halt this continuation.
"""
from pathlib import Path
import sqlite3
from fit_b.common import read_json, digest, canonical
from fit_b_final.store import Ledger, Halt


class ContinuationLedger(Ledger):
    def __init__(self, path, config, seed):
        self.seed = seed
        self.allowed_refs = frozenset(seed['remaining_case_refs'])
        super().__init__(path, config)
        with self.lock, self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS unknown_consumption (
                attempt_id TEXT PRIMARY KEY, origin TEXT NOT NULL,
                actual_total_tokens INTEGER DEFAULT NULL CHECK(actual_total_tokens IS NULL),
                reason TEXT NOT NULL)''')
            marker = db.execute("SELECT value FROM meta WHERE key='continuation_seed_sha256'").fetchone()
            if marker:
                if marker['value'] != digest(seed): raise Halt('Continuation usage seed changed')
            else:
                if db.execute('SELECT COUNT(*) FROM attempts').fetchone()[0] or int(db.execute("SELECT value FROM meta WHERE key='tokens'").fetchone()[0]):
                    raise Halt('Nonempty unseeded ledger: never reset or double seed')
                for row in seed['original_attempts']:
                    keys = list(row)
                    db.execute('INSERT INTO attempts (' + ','.join(keys) + ') VALUES (' + ','.join('?' for _ in keys) + ')', list(row.values()))
                for key, value in [('tokens', seed['known_tokens']), ('updates', seed['known_updates']),
                                   ('historical_parent_halt', seed['original_halt']),
                                   ('continuation_seed_sha256', digest(seed))]:
                    db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (key, str(value)))
                # This is a new phase halt field, not an UPDATE of the parent's
                # halted state. The original interrupted row remains unchanged.
                db.execute('INSERT INTO unknown_consumption VALUES (?,?,NULL,?)',
                           (seed['unknown_attempt_id'], 'ORIGINAL_CARRIED_NO_RETRY', seed['unknown_reason']))

    def snapshot(self):
        value = super().snapshot()
        with self.db() as db:
            unknown = [dict(r) for r in db.execute('SELECT * FROM unknown_consumption ORDER BY attempt_id')]
        known = value['observed_tokens']
        value.update({'known_cumulative_tokens': known, 'actual_total_tokens_exact': None,
            'unknown_consumption': unknown, 'unknown_consumption_count': len(unknown),
            'total_usage_statement': str(known) + ' known tokens + unquantified consumption of ' + str(len(unknown)) + ' interrupted call(s)',
            'historical_parent_halt': self.seed['original_halt'],
            'counter_scope': 'Original final experiment plus this continuation; all known usage carried, unknown actual consumption retained',
            'monitored_budget_interpretation': 'Known-token monitoring only; true total/remaining budget cannot be certified while unknown consumption persists'})
        return value

    def reserve(self, ref, role, ordinal):
        # Even a caller bypassing case-checkpoint reuse cannot repeat A3/53 or
        # call any carried case/role. This check precedes the base cache lookup.
        if ref not in self.allowed_refs: raise Halt('Carried case is terminal; no original role/call may be repeated')
        return super().reserve(ref, role, ordinal)

    def uncertain(self, identity, message):
        super().uncertain(identity, message)
        with self.lock, self.db() as db:
            db.execute('INSERT OR IGNORE INTO unknown_consumption VALUES (?,?,NULL,?)',
                       (identity, 'NEW_UNRESOLVED_STOP_CONTINUATION', message))

    def new_unknown(self):
        return [r for r in self.snapshot()['unknown_consumption'] if r['origin'] != 'ORIGINAL_CARRIED_NO_RETRY']
