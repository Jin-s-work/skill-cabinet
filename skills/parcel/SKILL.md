---
name: parcel
description: 로컬 제출 안내와 명시 선택을 검토한 계획에 묶어 제출용 사본을 새 폴더 또는 ZIP으로 만든다. 미해결 요구사항·부적합·상위 보류를 우회하지 않으며 송신·실제 접수는 수행하지 않는다.
---

# Parcel · 제출 파일 묶기

“$parcel 공지와 프로젝트 폴더를 대조해서 제출할 파일을 골라 줘.” 안내에서 요구한 항목과 후보 파일을 대조하고, 담당자가 확인한 파일을 새 폴더나 ZIP에 묶는다.

작업실의 **안내와 예시 폴더 받기**를 풀면 `notice.txt`, `project/`, `additions/`가 나온다. 예시의 검색 범위는 `project/`다. 같은 이름의 두 PDF는 상대 경로와 표지를 함께 보여 주고 어느 파일을 넣을지 묻는다. 명단을 보완할 때는 사용자가 지정한 `additions/members.csv`를 프로젝트 사본에 넣고 다시 검색한다. 보완한 파일도 명시적 선택을 거친다.

이 패키지는 Stage2 frozen-r9 해석기, Stage3 frozen-r4 후보 진단기와 Stage4 r2 기반 통합 생성기를 같은 scripts 폴더에 묶은 별도 검토 후보다. 이전 r5/r3 출발 후보의 미인수 상태를 덮지 않으며 이 새 후보도 독립 검토 대기다. 설치·네트워크·송신 없이 지정 안내와 루트만 사용한다. 임의 자연어 전체의 정확성이나 제품 전체 인수를 주장하지 않는다.

패키지 폴더 기준으로 원문 초안→후보 진단→명시 선택을 수행한다.

```sh
python3 -B scripts/requirements.py propose --input /지정/안내.txt
python3 -B scripts/candidates.py scan --root /지정/프로젝트 --requirements /저장/요구사항.json --state /루트밖/새상태.json
python3 -B scripts/candidates.py choose --state /루트밖/상태.json --id req-ID --path 상대/파일.pdf --reason '표지·본문 대조 후 선택'
python3 -B scripts/bundle.py check --state /루트밖/상태.json
python3 -B scripts/bundle.py plan --state /루트밖/상태.json --output /새/목적지
```

CLI 출력 JSON은 사용자가 지정한 새 위치에 저장한다. check/plan은 원본·state를 쓰지 않는다. 상위 미해결 질문/충돌, 필수 누락, 바뀐 선택, 부적합/미확인 후보가 있으면 그대로 보류한다. 정확 단순 팀 조건은 아래의 명시 답과 연결된 질문에 한해서만 해소한다. 선택을 했다거나 검토자가 추정했다는 이유로 이를 해제하지 않는다.

ZIP 이름과 내부 경로를 안내 원문 및 사용자의 별도 입력으로 대조한다. 예를 들어 `꾸러미: ZIP archive.zip; 내부경로: deliverables/`이면 두 값이 모두 정해져 있다. `꾸러미: ZIP archive.zip`이면 경로만, `내부 경로: deliverables/`이면 이름만 묻는다. 두 값 모두 없으면 각각 묻는다. 최상위 배치는 사용자가 명시적으로 선택한다. `꾸러미: FOLDER` 또는 `제출 폴더 바로 아래에 둡니다.`는 폴더 제출 규정이다.

“안내에 ZIP 이름만 빠졌어. `신청자료.zip`으로 묶어줘.”라고 하면 원문 파일을 보존하고 사용자의 값을 계획에 기록한다. 작업실에서는 **ZIP 설정**에서 입력하고 적용한다. CLI에서는 `check` 또는 `plan`에 필요한 옵션을 추가한다.

```sh
python3 -B scripts/bundle.py plan --state /루트밖/상태.json --output /결과/신청자료.zip --zip-name 신청자료.zip
python3 -B scripts/bundle.py plan --state /루트밖/상태.json --output /결과/archive.zip --zip-prefix 자료/최종
```

