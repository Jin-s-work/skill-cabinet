"""Synthetic-only evidence and real-UTC boundaries; never operational approval."""
from datetime import datetime,timezone
import re
from decimal import Decimal, DecimalException

SIMULATION_PROVENANCE='simulation-only; collector-declared; not operationally verified'
ORIGINS={'manual-record','local-runner','legacy'}
PUBLIC_SCOPE=('project_id','environment','collector','collector_version','skill_id','version','source')
SOURCES={'local-handler','synthetic-abc','synthetic-load'}
def money(value, *, nullable=False):
    if value is None and nullable:return None
    if type(value) is not str or not re.fullmatch(r'\+?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?',value):raise ValueError('invalid decimal amount')
    try:amount=Decimal(value)
    except DecimalException:raise ValueError('invalid decimal amount') from None
    if not amount.is_finite() or amount<0:raise ValueError('invalid decimal amount')
    return amount

def snapshot_shape(snapshot):
    required={'schema_version','scope','snapshot_id','start','end','state','metrics','maintenance','provenance','provenance_record_ids','provenance_execution_ids','event_ids','attempts','carried_attempts','incomplete_before_window'}
    if type(snapshot) is not dict or not required<=snapshot.keys():raise ValueError('missing snapshot fields')
    for name in ('scope','metrics','maintenance','provenance'):
        if type(snapshot[name]) is not dict:raise ValueError('invalid snapshot object')
    for name in ('provenance_record_ids','provenance_execution_ids','event_ids','attempts','carried_attempts'):
        if type(snapshot[name]) is not list:raise ValueError('invalid snapshot list')
    if type(snapshot['state']) is not str or type(snapshot['incomplete_before_window']) is not int or snapshot['incomplete_before_window']<0:raise ValueError('invalid snapshot state')
    required_metrics={'starts','completed','successes','failures','incomplete','incomplete_before_window','incomplete_started_in_window','tokens_in','tokens_out','tokens_in_observations','tokens_out_observations','cost_total_usd','cost_lower_usd','models'}
    if not required_metrics<=snapshot['metrics'].keys():raise ValueError('missing metric fields')
    money(snapshot['metrics']['cost_total_usd'],nullable=True)
    money(snapshot['metrics']['cost_lower_usd'])
def public_scope(value, *, optional=True):
    if value is None and optional:return None
    if type(value) is not dict or set(value)!=set(PUBLIC_SCOPE):raise ValueError('invalid public scope')
    for key,item in value.items():
        if type(item) is not str or (item not in SOURCES if key=='source' else not re.fullmatch(r'id-[0-9a-f]{24}',item)):raise ValueError('invalid public scope')
    return dict(value)
def snapshot_identity(value):
    if value is not None and (type(value) is not str or not re.fullmatch(r'[0-9a-f]{64}',value)):raise ValueError('invalid snapshot identity')
    return value
def skill_identity(value):
    result={}
    for key,pattern in [('skill',r'[a-z0-9]+(?:-[a-z0-9]+)*'),('version',r'v[0-9]{1,4}(?:\.[0-9]{1,4}){0,2}')]:
        if key in value:
            item=value[key]
            if type(item) is not str or len(item)>128 or not re.fullmatch(pattern,item):raise ValueError('invalid skill identity')
            result[key]=item
    return result
def utc_now():return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def not_future(end):
    if end>utc_now():raise ValueError('future period forbidden')
def origin_fields(value, *, legacy=False):
    keys={'manual_records','event_origins'}
    if not keys.intersection(value):
        if legacy:return dict(manual_records=None,event_origins=['legacy'])
        raise ValueError('missing origin fields')
    if not keys.issubset(value):raise ValueError('missing origin fields')
    manual=value['manual_records'];origins=value['event_origins']
    if type(manual) is not int or manual<0 or type(origins) is not list or any(type(x) is not str or x not in ORIGINS for x in origins) or origins!=sorted(set(origins)):raise ValueError('invalid origin fields')
    if (manual>0)!=bool(set(origins)&{'manual-record','legacy'}):raise ValueError('inconsistent origin fields')
    return dict(manual_records=manual,event_origins=origins)
def analysis_clock(clock=None):
    from .telemetry import timestamp
    real=utc_now()
    if clock is None:return dict(value=real,injected=False,clock_basis='real-utc',operational_proof=False)
    required={'value','injected','clock_basis','operational_proof'}
    if type(clock) is not dict or set(clock)!=required or type(clock['injected']) is not bool or clock['operational_proof'] is not False:raise ValueError('invalid analysis clock')
    timestamp(clock['value'])
    expected='injected-past-reference' if clock['injected'] else 'real-utc'
    if clock['clock_basis']!=expected or clock['value']>real:raise ValueError('invalid or future analysis clock')
    # Only an explicitly injected reference is caller supplied. Real UTC is issued here.
    return dict(clock) if clock['injected'] else dict(value=real,injected=False,clock_basis='real-utc',operational_proof=False)
