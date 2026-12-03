"""Conservative static subset. Unsupported visual ordering/hiding => unassessed."""
import re
class UnsafeCSS(AssertionError):pass
def clean_css(css):
 css=re.sub(r'/\*.*?\*/','',css,flags=re.S)
 if '\\' in css:raise UnsafeCSS('CSS escape unsupported')
 return css.lower()
def supported_selector(selector):
 atom=r'(?:[a-z][\w-]*|\*)?(?:[.#][\w-]+|\[[\w-]+(?:=["\']?[\w-]+["\']?)?\])*'
 return all(re.fullmatch(atom,x) and x for x in selector.strip().split())
def css_safety(nodes):
 for n in nodes:
  if n.tag!='style':continue
  if 'disabled' in n.a or n.a.get('media','').strip().lower() not in ('','all') or n.a.get('type','').strip().lower() not in ('','text/css'):raise UnsafeCSS('style activation attributes unsupported')
  ancestor=n.parent
  while ancestor:
   if ancestor.tag in ('template','noscript'):raise UnsafeCSS('inert/conditional style ancestor unsupported')
   ancestor=ancestor.parent
 css=clean_css(' '.join(n.text() for n in nodes if n.tag=='style'))
 rules=[]
 for selectors,body,context in rules_with_context(css):
  if context and re.search(r'(?:display|visibility)\s*:\s*(?:none|hidden|collapse)',body):raise UnsafeCSS('conditional hiding requires computed style')
  rules.append((selectors,body))
 rules += [('*',n.a['style']) for n in nodes if 'style' in n.a]
 for selectors,body in rules:
  body=clean_css(body)
  for declaration in body.split(';'):
   if not declaration.strip():continue
   if ':' not in declaration:raise UnsafeCSS('unparsed declaration')
   key,val=declaration.split(':',1);key=key.strip();val=val.strip().replace('!important','').strip()
   if key in ('grid-row','grid-row-start','grid-row-end','grid-area','grid-template-areas','order','transform','translate','clip','clip-path','filter','content','animation','animation-name') or key.startswith('--'):
    raise UnsafeCSS('visual ordering/visibility unsupported: '+key)
   if key=='opacity' and val not in ('1','1.0','100%'):raise UnsafeCSS('opacity unsupported')
   if key=='font-size' and any(x in val for x in ('calc(','var(','min(','max(','clamp(')):raise UnsafeCSS('computed font size unsupported')
   if key in ('opacity','font-size') and (re.match(r'^[+-]?(?:0+(?:\.0*)?|\.0+)(?:px|em|rem|%)?$',val) or 'var(' in val):raise UnsafeCSS('invisible content')
   if key in ('left','right','top','bottom','inset','text-indent','margin-left','margin-top','margin','inset-inline','inset-block') and ('-' in val or 'var(' in val):raise UnsafeCSS('offscreen placement')
   if key=='position' and val in ('absolute','fixed'):raise UnsafeCSS('positioned content unsupported')
   if key in ('width','height','font-size') and re.fullmatch(r'[+]?(?:\d+(?:\.\d+)?|\.\d+)px',val) and float(val[:-2])<4:raise UnsafeCSS('tiny clipped content unsupported')
   if key=='display' and val not in ('none',):
    for selector in selectors.split(','):
     if not supported_selector(selector):raise UnsafeCSS('unsupported display selector')
     if any('hidden' in n.a and matches_selector(n,selector.strip()) for n in nodes):raise UnsafeCSS('hidden re-exposure requires computed style')
   if key in ('display','visibility'):
    if 'var(' in val:raise UnsafeCSS('dynamic visibility')
    if val in ('none','hidden','collapse') and not all(supported_selector(x) for x in selectors.split(',')):raise UnsafeCSS('unsupported hiding selector')
 # Conflicting hide/show rules need real cascade computation, including inline.
 visibility_rules=[(selectors,body) for selectors,body,context in rules_with_context(css) if re.search(r'(?:display|visibility)\s*:',body)]
 hidden_visibility=set()
 revealed_visibility=set()
 for n in nodes:
  states=set()
  inline=clean_css(n.a.get('style',''))
  declarations=[inline]
  if re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',inline):states.add('hide')
  for declaration in inline.split(';'):
   if ':' not in declaration:continue
   key,val=declaration.split(':',1);key=key.strip();val=re.sub(r'!\s*important\b','',val).strip()
   if (key=='display' and val!='none') or (key=='visibility' and val=='visible'):states.add('show')
  for selectors,body in visibility_rules:
   if not all(supported_selector(x) for x in selectors.split(',')):raise UnsafeCSS('visibility cascade selector unsupported')
   if any(matches_selector(n,x.strip()) for x in selectors.split(',')):
    declarations.append(body)
    if re.search(r'display\s*:\s*none|visibility\s*:\s*hidden',body):states.add('hide')
    else:states.add('show')
  if states=={'hide','show'}:raise UnsafeCSS('conflicting visibility rules need computed style')
  for body in declarations:
   for value in re.findall(r'(?:^|;)\s*visibility\s*:\s*([\w-]+)',body):
    if value=='hidden':hidden_visibility.add(n)
    elif value=='visible':revealed_visibility.add(n)
    else:raise UnsafeCSS('unresolved visibility value requires browser')
 # A visible child can override inherited visibility, unlike display:none.
 for n in revealed_visibility:
  parent=n.parent
  while parent:
   if parent in hidden_visibility:raise UnsafeCSS('inherited visibility override requires browser')
   parent=parent.parent
 navigation_geometry(nodes,css)
 return css

def without_js_comments(text):
 # Preserve quoted strings; only remove comments outside them.
 pattern=r'''("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(/\*[\s\S]*?\*/|//[^\n]*)'''
 return re.sub(pattern,lambda m:m[1] or '',text)
