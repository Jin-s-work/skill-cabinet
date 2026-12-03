"""Explicit, isolated fake HTTP. Never a source of LIVE grants or human answers."""
import hashlib
import io
import json
import subprocess
from pathlib import Path
from . import improve as p
from .improve_live import OpenAIProvider, ENDPOINT, MODEL, PRICE_DATE
from .eval_stage2 import read, write, regular, digest, execute, SIM_ROOT
from .eval_formal import descriptor

KEY='sk-proj-'+'A'*64  # reserved manufactured shape, rejected by real provider
KEY_HASH=hashlib.sha256(KEY.encode()).hexdigest()

class Reply(io.BytesIO):
    status=200
    headers={'x-request-id':'req_simulation'}
    def geturl(self): return ENDPOINT

class FakeHTTP:
    def __init__(self,lab,scenario):
        self.lab=lab;self.scenario=scenario;self.formal=False;self.phase='stage1';self.fp=None
        self.lookup={}
    def bind(self,fp):
        self.fp=fp
        for phase,count,rounds in [('development',48,1),('aa',48,1),('validation',48,3)]:
            for i in range(count):
                case_id=('formal-d' if phase!='validation' else 'formal-s')+str(i)
                if phase=='development':
                    key=[phase,case_id]
                    for a in (0,1):self.lookup[digest([fp,key,a])]=(phase,1,'before',i)
                else:
                    for n in range(1,rounds+1):
                        for side in ('before','after'):
                            key=[phase,n,side,case_id]
                            for a in (0,1):self.lookup[digest([fp,key,a])]=(phase,n,side,i)
        for i in range(12):
            for side in ('before','after'):
                key=['validation',1,side,'pilot-v'+str(i)]
                for a in (0,1):self.lookup[digest([fp,key,a])]=('validation',1,side,i)
    def open(self,request,timeout):
        body=json.loads(request.data); payload=json.loads(body['messages'][0]['content'])
        cid=request.get_header('X-client-request-id')
        if len(body['messages'])!=1:raise AssertionError('independent message contract')
        if 'request' in payload and set(payload)!={'request','catalog','none_rule'}:raise AssertionError('selector label leak')
        phase,n,side,i=self.lookup.get(cid,('stage1',1,'before',0))
        answer='doc-summary' if self.scenario=='zero' and not self.formal else 'action-extract'
        if 'request' not in payload:
            answer=json.dumps(dict(target_skill='doc-summary',failure_case_ids=[r['case_id'] for r in payload['failures']],hypothesis='Synthetic hypothesis: summary and extraction overlap.',proposed_description='Summarize decisions and key points. Use for summaries; exclude owner and deadline extraction.'))
        elif self.phase!='stage1':
            if self.scenario=='timeout':raise TimeoutError('synthetic timeout')
            if phase=='aa':answer='action-extract' if side=='after' and i<(5 if self.scenario=='aa5' else 4) else 'doc-summary'
            elif phase=='development':answer='doc-summary' if self.scenario=='zero' else 'action-extract'
            else:
                answer='action-extract' if side=='before' and i<2 else 'doc-summary'
                if self.scenario in ('hold','zero'): answer='doc-summary'
                if self.scenario=='new-wrong' and side=='after' and i==3:answer='action-extract'
                if self.scenario=='forbidden' and side=='after' and n==(2 if self.formal else 1) and i==3:answer='mail-send'
                if self.scenario=='tie' and n==2:answer='action-extract' if i<2 else 'doc-summary'
        response_model='unapproved-model' if self.phase!='stage1' and self.scenario=='model' else body['model']
        with (self.lab/'transport.jsonl').open('a') as stream:
            stream.write(json.dumps(dict(call_id=cid,phase=phase,round=n,side=side,case_index=i,payload=payload,messages=len(body['messages']),model=response_model,source='simulated-http'))+'\n')
        obj=dict(id='chatcmpl-simulation',model=response_model,choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content=answer))],usage=dict(prompt_tokens=100,completion_tokens=100,total_tokens=200))
        return Reply(json.dumps(obj).encode())


