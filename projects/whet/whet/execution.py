"""Content-free execution ledger. Explicit registry; never infer selection joins."""
import argparse
from contextlib import contextmanager
from copy import copy, deepcopy
import hashlib
import html
import json
import math
import sqlite3
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from .telemetry import Store, timestamp, EventConflict, safe_path, write_output, execution_writable

SCOPE = ('project_id', 'environment', 'collector', 'collector_version', 'skill_id', 'version', 'source')
FIELDS = (*SCOPE, 'event_id', 'task_id', 'attempt_id', 'correlation_id', 'ts', 'kind', 'status', 'model', 'latency_ms', 'tokens_in', 'tokens_out')

def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'))

def digest(x):
    return hashlib.sha256(canonical(x).encode()).hexdigest()

def validate_registry(registry, skills, project_id=None):
    if set(registry) != {'schema_version', 'scopes'} or registry['schema_version'] != 2:
        raise ValueError('invalid registry')
    if project_id is not None and any(scope['project_id'] != project_id for scope in registry['scopes']):
        raise ValueError('project scope mismatch')
    for scope in registry['scopes']:
        if set(scope) != set(SCOPE) or scope['skill_id'] not in skills or scope['source'] not in {'local-handler', 'synthetic-abc', 'synthetic-load'}:
            raise ValueError('invalid scope')
        if any(type(v) is not str or not v or len(v)>256 for v in scope.values()):
            raise ValueError('invalid scope value')

