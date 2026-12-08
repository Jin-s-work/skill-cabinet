"""Injected pool policy. Tests supply fake catalogs/components, never production items."""
import hashlib,itertools,secrets

def identity(left,right):
 return hashlib.sha256(f'v2:{left}:{right}'.encode()).hexdigest()[:20]

def paired_choices(run_pairs):
 excluded=[]
 for before,after in run_pairs:
  after_rows={(r.case_id,r.round_number):r.selection for r in after.rows}
  excluded.extend((r.selection,after_rows[(r.case_id,r.round_number)]) for r in before.rows)
 return excluded

def descriptors(catalog, excluded_pairs):
 # Exclude reverse orientations too: a seen choice pair must not become another exam.
 excluded={frozenset(p) for p in excluded_pairs}
 pairs=[p for p in itertools.combinations(sorted(set(catalog)-{'NONE'}),2) if frozenset(p) not in excluded]
 if len(pairs)<2: return []
 return [dict(case_id=identity(*pair),pair=list(pair),both_allowed=bool(i%2)) for i,pair in enumerate(pairs)]

def choose(pool, history, chooser=secrets.choice):
 seen=set(history.get('seen',[])); used={frozenset(p) for p in history.get('pairs',[])}
 remaining=[d for d in pool if d['case_id'] not in seen and identity(*reversed(d['pair'])) not in seen and frozenset(d['pair']) not in used]
 return chooser(remaining) if remaining else None

def render(descriptor, components, chooser=secrets.choice):
 left,right=descriptor['pair']
 return dict(case_id=descriptor['case_id'],request=' '.join(chooser(part) for part in components),allowed=[left,right] if descriptor['both_allowed'] else [left],before=left,after=right)
