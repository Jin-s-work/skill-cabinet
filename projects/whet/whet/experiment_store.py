"""Authoritative, output-independent offline experiment ownership and observations."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import unicodedata
import os
from pathlib import Path
import sqlite3
import tempfile
from .improve import encoded, digest
from .eval_stage2 import regular

ROOT = Path(__file__).resolve().parents[1] / '.tmp/offline-experiments-v2'


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def exposure_keys(rows):
    """Use the same ID/family/NFKC request identity for both exposure roles."""
    return sorted({digest([field,' '.join(unicodedata.normalize('NFKC',row[field]).split())])
                   for row in rows for field in ('case_id','family','request')})


def export(path, value):
    """Create or verify an identical export; never overwrite different evidence."""
    path = regular(path)
    raw = value if isinstance(value, bytes) else (encoded(value) + '\n').encode()
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError('evidence export changed')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write completely before publishing; the global lock serializes all exporters.
    fd, pending = tempfile.mkstemp(prefix='.export-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(pending, path)
    finally:
        os.unlink(pending)



class Store:
    def __init__(self, db):
        self.db = db

    def register(self, output, identity, development_keys):
        """Commit an accepted run and its development exposure together."""
        output = str(regular(output))
        fp = digest(identity)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old = self.db.execute('SELECT identity FROM runs WHERE output=?', (output,)).fetchone()
            if old:
                if old[0] != encoded(identity):
                    raise ValueError('output belongs to different immutable inputs')
            else:
                if Path(output).exists() and any(Path(output).iterdir()):
                    raise ValueError('unregistered/legacy output is read-only; use rescore evidence')
                if self.db.execute('SELECT 1 FROM runs WHERE run=?', (fp,)).fetchone():
                    raise ValueError('same inputs already registered to another output')
                self.db.execute('INSERT INTO runs VALUES (?,?,?,NULL,NULL,NULL)', (fp, output, encoded(identity)))
            self._expose_development(fp, development_keys)
            self.db.commit()
            return fp
        except BaseException:
            self.db.rollback()
            raise

    def get(self, run, column):
        import json
        value = self.db.execute('SELECT ' + column + ' FROM runs WHERE run=?', (run,)).fetchone()[0]
        return json.loads(value) if value is not None else None

    def stage1(self, run, output, *, commit=False):
        """Protect every proposal-ledger byte, including costs and failed reservations."""
        names=('candidate/ledger.json','candidate/result.json','candidate/candidate.diff','provider-send.jsonl')
        snapshot={str(Path(output)/name):file_hash(Path(output)/name) if (Path(output)/name).exists() else None for name in names}
        old=self.db.execute('SELECT body FROM stage1_evidence WHERE run=?',(run,)).fetchone()
        if commit:
            if old and old[0]==encoded(snapshot):return
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO stage1_evidence VALUES (?,?)',(run,encoded(snapshot)))
        elif old and old[0]!=encoded(snapshot):
            raise ValueError('proposal ledger/evidence changed, including usage and cost')

    def pin(self, run, pin, files):
        old = self.get(run, 'pin')
        value = dict(pin=pin, files=files)
        if old is not None:
            if old != value:raise ValueError('candidate/pin changed')
            return
        with self.db:
            self.db.execute('UPDATE runs SET pin=? WHERE run=?', (encoded(value), run))

    def _expose_development(self, run, keys):
        # The caller owns the transaction. No inner commit can publish an orphan.
        if any(self.db.execute('SELECT 1 FROM consumed WHERE key=?',(key,)).fetchone() for key in keys):
            raise ValueError('previous validation cannot be used as development')
        old=self.db.execute('SELECT keys_hash FROM development_sets WHERE run=?',(run,)).fetchone()
        if old:
            if old[0]!=digest(keys):raise ValueError('development exposure changed')
            return
        self.db.executemany('INSERT OR IGNORE INTO development_exposure VALUES (?,?)',[(key,run) for key in keys])
        self.db.execute('INSERT INTO development_sets VALUES (?,?)',(run,digest(keys)))

    def expose_development(self, run, keys):
        """Preserve fail-closed checks for verified historical exposure imports."""
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self._expose_development(run, keys)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def backfill_development(self):
        # R2 already pinned the development hash and input path. Reconstruct only
        # from matching originals; missing/changed history fails closed.
        from .improve import cases
        rows=self.db.execute('SELECT run,identity FROM runs WHERE run NOT IN (SELECT run FROM development_sets)').fetchall()
        for run,raw in rows:
            identity=json.loads(raw)
            original=cases(identity['paths']['dev'])
            if digest(original)!=identity['dev']:
                raise ValueError('restore original development input for exposure upgrade')
            self.expose_development(run,exposure_keys(original))

    def consume(self, run, keys, validation):
        """All ownership claims and the validation snapshot commit together."""
        self.db.execute('BEGIN IMMEDIATE')
        try:
            for key in keys:
                if self.db.execute('SELECT 1 FROM development_exposure WHERE key=?',(key,)).fetchone():
                    raise ValueError('previous development cannot be used as validation')
                old = self.db.execute('SELECT owner FROM consumed WHERE key=?', (key,)).fetchone()
                if old and old[0] != run:
                    raise ValueError('validation ID/family/request already exposed')
            old = self.get(run, 'validation')
            if old is not None:
                if old != validation:raise ValueError('validation snapshot changed')
                if all(self.db.execute('SELECT owner FROM consumed WHERE key=?',(key,)).fetchone()==(run,) for key in keys):
                    self.db.commit()
                    return
            self.db.executemany('INSERT OR IGNORE INTO consumed VALUES (?,?)', [(key, run) for key in keys])
            self.db.execute('UPDATE runs SET validation=? WHERE run=?', (encoded(validation), run))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def observe(self, run, side, meta, rows):
        """Only append missing keys. Even an incomplete/failed observation is immutable."""
        current = {encoded([r.case_id, r.round_number]): encoded(r.__dict__) for r in rows}
        old_meta = self.db.execute('SELECT body FROM metadata WHERE run=? AND side=?', (run, side)).fetchone()
        if old_meta and old_meta[0] != encoded(meta):
            raise ValueError('recorded configuration/state changed')
        old = dict(self.db.execute('SELECT key,body FROM observations WHERE run=? AND side=?', (run, side)))
        if any(key not in current or current[key] != body for key, body in old.items()):
            raise ValueError('existing observation replaced or removed')
        if old_meta and old == current:return
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO metadata VALUES (?,?,?)', (run, side, encoded(meta)))
            self.db.executemany('INSERT OR IGNORE INTO observations VALUES (?,?,?,?)', [(run, side, k, v) for k, v in current.items()])

    def finish(self, run, report):
        old = self.get(run, 'report')
        if old is not None:
            if old != report:raise ValueError('completed measurement is immutable')
            return
        with self.db:
            self.db.execute('UPDATE runs SET report=? WHERE run=?', (encoded(report), run))


@contextmanager
def locked():
    root = regular(ROOT)
    root.mkdir(parents=True, exist_ok=True)
    with (root / 'store.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        db = sqlite3.connect(root / 'experiments.sqlite', timeout=30)
        try:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS runs (run TEXT PRIMARY KEY, output TEXT UNIQUE NOT NULL,
                    identity TEXT NOT NULL, pin TEXT, validation TEXT, report TEXT);
                CREATE TABLE IF NOT EXISTS consumed (key TEXT PRIMARY KEY, owner TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS development_exposure (key TEXT, run TEXT, PRIMARY KEY(key,run));
                CREATE TABLE IF NOT EXISTS development_sets (run TEXT PRIMARY KEY, keys_hash TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS stage1_evidence (run TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS metadata (run TEXT, side TEXT, body TEXT NOT NULL, PRIMARY KEY(run,side));
                CREATE TABLE IF NOT EXISTS observations (run TEXT, side TEXT, key TEXT, body TEXT NOT NULL,
                    PRIMARY KEY(run,side,key));
            ''')
            yield Store(db)
        finally:
            db.close()
