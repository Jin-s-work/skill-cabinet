"""Exact-preview publication, canonical replay and resumable create-only transport."""
import argparse
import base64
import difflib
import json
import subprocess
import sys
import tempfile
import os
import stat
import configparser
import re
import shutil
from contextlib import closing
import sqlite3
import hashlib
from urllib.parse import quote
from pathlib import Path
from . import eval_stage2 as e
from .improve import digest, encoded
from .description import replace_description, validate_candidate
from .catalog import read_skill

LIVE_APPROVAL_ROOT=e.ROOT/'.tmp/publish-live-approvals'


def confirm_exact(tty, fingerprint):
    if not tty.isatty(): raise ValueError('human TTY required')
    tty.write('Approve commit, push and draft PR by typing '+fingerprint+'\n');tty.flush()
    if tty.readline().strip()!=fingerprint: raise ValueError('approval declined')


# Trust anchor is deliberately outside the repository and CLI input.
TRUST_CONFIG=Path('/etc').resolve()/'whet/publish-trust.json'
SIGN_NAMESPACE='whet-publish-v1'


def approval_message(fingerprint):
    return ('Whet draft publication v1\n'+fingerprint+'\n').encode()


def trusted_path(path):
    """Every component must be owned by root/current user and not group/world writable."""
    path=Path(path)
    if not path.is_absolute(): raise ValueError('absolute trust path required')
    for component in [*reversed(path.parents),path]:
        info=component.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid not in {0,os.geteuid()} or info.st_mode&0o022:
            raise ValueError('untrusted owner or writable trust path')
        if component==path:
            if not stat.S_ISREG(info.st_mode): raise ValueError('regular trust file required')
        elif not stat.S_ISDIR(info.st_mode): raise ValueError('directory trust ancestor required')
    return path


def approval_valid(a, fingerprint, source):
    if source!='live':
        return a.get('kind')=='LOCAL-SIMULATION' and a.get('fingerprint')==fingerprint
    try:
        if a.get('kind')!='SSH-PUBLISH' or a.get('fingerprint')!=fingerprint: return False
        trust=e.read(trusted_path(TRUST_CONFIG))
        anchor=Path(trust['allowed_signers'])
        if str(anchor).startswith('/etc/'):
            anchor=Path('/etc').resolve()/anchor.relative_to('/etc')
        anchor=trusted_path(anchor)
        if anchor.resolve()==e.ROOT.resolve() or e.ROOT.resolve() in anchor.resolve().parents: return False
        if anchor.stat().st_mode&0o022: return False
        if not anchor.is_absolute() or anchor.is_symlink() or not anchor.is_file(): return False
        if a['identity'] not in trust['identities']: return False
        signature=base64.b64decode(a['signature'],validate=True)
        with tempfile.TemporaryDirectory(prefix='whet-signature-') as d:
            sig=Path(d)/'signature';sig.write_bytes(signature)
            command('ssh-keygen','-Y','verify','-f',str(anchor),'-I',a['identity'],
                    '-n',SIGN_NAMESPACE,'-s',str(sig),data=approval_message(fingerprint))
        return True
    except (ValueError,KeyError,OSError,TypeError): return False


def verify_remote(expected, actual):
    if actual.get('state')!='open' or actual.get('merged') is not False: raise ValueError('PR must be open and unmerged')
    if not actual.get('url') or not actual.get('number') or any(actual.get(k) != v for k,v in expected.items()):
        raise ValueError('remote PR differs from exact approved preview')


class DefinitiveRejection(ValueError):
    pass


