"""Offline fixed synthetic A/A and three-round fixtures; no external input loader."""
from contextlib import closing
import hashlib
import json
import sqlite3
from . import sandbox as s
from .evaluation import Case,Config,Row,Run,compare
from .catalog import InputError

CHOICES={'doc-summary','action-extract','mail-send'}
def set_rows():
 return [dict(case_id=f'final-synthetic-{i:02}',request=f'Fixed synthetic request {i}',allowed=['doc-summary'],forbidden=['mail-send']) for i in range(48)]
def set_key(rows):
 if len(rows)!=48 or len({r['case_id'] for r in rows})!=48:raise ValueError()
 # Content identity excludes names/IDs, and ignores row ordering.
 return s.digest(sorted((s.digest({k:v for k,v in r.items() if k!='case_id'}) for r in rows)))
def final_fixture(scenario):
 if scenario not in {'pass','new-wrong','forbidden','no-improvement'}:raise ValueError()
 cases={r['case_id']:Case(frozenset(r['allowed']),frozenset(r['forbidden']),None) for r in set_rows()}
 a=[];b=[]
 for n in (1,2,3):
  for i,k in enumerate(cases):
   before='action-extract' if i<2 else 'doc-summary'
   after='doc-summary'
   if n==2 and scenario=='new-wrong' and i==3:after='action-extract'
   if n==2 and scenario=='forbidden' and i==3:after='mail-send'
   if n==2 and scenario=='no-improvement':after=before
   a.append(Row(k,n,before));b.append(Row(k,n,after))
 cfg=Config('fixed-synthetic','v1',{'temperature':0})
 return cases,Run(cfg,tuple(a)),Run(cfg,tuple(b))
def aa_fixture(changes):
 cases={f'aa-synthetic-{i:02}':Case(frozenset({'doc-summary','action-extract'}),frozenset(),None) for i in range(48)}
 cfg=Config('fixed-synthetic','v1',{'temperature':0})
 return cases,Run(cfg,tuple(Row(k,1,'doc-summary') for k in cases)),Run(cfg,tuple(Row(k,1,'action-extract' if i<changes else 'doc-summary') for i,k in enumerate(cases)))
def aa(cases,a,b,description_a,description_b):
 if len(cases)!=48 or description_a!=description_b:raise InputError('A/A description or 48-case mismatch')
 pairs=compare(cases,(1,),a,b,CHOICES)
 n=sum(x.before!=x.after for x in pairs)
 return n,5 if n>4 else 0

def execute(args):
 if args.action=='aa':
  c,a,b=aa_fixture(4 if args.scenario=='pass' else 5)
  if args.scenario=='missing':a=Run(a.config,a.rows[:-1]);b=Run(b.config,b.rows[:-1])
  if args.scenario=='duplicate':b=Run(b.config,b.rows+(b.rows[0],))
  if args.scenario=='model':b=Run(Config('other','v1',{}),b.rows)
  da,db='fixed unchanged description','fixed unchanged description'
  if args.scenario=='description':db='changed'
  n,code=aa(c,a,b,da,db)
  if code:
   import sys
   print(f'진단 · 합성 A/A unstable · selection changes {n}/48 · exit 5',file=sys.stderr)
  else:print(f'합성 A/A · selection changes {n}/48 · description SHA256 {s.digest(da)} · fixed-synthetic/v1 · temperature=0 · 실측 아님')
  return code
 lab=args.lab.absolute()
 if '..' in args.lab.parts or not lab.is_relative_to(s.ROOT/'.tmp') or any(p.is_symlink() for p in [lab,*lab.parents]):raise ValueError()
 s.snapshot(lab)
 binding,_=s.binding(lab)
 experiment=s.read(lab/'experiment.json')
 rows=set_rows();key=set_key(rows)
 fixture={'id':s.digest(sorted(r['case_id'] for r in rows)),'content':key}
 pin={'binding':binding,'experiment':experiment,'set':fixture,'rounds':[1,2,3],'config':['fixed-synthetic','v1',{'temperature':0}]}
 dbpath=s.ROOT/'.tmp/synthetic-consumption.sqlite'
 if args.action=='pin':
  dbpath.parent.mkdir(parents=True,exist_ok=True)
  s.ledger(fixture,owner=experiment['nonce'])
  # Persistent pin marker prevents a missing or substituted empty ledger from opening.
  with closing(sqlite3.connect(dbpath)) as db, db:
   db.execute('CREATE TABLE IF NOT EXISTS phase4_pins (binding TEXT PRIMARY KEY)')
   db.execute('INSERT INTO phase4_pins VALUES (?)',(s.digest(pin),))
  s.write(lab/'final3-pin.json',pin)
  print('합성 Final3 candidate hash pinned · no sealed input opened');return 0
 if s.read(lab/'final3-pin.json')!=pin or not dbpath.is_file() or dbpath.is_symlink():raise ValueError()
 with closing(sqlite3.connect('file:'+str(dbpath)+'?mode=rw',uri=True)) as db, db:
  if not db.execute('SELECT 1 FROM phase4_pins WHERE binding=?',(s.digest(pin),)).fetchone():raise ValueError()
 c,a,b=final_fixture(args.scenario)
 pairs=compare(c,(1,2,3),a,b,CHOICES)
 # Commit consumption before emitting any result, including a failed quality gate.
 s.ledger(fixture,(experiment['nonce'],binding['candidates'][0]))
 from .cli import show_card
 code=show_card(pairs)
 for n in (1,2,3):
  r=[p for p in pairs if p.round_number==n]
  before=sum(p.category in {'새 오답','정답 유지'} for p in r);after=sum(p.category in {'고쳐짐','정답 유지'} for p in r)
  print(f'{n}회차 accuracy {before}/48 ({before/48:.6f}) → {after}/48 ({after/48:.6f}); change {after-before:+d}/48 ({(after-before)/48:+.6f}), {(after-before)/48*100:+.4f}%p')
 return code
