"""Durable experiment checkpoints and cumulative observed usage, never gold."""
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import threading
from fit_b.common import canonical, now
from fit_b.runtime import RuntimeFailure


class Halt(RuntimeFailure): pass
class Pause(RuntimeFailure): pass


def atomic_json(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f'.tmp-{threading.get_ident()}')
    with temporary.open('w') as stream:
        os.chmod(temporary, 0o600)
        stream.write(canonical(value) + '\n'); stream.flush(); os.fsync(stream.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try: os.fsync(descriptor)
    finally: os.close(descriptor)


def append_event(path, event):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        os.chmod(path, 0o600)
        stream.write(canonical(event) + '\n'); stream.flush(); os.fsync(stream.fileno())


class RunLock:
    def __init__(self, path): self.path = Path(path)
    def __enter__(self):
        self.stream = self.path.open('a+')
        try: fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.stream.close(); raise Halt('Another process owns this experiment') from None
        return self
    def __exit__(self, *args): self.stream.close()


class Ledger:
    def __init__(self, path, config):
        self.path = Path(path); self.config = config; self.lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
 id TEXT PRIMARY KEY, case_ref TEXT NOT NULL, role TEXT NOT NULL, ordinal INTEGER NOT NULL,
 state TEXT NOT NULL, expected_updates INTEGER NOT NULL, tokens INTEGER NOT NULL DEFAULT 0,
 updates INTEGER NOT NULL DEFAULT 0, response_accounted INTEGER NOT NULL DEFAULT 0,
 transport_complete INTEGER NOT NULL DEFAULT 0, error TEXT, updated_at TEXT NOT NULL,
 UNIQUE(case_ref,role,ordinal));''')
            for key, value in [('tokens', '0'), ('updates', '0'), ('halt', '')]:
                db.execute('INSERT OR IGNORE INTO meta VALUES (?,?)', (key, value))
        os.chmod(self.path, 0o600)

    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA synchronous=FULL')
        return db

    def snapshot(self):
        with self.db() as db:
            meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
            counts = db.execute('SELECT COUNT(*) AS n,COALESCE(SUM(expected_updates),0) AS r FROM attempts').fetchone()
            states = {r['state']: r['n'] for r in db.execute('SELECT state,COUNT(*) AS n FROM attempts GROUP BY state')}
        return {'observed_tokens': int(meta['tokens']), 'observed_usage_updates': int(meta['updates']),
                'reserved_role_attempts': counts['n'], 'reserved_usage_updates': counts['r'],
                'halt': meta['halt'], 'attempt_states': states,
                'counter_scope': 'This final experiment, cumulative across resumptions; pilots excluded'}

    def attempts(self, ref, role):
        with self.db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM attempts WHERE case_ref=? AND role=? ORDER BY ordinal', (ref, role))]

    def get(self, identity):
        with self.db() as db:
            return dict(db.execute('SELECT * FROM attempts WHERE id=?', (identity,)).fetchone())

    def reserve(self, ref, role, ordinal):
        if role not in ('A1', 'A2', 'A3') or ordinal not in (1, 2): raise Halt('Role attempt policy violation')
        identity = ref + '__' + role + '__' + str(ordinal)
        expected = 2 if role in ('A1', 'A2') and ordinal == 1 else 1
        with self.lock, self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM attempts WHERE id=?', (identity,)).fetchone()
            if row: return dict(row)
            meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
            if meta['halt']: raise Halt('Experiment stopped: ' + meta['halt'])
            if ordinal == 2:
                prior = db.execute('SELECT state FROM attempts WHERE case_ref=? AND role=? AND ordinal=1', (ref, role)).fetchone()
                if prior is None or prior['state'] != 'INVALID':
                    raise Halt('Only one mechanical-validation repair is permitted')
            if int(meta['tokens']) >= self.config['runtime']['max_total_tokens']: raise Halt('Experiment token target exhausted')
            n, reserved = db.execute('SELECT COUNT(*),COALESCE(SUM(expected_updates),0) FROM attempts').fetchone()
            case_n = db.execute('SELECT COUNT(*) FROM attempts WHERE case_ref=?', (ref,)).fetchone()[0]
            if n >= self.config['native_codex']['maximum_role_turns'] or case_n >= 6:
                raise Halt('Role-attempt cap exhausted')
            if reserved + expected > self.config['runtime']['max_model_calls_total'] or int(meta['updates']) >= self.config['runtime']['max_model_calls_total']:
                raise Halt('Observed-update/reservation cap exhausted')
            db.execute('INSERT INTO attempts(id,case_ref,role,ordinal,state,expected_updates,updated_at) VALUES (?,?,?,?,?,?,?)',
                       (identity, ref, role, ordinal, 'RESERVED', expected, now()))
        return self.get(identity)

    def state(self, identity, state, error=None):
        with self.lock, self.db() as db:
            db.execute('UPDATE attempts SET state=?,error=?,updated_at=? WHERE id=?', (state, error, now(), identity))

    def dispatched(self, identity): self.state(identity, 'DISPATCHED')

    def stop(self, reason):
        with self.lock, self.db() as db:
            db.execute("UPDATE meta SET value=? WHERE key='halt' AND value=''", (reason,))

    def complete(self, identity):
        with self.lock, self.db() as db:
            db.execute('UPDATE attempts SET transport_complete=1,state=?,updated_at=? WHERE id=?', ('TRANSPORT_COMPLETE', now(), identity))

    def observe(self, identity, total, final_message_seen=False):
        value = total['totalTokens']
        with self.lock, self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM attempts WHERE id=?', (identity,)).fetchone()
            if value < row['tokens']:
                db.execute("UPDATE meta SET value='USAGE_COUNTER_REGRESSION' WHERE key='halt'")
                failure = 'Usage counter regressed'
            elif value == row['tokens']:
                return
            else:
                delta = value - row['tokens']
                db.execute('UPDATE attempts SET tokens=?,updates=updates+1,response_accounted=?,updated_at=? WHERE id=?',
                           (value, int(final_message_seen), now(), identity))
                db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+? WHERE key='tokens'", (delta,))
                db.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='updates'")
                meta = {r['key']: r['value'] for r in db.execute('SELECT * FROM meta')}
                failure = ''
                if int(meta['tokens']) > self.config['runtime']['max_total_tokens']: failure = 'TOKEN_TARGET_EXCEEDED'
                if int(meta['updates']) > self.config['runtime']['max_model_calls_total']: failure = 'OBSERVED_UPDATE_TARGET_EXCEEDED'
                if failure: db.execute("UPDATE meta SET value=? WHERE key='halt'", (failure,))
        if failure: raise Halt(failure)

    def fail(self, identity, message):
        row = self.get(identity)
        if row['state'] == 'DISPATCHED' and not row['transport_complete'] and not row['response_accounted']:
            self.uncertain(identity, message)
        else: self.state(identity, 'FAILED', message)

    def uncertain(self, identity, message):
        with self.lock, self.db() as db:
            db.execute('UPDATE attempts SET state=?,error=?,updated_at=? WHERE id=?', ('INTERRUPTED_UNKNOWN_USAGE', message, now(), identity))
            db.execute("UPDATE meta SET value='UNRECONCILED_INFLIGHT_USAGE' WHERE key='halt'")

    def reconcile_orphans(self):
        with self.db() as db:
            rows = list(db.execute("SELECT * FROM attempts WHERE state='DISPATCHED'"))
        for row in rows:
            if row['response_accounted']:
                # Raw final response and its usage are durable. Validation still
                # checks quota/schema before accepting; never request it again.
                self.state(row['id'], 'RESPONSE_RECOVERABLE')
            else: self.uncertain(row['id'], 'Process ended during a dispatched turn; do not regenerate it')

    def replay_journals(self, run):
        with self.db() as db: rows = [dict(r) for r in db.execute('SELECT * FROM attempts')]
        for row in rows:
            directory = Path(run) / 'cases' / row['case_ref'] / 'attempts' / row['role'] / str(row['ordinal'])
            path = directory / 'usage.live.jsonl'
            if path.exists():
                for line in path.read_text().splitlines(keepends=True):
                    if not line.endswith('\n'): break  # torn final journal write is not an observation
                    usage = json.loads(line)
                    if usage['total']['totalTokens'] > self.get(row['id'])['tokens']:
                        try: self.observe(row['id'], usage['total'], usage.get('final_message_seen', False))
                        except Halt:
                            # Persist every known observation even after a budget overrun;
                            # dispatch remains blocked by the durable halt flag.
                            pass
            if (directory / 'transport_completion.json').exists() and row['state'] in ('RESERVED', 'DISPATCHED'):
                self.complete(row['id'])
