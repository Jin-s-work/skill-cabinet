# 참여팀용 · 자기 변경을 두 번 검토하기

이 안내는 참여팀이 자기 컴퓨터에서 쓰는 시작 안내다. 답변은 선택 사항이며 실명·회사명·연락처·대화 본문·키를 적지 않는다. 도구는 로컬 기록만 비교하며 모델을 호출하거나 자료를 전송하지 않는다. 합성 예제 재생은 실제 팀 사용으로 세지 않는다.

## 첫 카드까지

1. **이 안내를 처음 연 시각**을 시간대 포함 시각으로 기록한다. 준비 시간도 전체 시간에 들어간다. 도움을 받았으면 도움 여부를 별도로 남긴다.
2. 자기 스킬의 SKILL.md 폴더와 실제로 관측한 변경 전후 선택 기록, 사례별 허용/금지 답을 준비한다. 사례·변경 식별자는 비식별 ID만 사용한다. 답을 모르면 추정해서 채우지 않는다.
3. 아래 명령으로 빈 프로젝트를 만든다. PRODUCT는 설치 폴더, WORK는 본인의 작업 폴더다. my-skills 폴더는 준비한 스킬 폴더다.

```sh
PRODUCT=/absolute/path/to/product
WORK=/absolute/path/to/your-local-work
"$PRODUCT/whet-skills" project init --dir "$WORK/review" --skills "$WORK/my-skills"
# review/changes/first/cases.csv에 자기 사례의 라벨·before·after를 작성
# before-meta.json / after-meta.json에 실제 model/version/settings/state를 작성
"$PRODUCT/whet-skills" project compare --dir "$WORK/review" --change first
"$PRODUCT/whet-skills" project export --dir "$WORK/review" --change first --out "$WORK/first-review.md"
```

CSV의 열은 case_id,allowed,forbidden,none_reason,before,after다. 복수 답은 `|`로 구분한다. 빈 예측은 미작성, `NONE`은 실제 NONE 선택이다. 전후 메타데이터의 model/version/settings는 같은 실제 조건이어야 하고 완주 기록의 state는 complete다. 실제 관측값을 대신 만들지 않는다. 오류·미완주·여러 회차는 기존 JSON compare 경로를 사용한다.

0은 제안 가능,1은 새 오답/금지 등으로 보류이며 둘 다 완료 카드다.2는 입력 수정이 필요하다. 카드에서 새 오답 사례와 전후 선택, 분모와 보류 이유를 확인한다. **자기 카드가 무엇을 뜻하는지 설명할 수 있을 때** 종료 시각을 기록한다. 카드 후 실제 결정을 진행/재수정/보류 중 선택하고, 처음 생각과 달랐는지·근거 사례 ID를 본인이 기록한다. 설명하지 못했거나 중단했다면 완료로 표시하지 말고 중단 이유와 비식별 근거를 남긴다.

## 다른 실제 변경이 생기면

```sh
"$PRODUCT/whet-skills" project next --dir "$WORK/review" --from first --change second
# 복사된 사례·라벨을 검토하고 새 변경에서 관측한 전후 선택과 메타데이터를 새로 입력
"$PRODUCT/whet-skills" project compare --dir "$WORK/review" --change second
"$PRODUCT/whet-skills" project export --dir "$WORK/review" --change second --out "$WORK/second-review.md"
```

완료한 first의 입력과 card.json은 고치지 않는다. 같은 내용 재실행은 같은 카드다. 입력 권한만 바뀌어도 저장 당시 mode와 충돌하므로 안내대로 mode를 복원하거나 새 변경을 만든다. 이전 after를 새 before로 가정하지 않는다. 카탈로그를 바꾸려면 next에 --skills를 지정한다. 라벨은 새 변경의 CSV에서 수정한다.

첫 사용 뒤30일 안에 다른 변경 기회가 있었는지와 실제로 자발적으로 다시 썼는지를 따로 기록한다. 같은 기록 재생, 내부 시연, 진행자가 요청한 실행은 자발적 재사용이 아니다. 기회/재사용 시각도 남기고 아직 기간이 남았으면 관찰중,30일 전체를 확인했을 때만 종료로 표시한다. 기회가 없었거나 회신하지 않아도 성공으로 대신 기록하지 않는다.

참여 기록을 남기기로 했다면 작업용 관찰 양식 복사본의 **같은 팀 별칭 파일**을 업데이트한다. 공유·회신은 본인이 동의하고 사용자가 허용한 경로에서만 한다. 도구는 연락하거나 응답을 전송하지 않는다. Export는 읽기 전용 검토 문서이며 발행·사람 승인·실모델 측정 자격을 주지 않는다. 민감 표식이 있는 변경ID는 안전한 별칭으로 내보내고 사례/선택ID는 거부한다.