def synthetic_fields(value):
    if 'analysis_clock' in value and type(value['analysis_clock']) is not dict:raise ValueError('invalid analysis clock')
    if 'simulation' in value and value['simulation'] is not True:raise ValueError('simulation must be True')
    if 'operational_30_days_verified' in value and value['operational_30_days_verified'] is not False:raise ValueError('operational claims forbidden')
    if 'evidence_provenance' in value and value['evidence_provenance']!=SIMULATION_PROVENANCE:raise ValueError('unverified provenance claim')
    return dict(simulation=True,operational_30_days_verified=False,evidence_provenance=SIMULATION_PROVENANCE,**origin_fields(value,legacy=True))
def validate_provenance(p):
    required={'schema_version','kind','coverage','operational_30_days_verified','event_origins','manual_records','actual_handler_observation','record_count','origin_counts','execution_records','execution_origin_counts'}
    if type(p) is not dict or set(p)!=required or type(p['schema_version']) is not int or p['schema_version']!=1:raise ValueError('missing provenance schema/fields')
    if type(p['kind']) is not str or p['kind'] not in SOURCES or p['coverage']!='collector-declared closed intervals' or p['operational_30_days_verified'] is not False:raise ValueError('invalid provenance')
    origin_fields(p)
    for field in ('origin_counts','execution_origin_counts'):
        counts=p[field]
        if type(counts) is not dict or set(counts)-ORIGINS or any(type(v) is not int or v<=0 for v in counts.values()):raise ValueError('invalid origin counts')
    for field in ('record_count','execution_records'):
        if type(p[field]) is not int or p[field]<0:raise ValueError('invalid record count')
    counts=p['origin_counts'];execution=p['execution_origin_counts']
    if p['record_count']!=sum(counts.values()) or p['execution_records']!=sum(execution.values()) or p['event_origins']!=sorted(counts):raise ValueError('inconsistent provenance count')
    if any(v>counts.get(k,0) for k,v in execution.items()) or p['manual_records']!=counts.get('manual-record',0)+counts.get('legacy',0):raise ValueError('inconsistent manual/execution origins')
    actual=bool(p['execution_records']) and set(execution)=={'local-runner'}
    if type(p['actual_handler_observation']) is not bool or p['actual_handler_observation']!=actual:raise ValueError('inconsistent actual handler flag')
    return p

def snapshot_consistency(snapshot, provenance):
    """Minimum structural reconciliation, not authenticity or operational proof."""
    import uuid
    from collections import Counter
    from .telemetry import timestamp
    def ids(key):
        values=snapshot.get(key)
        if type(values) is not list or any(type(v) is not str or str(uuid.UUID(v))!=v for v in values) or len(values)!=len(set(values)):raise ValueError('invalid provenance identities')
        return set(values)
    all_ids=ids('provenance_record_ids');execution_ids=ids('provenance_execution_ids');period_ids=ids('event_ids')
    if len(all_ids)!=provenance['record_count'] or len(execution_ids)!=provenance['execution_records'] or not execution_ids<=all_ids:raise ValueError('inconsistent execution identities')
    if not period_ids<=all_ids:raise ValueError('period/provenance identities mismatch')
    attempts=snapshot.get('attempts');metrics=snapshot.get('metrics')
    if type(attempts) is not list or type(metrics) is not dict:raise ValueError('missing attempt evidence')
    seen=set();counts=Counter();origins=Counter();successes=0;peers={}
    for row in attempts:
        required={*PUBLIC_SCOPE,'event_id','task_id','attempt_id','correlation_id','ts','kind','status','record_origin'}
        if type(row) is not dict or set(row)!=required or {k:row[k] for k in PUBLIC_SCOPE}!=snapshot['scope']:raise ValueError('invalid attempt evidence')
        for key in ('event_id','task_id','attempt_id','correlation_id'):
            v=row[key]
            if key=='correlation_id' and v is None:continue
            if type(v) is not str or str(uuid.UUID(v))!=v:raise ValueError('invalid attempt identity')
        timestamp(row['ts'])
        if not snapshot['start']<=row['ts']<snapshot['end'] or type(row['kind']) is not str or row['kind'] not in {'start','finish'} or (type(row['status']) is not str if row['kind']=='finish' else row['status'] is not None) or row['status'] not in ({'ok','error'} if row['kind']=='finish' else {None}) or type(row['record_origin']) is not str or row['record_origin'] not in ORIGINS:raise ValueError('invalid attempt evidence')
        if row['event_id'] in seen or row['event_id'] not in execution_ids or row['event_id'] not in period_ids:raise ValueError('inconsistent attempt identities')
        pair=peers.setdefault(row['attempt_id'],{})
        if row['kind'] in pair or any(any(p[k]!=row[k] for k in ('task_id','correlation_id','record_origin')) for p in pair.values()):raise ValueError('inconsistent attempt pair')
        pair[row['kind']]=row
        seen.add(row['event_id']);counts[row['kind']]+=1;origins[row['record_origin']]+=1
        successes+=row['kind']=='finish' and row['status']=='ok'
    if execution_ids & period_ids != seen:raise ValueError('missing period execution attempts')
    for pair in peers.values():
        if set(pair)=={'start','finish'} and pair['start']['ts']>pair['finish']['ts']:raise ValueError('finish precedes start')
    for key in ('starts','completed','successes','failures','incomplete','incomplete_before_window','incomplete_started_in_window'):
        if type(metrics.get(key)) is not int or metrics[key]<0:raise ValueError('invalid execution metric')
    if (metrics['starts'],metrics['completed'],metrics['successes'],metrics['failures'])!=(counts['start'],counts['finish'],successes,counts['finish']-successes):raise ValueError('metrics/attempt mismatch')
    if provenance['execution_records']<metrics['starts']+metrics['completed'] or any(n>provenance['execution_origin_counts'].get(k,0) for k,n in origins.items()):raise ValueError('metrics/provenance mismatch')
    carried=snapshot.get('carried_attempts')
    if type(carried) is not list or len(carried)!=metrics['incomplete_before_window'] or snapshot.get('incomplete_before_window')!=len(carried):raise ValueError('missing carried evidence')
    for row in carried:
        if type(row) is not dict or type(row.get('event_id')) is not str or row['event_id'] not in execution_ids or row['event_id'] in period_ids:raise ValueError('invalid carried identity')
        timestamp(row.get('ts'))
        if row['ts']>=snapshot['start'] or type(row.get('attempt_id')) is not str or row['attempt_id'] in peers:raise ValueError('invalid carried boundary')
    if len({row['event_id'] for row in carried})!=len(carried) or len({row['attempt_id'] for row in carried})!=len(carried):raise ValueError('duplicate carried attempt')
    incomplete=sum('start' in pair and 'finish' not in pair for pair in peers.values())
    outside_starts=sum('finish' in pair and 'start' not in pair for pair in peers.values())
    if len(execution_ids-period_ids)!=outside_starts+len(carried):raise ValueError('unmatched pre-window execution identities')
    if metrics['incomplete_started_in_window']!=incomplete:raise ValueError('incomplete attempt mismatch')
    if metrics['incomplete']!=metrics['incomplete_before_window']+metrics['incomplete_started_in_window']:raise ValueError('incomplete mismatch')
    cost_consistency(snapshot)

