from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from pathlib import Path
if __package__:
 from .anmok_pages import PAGES
else:
 from anmok_pages import PAGES
import json,sys,subprocess,uuid,re,hashlib,argparse
S=Path(__file__).resolve().parent
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**k):super().__init__(*a,directory=str(S/'dist'),**k)
 def end_headers(self):
  self.send_header('Cache-Control','no-store');self.send_header('Content-Security-Policy',"default-src 'self'; connect-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'self'");super().end_headers()
 def do_GET(self):
  render=PAGES.get(self.path.split('?', 1)[0].removeprefix('/'))
  if render:
   body=render().encode('utf-8')
   self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
   return
  return super().do_GET()
 def do_POST(self):
  if self.path!='/api/query':self.send_error(404);return
  if self.headers.get('Origin') and self.headers['Origin']!='http://'+self.headers.get('Host',''):self.send_error(403);return
  try:
   size=int(self.headers.get('Content-Length','0'));assert 0<size<2048;req=json.loads(self.rfile.read(size));folder=self.server.log/uuid.uuid4().hex;folder.mkdir();commands=[]
   def call(label,args):
    cmd=[sys.executable,'-B',*map(str,args)];p=subprocess.run(cmd,capture_output=True,timeout=20);(folder/(label+'.stdout')).write_bytes(p.stdout);(folder/(label+'.stderr')).write_bytes(p.stderr);commands.append(dict(command=cmd,exit=p.returncode));return p.returncode,json.loads(p.stdout)
   if req['tool']=='dint':
    exp=req['experience'];question=req['question'];mode=req['mode'];undo=req.get('undo',False);assert exp in ['A','B'] and question in ['choice','coordination'] and mode in ['memo','paragraph'] and type(undo) is bool
    id=exp+'-'+question+'-'+mode;memo=(S/'inputs'/f'{exp}-memo.txt').read_text();body=(S/'outputs'/(id+'.txt')).read_text();draft=(S/'inputs'/f'{exp}-{question}-paragraph.txt').read_text();change=None
    if mode=='paragraph' and draft!=body:
     before=[x+'.' for x in draft.split('.') if x];after=[x+'.' for x in body.split('.') if x];pairs=[(a,b) for a,b in zip(before,after) if a!=b];assert len(pairs)==1 and len(before)==len(after);a,b=pairs[0];pos=body.index(b);change=dict(id='C1',before=a,after=b,position=pos)
     if undo:
      # Display restoration only; this is not a successful preservation-tool revert.
      assert body[pos:pos+len(b)]==b;body=body[:pos]+a+body[pos+len(b):]
    elif undo:raise ValueError('no original sentence change to restore')
    facts='\n'.join(line.split(' ',1)[1] for line in memo.splitlines() if re.match(r'^[AB]\d+ ',line));source=folder/'source.txt';source.write_text(facts);output=folder/'body.json';output.write_text(json.dumps(dict(body=body),ensure_ascii=False));code,result=call('dint-facts',[S.parent/'skills/dint/tests/check.py',source,output])
    value=dict(tool='dint',body=body,memo=memo,draft=draft,change=change,reverted=undo,exit=code,verified=code==0,warning='고정 합성 작성 결과 · 실제 CLI 대조 '+str(code)+' · '+('보존 확인 아님' if code else '제한 문법 범위만 대조'),restore='기록된 원문 문장 표시 복원; CLI 보존 미판정' if undo else '',insufficient=exp=='B' and question=='coordination',model_run=False)
   elif req['tool']=='seme':
    key=req['case'];assert key in ['club','student','tank-S0','tank-S1','tank-S2']
    if key=='club':model=S/'models/club-v2.json';args=['ask','pine','responsible','cleanup_1A'];question='소나무조가 1회차 A실 정리를 맡나요?'
    elif key=='student':model=S.parent/'skills/seme/examples/campus.json';args=['ask','narae','assigned','journal'];question='나래에게 관찰 일지가 배정됐나요?'
    else:model=S.parent/'skills/seme/examples/museum.json';args=['resolve','탱크','--source',key.split('-')[1]];question='이 문맥에서 탱크는 무엇인가요?'
    code,result=call('seme-query',[S.parent/'skills/seme/scripts/model.py',model,*args]);data=json.loads(model.read_text());cites=result.get('evidence',[])+[c for p in result.get('proofs',[]) for c in p['sources']];event=None
    if key in ['tank-S1','tank-S2']:
     entity='vessel' if key=='tank-S1' else 'mini';_,event=call('seme-event',[S.parent/'skills/seme/scripts/model.py',model,'ask',entity,'movedTo','gallery']);cites += [c for p in event['proofs'] for c in p['sources']]
    edges=[]
    for proof in result.get('proofs',[]):
     for fid in proof['facts']:
      f=data['facts'][fid];edges.append(dict(s=f['s'],p=f['p'],o=f['o'],basis=fid))
    if result.get('query'):edges.append(dict(zip(['s','p','o'],result['query']),basis='조회 대상; 결론 상태는 별도 표시'))
    if event:edges.append(dict(zip(['s','p','o'],event['query']),basis='사건 조회; 지시 해소와 별개'))
    value=dict(tool='seme',question=question,exit=code,result=result,event=event,concepts=data['entities'],relations=data['predicates'],edges=edges,citations=cites,simulation=True,real_user_approvals=0)
   elif req['tool']=='submission':
    code,result=call('submission-propose',[S.parent/'skills/parcel/scripts/requirements.py','propose','--input',S.parent/'examples/submission/notice.txt'])
    value=dict(tool='submission',exit=code,requirements=result['requirements'])
   else:raise ValueError('unknown tool')
   (folder/'commands.json').write_text(json.dumps(commands,indent=2));payload=json.dumps(value,ensure_ascii=False).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
  except (AssertionError,KeyError,ValueError,TypeError):self.send_error(400)
class Server(ThreadingHTTPServer):request_queue_size=64
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=0);a=p.parse_args();run=S/'runtime'/uuid.uuid4().hex;run.mkdir(parents=True);server=Server(('127.0.0.1',a.port),Handler);server.log=run;print(f'http://127.0.0.1:{server.server_port}/',flush=True);server.serve_forever()
