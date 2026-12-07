# Skill Cabinet

[![작업실 빌드와 스킬 테스트](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml/badge.svg)](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml)

Royce의 에이전트 스킬 작업실입니다. 대표 프로젝트 **Whet**은 스킬 설명을 바꾸기 전후에 AI가 어떤 기능을 골랐는지 비교하고, 새로 잘못 처리하게 된 요청을 찾아냅니다.

**[설치 없이 작업실 열기](https://royces.space/play/skills/)** · [예약 사례 바로 보기](https://royces.space/play/skills/whet/neighbor-harm/index.html) · [검증 방법](docs/whet/) · [다섯 가지 스킬](#함께-써-보는-다섯-가지-스킬)

[![Whet 작업실의 실제 화면. 예약 확정과 빈자리 조회가 뒤바뀐 요청에서 설명 변경이 보류된 이유를 보여준다.](docs/workshop-preview.webp)](https://royces.space/play/skills/)

## 대표 프로젝트 · Whet

예약 확정과 빈자리 조회를 담당하는 스킬이 하나씩 있다고 가정해 보세요. 예약 스킬의 설명을 고치자 확정 요청 세 건을 제대로 처리하게 됐습니다. 그런데 **빈자리만 확인해야 할 한 건도 예약 확정으로 넘어갔습니다.** Whet에서 그 요청의 허용 답, 변경 전후 선택, 보류 이유를 함께 확인할 수 있습니다. 공개 예제는 고정 응답을 사용합니다.

| 하고 싶은 일 | Whet에서 볼 수 있는 것 | 직접 열기 |
| --- | --- | --- |
| 스킬 선택 평가 | 같은 선택 변화라도 두 답을 모두 허용한 03번과 요약만 허용한 10번의 판정이 달라집니다. | [선택 비교](https://royces.space/play/skills/cabinet.html#skill/whet) |
| 스킬 설명 개선 | 개발 사례의 실패로 설명 한 줄을 고정하고 독립 검증 12건을 비교합니다. 다른 스킬에 생긴 오답에서 실제 사례로 이동합니다. | [보류](https://royces.space/play/skills/whet/neighbor-harm/index.html) · [제안 가능](https://royces.space/play/skills/whet/both-improve/index.html) |
| 사용 현황과 성능 | 합성 장비 대여 기록에서 기간과 스킬을 골라 호출 성공·실패, 지연과 비용을 확인합니다. 실행에 성공한 호출도 요청에서는 오답일 수 있습니다. | [운영 대시보드](https://royces.space/play/skills/whet/operations/index.html) |
| 스킬 유지·정리 | 비활성화 시 허용 답이 사라지는 요청을 찾고 보호 여부를 확인합니다. 테스트 환경에서 승인 후 적용과 복원을 재현합니다. | [장비 대여의 정리 근거](https://royces.space/play/skills/whet/operations/index.html) |

비교할 모델 설정이 바뀌면 [비교 불가](https://royces.space/play/skills/whet/config-mismatch/index.html), 개발 사례에서 관련 실패를 찾지 못하면 [근거 대기](https://royces.space/play/skills/whet/zero-related/index.html)로 표시합니다. 자기 결과 파일도 브라우저에서 열 수 있습니다. [내 결과 열기](https://royces.space/play/skills/cabinet.html#skill/whet/open)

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
| [HunchRun](skills/hunchrun/SKILL.md) | AI가 만든 기능을 넘겨받을 때, 실행 결과를 먼저 예측하고 실제 판정과 대조합니다. 무엇이 결과를 바꿨는지 내 말로 설명하는 연습을 합니다. | [Whet 사례 예측하기](https://royces.space/play/skills/practice/index.html#skill/hunchrun) |
| [안목 · Anmok](skills/anmok/SKILL.md) | 만드는 서비스의 콘텐츠와 사용 흐름에 맞춰 여러 디자인 시스템의 강점을 골라 씁니다. 한글 글꼴과 여백, 버튼 배치까지 실제 화면으로 옮깁니다. | [서점 화면 써 보기](https://royces.space/play/skills/anmok-reading.html) |
| [Dint](skills/dint/SKILL.md) | 내가 쓴 초안이나 경험 메모에서 딱딱한 표현과 번역투를 덜어냅니다. 내가 한 일과 평소 말투를 살려 자기소개서나 메일을 자연스럽게 다듬습니다. | [원문과 수정문 대조](https://royces.space/play/skills/lab.html?skill=dint) |
| [Seme](skills/seme/SKILL.md) | 팀에서 쓰는 용어와 업무 규칙을 서로 연결해 지식 모델로 만듭니다. 질문하면 어떤 관계와 원문을 근거로 답했는지 따라갈 수 있습니다. | [운영 기록에 질문하기](https://royces.space/play/skills/lab.html?skill=seme) |
| [제출 꾸러미](skills/submission-bundle/SKILL.md) | 제출 안내와 내 폴더를 대조해 빠진 자료와 이름이 겹치는 후보를 찾습니다. 내가 고른 파일만 모아 제출용 폴더나 ZIP을 만듭니다. | [제출 안내 분석하기](https://royces.space/play/skills/lab.html?skill=submission) |

각 링크의 `SKILL.md`에는 에이전트가 이 스킬을 언제 호출하고 무엇을 돌려줘야 하는지 적혀 있습니다. 스킬의 `scripts`, `tools`, `references`는 같은 디렉터리에 둡니다. HunchRun CLI에는 함께 제공한 Whet의 위치를 `--whet-root`로 전달합니다.

## 검증 실행

```sh
python3 -B scripts/verify.py               # 여섯 도구의 핵심 동작
python3 -B scripts/verify.py --whet-tests  # Whet 회귀 테스트 포함
```

일반 폴더에 클론해 실행하세요. 공개 빌드는 브라우저에서 편집한 입력으로 세 Python 스킬을 실행하고, Whet의 네 가지 판정 및 장비 대여 화면을 검사합니다. [GitHub Actions](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml)

개별 명령도 실행할 수 있습니다.

```sh
python3 -B skills/dint/tools/polish.py examples/dint/conservative-packet.json --body-only
python3 -B skills/seme/scripts/model.py examples/seme/model.json ask short eligible spring
python3 -B skills/submission-bundle/scripts/requirements.py propose --input examples/submission/notice.txt
```

**검증 범위.** 예제의 선택·호출·제출물은 합성 데이터입니다. Whet의 실제 모델 성능, 실제 PR 발행, 사람의 독립 검수는 이 실행에서 측정하지 않습니다. Dint는 사람이 쓴 느낌을 수치화하지 않으며 문장을 나누는 편집도 검토 대상으로 남길 수 있습니다. Seme는 입력한 관계로부터 근거를 추적합니다. 모델 작성자가 원문 속 ‘봄’을 ‘가을’로 잘못 연결한 반례는 구조 검사에서도 유효하게 나옵니다. [반례 재현 코드](examples/verify_field.py)

## 소스와 예제

[Whet 구현](projects/whet/whet/) · [검증 방법과 성능 측정](docs/whet/) · [스킬 정의](skills/) · [작업실 화면](gallery/dist/) · [합성 예제](examples/)

공개 브라우저 체험은 입력을 탭에서 처리합니다. Dint·Seme·제출 꾸러미는 첫 실행에 같은 사이트에서 Python 런타임을 내려받습니다. 로컬 서버 방식은 요청을 루프백 서버의 Python CLI로 처리합니다. 정적 사이트는 아래와 같이 별도 폴더에 빌드할 수 있습니다. [빌더](scripts/build_workshop.py) · [Pyodide](https://github.com/pyodide/pyodide/tree/0.27.7)

```sh
python3 -B scripts/build_workshop.py --output .local/site
python3 -m http.server 8765 --bind 127.0.0.1 --directory .local/site
```