def command(*args, cwd=None, data=None):
    env=os.environ.copy()
    if args[0]=='git':
        env={k:v for k,v in env.items() if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL='/dev/null',
                   GIT_CONFIG_SYSTEM='/dev/null',GIT_ATTR_NOSYSTEM='1',GIT_TERMINAL_PROMPT='0',
                   GIT_AUTHOR_DATE='2000-01-01T00:00:00Z',GIT_COMMITTER_DATE='2000-01-01T00:00:00Z')
        args=('git','-c','core.hooksPath=/dev/null','-c','core.attributesFile=/dev/null',
              '-c','protocol.ext.allow=never','-c','protocol.allow=never',
              '-c','protocol.file.allow=always','-c','protocol.https.allow=always',
              '-c','user.name=Whet','-c','user.email=whet@localhost',*args[1:])
    p=subprocess.run(args,cwd=cwd,input=data,capture_output=True,env=env)
    if p.returncode:
        if re.search(rb'HTTP (401|403|404|422)\b',p.stderr): raise DefinitiveRejection('remote rejected operation')
        raise ValueError('transport command failed; reconcile before retry')
    return p.stdout


class GitTransport:
    def __init__(self, remote, base, branch, simulation=False):
        if simulation:
            remote=str(Path(remote).resolve())
            if not Path(remote).is_dir(): raise ValueError('local bare remote required')
            if self._git('--git-dir',remote,'rev-parse','--is-bare-repository').strip()!=b'true': raise ValueError('bare required')
        elif not re.fullmatch(r'https://github.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?',remote):
            raise ValueError('exact GitHub HTTPS repository required')
        self._git('check-ref-format','refs/heads/'+base)
        self._git('check-ref-format','refs/heads/'+branch)
        if base==branch: raise ValueError('dedicated branch required')
        self.remote,self.base,self.branch=remote,base,branch
        self.prepared={}

    def _git(self,*args,**kwargs):
        if type(self) is LocalGitTransport:
            return command('git','-c','protocol.https.allow=never','-c','protocol.ssh.allow=never',*args,**kwargs)
        return command('git',*args,**kwargs)

    def ref(self, branch):
        # Run outside the user's repository: no local pushurl or insteadOf config.
        with tempfile.TemporaryDirectory(prefix='whet-ref-') as d:
            rows=self._git('ls-remote','--heads',self.remote,'refs/heads/'+branch,cwd=d).decode().splitlines()
        return rows[0].split()[0] if rows else None

    def tree(self,d,commit):
        rows=self._git('ls-tree','-rz','--full-tree',commit,cwd=d).split(b'\0')
        return {r.split(b'\t',1)[1]:r.split(b'\t',1)[0].split() for r in rows if r}

    def assert_tree(self,d,commit,p):
        before=self.tree(d,p['base_sha']);after=self.tree(d,commit)
        path=p['file'].encode();mode=p['mode'].encode()
        if path not in before or before[path][0]!=mode or before[path][1]!=b'blob': raise ValueError('base path/mode invalid')
        if self._git('cat-file','blob',before[path][2].decode(),cwd=d)!=base64.b64decode(p['original'],validate=True): raise ValueError('base blob differs')
        if set(before)!=set(after): raise ValueError('tree paths differ')
        if any(before[k]!=after[k] for k in before if k!=path): raise ValueError('unapproved tree entry')
        if after[path][:2]!=[mode,b'blob']: raise ValueError('candidate mode/type differs')
        if self._git('cat-file','blob',after[path][2].decode(),cwd=d)!=base64.b64decode(p['candidate'],validate=True): raise ValueError('candidate blob differs')
        parents=self._git('rev-list','--parents','-n','1',commit,cwd=d).decode().split()
        if parents!=[commit,p['base_sha']]: raise ValueError('commit ancestry differs')
        # Only generated bare config is permitted, including immediately before push.
        config=self._git('config','--local','--list',cwd=d).decode().splitlines()
        if any(not line.startswith(('core.repositoryformatversion=','core.filemode=','core.bare=','core.ignorecase=','core.precomposeunicode=')) for line in config): raise ValueError('untrusted local Git config')

    def build(self, preview):
        path=Path(preview['file'])
        if path.is_absolute() or '..' in path.parts or str(path)!=preview['file']: raise ValueError('invalid tree path')
        with tempfile.TemporaryDirectory(prefix='whet-publish-') as d:
            self._git('init','--bare','--quiet','--template=',d)
            self._git('fetch','--quiet','--no-tags',self.remote,preview['base_sha'],cwd=d)
            self._git('read-tree',preview['base_sha'],cwd=d)
            blob=self._git('hash-object','-w','--stdin',cwd=d,data=base64.b64decode(preview['candidate'],validate=True)).decode().strip()
            self._git('update-index','--cacheinfo',preview['mode']+','+blob+','+preview['file'],cwd=d)
            tree=self._git('write-tree',cwd=d).decode().strip()
            commit=self._git('commit-tree',tree,'-p',preview['base_sha'],cwd=d,data=(preview['title']+'\n').encode()).decode().strip()
            self.assert_tree(d,commit,preview)
            self.prepared[commit]=preview
            yield d,commit

    def push(self, directory, commit):
        self.assert_tree(directory,commit,self.prepared[commit])
        auth=('-c','credential.helper=','-c','credential.helper=!gh auth git-credential') if self.remote.startswith('https://github.com/') else ()
        self._git(*auth,'push','--porcelain','--force-with-lease=refs/heads/'+self.branch+':',self.remote,commit+':refs/heads/'+self.branch,cwd=directory)