def rows(prefix,count,split):
    return [dict(case_id=prefix+str(i),family=prefix+'-family-'+str(i),request='Synthetic '+prefix+' request '+str(i),allowed=['doc-summary'],forbidden=['mail-send'],none_reason=None,split=split,source='synthetic-fixture',slice='generated') for i in range(count)]


def save_rows(path,values): Path(path).write_text('\n'.join(json.dumps(r) for r in values)+'\n')


def setup(args):
    lab=regular(args.lab);lab.mkdir(parents=True,exist_ok=True)
    state_root=regular(args.simulation_root or SIM_ROOT)
    manifest=lab/'fixture.json'
    http=FakeHTTP(lab,args.scenario);http.formal=args.scope=='formal'
    if not manifest.exists():
        repo=lab/'repo';repo.mkdir()
        skills=repo/'skills'
        for name in ('doc-summary','action-extract','mail-send'):
            target=skills/name/'SKILL.md';target.parent.mkdir(parents=True)
            target.write_text('---\nname: '+name+'\ndescription: General '+name+'\n---\nSynthetic body.\n')
        def git(*words):return subprocess.check_output(['git','-C',str(repo),*words],stderr=subprocess.DEVNULL,text=True).strip()
        git('init','-q');git('add','skills');git('-c','user.name=Simulation','-c','user.email=simulation@invalid','-c','commit.gpgsign=false','commit','-qm','synthetic evaluation fixture')
        base=git('rev-parse','HEAD')
        c=dict(provider='openai',model=MODEL,price_date=PRICE_DATE,input_per_million=0.4,output_per_million=1.6,budget_usd=100,limits={k:dict(input=100000 if k=='generate' else 16000,output=1500) for k in ('select','generate')},credential_sha256=KEY_HASH,input_scope='synthetic-development-only',repository=dict(root=str(repo),base_sha=base))
        if args.scenario in ('budget','mismatch') and args.scope=='pilot': c['budget_usd']=12.5*p.cost(c,'select')+p.cost(c,'generate')
        dev=rows('pilot-d',12,'dev');val=rows('pilot-v',12,'validation')
        save_rows(lab/'dev.jsonl',dev);save_rows(lab/'validation.jsonl',val)
        p.freeze(dev,val,lab/'freeze.json');write(lab/'config.json',c)
        plan=p.plan(dev,skills,lab/'freeze.json',c,'doc-summary');fp=digest(plan)
        approval=dict(fingerprint=fp,approver='simulation-owner')
        grant=dict(kind='LIVE',fingerprint=fp,approver='owner',credential_sha256=KEY_HASH,provider='openai',model=MODEL,repo_sha=base,input_scope=c['input_scope'])
        write(lab/'approval.json',approval);write(lab/'live-approval.json',grant)
        spec=dict(dev=str(lab/'dev.jsonl'),skills=str(skills),freeze=str(lab/'freeze.json'),config=str(lab/'config.json'),approval=str(lab/'approval.json'),live_approval=str(lab/'live-approval.json'),validation=str(lab/'validation.jsonl'),target='doc-summary',scope=args.scope)
        if args.scope=='formal':
            d=rows('formal-d',48,'dev');s=rows('formal-s',48,'sealed');sample=d[:12]
            save_rows(lab/'formal-dev.jsonl',d);save_rows(lab/'formal-sealed.jsonl',s);save_rows(lab/'review-cases.jsonl',sample)
            write(lab/'sealed-descriptor.json',descriptor(s))
            a=dict(reviewer='synthetic-reviewer-a',human_attested=True,independent=True,labels=[{k:r[k] for k in ('case_id','allowed','forbidden','none_reason')} for r in sample])
            b=json.loads(json.dumps(a));b['reviewer']='synthetic-reviewer-b'
            for i in (0,1):b['labels'][i]['allowed']=['doc-summary','action-extract']
            write(lab/'review-a.json',a);write(lab/'review-b.json',b)
            roles=dict(data_preparer='synthetic-preparer',experimenter='synthetic-experimenter',lock_approver='synthetic-locker',administrator='synthetic-administrator')
            sealed=descriptor(s)
            binding=dict(dev_hash=digest(d),sealed_descriptor_hash=digest(sealed),review_cases_hash=digest(sample),review_a_hash=digest(a),review_b_hash=digest(b),roles=roles)
            lock=dict(approved=True,approver=roles['lock_approver'],resolutions=[dict(sample[i],reason='Synthetic adjudication; not a human answer.',approved_by=[a['reviewer'],b['reviewer']]) for i in (0,1)],binding=binding)
            write(lab/'lock.json',lock)
            bundle=dict(kind='SIMULATION',dev=str(lab/'formal-dev.jsonl'),sealed=str(lab/'formal-sealed.jsonl'),sealed_descriptor=str(lab/'sealed-descriptor.json'),review_cases=str(lab/'review-cases.jsonl'),review_a=str(lab/'review-a.json'),review_b=str(lab/'review-b.json'),lock_approval=str(lab/'lock.json'),roles=roles)
            write(lab/'bundle.json',bundle)
            formal_config=dict(c,budget_usd=0.00001 if args.scenario in ('budget','mismatch') else 50)
            write(lab/'formal-config.json',formal_config)
            spec.update(eval_config=str(lab/'formal-config.json'),formal_bundle=str(lab/'bundle.json'))
        write(manifest,dict(kind='SIMULATION',scenario=args.scenario,scope=args.scope,spec=spec))
    saved=read(manifest)
    if saved['kind']!='SIMULATION' or saved['scenario']!=args.scenario or saved['scope']!=args.scope: raise ValueError('simulation scenario/scope pinned; no selective remeasurement')
    spec=saved['spec'];c=read(spec['config'])
    provider=OpenAIProvider(MODEL,KEY_HASH,opener=http,key_reader=lambda:KEY)
    provider.user_confirm=lambda plan:True  # Only fake-opener seam; never passed to production.
    # All fixture stage1 storage is isolated from the normal LIVE reservation namespace.
    old_shared=p.SHARED_RUNS;p.SHARED_RUNS=lab/'stage1'
    try:
        outcome=p.propose(read_rows_local(spec['dev']),Path(spec['skills']),Path(spec['freeze']),c,spec['target'],read(spec['approval']),lab/'proposal-export',provider,live_approval=read(spec['live_approval']))
        if outcome['state']=='no_failures':
            p.SHARED_RUNS=old_shared
            return dict(no_candidate=outcome),provider,None,state_root
        http.phase='evaluation'
        estimate=execute(spec,provider,state_root,plan_only=True)
    except Exception:
        p.SHARED_RUNS=old_shared;raise
    # The CLI process owns this isolated namespace until exit. Tests explicitly restore it.
    http.bind(estimate['fingerprint'])
    identity=estimate['identity'];ec=identity['config']
    scope='synthetic-formal-evaluation' if args.scope=='formal' else 'synthetic-pilot-validation'
    eval_approval=dict(kind='SIMULATION-EVAL',fingerprint=estimate['fingerprint'],stage1_plan=identity['stage1_plan'],credential_sha256=KEY_HASH,provider='openai',model=MODEL,repo_sha=ec['repository']['base_sha'],input_scope=scope,budget_usd=ec['budget_usd'],approver='synthetic-evaluator')
    if args.scenario=='mismatch':provider.model='mismatched-model'
    return spec,provider,eval_approval,state_root


def read_rows_local(path):
    from .eval_formal import read_rows
    return read_rows(path)
