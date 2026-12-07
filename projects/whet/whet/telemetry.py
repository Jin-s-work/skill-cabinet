"""Local synthetic adapter. No SDK or network integration."""
import os
import stat
import html
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = 'event_id ts source skill_id version model status latency_ms tokens_in tokens_out error_code'.split()
SKILLS = ('action-extract','calendar-create','calendar-read','doc-summary','mail-draft','mail-send')
MODELS = {'local-a', 'local-b', 'local-unpriced'}
PRICE_FILE = ROOT / 'config/prices.v1.json'
REVIEW_FILES = {'reviewer-a.json','reviewer-b.json','approval.json','dev.json','sealed.json'}


def safe_path(value, kind=None):
    """Allow only typed runtime paths; reject traversal, symlinks and hardlinks."""
    raw = Path(value)
    if '..' in raw.parts: raise ValueError('invalid local path')
    path = raw if raw.is_absolute() else ROOT / raw
    for part in [path, *path.parents]:
        if part.is_symlink(): raise ValueError('invalid local path')
    path = path.resolve()
    if not path.is_relative_to(ROOT): raise ValueError('invalid local path')
    if path.exists():
        info=path.stat()
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)) or (path.is_file() and info.st_nlink != 1):
            raise ValueError('invalid local path')
    kind = kind or {'.db':'db','.html':'html'}.get(path.suffix)
    if kind not in {'db','html','review','review_dir','receipt'}: raise ValueError('invalid local path')
    temporary=path.is_relative_to(ROOT/'.tmp') and path != ROOT/'.tmp'
    base=ROOT/'artifacts/output'
    allowed=temporary or (kind=='db' and path.parent==base/'db') or (kind=='html' and path.parent==base/'html') or (kind=='receipt' and path.parent==base/'receipts') or (kind in {'review','review_dir'} and path.is_relative_to(base/'review') and path!=base/'review')
    if not allowed: raise ValueError('invalid local path')
    if kind=='receipt' and path.suffix!='.json': raise ValueError('invalid local path')
    if kind=='db' and path.suffix!='.db': raise ValueError('invalid local path')
    if kind=='html' and path.suffix!='.html': raise ValueError('invalid local path')
    if kind=='review' and path.name not in REVIEW_FILES: raise ValueError('invalid local path')
    if kind=='review_dir' and path.suffix: raise ValueError('invalid local path')
    if path.exists() and (path.is_dir() != (kind=='review_dir')): raise ValueError('invalid local path')
    return path


def write_output(path,content,kind):
    path=safe_path(path,kind)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as stream:
        info=os.fstat(stream.fileno())
        if info.st_nlink!=1 or not stat.S_ISREG(info.st_mode): raise ValueError('invalid local path')
        stream.truncate(0)
        stream.write(content)


def load_prices(path=PRICE_FILE):
    data=json.loads(Path(path).read_text(encoding='utf-8'))
    if not re.fullmatch(r'synthetic-usd-[0-9]{4}-(?:0[1-9]|1[0-2])-v[1-9][0-9]*',data['version']) or data['currency']!='USD' or data['per_tokens']!=1000000 or set(data['models'])!=MODELS:
        raise ValueError('invalid prices')
    for rate in data['models'].values():
        if rate is not None:
            if set(rate)!={'input','output'}: raise ValueError('invalid prices')
            for v in rate.values():
                if type(v) is not str or not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6})?',v): raise ValueError('invalid prices')
    return data


def timestamp(value):
    if type(value) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',value):
        raise ValueError('invalid timestamp')
    datetime.strptime(value,'%Y-%m-%dT%H:%M:%SZ')
    return value