def cost_consistency(snapshot):
    """Reconcile exported totals and missingness, without a new price authority."""
    metrics=snapshot['metrics'];models=metrics.get('models')
    if type(models) is not list:raise ValueError('missing model summaries')
    required={'model','completed','tokens_in','tokens_out','cost_lower_usd','cost_usd'}
    seen=set();completed=0;lower=[];known=[]
    for group in models:
        if type(group) is not dict or set(group)!=required:raise ValueError('invalid model summary')
        model=group['model']
        if model is not None and type(model) is not str:raise ValueError('invalid model identity')
        if model not in {None,'local-a','local-b','local-unpriced'} or model in seen:raise ValueError('invalid model identity')
        seen.add(model)
        if type(group['completed']) is not int or group['completed']<=0:raise ValueError('invalid model count')
        completed+=group['completed']
        for key in ('tokens_in','tokens_out'):
            if group[key] is not None and (type(group[key]) is not int or group[key]<0):raise ValueError('invalid model tokens')
        lo=money(group['cost_lower_usd']);cost=money(group['cost_usd'],nullable=True)
        if model in {None,'local-unpriced'} and (cost is not None or lo!=0):raise ValueError('unregistered model cost must remain unknown')
        if lo and (group['tokens_in'] is None or group['tokens_out'] is None or group['tokens_in']==group['tokens_out']==0):raise ValueError('cost without token evidence')
        if cost is not None and (cost!=lo or group['tokens_in'] is None or group['tokens_out'] is None):raise ValueError('inconsistent model cost')
        lower.append(lo);known.append(cost)
    if completed!=metrics['completed']:raise ValueError('model completion count mismatch')
    empty_zero=snapshot['state']=='complete' and metrics['starts']==metrics['completed']==metrics['incomplete']==0
    for key in ('tokens_in','tokens_out'):
        if key not in metrics or key+'_observations' not in metrics:raise ValueError('missing token observations')
        count=metrics[key+'_observations'];value=metrics[key]
        if type(count) is not int or not 0<=count<=completed or (value is not None and (type(value) is not int or value<0)):raise ValueError('invalid token observations')
        observed=[g for g in models if g[key] is not None]
        if not sum(g['completed'] if g['cost_usd'] is not None else 1 for g in observed)<=count<=sum(g['completed'] for g in observed):raise ValueError('model token observation mismatch')
        expected=sum(g[key] for g in observed) if count or empty_zero else None
        if value!=expected:raise ValueError('token total mismatch')
    try:
        subtotal=sum(lower,Decimal(0))
        expected=sum(known,Decimal(0)) if all(v is not None for v in known) and snapshot['state']=='complete' and metrics['incomplete']==0 else None
    except DecimalException:raise ValueError('decimal totals out of range') from None
    if money(metrics.get('cost_lower_usd'))!=subtotal or money(metrics.get('cost_total_usd'),nullable=True)!=expected:raise ValueError('model/total cost mismatch')