class Ledger:
    def __init__(self, store, registry, readonly=False):
        self.store, self.db = store, store.db
        self.registry = registry
        validate_registry(registry, store.skills, store.project_id if store.project else None)
        self.public_registry = {'schema_version':2,'scopes':[self.public_scope(s) for s in registry['scopes']]}
        self.legacy=not execution_writable(self.db)
        if readonly and self.legacy and not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
            self.legacy=False  # Empty schema is an unpublished initializer, not legacy data.
        if self.legacy:
            if not readonly:raise ValueError('legacy execution data is read-only')
            return
        if not readonly:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('CREATE TABLE IF NOT EXISTS execution_registry (payload TEXT PRIMARY KEY)')
                old = self.db.execute('SELECT payload FROM execution_registry').fetchall()
                if old and old != [(canonical(self.public_registry),)]: raise ValueError('registry mismatch')
                if not old: self.db.execute('INSERT INTO execution_registry VALUES (?)', (canonical(self.public_registry),))
                self.db.execute('CREATE TABLE IF NOT EXISTS execution_events (event_id TEXT PRIMARY KEY, identity TEXT UNIQUE, payload TEXT NOT NULL)')
                self.db.execute(
                    "CREATE INDEX IF NOT EXISTS execution_attempt_id "
                    "ON execution_events(json_extract(payload,'$.attempt_id'))"
                )
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise
        elif self.exists():
            if self.db.execute('SELECT payload FROM execution_registry').fetchall() != [(canonical(self.public_registry),)]:
                raise ValueError('registry mismatch')

    def exists(self):
        return bool(self.db.execute("SELECT 1 FROM sqlite_master WHERE name='execution_events'").fetchone())

    @staticmethod
    def public_scope(scope):
        return {k:('id-'+digest([k,v])[:24] if k!='source' else v) for k,v in scope.items()}

    def validate(self, event):
        import uuid
        if set(event) != set(FIELDS): raise ValueError('invalid event fields')
        scope = {k:event[k] for k in SCOPE}
        if scope not in self.registry['scopes']: raise ValueError('unregistered scope')
        for k in ('event_id','task_id','attempt_id','correlation_id'):
            if k=='correlation_id' and event[k] is None: continue
            if type(event[k]) is not str or str(uuid.UUID(event[k])) != event[k]: raise ValueError('invalid internal ID')
        if event['model'] not in {None,'local-a','local-b','local-unpriced'}: raise ValueError('invalid model')
        timestamp(event['ts'])
        if event['kind'] not in {'start','finish','coverage-start','coverage-end'}: raise ValueError('invalid kind')
        if event['status'] not in ({'ok','error'} if event['kind']=='finish' else {None}): raise ValueError('invalid status')
        for k in ('latency_ms','tokens_in','tokens_out'):
            if event[k] is not None and (type(event[k]) is not int or not 0 <= event[k] <= 10**12): raise ValueError('invalid metric')
            if event['kind'] != 'finish' and event[k] is not None: raise ValueError('unexpected metric')
        return scope

    def ingest(self, event):
        return self._ingest(event,'manual-record')

    def _ingest(self, event, origin):
        scope = self.validate(event)
        row=dict(event,**self.public_scope(scope),record_origin=origin)
        identity=digest([row[k] for k in (*SCOPE,'task_id','attempt_id','kind')])
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.db.execute('SELECT payload FROM execution_events WHERE event_id=? OR identity=?',(row['event_id'],identity)).fetchall()
            if old:
                if any(r[0]!=canonical(row) for r in old): raise EventConflict('execution conflict')
                self.db.commit();return 'duplicate'
            # All events of an attempt must agree, even across scopes or timestamps.
            peers=[json.loads(r[0]) for r in self.db.execute("SELECT payload FROM execution_events WHERE json_extract(payload,'$.attempt_id')=?",(row['attempt_id'],))]
            if peers and any(any(p[k]!=row[k] for k in (*SCOPE,'task_id','correlation_id','model','record_origin')) for p in peers): raise ValueError('attempt mismatch')
            if row['kind'] in {'finish','coverage-end'}:
                required='start' if row['kind']=='finish' else 'coverage-start'
                before=[p for p in peers if p['kind']==required]
                if len(before)!=1 or before[0]['ts']>row['ts']: raise ValueError('missing or future start')
            elif peers: raise ValueError('attempt already claimed')
            self.db.execute('INSERT INTO execution_events VALUES (?,?,?)',(row['event_id'],identity,canonical(row)))
            self.db.commit();return 'inserted'
        except BaseException:
            self.db.rollback();raise

    def snapshot_rows(self, scope):
        return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM execution_events ORDER BY event_id')]

    def aggregate_rows(self, public):
        return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM execution_events')] if self.exists() else []

    @contextmanager
    def export_read(self):
        """Pin one SQLite read version and prices/registry for one export only."""
        if self.db.in_transaction:raise ValueError('export requires a clean connection')
        query_only=self.db.execute('PRAGMA query_only').fetchone()[0]
        frozen=None
        try:
            self.db.execute('PRAGMA query_only=ON')
            self.db.execute('BEGIN')
            # BEGIN alone is deferred. A real read establishes the WAL snapshot now.
            self.db.execute('SELECT 1 FROM execution_events LIMIT 1' if self.exists() else 'SELECT 1 FROM sqlite_master LIMIT 1').fetchall()
            frozen=ExportLedger(self)
            yield frozen
        finally:
            if frozen is not None:frozen.close_export()
            self.db.rollback()
            self.db.execute('PRAGMA query_only='+str(int(query_only)))

    def snapshot(self, scope, start, end):
        timestamp(start); timestamp(end)
        if start >= end or scope not in self.registry['scopes']: raise ValueError('invalid period/scope')
        if self.legacy or not self.exists():
            from .evidence_contract import utc_now
            future=end>utc_now()
            return dict(schema_version=3, scope=self.public_scope(scope), start=start, end=end,state='legacy-unobserved' if self.legacy else 'unobserved',metrics=None,maintenance={'eligible':False,'future_period':future,'eligibility_reason':'future-period' if future else 'unobserved; not operational approval'})
        rows = self.snapshot_rows(scope)
        scope=self.public_scope(scope)
        rows = [r for r in rows if all(r[k]==v for k,v in scope.items())]
        # Closed coverage intervals only; union adjacent/overlapping intervals.
        intervals=[]
        contributing={}
        for a in rows:
            if a['kind']!='coverage-start': continue
            ends=[b['ts'] for b in rows if b['kind']=='coverage-end' and b['task_id']==a['task_id'] and b['attempt_id']==a['attempt_id'] and b['ts']>a['ts']]
            if ends:
                clipped=(max(start,a['ts']), min(end,min(ends)))
                if clipped[0]<clipped[1]:
                    intervals.append(clipped);contributing[a['event_id']]=a
                    for endrow in rows:
                        if endrow['kind']=='coverage-end' and endrow['task_id']==a['task_id'] and endrow['attempt_id']==a['attempt_id'] and endrow['ts']==min(ends):contributing[endrow['event_id']]=endrow
        cursor=start
        observed=0
        def seconds(a,b): return (datetime.fromisoformat(b.replace('Z','+00:00'))-datetime.fromisoformat(a.replace('Z','+00:00'))).total_seconds()
        for a,b in sorted(intervals):
            if b>max(a,cursor): observed+=seconds(max(a,cursor),b); cursor=b
        complete=observed==seconds(start,end)
        period=[r for r in rows if start<=r['ts']<end]
        starts=[r for r in period if r['kind']=='start']
        finishes=[r for r in period if r['kind']=='finish']
        finished={(r['task_id'],r['attempt_id']) for r in rows if r['kind']=='finish' and r['ts']<end}
        before_window=[r for r in rows if r['kind']=='start' and r['ts']<start and (r['task_id'],r['attempt_id']) not in finished]
        metrics=metric_rows(starts,finishes,finished,before_window,complete,self.store.prices)
        observed_metrics=dict(metrics) if starts or finishes or complete else None
        if not complete:
            metrics=None
        result=dict(schema_version=3,scope=scope,start=start,end=end,state='complete' if complete else 'partial' if observed or starts or finishes else 'unobserved',observed_seconds=observed,metrics=metrics,quantile_method='nearest-rank; completed latency observations',price_version=self.store.prices['version'],selection_join='requires equal non-null correlation_id',event_ids=[r['event_id'] for r in period])
        result['attempts']=[{k:r[k] for k in (*SCOPE,'event_id','task_id','attempt_id','correlation_id','ts','kind','status')} | {'record_origin':r.get('record_origin','legacy')} for r in period if r['kind'] in {'start','finish'}]
        result['incomplete_before_window']=len(before_window)
        result['carried_attempts']=[{k:r[k] for k in ('event_id','task_id','attempt_id','correlation_id','ts')} | {'record_origin':r.get('record_origin','legacy')} for r in before_window]
        result['observed_metrics']=observed_metrics
        result['coverage_intervals']=intervals
        from collections import Counter
        from .evidence_contract import utc_now
        for row in period+before_window:contributing[row['event_id']]=row
        completed_attempts={r['attempt_id'] for r in finishes}
        for row in rows:
            if row['kind']=='start' and row['attempt_id'] in completed_attempts:contributing[row['event_id']]=row
        contributors=list(contributing.values())
        executions=[r for r in contributors if r['kind'] in {'start','finish'}]
        counts=dict(Counter(r.get('record_origin','legacy') for r in contributors))
        execution_counts=dict(Counter(r.get('record_origin','legacy') for r in executions))
        result['provenance_record_ids']=sorted(contributing)
        result['provenance_execution_ids']=sorted(r['event_id'] for r in executions)
        result['provenance']=dict(schema_version=1,kind=scope['source'],coverage='collector-declared closed intervals',operational_30_days_verified=False,event_origins=sorted(counts),manual_records=counts.get('manual-record',0)+counts.get('legacy',0),actual_handler_observation=bool(executions) and set(execution_counts)=={'local-runner'},record_count=len(contributors),origin_counts=counts,execution_records=len(executions),execution_origin_counts=execution_counts)
        future=end>utc_now()
        result['maintenance']=dict(eligible=not future and complete and metrics is not None and metrics['incomplete']==0 and seconds(start,end)==30*86400, calls_definition='completed',calls=metrics['completed'] if metrics else None,successes=metrics['successes'] if metrics else None,snapshot_required=True,future_period=future,eligibility_reason='future-period' if future else 'synthetic-declared-period; not operational approval')
        result['snapshot_id']=digest(result)
        return result

    def correlated_selection(self, selection, execution, *, allow_manual=False):
        if self.legacy or not self.exists():return False
        stored=self.db.execute('SELECT payload FROM execution_events WHERE event_id=?',(execution.get('event_id'),)).fetchone()
        if not stored:return False
        actual=json.loads(stored[0])
        required=(*SCOPE,'event_id','task_id','attempt_id','correlation_id','ts','kind','status','record_origin')
        if any(k not in execution or execution[k]!=actual.get(k) for k in required):return False
        execution=actual
        if execution.get('kind') not in {'start','finish'}:return False
        if execution.get('record_origin')!='local-runner' and not allow_manual:return False
        raw={k:selection.get(k) for k in SCOPE}
        if raw in self.registry['scopes']:
            projected=dict(self.public_scope(raw),correlation_id=selection.get('correlation_id'))
        elif raw in self.public_registry['scopes']:
            projected=selection
        else:return False
        return correlated(projected,execution)

    def invoke(self, scope, handler, *args, task_id=None, attempt_id=None, correlation_id=None, **kwargs):
        import uuid, io, contextlib
        task_id=str(uuid.uuid4()) if task_id is None else task_id
        attempt_id=str(uuid.uuid4()) if attempt_id is None else attempt_id
        def row(kind,status=None):
            return dict(scope,event_id=str(uuid.uuid5(uuid.UUID(attempt_id),kind)),task_id=task_id,attempt_id=attempt_id,correlation_id=correlation_id,ts=now(),kind=kind,status=status,model=None,latency_ms=None,tokens_in=None,tokens_out=None)
        # The committed start is an at-most-once claim. Crashes leave an incomplete
        # attempt; neither restart nor duplicate submission reruns the handler.
        start=row('start')
        self.validate(start)
        public=self.public_scope(scope)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old=self.db.execute("SELECT payload FROM execution_events WHERE json_extract(payload,'$.attempt_id')=?",(attempt_id,)).fetchall()
            if old:
                peers=[json.loads(x[0]) for x in old]
                if not any(p.get('kind')=='start' and p.get('record_origin')=='local-runner' for p in peers) or any(p.get('kind') not in {'start','finish'} or p.get('record_origin')!='local-runner' for p in peers):raise ValueError('attempt is not an execution claim')
                if any(any(p[k]!=v for k,v in dict(public,task_id=task_id,correlation_id=correlation_id).items()) for p in peers): raise ValueError('attempt mismatch')
                self.db.commit();return {'state':'duplicate','attempt_id':attempt_id}
            self.db.execute('INSERT INTO execution_events VALUES (?,?,?)',(start['event_id'],digest([start[k] for k in (*SCOPE,'task_id','attempt_id','kind')]),canonical(dict(start,**public,record_origin='local-runner'))))
            self.db.commit()
        except BaseException:
            self.db.rollback();raise RuntimeError('execution claim failed') from None
        before=time.monotonic_ns();failed=False;result=None
        # Handler output is private; it is never forwarded to process output.
        try:
            with open('/dev/null','w') as sink, contextlib.redirect_stdout(sink),contextlib.redirect_stderr(sink):
                result=handler(*args,**kwargs)
        except BaseException:
            failed=True
        finish=row('finish','error' if failed else 'ok')
        finish['latency_ms']=(time.monotonic_ns()-before)//1000000
        write_failed=False
        try:
            self._ingest(finish,'local-runner')
        except BaseException:
            write_failed=True
        if write_failed:
            raise RuntimeError('execution completion unavailable; do not retry this attempt') from None
        if failed: raise RuntimeError('local handler failed') from None
        return {'state':'completed','attempt_id':attempt_id}

