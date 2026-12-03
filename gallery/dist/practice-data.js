const PUBLIC_PRACTICE = [
  {
    "case_id": "dev-seed-03",
    "request": "결정 요약이나 할 일 표 중 편한 걸 하나 만들어 줘.",
    "before": "doc-summary",
    "after": "action-extract",
    "allowed": [
      "action-extract",
      "doc-summary"
    ],
    "category": "정답 유지"
  },
  {
    "case_id": "dev-seed-10",
    "request": "이 회의 기록 한 장으로 recap 부탁해.",
    "before": "doc-summary",
    "after": "action-extract",
    "allowed": [
      "doc-summary"
    ],
    "category": "새 오답"
  },
  {
    "case_id": "dev-seed-10-practice-copy",
    "request": "이 회의 기록 한 장으로 recap 부탁해.",
    "before": "doc-summary",
    "after": "action-extract",
    "allowed": [
      "action-extract",
      "doc-summary"
    ],
    "category": "정답 유지"
  }
];