내부 폴더 없이 담기로 확인한 경우 `--zip-root`를 쓴다. 두 값이 빠졌다면 `--zip-name`과 `--zip-prefix` 또는 `--zip-root`를 함께 사용한다. 원문과 다른 값, 두 줄의 충돌, 해석이 모호한 포장 문구가 있으면 원문의 해당 줄과 인용을 확인한다. 보완값을 바꾸면 새 계획으로 다시 승인한다. 미해결 파일 요구사항과 파일 선택 절차는 그대로 적용한다.

제출 파일명이 빠진 항목은 원본을 고른 뒤 ZIP 안에서 쓸 이름을 묻는다. 예를 들어 “최종/메모.txt를 회고록.txt로 넣어줘”라고 하면 후보 선택은 `최종/메모.txt`로 유지한다. ZIP에 쓸 이름은 `candidates.py scan`의 항목 ID에 연결해 `check`와 `plan`의 `--member-name REQ_ID NAME`으로 전달한다. 서로 다른 항목은 옵션을 반복한다.

```sh
python3 -B scripts/bundle.py plan --state /루트밖/상태.json --output /결과/모음.zip --member-name "$REPORT_ID" '최종 보고서.txt'
```

내부 폴더는 앞의 ZIP 설정과 안내의 항목별 제출 경로를 따른다. 이름에는 파일명과 확장자만 입력한다. 이미 이름이 명시된 항목은 그 이름을 쓴다. 경로가 겹치면 관련된 두 항목의 원문 행을, 확장자가 맞지 않으면 해당 행과 필요한 확장자를 확인한다. 고친 이름으로 계획을 다시 만들고 확인을 받는다.

별도 줄에 적힌 “관찰표 파일명: 북쪽 관찰표.csv”와 “관찰표 파일명: 제비.v2.csv”는 공백과 점까지 포함한 이름이다. 이름 후보가 둘이거나 규정 두 줄이 다르면 원문 행과 내용을 보여주고, 사용자가 확인한 안내로 다시 대조한 뒤 묶는다.


계획에는 원문·요구사항·state·루트·각 원본 해시/식별자·사용자 선택 이유·출력 위치·꾸러미 규정 근거가 있다. 사용자에게 이 계획을 실제로 보여주고 원문·요구·선택·출력을 검토한 확인을 받은 뒤 정확한 plan_sha256로 승인 기록을 만든다. 일반적인 작업 요청을 구체적인 계획 검토 확인으로 대체하지 않는다.

```sh
python3 -B scripts/bundle.py approve --plan /저장/계획.json --hash 계획의SHA256 --reviewer 확인주체 --reason '원문·요구사항·선택·출력 검토 확인'
python3 -B scripts/bundle.py build --plan /저장/계획.json --approval /저장/확인.json
```

approve도 파일을 생성하지 않고 확인 JSON을 stdout으로 반환한다. 명시 build만 새 목적지를 만든다. 입력이나 경로·state가 바뀌면 새 plan과 검토 확인이 필요하다. 기존 목적지와 NFC/NFD·대소문자 이름 충돌은 거부한다. 실패 시 이전 결과를 덮지 않는다. --test-fault는 합성 인수 시험의 오류 주입 전용이며 실제 작업에 사용하지 않는다.

보고서와 확인 기록은 꾸러미 밖에 둔다. 결과가 files_ready여도 접수 완료가 아니며 URL은 별도 폼 작업으로 남는다. 실제 사이트 업로드·메일 발송·접수 확인은 수행하지 않는다. 모호한 안내, PDF 안내(Stage4 현재 제한), 상위 미지원 조건·수량은 중단하고 원문 검토로 돌려보낸다.

