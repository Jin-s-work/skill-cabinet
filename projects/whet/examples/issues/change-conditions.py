"""Fresh synthetic example: independent valid changes vs internal mismatch."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser();p.add_argument('--lab',type=Path,required=True);args=p.parse_args()
lab=args.lab.resolve()
if not lab.is_relative_to(ROOT/'.tmp') or lab.is_symlink():raise SystemExit('fresh project-local .tmp lab required')
lab.mkdir(parents=True,exist_ok=True)
if any(lab.iterdir()):raise SystemExit('fresh empty lab required; existing records preserved')
team=lab/'team';history=[]
env={'PATH':os.environ['PATH'],'TMPDIR':str(ROOT/'.tmp'),'LANG':'en_US.UTF-8'}
def call(*argv,expected=0):
 argv=['python3','-B',str(ROOT/'whet-skills'),'project',*map(str,argv)]
 result=subprocess.run(argv,cwd=lab,env=env,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=15)
 history.append(dict(argv=argv,exit=result.returncode,stdout=result.stdout,stderr=result.stderr))
 print(result.stdout,end='');print(result.stderr,end='');print('OS exit:',result.returncode)
 assert result.returncode==expected,history[-1]
 return result

def fill(name,model,version,temperature,after_temperature=None):
 d=team/'changes'/name
 (d/'cases.csv').write_bytes((ROOT/'examples/issues/csv/after-improved.csv').read_bytes())
 for side,temp in [('before',temperature),('after',temperature if after_temperature is None else after_temperature)]:
  (d/(side+'-meta.json')).write_text(json.dumps(dict(schema_version=1,config=dict(model=model,version=version,settings=dict(temperature=temp)),state='complete')))

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
call('init','--dir',team,'--skills',ROOT/'examples/issues/skills')
fill('first','A','v1',0);call('compare','--dir',team,'--change','first')
parent=team/'changes/first/card.json';first_sha=sha(parent)
call('next','--dir',team,'--from','first','--change','second')
fill('second','B','v2',.7);changed=call('compare','--dir',team,'--change','second')
child=team/'changes/second/card.json';child_sha=sha(child);export=lab/'review.md'
call('export','--dir',team,'--change','second','--out',export);export_sha=sha(export)
call('export','--dir',team,'--change','second','--out',export,expected=2)
call('next','--dir',team,'--from','second','--change','mismatch')
fill('mismatch','B','v2',.7,after_temperature=0)
call('compare','--dir',team,'--change','mismatch',expected=2)
assert not (team/'changes/mismatch/card.json').exists()
assert sha(parent)==first_sha and sha(child)==child_sha and sha(export)==export_sha
assert '모델·버전·설정 변경' in changed.stdout and '스킬 설명 변경의 효과로 해석할 수 없음' in export.read_text()
(lab/'evidence.json').write_text(json.dumps(dict(history=history,first_card_sha256=first_sha,second_card_sha256=child_sha,export_sha256=export_sha,conditions=json.loads(child.read_text())['conditions'],mismatch_card_absent=True,old_cards_and_export_unchanged=True),ensure_ascii=False,indent=2)+'\n')
