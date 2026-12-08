"""Document-scoped anchors in Python Unicode code points, stored in the edit packet."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def records(packet):
    items = packet.get("pins", [])
    if not isinstance(items, list):
        raise ValueError("고정 목록 형식을 확인하세요.")
    seen = set()
    for pin in items:
        if (not isinstance(pin, dict) or not isinstance(pin.get("id"), str)
                or not pin["id"] or pin["id"] in seen
                or not isinstance(pin.get("text"), str) or not pin["text"].strip()):
            raise ValueError("고정 ID와 원문 구절을 확인하세요.")
        seen.add(pin["id"])
    return items


def context(draft, start, end):
    return {"left": draft[max(0, start - 24):start], "right": draft[end:end + 24]}


def occurrences(draft, text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("고정할 구절을 입력하세요.")
    matches = []
    start = draft.find(text)
    while start != -1:
        end = start + len(text)
        matches.append({"start": start, "end": end, **context(draft, start, end)})
        start = draft.find(text, start + 1)
    return matches


def inspect_pins(packet):
    draft = packet["draft"]
    draft_hash = digest(draft)
    view = []
    conflicts = {}
    for pin in records(packet):
        start, end = pin.get("start"), pin.get("end")
        valid = (pin.get("draft_sha256") == draft_hash
                 and type(start) is int and type(end) is int
                 and 0 <= start < end <= len(draft) and draft[start:end] == pin["text"])
        view.append({**pin, "status": "fixed" if valid else "reselect"})
        if valid:
            for change in packet["changes"]:
                a, b = (change["position"][key] for key in ("draft_start", "draft_end"))
                # An insertion exactly at either edge leaves the literal intact.
                if (a < b and a < end and start < b) or (a == b and start < a < end):
                    conflicts.setdefault(change["id"], []).append(pin["id"])
    return {"pins": view, "conflicts": conflicts}


def default_ids(packet):
    known = {c["id"] for c in packet["changes"]}
    ids = packet.get("selected_change_ids", [c["id"] for c in packet["changes"] if c.get("state") != "reverted"])
    if not isinstance(ids, list) or len(ids) != len(set(ids)) or not set(ids) <= known:
        raise ValueError("선택한 변경 ID를 확인하세요.")
    return ids


def choice_keys(packet):
    """Match a unique edit across revisions. Repeated literals also need the same draft and position."""
    draft = packet["draft"]
    stamp = digest(draft)
    keys = {}
    for change in packet["changes"]:
        before = change["before"]
        start = change["position"]["draft_start"]
        identity = [before, change["after"]]
        if not before or draft.find(before) != start or draft.find(before, start + 1) != -1:
            identity.extend([stamp, start, change["id"]])
        keys[change["id"]] = digest(json.dumps(identity, ensure_ascii=False))
    return keys


def restore_choices(packet, memory):
    active = default_ids(packet)
    return [cid for cid, key in choice_keys(packet).items() if memory.get(key, cid in active)]


def edit_pins(packet, action, *, text=None, start=None, pin_id=None):
    items = records(packet)
    draft = packet["draft"]
    if action == "find":
        return {"matches": occurrences(draft, text)}
    if action in ("release", "rebind"):
        previous = next((p for p in items if p["id"] == pin_id), None)
        if previous is None:
            raise ValueError("해당 문서에서 고정 ID를 찾을 수 없습니다.")
        if action == "release":
            return {"pins": [p for p in items if p["id"] != pin_id]}
        text = previous["text"]
    elif action != "add":
        raise ValueError("지원하지 않는 고정 동작입니다.")
    matches = occurrences(draft, text)
    if not matches:
        raise ValueError("현재 초안에 이 구절이 없습니다.")
    if start is None and len(matches) == 1:
        start = matches[0]["start"]
    if start is None:
        return {"matches": matches, "needs_choice": True}
    if type(start) is not int or not any(m["start"] == start for m in matches):
        raise ValueError("선택한 위치의 원문이 다릅니다. 현재 초안에서 다시 지정하세요.")
    stamp = digest(draft)
    for pin in items:
        if (pin.get("draft_sha256") == stamp and pin.get("start") == start and pin["text"] == text
                and pin["id"] != pin_id):
            raise ValueError("이 위치의 구절은 이미 고정했습니다.")
    if action == "add":
        ids = {p["id"] for p in items}
        pin_id = next(f"P{i}" for i in range(1, len(ids) + 2) if f"P{i}" not in ids)
    bound = {"id": pin_id, "start": start, "end": start + len(text), "text": text, "draft_sha256": stamp}
    if action == "add":
        return {"pins": [*items, bound]}
    return {"pins": [bound if p["id"] == pin_id else p for p in items]}


def write_new_packet(destination, packet):
    # Publish a complete file atomically; an existing destination is never overwritten.
    temp = tempfile.NamedTemporaryFile(dir=destination.parent, mode="w", encoding="utf-8", delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            json.dump(packet, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        os.link(temp_path, destination)
    finally:
        temp_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("find").add_argument("text")
    for name in ("add", "rebind", "release", "carry"):
        cmd = commands.add_parser(name)
        if name == "add":
            cmd.add_argument("text")
        elif name == "carry":
            cmd.add_argument("previous", type=Path, help="previous packet of this document")
        else:
            cmd.add_argument("pin_id")
        if name in ("add", "rebind"):
            cmd.add_argument("--start", type=int)
        if name != "carry":
            cmd.add_argument("--keep", nargs="*", metavar="ID", help="current review selection")
        cmd.add_argument("--output", type=Path, required=True, help="new packet file")
    args = parser.parse_args()
    try:
        packet = json.loads(args.packet.read_text(encoding="utf-8"))
        if args.action == "carry":
            if records(packet):
                raise ValueError("새 패킷에 이미 고정 목록이 있습니다.")
            previous = json.loads(args.previous.read_text(encoding="utf-8"))
            result = {"pins": records(previous)}
        else:
            result = edit_pins(packet, args.action, text=getattr(args, "text", None),
                               start=getattr(args, "start", None), pin_id=getattr(args, "pin_id", None))
        if "pins" in result:
            updated = {**packet, "pins": result["pins"]}
            result = inspect_pins(updated)
            if args.action == "carry":
                old = set(default_ids(previous)) - inspect_pins(previous)["conflicts"].keys()
                memory = {key: cid in old for cid, key in choice_keys(previous).items()}
                keep = restore_choices(packet, memory)
            else:
                keep = default_ids(packet) if args.keep is None else args.keep
                known = {c["id"] for c in packet["changes"]}
                if not isinstance(keep, list) or len(keep) != len(set(keep)) or not set(keep) <= known:
                    raise ValueError("선택한 변경 ID를 확인하세요.")
                current_blocks = inspect_pins(packet)["conflicts"]
                keep = [cid for cid in keep if cid not in current_blocks]
            updated["selected_change_ids"] = [cid for cid in keep if cid not in result["conflicts"]]
            write_new_packet(args.output, updated)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get("needs_choice") else 0
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        print(json.dumps({"exit": 2, "unknown": [str(error)]}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
