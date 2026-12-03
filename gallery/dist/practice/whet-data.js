const WHET_DEMO = {
  "baseline": {
    "before": 10,
    "after": 11,
    "total": 12,
    "exit": 1,
    "fixed": 2,
    "regressed": 1,
    "examples": [
      {
        "id": "03",
        "text": "결정 요약이나 할 일 표 중 편한 걸 하나 만들어 줘.",
        "before": "doc-summary",
        "after": "action-extract",
        "allowed": [
          "action-extract",
          "doc-summary"
        ],
        "category": "정답 유지"
      },
      {
        "id": "10",
        "text": "이 회의 기록 한 장으로 recap 부탁해.",
        "before": "doc-summary",
        "after": "action-extract",
        "allowed": [
          "doc-summary"
        ],
        "category": "새 오답"
      }
    ]
  },
  "improved": {
    "before": 10,
    "after": 12,
    "total": 12,
    "exit": 0,
    "fixed": 2,
    "regressed": 0,
    "examples": [
      {
        "id": "03",
        "text": "결정 요약이나 할 일 표 중 편한 걸 하나 만들어 줘.",
        "before": "doc-summary",
        "after": "action-extract",
        "allowed": [
          "action-extract",
          "doc-summary"
        ],
        "category": "정답 유지"
      },
      {
        "id": "10",
        "text": "이 회의 기록 한 장으로 recap 부탁해.",
        "before": "doc-summary",
        "after": "doc-summary",
        "allowed": [
          "doc-summary"
        ],
        "category": "정답 유지"
      }
    ]
  }
};