def local_git_target(remote):
    if not isinstance(remote,str) or not Path(remote).is_absolute() or str(Path(remote))!=remote: raise ValueError('absolute local Git path required')
    root=e.regular(Path(remote))
    if not root.is_dir() or str(root.resolve())!=remote: raise ValueError('canonical local directory required')
    for name in ('HEAD','config'):
        if not stat.S_ISREG(e.regular(root/name).stat().st_mode): raise ValueError('regular bare metadata required')
    if not e.regular(root/'objects').is_dir() or not e.regular(root/'refs').is_dir(): raise ValueError('bare directories required')
    if (root/'objects/info/alternates').exists(): raise ValueError('alternate object storage forbidden')
    cfg=configparser.ConfigParser(interpolation=None)
    try:cfg.read_string((root/'config').read_text())
    except configparser.Error:raise ValueError('invalid local bare config') from None
    if cfg.defaults():raise ValueError('Git defaults forbidden')
    if cfg.get('core','bare',fallback='false').lower()!='true': raise ValueError('bare Git required')
    for section in cfg.sections():
        allowed={'repositoryformatversion','filemode','bare','ignorecase','precomposeunicode'} if section=='core' else {'url','fetch'} if section=='remote "origin"' else set()
        if not allowed or set(cfg[section])-allowed: raise ValueError('untrusted local bare config')
        if section=='remote "origin"' and not Path(cfg[section].get('url','')).is_absolute(): raise ValueError('local origin required')
    hooks=root/'hooks'
    if hooks.exists() and (hooks.is_symlink() or any(p.is_symlink() or not p.name.endswith('.sample') for p in hooks.iterdir())): raise ValueError('local receive hooks forbidden')
    return remote


class LocalGitTransport(GitTransport):
    """Fixed file-protocol-only implementation for simulation publication."""
    def __setattr__(self,name,value):
        if name not in {'_local_target','remote','base','branch','prepared'} or name in self.__dict__: raise AttributeError('fixed local transport')
        object.__setattr__(self,name,value)
    def __init__(self,remote,base,branch,simulation=True):
        if simulation is not True: raise ValueError('local simulation only')
        if not Path(remote).is_absolute():raise ValueError('absolute local target required')
        remote=local_git_target(str(Path(remote).resolve()))
        self._local_target=remote
        super().__init__(remote,base,branch,True)
    def validate_target(self):
        if self.remote!=self._local_target: raise ValueError('local target changed')
        local_git_target(self.remote)
    def ref(self,branch):
        self.validate_target();return super().ref(branch)
    def build(self,preview):
        self.validate_target();yield from super().build(preview)
    def push(self,directory,commit):
        self.validate_target();return super().push(directory,commit)


