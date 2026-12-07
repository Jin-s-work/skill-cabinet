"""Isolated local terminal completions. No attribution inferred from model selections."""
from contextlib import closing
import argparse,json,sqlite3,hashlib,html,re
from pathlib import Path
FIELDS='event_id task_id ts status exit_code skill_id version model tokens_in tokens_out latency_ms'.split()
def run(argv):
 p=argparse.ArgumentParser(description='Two fixed synthetic task fixture only; not a general host or skill adapter');p.add_argument('--dir',type=Path,required=True);p.add_argument('--events',type=Path,required=True);p.add_argument('--scope',required=True)
 a=p.parse_args(argv)
 if not re.fullmatch('[a-z0-9-]{1,64}',a.scope):raise ValueError('invalid scope')
 if a.dir.is_symlink():raise ValueError('scope link forbidden')
 root=a.dir.resolve();root.mkdir(parents=True,exist_ok=True)
 for name in ('scope.json','events.db','events.db-wal','events.db-shm','report.html','summary.json','live-scan.json'):
  f=root/name
  if f.is_symlink() or (f.exists() and (not f.is_file() or f.stat().st_nlink!=1)):raise ValueError('scope file forbidden')
 binding=root/'scope.json'
 scope={'scope':a.scope,'kind':'isolated-synthetic-task','collector':'hermes-terminal','model_version':None}
 if binding.exists() and json.loads(binding.read_text())!=scope:raise ValueError('scope mismatch')
 if not binding.exists():binding.write_text(json.dumps(scope))
 with closing(sqlite3.connect(root/'events.db')) as db, db:
  db.execute('PRAGMA journal_mode=WAL')
  db.execute('BEGIN IMMEDIATE')
  db.execute('CREATE TABLE IF NOT EXISTS completions (event_id TEXT PRIMARY KEY, payload TEXT)')
  for raw in a.events.read_text().splitlines():
   event=json.loads(raw);row={k:event[k] for k in FIELDS}
   if row['task_id'] not in ('whet-r2-ok','whet-r2-error') or row['skill_id'] is not None or row['version'] is not None or row['model'] is not None:raise ValueError('unverified attribution')
   if row['event_id']!=hashlib.sha256((a.scope+row['task_id']).encode()).hexdigest():raise ValueError('invalid identity')
   from .telemetry import timestamp
   timestamp(row['ts'])
   if type(row['exit_code']) is not int or row['exit_code'] not in (0,7) or row['status']!=('ok' if row['exit_code']==0 else 'error'):raise ValueError('invalid completion')
   if any(row[k] is not None for k in ('tokens_in','tokens_out','latency_ms')):raise ValueError('host metrics unavailable')
   value=json.dumps(row,sort_keys=True);old=db.execute('SELECT payload FROM completions WHERE event_id=?',(row['event_id'],)).fetchone()
   if old and old[0]!=value:raise ValueError('event conflict')
   db.execute('INSERT OR IGNORE INTO completions VALUES (?,?)',(row['event_id'],value))
  db.commit()
  rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM completions ORDER BY event_id')]
  summary=dict(scope=scope,fixture_tasks=['whet-r2-ok','whet-r2-error'],completion_kind='terminal_command',selection_events=0,skill_executions=None,provenance='historical r2 direct-call observation replay; no new host run',terminal_completions=len(rows),successes=sum(r['status']=='ok' for r in rows),failures=sum(r['status']=='error' for r in rows),skill_attribution='unmeasured',tokens=None,latency=None,cost=None,period='historical short local observation; not 30 days',observed_start=min((r['ts'] for r in rows),default=None),observed_end=max((r['ts'] for r in rows),default=None),ids=[r['event_id'] for r in rows])
  (root/'report.html').write_text('<!doctype html><meta charset="utf-8"><h1>Two fixed synthetic tasks: replay fixture</h1><p>whet-r2-ok / whet-r2-error only. Not a general host adapter or skill execution.</p><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre>')
  (root/'summary.json').write_text(json.dumps(summary,indent=2))
 print('Fixed fixture: whet-r2-ok / whet-r2-error; not skill execution');print(json.dumps(summary));return 0
