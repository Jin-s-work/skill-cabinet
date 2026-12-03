"""Local, per-project equality evidence. Request text exists only in the input stream."""
import hashlib
import hmac
import os
import re
import secrets
import stat

from .catalog import InputError
from .recorded import load

SCHEME = 'hmac-sha256-utf8-v1'
KEY_FILE = '.request-content.key'
HEX = re.compile(r'[0-9a-f]{64}')


def project_key(root, *, allow_create):
    # Called with the project lock held. Publish a new key only after validating stdin.
    path = root / KEY_FILE
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if not allow_create:
            raise InputError('요청 본문 비교 키 없음 · 원래 프로젝트 키 복원 필요') from None
        return secrets.token_bytes(32), True
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise InputError('요청 본문 비교 키 파일 및 접근 권한 확인')
        raw = stream.read(66)
    if not re.fullmatch(b'[0-9a-f]{64}\n', raw):
        raise InputError('요청 본문 비교 키 형식 오류')
    return bytes.fromhex(raw.decode()), False


def observe(root, project_id, rows, stream, *, allow_create):
    from .project import atomic

    if stream.isatty():
        raise InputError('요청 본문은 생성기의 JSONL 표준입력을 파이프로 연결하세요')
    ids = {r['case_id'] for r in rows}
    key, new = project_key(root, allow_create=allow_create)
    tags = {}
    prefix = b'whet/request-content/v1\0' + project_id.encode('ascii') + b'\0'
    for number, line in enumerate(stream, 1):
        where = f'요청 표준입력 {number}행'
        try:
            record = load(line.decode('utf-8'), where)
            if not isinstance(record, dict) or set(record) != {'case_id', 'request'}:
                raise InputError(where + ' · case_id와 request 필요')
            cid, body = record['case_id'], record['request']
            if not isinstance(cid, str) or cid not in ids or cid in tags:
                raise InputError(where + ' · 사례 ID 미등록 또는 중복')
            if not isinstance(body, str) or not body.strip():
                raise InputError(where + ' · 비어 있지 않은 요청 문자열 필요')
            message = prefix + cid.encode('ascii') + b'\0' + body.encode('utf-8')
            tags[cid] = hmac.digest(key, message, 'sha256').hex()
        except UnicodeError:
            raise InputError(where + ' · UTF-8 요청 문자열 필요') from None
    if tags.keys() != ids:
        raise InputError('요청 표준입력 · 이번 사례의 요청 누락')
    if new:
        atomic(root/KEY_FILE, key.hex()+'\n', mode=0o600)
    return dict(scheme=SCHEME, key_id=hashlib.sha256(key).hexdigest(), tags=tags)


def validate_proof(proof, rows):
    def digest(v):
        return isinstance(v,str) and HEX.fullmatch(v)
    if not (isinstance(proof,dict) and set(proof)=={'scheme','key_id','tags'}
            and proof['scheme']==SCHEME and digest(proof['key_id'])
            and isinstance(proof['tags'],dict) and set(proof['tags'])=={r['case_id'] for r in rows}
            and all(digest(tag) for tag in proof['tags'].values())):
        raise InputError('card.json · 요청 본문 비교 근거 형식 오류')
