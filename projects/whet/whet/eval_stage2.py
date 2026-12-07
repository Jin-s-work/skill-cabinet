"""Shared simulation/LIVE measurement engine with immutable proposal provenance."""
import argparse
import contextlib
import difflib
import fcntl
import hashlib
import json
import math
import os
import re
import sys
import sqlite3
import time
from pathlib import Path
from . import improve as proposal
from .improve import digest, encoded, cost, BudgetError, ProviderError, ResponseError
from .improve_live import (OpenAIProvider, RetryableProviderError, PreflightRejected,
                           strict_json, validate_grant, validate_config)
from .improve_contracts import SELECTOR_RULE, proposal_schema
from .evaluation import parse_label, RunStopped
from .improve_safety import sensitive
from .pilot_check import InputDiagnostic
from .description import replace_description, validate_candidate
from .catalog import read_skill
from .improve_eval import score

ROOT = Path(__file__).resolve().parents[1]
LIVE_ROOT = ROOT/'.tmp/eval-live'
SIM_ROOT = ROOT/'.tmp/eval-simulation'


def read(path):
    return strict_json(regular(path).read_bytes())


def write(path, value):
    """Replace under a caller-held lock, and durably commit before transmitting."""
    path=regular(path); path.parent.mkdir(parents=True,exist_ok=True)
    pending=path.with_suffix('.pending')
    regular(pending)
    fd=os.open(str(pending),os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as stream:
        stream.write(encoded(value)+'\n'); stream.flush(); os.fsync(stream.fileno())
    os.replace(pending,path)
    fd=os.open(str(path.parent),os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)


def sha(path): return hashlib.sha256(regular(path).read_bytes()).hexdigest()


def regular(path):
    path=Path(path).absolute()
    aliases={Path('/tmp'):Path('/private/tmp'),Path('/var'):Path('/private/var')}
    if any(p.is_symlink() and aliases.get(p)!=p.resolve() for p in [path,*path.parents]): raise ValueError('symlink input/state forbidden')
    return path.resolve()


def dataset_keys(rows):
    """Consume IDs, families and normalized request content, across reordered/renamed sets."""
    out=[]
    for row in rows:
        out.extend([digest(['id',row['case_id']]),digest(['family',row['family']]),
                    digest(['request',' '.join(row['request'].split())])])
    return sorted(set(out))


def check_data(rows,count,catalog):
    if len(rows)!=count or len({r['case_id'] for r in rows})!=count: raise ValueError('dataset count/duplicate ID')
    for r in rows:
        parse_label(r,set(catalog)|{'NONE'})
        if any(not isinstance(r.get(k),str) or not r[k].strip() for k in ['case_id','family','request']): raise ValueError('invalid request/family')
        if sensitive(r['request']): raise ValueError('private marker in synthetic input')
    if len({digest(' '.join(r['request'].split())) for r in rows})!=count: raise ValueError('duplicate request content')


def data_provenance(rows, split):
    sources=[]
    for row in rows:
        value=row.get('source')
        if not isinstance(value,str) or not value.strip() or value.strip().lower() in {'unspecified','unknown','none'}:
            raise ValueError('explicit data source required')
        if not value.startswith('synthetic') or row.get('split')!=split:
            raise ValueError('synthetic evaluation source/split mismatch')
        sources.append(value)
    if not sources:raise ValueError('missing data provenance')
    return sorted(set(sources))


def validate_stage1(dev,skills,frozen,config,target,approval,grant,source):
    p=proposal.plan(dev,skills,frozen,config,target); fp=digest(p)
    if config['provider']!='openai': raise ValueError('stage1 must use production provider contract')
    proposal.validate_approval(approval,fp,config)
    validate_grant(grant,fp,config)
    canonical=regular(proposal.SHARED_RUNS/source/fp)
    result=read(canonical/'result.json'); ledger=read(canonical/'ledger.json')
    if result.get('run_id')!=fp or result.get('source')!=source or result.get('state')!='candidate': raise ValueError('not canonical stage1 candidate')
    if ledger.get('fingerprint')!=fp or ledger.get('source')!=source: raise ValueError('stage1 ledger source/plan mismatch')
    calls=ledger['calls']
    if len({r['id'] for r in calls})!=len(calls): raise ValueError('stage1 duplicate call IDs')
    observations=result['observations']
    if [r['case_id'] for r in observations]!=[r['case_id'] for r in dev]: raise ValueError('stage1 observation order/IDs')
    for case,ob in zip(dev,observations):
        linked=[r for r in calls if r['id'] in {digest([fp,case['case_id'],a]) for a in (0,1)} and r['status']=='ok']
        if len(linked)!=1 or linked[0]['answer']!=ob['selection']: raise ValueError('stage1 per-case response linkage')
    linked=[r for r in calls if r['id'] in {digest([fp,'generate',a]) for a in (0,1)} and r['status']=='ok']
    if len(linked)!=1: raise ValueError('stage1 generation link missing')
    answer=linked[0]['answer']
    for key in ('target_skill','failure_case_ids','hypothesis','proposed_description'):
        if answer[key]!=result[key]: raise ValueError('stage1 generated candidate changed')
    proposal.validate_proposal(answer,target,result['failures'],p['catalog'][target],dev)
    valid_ids={digest([fp,case['case_id'],a]):'select' for case in dev for a in (0,1)}
    valid_ids.update({digest([fp,'generate',a]):'generate' for a in (0,1)})
    for r in calls:
        if valid_ids.get(r['id'])!=r['role'] or r['status'] not in ('ok','uncertain','blocked','invalid','error'): raise ValueError('unexpected stage1 call/status')
        if r['role'] not in ('select','generate') or r['reserved_usd']!=cost(config,r['role']): raise ValueError('stage1 reservation mismatch')
        if r['status']=='ok':
            limits=config['limits'][r['role']]
            if any(type(r.get(k)) is not int or not 0<=r[k]<=limits[l] for k,l in [('input_tokens','input'),('output_tokens','output')]): raise ValueError('stage1 usage invalid')
            if r.get('actual_usd')!=(r['input_tokens']*config['input_per_million']+r['output_tokens']*config['output_per_million'])/1e6: raise ValueError('stage1 usage cost changed')
            if r.get('response_model')!=config['model'] or not isinstance(r.get('response_id'),str): raise ValueError('stage1 response provenance')
            if source=='live' and (re.search('fake|simulation|fixture|mock',str(r.get('request_id'))+' '+r['response_id'],re.I)): raise ValueError('fixture cannot become LIVE')
    if sum(r['reserved_usd'] for r in calls)>config['budget_usd']: raise BudgetError('stage1 budget already exceeded')
    target_paths=[q for q in Path(skills).rglob('SKILL.md') if read_skill(q)[0]==target]
    if len(target_paths)!=1: raise ValueError('target path count')
    before=target_paths[0].read_bytes(); after,_=replace_description(before,result['proposed_description'])
    mode=target_paths[0].stat().st_mode&0o7777
    validate_candidate(before,after,mode,mode)
    if hashlib.sha256(before).hexdigest()!=result['original_sha256'] or hashlib.sha256(after).hexdigest()!=result['candidate_sha256']: raise ValueError('candidate bytes changed')
    return p,fp,result,ledger,dict(path=str(canonical),result_sha=sha(canonical/'result.json'),ledger_sha=sha(canonical/'ledger.json'))


@contextlib.contextmanager
def locked(path):
    regular(path); Path(path).parent.mkdir(parents=True,exist_ok=True)
    with Path(path).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


class Engine:
    """Identical reservation, wire, retry and restart semantics for both modes."""
    def __init__(self,root,identity,config,provider,initial_reserved=0,stop_after=None):
        self.root=regular(root); self.identity=identity; self.fp=digest(identity)
        self.config=config; self.provider=provider; self.initial_reserved=initial_reserved
        self.path=self.root/'runs'/self.fp
        self.stop_after=stop_after; self.new_calls=0; self.prepared=False
        self.authorize=lambda:None

    def __enter__(self):
        self.context=locked(self.path/'run.lock'); self.context.__enter__()
        try:
            dbpath=regular(self.root/'authority.sqlite')
            if not dbpath.exists() and ((self.root/'sets.json').exists() or any((self.root/'runs').glob('*/state.json'))): raise ValueError('authoritative ledger missing')
            self.db=sqlite3.connect(dbpath)
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('CREATE TABLE IF NOT EXISTS states (run TEXT PRIMARY KEY, body TEXT NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS history (run TEXT, hash TEXT, PRIMARY KEY(run,hash))')
            stored=self.db.execute('SELECT body FROM states WHERE run=?',(self.fp,)).fetchone()
            if stored:
                self.state=strict_json(stored[0])
                if not self.db.execute('SELECT 1 FROM history WHERE run=? AND hash=?',(self.fp,digest(self.state))).fetchone(): raise ValueError('authoritative records changed')
                if (self.path/'state.json').exists():
                    exported=read(self.path/'state.json')
                    if not self.db.execute('SELECT 1 FROM history WHERE run=? AND hash=?',(self.fp,digest(exported))).fetchone(): raise ValueError('exported records tampered')
                write(self.path/'state.json',self.state)
            else:
                if (self.path/'state.json').exists(): raise ValueError('authoritative run removed')
                self.state=dict(identity=self.identity,calls=[],events=[])
                self.save()
            if self.state['identity']!=self.identity: raise ValueError('pinned evaluation identity mismatch')
            self.validate_records()
            self.provider.authorize=self.authorize
            return self
        except Exception:
            if hasattr(self,'db'): self.db.close()
            self.context.__exit__(*sys.exc_info()); raise

    def __exit__(self,*args):
        self.provider.close_session(); self.db.close(); self.context.__exit__(*args)

    def save(self):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO states VALUES (?,?)',(self.fp,encoded(self.state)))
            self.db.execute('INSERT OR IGNORE INTO history VALUES (?,?)',(self.fp,digest(self.state)))
        write(self.path/'state.json',self.state)

    def validate_records(self):
        calls=self.state['calls']
        if len({r['id'] for r in calls})!=len(calls): raise ValueError('duplicate persisted calls')
        for r in calls:
            if r['id']!=digest([self.fp,r['key'],r['attempt']]) or r['attempt'] not in (0,1): raise ValueError('call identity changed')
            if r['reserved_usd']!=cost(self.config,r['role']): raise ValueError('reservation changed')
            expected=digest({k:v for k,v in r.items() if k!='record_hash'})
            if r.get('record_hash')!=expected: raise ValueError('persisted record changed')
            if r['status']=='ok':
                if r['response_model']!=self.config['model']: raise ValueError('persisted response model mismatch')
                actual=(r['input_tokens']*self.config['input_per_million']+r['output_tokens']*self.config['output_per_million'])/1e6
                if actual!=r['actual_usd']: raise ValueError('persisted cost mismatch')
        # Event chain is retained through partial runs and binds consumption/open/pin decisions.
        prior=self.fp
        for event in self.state['events']:
            if event['previous']!=prior or event['hash']!=digest({k:v for k,v in event.items() if k!='hash'}): raise ValueError('event chain changed')
            prior=event['hash']

    def seal(self,row): row['record_hash']=digest({k:v for k,v in row.items() if k!='record_hash'})

    def event(self,kind,value):
        old=[e for e in self.state['events'] if e['kind']==kind]
        if old:
            if len(old)!=1 or old[0]['value']!=value: raise ValueError('pinned event changed: '+kind)
            return
        event=dict(kind=kind,value=value,previous=self.state['events'][-1]['hash'] if self.state['events'] else self.fp)
        event['hash']=digest(event); self.state['events'].append(event);self.save()

    def consume(self,keys,kind='consume'):
        keys=sorted(set(keys))
        with locked(self.root/'sets.lock'):
            path=self.root/'sets.json'
            table=self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='consumed'").fetchone()
            if not table:
                # Upgrade earlier stage2 runs only when every exported ownership set
                # matches a committed consume event in the authoritative state DB.
                old=read(path) if path.exists() else {}
                owners=set(old.values())
                for owner in owners:
                    stored=self.db.execute('SELECT body FROM states WHERE run=?',(owner,)).fetchone()
                    if not stored: raise ValueError('consumption owner has no authoritative run')
                    committed=strict_json(stored[0])
                    owned=sorted(k for k,v in old.items() if v==owner)
                    if not any(e['kind']=='consume' and e['value']==digest(owned) for e in committed['events']): raise ValueError('old consumption differs from committed event')
                if not old:
                    for (body,) in self.db.execute('SELECT body FROM states'):
                        if any(e['kind']=='consume' for e in strict_json(body)['events']): raise ValueError('old consumption export missing; cannot reconstruct')
                with self.db:
                    self.db.execute('BEGIN IMMEDIATE')
                    self.db.execute('CREATE TABLE consumed (key TEXT PRIMARY KEY, owner TEXT NOT NULL)')
                    self.db.executemany('INSERT INTO consumed VALUES (?,?)',old.items())
            consumed=dict(self.db.execute('SELECT key,owner FROM consumed'))
            self.db.execute('CREATE TABLE IF NOT EXISTS consumption_history (hash TEXT PRIMARY KEY)')
            # The database is authoritative. A known older export may be left by a
            # crash after commit; restore current ownership rather than losing it.
            if path.exists() and read(path)!=consumed:
                if not self.db.execute('SELECT 1 FROM consumption_history WHERE hash=?',(digest(read(path)),)).fetchone(): raise ValueError('consumption export altered')
                write(path,consumed)
            if any(k in consumed and consumed[k]!=self.fp for k in keys): raise ValueError('set/id/family/content already exposed')
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO consumption_history VALUES (?)',(digest(consumed),))
                self.db.executemany('INSERT OR IGNORE INTO consumed VALUES (?,?)',[(k,self.fp) for k in keys])
                consumed=dict(self.db.execute('SELECT key,owner FROM consumed'))
                self.db.execute('INSERT OR IGNORE INTO consumption_history VALUES (?)',(digest(consumed),))
            write(path,consumed)
        self.event(kind,digest(keys))

    def preflight(self,schedule):
        """Validate every known pair first, then fund every remaining retry slot."""
        if getattr(self.provider,'model',self.config['model'])!=self.config['model']:raise ValueError('known provider model mismatch before budget')
        expected={encoded(item['key']):item for item in schedule}
        if len(expected)!=len(schedule): raise ValueError('duplicate planned comparison key')
        grouped={key:[] for key in expected}
        for row in self.state['calls']:
            key=encoded(row['key'])
            if key not in expected or row['role']!=expected[key]['role']: raise ValueError('unexpected comparison call')
            payload=expected[key].get('payload')
            if payload is not None and row['payload_hash']!=digest(payload): raise ValueError('comparison context/payload mismatch')
            grouped[key].append(row)
        pending=[]; terminal=[]
        for key,item in expected.items():
            rows=sorted(grouped[key],key=lambda r:r['attempt'])
            if rows and [r['attempt'] for r in rows]!=list(range(len(rows))): raise ValueError('missing attempt in comparison pair')
            if len(rows)>2 or (len(rows)==2 and rows[0]['status']!='uncertain'): raise ValueError('selective/extra comparison retry')
            if any(r['status']=='ok' for r in rows): continue
            if rows and rows[-1]['status']!='uncertain': terminal.append(rows[-1]['status']);continue
            if len(rows)==2:terminal.append('error');continue
            pending.extend([item]*(2-len(rows)))
        # All structural/pair mismatches above outrank budget and runtime states.
        if 'invalid' in terminal:raise ResponseError('previous invalid response')
        if 'blocked' in terminal:raise BudgetError('previous model/authorization failure')
        if terminal:raise ProviderError('previous terminal provider failure')
        required=math.fsum([self.initial_reserved]+[r['reserved_usd'] for r in self.state['calls']]+[cost(self.config,item['role']) for item in pending])
        if required>self.config['budget_usd']: raise BudgetError('full remaining reservation including retries exceeds budget')
        for item in pending:
            if item.get('payload') is not None:
                limit=self.config['limits'][item['role']]
                if self.provider.input_bound(item['role'],item['payload'],limit['output'])>limit['input']:raise BudgetError('planned input token bound')
        return bool(pending)

    def admit(self,schedule):
        pending=self.preflight(schedule)
        self.authorize()
        if pending and not self.prepared:
            self.provider.authorize=self.authorize
            self.provider.prepare(self.consent_plan)
            self.prepared=True
        self.authorize()
        self.preflight(schedule)

    def call(self,role,payload,key):
        from .improve_payload import provider_payload
        payload=provider_payload(role,payload)
        self.authorize()
        limit=self.config['limits'][role]
        payload_hash=digest(payload)
        # Validate all prior rows for this logical call before considering budget/runtime failures.
        previous=[r for r in self.state['calls'] if r['key']==key]
        if any(r['payload_hash']!=payload_hash or r['role']!=role for r in previous): raise ValueError('comparison context/payload mismatch')
        for attempt in (0,1):
            cid=digest([self.fp,key,attempt])
            old=next((r for r in previous if r['id']==cid),None)
            if old:
                if old['status']=='ok': return old['answer']
                if old['status']=='uncertain': continue
                if old['status']=='blocked': raise BudgetError('previous model/authorization failure')
                if old['status']=='invalid': raise ResponseError('previous invalid response')
                raise ProviderError('previous permanent failure')
            if self.provider.input_bound(role,payload,limit['output'])>limit['input']: raise BudgetError('input token bound')
            reserved=math.fsum([self.initial_reserved]+[r['reserved_usd'] for r in self.state['calls']]+[cost(self.config,role)])
            if reserved>self.config['budget_usd']: raise BudgetError('shared reservation budget exhausted')
            if self.stop_after is not None and self.new_calls>=self.stop_after: raise ProviderError('simulation interruption; resume same run')
            self.authorize()
            if not self.prepared:
                self.provider.authorize=self.authorize
                self.provider.prepare(self.consent_plan); self.prepared=True
            row=dict(id=cid,key=key,attempt=attempt,role=role,payload_hash=payload_hash,status='uncertain',reserved_usd=cost(self.config,role))
            self.seal(row); self.state['calls'].append(row);self.save()
            started=time.monotonic()
            try:
                from .improve_payload import provider_payload
                response=self.provider.send(role,provider_payload(role,payload),limit['output'],cid)
            except PreflightRejected:
                self.state['calls'].remove(row);self.save();raise
            except (TimeoutError,ConnectionError,RetryableProviderError):
                row['latency_ms']=round(1000*(time.monotonic()-started));self.seal(row);self.save();continue
            except BudgetError:
                row['status']='blocked';self.seal(row);self.save();raise
            except ResponseError:
                row['status']='invalid';self.seal(row);self.save();raise
            except Exception:
                row['status']='error';self.seal(row);self.save();raise ProviderError('provider failure; reservation retained') from None
            try:
                self.authorize()
                if response.get('response_model')!=self.config['model']: raise ResponseError('response model mismatch after transmission; reservation retained')
                for k,l in [('input_tokens','input'),('output_tokens','output')]:
                    if type(response.get(k)) is not int or not 0<=response[k]<=limit[l]: raise ResponseError('invalid usage')
                if role=='select' and (not isinstance(response['answer'],str) or response['answer'] not in set(payload['catalog'])|{'NONE'}): raise ResponseError('invalid selection')
            except (BudgetError,ResponseError,ValueError) as exc:
                row['status']='blocked' if isinstance(exc,BudgetError) else 'invalid';self.seal(row);self.save();raise
            row.update(response,status='ok',latency_ms=round(1000*(time.monotonic()-started)),actual_usd=(response['input_tokens']*self.config['input_per_million']+response['output_tokens']*self.config['output_per_million'])/1e6)
            self.seal(row);self.save(); self.new_calls+=1
            return response['answer']
        raise ProviderError('timeout retries exhausted; unknown usage reserved')

    def measure(self,rows,catalog,description,rounds=1,phase='validation'):
        observations={}
        expected=[]
        for n in range(1,rounds+1):
            for side in ('before','after'):
                active=dict(catalog)
                if side=='after': active[self.identity['target']]=description
                for case in rows:
                    key=[phase,n,side,case['case_id']]; expected.append(key)
                    payload=dict(request=case['request'],catalog=active,none_rule=SELECTOR_RULE)
                    observations[n,side,case['case_id']]=self.call('select',payload,key)
        if any(r['key'][0]==phase and r['key'] not in expected for r in self.state['calls']): raise ValueError('unexpected recorded comparison row')
        return observations

    def card(self,rows,observations,rounds,catalog,scope,candidate):
        sources=data_provenance(rows,'validation' if scope=='pilot' else 'sealed')
        if self.state['identity']['scope']!=scope or self.state['identity']['source']!=self.provider.execution_source:raise ValueError('measurement execution provenance mismatch')
        result=score(rows,observations,rounds,set(catalog))
        result['measurement_provenance']=dict(source=self.state['identity']['source'],scope=self.state['identity']['scope'],data_sources=sources,case_ids=sorted(r['case_id'] for r in rows),split='validation' if scope=='pilot' else 'sealed')
        calls=self.state['calls']
        result.update(scope=scope,source=self.provider.execution_source,run_id=self.fp,
                      candidate_sha256=candidate,records_sha256=digest(self.state),
                      denominator_per_round=len(rows),independent_sample_count=len(rows),
                      initial_reserved_usd=self.initial_reserved,
                      reserved_usd=self.initial_reserved+sum(r['reserved_usd'] for r in calls),
                      usage_cost_usd=sum(r.get('actual_usd',0) for r in calls),
                      tokens_input=sum(r.get('input_tokens',0) for r in calls),tokens_output=sum(r.get('output_tokens',0) for r in calls),
                      unknown_usage_calls=sum(r['status']=='uncertain' for r in calls),
                      pricing_verified=False,**qualification(scope,self.provider.execution_source,result['exit']==0))
        write(self.path/'card.json',result);return result


def qualification(scope,source,passed):
    eligible=scope=='formal' and source=='live' and passed
    return dict(pr_eligible=eligible,eligible_for_pr_review=eligible,
                publish_approval=False,publication_authorized=False,draft_pr_allowed=False)


def measurement_schedule(rows,catalog,target,description,rounds=1,phase='validation',metadata_only=False):
    result=[]
    for n in range(1,rounds+1):
        for side in ('before','after'):
            active=dict(catalog)
            if side=='after':active[target]=description
            for row in rows:
                item=dict(key=[phase,n,side,row['case_id']],role='select')
                if not metadata_only:item['payload']=dict(request=row['request'],catalog=active,none_rule=SELECTOR_RULE)
                result.append(item)
    return result


def eval_grant(grant,identity,c,source):
    scope='synthetic-formal-evaluation' if identity['scope']=='formal' else 'synthetic-pilot-validation'
    expected=dict(kind='SIMULATION-EVAL' if source=='simulated-http' else 'LIVE-EVAL',fingerprint=digest(identity),
                  stage1_plan=identity['stage1_plan'],credential_sha256=c['credential_sha256'],
                  provider='openai',model=c['model'],repo_sha=c['repository']['base_sha'],
                  input_scope=scope,budget_usd=c['budget_usd'])
    if not isinstance(grant,dict) or any(grant.get(k)!=v for k,v in expected.items()): raise BudgetError('separate evaluation scope/plan/budget approval required')
    if not isinstance(grant.get('approver'),str) or not grant['approver'].strip(): raise BudgetError('evaluation approver required')
    if source=='live' and (re.search('test|mock|fixture|synthetic|demo',grant['approver'],re.I) or any(k in grant for k in ('fixture','test_only','api_key','key'))): raise BudgetError('fake approval cannot authorize LIVE')
    return scope


def repository_watch(config):
    # Resolve Git administrative paths once. Per-call checks read only HEAD/ref bytes,
    # avoiding hundreds of Git processes while still detecting a moved approved base.
    from .improve_live import git
    repo=Path(config['repository']['root'])
    def location(name):
        p=Path(git(repo,'rev-parse','--git-path',name).decode().strip())
        return p if p.is_absolute() else repo/p
    head=location('HEAD'); paths=[head,location('packed-refs')]
    text=head.read_text().strip()
    if text.startswith('ref: '):paths.append(location(text[5:]))
    return {str(q):sha(q) if q.exists() else None for q in paths}


def execute(spec,provider,state_root,eval_approval=None,plan_only=False,stop_after=None,replay_budget_lock=None):
    from .eval_formal import read_rows,review_before_open,open_after_aa
    source=provider.execution_source
    if source not in ('live','simulated-http'): raise ValueError('unsupported measurement source')
    if spec.get('project'):
        from .project import context
        from .catalog import read_catalog
        _,cfg,snapshot=context(spec['project'])
        if read_catalog(Path(spec['skills']))!=snapshot: raise ValueError('project catalog mismatch')
        if spec.get('scope')=='formal':
            review_before_open(read(spec['formal_bundle']),snapshot,source,project=spec['project'])
    stage1_config=read(spec['config']); dev=read_rows(spec['dev'])
    data_provenance(dev,'dev')
    original_plan,fp,candidate,ledger,provenance=validate_stage1(dev,spec['skills'],spec['freeze'],stage1_config,spec['target'],read(spec['approval']),read(spec['live_approval']),source)
    c=read(spec['eval_config']) if spec.get('eval_config') else stage1_config
    proposal.config_check(c); validate_config(c)
    # Only formal uses a separately approved account budget; provider/model/repository remain pinned.
    if any(c[k]!=stage1_config[k] for k in c if k not in ('budget_usd','limits')): raise ValueError('stage1/evaluation model/settings mismatch')
    if provider.model!=c['model'] or provider.credential_sha256!=c['credential_sha256']: raise ValueError('provider configuration mismatch')
    scope=spec.get('scope','pilot'); bundle=None; review=None
    if scope=='pilot':
        if c!=stage1_config: raise ValueError('pilot must share stage1 budget/plan')
        validation=read_rows(spec['validation']); check_data(validation,12,original_plan['catalog']); data_provenance(validation,'validation')
        frozen=read(spec['freeze'])
        if digest(validation)!=frozen['validation_hash'] or set(dataset_keys(dev)) & set(dataset_keys(validation)): raise ValueError('pilot validation freeze/family/id/content mismatch')
        data_binding=dict(validation_hash=digest(validation),validation_path=str(regular(spec['validation'])))
        initial_reserved=sum(r['reserved_usd'] for r in ledger['calls'])
    elif scope=='formal':
        if not spec.get('eval_config'): raise ValueError('separate formal configuration/budget required')
        bundle=read(spec['formal_bundle']); review=review_before_open(bundle,original_plan['catalog'],source,project=spec.get('project'))
        data_provenance(review['dev'],'dev')
        dev_keys=set(dataset_keys(dev))
        # Include the full registered stage1 validation exposure even before it was evaluated.
        pilot_validation=read_rows(spec['validation']); check_data(pilot_validation,12,original_plan['catalog'])
        if digest(pilot_validation)!=read(spec['freeze'])['validation_hash']: raise ValueError('pilot exposure freeze mismatch')
        exposed=dev_keys|set(dataset_keys(pilot_validation))
        if exposed & (set(dataset_keys(review['dev']))|set(review['sealed']['keys'])): raise ValueError('pilot/development exposure in formal split')
        if set(dataset_keys(review['dev'])) & set(review['sealed']['keys']): raise ValueError('formal data content overlap')
        data_binding=dict(bundle_hash=digest(bundle),review_binding=review['binding'],sealed_descriptor=review['sealed'],pilot_exposure=digest(sorted(exposed)))
        initial_reserved=0
    else: raise ValueError('scope must be pilot/formal')
    input_paths=[spec[k] for k in ('dev','freeze','config','approval','live_approval','validation','eval_config','formal_bundle') if spec.get(k)]
    if bundle: input_paths += [bundle[k] for k in ('dev','review_cases','review_a','review_b','lock_approval','sealed_descriptor')]
    inputs={str(regular(q)):sha(q) for q in input_paths}
    git_watch=repository_watch(c)
    identity=dict(schema=2,input_files=inputs,scope=scope,source=source,stage1_plan=fp,stage1=provenance,
                  target=spec['target'],config=c,data=data_binding,
                  paths={k:str(regular(spec[k])) for k in ('dev','skills','freeze','config','approval','live_approval')},
                  catalog_hash=digest(original_plan['catalog']),prompt_version='stage2-selector-v1',selector_rule=SELECTOR_RULE,
                  settings=dict(model=c['model'],temperature=0,n=1,store=False,stream=False,service_tier='default'),
                  generation_prompt='stage2-formal-related-development-v2' if scope=='formal' else None,
                  stage1_candidate=candidate['candidate_sha256'],rounds=3 if scope=='formal' else 1)
    estimate=dict(identity=identity,fingerprint=digest(identity),source=source,scope=scope,
                  maximum_calls=433 if scope=='formal' else 24,maximum_with_retry=866 if scope=='formal' else 48,
                  initial_reserved_usd=initial_reserved,maximum_reservation_usd=initial_reserved+2*((432*cost(c,'select')+cost(c,'generate')) if scope=='formal' else 24*cost(c,'select')),
                  approved_limit_usd=c['budget_usd'],pricing_verified=False)
    if plan_only:return estimate
    scope_name=eval_grant(eval_approval,identity,c,source)
    if source=='live' and provider.opener is not None: raise BudgetError('fake transport forbidden for LIVE')
    if source=='simulated-http' and provider.opener is None: raise BudgetError('simulation requires fake transport')
    shared=regular(state_root)
    # A stage1 budget lock is also held for the entire pilot; the stage1 evidence is never rewritten.
    budget_lock=replay_budget_lock or (Path(provenance['path'])/'run.lock' if scope=='pilot' else shared/'formal-budget.lock')
    with locked(budget_lock):
        with Engine(shared,identity,c,provider,initial_reserved,stop_after) as engine:
            if replay_budget_lock and scope=='formal':
                required={'confirmation:data-lock','confirmation:administrator-open'}
                if not required <= {event['kind'] for event in engine.state['events']}: raise ValueError('completed role confirmations required for read-only replay')
            opened_sealed={}
            def authorize():
                if sha(Path(provenance['path'])/'ledger.json')!=provenance['ledger_sha'] or sha(Path(provenance['path'])/'result.json')!=provenance['result_sha']: raise ValueError('stage1 evidence changed')
                current_files={str(q.relative_to(spec['skills'])):dict(sha256=sha(q),mode=q.stat().st_mode&0o7777) for q in Path(spec['skills']).rglob('SKILL.md') if not q.is_symlink()}
                if current_files!=original_plan['skill_files']: raise ValueError('catalog content/mode/path changed')
                if any((sha(q) if Path(q).exists() else None)!=h for q,h in git_watch.items()): raise ValueError('approved repository base changed')
                if any(sha(q)!=h for q,h in opened_sealed.items()): raise ValueError('opened sealed data changed')
                if any(sha(q)!=h for q,h in inputs.items()): raise ValueError('evaluation input changed')
                if spec.get('eval_approval_path') and read(spec['eval_approval_path'])!=eval_approval: raise BudgetError('evaluation approval withdrawn or changed')
                eval_grant(eval_approval,identity,c,source)
            engine.authorize=authorize
            consent_config=dict(c,input_scope=scope_name)
            engine.consent_plan=dict(identity,fingerprint=engine.fp,config=consent_config)
            catalog=original_plan['catalog']
            if scope=='pilot':
                schedule=measurement_schedule(validation,catalog,spec['target'],candidate['proposed_description'])
            else:
                schedule=[dict(key=['development',r['case_id']],role='select',payload=dict(request=r['request'],catalog=catalog,none_rule=SELECTOR_RULE)) for r in review['dev']]
                schedule+=[dict(key=['generate'],role='generate')]
                schedule+=measurement_schedule(review['dev'],catalog,spec['target'],catalog[spec['target']],phase='aa')
                schedule+=measurement_schedule([dict(case_id=i) for i in review['sealed']['ids']],catalog,spec['target'],None,rounds=3,metadata_only=True)
            engine.admit(schedule)
            engine.event('plan',engine.fp)
            engine.consume([],kind='registry-audit')
            if scope=='pilot':
                engine.consume(dataset_keys(validation))
                engine.consume(dataset_keys(dev),kind='development-exposure')
                observations=engine.measure(validation,catalog,candidate['proposed_description'])
                card=engine.card(validation,observations,1,catalog,'pilot',candidate['candidate_sha256'])
            else:
                # All lock checks precede both API calls and sealed request access.
                role_confirmation(engine,'data-lock',review['binding'],bundle['roles']['lock_approver'],source)
                engine.event('data-lock',digest(review['binding']))
                engine.consume(dataset_keys(review['dev']),kind='formal-development-exposure')
                with locked(shared/'sets.lock'):
                    exists=engine.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='consumed'").fetchone()
                    exposures=dict(engine.db.execute('SELECT key,owner FROM consumed')) if exists else (read(shared/'sets.json') if (shared/'sets.json').exists() else {})
                    if any(k in exposures and exposures[k]!=engine.fp for k in review['sealed']['keys']): raise ValueError('sealed set exposed by earlier experiment')
                formal_dev=review['dev'];failures=[]
                for case in formal_dev:
                    selected=engine.call('select',dict(request=case['request'],catalog=catalog,none_rule=SELECTOR_RULE),['development',case['case_id']])
                    if (selected not in case['allowed'] or selected in case['forbidden']) and (spec['target'] in case['allowed'] or selected==spec['target']):
                        failures.append(dict(case_id=case['case_id'],request=case['request'],actual=selected,expected=case['allowed'],forbidden=case['forbidden']))
                if not failures:
                    raise RunStopped(1,'formal development: no failures; no candidate or sealed opening')
                from .improve_payload import analysis_payload
                payload=analysis_payload(spec['target'],failures,catalog)
                a=engine.call('generate',payload,['generate'])
                proposal.validate_proposal(a,spec['target'],failures,catalog[spec['target']],formal_dev)
                target_path=next(q for q in Path(spec['skills']).rglob('SKILL.md') if read_skill(q)[0]==spec['target'])
                before=target_path.read_bytes();after,_=replace_description(before,a['proposed_description'])
                validate_candidate(before,after,target_path.stat().st_mode&0o7777,target_path.stat().st_mode&0o7777)
                candidate_sha=hashlib.sha256(after).hexdigest()
                delta=b''.join(difflib.diff_bytes(difflib.unified_diff,before.splitlines(True),after.splitlines(True),fromfile=str(target_path.relative_to(spec['skills'])).encode(),tofile=str(target_path.relative_to(spec['skills'])).encode(),n=0))
                if sensitive(delta.decode('utf-8')): raise ResponseError('private marker in candidate diff')
                (engine.path/'candidate.diff').write_bytes(delta)
                engine.event('candidate-pin',dict(candidate_sha256=candidate_sha,proposal_hash=digest(a),development_hash=digest(formal_dev)))
                aa=engine.measure(formal_dev,catalog,catalog[spec['target']],phase='aa')
                changed=sum(aa[1,'before',r['case_id']]!=aa[1,'after',r['case_id']] for r in formal_dev)
                engine.event('aa',dict(changes=changed,denominator=48,passed=changed<=4,description_hash=digest(catalog)))
                if changed>4: raise RunStopped(5,'formal A/A unstable: '+str(changed)+'/48; sealed unopened')
                role_confirmation(engine,'administrator-open',dict(candidate=candidate_sha,sealed=review['sealed'],aa=digest(aa_to_json(aa))),bundle['roles']['administrator'],source)
                engine.event('administrator-open',dict(administrator=bundle['roles']['administrator'],sealed_hash=review['sealed']['data_hash'],candidate=candidate_sha))
                engine.admit(schedule)
                engine.consume(review['sealed']['keys'])
                engine.authorize()
                sealed,review_result,sealed_file_sha=open_after_aa(bundle,review,catalog)
                opened_sealed[str(regular(bundle['sealed']))]=sealed_file_sha
                engine.event('review-check',review_result)
                observations=engine.measure(sealed,catalog,a['proposed_description'],rounds=3)
                card=engine.card(sealed,observations,3,catalog,'formal',candidate_sha)
                card.update(aa_changes=changed,a9_initial_agreement=review['initial_agreement'],review_identity_verification='self-attestation plus local role confirmations; not external identity verification')
            # A preview is local; actual publishing still requires a separate diff-bound approval.
            card.update(base_sha=c['repository']['base_sha'],stage1_plan=fp,
                        original_sha256=candidate['original_sha256'],catalog_sha256=digest(catalog),
                        config_sha256=digest(c),data_fingerprint=digest(data_binding),plan_fingerprint=digest(identity),
                        data_sources=data_provenance(validation if scope=='pilot' else sealed,'validation' if scope=='pilot' else 'sealed'),
                        stage1_usage_cost_usd=sum(r.get('actual_usd',0) for r in ledger['calls']),
                        evaluation_usage_cost_usd=card['usage_cost_usd'],
                        combined_usage_cost_usd=card['usage_cost_usd']+(sum(r.get('actual_usd',0) for r in ledger['calls']) if scope=='pilot' else 0))
            card['publish_approval']=False
            description=candidate['proposed_description'] if scope=='pilot' else a['proposed_description']
            # Reconstruct the exact description-only proposal instead of trusting an exported diff.
            target_path=next(q for q in Path(spec['skills']).rglob('SKILL.md') if read_skill(q)[0]==spec['target'])
            original=target_path.read_bytes();updated,_=replace_description(original,description)
            delta=b''.join(difflib.diff_bytes(difflib.unified_diff,original.splitlines(True),updated.splitlines(True),fromfile=str(target_path.relative_to(spec['skills'])).encode(),tofile=str(target_path.relative_to(spec['skills'])).encode(),n=0))
            if sensitive(delta.decode('utf-8')): raise ResponseError('private marker in preview diff')
            card['preview']=dict(diff=delta.decode('utf-8'),repository=c['repository'],candidate_sha256=card['candidate_sha256'],title='Improve '+spec['target']+' description',body='Synthetic explicit-selector evaluation; '+scope+'; '+str(len(card['rounds']))+' rounds; denominator '+str(card['denominator_per_round'])+' per round. Candidate '+card['candidate_sha256']+'. No remote write performed.')
            engine.authorize()
            write(engine.path/'card.json',card)
            return card


def aa_to_json(observations): return [[*key,value] for key,value in sorted(observations.items())]


def role_confirmation(engine,kind,binding,actor,source):
    engine.authorize()
    value=dict(actor=actor,binding=digest(binding))
    old=[e for e in engine.state['events'] if e['kind']=='confirmation:'+kind]
    if old:
        if old[0]['value']!=value: raise ValueError('role approval binding changed')
        return
    if source=='live':
        from .live_consent import confirm_live
        confirmation=dict(engine.consent_plan)
        confirmation['fingerprint']=digest([engine.fp,kind,value])
        confirmation['config']=dict(engine.config,input_scope=kind+'; actor='+actor+'; binding='+digest(binding))
        if confirm_live(confirmation) is not True: raise BudgetError('independent role TTY confirmation required')
    engine.event('confirmation:'+kind,value)


def cli(argv):
    parser=argparse.ArgumentParser(prog='whet eval')
    parser.add_argument('--mode',choices=['simulation','live'],required=True)
    parser.add_argument('--action',choices=['plan','run','check'],default='run')
    parser.add_argument('--scope',choices=['pilot','formal'],default='pilot')
    for flag in ('dev','skills','freeze','config','approval','live-approval','validation','eval-config','eval-approval','formal-bundle'):
        parser.add_argument('--'+flag,type=Path)
    parser.add_argument('--project',type=Path)
    parser.add_argument('--target')
    parser.add_argument('--lab',type=Path)
    parser.add_argument('--simulation-root',type=Path)
    parser.add_argument('--scenario',default='pass',choices=['pass','hold','new-wrong','forbidden','tie','aa4','aa5','timeout','model','mismatch','budget','zero'])
    parser.add_argument('--stop-after',type=int)
    args=parser.parse_args(argv)
    try:
        if args.action=='check':
            if args.scope!='pilot' or any(getattr(args,k) is None for k in ('dev','validation','skills','freeze','config','target')): raise ValueError('pilot data check requires dev/validation/skills/freeze/config/target')
            from . import pilot_check as pc
            from .catalog import read_catalog
            dev=pc.rows(args.dev);validation=pc.rows(args.validation)
            choices=set(read_catalog(args.skills))|{'NONE'}
            pc.inspect(dev,args.dev,choices);pc.inspect(validation,args.validation,choices)
            pc.splits(dev,validation,args.dev,args.validation)
            frozen=pc.load_json(args.freeze)
            for data,path,field in ((dev,args.dev,'dev_hash'),(validation,args.validation,'validation_hash')):
                if digest(data)!=frozen.get(field):pc.fail(path,'freeze fingerprint','검증 입력을 원래 고정본으로 되돌리세요. 새 실험이면 후보 생성 전에 새 freeze를 만드세요.',freeze_input=str(args.freeze))
            p=proposal.plan(dev,args.skills,args.freeze,pc.load_json(args.config),args.target)
            try:check_data(validation,12,p['catalog']);data_provenance(validation,'validation')
            except ValueError:pc.fail(args.validation,'request/source/split','합성 입력의 형식·출처·validation 분할 표시를 확인하세요.')
            print(encoded(dict(action='data-only-check',inputs={k:str(getattr(args,k)) for k in ('dev','validation','freeze','skills','config')},expected=dict(rows=12,families=12),observed={split:dict(rows=len(rows),families=len({r['family'] for r in rows})) for split,rows in [('dev',dev),('validation',validation)]},catalog_count=len(p['catalog']),model=p['config']['model'],price_date=p['config']['price_date'],budget_usd=p['config']['budget_usd'],max_calls_before_retry=p['max_calls_before_retry'],max_calls_with_retry=p['max_calls_with_retry'],reservation_usd=p['pilot_reservation_with_retry_usd'],reservation_before_retry_usd=p['pilot_reservation_usd'],reservation_with_retry_usd=p['pilot_reservation_with_retry_usd'],reservation_fits=p['pilot_reservation_with_retry_usd']<=p['config']['budget_usd'],pricing_verified=False,account_availability='unverified',paid_calls=0,usage_estimate_usd=None)));return 0
        if args.stop_after is not None and args.stop_after<0: raise ValueError('negative interruption limit')
        if args.mode=='simulation':
            from .eval_simulation import setup
            if any(getattr(args,k) is not None for k in ('dev','skills','freeze','config','approval','live_approval','validation','eval_config','eval_approval','formal_bundle','target')): raise ValueError('simulation accepts generated fixtures only')
            if args.lab is None: raise ValueError('simulation --lab required')
            spec,provider,eval_approval,state_root=setup(args)
            if 'no_candidate' in spec:
                print(encoded(dict(state='no_failures',source='simulated-http',development_denominator=len(spec['no_candidate']['observations']),candidate=None,evaluation='not-run',pr_eligible=False,paid_calls=0)));return 1
        else:
            if args.lab or args.simulation_root or args.stop_after is not None or args.scenario!='pass': raise ValueError('simulation controls forbidden in LIVE')
            needed=['dev','skills','freeze','config','approval','live_approval','validation','target']
            if args.scope=='formal':needed+=['eval_config','formal_bundle']
            if any(getattr(args,k) is None for k in needed): raise ValueError('missing LIVE input')
            spec={k:getattr(args,k) for k in needed};spec['scope']=args.scope
            if args.eval_approval: spec['eval_approval_path']=args.eval_approval
            c=read(args.eval_config or args.config)
            provider=OpenAIProvider(c['model'],c['credential_sha256'])
            eval_approval=read(args.eval_approval) if args.eval_approval else None;state_root=LIVE_ROOT
        if args.project: spec['project']=args.project
        result=execute(spec,provider,state_root,eval_approval,plan_only=args.action=='plan',stop_after=args.stop_after)
        print(encoded(result));return result.get('exit',0)
    except RunStopped as exc:
        code=exc.code
        if code==1:
            print(encoded(dict(exit=1,reasons=[str(exc)],source='simulated-http' if args.mode=='simulation' else 'live',pr_eligible=False,denominator_per_round=0)));return 1
    except InputDiagnostic as exc:
        print(str(exc),file=sys.stderr);return 2
    except BudgetError: code=3
    except ProviderError: code=4
    except (ValueError,TypeError,KeyError,OSError,AttributeError,IndexError,StopIteration,sqlite3.Error): code=2
    print('eval input/authorization/provider failure; exit '+str(code),file=sys.stderr)
    return code
