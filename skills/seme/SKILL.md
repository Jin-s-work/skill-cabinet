---
name: seme
description: 사람이 설명한 업무 지식을 개념·개체·관계·규칙·출처가 있는 로컬 온톨로지로 만들고, 기존 모델에 질문해 근거를 추적한다. 원문과 어긋난 사실 연결을 검토하고 사유를 남겨 사본에서 정정한다.
---

# Seme · 업무 지식을 온톨로지로

“우리 팀에서는 이렇게 판단해”, “학생·과목·과제의 관계를 정리해”, “같은 단어가 여기서는 뭘 가리켜?” 같은 요청에 사용한다. 처음에는 사용자가 이 모델로 답하고 싶은 질문 하나와, 잘못 연결하기 쉬운 반례 하나를 얻는다.

## 업무 문서에서 시작하기

“$seme 학과 운영 규정으로 누가 어떤 과제를 배정받았는지 설명할 온톨로지를 만들어줘”라고 하면, 먼저 모델이 답해야 할 질문과 잘못 참이 되기 쉬운 이웃 질문을 짝짓는다. ‘나래에게 관찰 일지가 배정됐나?’와 ‘나래가 이미 제출했나?’에는 서로 다른 관계가 필요하다. 사용자에게 문서와 목적이 이미 있으면 바로 후보 모델을 만든다.

용어의 대표명·별칭을 기록하고 **종류(Student), 개체(narae), 방향 있는 관계(enrolled), 규칙**을 구분한다. 기존 ID가 같은 뜻이면 재사용한다. 사실에는 위치·인용을 붙이고, 규칙은 어떤 두 관계로 어떤 결론을 얻는지 예와 반례로 읽어 준다. 사용자가 지정한 새 파일에 v1 모델을 저장하고 구조 및 대표 질문을 실행한다. 결과에는 모델 파일, 재실행할 질문, 근거가 부족한 연결을 함께 건넨다.

관계 사전을 읽을 때는 `python3 -B scripts/model.py examples/campus.json describe enrolled`를 사용한다. 허용 타입과 실제 개체 사이의 연결을 구별하고, 사실·규칙의 확인 상태를 보고 어느 근거를 고칠지 정한다.

“나래가 어떤 기록에 등장하나요?”처럼 개체가 출발점이면 `python3 -B scripts/model.py examples/campus.json related narae`를 사용한다. 작업실의 원문 자료집에서도 ‘개체별로 읽기’로 같은 직접 사실의 방향, 참·거짓, 확인 여부와 인용을 읽는다. 동명이면 먼저 `resolve`로 후보를 보여 주고 ID를 고른다.

## 모델 만들기

1. 사용자가 제공한 설명에서 **개념 종류**, **개별 대상**, **방향 있는 관계**, **규칙**을 추린다. “나래는 학생”과 “나래는 A분반 수강”은 각각 개체의 타입과 개체 간 관계다. 문서 없이 들은 규칙은 사용자에게 되읽어 줄 정확한 문장을 출처로 남긴다.
2. 원문·위치와 안정 ID를 붙여 버전 1 JSON 후보를 만든다. 자료에 없는 연결과 에이전트의 해석은 질문으로 제시한다. 입력으로 명시된 사실과 규칙은 해당 범위에서 반영한다. 추측을 검토하기 전에는 출처·사실·규칙의 confirmed를 false로 놓는다. 명칭·별칭·타입은 검토한 용어만 사전에 넣는다.
3. 요청한 작업 폴더에 새 파일로 저장하고 아래 validate를 실행한다. 기존 파일을 갱신할 때는 바뀌는 관계와 근거를 먼저 보여준다. 직전 버전을 보존해 같은 질문을 구버전에도 할 수 있게 한다. 이 엔진은 한 모델이 한 시점·한 권한 범위를 나타낸다.
4. 새 도메인은 종류·관계·규칙·자료를 새 JSON에 정의한다. 같은 학과라는 사실만으로 특정 과목의 수강이나 과제 제출을 결론 내리지 않는다. 음성·사진을 보지 않았으면 사용자 발언과 확인한 관찰을 구분한다.

## 모델에 묻기

스킬 폴더에서 다음을 실행한다. 현재 작업 위치가 다르면 스크립트와 모델 파일에 실제 경로를 준다.

```sh
python3 -B scripts/model.py examples/campus.json validate
python3 -B scripts/model.py examples/campus.json ask narae assigned journal
python3 -B scripts/model.py examples/museum.json resolve 탱크 --source S0
```

사용자의 단어가 여러 대상을 가리키면 resolve로 후보를 찾는다. 맥락 출처가 실제 대상을 확인해 줄 때만 --source를 주어 좁힌다. query에 쓰는 ID는 존재하는 용어 사전에서 고른다. 복잡한 질문은 지원되는 관계 질문으로 나누고 시도한 범위를 밝힌다.

