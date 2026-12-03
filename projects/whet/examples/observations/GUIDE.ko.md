# 진행자용 · 3팀 로컬 관찰 기록과 집계

참여팀에게는 [TEAM-START.ko.md](TEAM-START.ko.md)를 사용한다. 이 문서는 모집/측정 기준과 로컬 기록 관리용이다. 현재3개 슬롯 모두 미모집이고 응답은 비어 있다. 연결·모집·자료 공유·자동 연락·모델 호출은 수행하지 않는다. 허가된 참여자/경로가 생기기 전에는 양식을 전달하지 않는다.

## 기록과 분리 기준

원본 세 템플릿은 비워 두고 작업용 복사본을 만든다. 같은 team-01/02/03.json을 나중에 갱신하며 회신마다 새 팀을 만들지 않는다. schema_version2의 추가 필드는 모두 null/빈 목록이다. 구형 기록에서 새 활동 구분이 없으면 unknown으로 제외하며 실제 외부 사용으로 추정하지 않는다.

- recruitment: not_recruited/recruited. 미모집 슬롯의 남은 완료 값은 집계에서 무시한다. 무응답은 first_use.outcome=no_response이며 완료/재사용으로 간주하지 않는다.
- first_use.activity_kind: external_team/replay/internal/facilitator_requested/null. 외부 팀 실제 사용만 목표 집계에 포함한다. 재생/내부/진행자 요청/미확인은 별도 제외 건수다.
- first_use.outcome: completed/interrupted/no_response/observing/null. started_at은 첫 안내 열기, finished_at은 자기 데이터 카드 설명 완료 시각이다. 두 시각은 시간대가 있어야 하며 역전·누락·잘못된 시각은 incomplete_time으로 표시하고 성공에서 제외한다. 준비 시간은 preparation_minutes에 별도 기록하되 전체 경과에서 빼지 않는다. help_received=null은 무도움이 아니다.
- measurement: public_compare 또는 a10_live_eval. 실제 관측만 해당 종류로 기록하며 공개 기록 compare와 A10 실모델 완료를 합치지 않는다. 현재 둘 다 외부0건이다.
- decision.initial_intent/after_card: advance/revise/hold. confirmed=true와 근거 사례ID가 있고 유효한 첫 사용 완료일 때만 실제 결정 변화로 집계한다.
- 중단: stop_reason_code는 setup/input_error/time/declined/other/unknown이다. stop_evidence_case_ids 또는 stop_evidence_note로 비식별 근거를 남길 수 있다. 실명·원문·키는 적지 않는다. 집계는 이유 코드와 근거 존재 여부만 출력하며 자유 메모/사례값은 출력하지 않는다.

## 30일과 기회 분모

reuse.activity_kind는 voluntary_other_change/replay/internal/facilitator_requested/null이다. voluntary=true만으로 자발적 재사용으로 세지 않는다. 외부 첫 사용 완료, opportunity=true, opportunity_at이 종료 뒤0~30일 이내, 새 변경ID, voluntary_other_change, 실제 reused_at이 기회 이후이면서0~30일 이내여야 한다. 관찰 확인 시각이 있으면 사건이 그 시각 이후인 모순도 제외한다.

window_state=observing은 미완료 추적이다. closed로 적었어도 observed_until_at이 첫 완료 뒤30일 이상이 아니면 확인된30일 분모에 넣지 않는다. opportunity=false는30일 전체를 확인한 경우에만 기회없음으로 집계하며 관찰중의 기회없음은 아직 미확인이다. 기회 날짜가 없거나30일 밖이면 기회 분모에 넣지 않는다.30일 경계는 포함하고30일을 넘는 재사용은 제외한다. 같은 변경 재생은 제외한다. 자동 대기 루프나 재촉 연락은 만들지 않는다.

목표는 전체3팀 중2팀 이상30분 내 무도움 완료, 최소1팀 실제 결정 변화, 최소1팀 다른 변경 자발적30일 내 재사용이다. 항상 전체3팀 분모를 유지하며 추가로 유효 첫 완료팀,30일 관찰완료팀,30일 내 변경 기회가 확인된 팀 분모를 함께 제시한다. 분모0은 성공률0%가 아니라 미산정이다.

```sh
# 복사본의 동일 기록을 갱신한 뒤 재집계. 읽기 전용, 연결/쓰기/전송 없음
python3 -B examples/observations/status.py --dir /path/to/local-three-team-records
# 원본 빈 양식의 현재 상태
python3 -B examples/observations/status.py
```

현재는 모집0/3·완료0/3·판단변화0/3·재사용0/3이며30일/기회 분모도0이다. 미모집3, 실제 무응답/중단/기회없음은 아직0이고 기회 미확인3이다. 가장 큰 이탈 원인은 미모집이라 관찰을 시작하지 못한 것이다. 다음 한 가지는 허용된 참여자·경로가 생겼을 때 별도 팀용 안내를 전달할 준비를 하는 것이다. 답·수요·제품 점수 상승을 추정하지 않는다.

이 양식과 export는 A9 사람 독립검수/조정/수동잠금·48+48·역할분리·후보고정·A/A·3회 strict·정확한 diff의 서명·원격 권한을 대신하지 않는다. 실제 사람 답·실모델·발행은 별도 대기다.