class GitHub:
    def __init__(self, remote):
        self.repo=remote.removeprefix('https://github.com/').removesuffix('.git')
    def api(self, path, method='GET', payload=None):
        args=['gh','api','--hostname','github.com','repos/'+self.repo+'/'+path,'--method',method]
        if payload is not None: args+=['--input','-']
        return json.loads(command(*args,data=None if payload is None else json.dumps(payload).encode()))
    def find(self, p):
        rows=self.api('pulls?state=all&per_page=100&head='+quote(self.repo.split('/')[0]+':'+p['head'],safe=''))
        if len(rows)>1: raise ValueError('multiple PRs')
        return rows[0]['number'] if rows else None
    def create(self,p):
        return self.api('pulls','POST',dict(title=p['title'],body=p['body'],base=p['base'],head=p['head'],draft=True))['number']
    def get(self,number,p):
        r=self.api('pulls/'+str(number))
        if r['base']['repo']['full_name']!=self.repo or r['head']['repo']['full_name']!=self.repo: raise ValueError('PR repository mismatch')
        files=self.api('pulls/'+str(number)+'/files?per_page=100')
        if len(files)!=1: raise ValueError('exactly one changed file required')
        tree=self.api('git/trees/'+r['head']['sha']+'?recursive=1')
        base_tree=self.api('git/trees/'+r['base']['sha']+'?recursive=1')
        if tree.get('truncated') or base_tree.get('truncated'): raise ValueError('truncated remote tree')
        def entries(t):return {v['path']:v for v in t['tree'] if v['type']!='tree'}
        head_entries=entries(tree);base_entries=entries(base_tree)
        path=files[0]['filename']
        if path not in base_entries or path not in head_entries: raise ValueError('changed path mismatch')
        if set(head_entries)!=set(base_entries) or any(head_entries[k]!=base_entries[k] for k in head_entries if k!=path): raise ValueError('unapproved remote tree changes')
        def blob(entry):
            if entry['type']!='blob': raise ValueError('regular blob required')
            obj=self.api('git/blobs/'+entry['sha'])
            raw=base64.b64decode(obj['content'],validate=False)
            if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=entry['sha']: raise ValueError('remote blob SHA mismatch')
            return raw
        before=blob(base_entries[path]);after=blob(head_entries[path])
        return dict(state=r['state'],merged=r['merged'],url=r['html_url'],number=r['number'],title=r['title'],body=r['body'],draft=r['draft'],base=r['base']['ref'],base_sha=r['base']['sha'],head=r['head']['ref'],head_sha=r['head']['sha'],diff=exact_diff(path,before,after),files=[dict(path=path,mode=head_entries[path]['mode'],content=after.decode())])


class FakeGitHub:
    """Persistent local simulation only; never claims a GitHub URL."""
    def __setattr__(self,name,value):
        if name!='path' or 'path' in self.__dict__: raise AttributeError('fixed local fake API')
        object.__setattr__(self,name,value)
    def __init__(self,path): self.path=e.regular(Path(path).absolute())
    def find(self,p): return 1 if self.path.exists() else None
    def create(self,p):
        e.write(self.path,dict(p,state='open',merged=False,url='local-simulation://pr/1',number=1));return 1
    def get(self,n,p): return e.read(self.path)


def live_observations(calls):
    successful=[r for r in calls if r.get('status')=='ok']
    if not successful: raise ValueError('no live observations')
    for field,pattern in [('request_id',r'req_[A-Za-z0-9_-]{1,120}'),('response_id',r'chatcmpl-[A-Za-z0-9_-]{1,100}')]:
        ids=[r.get(field) for r in successful]
        if any(not isinstance(v,str) or not re.fullmatch(pattern,v) or re.search('fake|mock|fixture|simulation|synthetic|test',v,re.I) for v in ids): raise ValueError('provider observation ID required')
        if len(ids)!=len(set(ids)): raise ValueError('duplicate provider observation IDs')
    if any(r.get('source','live')!='live' for r in successful): raise ValueError('non-live observation')


