// Describe the selected evidence only after its report and address have been verified.
function reportLead({id, context, title, explanation, facts, caption}) {
  const lead = el('div', undefined, {class:'report-lead'});
  const intro = el('div', undefined, {class:'report-intro'});
  const heading = el('h2', undefined, id ? {id, tabindex:-1} : {});
  heading.append(el('span', context, {class:'report-context'}));
  intro.append(heading, el('h3',title,{class:'report-headline'}), el('p', explanation, {class:'report-explanation'}));
  const figure = el('figure', undefined, {class:'report-proof'});
  const values = el('dl');
  for (const [label, value] of facts) {
    const pair = el('div');
    pair.append(el('dt', label), el('dd', value));
    values.append(pair);
  }
  figure.append(el('figcaption', caption), values);
  lead.append(intro, figure);
  return lead;
}

function selectionLead(row, id) {
  const decision = data.presentation.verdict;
  const allowed = decisionNames(row.allowed);
  const reason = data.presentation.reasons[row.alias+'/'+row.round];
  let explanation=reason || '이 사례의 전후 선택을 허용 답과 대조한 판정은 ‘'+row.category+'’입니다.';
  const primary=data.presentation.primary;
  const before=data.metrics.target_missing_before, after=data.metrics.target_missing_after;
  if (primary?.alias===row.alias && primary.round===row.round && row.category==='새 오답' &&
      before?.denominator===after?.denominator && before?.numerator>after?.numerator) {
    explanation='‘'+decisionNames([data.target])+'’ 필수 요청 '+before.denominator+'건에서 누락은 '+before.numerator+'건에서 '+after.numerator+'건으로 줄었습니다. 하지만 이 요청에서 실제 선택은 허용 범위 밖의 ‘'+decisionNames([row.after])+'’입니다.';
  }
  const lead=reportLead({
    id, context:decision+' · '+row.alias+' · '+row.round+'회차',
    title:row.allowed.length===1 ? allowed+'만 허용된 요청' : '이 요청이 허용한 선택',
    explanation,
    caption:'스킬 설명 변경 전후 · 고정 응답',
    facts:[['변경 전 선택',decisionNames([row.before])],['변경 후 선택',decisionNames([row.after])],['허용한 답',allowed],['사례 판정',row.category]]
  });
  lead.setAttribute('class','report-lead decision-witness');
  return lead;
}

function operationsLead(view, row, metrics) {
  if (tab==='changes' && row?.evidence?.impact) {
    const impact = row.evidence.impact;
    const skill = data.catalog[row.skill] || row.skill;
    const lost = impact.unique_loss;
    const cases=impact.preview || [];
    const first=cases.find(p=>lost.includes(p.alias)) || cases.find(p=>p.kind==='alternate') || cases[0];
    if (!first) return null;
    const isLoss = lost.includes(first.alias);
    const preserved = first.remaining.length>0;
    const explanation = isLoss ? '이 스킬을 끄면 요청 '+first.alias+'에서 허용한 답이 모두 사라집니다.'
      : first.kind==='unrelated' ? '요청 '+first.alias+'는 제거할 스킬을 허용 답으로 사용하지 않습니다.'
      : preserved ? '요청 '+first.alias+'에는 이 스킬을 꺼도 허용되는 다른 선택이 남습니다.'
      : '이 요청에 남는 선택과 제거 판정을 아래 근거에서 확인하세요.';
    return reportLead({
      id:'operations-title',context:'스킬 제거 영향 · '+first.alias+' · 합성 검사',
      title:skill+(impact.decision==='hold'?' 제거 보류':' 제거 영향'),
      explanation,caption:'요청 '+first.alias+'에서 허용하는 기능',
      facts:[['끄기 전',decisionNames(first.allowed)],['끈 뒤',preserved?decisionNames(first.remaining):'남는 허용 답 없음'],
        ['유일한 허용 답을 잃는 요청',lost.length+'건']]
    });
  }
  if (tab!=='usage' || !metrics) return null;
  const observed = view.totals.state==='complete';
  const failures = (view.execution_scopes || []).filter(scope=>scope.detail.some(d=>d.status==='error'));
  const scopeName = failures.map(scope=>data.catalog[scope.skill] || scope.skill).join(', ');
  return reportLead({
    id:'operations-title',context:'실행 현황 · 합성 호출 기록',
    title:(observed?'완료':'관측된 완료')+' '+metrics.completed+'회 중 '+metrics.failures+'회 실패',
    explanation:scopeName ? '실패가 기록된 스킬은 ‘'+scopeName+'’입니다. 날짜를 열면 해당 호출을 확인할 수 있습니다.'
      : observed?'선택한 범위의 완료 호출과 미완료 호출을 따로 셉니다.':'수집된 기간의 기록입니다. 공백이 있는 기간의 성공률은 미산정입니다.',
    caption:'선택한 기간의 실행 결과',
    facts:[['성공',metrics.successes+'회'],['실패',metrics.failures+'회'],['미완료',metrics.incomplete+'회']]
  });
}

function operationsSwitch() {
  const intent = tab==='changes' ? 'usage' : 'changes';
  const entry = data.navigation.entries[intent];
  if (!entry) return null;
  const label = intent==='changes'?'스킬을 끄면 어떤 요청이 달라질까?':'실행 실패 기록 보기';
  const a = el('a',label,{id:'report-switch',class:'report-link',href:opsURL(entry)});
  a.onclick = event=>{event.preventDefault();opsNavigate(entry,a.id,'operations-title');};
  return a;
}

