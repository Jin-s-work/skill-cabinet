"""Read the name and description from SKILL.md front matter."""

import json
import re
from pathlib import Path
from textwrap import dedent

SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
KEY = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]*")


class InputError(ValueError):
    """Input cannot be used for a valid comparison or catalog."""


def read_header(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            if stream.readline().rstrip(b"\r\n") != b"---":
                raise InputError(f"{path} · 시작 구분자 누락")
            lines = []
            for line in stream:
                if line.rstrip(b"\r\n") == b"---":
                    return b"".join(lines).decode("utf-8")
                lines.append(line)
    except (OSError, UnicodeError) as exc:
        raise InputError(f"{path} · 헤더 읽기 실패") from exc
    raise InputError(f"{path} · 닫는 구분자 누락")


def scalar(value: str, continuation: list[str]) -> str:
    if value in ("|", "|-", "|+", ">", ">-", ">+"):
        block = dedent("\n".join(continuation)).strip()
        if value.startswith(">"):
            block = re.sub(r"(?<=\S)\n(?=\S)", " ", block)
        return block
    if any(line.strip() for line in continuation):
        raise ValueError("여러 줄은 블록 표기 필요")
    if value.startswith('"'):
        text, stop = json.JSONDecoder().raw_decode(value)
        if value[stop:] and not re.fullmatch(r"\s+#.*", value[stop:]):
            raise ValueError("따옴표 뒤 형식 오류")
    elif value.startswith("'"):
        match = re.match(r"'(?:[^']|'')*'", value)
        if not match or (value[match.end():] and not re.fullmatch(r"\s+#.*", value[match.end():])):
            raise ValueError("작은따옴표 형식 오류")
        text = match.group()[1:-1].replace("''", "'")
    else:
        text = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        if (text.startswith(("#", "[", "{", "|", ">", "&", "*", "!", "@", "`", "%"))
                or re.search(r":(?:\s|$)", text)
                or re.match(r"^[?:-](?:\s|$)", text)
                or text.lower() in {"null", "true", "false", "~"}
                or re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text)):
            raise ValueError("문자열 형식 오류")
    if not text.strip():
        raise ValueError("빈 값")
    return text


def parse_skill_header(header: str, path) -> tuple[str, str]:
    entries = {}
    current = None
    for line in header.splitlines():
        if not line.strip():
            if current is not None:
                entries[current][1].append("")
            continue
        if line.lstrip().startswith("#"):
            if current is not None and line.startswith(" "):
                entries[current][1].append(line)
            continue
        if line.startswith(" ") and current is not None:
            entries[current][1].append(line)
            continue
        key, separator, value = line.partition(":")
        if not separator or not KEY.fullmatch(key) or (value and not value.startswith(" ")):
            raise InputError(f"{path} · 헤더 형식 오류")
        if key in entries:
            raise InputError(f"{path} · 헤더 키 중복 {key}")
        current = key
        entries[key] = value.strip(), []

    values = {}
    for key in ("name", "description"):
        if key not in entries:
            raise InputError(f"{path} · {key} 누락")
        try:
            values[key] = scalar(*entries[key])
        except ValueError as exc:
            raise InputError(f"{path} · {key} 형식 오류") from exc
    name = values["name"]
    if len(name) > 64 or not SKILL_NAME.fullmatch(name):
        raise InputError(f"{path} · name은 소문자·숫자·하이픈, 최대 64자")
    description = values["description"]
    if len(description) > 1024:
        raise InputError(f"{path} · description은 최대 1024자")
    return name, description


def header_range(data: bytes) -> tuple[int, int]:
    lines = data.splitlines(keepends=True)
    if not lines or lines[0].rstrip(b"\r\n") != b"---":
        raise InputError("skill header delimiter missing")
    start = offset = len(lines[0])
    for line in lines[1:]:
        if line.rstrip(b"\r\n") == b"---":
            return start, offset
        offset += len(line)
    raise InputError("skill closing delimiter missing")


def read_skill_bytes(data: bytes) -> tuple[str, str]:
    start, end = header_range(data)
    try:
        return parse_skill_header(data[start:end].decode("utf-8"), "candidate")
    except UnicodeError:
        raise InputError("skill encoding invalid") from None


def read_skill(path: Path) -> tuple[str, str]:
    return parse_skill_header(read_header(path), path)


def read_catalog(root: Path) -> dict[str, str]:
    if not root.is_dir():
        raise InputError(f"{root} · 카탈로그 디렉터리 누락")
    catalog = {}
    paths = {}
    for path in sorted(root.rglob("SKILL.md")):
        name, description = read_skill(path)
        if name in catalog:
            raise InputError(f"스킬 ID 중복 {name} ({paths[name]}, {path})")
        catalog[name] = description
        paths[name] = path
    if not catalog:
        raise InputError(f"{root} · SKILL.md 누락")
    return catalog
