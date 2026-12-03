'use strict';

// A small, offline reading aid for the public 03 exercise. An unrecognised
// clause is never proof of understanding. Keep quotations in their original form.
function isPractice03(c) {
  return c.case_id === 'dev-seed-03' && c.request === '결정 요약이나 할 일 표 중 편한 걸 하나 만들어 줘.' &&
    c.before === 'doc-summary' && c.after === 'action-extract' &&
    c.allowed.length === 2 && c.allowed.includes(c.before) && c.allowed.includes(c.after);
}

const practice03Subjects = {
  before: /(?:문서\s*|결정\s*)?요약|doc-summary|처음|이전|변경\s*전|바꾸기\s*전|원래/,
  after: /(?:할\s*일\s*(?:추출|표|목록)?|액션\s*아이템)|action-extract|나중|이후|변경\s*후|바꾼\s*(?:뒤|후)|다음\s*선택/,
  both: /둘\s*다|두\s*(?:선택|가지|스킬|기능)\s*(?:모두|다)|어느\s*쪽이든|전후\s*(?:선택)?/
};
const subjectPattern = new RegExp(Object.values(practice03Subjects).map(r=>r.source).join('|'), 'gi');
// These suffixes end an assertion or introduce its stated consequence.
const endings03 = /(?:요|어|어요|아요|다|습니다|음|지|죠|잖아|거든(?:요)?|으?니까(?:요)?|기때문(?:이야|이에요|이다|에)?|서|라서|고|지만|는데|어서|아서|으므로|야)?/;
function assertion03(stems) {
  return new RegExp('^(?:'+stems.map(re=>re.source).join('|')+')'+endings03.source+'$');
}
const positive03 = assertion03([
  /허용(?:됐|돼|되(?:었|는|어)?|된다|됨|해|했|이)?/,
  /(?:허용(?:된|되는|한)?|가능한)(?:답(?:안)?|선택|범위|목록|스킬|기능)(?:안|목록)?(?:에(?:들어)?(?:있|있었|포함(?:돼|됐|되))|이었|이|이에|예|이라)/,
  /(?:요청|조건|요구)(?:에도?|과)(?:맞|맞았|부합해)/,
  /(?:맞는|옳은)(?:선택|답)(?:이|이에|예|이라)/,
  /정답(?:이|이에|예|이라)/, /맞(?:았|는답이|는선택이)?/, /(?:되는|된)(?:선택|답)이/, /(?:돼|됐|되|된다)/, /가능(?:해|했|하|한|하다)?/
]);
const negative03 = assertion03([
  /허용(?:되지|하지)않(?:았|아|는|는다)?/, /허용(?:이)?안(?:돼|됐|되)/,
  /금지(?:돼|됐|되|예|에|야|이|입니다)/, /허용(?:된)?(?:답|범위|목록)(?:에없|밖이)/,
  /요청에(?:안맞|맞지않)/, /오답(?:이|이에|예)/, /틀(?:렸|려|리)/
]);

