"""Presentation of an authoritative decision, never an additional scorer."""
from .improve import digest

VERDICTS={'HOLD':'변경 보류','PROPOSAL':'다음 검토로 제안 가능','WAITING':'근거 대기','INVALID':'비교 불가'}

def _seal_authoritative(document):
 """Bind exact export bytes (canonical JSON) and addresses to existing metric hits."""
 doc=dict(document);doc.pop('presentation',None)
 index={}
 for row in doc['cases']:
  key=(row['alias'],row['round'])
  if key in index or type(row['round']) is not int or row['round']<1:raise ValueError('duplicate/invalid evidence round')
  index[key]=row
 for name,field in [('cases','alias'),('families','family'),('rounds','round'),('pairs',None)]:
  metric=doc['metrics'][name];n=len({r[field] for r in doc['cases']}) if field else len(doc['cases'])
  if type(metric['numerator']) is not int or type(metric['denominator']) is not int or (metric['numerator'],metric['denominator'])!=(n,n) or metric['cases']!=doc['cases'] or metric['population']!=doc['cases']:raise ValueError('cardinality evidence mismatch: '+name)
 if doc['decision']['verdict'] in ('HOLD','PROPOSAL'):
  from .evaluation import Config,Run,Row,parse_label,compare,gate_reasons
  labels={};families={}
  for r in doc['cases']:
   key,label=parse_label(dict(case_id=r['alias'],allowed=r['allowed'],forbidden=r['forbidden'],none_reason=r.get('none_reason')),set(doc['catalog'])|{'NONE'})
   if key in labels and (labels[key]!=label or families[key]!=r['family']):raise ValueError('case labels/family differ across rounds')
   labels[key]=label;families[key]=r['family']
  runs={side:Run(Config(doc['configuration']['sides'][side]['model'],doc['configuration']['sides'][side]['version'],dict(settings_sha256=doc['configuration']['sides'][side]['settings_sha256'])),tuple(Row(r['alias'],r['round'],r[side]) for r in doc['cases'])) for side in ('before','after')}
  pairs=compare(labels,tuple(sorted({r['round'] for r in doc['cases']})),runs['before'],runs['after'],set(doc['catalog'])|{'NONE'})
  expected={(q.case_id,q.round_number):q for q in pairs}
  if any(r['category']!=expected[(r['alias'],r['round'])].category for r in doc['cases']):raise ValueError('row category differs from evaluator')
  reasons=gate_reasons(pairs)
  if doc['decision']['reasons']!=reasons or doc['decision']['verdict']!=('HOLD' if reasons else 'PROPOSAL') or doc['decision']['exit']!=int(bool(reasons)):raise ValueError('decision differs from existing strict evaluator')
 else:
  for key in ('target_missing_before','target_missing_after','target_overselection_before','target_overselection_after','neighbor_new_wrong','neighbor_forbidden','total_before','total_after'):
   if doc['metrics'][key]['numerator'] is not None or doc['metrics'][key]['cases']:raise ValueError('unmeasured cannot become measured zero')
 witnesses={}
 for name,metric in doc['metrics'].items():
  for field in ('cases','population'):
   seen=set()
   for row in metric[field]:
    key=(row['alias'],row['round'])
    if key in seen or key not in index or row!=index[key]:raise ValueError('inconsistent evidence reference')
    seen.add(key)
  if any(row not in metric['population'] for row in metric['cases']):raise ValueError('hit outside population')
  if metric.get('display')!='count':
   if type(metric['denominator']) is not int or metric['denominator']!=len(metric['population']):raise ValueError('population denominator mismatch')
   if metric['numerator'] is not None and (type(metric['numerator']) is not int or metric['numerator']!=len(metric['cases'])):raise ValueError('hit numerator mismatch')
  witnesses[name]=[dict(alias=r['alias'],round=r['round']) for r in metric['cases']]
 primary=None
 for name in ('neighbor_new_wrong','neighbor_forbidden','target_missing_after','target_overselection_after'):
  if witnesses.get(name):
   primary=dict(metric=name,**min(witnesses[name],key=lambda x:(x['alias'],x['round'])));break
 diff=(doc.get('candidate') or {}).get('diff','')
 description=dict(removed=[line[1:] for line in diff.splitlines() if line.startswith('-') and not line.startswith('---')],added=[line[1:] for line in diff.splitlines() if line.startswith('+') and not line.startswith('+++')],notes=doc.get('description_notes',{}))
 reasons={}
 for row in doc['cases']:
  allowed=' / '.join(doc['catalog'].get(k,k) for k in row['allowed']);after=doc['catalog'].get(row['after'],row['after'])
  reasons[row['alias']+'/'+str(row['round'])]=f'허용한 기능은 {allowed}입니다. 변경 후 {after} 선택이 기록됐습니다 · {row["category"]}.'
 sides=doc['configuration'].get('sides',{});conditions='전후 모델 설정 비교 미측정'
 if set(sides)=={'before','after'}:
  conditions=' · '.join(label+(' 같음' if sides['before'][field]==sides['after'][field] else ' 다름') for label,field in [('모델','model'),('버전','version'),('설정','settings_sha256')])
 short=doc['decision']['next_action'].split('.',1)[0].replace('strict','보수적 채점 기준')+'.'
 doc['presentation']=dict(short_next_action=short,conditions=conditions,contract='whet.decision-view.v1',verdict=VERDICTS[doc['decision']['verdict']],primary=primary,witnesses=witnesses,reasons=reasons,description=description)
 doc['presentation']['binding']=digest(doc)
 return doc

def _public_base(document):
 keys=('schema','input_contract','source','target','decision','metrics','cases','candidate','configuration','fingerprints','catalog','waiting','description_notes','development')
 doc={k:document[k] for k in keys if k in document}
 doc['publication']=dict(scope='public synthetic evidence; no local replay authority',replay_available=False)
 return doc

def attach(document):
 """Untrusted caller boundary: replay the registered immutable source, never re-sign it."""
 import sqlite3
 from contextlib import closing
 from pathlib import Path
 from . import decision
 from .improve import encoded
 doc=dict(document);doc.pop('presentation',None)
 with closing(sqlite3.connect((decision.store.ROOT/'experiments.sqlite').resolve().as_uri()+'?mode=ro',uri=True)) as db:
  row=db.execute('SELECT output FROM runs WHERE run=?',(doc['fingerprints']['experiment'],)).fetchone()
 if not row:raise ValueError('registered authority unavailable')
 native,_=decision.build(Path(row[0]),_project=False)
 expected=_public_base(native) if 'publication' in doc else native
 if encoded(doc)!=encoded(expected):raise ValueError('projection differs from registered authority')
 return _seal_authoritative(expected)

def public(document):
 """Public output can only be derived from an exact, independently replayed native export."""
 native=attach(document)
 return _seal_authoritative(_public_base(native))

def address(document,witness=None):
 from urllib.parse import urlencode
 w=witness or document['presentation']['primary']
 if not w:return ''
 return '#'+urlencode(dict(evidence=document['presentation']['binding'],metric=w['metric'],case=w['alias'],round=w['round']))
