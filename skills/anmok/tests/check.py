"""Offline DOM contract checks. No rendering or keyboard execution claims."""
import json,re,sys
from pathlib import Path
from html.parser import HTMLParser
P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/'tests'))
from safety import UnsafeCSS,css_safety,clean_css,without_js_comments,resource_safety,disabled_paint_contract
fixtures=json.loads((P/'tests/fixtures/structures.json').read_text())
events=json.loads((P/'tests/fixtures/events.json').read_text())
class Node:
 def __init__(self,tag='',attrs=(),parent=None):self.tag=tag;self.a=dict(attrs);self.a.update({'style':clean_css(self.a['style'])} if 'style' in self.a else {});self.parent=parent;self.children=[]
 def hidden(self):return 'hidden' in self.a or bool(re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',self.a.get('style',''))) or bool(self.parent and self.parent.hidden())
 def walk(self):
  yield self
  for c in self.children:
   if isinstance(c,Node):yield from c.walk()
 def text(self):return ''.join(c.text() if isinstance(c,Node) else c for c in self.children if not isinstance(c,Node) or not c.hidden())
class Page(HTMLParser):
 def __init__(self,s):
  super().__init__(convert_charrefs=True);self.root=Node();self.cur=self.root;self.feed(s);self.apply_css()
 def apply_css(self):
  # Static subset: tag/class/id/attribute/descendant selectors, display/visibility.
  nodes=list(self.root.walk())
  css=css_safety(nodes)
  def matches(n,selector):
   parts=selector.strip().split()
   if not parts:return False
   def simple(node,part):
    if ':' in part:return False
    attrs=re.findall(r'\[([\w-]+)(?:=["\']?([^"\']*?)["\']?)?\]',part)
    for key,value in attrs:
     if key not in node.a or (value and node.a[key]!=value):return False
    part=re.sub(r'\[[^]]*\]','',part)
    tag=re.match(r'^[\w-]+',part)
    if tag and node.tag!=tag[0]:return False
    for kind,value in re.findall(r'([.#])([\w-]+)',part):
     if kind=='#' and node.a.get('id')!=value:return False
     if kind=='.' and value not in node.a.get('class','').split():return False
    return True
   if not simple(n,parts[-1]):return False
   parent=n.parent
   for part in reversed(parts[:-1]):
    while parent and not simple(parent,part):parent=parent.parent
    if not parent:return False
    parent=parent.parent
   return True
  for selectors,body in re.findall(r'([^{}]+)\{([^{}]*)\}',css):
   if re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',body):
    for n in nodes:
     if any(matches(n,sel) for sel in selectors.split(',')):n.a['hidden']=''
 def handle_starttag(self,t,a):
  n=Node(t,a,self.cur);self.cur.children.append(n)
  if t not in ['meta','br','hr','input','img','link']:self.cur=n
 def handle_endtag(self,t):
  n=self.cur
  while n.parent:
   if n.tag==t:self.cur=n.parent;return
   n=n.parent
 def handle_data(self,d):self.cur.children.append(d)
def signature(s):
 try:page=Page(s)
 except UnsafeCSS:return None
 nodes=list(page.root.walk());visible=[n for n in nodes if not n.hidden()]
 order=[n.a['data-field'] for n in visible if n.a.get('data-field') in VISIBLE and n.text().strip()]
 targets={n.a['id']:n for n in visible if 'id' in n.a}
 nav=[]
 for n in visible:
  if n.tag=='a' and n.a.get('href','').startswith('#'):
   # Only navigation explicitly in nav; skip links aren't task navigation.
   parent=n.parent
   while parent and parent.tag!='nav' and parent.a.get('role')!='navigation':parent=parent.parent
   if parent is None:continue
   target=targets.get(n.a['href'][1:])
   if target:
    group=tuple(x.a['data-event'] for x in target.walk() if 'data-event' in x.a and not x.hidden())
    if group:nav.append(group)
 # Whole partition is meaningful: first date alone may happen to contain one event.
 unit=tuple(len(group) for group in nav)
 return {'order':order,'navigation':nav,'first':unit}
def compare(a,b):
 if a is None or b is None:return None
 if isinstance(a,str):
  def parse(s):
   out=[]
   vocabulary=[['날짜','구절','명단','기존 예약'],['날짜 훑기','주 이동','주 이동·날짜 훑기','구절·책별 읽기','회차 비교'],['날짜 선택','구절에 연결된 행사 보기','회차 선택']]
   for key,terms in zip(['첫 시선','탐색','첫 행동'],vocabulary):
    m=re.search(key+r'\s*([^,.。]+)',s)
    if not m:return None
    # Classify semantic phrases, ignoring unrecognised decoration qualifiers.
    matches=tuple(t for t in terms if t==m[1].strip())
    if not matches:return None
    out.append(matches)
   return out
  x,y=parse(a),parse(b)
  if x is None or y is None:return None
  return 2 if all(u!=v for u,v in zip(x,y)) else 1
 return 2 if all(a[k]!=b[k] for k in ['order','navigation','first']) else 1
def expected(e,k):
 if k=='price_note' and e[k].startswith('무료'):return e[k][2:].removeprefix(' · ')
 if k=='price_krw':return '무료' if e[k]==0 else format(e[k],',')
 if k=='status':return '신청 가능' if e[k]=='open' else '매진'
 if k=='waitlist':
  w=e[k];return ('대기 접수 중' if w['open'] else '대기 마감')+f' (대기 {w["count"]}명)' if w else '대기 접수 없음'
 return str(e[k])
VISIBLE=[k for k in events[0] if k!='id']
def text_stream(s):
 root=Page(s).root;main=next(n for n in root.walk() if n.tag=='body')
 def tokens(n):
  if n.hidden() or n.tag in ('script','style'):return []
  out=[]
  for c in n.children:
   if isinstance(c,Node):out.extend(tokens(c))
   elif c.strip():out.append(c.strip())
  return out
 return tokens(main)
def attribute_contract(nodes):
 result=[]
 for n in nodes:
  if n.tag=='title':result.append(['title',n.text()])
  for key in ('alt','title','aria-label'):
   if key in n.a:result.append([n.tag if n.tag!='nav' and n.a.get('role')!='navigation' else 'navigation',key,n.a[key]])
  if n.tag=='meta':result.append(['meta',sorted([list(x) for x in n.a.items()])])
 return result
def validate_content(s,variant=None):
 root=Page(s).root;nodes=list(root.walk());articles=[n for n in nodes if n.tag=='article'];assert len(articles)==6,'article count'
 assert [n.a.get('data-event') for n in articles]==[e['id'] for e in events],'event identity'
 source=[n for n in nodes if n.a.get('id')=='source'];assert len(source)==1 and json.loads(source[0].text())==events,'source'
 for article,e in zip(articles,events):
  for k in VISIBLE:
   if k=='waitlist' and e[k] is None:continue
   fields=[n for n in article.walk() if n.a.get('data-field')==k and not n.hidden()]
   assert len(fields)==1,(e['id'],k,'field multiplicity')
   assert fields[0].text()==expected(e,k),(e['id'],k,'visible value')
 contracts=json.loads((P/'tests/fixtures/page-text.json').read_text())
 attrs=json.loads((P/'tests/fixtures/page-attributes.json').read_text())
 actual=attribute_contract(nodes)
 if variant is None:
  variants=[v for v,expected_attrs in attrs.items() if actual==expected_attrs]
  assert len(variants)==1,'head/attribute contract'
  variant=variants[0]
 assert actual==attrs[variant],'candidate head/attribute mismatch'
 assert text_stream(s)==contracts[variant],'candidate-specific visible text contract'
 for article,e in zip(articles,events):
  for n in article.walk():
   key=n.a.get('data-field')
   if key in e and key not in ('status','waitlist'):assert 'data-value' in n.a and json.loads(n.a['data-value'])==e[key],'raw field value'
def static_controls(s):
 validate_content(s)
 nodes=list(Page(s).root.walk());ids={n.a['id']:n for n in nodes if 'id' in n.a}
 for e in events:
  buttons=[n for n in nodes if n.tag=='button' and n.a.get('data-apply')==e['id']];assert len(buttons)==1
  b=buttons[0];label='신청' if e['remaining']>0 else '대기 신청' if e['waitlist'] and e['waitlist']['open'] else '대기 마감'
  assert b.text()==label and b.a.get('aria-label')==e['title']+' '+label,'state/action mismatch'
  for ref in b.a.get('aria-describedby','').split():assert ref in ids and ids[ref].text().strip()
  article=next(n for n in nodes if n.a.get('data-event')==e['id']);assert article.a.get('aria-labelledby') in ids
  if 'reading' in s and 'class="reading"' in s:assert any(n.tag=='h2' for n in article.walk())
  if e['id']=='R6':assert b.a.get('aria-disabled')=='true' and b.a.get('aria-describedby')
 assert 'aria-pressed' not in s
 css=' '.join(n.text() for n in nodes if n.tag=='style')
 declarations=';'.join(re.findall(r'\{([^{}]*)\}',css))
 assert not re.search(r'outline(?:-style)?\s*:\s*(?:none|0(?:px|rem|em)?)(?:\s*[;}!]|$)',declarations)
 assert not re.search(r'min-width\s*:\s*(?:[4-9]\d\d|\d{4,})px|min-width\s*:\s*(?:[3-9]\d|\d{3,})(?:rem|em|vw)',declarations)
 disabled_paint_contract(nodes,css)
 scripts=' '.join(n.text() for n in nodes if n.tag=='script' and n.a.get('type')!='application/json')
 executable=without_js_comments(scripts)
 assert "if(!b||b.getAttribute('aria-disabled')==='true')return;" in executable,'executable guard absent'
 resource_safety(nodes,css)
 assert not re.search(r'(?:src|href)=["\'](?:https?:|//)|@import|url\(|fetch\(',s)
def fixture_result(f):
 n=compare(f['A'],f['B'])
 return n,2 if n is None else 0 if n==f['expected_structure_count'] else 1
def fixture(name):
 n,code=fixture_result(fixtures[name])
 print(name+': '+('미판정 (PASS 집계 제외)' if n is None else str(n)+'구조; expected='+str(fixtures[name]['expected_structure_count'])+'; '+('PASS' if code==0 else 'FAIL')))
 return code
def main():
 if len(sys.argv)>1:return fixture(sys.argv[1])
 fails=0
 def check(label,f):
  nonlocal fails
  try:f();print('PASS '+label)
  except Exception as e:fails+=1;print('FAIL '+label+': '+str(e))
 def need(v):assert v
 unassessed=0
 for name in fixtures:
  code=fixture(name)
  if code==2:unassessed+=1
  elif code: fails+=1
 for v in ['a-schedule','b-reading']:
  s=(P/f'examples/d-event/{v}/index.html').read_text()
  check(v+' visible content contract [SF-07 정적]',lambda s=s,v=v:validate_content(s,v))
  check(v+' button/name/ID/CSS static contract [SF-13/14 부분]',lambda s=s:static_controls(s))
 a,b=[(P/f'examples/d-event/{v}/index.html').read_text() for v in ['a-schedule','b-reading']]
 check('visible DOM field order + task anchor event partition (local structural check only)',lambda:need(compare(signature(a),signature(b))==2))
 print('not_run: TC-SF-006/009/010/018/023 조작; 초점·폭·동작·무채색 렌더링은 브라우저 영역')
 print('실패',fails,'미판정',unassessed,'(PASS 집계 제외)');return bool(fails)

if __name__=="__main__":sys.exit(main())