def replay(spec, provider, root, grant):
    estimate=e.execute(spec,provider,root,plan_only=True)
    fp=estimate['fingerprint']; path=Path(root)/'runs'/fp
    if not (path/'card.json').is_file(): raise ValueError('completed canonical evaluation required')
    old=e.read(path/'card.json')
    if (Path(root)/'authority.sqlite-wal').exists(): raise ValueError('quiescent canonical database required')
    # Read authority first; a copied/exported card can never create a run.
    import sqlite3
    with closing(sqlite3.connect('file:'+str(Path(root)/'authority.sqlite')+'?mode=ro&immutable=1',uri=True)) as db:
        row=db.execute('SELECT body FROM states WHERE run=?',(fp,)).fetchone()
    if not row or digest(json.loads(row[0]))!=old['records_sha256']: raise ValueError('canonical receipt mismatch')
    if provider.execution_source=='live':
        if Path(root).resolve()!=e.LIVE_ROOT.resolve() or provider.opener is not None: raise ValueError('canonical live transport required')
        state=json.loads(row[0])
        if state['identity']['source']!='live': raise ValueError('live observation source required')
        stage1=Path(state['identity']['stage1']['path'])
        expected=e.ROOT/'.tmp/improve-reservations/live'/state['identity']['stage1_plan']
        if stage1.resolve()!=expected.resolve(): raise ValueError('canonical live stage1 required')
        live_observations(state['calls']+e.read(stage1/'ledger.json')['calls'])
    # A completed replay must not prepare credentials, confirm roles or send requests.
    provider.prepare=lambda *a,**k: (_ for _ in ()).throw(ValueError('incomplete evaluation'))
    provider.send=lambda *a,**k: (_ for _ in ()).throw(ValueError('incomplete evaluation'))
    with tempfile.TemporaryDirectory(prefix='whet-regrade-') as d:
        isolated=Path(d)/'registry';shutil.copytree(root,isolated)
        card=e.execute(spec,provider,isolated,grant,replay_budget_lock=isolated/'budget.lock')
    if card!=old: raise ValueError('receipt regrade changed')
    return card


def preview(spec,provider,root,grant,remote,base,head,simulation=False):
    remote=str(Path(remote).resolve()) if simulation else remote
    card=replay(spec,provider,root,grant)
    c=e.read(spec.get('eval_config') or spec['config']); repo=c['repository']
    original_path=next(q for q in Path(spec['skills']).rglob('SKILL.md') if read_skill(q)[0]==spec['target'])
    # The authoritative generation row supplies the formal candidate description.
    state=e.read(Path(root)/'runs'/card['run_id']/'state.json')
    if spec['scope']=='formal':
        generated=next(r for r in state['calls'] if r['key']==['generate'] and r['status']=='ok')
        description=generated['answer']['proposed_description']
    else:
        description=e.read(Path(state['identity']['stage1']['path'])/'result.json')['proposed_description']
    raw=original_path.read_bytes();updated,_=replace_description(raw,description)
    validate_candidate(raw,updated,original_path.stat().st_mode&0o7777,original_path.stat().st_mode&0o7777)
    import hashlib
    if hashlib.sha256(updated).hexdigest()!=card['candidate_sha256']: raise ValueError('candidate mismatch')
    file=str(original_path.relative_to(Path(repo['root'])))
    if '..' in Path(file).parts or Path(file).is_absolute(): raise ValueError('target outside repository')
    eligible=card['scope']=='formal' and card['exit']==0 and (simulation or card['source']=='live')
    body=encoded(measurement(card,c['model']))
    result=dict(remote=remote,base=base,base_sha=card['base_sha'],head=head,file=file,mode='100755' if original_path.stat().st_mode&0o111 else '100644',original=base64.b64encode(raw).decode(),candidate=base64.b64encode(updated).decode(),diff=exact_diff(file,raw,updated),title=card['preview']['title'],body=body,source=card['source'],receipt=digest(card),eligible=eligible,waiting_reasons=[] if eligible else ['formal strict pass with canonical live observations required',*card.get('reasons',[])],simulation=simulation,evaluation_spec={k:str(v) if isinstance(v,Path) else v for k,v in spec.items()})
    result['fingerprint']=digest(result)
    return result


