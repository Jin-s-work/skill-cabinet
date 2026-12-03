"""A single front-matter value replacement, preserving all other bytes."""
import json
import re
from .catalog import InputError, header_range, read_skill_bytes


def description_span(raw: bytes) -> tuple[int, int]:
    read_skill_bytes(raw)  # Reject duplicates, malformed fields and empty blocks first.
    begin, end = header_range(raw)
    rows = []
    offset = begin
    for line in raw[begin:end].splitlines(keepends=True):
        rows.append((offset, line))
        offset += len(line)
    for index, (offset, line) in enumerate(rows):
        if not line.startswith(b'description:'):
            continue
        content = line.rstrip(b'\r\n')
        start = offset + len(b'description:')
        while raw[start:start+1] == b' ':
            start += 1
        value = raw[start:offset+len(content)].rstrip(b' \t')
        stop = start + len(value)
        if value in (b'|', b'|-', b'|+', b'>', b'>-', b'>+'):
            for next_offset, next_line in rows[index+1:]:
                stripped = next_line.rstrip(b'\r\n')
                if not stripped.strip():
                    continue  # Interior blanks are included only if content follows.
                if not stripped.startswith(b' '):
                    break
                stop = next_offset + len(stripped)
        elif value.startswith(b'"'):
            text=value.decode('utf-8')
            _,end=json.JSONDecoder().raw_decode(text)
            stop=start+len(text[:end].encode('utf-8'))
        elif value.startswith(b"'"):
            stop=start+re.match(rb"'(?:[^']|'')*'",value).end()
        else:
            comment = re.search(rb'\s+#', value)
            if comment:
                stop = start + comment.start()
        return start, stop
    raise InputError('description value missing')


def replace_description(raw: bytes, proposed: str):
    old_name, old_description = read_skill_bytes(raw)
    if not isinstance(proposed, str) or not proposed.strip() or proposed.strip() == old_description.strip():
        raise InputError('description must change')
    if len(proposed) > 1024 or any(ord(c) < 32 for c in proposed):
        raise InputError('description invalid')
    start, stop = description_span(raw)
    replacement = json.dumps(proposed, ensure_ascii=False).encode('utf-8')
    candidate = raw[:start] + replacement + raw[stop:]
    if read_skill_bytes(candidate) != (old_name, proposed):
        raise InputError('candidate does not reparse as requested')
    return candidate, (start, stop)


def validate_candidate(original: bytes, candidate: bytes, original_mode: int, candidate_mode: int):
    if original_mode != candidate_mode:
        raise InputError('candidate mode changed')
    original_name, _ = read_skill_bytes(original)
    name, description = read_skill_bytes(candidate)
    if name != original_name:
        raise InputError('candidate name changed')
    expected, span = replace_description(original, description)
    if candidate != expected:
        raise InputError('candidate changed bytes outside description value')
    return span