class ExportLedger(Ledger):
    """Private, read-only export session; never a process/global cache."""
    def __init__(self, original):
        self.db=original.db;self.store=copy(original.store)
        self.store.prices=deepcopy(original.store.prices)
        self.store.skills=deepcopy(original.store.skills)
        self.registry=deepcopy(original.registry);self.public_registry=deepcopy(original.public_registry)
        self.legacy=original.legacy;self._closed=False
        self._snapshots={};self._aggregates={};self._buckets=None
    def check_open(self):
        if self._closed:raise ValueError('export session closed')
    def close_export(self):
        self._closed=True;self._snapshots.clear();self._aggregates.clear();self._buckets=None
    def ingest(self,event):raise ValueError('export session is read-only')
    def buckets(self):
        self.check_open()
        if self._buckets is None:
            buckets={}
            for row in super().aggregate_rows([]):
                buckets.setdefault(tuple(row[k] for k in SCOPE),[]).append(row)
            self._buckets={k:tuple(v) for k,v in buckets.items()}
        return self._buckets
    def snapshot_rows(self,scope):
        key=tuple(self.public_scope(scope)[k] for k in SCOPE)
        return sorted(self.buckets().get(key,()),key=lambda r:r['event_id'])
    def aggregate_rows(self,public):
        buckets=self.buckets()
        return [row for scope in public for row in buckets.get(tuple(scope[k] for k in SCOPE),())]
    def snapshot(self,scope,start,end):
        self.check_open();key=canonical([scope,start,end])
        if key not in self._snapshots:self._snapshots[key]=super().snapshot(scope,start,end)
        return deepcopy(self._snapshots[key])
    def cached_aggregate(self,scopes,start,end):
        self.check_open();key=canonical([scopes,start,end])
        if key not in self._aggregates:self._aggregates[key]=_aggregate(self,scopes,start,end)
        return deepcopy(self._aggregates[key])