def measurement(card, model):
    """Reject incomplete evidence before deriving signed publication text."""
    import math
    rounds=card['rounds']; pairs=card['pairs']
    if not isinstance(card['data_sources'],list) or not card['data_sources'] or any(not isinstance(x,str) or not x or x.strip().lower() in {'unspecified','unknown','none'} or not x.startswith('synthetic') for x in card['data_sources']):raise ValueError('missing data provenance')
    count=12 if card['scope']=='pilot' else 48 if card['scope']=='formal' else 0
    expected=1 if card['scope']=='pilot' else 3
    if not count or len(rounds)!=expected or card['source'] not in {'live','simulated-http'}:
        raise ValueError('measurement scope/source mismatch')
    reference=None
    for n,r in enumerate(rounds,1):
        group=[p for p in pairs if p['round_number']==n]
        ids=[p['case_id'] for p in group]
        if len(ids)!=count or len(set(ids))!=count or (reference is not None and set(ids)!=reference):
            raise ValueError('measurement case set mismatch')
        reference=set(ids)
        expected_provenance=dict(source=card['source'],scope=card['scope'],data_sources=card['data_sources'],case_ids=sorted(reference),split='validation' if card['scope']=='pilot' else 'sealed')
        if card['measurement_provenance']!=expected_provenance:raise ValueError('measurement provenance mismatch')
        from collections import Counter
        categories=Counter(p['category'] for p in group)
        before=categories['정답 유지']+categories['새 오답']; after=categories['정답 유지']+categories['고쳐짐']
        if r['round']!=n or r['denominator']!=count or r['before_correct']!=before or r['after_correct']!=after or r['categories']!=dict(categories) or r['forbidden']!=sum(p['forbidden'] for p in group):
            raise ValueError('measurement denominator/score mismatch')
        if r['before_rate']!=before/count or r['after_rate']!=after/count or r['delta_pp']!=100*(after-before)/count:raise ValueError('measurement rate mismatch')
    if len(pairs)!=count*expected or card['denominator_per_round']!=count or card['independent_sample_count']!=count:
        raise ValueError('measurement totals mismatch')
    cost=card.get('combined_usage_cost_usd')
    if cost is not None and (type(cost) not in (int,float) or not math.isfinite(cost) or cost<0):raise ValueError('invalid cost')
    return dict(scope=card['scope'],source=card['source'],experiment=card['run_id'],candidate=card['candidate_sha256'],model=model,
                independent_sample_count=count,round_count=expected,case_ids=sorted(reference),rounds=rounds,reasons=card['reasons'],
                data_sources=card['data_sources'],cost_usd=cost,cost_status='unestimated' if cost is None else 'provider usage estimate' if card['source']=='live' else 'simulation estimate',
                measurement=f"{card['source']}: {count} independent cases, {expected} paired rounds; same case set each round.")


def repository_remote(root):
    config=command('git','config','--local','--list',cwd=root).decode().splitlines()
    if any(re.match(r'url\..*\.(insteadof|pushinsteadof)=',v,re.I) for v in config): raise ValueError('URL rewriting forbidden')
    urls=[v.split('=',1)[1] for v in config if v.startswith('remote.origin.url=')]
    pushes=[v.split('=',1)[1] for v in config if v.startswith('remote.origin.pushurl=')]
    if len(urls)!=1 or (pushes and pushes!=urls): raise ValueError('remote push URL differs')
    return urls[0]


def exact_diff(path,before,after):
    return b''.join(difflib.diff_bytes(difflib.unified_diff,before.splitlines(True),after.splitlines(True),fromfile=path.encode(),tofile=path.encode(),n=0)).decode()


def expected_pr(p,commit):
    return dict(title=p['title'],body=p['body'],draft=True,base=p['base'],base_sha=p['base_sha'],head=p['head'],head_sha=commit,diff=p['diff'],files=[dict(path=p['file'],mode=p['mode'],content=base64.b64decode(p['candidate']).decode())])


