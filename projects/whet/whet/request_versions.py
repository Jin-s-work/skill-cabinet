"""Match recorded selections using the author's optional per-case request version."""
from dataclasses import dataclass


@dataclass(frozen=True)
class VersionDifference:
    case_id: str
    round_number: int
    old: str
    new: str

    reason: str


@dataclass
class RequestMatch:
    common: list[tuple[str, int]]
    differences: list[VersionDifference]
    legacy_count: int
    unobserved_count: int

    def notices(self, reference):
        notices = []
        for reason in ('버전 동일·본문 변경', '버전 미기록·본문 변경', '요청 변경', '요청 버전 확인 불가', '요청 본문 확인 불가'):
            items = [d for d in self.differences if d.reason == reason]
            if items:
                d = items[0]
                version = (d.old or '미기록') if d.old == d.new else f"{d.old or '미기록'} → {d.new or '미기록'}"
                sample = f'{d.case_id} ({version})'
                extra = f' 외 {len(items)-1}건' if len(items) > 1 else ''
                notices.append(f'{reference} 대비 {reason} · {sample}{extra} · 공통 비교 제외')
        return notices

    def detail(self, reference):
        if not self.differences:
            return []
        lines = ['', f'{reference} 대비 요청 변경 또는 근거 부족으로 공통 비교에서 제외한 사례',
                 f'| 사례·회차 | {reference} 요청 버전 | 이번 요청 버전 | 제외 이유 |',
                 '| --- | --- | --- | --- |']
        for d in self.differences:
            lines.append(f"| {d.case_id} · {d.round_number} | {d.old or '미기록'} | {d.new or '미기록'} | {d.reason} |")
        return lines


def match_requests(reference, current, shared_keys):
    """The optional proofs cover every row of their own completed observation."""
    old = {r['case_id']: r.get('request_version', '') for r in reference['rows']}
    new = {r['case_id']: r.get('request_version', '') for r in current['rows']}
    left, right = reference.get('request_proof'), current.get('request_proof')
    common, differences = [], []
    legacy_count = unobserved_count = 0
    for case_id, number in sorted(shared_keys):
        a, b = old[case_id], new[case_id]
        if a != b:
            reason = '요청 변경' if a and b else '요청 버전 확인 불가'
        elif left is None and right is None:
            reason = None
            unobserved_count += 1
            legacy_count += not a
        elif left is None or right is None or left['key_id'] != right['key_id']:
            reason = '요청 본문 확인 불가'
        elif left['tags'][case_id] != right['tags'][case_id]:
            reason = '버전 동일·본문 변경' if a else '버전 미기록·본문 변경'
        else:
            reason = None
        if reason is None:
            common.append((case_id, number))
        else:
            differences.append(VersionDifference(case_id, number, a, b, reason))
    return RequestMatch(common, differences, legacy_count, unobserved_count)