def maintenance_evidence(snapshot, *, registered, protected, cap, simulation=False, now_value=None):
    """Simulation-only stage-5 projection. Digests never authorize operations."""
    if simulation is not True:raise ValueError('operational evidence consumption unavailable')
    if type(snapshot) is not dict or type(snapshot.get('schema_version')) is not int or snapshot.get('schema_version')!=3:raise ValueError('snapshot schema must be 3')
    from .evidence_contract import utc_now,analysis_clock,validate_provenance,public_scope,snapshot_identity,snapshot_consistency,snapshot_shape,synthetic_fields,SIMULATION_PROVENANCE
    snapshot_shape(snapshot)
    # Reject conflicting top-level claims before projecting any evidence.
    synthetic_fields(snapshot)
    public_scope(snapshot.get('scope'),optional=False)
    snapshot_identity(snapshot.get('snapshot_id'))
    real=utc_now()
    clock=analysis_clock(None if now_value is None else dict(value=timestamp(now_value),injected=True,clock_basis='injected-past-reference',operational_proof=False))
    timestamp(snapshot['start']);timestamp(snapshot['end'])
    if snapshot['end']>real or snapshot['end']>clock['value']:raise ValueError('future snapshot forbidden')
    payload={k:v for k,v in snapshot.items() if k!='snapshot_id'}
    try:
        payload_digest=digest(payload)
    except (TypeError,ValueError):
        raise ValueError('invalid snapshot representation') from None
    maintenance=snapshot.get('maintenance')
    if type(maintenance) is not dict:raise ValueError('invalid maintenance metadata')
    if snapshot.get('snapshot_id')!=payload_digest or maintenance.get('eligible') is not True:
        raise ValueError('ineligible snapshot')
    from datetime import timedelta
    if snapshot.get('state')!='complete' or datetime.strptime(snapshot['end'],'%Y-%m-%dT%H:%M:%SZ')-datetime.strptime(snapshot['start'],'%Y-%m-%dT%H:%M:%SZ')!=timedelta(days=30):raise ValueError('incomplete period')
    metrics=snapshot['metrics']
    if type(metrics) is not dict or metrics.get('incomplete')!=0 or snapshot.get('incomplete_before_window',0)!=0:raise ValueError('unresolved attempts')
    provenance=validate_provenance(snapshot.get('provenance'))
    if provenance['kind']!=snapshot['scope']['source']:raise ValueError('provenance scope/source mismatch')
    snapshot_consistency(snapshot,provenance)
    origins=provenance['event_origins'];manual=provenance['manual_records']
    from .sandbox import POLICY_VERSION, POLICY_FINGERPRINT
    return dict(snapshot_id=snapshot['snapshot_id'],scope=snapshot['scope'],policy_version=POLICY_VERSION,policy_fingerprint=POLICY_FINGERPRINT,registered=registered,protected=protected,cap=cap,
                start=snapshot['start'][:10],end=snapshot['end'][:10],as_of=snapshot['end'][:10],
                collection_ok=True,calls=metrics['completed'],successes=metrics['successes'],cost=metrics['cost_total_usd'],
                simulation=True,operational_30_days_verified=False,manual_records=manual,event_origins=origins,
                evidence_provenance=SIMULATION_PROVENANCE,
                analysis_clock=clock)