def publish(p, approval, git, api, journal):
    if digest({k:v for k,v in p.items() if k!='fingerprint'})!=p['fingerprint']: raise ValueError('preview changed')
    source='simulated-http' if p['simulation'] else 'live'
    if not p['eligible'] or not approval_valid(approval,p['fingerprint'],source): raise ValueError('exact preview signature required')
    if p['simulation']:
        if p['source']!='simulated-http':raise ValueError('simulation source required')
        if type(git) is not LocalGitTransport or type(api) is not FakeGitHub: raise ValueError('fixed local simulation adapters required')
        if set(vars(git))!={'_local_target','remote','base','branch','prepared'} or set(vars(api))!={'path'}:raise ValueError('fixed adapter state required')
        if type(git.prepared) is not dict or any(type(v) is not str for v in (git.remote,git.base,git.branch)):raise ValueError('fixed local adapter values required')
        if type(api.path) is not type(Path()):raise ValueError('fixed local fake storage required')
        git.validate_target()
        if p['remote']!=git.remote: raise ValueError('local preview target mismatch')
    if not p['simulation']:
        if p['source']!='live' or not isinstance(api,GitHub) or type(git) is not GitTransport: raise ValueError('live adapters required')
        spec=p['evaluation_spec'];c=e.read(spec.get('eval_config') or spec['config'])
        if repository_remote(c['repository']['root'])!=p['remote']: raise ValueError('repository remote mismatch')
        provider=e.OpenAIProvider(c['model'],c['credential_sha256'])
        current=preview(spec,provider,e.LIVE_ROOT,e.read(spec['eval_approval_path']),p['remote'],p['base'],p['head'])
        if current!=p: raise ValueError('live receipt or scope changed')
    if git.remote!=p['remote'] or git.base!=p['base'] or git.branch!=p['head']: raise ValueError('transport scope mismatch')
    journal=Path(journal)
    with e.locked(journal.with_suffix('.lock')):
        old=e.read(journal) if journal.exists() else {}
        if old and old['fingerprint']!=p['fingerprint']: raise ValueError('journal approval conflict')
        state=dict(old)
        def reconcile(commit,number):
            actual=api.get(number,p);verify_remote(expected_pr(p,commit),actual)
            if api.find(p)!=number: raise ValueError('PR count changed')
            if git.ref(p['base'])!=p['base_sha'] or git.ref(p['head'])!=commit: raise ValueError('remote refs changed')
            state.update(fingerprint=p['fingerprint'],commit=commit,status='verified',remote=actual)
            e.write(journal,state);return state
        # Every resume queries the PR first; uncertain states perform no remote writes.
        try:
            number=api.find(p)
            if old:
                if number is not None: return reconcile(old['commit'],number)
                if old['status'] in ('pr-create-uncertain','verified','reconcile-uncertain'):
                    state.update(status='pr-create-uncertain',reason='PR absent or not yet visible');e.write(journal,state)
                    raise ValueError('PR state uncertain; no new writes')
            elif number is not None: raise ValueError('preexisting PR without ownership journal')
        except (ValueError,OSError,KeyError):
            if old:
                state.update(status='reconcile-uncertain',reason='remote reconciliation not confirmed');e.write(journal,state)
            raise
        if git.ref(p['base'])!=p['base_sha']: raise ValueError('base moved')
        for directory,commit in git.build(p):
            if old and old['commit']!=commit: raise ValueError('commit changed')
            expected=expected_pr(p,commit)
            remote_head=git.ref(p['head'])
            if remote_head and (not old or remote_head!=old['commit']): raise ValueError('branch already owned or changed')
            state=dict(fingerprint=p['fingerprint'],commit=commit,status='prepared')
            e.write(journal,state)
            if not remote_head: git.push(directory,commit)
            if git.ref(p['head'])!=commit: raise ValueError('pushed head not confirmed')
            state['status']='pushed';e.write(journal,state)
            number=api.find(p)
            if number is None:
                state['status']='pr-create-uncertain';e.write(journal,state)
                try: number=api.create(expected)
                except DefinitiveRejection:
                    state['status']='pushed';e.write(journal,state);raise
            try:return reconcile(commit,number)
            except (ValueError,OSError,KeyError):
                state.update(status='reconcile-uncertain',reason='remote PR verification failed');e.write(journal,state);raise