function removalChoice(state) {
  const allSkills = data.groups.find(g=>g.id===state.group).skills;
  const choices = [];
  for (const skill of allSkills) {
    const view = data.views[[state.group,state.date,skill].join('|')];
    const row = view && opsRows(view).find(item=>item.skill===skill && item.evidence?.impact);
    if (row) choices.push({skill, row:row.row_id});
  }
  if (choices.length<2) return null;
  const select = el('select',undefined,{id:'report-removal-choice'});
  select.append(el('option','제거할 스킬 선택',{value:'',disabled:''}));
  for (const {skill,row} of choices) select.append(el('option',data.catalog[skill]||skill,{value:row}));
  select.value=choices.find(item=>item.skill===state.skill)?.row||'';
  select.onchange=()=>{
    const next=choices.find(item=>item.row===select.value);
    if(next)opsNavigate({...state,...next,tab:'changes'},select.id,'operations-title');
  };
  const label=el('label','제거할 스킬',{for:select.id});
  label.append(select);
  return label;
}

// The standalone CLI report owns validation, history and scoring. Its public copy
// calls these presenters only after the native view accepted the document or route.
function presentDecisionOverview() {
  if (decisionReference || originLabel==='사용자 제공 export') return;
  document.body.dataset.reportMode='overview';
  const primary=data.presentation.primary;
  const witness=$('decision-summary').querySelector('.decision-witness');
  if (!primary || !witness) return;
  const row=data.metrics[primary.metric].cases.find(r=>r.alias===primary.alias && r.round===primary.round);
  if(row)witness.replaceWith(selectionLead(row));
}

function presentDecisionCase(row) {
  if (decisionReference || originLabel==='사용자 제공 export') return;
  document.body.dataset.reportMode='case';
  const box=$('detail'), oldTitle=$('decision-case-title');
  const back=box.querySelector('button'), witness=box.querySelector('.decision-witness');
  const lead=selectionLead(row,'decision-case-title');
  if(witness?.nextElementSibling?.textContent===data.presentation.reasons[row.alias+'/'+row.round])
    witness.nextElementSibling.remove();
  witness?.remove();
  oldTitle.replaceWith(lead);
  if(back)lead.after(back);
  const next=$('decision-next-short-case');
  const evidenceTitle=next?.nextElementSibling?.nextElementSibling;
  if(evidenceTitle?.tagName==='H3'){
    const records=el('details',undefined,{class:'report-records'});
    records.append(el('summary','이 사례의 정답표와 선택 기록'));
    while(evidenceTitle.nextElementSibling?.tagName==='P')records.append(evidenceTitle.nextElementSibling);
    evidenceTitle.remove();
    next.before(records);
  }
}

function presentOperations(view) {
  if (originLabel==='사용자 제공 export' || !view) return;
  document.body.dataset.reportMode='operations';
  const box=$('operations-summary'),title=$('operations-title');
  const metrics=view.totals.metrics||view.totals.observed_metrics;
  const lead=operationsLead(view,opened?.row,metrics);
  const controls=el('div',undefined,{class:'report-switches'});
  const choice=tab==='changes' && removalChoice(opsState());
  if(choice)controls.append(choice);
  const link=operationsSwitch();
  if(link)controls.append(link);
  if(!lead){title.after(controls);return;}
  const records=el('details',undefined,{class:'report-records'});
  records.append(el('summary','관측 기간과 세부 근거'));
  for(const child of [...box.children]){
    if(child.tagName==='P' && !['operations-counts','removal-loss'].includes(child.id))records.append(child);
  }
  const loss=$('removal-loss');
  if(loss && opened?.row.evidence?.impact){
    const proof=opened.row.evidence.impact;
    loss.textContent='유일 허용 소실 '+proof.unique_loss.length+'건';
    records.append(el('p','제거 검사 지문 '+proof.input_fingerprint));
  }
  title.replaceWith(lead);
  lead.after(controls,records);
}

// Both layers run in the same offline module. The native renderer stays in charge
// of accepting an address or file. Enhance only the view it actually opened.
const nativeOverview = renderDecision;
renderDecision = function () {
  nativeOverview();
  presentDecisionOverview();
};
const nativeDecisionAddress = applyDecisionAddress;
applyDecisionAddress = function () {
  nativeDecisionAddress();
  if (decisionReference || originLabel==='사용자 제공 export' || !data?.presentation) return;
  const title = $('decision-case-title');
  if (!title || title.closest('.report-lead')) return;
  const address = new URLSearchParams(location.hash.slice(1));
  const row = data.metrics[address.get('metric')]?.cases.find(r=>r.alias===address.get('case') && String(r.round)===address.get('round'));
  if (!row) return;
  const active = document.activeElement===title;
  presentDecisionCase(row);
  if(active){
    $('decision-case-title').focus({preventScroll:true});
    $('decision-case-title').scrollIntoView({block:'start'});
  }
};
const nativeOpsSummary = opsSummary;
opsSummary = function (view) {
  nativeOpsSummary(view);
  presentOperations(view);
};
const nativeOpsAddress = opsApply;
opsApply = function (focus=true,target=null) {
  if (operationsReady && originLabel!=='사용자 제공 export' && !location.hash && data.navigation.entries.usage)
    history.replaceState(history.state,'',location.pathname+location.search+opsURL(data.navigation.entries.usage));
  nativeOpsAddress(focus,target);
};
const nativeClear = clear;
clear = function (message) {
  delete document.body.dataset.reportMode;
  nativeClear(message);
};