def correlated(selection, execution):
    """Explicit optional join; missing correlation never matches."""
    import uuid
    key = selection.get('correlation_id')
    try:
        if not isinstance(key,str) or str(uuid.UUID(key))!=key:return False
    except ValueError:return False
    return bool(key == execution.get('correlation_id') and all(k in selection and k in execution and selection[k] == execution[k] for k in SCOPE))

def now(): return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def render(snapshot):
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Execution snapshot</title><style>pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>실행 관측 · 선택 정확도 아님</h1><p>0: 관측된 0 · null: 미관측/미산정 · USD: 합성 단가 추정</p><pre id="snapshot">'+html.escape(json.dumps(snapshot,ensure_ascii=False,indent=2))+'</pre></html>'

def ingest_with_receipt(a):
    """One run, one fresh receipt. Pending is never evidence of completion."""
    import signal
    import uuid
    from .project import atomic, context
    from .telemetry import SKILLS
    receipt=None; pending=None; pending_inode=None; previous_term=None
    result=dict(schema_version=1,run_id=str(uuid.uuid4()),state='in_progress',stage='preflight',
                new=0,duplicates=0,input_rows=None,first_failure_row=None,unprocessed=None,
                exit_code=None,counts_exact=True)
    position=None
    try:
        receipt=safe_path(a.receipt,'receipt')
        pending=safe_path(receipt.with_name('.'+receipt.stem+'.pending.json'),'receipt')
        db=safe_path(a.db,'db') if a.project is None else a.db.resolve()
        protected={a.input.resolve(),a.registry.resolve(),db,*[Path(str(db)+suffix) for suffix in ('-wal','-shm','-journal')]}
        if receipt in protected or pending in protected or receipt.exists():raise ValueError('output collision')
        atomic(pending,canonical(dict(result,stage='reserved',counts_exact=False))+'\n',mode=0o600)
        pending_inode=pending.stat().st_ino
        def interrupted(signum,frame):raise KeyboardInterrupt()
        previous_term=signal.signal(signal.SIGTERM,interrupted)
        registry=json.loads(a.registry.read_text())
        skills=SKILLS;project_id=None
        if a.project is not None:
            _,cfg,skills=context(a.project);project_id=cfg['project_id']
        validate_registry(registry,skills,project_id)
        rows=json.loads(a.input.read_text())
        if type(rows) is not list:raise ValueError('event list required')
        result['input_rows']=len(rows);result['unprocessed']=len(rows)
        if not rows:raise ValueError('nonempty event list required')
        probe=object.__new__(Ledger);probe.registry=registry
        for position,row in enumerate(rows,1):probe.validate(row)
        position=None;result['stage']='opening'
        with Store(a.db,project=a.project,execution=True) as store:
            ledger=Ledger(store,registry)
            result['stage']='processing'
            for position,row in enumerate(rows,1):
                outcome=ledger.ingest(row)
                result['new' if outcome=='inserted' else 'duplicates']+=1
                result['unprocessed']=len(rows)-position
        position=None
        result.update(state='succeeded',stage='complete',exit_code=0)
    except BaseException as exc:
        if pending_inode is None:
            print('execution: receipt path unavailable or unsafe',file=sys.stderr)
            return 2
        stopped=isinstance(exc,(KeyboardInterrupt,SystemExit))
        result.update(state='interrupted' if stopped else 'failed',exit_code=2,
                      first_failure_row=None if stopped else position,
                      counts_exact=not (stopped and result['stage']=='processing'))
        if result['stage']=='processing' and not stopped:
            result['unprocessed']=result['input_rows']-position
        # Preflight unprocessed includes every row: none was submitted to SQLite.
    finally:
        if previous_term is not None:signal.signal(signal.SIGTERM,previous_term)
    try:
        # Recheck the local policy and reservation before publishing complete bytes.
        safe_path(receipt,'receipt');safe_path(pending,'receipt')
        if pending.stat().st_ino!=pending_inode:raise ValueError('reservation changed')
        atomic(receipt,canonical(result)+'\n',mode=0o600)
        pending.unlink()
    except BaseException:
        print('execution: receipt publication incomplete; retry with a fresh receipt path',file=sys.stderr)
        return 2
    if result['exit_code']==0:print('{"state":"accepted"}')
    else:print('execution: invalid metadata, conflict, or interrupted run; see receipt',file=sys.stderr)
    return result['exit_code']

