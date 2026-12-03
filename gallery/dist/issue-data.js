const ISSUE_DEMO = {
  "baseline": {
    "total": 4,
    "before": 2,
    "after": 3,
    "fixed": 2,
    "regressed": 1,
    "forbidden": 0,
    "exit": 1,
    "examples": [
      {
        "id": "T1",
        "before": "issue-route",
        "after": "issue-label",
        "allowed": [
          "issue-label"
        ],
        "category": "고쳐짐",
        "forbidden": false
      },
      {
        "id": "T2",
        "before": "issue-label",
        "after": "issue-route",
        "allowed": [
          "issue-route"
        ],
        "category": "고쳐짐",
        "forbidden": false
      },
      {
        "id": "T3",
        "before": "issue-label",
        "after": "issue-route",
        "allowed": [
          "issue-label",
          "issue-route"
        ],
        "category": "정답 유지",
        "forbidden": false
      },
      {
        "id": "T4",
        "before": "issue-label",
        "after": "issue-route",
        "allowed": [
          "issue-label"
        ],
        "category": "새 오답",
        "forbidden": false
      }
    ]
  },
  "improved": {
    "total": 4,
    "before": 2,
    "after": 4,
    "fixed": 2,
    "regressed": 0,
    "forbidden": 0,
    "exit": 0,
    "examples": [
      {
        "id": "T1",
        "before": "issue-route",
        "after": "issue-label",
        "allowed": [
          "issue-label"
        ],
        "category": "고쳐짐",
        "forbidden": false
      },
      {
        "id": "T2",
        "before": "issue-label",
        "after": "issue-route",
        "allowed": [
          "issue-route"
        ],
        "category": "고쳐짐",
        "forbidden": false
      },
      {
        "id": "T3",
        "before": "issue-label",
        "after": "issue-route",
        "allowed": [
          "issue-label",
          "issue-route"
        ],
        "category": "정답 유지",
        "forbidden": false
      },
      {
        "id": "T4",
        "before": "issue-label",
        "after": "issue-label",
        "allowed": [
          "issue-label"
        ],
        "category": "정답 유지",
        "forbidden": false
      }
    ]
  }
};
