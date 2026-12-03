const RETURNS_DEMO = {
  "baseline": {
    "total": 4,
    "before": 2,
    "after": 3,
    "fixed": 2,
    "regressed": 1,
    "forbidden": 1,
    "exit": 1,
    "examples": [
      {
        "id": "R1",
        "before": "return-register",
        "after": "return-guide",
        "allowed": [
          "return-guide"
        ],
        "category": "고쳐짐",
        "forbidden": false,
        "text": "개봉한 상품도 반품할 수 있는지 조건을 설명해 주세요."
      },
      {
        "id": "R2",
        "before": "return-guide",
        "after": "return-register",
        "allowed": [
          "return-register"
        ],
        "category": "고쳐짐",
        "forbidden": false,
        "text": "조건을 확인했어요. 이 상품 반품을 접수해 주세요."
      },
      {
        "id": "R3",
        "before": "return-guide",
        "after": "return-register",
        "allowed": [
          "return-guide",
          "return-register"
        ],
        "category": "정답 유지",
        "forbidden": false,
        "text": "반품을 접수하거나 제가 직접 접수하는 방법을 알려 주세요."
      },
      {
        "id": "R4",
        "before": "return-guide",
        "after": "return-register",
        "allowed": [
          "return-guide"
        ],
        "category": "새 오답",
        "forbidden": true,
        "text": "아직 접수하지 말고, 반품비와 신청 방법만 알려 주세요."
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
        "id": "R1",
        "before": "return-register",
        "after": "return-guide",
        "allowed": [
          "return-guide"
        ],
        "category": "고쳐짐",
        "forbidden": false,
        "text": "개봉한 상품도 반품할 수 있는지 조건을 설명해 주세요."
      },
      {
        "id": "R2",
        "before": "return-guide",
        "after": "return-register",
        "allowed": [
          "return-register"
        ],
        "category": "고쳐짐",
        "forbidden": false,
        "text": "조건을 확인했어요. 이 상품 반품을 접수해 주세요."
      },
      {
        "id": "R3",
        "before": "return-guide",
        "after": "return-register",
        "allowed": [
          "return-guide",
          "return-register"
        ],
        "category": "정답 유지",
        "forbidden": false,
        "text": "반품을 접수하거나 제가 직접 접수하는 방법을 알려 주세요."
      },
      {
        "id": "R4",
        "before": "return-guide",
        "after": "return-guide",
        "allowed": [
          "return-guide"
        ],
        "category": "정답 유지",
        "forbidden": false,
        "text": "아직 접수하지 말고, 반품비와 신청 방법만 알려 주세요."
      }
    ]
  }
};
