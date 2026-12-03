"""Project-owned immutable reports and atomically selected latest snapshot."""
import fcntl
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime,timezone
from pathlib import Path
from .project import atomic,context,digest
from .telemetry import Store,report

RENDER_VERSION='project-report-v1'

def utc(value):
    if type(value) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})',value):
        raise ValueError('report period requires UTC or explicit offset, whole seconds')
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except Exception:raise ValueError('invalid report period') from None

def bounds(store,start,end,project=True):
    if (start is None)!=(end is None):raise ValueError('provide both period bounds')
    start,end=(utc(start),utc(end)) if start is not None else (store.period() if project else ('2026-11-01T00:00:00Z','2026-12-01T00:00:00Z'))
    if start>=end:raise ValueError('invalid report period')
    return start,end

def regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink!=1:raise ValueError('report ownership/file invalid')

def owner_for(cfg):
    return dict(schema=1,project_id=cfg['project_id'],catalog_fingerprint=cfg['catalog_fingerprint'])

def snapshot_text(body,owner,key):
    metadata=dict(owner,key=key,body_sha256=hashlib.sha256(body.encode()).hexdigest())
    return '<!-- whet-report '+json.dumps(metadata,sort_keys=True)+' -->\n'+body

def verify_snapshot(path,owner):
    regular(path)
    try:
        head,body=path.read_text().split('\n',1)
        if not head.startswith('<!-- whet-report ') or not head.endswith(' -->'):raise ValueError()
        meta=json.loads(head[len('<!-- whet-report '):-len(' -->')])
        key=meta.pop('key');sha=meta.pop('body_sha256')
        if meta!=owner or not re.fullmatch(r'[0-9a-f]{64}',key):raise ValueError()
        if not path.name.endswith('--'+key+'.html') or hashlib.sha256(body.encode()).hexdigest()!=sha:raise ValueError()
    except Exception:raise ValueError('report snapshot ownership/integrity invalid') from None

def validate_latest(directory,owner):
    latest=directory/'latest.html'
    if not latest.exists() and not latest.is_symlink():return
    if not latest.is_symlink():raise ValueError('unmanaged latest preserved')
    target=os.readlink(latest)
    if Path(target).name!=target or target=='latest.html':raise ValueError('unmanaged latest link preserved')
    verify_snapshot(directory/target,owner)

def replace_latest(directory,snapshot):
    # Only called with the project writer lock held and verified ownership.
    fd,tmp=tempfile.mkstemp(prefix='.latest-',dir=directory);os.close(fd)
    os.unlink(tmp)
    try:
        os.symlink(snapshot.name,tmp)
        os.replace(tmp,directory/'latest.html')
    finally:
        if os.path.lexists(tmp):os.unlink(tmp)

def publish(project,db,start=None,end=None):
    root,cfg,_=context(project)
    lock=root/'.reports.lock'
    if lock.is_symlink() or (lock.exists() and (not lock.is_file() or lock.stat().st_nlink!=1)):
        raise ValueError('report lock invalid')
    with lock.open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        # Read only after acquiring publication order, preventing stale latest.
        with Store(db,readonly=True,project=project) as store:
            start,end=bounds(store,start,end)
            rows=store.summary(start,end);costs=store.costs(start,end)
            body=report(store,start,end,rows=rows,cost_rows=costs)
            key=digest(dict(owner=owner_for(cfg),start=start,end=end,rows=rows,costs=costs,prices=store.prices,render_version=RENDER_VERSION,body=body))
        owner=owner_for(cfg)
        directory=root/'reports'
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):raise ValueError('reports directory invalid')
        marker=directory/'.owner.json'
        if marker.exists() or marker.is_symlink():
            regular(marker)
            try:old=json.loads(marker.read_text())
            except Exception:raise ValueError('report owner invalid') from None
            if old!=owner:raise ValueError('report project/catalog owner mismatch')
            validate_latest(directory,owner)
        else:
            if directory.exists() and any(directory.iterdir()):raise ValueError('unmanaged reports preserved')
            directory.mkdir(exist_ok=True)
            atomic(marker,json.dumps(owner,sort_keys=True)+'\n')
        name=start.replace('-','').replace(':','')+'--'+end.replace('-','').replace(':','')+'--'+key+'.html'
        snapshot=directory/name;content=snapshot_text(body,owner,key)
        if snapshot.exists() or snapshot.is_symlink():
            verify_snapshot(snapshot,owner)
            if snapshot.read_text()!=content:raise ValueError('snapshot collision preserved')
        else:atomic(snapshot,content)
        validate_latest(directory,owner)
        replace_latest(directory,snapshot)
        return snapshot.relative_to(root),Path('reports/latest.html')