function practice03Claim(quote, subjects = practice03Subjects, general = false) {
  const subjectPattern = new RegExp(Object.values(subjects).map(r=>r.source).join('|'), 'gi');
  const clause = quote.normalize('NFC').toLowerCase().trim()
    .replace(/^(?:원래\s*)?\d+번(?:과|와)\s*달리\s+/, '');
  const frontedList = /^허용(?:된|되는)?\s*(?:답|목록|범위)(?:\s*안)?에(?:는|도)?\s+/;
  const compact = clause.replace(frontedList, '');
  const mentions = [...compact.matchAll(subjectPattern)];
  const sides = new Set();
  for (const {0:word} of mentions) {
    for (const [side,pattern] of Object.entries(subjects)) {
      if (!pattern.test(word)) continue;
      if (side === 'both') { sides.add('before'); sides.add('after'); }
      else sides.add(side);
    }
  }
  if (!mentions.length) return {sides, quote};
  // A time word and a mismatched skill name do not establish both relations.
  const skillMentions = new Set(mentions.filter(m=>/요약|할\s*일|액션|doc-|action-/.test(m[0]))
    .map(m=>subjects.before.test(m[0]) ? 'before' : 'after'));
  if (skillMentions.size === 1 && sides.size === 2 && !mentions.some(m=>subjects.both.test(m[0]))) return {sides, quote};
  // Disallow complex scope and guesses, even if an affirmative occurs inside.
  if ((!general && /아니/.test(compact)) || /[?？]|(?:일|을|는|인)까|모르|인지|는지|아닐|아닌|같[아다]|같아요|만약|다면|아마|[“”"「」]|둘\s*중\s*하나만/.test(compact)) return {sides, quote};

  const last = mentions.at(-1);
  // Only simple subjects / conjunctions can attach to the predicate. In
  // particular "요약은 빠르고 ... 허용" must not credit the first subject.
  const prefix = compact.slice(0,last.index+last[0].length).replace(/^(?:이\s*)?(?:사용자|요청)(?:가|는|이|에서|은)\s*/,'').replace(subjectPattern,' ')
    .replace(/(?:변경|선택한|선택|스킬|기능|고른|골랐던|에는|에서|는|에|엔|의|과|와|이랑|랑|하고|이나|이든|이|가|은|도|모두|및|[,·/\s])/g,'');
  if (prefix) return {sides, quote};

  let predicate = compact.slice(last.index+last[0].length)
    .replace(/[.!。！]+$/,'').trim()
    .replace(/^(?:의\s*)?(?:선택|스킬|기능)?\s*(?:이(?:랑)?|가|은|는|도|을|를)?\s*/,'')
    .replace(/^(?:모두|다)\s*/, '');
  const only = predicate.startsWith('만');
  if (only) predicate = predicate.slice(1).trimStart();
  // An explicitly stated consequence does not change the quoted relation.
  predicate = predicate.replace(/(?:\s+|,\s*)(?:그래서\s*)?정답\s*유지(?:[예에이야다요라고\s]*)$/,'').trimEnd();
  let words = predicate.replace(/\s+/g,'').replace(/^(?:이?요청에서|사용자가)(?=허용)/,'');
  if (frontedList.test(clause)) {
    if (!/^(?:들어)?(?:있|없)|^포함/.test(words)) return {sides, quote};
    words = '허용목록에'+words;
  }
  const choiceRequest = skillMentions.size === 2 && /^(?:중|중에서)(?:편한(?:걸|것을)|하나(?:를|만)?|어느쪽이든)(?:하나)?(?:만들어|골라|선택해)(?:달라|도된다)고(?:했|했기때문|했으니까|했으니)(?:어|다|요|이에요)?$/.test(words);
  const generalNegative = general && /^(?:허용된답(?:이)?아니(?:다|고|야|에요)|허용되지않(?:는다|고|아요)|허용목록밖이다)$/.test(words);
  const generalPositive = general && /^(?:허용된답(?:이다|이고)|가능한답에속(?:한다|하지만)|허용목록에들어있고)$/.test(words);
  const polarity = generalNegative ? 'revise' : generalPositive || positive03.test(words) || choiceRequest ? 'supported' : negative03.test(words) ? 'revise' : null;
  return {sides, quote, polarity, neutral:words.length === 0, only:only && sides.size === 1 && polarity === 'supported'};
}

function practice03Evidence(c, reason) {
  if (!isPractice03(c)) return null;
  const observations = {before:[], after:[]};
  let unattributed = false;
  const parts = reason.match(/[^.!?。！？,，;；\n]+[.!?。！？]*/gu) || [];
  for (const part of parts) {
    // Keep connective endings in the source quotation, including when there is no comma.
    const clauses = part.split(/(?<=(?:지만|는데|됐고|였고|이고|했고|맞고|었고|았고|있고|않고|랐고|되고|되며))\s+(?=\S)/u);
    for (const clause of clauses) {
      const claim = practice03Claim(clause.trim());
      if (!claim.quote) continue;
      if (!claim.sides.size && !/^(?:그래서\s*)?(?:정답\s*유지|새\s*오답)[이에예야다요.\s]*$/.test(claim.quote)) unattributed = true;
      for (const side of claim.sides) observations[side].push(claim);
      if (claim.only) {
        const other = claim.sides.has('before') ? 'after' : 'before';
        observations[other].push({...claim,polarity:'revise'});
      }
    }
  }

  const result = {};
  for (const [side, items] of Object.entries(observations)) {
    const assertions = items.filter(item=>item.polarity);
    const mixed = new Set(assertions.map(item=>item.polarity)).size > 1;
    const unclearClaim = items.find(item=>!item.polarity && !item.neutral && !/(?:골랐|선택했|바뀌었)/.test(item.quote));
    const quote = (unclearClaim || assertions[0] || items[0])?.quote || '';
    let finding = 'unclear';
    if (assertions.length && !mixed && !unclearClaim) finding = assertions[0].polarity;
    if (!items.length && !unattributed && Object.values(observations).some(rows=>rows.some(row=>row.polarity))) finding = 'missing';
    const selection = side === 'before' ? '문서 요약' : '할 일 추출';
    const notes = {
      supported:selection+'이 이 요청에서 허용된다는 근거를 찾았어요.',
      revise:selection+'을 허용하지 않는다고 썼지만, 이 요청에서는 허용해요.',
      missing:'첫 이유에서 '+selection+'이 허용되는지에 대한 설명을 찾지 못했어요.',
      unclear:mixed ? '같은 선택의 허용 여부가 문장마다 달라요. 어떤 뜻이었는지 확인해 보세요.'
        : '이 표현만으로는 '+selection+'의 허용 여부를 규칙으로 확인하기 어려워요.'
    };
    result[side] = {finding, quote, note:notes[finding]};
  }
  return result;
}


// Vocabulary belongs to selections, not case IDs, verdicts or exercise stages.
const practiceSelectionWords = {
  'delivery-track':['배송 조회','조회'],
  'delivery-notify':['알림 신청'],
  'doc-summary':['문서 요약','결정 요약','요약'],
  'action-extract':['할 일 추출','할 일 표','할 일 목록','할 일','액션 아이템']
};
function practiceSubjects(c) {
  const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&').replace(/\s+/g,'\\s*');
  const pattern = side => {
    const id=c[side];
    const label=typeof names!=='undefined' ? names[id] : '';
    const aliases=[...(c.vocabulary?.[id] || practiceSelectionWords[id] || []),label,id].filter(Boolean);
    const role=side==='before' ? '처음|이전|앞의\\s*선택|변경\\s*전|바꾸기\\s*전|원래' : '나중|이후|뒤의\\s*선택|변경\\s*후|바꾼\\s*(?:뒤|후)|다음\\s*선택';
    return new RegExp(aliases.sort((a,b)=>b.length-a.length).map(escape).join('|')+'|'+role,'i');
  };
  return {before:pattern('before'),after:pattern('after'),both:practice03Subjects.both};
}
function practiceEvidence(c, reason) {
  if (!c || !Array.isArray(c.allowed) || typeof reason!=='string') return null;
  const subjects=practiceSubjects(c), observations={before:[],after:[]};
  const antecedents=new Set();
  const parts=reason.matchAll(/[^.!?。！？,，;；\n]+[.!?。！？]*/gu);
  for(const match of parts) {
    const part=match[0];
    let cursor=match.index, previous=null;
    const clauses=part.split(/(?<=(?:지만|는데|됐고|였고|이고|아니고|했고|맞고|었고|았고|있고|않고|랐고|되고|되며))\s+(?=\S)/u);
    for(const clause of clauses) {
      let claim=practice03Claim(clause.trim(),subjects,true);
      if(!claim.quote) continue;
      const start=reason.indexOf(claim.quote,cursor);
      cursor=start+claim.quote.length;
      // A coordinated predicate in this sentence may omit the previous subject.
      // Use a role only to parse its predicate, never as an invented quotation.
      // Do not carry a subject across sentence/comma/semicolon boundaries.
      if(!claim.sides.size && previous?.sides.size && /^(?:허용|금지|가능|맞|틀|오답|안\s*돼)/.test(claim.quote)) {
        const predicate=practice03Claim('둘 다 '+claim.quote,subjects,true);
        claim={...predicate,sides:new Set(previous.sides),quote:claim.quote,inherited:true};
      }
      if(claim.sides.size) previous=claim;
      claim.start=start; claim.end=start+claim.quote.length;
      // Only fully recognised names/selection facts establish an omission.
      // Absence of a relation keyword is not evidence that a clause is harmless.
      const subjectWords=new RegExp(Object.values(subjects).map(r=>r.source).join('|'),'gi');
      const residue=claim.quote.replace(subjectWords,'').replace(/\s+/g,'').replace(/[.!。！]+$/,'');
      const choiceOnly=claim.sides.size>0 && /^(?:(?:에서|으로|로|을|를|은|는|이|가|도|과|와|에는|엔))*(?:골랐(?:어요|다|어)|선택했(?:어요|다|어)|바뀌었(?:어요|다|어)|바뀌었다)$/.test(residue);
      if(!claim.polarity && (claim.neutral || choiceOnly)) continue;
      if(!claim.sides.size) {
        if(/^(?:그래서\s*)?(?:정답\s*유지|새\s*오답)[이에예야다요.\s]*$/.test(claim.quote)) continue;
        // An unbound relation/question cannot silently confirm an earlier claim.
        // Prior explicit targets are possible antecedents, never a resolved
        // reference. Multiple candidates (or none) require both relations reviewed.
        claim={...claim,sides:new Set(antecedents.size ? antecedents : ['before','after']),polarity:null,unresolved:true};
      } else {
        for(const side of claim.sides) antecedents.add(side);
      }
      for(const side of claim.sides) observations[side].push(claim);
      if(claim.only) {
        const other=claim.sides.has('before')?'after':'before';
        observations[other].push({...claim,polarity:'revise'});
      }
    }
  }
  const result={};
  for(const [side,items] of Object.entries(observations)) {
    const assertions=items.filter(x=>x.polarity);
    const mixed=new Set(assertions.map(x=>x.polarity)).size>1;
    const uncertain=items.filter(x=>!x.polarity);
    const allowed=c.allowed.includes(c[side]);
    let finding='missing', quote='';
    if(mixed || uncertain.length) {
      finding='unclear';
      const relevant=mixed || uncertain.some(x=>x.inherited || x.unresolved)?items:uncertain;
      if(relevant.length) quote=reason.slice(Math.min(...relevant.map(x=>x.start)),Math.max(...relevant.map(x=>x.end)));
    } else if(assertions.length) {
      finding=(assertions[0].polarity==='supported')===allowed?'supported':'revise';
      quote=assertions[0].quote;
    }
    const label=(typeof names!=='undefined' && names[c[side]]) || c[side];
    const notes={supported:label+'의 허용 관계를 첫 원문에서 확인했어요.',
      revise:label+'의 관계를 반대로 설명했어요. 이 요청에서는 '+(allowed?'허용돼요.':'허용되지 않아요.'),
      missing:label+'의 허용 관계에 대한 설명이 빠졌어요.',
      unclear:mixed?'같은 선택의 허용 관계가 서로 모순돼 이 브라우저의 규칙으로 뜻을 확정하지 못했어요. 다시 설명하거나 아래 안내를 열어 Hermes에 직접 검토를 요청할 수 있어요.':'질문이나 모호한 표현이 있어 이 브라우저의 규칙으로 뜻을 확정하지 못했어요. 다시 설명하거나 아래 안내를 열어 Hermes에 직접 검토를 요청할 수 있어요.'};
    result[side]={finding,quote,note:notes[finding]};
  }
  return result;
}
