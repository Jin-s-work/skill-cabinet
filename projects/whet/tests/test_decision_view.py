import copy,json,unittest
from whet import decision as d
from whet.decision_view import attach,public,address,_seal_authoritative
import test_decision as helpers
class DecisionView(unittest.TestCase):
 setUp=helpers.Decision.setUp
 fixture=helpers.Decision.fixture
 def test_authority_selects_hit_not_position(self):
  self.fixture('harm');doc,_=d.build(self.out);w=doc['presentation']['primary'];hit=doc['metrics'][w['metric']]['cases'][0];self.assertEqual((w['alias'],w['round']),(hit['alias'],hit['round']));self.assertIn('round=1',address(doc));self.assertEqual(doc['presentation']['verdict'],'변경 보류')
 def test_projection_removes_local_authority_and_rebinds_exact_export(self):
  self.fixture('harm');doc,_=d.build(self.out);p=public(doc);self.assertNotIn('replay',p);self.assertNotIn('groups',p);self.assertNotEqual(p['presentation']['binding'],doc['presentation']['binding']);self.assertEqual(p['cases'],doc['cases']);self.assertEqual(p['presentation']['primary'],doc['presentation']['primary'])
 def test_count_or_reference_mismatch_rejected_in_backend(self):
  self.fixture('harm');doc,_=d.build(self.out)
  for mode in ('denominator','numerator','outside','duplicate'):
   value=json.loads(json.dumps(doc))
   if mode=='denominator':value['metrics']['neighbor_new_wrong']['denominator']+=1
   elif mode=='numerator':value['metrics']['neighbor_new_wrong']['numerator']+=1
   elif mode=='outside':value['metrics']['neighbor_new_wrong']['cases'][0]['alias']='not-in-export'
   else:value['cases'].append(value['cases'][0])
   with self.subTest(mode=mode),self.assertRaises(ValueError):attach(value)
 def test_same_alias_multiple_rounds_and_multiple_hits(self):
  from whet.evaluation import Config,Run,Row,parse_label,compare,gate_reasons
  from whet import behavior
  from whet.improve import digest
  cat={'read':'조회','change':'변경'};raw=[dict(case_id=k,family=k,request='synthetic '+k,split='validation',allowed=['change' if k=='C' else 'read'],forbidden=['read' if k=='C' else 'change'],none_reason=None) for k in ('A','B','C')]
  labels=dict(parse_label(r,set(cat)|{'NONE'}) for r in raw);config=Config('unit','v1',{})
  before=Run(config,tuple(Row(r['case_id'],n,'read') for n in (1,2) for r in raw));after=Run(config,tuple(Row(r['case_id'],n,'change') for n in (1,2) for r in raw));pairs=compare(labels,(1,2),before,after,set(cat)|{'NONE'})
  rows=[dict(alias=q.case_id,family=q.case_id,round=q.round_number,allowed=sorted(labels[q.case_id].allowed),forbidden=sorted(labels[q.case_id].forbidden),before=q.before,after=q.after,category=q.category,none_reason=labels[q.case_id].none_reason) for q in pairs]
  b=behavior.report(labels,pairs,raw,dict(schema_version=1,relations=[]),'change',cat,allow_unrelated=True);aliases={r['case']:q.case_id for r,q in zip(b['observations'],pairs)};index={(r['alias'],r['round']):r for r in rows}
  def metric(x):return dict(numerator=x['numerator'],denominator=x['denominator'],cases=[index[(aliases[r['case']],r['round'])] for r in x['cases']],population=[index[(aliases[r['case']],r['round'])] for r in x['population']])
  metrics={}
  for side in ('before','after'):
   metrics['target_missing_'+side]=metric(b['metrics'][side]['required_missing']);metrics['target_overselection_'+side]=metric(b['metrics'][side]['disallowed_selection']);metrics['total_'+side]=dict(numerator=sum(r[side] in r['allowed'] for r in rows),denominator=len(rows),cases=[r for r in rows if r[side] in r['allowed']],population=list(rows))
  metrics['neighbor_new_wrong']=metric(b['metrics']['neighbor_damage']);neighbors=[r for r in rows if 'change' not in r['allowed']];hits=[r for r in neighbors if r['after'] in r['forbidden']];metrics['neighbor_forbidden']=dict(numerator=len(hits),denominator=len(neighbors),cases=hits,population=neighbors)
  for name,field in [('cases','alias'),('families','family'),('rounds','round'),('pairs',None)]:
   n=len({r[field] for r in rows}) if field else len(rows);metrics[name]=dict(numerator=n,denominator=n,cases=list(rows),population=list(rows),display='count')
  sides={side:dict(model='unit',version='v1',settings_sha256=digest({})) for side in ('before','after')};reasons=gate_reasons(pairs)
  doc=dict(schema='whet.dashboard.v3',input_contract='whet.decision.v1',source='synthetic evaluator round protocol only; not a registered experiment',target='change',catalog=cat,cases=rows,metrics=metrics,candidate=None,decision=dict(verdict='HOLD',exit=1,reasons=reasons,next_action='원행을 확인하세요.'),configuration=dict(sides=sides),fingerprints=dict(test=digest(rows)),waiting=['not a CLI experiment; no local replay'])
  v=_seal_authoritative(doc);same=[r for r in v['metrics']['neighbor_new_wrong']['cases'] if r['alias']=='A'];self.assertEqual([r['round'] for r in same],[1,2]);self.assertEqual([v['metrics'][k]['numerator'] for k in ('cases','families','rounds','pairs')],[3,3,2,6]);self.assertNotEqual(address(v,dict(metric='neighbor_new_wrong',alias='A',round=1)),address(v,dict(metric='neighbor_new_wrong',alias='A',round=2)))
  self.multi_round_document=v
