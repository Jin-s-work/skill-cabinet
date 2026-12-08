"""Deterministically revert one logged sentence, then run preservation again."""
import sys
sys.dont_write_bytecode=True
import argparse
import json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.polish import apply_choices, assess, digest

def revert(packet,result,change_id, *, local=False):
    if result!=packet['body'] or digest(result)!=packet['body_sha256']:raise ValueError('result/log digest mismatch')
    initial=assess(packet,local=local)
    if initial['exit']!=0:raise ValueError('original packet must pass before revert')
    targets=[c for c in packet['changes'] if c['id']==change_id]
    if len(targets)!=1 or targets[0].get('state')=='reverted':raise ValueError('unknown/already reverted change')
    c=targets[0];a,b=c['position']['result_start'],c['position']['result_end']
    if result[a:b]!=c['after']:raise ValueError('result span mismatch')
    selected = {item["id"] for item in packet["changes"]
                if item["id"] != change_id and item.get("state") != "reverted"}
    packet = apply_choices(packet, selected)
    verification=assess(packet,local=local)
    return {'body':packet['body'],'packet':packet,'exit':verification['exit'],'preservation':verification['preservation'],'validation':verification}

def main():
    p=argparse.ArgumentParser();p.add_argument('log');p.add_argument('result');p.add_argument('change_id');p.add_argument('--local',action='store_true',help='keep the private author packet contract');p.add_argument('--output',help='new UTF-8 result path');p.add_argument('--log-output',help='new updated JSON log path');a=p.parse_args()
    try:
        # Never overwrite the supplied draft, result or existing file.
        for value in (a.output,a.log_output):
            if value and Path(value).exists():raise ValueError('output must be a new file')
        if a.output and a.log_output and Path(a.output).resolve()==Path(a.log_output).resolve():raise ValueError('output paths must differ')
        r=revert(json.loads(Path(a.log).read_text()),Path(a.result).read_bytes().decode('utf-8'),a.change_id,local=a.local)
        if r['exit']==0:
            if a.output:
                with Path(a.output).open('x',encoding='utf-8') as f:f.write(r['body'])
            if a.log_output:
                with Path(a.log_output).open('x',encoding='utf-8') as f:f.write(json.dumps(r['packet'],ensure_ascii=False,indent=2)+'\n')
        print(json.dumps(r,ensure_ascii=False,indent=2));return r['exit']
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(json.dumps({'exit':2,'unknown':[str(e)]},ensure_ascii=False));return 2
if __name__=='__main__':raise SystemExit(main())
