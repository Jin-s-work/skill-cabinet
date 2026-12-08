/* Shared import contract. Structure/integrity only: never scores or authorizes a decision. */
'use strict';
globalThis.WhetImport=(()=>{
 const limit=20*1024*1024,limits={absolute:20*1024*1024,decision:20*1024*1024,workshop:256*1024,excerpt:256*1024},fail=()=>{throw Error('지원하지 않거나 서로 맞지 않는 결과 구조입니다. 새 로컬 export를 확인하세요.');};
 const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x),text=x=>typeof x==='string',word=x=>typeof x==='string'&&x.trim().length>0,count=x=>Number.isSafeInteger(x)&&x>=0;
 const canonical=x=>JSON.stringify(x&&typeof x==='object'?Array.isArray(x)?x.map(v=>JSON.parse(canonical(v))):Object.fromEntries(Object.keys(x).sort().map(k=>[k,JSON.parse(canonical(x[k]))])):x);
 function parse(s,maximum=limit){
  if(!text(s)||!s.trim()||new TextEncoder().encode(s).length>maximum)throw Error('비어 있거나 절대 상한 20 MiB를 넘는 JSON입니다.');
  let i=0,n=0;const ws=()=>{while(/[\x20\t\n\r]/.test(s[i]||'!'))i++;};
  function str(){const start=i++;while(i<s.length){if(s[i]==='\\'){i+=2;continue;}if(s[i++]==='"')return JSON.parse(s.slice(start,i));}fail();}
  function value(depth){if(depth>40)fail();ws();let c=s[i];if(c==='"')return str();
   if(c==='{'||c==='['){const arr=c==='[',out=arr?[]:{},seen=new Set();i++;ws();if(s[i]===(arr?']':'}')){i++;return out;}
    while(true){ws();if(arr)out.push(value(depth+1));else{if(s[i]!=='"')fail();const key=str();if(seen.has(key))throw Error('중복 JSON 항목은 읽지 않습니다.');seen.add(key);ws();if(s[i++]!==':')fail();Object.defineProperty(out,key,{value:value(depth+1),enumerable:true,configurable:true,writable:true});}ws();c=s[i++];if(c===(arr?']':'}'))return out;if(c!==',')fail();}
   }
   for(const [token,v]of [['true',true],['false',false],['null',null]])if(s.startsWith(token,i)){i+=token.length;return v;}
   const match=s.slice(i).match(/^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/);if(!match)fail();i+=match[0].length;const v=Number(match[0]);if(!Number.isFinite(v))fail();return v;
  }const out=value(0);ws();if(i!==s.length)fail();return out;
 }
 const fields=(x,required,optional=[])=>{if(!object(x)||required.some(k=>!Object.hasOwn(x,k))||Object.keys(x).some(k=>![...required,...optional].includes(k)))fail();};
 const base=['schema','source','target','decision','metrics','cases','candidate','configuration','fingerprints'];
 const full=['input_contract','replay','waiting','groups','views','catalog','description_notes','presentation'];
 function envelope(d){
  if(d?.schema!=='whet.dashboard.v3')fail();fields(d,base,full.concat('publication','development'));
  if((d.candidate!==null&&(!object(d.candidate)||!text(d.candidate.diff)))||!['product','experiment','authority'].every(k=>typeof d.fingerprints?.[k]==='string'&&/^[a-f0-9]{64}$/.test(d.fingerprints[k]))||!word(d.source)||!word(d.target)||!object(d.decision)||!object(d.metrics)||!Array.isArray(d.cases)||!object(d.configuration)||!object(d.fingerprints))fail();
  if(!['HOLD','PROPOSAL','WAITING','INVALID'].includes(d.decision.verdict)||!Array.isArray(d.decision.reasons)||!d.decision.reasons.every(text)||!text(d.decision.next_action)||d.decision.publication_authorized!==false||d.decision.exit!==({HOLD:1,PROPOSAL:0,WAITING:1,INVALID:2}[d.decision.verdict]))fail();
  const rows=new Map();for(const r of d.cases){fields(r,['alias','family','round','allowed','forbidden','before','after','category','phase'],['none_reason']);if(!object(r)||!word(r.alias)||!word(r.family)||!count(r.round)||r.round<1||!Array.isArray(r.allowed)||!Array.isArray(r.forbidden)||!r.allowed.length||!r.allowed.every(text)||!r.forbidden.every(text)||!word(r.before)||!word(r.after)||!word(r.category))fail();const k=r.alias+'/'+r.round;if(rows.has(k))fail();rows.set(k,canonical(r));}
  for(const key of ['cases','families','rounds','pairs','target_missing_before','target_missing_after','target_overselection_before','target_overselection_after','neighbor_new_wrong','neighbor_forbidden','total_before','total_after','aa','cost']){
   const m=d.metrics[key];if(!object(m)||!count(m.denominator)||(m.numerator!==null&&!count(m.numerator))||!Array.isArray(m.cases)||!Array.isArray(m.population))fail();
   const sets={};for(const f of ['cases','population']){const seen=sets[f]=new Set();for(const r of m[f]){const k=r.alias+'/'+r.round;if(seen.has(k)||rows.get(k)!==canonical(r))fail();seen.add(k);}}
   if([...sets.cases].some(k=>!sets.population.has(k)))fail();
   // Cardinality and reference-list consistency are wire-format checks, not scoring.
   if(['cases','families','rounds','pairs'].includes(key)){const f={cases:'alias',families:'family',rounds:'round'}[key],n=f?new Set(d.cases.map(r=>r[f])).size:d.cases.length;if(m.numerator!==n||m.denominator!==n||canonical(m.cases)!==canonical(d.cases)||canonical(m.population)!==canonical(d.cases))fail();}
   else if(m.denominator!==m.population.length||(m.numerator===null?m.cases.length!==0:m.numerator!==m.cases.length))fail();
  }
  if(d.development!==undefined){const v=d.development;if(v?.contract!=='whet.development-evidence.v1'||!word(v.source)||!Array.isArray(v.rows)||!/^[a-f0-9]{64}$/.test(v.fingerprint))fail();const seen=new Set();for(const r of v.rows){if(!word(r.alias)||seen.has(r.alias)||!Array.isArray(r.allowed)||!r.allowed.length||!r.allowed.every(word)||!Array.isArray(r.forbidden)||!r.forbidden.every(word)||!word(r.selection)||r.status!=='ok')fail();seen.add(r.alias);}}
  return d;
 }
 function decision(d){envelope(d);fields(d,base.concat(full),['development']);if(d.input_contract!=='whet.decision.v1'||!object(d.catalog)||!Object.hasOwn(d.catalog,d.target)||!Object.values(d.catalog).every(word)||!object(d.replay)||!word(d.replay.ref)||!/^[a-f0-9]{64}$/.test(d.replay.ref)||!word(d.replay.command)||!Array.isArray(d.waiting)||!d.waiting.every(text)||!Array.isArray(d.groups)||!object(d.views)||Object.keys(d.views).length!==0||d.groups.length!==0)fail();
  const p=d.presentation;if(!object(p)||p.contract!=='whet.decision-view.v1'||!text(p.binding)||!/^[a-f0-9]{64}$/.test(p.binding)||!object(p.reasons)||!object(p.description)||!Array.isArray(p.description.removed)||!Array.isArray(p.description.added)||!p.description.removed.every(text)||!p.description.added.every(text)||!object(p.description.notes)||!['original_ko','description_ko','source'].every(k=>text(p.description.notes[k]))||!word(p.short_next_action)||!word(p.conditions))fail();
  for(const r of d.cases){if([...r.allowed,...r.forbidden,r.before,r.after].some(k=>k!=='NONE'&&!Object.hasOwn(d.catalog,k))||!text(p.reasons[r.alias+'/'+r.round]))fail();}
  return d;
 }
 async function hash(d){return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical(d))))).map(x=>x.toString(16).padStart(2,'0')).join('');}
 async function verify(d,complete=false){if(complete)decision(d);else {if(d?.schema!=='whet.dashboard.v3'||d.input_contract!=='whet.decision.v1'||d.presentation?.contract!=='whet.decision-view.v1')fail();const rows=new Map();for(const r of d.cases){const k=r.alias+'/'+r.round;if(!Number.isSafeInteger(r.round)||r.round<1||rows.has(k))fail();rows.set(k,canonical(r));}for(const m of Object.values(d.metrics))for(const f of ['cases','population']){const seen=new Set();for(const r of m[f]){const k=r.alias+'/'+r.round;if(seen.has(k)||rows.get(k)!==canonical(r))fail();seen.add(k);}}}envelope(d);const copy=JSON.parse(JSON.stringify(d)),expected=copy.presentation.binding;delete copy.presentation.binding;if(await hash(copy)!==expected)throw Error('지문 불일치 · 원문/집계를 확인할 수 없습니다.');try{matrix(d);}catch(e){e.message='분류/전체 모수 모순 · 차트 차단';throw e;}return d;}
 function matrix(d){
  // Consistency/join of producer-supplied categories and scored hit populations.
  // No allowed-choice scoring and no verdict generation occurs in the browser.
  const a=d.metrics?.total_before,b=d.metrics?.total_after,p=d.metrics?.pairs;
  if(!a||!b||!p)fail();if(['WAITING','INVALID'].includes(d.decision.verdict)!==(a.numerator===null&&b.numerator===null))fail();
  if(a.numerator===null||b.numerator===null){if(a.numerator!==null||b.numerator!==null||a.cases.length||b.cases.length||!['unmeasured','invalid'].includes(a.state)||a.state!==b.state)fail();return {state:a.state,reason:a.reason,cells:[],unique:new Set(d.cases.map(r=>r.alias)).size,pairs:d.cases.length};}
  if(a.state!=='measured'||b.state!=='measured'||p.state!=='measured')fail();
  const key=r=>JSON.stringify([r.alias,r.round]),canonicalRows=new Map(d.cases.map(r=>[key(r),canonical(r)]));
  const set=(rows,whole=false)=>{const out=new Set();for(const r of rows){const k=key(r);if(out.has(k)||canonicalRows.get(k)!==canonical(r))fail();out.add(k);}if(whole&&out.size!==canonicalRows.size)fail();return out;};
  if(canonicalRows.size!==d.cases.length||d.cases.some(r=>r.phase!=='validation'||!word(r.alias)||!Number.isSafeInteger(r.round)||r.round<1))fail();
  set(p.population,true);set(p.cases,true);set(a.population,true);set(b.population,true);const before=set(a.cases),after=set(b.cases);
  if(a.denominator!==canonicalRows.size||b.denominator!==canonicalRows.size||p.numerator!==canonicalRows.size||p.denominator!==canonicalRows.size||a.numerator!==before.size||b.numerator!==after.size)fail();
  const cells=[{id:'kept',name:'정답 유지',rows:[]},{id:'regressed',name:'새 오답',rows:[]},{id:'fixed',name:'고쳐짐',rows:[]},{id:'wrong',name:'오답 유지',rows:[]}];
  for(const r of d.cases){const k=key(r),i=before.has(k)?after.has(k)?0:1:after.has(k)?2:3;if(r.category!==cells[i].name)fail();cells[i].rows.push(r);}
  if(cells.reduce((n,c)=>n+c.rows.length,0)!==p.numerator)fail();return {state:'measured',cells,unique:new Set(d.cases.map(r=>r.alias)).size,pairs:p.numerator};
 }
 function witness(d){const m=matrix(d);if(m.state!=='measured')return null;const p=d.presentation?.primary;return (p?d.cases.find(r=>r.alias===p.alias&&r.round===p.round):null)||m.cells.find(c=>c.id==='fixed')?.rows[0]||d.cases[0]||null;}
 function kind(d){if(!object(d))fail();if(d.schema==='whet.workshop.v1')return 'workshop';if(d.schema!=='whet.dashboard.v3')fail();if(Object.hasOwn(d,'replay')){decision(d);return 'decision';}envelope(d);if(Object.keys(d).length!==base.length){fields(d,base.concat(['input_contract','catalog','waiting','description_notes','presentation','publication']),['development']);if(d.input_contract!=='whet.decision.v1'||d.publication?.replay_available!==false)fail();}return 'excerpt';}
 return {limit,limits,parse,canonical,hash,verify,kind,matrix,witness};
})();