관계를 따라 읽고 싶은 경우 `ask … --explain`이나 `resolve … --explain`을 실행한다. 답의 각 증명 안에서 사실의 방향·참거짓과 인용, 마지막 규칙과 인용을 순서대로 읽는다. 별칭의 용례를 기록하려면 개체의 선택 필드 `label_sources`에 별칭과 출처 ID를 연결한다. 설명 결과의 `label_evidence`는 이름을 쓰는 근거이며 `evidence`는 문맥으로 뜻을 좁힌 근거다. 관계의 표시 이름은 선택 필드 `predicate_labels`에 둔다.

소리엽서 운영 메모에서는 [‘봄 후보’와 ‘실제 재생’의 실행 예](examples/handoff.ko.md#소리엽서-메모에-질문하기)를 사용한다. 결론·근거·추론 규칙 또는 빠진 연결을 한국어로 짧게 보여 준다. supported에는 참 또는 명시적 거짓이 들어간다. unknown은 판단 자료 부족, conflict는 반대 근거 공존, ambiguous는 표현의 지시 대상이 여럿이라는 뜻이다. 오류 종료 2는 고쳐야 하는 입력이다. 에이전트 설명에서 이 상태를 확정 답으로 바꾸지 않는다.

## 같은 질문 ID로 다시 묻기

저장소 루트에서 `python3 -B skills/seme/scripts/model.py examples/seme/equipment/model.json question examples/seme/equipment/questions.json return-tripod`를 실행한다. 작업실에서 **장비 예약·반납 장부**를 선택하고 같은 ID의 질문을 실행하면 결과에 `question_id`가 표시된다. 소리엽서 원본은 `examples/seme/model.json`과 `examples/seme/questions.json`을 사용한다.

관계 사전에서는 주어·대상 타입을 먼저 읽고, 사실 ID와 실제 개체, 참·거짓 또는 확인 전, 메모 위치·인용을 따라간다. 등록 질문의 `pending_facts`는 같은 연결에 관해 아직 확인할 기록이다. 확정 근거는 `proofs`에 있다. `unknown`에서 확인 전 사실이 있으면 그 기재값과 확인할 위치를 읽어 주고, 기록 자체가 없으면 어떤 자료가 필요한지 알려 준다. `conflict`에서는 같은 시점·대상에 대한 양쪽 원문을 함께 펼친다.

## 파일과 추론 범위

[교육 모델](examples/campus.json)과 [전시 모델](examples/museum.json)이 실행 가능한 작성 예시다. types는 자식 종류와 부모 종류(최상위 null), entities는 ID별 종류와 별칭, predicates는 주어와 목적어 종류다. sources에는 인용·위치·확인 상태와 선택적인 문맥 지시 대상 mentions를 둔다. facts는 s·p·o·value·source·confirmed, rules는 left·right·then·source·confirmed로 구성한다. 두 개의 긍정 직접 사실이 같은 가운데 ID를 공유하면 승인된 방향으로 한 번 결론을 도출한다. 충돌하는 전제에서는 도출하지 않는다. 여러 규칙의 결론을 재귀적으로 연결하는 기능이나 자유문 자동 해석은 후속 범위다. 스크립트의 구조 검사는 원문 진위나 사람이 실제로 확인했는지를 증명하지 않는다.

## 답에서 연결 검토하기

“가을 후보라는 답이 운영 메모와 맞는지 봐줘”라고 하면 사용 중인 모델과 질문을 밝히고 `ask`가 반환한 각 증명의 사실 ID·규칙 ID를 따라간다. 충돌은 참 근거와 거짓 근거를 각각 보여 준다. 명시적 제외는 해당 사실·원문을, 자료 부족은 답에 필요한 기록을, 모호한 별칭은 후보의 이름·ID와 필요한 문맥을 제시한다.

`scripts/review.py MODEL inspect 사실ID`를 실행해 **주어 → 관계 → 대상**, 참·거짓, 출처 ID·위치·인용을 나란히 읽는다. 담당자가 원문과 일치(`confirm`), 연결 정정(`correct`), 검토 보류(`defer`) 중에서 고른 판단과 사유를 기록한다. 정정할 때는 관계 서명에 맞는 ID와 별칭을 보여 주고 확인된 기존 출처를 쓴다. 보류하면 질문 결과는 그대로다.

아래는 저장소 루트에서 합성 모델을 써 보는 예다. 처음 두 명령은 새 작업 폴더와 사본을 준비한다.

```sh
case_dir=$(mktemp -d)
python3 -B examples/seme/scenarios.py f4-fall > "$case_dir/base.json"
python3 -B skills/seme/scripts/model.py "$case_dir/base.json" ask short eligible fall
python3 -B skills/seme/scripts/review.py "$case_dir/base.json" inspect F4
python3 -B skills/seme/scripts/review.py "$case_dir/base.json" decide F4 correct --object spring --source L7 --reason 'L7은 골목이 봄 청음회에 속한다고 명시한다.' --out "$case_dir/reviewed.json"
python3 -B skills/seme/scripts/model.py "$case_dir/reviewed.json" ask short eligible spring
python3 -B skills/seme/scripts/model.py "$case_dir/reviewed.json" ask short eligible fall
python3 -B skills/seme/scripts/review.py "$case_dir/reviewed.json" undo --out "$case_dir/restored.json"
```

설치한 스킬에서도 `scripts/review.py`에 로컬 모델 파일을 건네면 같은 검토가 가능하다. `--out`은 새 파일 경로다. 사본의 `seme_reviews`에 사실 ID, 변경 전후, 인용, 판단 사유와 기준 모델 SHA-256이 남는다. `undo`는 마지막 판단 직전의 모델을 새 파일로 복원한다. 원문 의미의 일치 여부는 담당자가 판단한다.

## 등록 질문으로 버전 비교하기

“정정하면 어떤 답이 달라져?”라고 하면 검토 직전 기준 파일과 수정 후보를 준비한다. 등록 질문은 고정 ID·표시 문구·종류·인자를 가진 JSON 배열이다. 예를 들어 `{"id":"spring","label":"봄 후보인가요?","kind":"ask","args":["short","eligible","spring"]}`을 넣는다. 별칭 질문은 `resolve`와 별칭, 선택적인 문맥 출처 ID를 사용한다. 저장소의 소리엽서 예제는 `examples/seme/questions.json`을 쓴다.

```sh
python3 -B skills/seme/scripts/compare.py "$case_dir/base.json" "$case_dir/reviewed.json" examples/seme/questions.json review --out "$case_dir/version-2.json"
```

각 질문의 기존 답과 후보 답을 읽고 바뀐 상태·값·후보 ID·근거를 알려 준다. 같은 결론에서도 연결된 사실·규칙·출처 ID나 인용의 위치·문구가 달라질 수 있다. 담당자가 확인한 뒤 `confirm`을 입력하면 새 파일이 생기고, `cancel`을 입력하면 기준 파일과 후보만 남는다. 확정 시 기준 파일·후보·질문 묶음을 다시 읽는다. 바뀐 버전이 있으면 **같은 수정 후보 전체**를 현재 기준에 대조한 결과를 보여 주고 다시 선택을 받는다. 기준의 다른 편집도 전후 표에서 확인한다.

대화형 입력을 쓸 수 없으면 같은 세 경로 뒤에 `preview`를 붙여 비교표를 얻고, 담당자가 그 표를 검토한 뒤 `confirm <review_id> --out 새파일`을 호출한다. 종료값 3은 재비교 결과이며 새 파일을 만들지 않는다. 작업실의 **검토 중 사본 저장**은 초안 백업이다. 등록 질문을 비교한 뒤 **검토한 버전을 새 파일로 확정**하면 브라우저에서도 같은 후보를 저장한다.

[후임에게 넘기는 소리엽서 시연](examples/handoff.ko.md)에서 F4 정정 전후의 답, 담당자가 보류할 시점, 사본 취소와 옛 파일 재열기를 따라갈 수 있다.

[장비 장부의 정정과 버전 재열기](examples/handoff.ko.md#장비-장부의-정정과-버전-재열기)는 창구 인수표의 장비 ID 한 곳을 고치는 예시다. 질문 ID `return-recorder`와 `return-camera`의 전후 판정, E7·E8 원문, 인용 위치만 달라진 경우를 확인한다. 작업실에서는 저장한 기준·확정 JSON을 다시 열어 같은 질문을 읽을 수 있다.

새 장부를 작업실에서 읽을 때는 모델과 질문에 실제 원문 파일을 함께 건넨다. 원문 위치는 한 줄에 `위치ID | 원문 전체`로 적고, 모델에는 그 줄에서 그대로 인용한 구절을 둔다. 다음 명령으로 만든 파일을 작업실의 **내 사례 JSON 열기**에서 고른다. 답에서 인용을 열어 같은 ID의 앞뒤 문맥을 읽는다. 줄과 인용이 맞는지는 검사기가 확인하고, 기록의 의미와 사실 여부는 담당자가 판단한다.

```sh
python3 scripts/model.py model.json case questions.json memo.txt --title "내 작업일지" > case.json
```
