'use strict';

// Each example comes from a local synthetic run. Links open its artifact or the matching lab.
const whetTopics = [
  {
    id:'compare', label:'스킬 선택 비교', question:'총점이 올랐는데도 변경을 보류한 이유는?',
    input:'스킬 목록, 요청별 허용·금지 답, 같은 사례의 전후 선택 기록',
    tasks:[
      ['내 사례로 채점','스킬 이름과 설명의 형식·중복을 검사하고, 사례 ID와 회차로 전후 기록을 맞춥니다. 각 요청을 고쳐짐·새 오답·정답 유지·오답 유지로 분류합니다.'],
      ['금지 행동과 미선택 구분','“접수하지 마세요”에서 반품을 접수하면 금지 선택으로 표시합니다. 아무 기능도 고르지 않은 NONE, 허용된 미선택, 실행 오류도 구분합니다.'],
      ['시험 전에 정답표 점검','스킬마다 단독 정답·복수 허용·불허 사례를 셉니다. 개발 예제 12건에서 문서 요약만 정답인 사례는 2건입니다. 최소 4건을 요구하면 부족하다고 알려줍니다.']
    ],
    sample:'반품 R3와 R4는 모두 안내 → 접수로 바뀌었습니다. R3은 둘 다 허용돼 정답 유지, R4는 안내만 요청해 새 오답입니다.',
    links:[['반품 사례 비교하기','#skill/whet/returns'],['내 기록용 입력 예제 ZIP','./whet-returns.zip?v=returns1']]
  },
  {
    id:'card', label:'점수 변화의 원인', question:'더 잘 골랐을까, 정답표나 요청이 바뀌었을까?',
    input:'프로젝트의 최초·직전·이번 변경 기록과 요청 버전 또는 본문 지문',
    tasks:[
      ['무엇을 바꿨는지 추적','선택과 허용 답의 변화를 따로 표시합니다. 같은 버전 이름을 썼어도 요청 본문 지문이 달라진 사례는 공통 점수에서 제외합니다.'],
      ['두 점수의 분모 확인','공식 판정은 이번 변경 전체를 채점합니다. 공통 점수는 요청을 서로 대조할 수 있는 사례의 변경 후 선택을 이번·최초 정답표로 각각 채점합니다.'],
      ['조건까지 담은 카드 공유','전후 한 쌍의 모델·설정이 어긋나면 비교를 중단합니다. 직전 변경과 측정 조건이 다르면 읽기 전용 공유 카드에 경고를 표시합니다.']
    ],
    sample:'T4의 요청을 바꾼 예제에서 전체 4건은 2/4 → 3/4이고 T4의 새 오답 때문에 보류입니다. 같은 요청끼리 남은 T1~T3의 변경 후 점수는 3/3입니다.',
    links:[['내 결과 열기','#skill/whet/open'],['T4 공유 카드 열기','./whet-example-card.html'],['T2를 바꾼 대조 카드','./whet-control-card.html']]
  },
  {
    id:'usage', label:'호출·비용 보고서', question:'스킬은 얼마나 자주 호출됐고, 어디서 느려졌을까?',
    input:'이벤트 ID, 스킬·버전·모델, 실행 상태, 지연, 입력·출력 토큰과 등록 단가',
    tasks:[
      ['본문 없이 집계','SQLite에 실행 메타데이터를 모읍니다. 호출 수, 성공률, 지연 p50·p95, 토큰을 집계하고 비용은 등록된 모델 단가로 추정합니다. 호출이 없으면 성공률은 —, 단가가 없으면 비용은 미산정입니다.'],
      ['중복과 충돌 구분','같은 이벤트를 동시에 보내도 한 번만 셉니다. 같은 ID에 다른 내용이 들어오면 충돌로 돌려주고 먼저 저장된 내용을 보존합니다.'],
      ['기간별 보고서 보존','프로젝트 보고서를 다시 만들면 같은 결과는 재사용합니다. 결과가 달라지면 새 스냅샷을 만들고 이전 보고서도 다시 열 수 있습니다.']
    ],
    sample:'합성 문서 요약 기록은 호출 2회 중 2회 성공, p50 50ms, p95 70ms, 입력 120·출력 60토큰입니다. 여기서 성공은 선택한 기능의 실행이 끝났다는 뜻입니다.',
    links:[['합성 사용 보고서 열기','./whet-example-usage.html']]
  },
  {
    id:'evaluation', label:'검수와 반복 평가', question:'한 번 잘 나온 결과를 믿고 변경해도 될까?',
    input:'사례별 독립 검수 응답, 고정한 후보, 같은 모델과 설정으로 실행한 선택 기록',
    tasks:[
      ['사람 두 명의 첫 판단 비교','각자 별도 양식으로 답한 뒤 조정 전 일치와 금지 해석 불일치를 확인합니다. 미제출과 잘못 작성한 항목을 구분하고, 자료 잠금에는 사람의 승인이 필요합니다.'],
      ['같은 설명을 두 번 시험','A/A 검사로 설명을 그대로 두어도 선택이 흔들리는지 봅니다. 합성 48건에서 선택 변화 4건은 통과, 5건은 불안정으로 보류합니다.'],
      ['세 회차를 따로 판정','후보를 먼저 고정하고 같은 48건으로 전후 비교를 세 번 진행합니다. 어느 회차든 새 오답이 생기면 전체가 보류됩니다. 세 회차는 같은 사례의 반복입니다.']
    ],
    sample:'실제 명령을 실행한 합성 A/A 예제에서 5/48은 종료코드 5를 돌려줍니다. 실제 모델의 흔들림이나 검수자 간 일치율은 별도의 측정이 필요합니다.',
    links:[['A/A 검사 출력 읽기','./whet-example-aa.txt']]
  },
  {
    id:'improve', label:'설명 개선과 스킬 정리', question:'어떤 설명을 고치고 어떤 스킬을 정리할까?',
    input:'개발용 실패 사례, 설명 후보, 별도 검증 사례, 사용 기간과 수집 상태',
    tasks:[
      ['실패에서 설명 후보 만들기','실패 사례 ID와 기존 설명으로 원인 가설과 description 수정안을 만듭니다. 개발 세트에서 만든 후보를 고정하고 별도 검증 세트에서 같은 모델·설정으로 전후를 비교하는 절차가 있습니다.'],
      ['승인한 변경만 제안','설명 차이와 판단 근거를 미리 보고 승인합니다. 승인 뒤 내용이 바뀌면 이전 승인은 무효입니다. 공개 예시는 모의 실행이며 실제 모델 호출과 GitHub draft PR 발행은 별도 승인 대상입니다.'],
      ['사용이 적은 스킬 정리','30일 호출이 0건이어도 수집이 비었으면 판단을 유보합니다. 보호 설정과 성과를 함께 검토하며, 승인으로 비활성화하고 원래 활성 상태로 복구하는 흐름은 테스트 레지스트리에서 검증했습니다.']
    ],
    sample:'설명을 고쳐도 검증에서 새 오답이 생기면 제안을 보류합니다. 반대로 평가를 통과한 후보도 사람이 승인한 정확한 변경만 미리보기·발행 절차로 이어집니다.',
    links:[['보류·통과 시나리오 비교하기','#skill/whet/demo']]
  }
];
function showWhetGuide(root, initial='compare') {
  const guide = document.createElement('section');
  guide.className = 'cap-guide';
  guide.setAttribute('aria-label','Whet 기능 안내');
  guide.innerHTML = `<div class="cap-title"><h2>Whet으로 할 수 있는 일</h2><p>웹에서 합성 예시를 열고, 내 팀의 기록은 로컬 CLI로 확인하세요.</p></div>
    <div class="cap-body"><div class="cap-options" role="group" aria-label="궁금한 일 선택">${whetTopics.map(t=>`<button type="button" data-topic="${t.id}">${t.label}<span aria-hidden="true">↗</span></button>`).join('')}</div>
    <div class="cap-panel" aria-live="polite"></div></div>`;
  const panel = guide.querySelector('.cap-panel');
  function choose(id) {
    const topic = whetTopics.find(t=>t.id===id) || whetTopics[0];
    for (const b of guide.querySelectorAll('[data-topic]')) b.setAttribute('aria-pressed',String(b.dataset.topic===topic.id));
    panel.innerHTML = `<h3>${topic.question}</h3><p class="cap-input"><strong>준비할 것</strong> ${topic.input}</p>
      <dl>${topic.tasks.map(([name,description])=>`<div><dt>${name}</dt><dd>${description}</dd></div>`).join('')}</dl>
      <div class="cap-sample"><strong>합성 예제</strong><p>${topic.sample}</p></div>
      <div class="cap-links">${topic.links.map(([label,href])=>`<a href="${href}" ${href.includes('.zip')?'download':''}>${label}<span aria-hidden="true"> →</span></a>`).join('')}</div>`;
  }
  guide.querySelector('.cap-options').addEventListener('click',ev=>{
    const button=ev.target.closest('button[data-topic]');
    if (button) choose(button.dataset.topic);
  });
  choose(initial);
  root.append(guide);
  return guide;
}