def validate(event, catalog=SKILLS):
    try:
        if type(event) is not dict: raise ValueError()
        row = {k:event[k] for k in FIELDS}
        if type(row['event_id']) is not str or (str(uuid.UUID(row['event_id'])) != row['event_id'] or uuid.UUID(row['event_id']).version != 4): raise ValueError()
        timestamp(row['ts'])
        if catalog is SKILLS and row['model'] not in MODELS: raise ValueError()
        if type(row['model']) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',row['model']): raise ValueError()
        for key,values in [('source',{'ops','mock'}),('skill_id',set(catalog)),('status',{'ok','error'}),('error_code',{None,'timeout','provider_error'})]:
            if row[key] not in values: raise ValueError()
        if type(row['version']) is not str or not re.fullmatch(r'v[0-9]{1,4}(?:\.[0-9]{1,4}){0,2}',row['version']): raise ValueError()
        for key in ('latency_ms','tokens_in','tokens_out'):
            if type(row[key]) is not int or not 0 <= row[key] <= 10**9: raise ValueError()
        if (row['status']=='ok') != (row['error_code'] is None): raise ValueError()
        return tuple(row[k] for k in FIELDS)
    except Exception:
        raise ValueError('invalid event') from None


class EventConflict(ValueError):
    pass


def check_project_binding(db, expected):
    """Return False only for an empty schema eligible for first-time binding."""
    try:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone() is None:
            return False
        bindings = db.execute('SELECT binding FROM project_binding').fetchall()
    except sqlite3.Error:
        raise ValueError('unbound legacy database; project adoption forbidden') from None
    if len(bindings)==1:
        value=json.loads(bindings[0][0])
        if set(value)=={'project_id','catalog'}:
            from .project import digest
            normalized=json.dumps(dict(schema_version=2,project_id_hash=digest(value['project_id']),catalog_hash=digest(value['catalog'])),sort_keys=True)
            bindings=[(normalized,)]
    if bindings != [(expected,)]:
        raise ValueError('database project/catalog mismatch')
    return True


def execution_writable(db):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'execution_events' in tables and db.execute("SELECT 1 FROM execution_events WHERE json_extract(payload,'$.record_origin') IS NULL LIMIT 1").fetchone():return False
    if 'store_schema' in tables:return db.execute('SELECT version FROM store_schema').fetchall()==[(1,)]
    return bool(tables.intersection({'execution_registry','execution_bootstrap'}))