def cli(argv):
    parser=argparse.ArgumentParser(prog='whet improve publish/preview/approve')
    parser.add_argument('action',choices=['preview','approve','publish'])
    parser.add_argument('--mode',choices=['live','local-simulation'],required=True)
    parser.add_argument('--spec',type=Path,required=True)
    parser.add_argument('--remote',required=True);parser.add_argument('--base',required=True);parser.add_argument('--head',required=True)
    parser.add_argument('--state',type=Path,required=True);parser.add_argument('--draft',action='store_true')
    parser.add_argument('--signature',type=Path);parser.add_argument('--signer');parser.add_argument('--message-out',type=Path)
    a=parser.parse_args(argv)
    try:
        s=e.read(a.spec);simulation=a.mode=='local-simulation'
        if simulation:
            lab=Path(s['lab']).resolve();root=Path(s['simulation_root']).resolve()
            fixture=e.read(lab/'fixture.json')
            if fixture['kind']!='SIMULATION' or fixture['scope']!=s['scope'] or fixture['scenario']!=s['scenario']: raise ValueError('simulation fixture mismatch')
            spec=fixture['spec'];c=e.read(spec['config'])
            e.proposal.SHARED_RUNS=lab/'stage1'
            def blocked(*args,**kwargs):raise ValueError('read-only simulation replay')
            provider=e.OpenAIProvider(c['model'],c['credential_sha256'],opener=blocked,key_reader=blocked)
            estimate=e.execute(spec,provider,root,plan_only=True)
            grant=dict(kind='SIMULATION-EVAL',fingerprint=estimate['fingerprint'],stage1_plan=estimate['identity']['stage1_plan'],credential_sha256=c['credential_sha256'],provider='openai',model=c['model'],repo_sha=c['repository']['base_sha'],input_scope='synthetic-formal-evaluation' if s['scope']=='formal' else 'synthetic-pilot-validation',budget_usd=estimate['identity']['config']['budget_usd'],approver='synthetic-evaluator')
        else:
            spec=s;root=e.LIVE_ROOT
            c=e.read(spec.get('eval_config') or spec['config'])
            provider=e.OpenAIProvider(c['model'],c['credential_sha256']);grant=e.read(spec['eval_approval_path'])
            if a.remote!=repository_remote(c['repository']['root']): raise ValueError('approved exact repository remote required')
        p=preview(spec,provider,root,grant,a.remote,a.base,a.head,simulation)
        approval_path=a.state/'approval.json'
        if a.message_out: a.message_out.write_bytes(approval_message(p['fingerprint']))
        if a.action=='preview': print(encoded({k:v for k,v in p.items() if k not in ('original','candidate')}));return 0
        if a.action=='approve':
            print(encoded({k:v for k,v in p.items() if k not in ('original','candidate')}))
            if not p['eligible']: raise ValueError('publication gate held')
            old=e.read(approval_path) if approval_path.exists() else {}
            if approval_valid(old,p['fingerprint'],p['source']): return 0
            if simulation: raise ValueError('simulation approval supplied by local harness only')
            if not a.signature or not a.signer: raise ValueError('independent user signature required')
            receipt=dict(kind='SSH-PUBLISH',fingerprint=p['fingerprint'],identity=a.signer,signature=base64.b64encode(a.signature.read_bytes()).decode())
            if not approval_valid(receipt,p['fingerprint'],'live'): raise ValueError('signature rejected')
            e.write(approval_path,receipt)
            return 0
        if not a.draft: raise ValueError('--draft required')
        git=(LocalGitTransport if simulation else GitTransport)(a.remote,a.base,a.head,simulation)
        api=FakeGitHub(a.state/'fake-pr.json') if simulation else GitHub(a.remote)
        print(encoded(publish(p,e.read(approval_path),git,api,a.state/'journal.json')));return 0
    except (ValueError,KeyError,OSError,TypeError,StopIteration,sqlite3.Error,e.BudgetError,e.ProviderError,e.RunStopped) as exc:
        print('publish blocked; inspect preview and last journal state',file=sys.stderr);return 2