def resource_safety(nodes,css):
 assert not re.search(r'@\s*import\b|url\s*\(',clean_css(css)),'CSS resource'
 for n in nodes:
  for key in ('src','srcset','action','formaction','poster','data'):
   assert key not in n.a,'resource/action attribute: '+key
  if 'href' in n.a:assert n.tag=='a' and n.a['href'].startswith('#'),'non-fragment resource/link'
  assert n.tag not in ('iframe','object','embed','base'),'embedded resource'

def rules_with_context(css,context=()):
 """Small balanced-brace parser, retaining conditional context; not a renderer."""
 result=[];start=0;i=0;quote=None
 while i<len(css):
  ch=css[i]
  if quote:
   if ch==quote:quote=None
  elif ch in ('"',"'"):quote=ch
  elif ch=='{':
   header=css[start:i].strip();depth=1;j=i+1;inner_quote=None
   while j<len(css) and depth:
    c=css[j]
    if inner_quote:
     if c==inner_quote:inner_quote=None
    elif c in ('"',"'"):inner_quote=c
    elif c=='{':depth+=1
    elif c=='}':depth-=1
    j+=1
   if depth:raise UnsafeCSS('unbalanced CSS')
   body=css[i+1:j-1]
   if header.startswith('@'):result.extend(rules_with_context(body,context+(header,)))
   else:result.append((header,body,context))
   i=j;start=j;continue
  i+=1
 return result

def matches_selector(n,selector):
 if not supported_selector(selector):raise UnsafeCSS('unsupported selector semantics')
 def simple(node,part):
  for key,value in re.findall(r'\[([\w-]+)(?:=["\']?([^"\']*?)["\']?)?\]',part):
   if key not in node.a or (value and node.a[key].casefold()!=value.casefold()):return False
  part=re.sub(r'\[[^]]*\]','',part)
  tag=re.match(r'^[\w-]+',part)
  if tag and node.tag!=tag[0]:return False
  for kind,value in re.findall(r'([.#])([\w-]+)',part):
   if kind=='#' and node.a.get('id','').casefold()!=value.casefold():return False
   if kind=='.' and value.casefold() not in node.a.get('class','').casefold().split():return False
  return True
 parts=selector.split()
 if not simple(n,parts[-1]):return False
 parent=n.parent
 for part in reversed(parts[:-1]):
  while parent and not simple(parent,part):parent=parent.parent
  if parent is None:return False
  parent=parent.parent
 return True

def disabled_paint_contract(nodes,css):
 """Only simple unconditional base/disabled button paint is supported."""
 closed=[n for n in nodes if n.tag=='button' and n.a.get('aria-disabled')=='true']
 assert closed,'closed control missing'
 for node in closed:
  found=False
  for selectors,body,context in rules_with_context(clean_css(css)):
   declarations=dict((k.strip(),v.strip()) for k,v in (d.split(':',1) for d in body.split(';') if ':' in d))
   paint={k:v for k,v in declarations.items() if k in ('background','background-color','color','cursor')}
   if not paint:continue
   for selector in selectors.split(','):
    selector=selector.strip()
    if not supported_selector(selector):raise UnsafeCSS('unsupported paint selector')
    if not matches_selector(node,selector):continue
    canonical=re.sub(r'[\s"\']','',selector)
    if context:raise UnsafeCSS('conditional disabled paint needs browser')
    if canonical=='button':
     if any(re.search(r'!\s*important\b',v) for v in paint.values()):raise UnsafeCSS('important base-button paint cascade unsupported')
     continue
    if canonical!='button[aria-disabled=true]':raise UnsafeCSS('disabled paint cascade requires computed style')
    assert paint=={'background':'#deded5','color':'#555','cursor':'default'},'disabled paint changed'
    assert not found,'ambiguous disabled rules'
    found=True
  assert found,'unconditional disabled paint missing (comments do not count)'
  assert not re.search(r'background|color|cursor',node.a.get('style','')),'inline disabled paint unsupported'


def navigation_geometry(nodes,css):
 """Do not infer effective navigation size from relative units or layout tricks.

 A normal wrapping nav with intrinsic size is supported. Explicit navigation
 sizing/clipping is a separate browser decision, independent of numeric cutoff.
 """
 keys={'width','height','min-width','min-height','max-width','max-height','inline-size','block-size','min-inline-size','max-inline-size','min-block-size','max-block-size','font-size','font','line-height','overflow','overflow-x','overflow-y','contain','content-visibility','scale','zoom'}
 navs=[n for n in nodes if n.tag=='nav' or n.a.get('role')=='navigation']
 if not navs:return
 def unsafe(body):
  for declaration in body.split(';'):
   if ':' not in declaration:continue
   key,val=declaration.split(':',1);key=key.strip();val=re.sub(r'!\s*important\b','',val).strip()
   # Explicit intrinsic resets are harmless; concrete dimensions need layout.
   if key in keys and val not in ('auto','normal','inherit','unset','initial','revert','revert-layer','visible'):return True
  return False
 for n in navs:
  if unsafe(n.a.get('style','')):raise UnsafeCSS('inline navigation geometry requires browser')
 for selectors,body,context in rules_with_context(css):
  if not unsafe(body):continue
  for selector in selectors.split(','):
   if not supported_selector(selector):
    target=re.split(r'[\s>+~]+',selector.strip())[-1]
    tag=re.match(r'^[a-z][\w-]*',target)
    if tag and all(n.tag!=tag[0] for n in navs):continue
    raise UnsafeCSS('size/clip selector unsupported: '+selector)
   if any(matches_selector(n,selector.strip()) for n in navs):raise UnsafeCSS('explicit navigation size/clip requires browser')