def run(argv):
    class SafeParser(argparse.ArgumentParser):
        def error(self,message):
            raise ValueError('invalid execution arguments') from None
    p=SafeParser(description=__doc__)
    p.add_argument('action',choices=['ingest','snapshot','invoke'])
    p.add_argument('--db',required=True,type=Path);p.add_argument('--project',type=Path)
    p.add_argument('--registry',required=True,type=Path);p.add_argument('--input',type=Path)
    p.add_argument('--start');p.add_argument('--end');p.add_argument('--scope-index',type=int,default=0)
    p.add_argument('--receipt',type=Path,help='ingest only: fresh atomic JSON receipt under local output policy; use a new path for every retry')
    p.add_argument('--html',type=Path);p.add_argument('--task-id');p.add_argument('--attempt-id');p.add_argument('--correlation-id')
    try:
        a=p.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    except BaseException:
        print('execution: invalid arguments',file=sys.stderr)
        return 2
    try:
        if a.receipt is not None:
            if a.action!='ingest':raise ValueError('receipt is ingest only')
            return ingest_with_receipt(a)
        registry=json.loads(a.registry.read_text())
        if a.action in {'snapshot', 'invoke'} and not 0 <= a.scope_index < len(registry['scopes']):
            print('execution: scope index outside registry', file=sys.stderr)
            return 2
        with Store(a.db,project=a.project,readonly=a.action=='snapshot',execution=a.action!='snapshot') as store:
            ledger=Ledger(store,registry,readonly=a.action=='snapshot')
            if a.action=='ingest':
                rows=json.loads(a.input.read_text())
                if type(rows) is not list or not rows:raise ValueError('nonempty event list required')
                for row in rows:ledger.validate(row)
                for row in rows:ledger.ingest(row)
                print('{"state":"accepted"}')
            elif a.action=='invoke':
                args=json.loads(a.input.read_text())
                # Wrap the existing public coverage command, including its real
                # catalog/label parsing and failure paths, without recursion.
                if not isinstance(args,list) or not args or args[0]!='coverage':raise ValueError('unsupported local handler')
                def handler():
                    from .cli import main
                    code=main(args)
                    if code:raise RuntimeError('public handler unsuccessful')
                print(canonical(ledger.invoke(registry['scopes'][a.scope_index],handler,task_id=a.task_id,attempt_id=a.attempt_id,correlation_id=a.correlation_id)))
            else:
                snapshot=ledger.snapshot(registry['scopes'][a.scope_index],a.start,a.end)
                if a.html:write_output(a.html,render(snapshot),'html')
                print(canonical(snapshot))
        return 0
    except BaseException:
        print('execution: invalid metadata, conflict, or handler failure',file=sys.stderr)
        return 2

