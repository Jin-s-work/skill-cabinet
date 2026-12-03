"""Regression tests for conflicting event contents sent by two real adapter CLIs."""
import errno
import json
import os
import sqlite3
import subprocess
import tempfile
import time
import unittest
import uuid
from contextlib import ExitStack, closing
from pathlib import Path

from _test_workspace import workspace


PRODUCT = Path(__file__).resolve().parents[1]
CLI = str(PRODUCT / 'whet-skills')
CONFLICT = dict(error='event_conflict_or_invalid', conflicts=1, committed=0, retry_line=1)


def read_rows(db):
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute('SELECT * FROM events')]


def stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.communicate()


def connect_writer(fifo, proc):
    # A FIFO writer can connect only once this adapter opens its event input.
    deadline = time.monotonic() + 20
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            return os.fdopen(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK), 'wb', buffering=0)
        except OSError as exc:
            if exc.errno != errno.ENXIO:
                raise
            time.sleep(0.005)
    raise RuntimeError(f'adapter did not reach its input: {proc.args!r}, exit={proc.poll()}')


class AdapterConflictTests(unittest.TestCase):
    def verify_trial(self, work, mode, number, first):
        """Run one fresh two-client scenario, retaining observations for the QA report."""
        work.mkdir()
        env = dict(PATH=os.environ['PATH'], HOME=str(work), TMPDIR=str(work), LANG='en_US.UTF-8',
                   PYTHONDONTWRITEBYTECODE='1')
        team = work / 'team'
        db = (team if mode == 'project' else work) / 'events.db'
        args = [CLI, 'adapter', '--db', str(db)]
        if mode == 'project':
            subprocess.run([CLI, 'project', 'init', '--dir', str(team), '--skills', str(PRODUCT / 'skills')],
                           env=env, cwd=PRODUCT, capture_output=True, check=True, timeout=20)
            args.extend(['--project', str(team)])
        event = dict(event_id=str(uuid.uuid4()), ts='2026-11-01T00:00:00Z', source='mock',
                     skill_id='doc-summary', version='v1', model='local-a', status='ok',
                     latency_ms=10, tokens_in=100, tokens_out=20, error_code=None)
        inputs = {'A': event, 'B': dict(event, tokens_in=999)}
        processes, writers, calls = {}, {}, {}
        order = ('A', 'B') if number % 2 else ('B', 'A')
        first_rows = None
        with ExitStack() as stack:
            for label in order:
                path = work / (label + '.jsonl')
                os.mkfifo(path, 0o600)
                proc = subprocess.Popen(args + ['--events', str(path)], cwd=PRODUCT, env=env,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True)
                stack.callback(stop, proc)
                processes[label] = proc
            for label in order:
                writer = stack.enter_context(connect_writer(work / (label + '.jsonl'), processes[label]))
                writers[label] = writer
                writer.write((json.dumps(inputs[label]) + '\n').encode())
            # Both adapters now have their inputs, but read_text() needs EOF to return.
            initial_rows = read_rows(db)
            self.assertEqual(initial_rows, [])
            if first is None:
                with closing(sqlite3.connect(db)) as gate:
                    gate.execute('BEGIN IMMEDIATE')
                    for label in order:
                        writers[label].close()
                    # While the write lock is held neither adapter can commit or return.
                    for proc in processes.values():
                        try:
                            proc.wait(timeout=0.05)
                        except subprocess.TimeoutExpired:
                            continue
                        self.fail(f'adapter exited before write lock release: {proc.args}, exit={proc.returncode}')
                    gate.rollback()
            else:
                second = 'B' if first == 'A' else 'A'
                writers[first].close()
                self.assertEqual(processes[first].wait(timeout=20), 0)
                self.assertIsNone(processes[second].poll())
                first_rows = read_rows(db)
                self.assertEqual(first_rows, [inputs[first]])
                writers[second].close()
            for label, proc in processes.items():
                out, err = proc.communicate(timeout=20)
                calls[label] = dict(argv=proc.args, exit=proc.returncode, stdout=out, stderr=err)
        self.assertCountEqual([c['exit'] for c in calls.values()], [0, 2], calls)
        winner = next(label for label, call in calls.items() if call['exit'] == 0)
        loser = 'B' if winner == 'A' else 'A'
        self.assertEqual(calls[winner]['stderr'], '', calls)
        self.assertEqual(calls[loser]['stdout'], '', calls)
        self.assertEqual(json.loads(calls[loser]['stderr']), CONFLICT, calls)
        final_rows = read_rows(db)
        self.assertEqual(final_rows, [inputs[winner]])
        if first is not None:
            self.assertEqual(winner, first)
            self.assertEqual(final_rows, first_rows)
        return dict(mode=mode, trial=number, release=first or 'contended', launch_order=order,
                    inputs=inputs, winner=winner, calls=calls, rows_before=initial_rows,
                    first_committed=first_rows, rows_after=final_rows)

    def check_fresh_db(self, mode, first=None):
        with tempfile.TemporaryDirectory(dir=workspace(PRODUCT)) as directory:
            self.verify_trial(Path(directory) / 'trial', mode, 1, first)

    def test_standalone_contended(self):
        self.check_fresh_db('standalone')

    def test_standalone_a_commits_first(self):
        self.check_fresh_db('standalone', 'A')

    def test_standalone_b_commits_first(self):
        self.check_fresh_db('standalone', 'B')

    def test_project_contended(self):
        self.check_fresh_db('project')

    def test_project_a_commits_first(self):
        self.check_fresh_db('project', 'A')

    def test_project_b_commits_first(self):
        self.check_fresh_db('project', 'B')
