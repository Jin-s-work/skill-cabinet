# 다섯 스킬에 적용한 공개 레퍼런스

이 명세는 Ganum의 짝문제 설명, Anmok의 변경 위치, Dint의 표현 선택, Seme의 개체 조회, Parcel의 파일 후보 비교를 다룬다. 공개 스킬에서 입력·출력·실패 조건을 뽑아 현재 구현과 대조하는 데 [reverse-spec](https://github.com/sinedied/agent-skills/blob/c45e5b0b1aa13dc8ae051caf3bf468df7d11e5e4/.agents/skills/reverse-spec/SKILL.md)을 사용했다. 아래 링크는 조사한 버전으로 고정했다.

## Ganum · 어떤 조건이 판정을 바꿨는지 설명하기

두 결과를 같은 기준으로 비교하고 판단의 근거를 제시하는 방식을 참고했다. Ganum에서 기준은 변경 후 선택이 허용 목록에 있는지다. 원본과 짝문제의 첫 답을 받고 나면 두 허용 목록으로 판정을 각각 계산하고, 실제 판정이 바뀌었는지와 그 이유를 반환한다. [Anthropic Skill Creator의 비교 지침](https://github.com/anthropics/skills/blob/3d59511518591fa82e6cfcf0438d68dd5dad3e76/skills/skill-creator/agents/comparator.md)

- 회의 메모에서 ‘할 일 추출’을 쓰기로 했다면 ‘번역’을 더해도 이전 판정이 유지된다. 허용된 ‘할 일 추출’을 빼면 ‘정답 유지’에서 ‘새 오답’으로 바뀐다.
- 두 번째 답을 낸 뒤에만 `pair.effect`가 나타난다. 설명은 학습자가 제출한 예측과 독립적으로 계산한다. 재개할 때도 저장한 최초의 두 이유로 돌아온다.
- 로컬은 `skills/ganum/scripts/personal.py`의 `submit-pair`, 웹은 **내 사례 예측하기 → 짝문제 제출하고 비교하기**로 확인한다.

## Anmok · 처음 달라진 마크업의 위치 찾기

기존 검사기는 두 HTML에서 처음 달라진 이벤트를 보고했다. Impeccable에서 발견 사항을 실제 수정할 위치까지 좁히는 방식을 참고해 원본·수정본 각각의 파일, 행, 열을 추가했다. 같은 태그의 속성이 바뀌었으면 변경된 속성명도 보여 준다. [Impeccable의 화면 감사 지침](https://github.com/pbakaus/impeccable/blob/f19c2d264f320dd0eb5cc54206c835aefd361e3a/skill/reference/audit.md)

- `python3 -B skills/anmok/tests/visual_same.py 원본.html 수정본.html`로 실행한다. 행과 열은 1부터 센다. 한쪽 파일 끝에 대응 이벤트가 없으면 그쪽 위치는 `null`이다.
- 버튼의 `aria-label`을 바꾸면 검사값 1과 실제 태그 위치가 나온다. 같은 HTML 바이트는 0, CSS만 바뀐 파일은 2다. 화면의 글꼴·배치·실제 초점은 브라우저에서 확인한다.

## Dint · 내가 남긴 표현만 다시 읽기

편집한 본문을 다시 읽고 장황한 동사를 점검하는 방식을 한국어 프로젝트 메모에 적용했다. 기존 사실 검사 뒤, 선택한 전체 본문에서 ‘분류를 진행했습니다’처럼 정해진 동작명과 ‘진행하다’가 결합한 경우를 찾는다. [Humanizer의 편집 절차](https://github.com/blader/humanizer/blob/3e5f816b5609c4002aebb69f12c6476fe3347d0a/SKILL.md)

- ‘분류를 진행했습니다’를 원문으로 남기면 그 구절과 ‘분류하다’로 써도 역할과 말투가 맞는지 묻는 질문을 반환한다. C2를 채택해 ‘분류했습니다’가 되면 질문이 사라진다. ‘회의를 진행했습니다’는 이 규칙의 대상 밖이다.
- `voice_notes`의 시작·끝은 선택한 본문의 유니코드 문자 기준 반열린 구간이다. 원문 고정, 검사값, 검증된 본문 복사는 기존 규칙을 따른다. 글쓴이가 직접 말투를 고른다.
- `python3 -B skills/dint/tools/polish.py examples/dint/packet.json --keep`와 같은 명령 끝에 `C2`를 붙인 결과를 비교한다. 작업실에서는 **수정 선택**에서 C2의 원문과 수정문을 바꿔 본다.

## Seme · 개체에서 출발해 원문까지 읽기

관계 하나의 타입과 사례를 읽는 기존 사전에 개체 ID로 주변 연결을 찾는 방식을 보탰다. 작업실에서는 같은 자료집의 **개체별로 읽기**에서 고른다. [Ontology 스킬의 관계 조회 예시](https://github.com/sundial-org/awesome-openclaw-skills/blob/357e18def3dcf403123565d214d0d505aa993555/skills/ontology/SKILL.md)

- `python3 -B skills/seme/scripts/model.py examples/seme/equipment/model.json related recorder`는 녹음기로 들어오는 예약 R-17의 사실 B2와 출처 E1을 돌려준다.
- 주어면 나가는 연결, 대상이면 들어오는 연결, 자기 참조면 한 건으로 표시한다. 확인 전 사실에는 확인 상태를, 확인된 긍정·부정이 함께 있으면 양쪽 원문을 표시한다. 카메라에는 B4/E7과 B5/E8이 함께 있다.
- 등록한 개체에 직접 연결이 없으면 빈 목록, 알 수 없는 ID면 CLI 종료값 2다. 별칭은 기존 `resolve`로 먼저 좁힌다. 모델에 기록된 인용을 보여 주며 실제 원문의 진위는 담당자가 판단한다.

## Parcel · 같은 이름과 같은 내용 구별하기

기존 스캐너는 전체 폴더에 대해 이름과 해시의 중복을 계산했다. 같은 검사를 각 제출 요구사항에 맞는 후보들에 적용하고, 파일을 고르는 위치에서 결과를 읽게 했다. [File Organizer의 중복 검토 절차](https://github.com/ComposioHQ/awesome-claude-skills/blob/044d48b594f060c164f3b20fac9ea01374721bca/file-organizer/SKILL.md)

- 같은 바이트의 `a/report.txt`와 `c/copy.txt`는 ‘내용이 같은 파일’에 묶인다. 다른 바이트의 `b/report.txt`는 `a/report.txt`와 ‘이름이 같고 내용이 다른 후보’에 묶인다. 한 파일은 두 비교에 모두 등장할 수 있다.
- 비교에는 전체 SHA-256을 쓴다. 두 종류의 그룹 모두 사용자 선택을 기다린다. **내 제출 안내와 폴더로 시작하기**에서 `b/report.txt`를 선택하면 ZIP에는 정해진 제출 경로에 그 파일의 바이트만 들어간다. 원본 폴더에서 파일을 이동하거나 삭제하는 기능은 없다.

## 재현

저장소 루트에서 `python3 -B scripts/verify.py`로 다섯 스킬을 검사한다. macOS에서는 Parcel의 숨김 경로 규칙 때문에 보이는 일반 작업 폴더에서 실행한다. Anmok 대조군은 `python3 -B skills/anmok/tests/visual_same.py --controls`, Dint와 Seme 사례는 `python3 -B examples/verify_field.py`로 따로 재현할 수 있다. 웹은 `python3 -B scripts/build_workshop.py --output <빈사이트>/play/skills`로 빌드하고 `python3 -B scripts/check_workshop.py <빈사이트>`로 기존 진입 경로를 검사한다.