def metric_rows(starts,finishes,finished,before_window,complete,prices):
    lat=sorted(r['latency_ms'] for r in finishes if r['latency_ms'] is not None)
    metrics=dict(starts=len(starts),completed=len(finishes),successes=sum(r['status']=='ok' for r in finishes),failures=sum(r['status']=='error' for r in finishes),incomplete=sum((r['task_id'],r['attempt_id']) not in finished for r in starts),success_rate=None if not finishes else sum(r['status']=='ok' for r in finishes)/len(finishes),latency_observations=len(lat),p50=lat[math.ceil(len(lat)*.5)-1] if lat else None,p95=lat[math.ceil(len(lat)*.95)-1] if lat else None)
    metrics['incomplete_started_in_window']=metrics['incomplete']
    metrics['incomplete_before_window']=len(before_window)
    metrics['incomplete']+=len(before_window)
    for key in ('tokens_in','tokens_out'):
        vals=[r[key] for r in finishes if r[key] is not None]
        metrics[key]=sum(vals) if vals or (complete and not starts and not finishes and not before_window) else None
        metrics[key+'_observations']=len(vals)
    costs=[]; lower=Decimal(0); known=True
    for model in sorted({r['model'] for r in finishes}, key=str):
        group=[r for r in finishes if r['model']==model]; rate=prices['models'].get(model)
        valid=rate is not None and all(r['tokens_in'] is not None and r['tokens_out'] is not None for r in group)
        priced=[r for r in group if rate is not None and r['tokens_in'] is not None and r['tokens_out'] is not None]
        subtotal=sum(((Decimal(r['tokens_in'])*Decimal(rate['input'])+Decimal(r['tokens_out'])*Decimal(rate['output']))/Decimal(1000000) for r in priced), Decimal(0))
        lower+=subtotal
        amount=subtotal if valid else None
        if amount is None: known=False
        costs.append(dict(model=model,completed=len(group),tokens_in=sum(r['tokens_in'] for r in group if r['tokens_in'] is not None) if any(r['tokens_in'] is not None for r in group) else None,tokens_out=sum(r['tokens_out'] for r in group if r['tokens_out'] is not None) if any(r['tokens_out'] is not None for r in group) else None,cost_lower_usd=str(subtotal),cost_usd=str(amount) if amount is not None else None))
    metrics.update(cost_lower_usd=str(lower),cost_total_usd=str(lower) if known and complete and metrics['incomplete']==0 else None,models=costs)
    return metrics


