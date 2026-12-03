# Whet

에이전트의 스킬 설명을 수정했을 때 같은 요청에서 선택이 어떻게 달라지는지 검사하는 Python CLI입니다. 요청별 허용·금지 선택, 설정 일치, 실행 오류를 비교기에 함께 전달합니다.

이 디렉터리에서 실행하세요.

```sh
./whet-skills check --skills skills
./whet-skills demo
./whet-skills demo --scenario improved
./whet-skills --help
```

기본 예제에서 사례 10은 문서 요약만 허용합니다. 할 일 추출을 고르면 새 오답이 생겨 보류(종료 1)입니다. 개선 예제의 사례 03은 두 스킬을 모두 허용해 선택이 바뀌어도 정답을 유지합니다.

| 명령군 | 용도 |
| --- | --- |
| `demo`, `project` | 데모와 프로젝트의 전후 선택 대조, 판정 근거와 공유용 결과 내보내기 |
| `adapter`, `report` | 본문 없이 합성 호출 이벤트 수집, SQLite 집계 및 HTML 보고서 생성 |
| `review`, `synthetic` | 독립 검수 양식, 합성 A/A 안정성과 반복 평가 |
| `--help` | 등록된 전체 명령과 각 명령의 옵션 확인 |

실행 기록, 사람의 제출물, 모델 키는 배포본에 포함하지 않습니다. 이 저장소용 테스트와 다섯 스킬의 사용법은 [작업실 README](../../README.md)에 있습니다.
