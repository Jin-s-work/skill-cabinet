"""Print one synthetic practice model. The source model stays intact."""
import argparse
from copy import deepcopy
import json
from pathlib import Path


def scenario(original, name):
    model = deepcopy(original)
    if name == "f4-fall":
        model["facts"]["F4"]["o"] = "fall"
    elif name == "equipment-mismatch":
        model["facts"]["B4"]["o"] = "recorder"
    elif name == "equipment-locator":
        model["sources"]["E7"]["locator"] = "창구 인수표 개정본 2쪽 7행"
    elif name == "pending":
        model["facts"]["F3"]["confirmed"] = False
    elif name == "locator":
        model["sources"]["L7"]["locator"] = "운영 메모 개정판 2쪽 · L7"
    elif name == "conflict":
        model["sources"]["X1"] = {
            "quote": "추가 기록에서는 짧은 편집본을 봄 청음회 재생 후보에서 제외했다고 명시했다.",
            "locator": "대조 자료 X1", "confirmed": True}
        model["facts"]["N1"] = {
            "s": "short", "p": "eligible", "o": "spring", "value": False,
            "source": "X1", "confirmed": True}
    else:
        raise ValueError("unknown synthetic scenario")
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=["f4-fall", "conflict", "locator", "pending", "equipment-mismatch", "equipment-locator"])
    name = parser.parse_args().name
    directory = Path(__file__).parent
    if name.startswith("equipment-"):
        directory = directory / "equipment"
    base = json.loads((directory / "model.json").read_text(encoding="utf8"))
    print(json.dumps(scenario(base, name), ensure_ascii=False, indent=2))
