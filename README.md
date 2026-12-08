# Skill Cabinet · Whet

<a href="https://royces.space/play/skills/whet/dashboard.html"><img align="right" width="104" height="104" src="gallery/dist/assets/whet-logo.png" alt="Whet 검증 대시보드 열기"></a>

**Whet은 AI가 요청에 맞는 스킬을 골랐는지 검사하고, 스킬 설명을 바꿔도 되는지 판단할 근거를 보여줍니다.** 빈자리를 조회하는 기능과 예약을 확정하는 기능이 있다면, 빈자리만 물은 요청에서 AI가 어느 쪽을 골랐는지 변경 전후로 비교합니다.

**[검증 대시보드 열기](https://royces.space/play/skills/whet/dashboard.html)** · [Whet 작업실](https://royces.space/play/skills/) · [내 결과 열기](https://royces.space/play/skills/whet-open.html) · [로컬 실행과 검증 방법](docs/whet/) · [함께 써 보는 다섯 가지 스킬](#함께-써-보는-다섯-가지-스킬)

[![Whet 작업실. 빈자리 조회만 허용된 요청에서 변경 후 예약 확정을 선택해 설명 변경을 보류한 사례.](docs/workshop-preview.webp)](https://royces.space/play/skills/)

## 대시보드로 따라 하는 첫 시연

1. **예약 설명을 적용해도 될까요?** [검증 대시보드](https://royces.space/play/skills/whet/dashboard.html)에서 **예약 보류**를 엽니다. `DEC-C7`의 사용자는 빈자리만 물었습니다. 허용된 답은 **빈자리 조회** 하나입니다. 설명을 고치기 전에는 조회를, 고친 뒤에는 **예약 확정**을 골랐습니다. 확정 요청을 놓친 건수는 6건 중 3건에서 0건으로 줄었지만, 이 조회 요청을 새로 틀려 설명 변경을 **보류**했습니다. [예약 사례의 판정 근거](https://royces.space/play/skills/whet/neighbor-harm/index.html)
2. **세 건만 볼 수 있다면 무엇부터 볼까요?** **검사 순서** 탭으로 이동하세요. 여기서는 별도의 작업실 사례 8건을 봅니다. `CAB-04`의 요청은 “글은 그대로 두고 빠진 파일만 찾아 달라”는 것이었습니다. 제출 꾸러미를 고르던 AI가 글을 다듬는 Dint를 골라 새 오답이 됐습니다. **먼저 살펴볼 사례 수**를 기본값 **3건**으로 두면 파일 순서에서는 이 오답이 아직 안 보이고, Dint 사용을 금지한 사례부터 읽는 **금지 경계 우선**에서는 이미 보입니다.
3. **4건 → 8건으로 늘려 보세요.** 4건에서 두 줄의 첫 발견 위치를 읽으면 파일 순서는 **4번째**, 금지 경계 우선은 **1번째**입니다. 8건을 전부 열면 양쪽 모두 같은 `CAB-04` 한 건을 찾습니다. 두 방법은 같은 선택 기록을 사용하며, 달라지는 것은 사람이 오답을 처음 만나는 순서입니다.

두 장면은 각각 고정된 합성 선택 기록을 사용합니다. 검사 순서는 사례에 미리 적힌 금지·허용 조건으로 정합니다.

| 하고 싶은 일 | Whet에서 확인할 근거 |
| --- | --- |
| **스킬 선택 평가** | 요청별 허용 답으로 전후 선택을 채점합니다. 선택은 똑같이 바뀌어도 한 요청은 정답 유지, 다른 요청은 새 오답이 될 수 있습니다. [03번·10번 비교](https://royces.space/play/skills/cabinet.html#skill/whet) |
| **스킬 설명 개선** | 개발 실패로 만든 설명 한 줄의 변경을 고정하고 독립 검증 요청에서 이득과 손실을 봅니다. 선택 변화표에서 사례·회차·실제 문장 차이를 따라갑니다. [개선안 제안 가능 사례](https://royces.space/play/skills/whet/both-improve/index.html) |
| **사용 현황과 성능 확인** | 본문 없이 호출·실패·지연·토큰·추정 비용을 봅니다. 실행 성공률의 분모는 완료 호출입니다. [장비 대여 대시보드](https://royces.space/play/skills/whet/operations/index.html) |
| **유지·정리 판단** | 스킬을 끄면 유일한 허용 답을 잃는 요청과 대체가 남는 요청을 확인합니다. 보호·관측 부족 여부를 검토하고 테스트 승인·적용·복원을 재현합니다. [작업실에서 제거 영향 찾기](https://royces.space/play/skills/#try-whet) |

## 내 결과 읽기

[예제 JSON으로 시작하기](https://royces.space/play/skills/whet-start.html)에서 합성 파일 하나를 내려받은 뒤 [결과 파일 열기](https://royces.space/play/skills/whet-open.html)에서 선택하세요. 파일은 탭 안에서 처리합니다. 프로젝트 요약은 공식 점수와 공통 점수를 각각 분모와 함께 보여 줍니다. 전체 결정 파일은 로컬 원장 미확인 참고 자료로 표시하고, 공개 발췌는 내용이 일치하는 예제 보고서로 연결합니다.

## 내 컴퓨터에서 실행하기

macOS 또는 Linux에서 Git과 Python 3.14로 실행합니다. 합성 예제에는 API 키가 필요하지 않습니다.

```sh
git clone https://github.com/Jin-s-work/skill-cabinet.git
cd skill-cabinet
./projects/whet/whet-skills demo
```

기본 데모의 `exit 1`은 새 오답에 따른 보류입니다. `./projects/whet/whet-skills demo --scenario improved`로 개선 예제의 `exit 0`도 확인할 수 있습니다. 브라우저 체험을 로컬에서 열려면 다음 명령을 실행하세요.

```sh
python3 -B gallery/server.py --port 8765
```

[로컬 작업실 열기](http://127.0.0.1:8765/) · [Whet 실험 재현 가이드](docs/whet/)

## 함께 써 보는 다섯 가지 스킬

스킬 이름을 누르면 내 프로젝트에서 에이전트에게 맡길 수 있는 일을 읽을 수 있습니다. 오른쪽 링크에서는 설치 없이 공개 예제를 직접 실행할 수 있습니다.

| 스킬 | 이럴 때 씁니다 | 작업실에서 해보기 |
| --- | --- | --- |
| [Ganum · 실행 결과 예측 연습](skills/ganum/SKILL.md) | 팀의 요청과 허용하는 기능을 넣고, 변경 전후 선택이 어떤 판정을 받을지 예측합니다. 첫 답을 남기고 허용 기능 하나를 더하거나 빼서 두 판정과 이유를 비교해 보세요. | [내 사례 예측하기](https://royces.space/play/skills/practice/index.html#skill/ganum/personal) |
| [Anmok · 안목](skills/anmok/SKILL.md) | 내 한국어 화면에서 무엇을 먼저 읽고 누를지 정하고, 실제 콘텐츠와 동작을 살린 수정본을 전후로 확인합니다. | [서점 화면 전후 보기](https://royces.space/play/skills/anmok-before-after.html) |
| [Dint](skills/dint/SKILL.md) | 프로젝트 메모로 문항에 맞는 자기소개서 문단을 쓰고, 메일·일반 초안은 작성자의 말투에 맞게 다듬습니다. | [자기소개서 문단 읽기](https://royces.space/play/skills/lab.html?skill=dint) |
| [Seme](skills/seme/SKILL.md) | 팀에서 쓰는 용어와 업무 규칙을 온톨로지로 만듭니다. 질문하면 어떤 관계와 원문을 근거로 답했는지 따라갈 수 있습니다. | [운영 기록에 질문하기](https://royces.space/play/skills/lab.html?skill=seme) |
| [Parcel](skills/parcel/SKILL.md) | 제출 안내와 내 폴더를 대조해 빠진 자료와 이름이 겹치는 후보를 찾습니다. 내가 고른 파일만 모아 제출용 폴더나 ZIP을 만듭니다. | [제출 안내 분석하기](https://royces.space/play/skills/lab.html?skill=parcel) |

각 링크의 `SKILL.md`에는 에이전트가 이 스킬을 언제 호출하고 무엇을 돌려줘야 하는지 적혀 있습니다. 스킬의 `scripts`, `tools`, `references`는 같은 디렉터리에 둡니다.

**내 화면 다듬기.** [안목 설치 ZIP](gallery/dist/anmok.zip)을 풀고 `anmok` 폴더를 로컬 에이전트의 스킬 폴더에 둡니다. Codex에서는 프로젝트의 `.agents/skills/anmok/`, Hermes에서는 프로필의 `skills/anmok/`을 사용합니다. 프로젝트에서 화면 파일과 첫 행동을 지정하세요.

> $anmok 내 수선표.html을 다듬어줘. 손님이 수령 장소를 찾게 해줘. 표 번호와 금액은 지키고 수선표-수정.html로 저장해줘.

로컬 대화에서 수정본이나 diff와 전후 검증 결과를 받습니다. 스크린샷만 건네면 보이는 범위를 리뷰합니다. Hermes의 호출명은 `/anmok`입니다.

**Ganum 한 문제 풀기.** ‘내 사례 예측하기’에서 ‘회의 메모 예시 넣기’를 누르세요. 요청, 허용하는 기능, 변경 전·후 선택 중 원하는 값을 고쳐 시작합니다. 첫 예측과 이유 한 문장을 제출하면 입력 기준 판정과 전후 선택 각각의 허용 여부를 볼 수 있습니다.

**짝문제로 다시 예측하기.** 원본 결과 아래에서 ‘기능 빼기 → 할 일 추출’을 골라 짝문제를 만드세요. 두 번째 예측과 이유를 제출하면 바꾼 기능의 허용 여부와 두 문제의 판정·첫 이유를 함께 볼 수 있습니다. 같은 탭에서 다시 열면 고르던 조건이나 쓰던 답을 이어갑니다. 내 사례와 짝문제는 사용자 연습으로 기록됩니다.

**로컬에서 같은 사례 풀기.** 예측 화면에서 ‘로컬 대화에서 이 사례 열기’를 펼쳐 내용을 Hermes에 붙여 넣으세요. `/ganum 이 회의 메모 사례로 가늠 연습하자`로 시작해도 됩니다. 에이전트가 입력을 확인한 뒤 첫 답을 기다립니다. 내 사례는 웹의 탭 저장소와 로컬의 사례별 파일에 각각 기록합니다. 기존 `#skill/hunchrun` 북마크와 `/hunchrun` 호출도 같은 연습을 엽니다. v4 세션은 기존 파일 경로에서 이어집니다. [로컬 명령과 세션 사용법](skills/ganum/SKILL.md)

저장소 루트에서 웹 견본과 같은 회의 메모를 시작하는 명령입니다. 새 세션은 첫 예측과 이유를 기다립니다.

```sh
python3 -B skills/ganum/scripts/personal.py start --session .local/ganeum/meeting.json \
  --request '회의 메모를 정리해 줘.' --allow '문서 요약' --allow '할 일 추출' \
  --before '문서 요약' --after '할 일 추출'
```

원본의 첫 예측과 이유를 제출한 뒤, 다음 명령으로 ‘할 일 추출’을 뺀 짝문제를 만드세요.

```sh
python3 -B skills/ganum/scripts/personal.py pair --session .local/ganeum/meeting.json --remove '할 일 추출'
```

두 번째 답은 `submit-pair`로 제출합니다. 두 첫 이유와 판정을 다시 보려면 같은 작업 폴더에서 아래 명령을 실행하세요.

```sh
python3 -B skills/ganum/scripts/personal.py resume --session .local/ganeum/meeting.json
```

## 검증 실행

```sh
python3 -B scripts/verify.py               # 여섯 도구의 핵심 동작
python3 -B scripts/verify.py --whet-tests  # Whet 회귀 테스트 포함
```

일반 폴더에 클론해 실행하세요. 공개 빌드는 브라우저에서 편집한 입력으로 세 Python 스킬을 실행하고, Whet의 네 가지 판정 및 장비 대여 화면을 검사합니다. [GitHub Actions](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml)

개별 명령도 실행할 수 있습니다.

```sh
python3 -B skills/dint/tools/polish.py examples/dint/conservative-packet.json --body-only
python3 -B skills/dint/tools/polish.py examples/dint/packet.json --keep C2 --body-only
python3 -B skills/seme/scripts/model.py examples/seme/model.json ask short eligible spring
python3 -B skills/seme/scripts/review.py examples/seme/model.json inspect F4
python3 -B skills/parcel/scripts/requirements.py propose --input examples/submission/notice.txt
```

Dint에서 다음 교정에도 남길 표현은 `tools/pins.py`로 현재 문서에 고정할 수 있습니다. 작업실에서는 ‘이 문서에서 지킬 구절’에 입력하고 문맥을 골라 고정하세요. [로컬 호출과 재지정 방법](skills/dint/SKILL.md#이-문서에서-지킬-구절)

**검증 범위.** 예제의 선택·호출·제출물은 합성 데이터입니다. Whet의 실제 모델 성능, 실제 PR 발행, 사람의 독립 검수는 이 실행에서 측정하지 않습니다. Dint는 사람이 쓴 느낌을 수치화하지 않으며 문장을 나누는 편집도 검토 대상으로 남길 수 있습니다. Seme는 입력한 관계로부터 근거를 추적합니다. 모델 작성자가 원문 속 ‘봄’을 ‘가을’로 잘못 연결한 반례는 구조 검사에서도 유효하게 나옵니다. [반례 재현 코드](examples/verify_field.py)

## 소스와 예제

[Whet 구현](projects/whet/whet/) · [검증 방법과 성능 측정](docs/whet/) · [스킬 정의](skills/) · [작업실 화면](gallery/dist/) · [합성 예제](examples/)

공개 브라우저 체험은 입력을 탭에서 처리합니다. Dint·Seme·Parcel은 첫 실행에 같은 사이트에서 Python 런타임을 내려받습니다. 로컬 서버 방식은 요청을 루프백 서버의 Python CLI로 처리합니다. 정적 사이트는 아래와 같이 별도 폴더에 빌드할 수 있습니다. [빌더](scripts/build_workshop.py) · [Pyodide](https://github.com/pyodide/pyodide/tree/0.27.7)

```sh
python3 -B scripts/build_workshop.py --output .local/site
python3 -m http.server 8765 --bind 127.0.0.1 --directory .local/site
```

### Dint와 Seme의 다음 구현

[프로젝트 자기소개서와 한국어 윤문 · Dint PRD](docs/skills/dint-prd.ko.md)와 [업무 온톨로지 · Seme PRD](docs/skills/seme-prd.ko.md)에 사용자, 실행 예, 인수 기준, 세 단계의 개발 프롬프트가 있습니다. 제출 파일을 모으는 스킬의 호출명은 `$parcel`입니다.