def aggregate(ledger,scopes,start,end):
    if isinstance(ledger,ExportLedger):return ledger.cached_aggregate(scopes,start,end)
    return _aggregate(ledger,scopes,start,end)

def _aggregate(ledger,scopes,start,end):
    if not scopes: return dict(state='empty',metrics=None,observed_metrics=None,reason='범위에 등록된 스킬 없음')
    if any(s not in ledger.registry['scopes'] for s in scopes): raise ValueError('unregistered aggregate scope')
    axes=('project_id','environment','collector','collector_version','source')
    if len({tuple(s[k] for k in axes) for s in scopes})!=1:raise ValueError('mixed aggregate scope')
    snapshots=[ledger.snapshot(s,start,end) for s in scopes]
    complete=all(s['state']=='complete' for s in snapshots)
    public=[ledger.public_scope(s) for s in scopes]
    raw=ledger.aggregate_rows(public)
    rows=[r for r in raw if any(all(r[k]==v for k,v in scope.items()) for scope in public)]
    starts=[r for r in rows if r['kind']=='start' and start<=r['ts']<end]
    finishes=[r for r in rows if r['kind']=='finish' and start<=r['ts']<end]
    finished={(r['task_id'],r['attempt_id']) for r in rows if r['kind']=='finish' and r['ts']<end}
    before=[r for r in rows if r['kind']=='start' and r['ts']<start and (r['task_id'],r['attempt_id']) not in finished]
    metrics=metric_rows(starts,finishes,finished,before,complete,ledger.store.prices)
    observed=complete or bool(starts or finishes)
    state='complete' if complete else 'partial' if observed or any(s.get('observed_seconds',0) for s in snapshots) else 'unobserved'
    return dict(state=state,metrics=metrics if complete else None,observed_metrics=metrics if observed else None,snapshots=[s.get('snapshot_id') for s in snapshots],start=start,end=end,method='nearest-rank; raw completed latency observations; no daily averages')