r2에서는 출력 멤버 확장자도 원본의 실제 형식 및 요구 형식과 일치해야 한다. 사용자 정정 이력이 있어도 CSV를 .PDF로 내보내지 않는다. 확정 전 오류는 blocked/files_ready=false다. 원자적 확정 뒤 디렉터리 fsync나 비공개 임시 자료 정리가 실패하면 완성 결과를 되돌리지 않고 committed=true/files_ready=true와 warnings를 반환한다. 경고의 private_temp_path가 있으면 그 임시 자료 정리가 남아 있음을 알린다. 같은 목적지에 build를 재시도하여 덮지 말고 기존 결과의 목록·해시를 확인한다. 접수 완료는 여전히 false다.


대표 안내는 변경하지 않는다. propose가 팀 조건 질문을 남기면 다음 명령으로 사용자의 답/이유를 기록한다. 팀 미정은 생성 보류, 개인은 해당 명단만 not_applicable, 팀은 명단 필수다.

```sh
python3 -B scripts/candidates.py team --state /루트밖/상태.json --mode team --reason '사용자가 팀 프로젝트임을 확인'
python3 -B scripts/candidates.py team --state /루트밖/상태.json --mode individual --reason '사용자가 개인 프로젝트임을 확인'
python3 -B scripts/candidates.py team --state /루트밖/상태.json --mode unknown --reason '팀 여부 재확인 필요'
python3 -B scripts/candidates.py rescan --state /루트밖/상태.json
```

생성기는 같은 폴더의 requirements.py로 원문·정정 이력을 재구성한다. 원래 questions/status를 편집하지 않는다. 정확히 지원하는 팀 조건의 requirement ID/원문 근거와 마지막 team 이력을 대조한 `condition_resolutions`를 check/plan에 별도 기록한다. raw_upstream_status는 blocked로 남을 수 있다. 이 별도 해소 기록이 없는 팀 질문, 다른 미해결 질문과 모든 충돌은 계속 생성 금지다. unknown으로 돌아가면 해소 기록도 없어져 다시 차단한다. 수량·필요성·상태를 위조해 통과시키지 않는다. 팀 답은 서명된 신원 증명이 아닌 로컬 사용자 확인 이력이다.

대표 안내의 부족한 CSV는 최초 루트 밖 public-demo/additions에서 사용자가 지정한 합성 사본을 프로젝트에 추가한 뒤 rescan하고 직접 choose한다. PDF 선택은 동일 바이트이면 유지되며 명단도 자동 선택하지 않는다. 파일 결과가 준비되어도 form_pending은 웹 폼 별도 작업이며 업로드·접수 완료가 아니다. JSON 보고서/해시/승인은 결과 폴더나 ZIP 밖에 보관한다.

한 요구사항에 후보가 여러 개면 해당 항목의 `aliases`에서 전체 SHA-256이 같은 경로들을, `same_name_different_content`에서 같은 파일명이지만 내용이 다른 경로들을 먼저 읽는다. 같은 내용도 제출할 경로를 직접 고른다. 같은 이름에 다른 내용이 있으면 표지나 원문을 본 뒤 선택한다.

수량 슬롯은 requirements.py COUNT_PREFIX/COUNT_TAIL_ATOMS의 제한 허용문법이다. 미인식 수식은 quantity_unresolved이며 자연어 완전성을 주장하지 않는다. Stage3는 숨김 조상/심볼릭 링크·정규화 상태/출력 경계를 보수적으로 차단한다. 텍스트는 UTF8 전체·CSV 완전 레코드를 읽지만 의미/정확성 검증은 아니다. 환경의 pdftotext가 없으면 설치하지 않고 명시 보류한다. 큰 단일 CSV 필드/매우 큰 파일의 자원 한계, case-sensitive 볼륨 미실행 대조, FinderInfo-only 독립 시험 공백이 남는다. PDF 안내의 추출과 생성 지원을 구분한다. 생성은 텍스트 안내만 지원한다.

동명 CSV 후보는 각 경로와 미리보기의 헤더·첫 데이터 행을 함께 읽는다. 값이 같거나 잘린 경우 원본을 열어 구분한다. ZIP을 만든 뒤에는 선택 경로 → ZIP 내부 경로와 압축을 푼 파일의 SHA-256을 확인한다. 선택을 바꾸면 새 계획으로 다시 묶는다.
