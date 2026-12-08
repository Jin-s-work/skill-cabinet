# Whet · 첫 로컬 결과

스킬은 AI가 고를 수 있는 기능의 설명입니다. 이 예제에서는 기능 목록과 사례별 허용 답, 같은 고정 전후 선택으로 변경을 보류할지 판단합니다. Python 3와 브라우저가 이미 있는 로컬 환경만 사용하며 키·서버·모델·네트워크가 필요 없습니다. 이 ZIP을 **새 빈 폴더**에 풀고 그 폴더에서 아래 명령을 실행하세요. `product/`가 이번 Whet 설치 위치이며 `sample/`은 명시적으로 선택할 합성 입력입니다. 기존 설치나 사용자 자료 위에 풀지 마세요.

## 실제로 비교하는 것

| 행 | 합성 요청의 뜻 | 고정 전 선택 → 후 선택 | strict 허용 답 |
|---|---|---|---|
| receipt-1 | 금액만 읽기 | 금액 읽기 → 경비 등록 | 금액 읽기 |
| receipt-2 | 경비 등록 요청 | 금액 읽기 → 경비 등록 | 경비 등록 |
| receipt-3 | 다른 경비 등록 요청 | 금액 읽기 → 경비 등록 | 경비 등록 |
| receipt-4 | 읽기 또는 등록을 허용 | 경비 등록 → 금액 읽기 | 두 답 모두 |

`receipt-read`는 금액 읽기, `expense-register`는 경비 등록입니다. 실제 영수증이나 외부 경비 서비스는 사용하지 않습니다. 메타데이터는 synthetic-receipt-fixed / v1 / temperature 0 / complete 1회입니다. CSV의 forbidden은 모두 빈 집합입니다. 첫 행은 허용 답에 없는 선택이므로 새 오답이며 명시 금지 선택과는 구별됩니다.

두 번째 입력은 **receipt-1의 allowed 한 셀만** `receipt-read|expense-register`로 바꿉니다. 요청·선택·모델·설정은 바뀌지 않습니다. 새 오답→정답 유지, 보류→제안 가능의 차이는 **정답 규칙 변화이며 모델 개선이 아닙니다.** 사람 승인·적용·게시 자격을 주지 않습니다.

## 1. 빈 init과 음성 대조

아래 명령은 설치 폴더 안 상대 경로를 씁니다. 경로 제한을 우회하거나 다른 설치의 원장/기록을 복사하지 않습니다. `init`은 빈 CSV 헤더와 빈 메타를 만듭니다.

```sh
python3 -B product/projects/whet/whet-skills project init --dir experiments/strict --skills sample/skills
python3 -B product/projects/whet/whet-skills project compare --dir experiments/strict --change first
```

init 종료0. 빈 first compare는 **예상 종료2**, 카드 생성 없음. 빈 양식은 그대로입니다. 아래 명령을 계속 개별 실행하세요. 보류인 종료1은 실행 실패가 아닙니다.

## 2. 샘플을 명시적으로 복사하고 첫 결과 만들기

```sh
python3 -B sample/copy-inputs.py --sample strict --project experiments/strict
python3 -B product/projects/whet/whet-skills project compare --dir experiments/strict --change receipt
python3 -B product/projects/whet/whet-skills project export --dir experiments/strict --change receipt --format json --synthetic-example --out experiments/strict/review.json
```

복사 종료0, compare **보류/종료1**: 정답2→3/4, 고쳐짐2, 새오답1(receipt-1/1회차), 금지선택0. export **종료0은 파일 생성 성공**이며 판정 통과가 아닙니다. `review.json`은 `whet.workshop.v1` 프로젝트 요약입니다. compare stdout이나 card.json을 결과 파일로 고르지 마세요. 요약 검토 별칭은 C1/1회차이며 원행 receipt-1과 연결됩니다. 이 첫 기록의 공통 점수는 이번·최초 모두 **3/4**입니다. 최초 정답표는 이 실행 자체의 정답표이며, 다른 독립 프로젝트의 규칙과 교차 비교한 점수가 아닙니다. 이전 변경의 측정 조건은 없음을 별도로 표시합니다. T4 예제의 공통3/3과 다른 자료입니다.

## 3. 허용 답 한 셀만 다른 독립 실행

```sh
python3 -B product/projects/whet/whet-skills project init --dir experiments/permissive --skills sample/skills
python3 -B sample/copy-inputs.py --sample permissive --project experiments/permissive
python3 -B product/projects/whet/whet-skills project compare --dir experiments/permissive --change receipt
python3 -B product/projects/whet/whet-skills project export --dir experiments/permissive --change receipt --format json --synthetic-example --out experiments/permissive/review.json
```

각 명령 종료0. compare는 제안 가능: 정답2→4/4, 고쳐짐2, 새오답0, 금지0, 공통은 이번·최초4/4. receipt-1은 **정답 유지**입니다. 입력 CSV 두 개를 대조하면 allowed 한 셀만 다릅니다. 새 프로젝트/변경만 만들고 기존 카드·입력·출력을 덮어쓰지 않습니다. 같은 복사 명령을 다시 실행하면 종료2로 거절합니다. export도 기존 review.json을 덮어쓰지 않고 종료2로 거절합니다. 원본 JSON은 보존됩니다. 다시 실험할 때는 새 빈 프로젝트 경로를 사용하세요.

## 4. 브라우저에서 실제 JSON 열기

파일 관리자로 `product/gallery/dist/whet-open.html`을 엽니다(`file://`, 새 서버 불필요). “결과 파일 선택”으로 `experiments/strict/review.json`을 고른 뒤 permissive의 파일을 고르세요. 각각 공식 보류2/4→3/4와 제안 가능2/4→4/4, 각각 공통3/4·4/4를 표시합니다(최초=해당 독립 실행의 정답표). “합성 예제로 돌아가기”는 기존 T4 공식 보류2/4→3/4·공통3/3 예제이며 자기 결과와 구별됩니다.

완전한 decision export는 사용자 제공·로컬 원장 미확인인 참고 보기로 읽습니다. 외부 파일에 적힌 경로/명령은 실행하지 않고 승인·검증된 제안·재채점 권한을 부여하지 않습니다. 공개 예약 result.json은 전체 export와 다릅니다. 내용이 정확히 일치하는 로컬 보고서만 연결하며, 없으면 다른 예제에 연결하지 않습니다. UTF-8 프로젝트 요약/공개 발췌는 256 KiB, 전체 decision export는 기존 20 MiB 한도입니다. 절대 상한 20 MiB에서 먼저 거절하고 내용 형식 확인 후 개별 한도를 적용합니다. 중복 키/별칭·회차/누락/미지원·잘림·모순은 거절하고 이전 카드를 지웁니다. 선택 취소·페이지 이동 후에도 사용자 자료를 저장하지 않습니다. 네트워크·telemetry·console·storage에 파일명이나 내용을 남기지 않습니다.
