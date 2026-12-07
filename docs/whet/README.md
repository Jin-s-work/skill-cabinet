# Whet 실험 재현

같은 예약 도구 두 개에 대해 개발 실패를 분석하고 설명 한 줄을 고정한 다음, 독립 검증에서 누락·과선택·이웃 스킬의 피해를 비교합니다. 제공된 선택과 생성 응답은 합성입니다. 실모델 효과, 독립 사람 검수, 운영 데이터와 실제 변경 PR은 별도의 검증 항목입니다.

## 설명 후보를 채점하기

저장소 루트에서 Python 3.14로 실행합니다. 출력 폴더는 매 실행마다 새 경로를 사용하세요. 아래 두 명령은 같은 설치에서 순서대로 실행합니다. 두 번째 검증은 원장을 읽고 파일이 그대로인지 검사하므로 다른 쓰기 작업과 시간을 분리합니다.

```sh
python3 -B scripts/whet_scenarios.py --decision --out runtime/my-decisions
python3 -B scripts/whet_verify_decisions.py --root . \
  --scenarios runtime/my-decisions/scenarios.json --out runtime/my-check.json
```

첫 명령은 네 번의 실험에 실제 CLI를 호출합니다. 두 번째는 독립적으로 입력 집합에서 분자·분모를 계산하고, 사례 별칭으로 같은 결과를 다시 조회합니다. 각 시나리오의 `report.html`을 열거나 `export.json`의 재실행 명령으로 추적하세요. 공개 웹에 실린 재실행 식별자는 그 자료를 만든 원장에 귀속됩니다. 내 컴퓨터에서는 새 실험의 식별자를 사용합니다.

| 상황 | 기대 판정 | 관찰 내용 |
| --- | --- | --- |
| 대상 누락을 고치면서 이웃에 새 오답 발생 | HOLD · 1 | 확정 누락 3/6 → 0/6. 조회 전용 DEC-C7에서 예약 확정을 선택해 보류 |
| 두 스킬의 경계 개선 | PROPOSAL · 0 | 검증 8/12 → 12/12, 이웃 새 오답 0. 사람의 게시 승인 별도 |
| 개발셋에 대상 실패 없음 | WAITING · 1 | 근거가 없어 후보 생성과 독립 검증 대기 |
| 전후 설정이 다름 | INVALID · 2 | 조건 불일치로 품질 점수 미산정 |

[판정 구현](../../projects/whet/whet/decision.py) · [실험 원장](../../projects/whet/whet/experiment_store.py) · [공개 사례 원행](../../gallery/dist/whet/neighbor-harm/result.json)

## 장비 대여 대시보드 만들기

```sh
python3 -B step6/prepare.py --domain step6/domain-equipment.json
./projects/whet/whet-skills dashboard ci --input "$(cat step6/input-path.txt)" --out step6/output
python3 -B step6/check_domain.py --index step6/local-index.json --export step6/output/export.json
```

`step6/output/report.html`에서 필터를 바꾸고 실행 실패·새 오답·비활성화 손실을 확인할 수 있습니다. 이 예제의 원자료 검사기는 175개 보기에서 1,539번 값을 비교합니다. 수집 실패를 복구할 때는 `./projects/whet/whet-skills execution ingest --help`에서 선택형 영수증 옵션을 확인하세요. 재전송 시 기존 행은 중복 집계되지 않습니다. [수집 코드](../../projects/whet/whet/execution.py) · [수집 회귀 테스트](../../projects/whet/tests/test_ingest_recovery.py)

## 성능 측정

| 로컬 합성 작업 | 변경 전 | 변경 후 | 버전별 반복 |
| --- | ---: | ---: | ---: |
| 1만 이벤트를 새 SQLite에 수집 | 54.40초 | 8.05초 | 2회 |
| 1만 이벤트의 전체 보고서 생성 | 100.92초 | 11.89초 | 3회 |

각 행은 해당 구현 단계의 직전 기준과 비교한 중앙값입니다. 수집은 시도 ID 인덱스를, 보고서는 한 번의 내보내기 안에서 범위별 집계 재사용을 적용했습니다. 수집 DB는 1만 건에서 약 5.3% 커졌습니다. [측정값과 표본 수](benchmarks.json)

## 공개 소스의 범위

[엔진 매니페스트](engine-manifest.json)에서 공개한 실행 코드의 파일별 SHA-256과 기준 개발 ZIP의 지문을 확인할 수 있습니다. 이 배포판은 공개 파일로 별도 제품 지문을 계산합니다. 고정 응답 예제의 원본 선택 기록을 보존하고 새 지문에 연결했습니다. 일반 이용자의 요청 본문·개인 작업 경로·내부 원장은 배포 대상에서 제외합니다.
