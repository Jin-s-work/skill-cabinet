---
name: submission-bundle
description: 로컬 제출 안내와 명시 선택을 검토한 계획에 묶어 제출용 사본을 새 폴더 또는 ZIP으로 만든다. 미해결 요구사항·부적합·상위 보류를 우회하지 않으며 송신·실제 접수는 수행하지 않는다.
---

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

Stage4는 명시적 단일 꾸러미 규정을 읽는 제한된 문법을 지원한다. 안내의 독립 행이 정확히 `꾸러미: FOLDER` 또는 `꾸러미: ZIP archive.zip; 내부경로: deliverables/` 형태를 지원한다. 원문의 긍정 규정 `제출 폴더 바로 아래에 둡니다.`도 prefix 없는 새 폴더 규정으로 읽고 해당 원문 unit/line/quote를 계획에 남긴다. 예시/역할명령으로 ignored된 행이나 부정 규정에서는 읽지 않는다. 둘 이상의 포장 규정은 보류한다. ZIP 이름과 경로는 예시 값이며 안전한 상대경로로 검사한다. 그 외 규정은 추측하지 않고 거부한다. 출력 파일 이름은 요구사항 및 사용자 정정 이력에 있어야 한다. 폴더 내에는 요청된 파일만, ZIP에는 해당 prefix+출력명만 넣는다. 이 문법은 현재 합성 검증 경로를 위한 제한이며 개인 안내를 임의로 이 형식으로 바꾸어 승인을 얻는 수단이 아니다.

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

수량 슬롯은 requirements.py COUNT_PREFIX/COUNT_TAIL_ATOMS의 제한 허용문법이다. 미인식 수식은 quantity_unresolved이며 자연어 완전성을 주장하지 않는다. Stage3는 숨김 조상/심볼릭 링크·정규화 상태/출력 경계를 보수적으로 차단한다. 텍스트는 UTF8 전체·CSV 완전 레코드를 읽지만 의미/정확성 검증은 아니다. 환경의 pdftotext가 없으면 설치하지 않고 명시 보류한다. 큰 단일 CSV 필드/매우 큰 파일의 자원 한계, case-sensitive 볼륨 미실행 대조, FinderInfo-only 독립 시험 공백이 남는다. PDF 안내의 추출과 생성 지원을 구분한다. 생성은 텍스트 안내만 지원한다.
