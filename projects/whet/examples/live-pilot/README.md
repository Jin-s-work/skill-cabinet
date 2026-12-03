# 한국어 합성 파일럿 입력

`dev.jsonl`과 `validation.jsonl`은 각각 12행·12개 고유 family다. 작성된 합성 라벨이며 사람 검수는 수행하지 않았다. 정식 봉인에 재사용하지 않는다. 단일 정답, 요약/추출 복수 허용, 카탈로그 밖 NONE, 발송 금지와 요약/추출 경계를 포함한다. 요청을 읽고 가족별 상황을 구분했으며 이름만 치환한 변형은 없다.

제품 디렉터리에서 실행한다. 새 실험마다 새로운 출력 경로를 사용한다.

```sh
LAB=$(mktemp -d)
./whet-skills improve freeze --dev examples/live-pilot/dev.jsonl --validation examples/live-pilot/validation.jsonl --freeze "$LAB/freeze.json"
./whet-skills improve plan --dev examples/live-pilot/dev.jsonl --freeze "$LAB/freeze.json" --skills skills --config examples/live-pilot/mock-config.json --target doc-summary
./whet-skills eval --mode live --action check --dev examples/live-pilot/dev.jsonl --validation examples/live-pilot/validation.jsonl --freeze "$LAB/freeze.json" --skills skills --config examples/live-pilot/mock-config.json --target doc-summary
```

`check`는 데이터 전용 검사로 공급자나 키를 준비하지 않는다. mock-config는 합성 단가 예제이며 유료 실행 설정이나 승인이 아니다. 기존 기본 모델을 변경하지 않는다. 실제 모델의 계정 가용성·단가 유효성은 미확인이다.

생성 역할에는 dev와 freeze 지문만 전달한다. 검증 요청·라벨·결과는 전달하지 않는다. freeze는 검증 입력을 생성 전에 고정하며 재작성하지 않는다. 검증 역할에서만 validation을 읽는다. 생성 후 잘못된 결과만 골라 재측정하지 않는다.

기본 계획은 개발 12 + 후보 생성 최대 1 + 전후 평가 24 = 37회, 재시도 포함 최대 74회다. 견적은 기존 cost/plan을 사용한다. 사용량 기반 추정과 불확정 예약은 ledger에 별도 보존한다. 실제 청구 금액은 이 예제에서 측정하지 않는다.