class Store:
    def __init__(self,path, *, readonly=False, project=None, execution=False):
        self.project = project is not None
        self.skills=SKILLS
        binding = None
        if project is None:
            path=safe_path(path,'db')
        else:
            from .project import context
            root,cfg,self.skills=context(project)
            if Path(path).is_symlink(): raise ValueError('project DB link')
            path=Path(path).resolve()
            if path != root/'events.db' or Path(project).is_symlink(): raise ValueError('project DB path')
            if path.is_symlink(): raise ValueError('project DB link')
            from .project import digest
            self.project_id=cfg['project_id']
            binding = json.dumps(dict(schema_version=2,project_id_hash=digest(cfg['project_id']),catalog_hash=digest(cfg['catalog'])),sort_keys=True)
        if path.exists() and (not path.is_file() or path.stat().st_nlink!=1): raise ValueError('invalid database file')
        for suffix in ('-journal','-wal','-shm'):
            sidecar=Path(str(path)+suffix)
            # SQLite can unlink sidecars on commit; validate a surviving entry.
            try:
                info = sidecar.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 0:
                # SQLite may unlink its journal during lstat: the syscall can
                # return the removed inode. Recheck the directory entry, never
                # waive validation of a surviving or replacement sidecar.
                try:
                    info=sidecar.lstat()
                except FileNotFoundError:
                    continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('invalid local path')
        self.prices=load_prices()
        if readonly:
            if not path.is_file(): raise ValueError('missing database')
            self.db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
        else:
            self.db=sqlite3.connect(path)
        try:
            if readonly:
                self.db.execute('BEGIN')
                if binding is not None and not check_project_binding(self.db, binding):
                    raise ValueError('unbound legacy database; project adoption forbidden')
                return
            self.db.execute('BEGIN IMMEDIATE')
            tables={r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            fresh=not tables
            if not fresh and not execution_writable(self.db):raise ValueError('legacy database is read-only')
            if binding is not None and 'project_binding' in tables:
                record=self.db.execute('SELECT binding FROM project_binding').fetchone()
                if record and 'schema_version' not in json.loads(record[0]):raise ValueError('legacy project binding is read-only')
            if binding is not None:
                # Recheck after competing initializers finish. Publish both tables and
                # their binding in one commit so no opener can see a partial schema.
                if not self.db.in_transaction:self.db.execute('BEGIN IMMEDIATE')
                if not check_project_binding(self.db, binding):
                    self.db.execute('CREATE TABLE project_binding (binding TEXT)')
                    self.db.execute('INSERT INTO project_binding VALUES (?)', (binding,))
            self.db.execute('CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, ts TEXT, source TEXT, skill_id TEXT, version TEXT, model TEXT, status TEXT, latency_ms INTEGER, tokens_in INTEGER, tokens_out INTEGER, error_code TEXT)')
            if fresh:
                self.db.execute('CREATE TABLE store_schema (version INTEGER NOT NULL)')
                self.db.execute('INSERT INTO store_schema VALUES (1)')
            self.db.commit()
        except BaseException:
            self.db.close()  # Closing an uncommitted SQLite transaction rolls it back.
            raise
    def __enter__(self): return self
    def __exit__(self,*args): self.db.close()
    def ingest(self,event):
        row=validate(event,self.skills)  # Only validated, projected values reach SQLite.
        try:
            if self.db.in_transaction: self.db.commit()
            self.db.execute('BEGIN IMMEDIATE')
            old=self.db.execute('SELECT * FROM events WHERE event_id=?',(row[0],)).fetchone()
            if old is not None and old != row: raise EventConflict('event conflict')
            if old is None: self.db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)',row)
            self.db.commit()
            return 'duplicate' if old is not None else 'inserted'
        except Exception:
            self.db.rollback()
            raise
    def period(self):
        bounds=self.db.execute('SELECT MIN(ts),MAX(ts) FROM events').fetchone()
        if not bounds[0]: raise ValueError('empty project database requires --start and --end')
        from datetime import timedelta
        return bounds[0], (datetime.strptime(bounds[1],'%Y-%m-%dT%H:%M:%SZ')+timedelta(seconds=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    def summary(self,start,end):
        timestamp(start); timestamp(end)
        if start >= end: raise ValueError('invalid period')
        rows=self.db.execute('SELECT source,skill_id,version,model,status,latency_ms,tokens_in,tokens_out FROM events WHERE ts>=? AND ts<? ORDER BY source,skill_id,version,model',(start,end)).fetchall()
        groups={}
        for row in rows: groups.setdefault(row[:3],[]).append(row)
        result=[]
        for (source,skill,version),group in groups.items():
            lat=sorted(r[5] for r in group); n=len(group)
            result.append(dict(source=source,skill_id=skill,version=version,calls=n,successes=sum(r[4]=='ok' for r in group),p50=lat[(n*50+99)//100-1],p95=lat[(n*95+99)//100-1],tokens_in=sum(r[6] for r in group),tokens_out=sum(r[7] for r in group)))
        return result
    def costs(self,start,end):
        timestamp(start);timestamp(end)
        if start>=end: raise ValueError('invalid period')
        rows=self.db.execute('SELECT source,skill_id,version,model,SUM(tokens_in),SUM(tokens_out) FROM events WHERE ts>=? AND ts<? GROUP BY source,skill_id,version,model ORDER BY source,skill_id,version,model',(start,end)).fetchall()
        result=[]
        for source,skill,version,model,tin,tout in rows:
            rate=self.prices['models'].get(model)
            cost=None if rate is None else str((tin*Decimal(rate['input'])+tout*Decimal(rate['output']))/Decimal(self.prices['per_tokens']))
            result.append(dict(source=source,skill_id=skill,version=version,model=model,tokens_in=tin,tokens_out=tout,cost_usd=cost))
        return result


def report(store,start,end, *, rows=None, cost_rows=None, execution_snapshots=None):
    if execution_snapshots is not None:
        # Explicit execution path; never use legacy events or fill absent skills with zero.
        body=[]
        for snapshot in execution_snapshots:
            m=snapshot.get('metrics') or snapshot.get('observed_metrics')
            cells=[snapshot.get('start',start),snapshot.get('end',end),snapshot['state']]
            cells += [m.get(k) if m else None for k in ('starts','completed','successes','failures','incomplete','p50','p95','latency_observations','tokens_in','tokens_out','cost_total_usd','cost_lower_usd')]
            body.append('<tr>'+''.join('<td>'+html.escape('미산정/미관측' if v is None else str(v))+'</td>' for v in cells)+'</tr>')
        return '<!doctype html><html lang="ko"><meta charset="utf-8"><title>실행 원장 보고서</title><h1>합성 실행 원장 · 선택 정확도 아님</h1><p>nearest-rank · 완료 원행 지연 · USD 합성 단가</p><table>'+''.join(body)+'</table></html>' 
    if rows is None:
        if not store.db.in_transaction: store.db.execute('BEGIN')
        rows=store.summary(start,end)
        cost_rows=store.costs(start,end)
    def tr(cells): return '<tr>'+''.join('<td>'+html.escape(str(c))+'</td>' for c in cells)+'</tr>'
    def table(headers,body): return '<table><thead><tr>'+''.join('<th>'+s+'</th>' for s in headers)+'</tr></thead><tbody>'+''.join(body)+'</tbody></table>'
    body=[]
    for r in rows:
        body.append(tr([r[k] for k in ('source','skill_id','version','calls')]+[f"{r['successes']}/{r['calls']} ({100*r['successes']/r['calls']:.2f}%)",r['p50'],r['p95'],r['tokens_in'],r['tokens_out']]))
    absent=[skill for skill in store.skills if not any(r['skill_id']==skill for r in rows)]
    for skill in absent: body.append(tr(['—',skill,'—',0,'—','—','—',0,0]))
    costs=[]
    for r in cost_rows:
        costs.append(tr([r[k] for k in ('source','skill_id','version','model','tokens_in','tokens_out')]+[r['cost_usd'] if r['cost_usd'] is not None else '미산정']))
    for skill in absent: costs.append(tr(['—',skill,'—','—',0,0,'—']))
    content = '<!doctype html><html lang="ko"><meta charset="utf-8"><title>Whet 로컬 합성 지표</title><h1>로컬 합성 데모 · 실제 운영 결과 아님</h1><p>UTC ['+html.escape(start)+', '+html.escape(end)+') · 호출 성공률 (선택 정확도 아님). 전체 모델 합산. p50/p95: nearest rank, ceil(n×p), 오류 호출 포함. 비용: 합성 USD/백만 토큰, '+html.escape(store.prices['version'])+' · ops도 합성 입력.</p><h2>기간·출처·스킬·버전 통계</h2>'+table(['출처','스킬','버전','호출','성공률','p50 ms','p95 ms','입력 토큰','출력 토큰'],body)+'<h2>모델별 추정 비용</h2>'+table(['출처','스킬','버전','모델','입력 토큰','출력 토큰','추정 USD'],costs)+'</html>'

    if store.project:
        content=content.replace('Whet 로컬 합성 지표','Whet 로컬 이벤트 지표').replace('로컬 합성 데모 · 실제 운영 결과 아님','프로젝트 로컬 이벤트 · 선택 정확도 측정 아님').replace('ops도 합성 입력.','ops/mock는 입력 메타데이터이며 운영 실측 증거가 아님 (합성 adapter 또는 사용자 파일).').replace('비용: 합성 USD/백만 토큰','비용: 합성 단가 기반 추정 USD/백만 토큰 (실제 청구 단가 아님)')
    return content

def synthetic_events():
    result=[]
    for i,(source,model,lat,tin,tout,status) in enumerate([('mock','local-a',10,100,20,'ok'),('mock','local-a',30,200,40,'error'),('ops','local-b',50,100,50,'ok'),('ops','local-unpriced',70,20,10,'ok')],1):
        result.append(dict(zip(FIELDS,[str(uuid.UUID(int=i,version=4)),'2026-11-01T00:00:00Z',source,'doc-summary','v1',model,status,lat,tin,tout,None if status=='ok' else 'timeout'])))
    return result
