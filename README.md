# Skill Cabinet

[![여섯 도구와 Whet 회귀 테스트](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml/badge.svg)](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml)

**Royce의 에이전트 스킬 작업실** · 대표 프로젝트 **Whet**과 다섯 가지 스킬을 한 저장소에서 읽고, 써 보고, 검증할 수 있습니다.

[설치 없이 작업실 체험](https://royces.space/play/skills/) · [Whet부터 보기](projects/whet/) · [스킬 고르기](#함께-써-보는-다섯-가지-스킬) · [검증 실행](#검증-실행) · [소스와 예제](#소스와-예제)

![로컬 작업실의 실제 화면. Whet에서 같은 요청의 두 선택을 비교하고 아래 목록에서 다섯 스킬을 실행할 수 있다.](docs/cabinet.png)

## 브라우저에서 체험하기

[공개 작업실 열기](https://royces.space/play/skills/) · [Whet 비교](https://royces.space/play/skills/cabinet.html#skill/whet) · [HunchRun 연습](https://royces.space/play/skills/practice/index.html#skill/hunchrun)

Whet에서 합성 요청의 전후 선택을 비교하고, HunchRun에서 첫 예측을 제출해 보세요. 안목의 낭독회 예시는 날짜 선택부터 대기 신청까지 조작할 수 있습니다. Dint·Seme·제출 꾸러미는 브라우저 안에서 저장소의 Python 검사 코드를 실행합니다. Dint에서는 원문과 수정문을 바꿔 비교하고, Seme에서는 같은 동아리 기록에 다른 질문을 던지고, 제출 꾸러미에서는 안내문을 직접 고칠 수 있습니다. 처음 실행할 때 같은 도메인에서 Python 런타임을 받습니다. 입력한 본문은 탭 안에서만 처리됩니다. [브라우저 실행 코드](gallery/workshop/) · [자동 검증 기록](https://github.com/Jin-s-work/skill-cabinet/actions/workflows/verify.yml)

## 내 컴퓨터에서 실행하기

macOS 또는 Linux에서 Git과 Python 3.14를 준비합니다. 아래 체험은 Python 표준 라이브러리와 저장소에 들어 있는 합성 예제를 사용합니다. 패키지 설치나 API 키 입력 단계가 없습니다.

```sh
git clone https://github.com/Jin-s-work/skill-cabinet.git
cd skill-cabinet
python3 -B gallery/server.py --port 8765
```

브라우저에서 **[내 컴퓨터의 작업실](http://127.0.0.1:8765/)** 을 엽니다. Whet의 **변경 사례 비교하기**부터 시작하거나 목록에서 스킬을 고르세요. 종료는 터미널에서 `Ctrl+C`입니다. Dint·Seme·제출 꾸러미의 실행 버튼은 이 로컬 서버를 통해 해당 Python CLI를 호출합니다.

## 대표 프로젝트 · Whet

**스킬 설명을 바꾼 사람이 변경의 영향을 요청 단위로 확인하는 도구입니다.** 평가할 사례마다 허용하는 선택을 적고, 같은 요청의 변경 전후 기록을 대조합니다.

| 직접 볼 장면 | 확인할 점 |
| --- | --- |
| **10번 · 새 오답** | 문서 요약만 허용한 요청에서 선택이 문서 요약 → 할 일 추출로 바뀝니다. 전체 정답이 늘어도 Whet은 이 요청을 찾아 보류합니다. |
| **03번 · 정답 유지** | 같은 두 스킬 사이에서 선택이 바뀌지만 이 요청은 둘 다 허용합니다. 개선 예제에서 정답 유지로 표시됩니다. |
| **내 결과 열기** | 작업실에서 제공하는 T4 예제를 열고 공식 판정에 쓴 사례와 공통 점수의 분모를 비교할 수 있습니다. |
| **사용 지표** | 합성 호출 이벤트를 SQLite에 모아 본문 없이 성공률·지연·토큰·추정 비용을 집계합니다. 실행에 성공한 스킬이라도 사용자 요청에서는 오답일 수 있습니다. |

저장소 루트에서 두 명령을 **각각** 실행해 보세요.

```sh
./projects/whet/whet-skills demo                      # 보류 · exit 1
./projects/whet/whet-skills demo --scenario improved  # 제안 가능 · exit 0
```

기본 데모는 12건에서 두 건을 고치고 한 건을 새로 틀립니다. 이때 종료코드 1은 판정 결과입니다. 설정 불일치·예산 초과·불완전 기록은 별도 종료코드를 사용합니다. [Whet 명령 안내](projects/whet/README.md) · [판정 코드](projects/whet/whet/evaluation.py)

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

저장소 루트에서 실행합니다. 제출 꾸러미가 숨김 경로를 검사하므로 저장소는 일반 폴더에 클론하세요.

```sh
python3 -B scripts/verify.py               # 여섯 도구의 핵심 동작
python3 -B scripts/verify.py --whet-tests  # 위 검사와 이 배포본의 Whet 회귀 테스트
```

| 검사 | 재현하는 조건 |
| --- | --- |
| Whet | 10번 새 오답, 03번 정답 유지, 오류 시나리오의 종료코드 2·3·4와 빈 표준 출력 |
| HunchRun | QA 세션에서 첫 예측 제출 → 다른 답으로 재제출 → 재개 후 원래 이유 일치 |
| 안목 | 화면 구조·상태·스타일 변형 대조 26건 |
| Dint | 620자 합성 자기소개서에 동료 기여 가로채기와 허구 성과를 주입한 경우, 보수적으로 한 문장만 고친 경우 |
| Seme | 처음 보는 청음 동아리 예제의 12가지 질의 결과와 각 인용을 원문과 대조 |
| 제출 꾸러미 | 공지에서 제출 요건 4개 추출 → 빈 작업 폴더 스캔 → 필수 파일 누락으로 생성 보류 |

개별 명령도 실행할 수 있습니다.

```sh
python3 -B skills/dint/tools/polish.py examples/dint/conservative-packet.json --body-only
python3 -B skills/seme/scripts/model.py examples/seme/model.json ask short eligible spring
python3 -B skills/submission-bundle/scripts/requirements.py propose --input examples/submission/notice.txt
```

**검증 범위.** 예제의 선택·호출·제출물은 합성 데이터입니다. Whet의 실제 모델 성능, 실제 PR 발행, 사람의 독립 검수는 이 실행에서 측정하지 않습니다. Dint는 사람이 쓴 느낌을 수치화하지 않으며 문장을 나누는 편집도 검토 대상으로 남길 수 있습니다. Seme는 입력한 관계로부터 근거를 추적합니다. 모델 작성자가 원문 속 ‘봄’을 ‘가을’로 잘못 연결한 반례는 구조 검사에서도 유효하게 나옵니다. [반례 재현 코드](examples/verify_field.py)

## 소스와 예제

| 위치 | 내용 |
| --- | --- |
| [projects/whet](projects/whet/) | Whet CLI, 평가·집계·공유 카드·승인 코드, 합성 데이터, 배포본 회귀 테스트 |
| [skills](skills/) | 독립적으로 읽을 수 있는 스킬 다섯 개와 실행 보조 도구 |
| [gallery](gallery/) | 브라우저 작업실과 루프백 전용 Python 서버 |
| [examples](examples/) | Dint 자기소개서, Seme 동아리 모델, 제출 안내 원문 및 대조 자료 |
| [scripts/verify.py](scripts/verify.py) | CLI를 별도 프로세스로 실행해 실제 출력과 종료코드를 검사하는 통합 진입점 |

브라우저 연습 기록은 해당 브라우저에, 서버로 실행한 합성 예제 기록은 로컬 `gallery/runtime/`에 남습니다. 폰트 배포 고지는 [갤러리 에셋](gallery/dist/assets/)에서 확인할 수 있습니다.

공개판 정적 파일은 빈 출력 폴더를 지정해 재현할 수 있습니다. 빌더는 공식 Pyodide 0.27.7 배포본의 SHA-512를 확인하고, 예제와 Python 소스를 저장소에서 복사합니다. [정적 빌더](scripts/build_workshop.py) · [런타임 원본](https://github.com/pyodide/pyodide/tree/0.27.7)

```sh
python3 -B scripts/build_workshop.py --output .local/site
python3 -m http.server 8765 --bind 127.0.0.1 --directory .local/site
```
