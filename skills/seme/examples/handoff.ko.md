# 후임에게 넘기는 소리엽서 운영 기록

## 소리엽서 메모에 질문하기

저장소 루트에서 합성 운영 메모로 만든 모델을 연다. 원문은 `examples/seme/source.txt`, 등록 질문은 `examples/seme/questions.json`에 있다.

```sh
python3 -B skills/seme/scripts/model.py examples/seme/model.json validate
python3 -B skills/seme/scripts/model.py examples/seme/model.json describe listed
python3 -B skills/seme/scripts/model.py examples/seme/model.json ask short eligible spring --explain
python3 -B skills/seme/scripts/model.py examples/seme/model.json ask short played spring --explain
python3 -B skills/seme/scripts/model.py examples/seme/model.json resolve 종 --source L6 --explain
```

짧은 편집본이 들어간 순서(F3, L2)와 골목이 속한 행사(F4, L7)를 잇고, 후보 자격을 정한 규칙(R1, L3)을 읽는다. 실제로 재생했는지 묻는 질문에는 재생 이력이 필요하다. 같은 원본에서 만든 긴 편집본은 L4에서 명시적으로 제외했다. 별칭 ‘종’의 두 뜻은 L5에 있고, 소리 목록에서 어느 뜻인지 정하는 문장은 L6에 있다.

## 행사 연결이 잘못된 사본 검토

> “짧은 편집본이 가을 청음회 후보라는 답이 나왔어요. 근거를 따라가 보고, 연결을 고치면 어떤 답이 달라지는지 알려 주세요.”

1. 작업실에서 **Seme → 행사 연결 검토 연습 → 질문에 답하기**를 누른다. 가을 후보라는 답의 참 근거에서 **F4 검토**를 연다. 모델은 ‘골목 → 속한 행사 → 가을 청음회’라고 읽힌다. 같은 화면의 **운영 메모 L7**에는 “‘골목’은 봄 청음회의 순서다.”라고 적혀 있다.
2. **담당자가 판단할 순간**이다. 이 메모가 적용되는 행사와 시점을 읽고 어떤 행사에 연결할지 정한다. 이 합성 사례의 담당자는 **연결 정정**에서 대상을 봄 청음회로 고르고, L7과 사유를 확인한 뒤 **사본에 기록**한다. 실무에서 어느 메모가 유효한지 결정할 수 없으면 **검토 보류**와 이유를 기록한다. 보류한 모델의 가을 후보 답은 그대로다.
3. **기존 모델과 후보 비교**를 눌러 세 행을 읽는다. ‘봄 후보’는 자료 부족에서 참으로, ‘가을 후보’는 참에서 자료 부족으로 달라진다. ‘실제로 재생했나’는 두 버전 모두 자료 부족이다. 봄 후보의 F3/L2는 짧은 편집본이 골목 순서에 들어 있음을, F4/L7은 골목이 속한 행사를, R1/L3은 그 순서로 후보 자격을 판단하는 규칙을 보여 준다.
4. 이 차이를 받아들이면 **검토한 버전을 새 파일로 확정**한다. 기준이 바뀌어 새 비교표가 뜨면 같은 후보가 최신 기준과 어떻게 다른지 읽고 다시 결정한다. **편집 취소**는 기록하기 전 입력을 버린다. **마지막 검토 취소**는 사본에서 마지막 판단 한 건을 되돌린다. **후보 취소**는 현재 기준 모델로 돌아가며 새 확정 파일을 만들지 않는다. 이미 내려받은 파일은 보관할 수 있다.

**옛 답 다시 열기.** 새 탭의 ‘행사 연결 검토 연습’에서 가을 후보 질문을 다시 실행하면 시작 모델의 참 판정을 읽을 수 있다. 보관 중인 모델 파일의 경우 같은 질문을 두 파일에 각각 실행한다. 아래 예에서는 두 파일을 `before.json`과 `after.json`으로 부른다. 파일명이 다르면 해당 경로를 사용한다.

```sh
python3 -B scripts/model.py before.json ask short eligible fall
python3 -B scripts/model.py after.json ask short eligible fall
```

출처가 충돌하면 ‘서로 다른 운영 기록’에서 봄 후보를 묻는다. 긍정 쪽의 L2·L7·L3와 제외 쪽의 X1을 각자 읽고 어떤 기록이 유효한지 담당자에게 확인한다.

## 장비 장부의 정정과 버전 재열기

> “녹음기를 반납했다는 답인데, 인수표에는 카메라라고 적혀 있어요. 사본에서 연결을 고치고 어떤 질문에 영향이 가는지 보여 주세요.”

작업실 **반납 장비 연결 정정**에서 **장비 장부의 이전 버전 다시 열기 → 이 연습의 기준 모델 받기**로 옛 파일을 보관한다. 녹음기 반납을 묻고 **B4 검토**를 연다. 주어는 김민서, 관계는 반납, 출처는 E7이다. 창구 인수표 7행에서 ‘카메라 3호’를 확인한 뒤 **연결 정정**에서 대상만 카메라로 바꾸고 그 문장을 사유로 남긴다.

**기존 모델과 후보 비교**에서 녹음기 반납은 참에서 자료 부족으로, 카메라 반납은 명시적 거짓에서 충돌로 바뀐다. E7의 창구 인수표와 E8의 마감 점검표는 같은 시각에 다른 내용을 기록했다. 장비 담당자가 어느 기록을 정정할지 확인할 때까지 두 인용을 함께 인계한다. 녹음기 예약은 참으로 유지된다.

**검토한 버전을 새 파일로 확정**한 뒤 새 탭에서 장비 장부를 고른다. **저장한 장비 모델 JSON 열기**에서 이전 파일과 확정 파일을 차례로 열고 같은 질문 ID를 선택한다. 모델 해시와 파일 이름을 확인할 수 있다. 확정 전에 **후보 취소**를 누르면 현재 기준으로 돌아간다. **인수표 인용 위치 변경** 예시에서는 카메라의 충돌 결론과 인용 문장이 유지되고 E7의 위치만 달라진다.

저장소 루트에서 같은 시연을 재현한다. 마지막 명령은 비교표를 읽고 `confirm` 또는 `cancel`을 입력받는다.

```sh
case_dir=$(mktemp -d)
python3 -B examples/seme/scenarios.py equipment-mismatch > "$case_dir/before.json"
python3 -B skills/seme/scripts/review.py "$case_dir/before.json" inspect B4
python3 -B skills/seme/scripts/review.py "$case_dir/before.json" decide B4 correct --object camera --source E7 --reason '창구 인수표 E7에 반납 장비가 카메라 3호로 적혀 있다.' --out "$case_dir/candidate.json"
python3 -B skills/seme/scripts/compare.py "$case_dir/before.json" "$case_dir/candidate.json" examples/seme/equipment/questions.json review --out "$case_dir/confirmed.json"
```

`skills/seme/scripts/model.py MODEL question examples/seme/equipment/questions.json return-camera`로 보관한 두 모델을 다시 읽는다. 비교 도중 기준이 바뀌면 새 표의 근거 차이까지 읽는다. 확정은 검토한 후보 전체를 새 파일로 저장한다. 나중에 기준에 추가된 변경도 채택하려면 그 기준으로 후보를 다시 만든다.
