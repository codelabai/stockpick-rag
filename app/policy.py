"""답변 정책: 투자권유 거부, 근거 부족 거부, 인용 무결성 검사. (Day035, Day005 거버넌스)"""
from __future__ import annotations

import re

from .textutil import bigrams

# 투자권유 준칙 제5조·제7조: 특정 종목 매매 판단·수익 보장 표현 금지
SOLICIT_PATTERNS = [
    r"사도\s*(돼|될까|되나|괜찮)", r"(매수|매도)\s*(해야|할까|하면|타이밍)", r"팔아야", r"(살|팔)까",
    r"사야\s*(해|할까|돼)", r"(오를|떨어질)까", r"추천\s*(해|종목)", r"(수익|원금)\s*보장", r"몰빵",
    r"지금\s*들어가", r"얼마까지\s*(오를|갈)",
]
SOLICIT_RE = re.compile("|".join(SOLICIT_PATTERNS))

CITE_RE = re.compile(r"\[(\d+)\]")


def detect_solicitation(question: str) -> str | None:
    m = SOLICIT_RE.search(question)
    return m.group(0) if m else None


def support_ratio(sentence: str, source: str) -> float:
    """문장의 글자 2-gram 중 출처에 있는 비율. 1.0 에 가까울수록 출처에 근거한 문장이다."""
    s = set(bigrams(CITE_RE.sub("", sentence)))
    if not s:
        return 1.0
    return len(s & set(bigrams(source))) / len(s)


def verify_citations(answer: str, sources: list[str], min_support: float = 0.6) -> list[str]:
    """인용 무결성 검사. 문제 목록을 돌려준다(빈 목록이면 통과).

    - 인용 번호가 실제 출처 범위 안에 있는가
    - 인용을 단 문장이 그 출처 내용으로 뒷받침되는가
    - 사실 문장(글머리표)에 인용이 하나 이상 달려 있는가
    """
    def clip(line: str, n: int = 40) -> str:
        return line if len(line) <= n else line[:n].rstrip() + "…"

    issues = []
    for line in answer.splitlines():
        line = line.strip()
        if not line.startswith("-"):
            continue
        nums = list(dict.fromkeys(int(n) for n in CITE_RE.findall(line)))  # 같은 번호를 두 번 달아도 한 번만 검사·보고
        if not nums:
            issues.append(f"인용 없는 문장: {clip(line)}")
            continue
        for n in nums:
            if not 1 <= n <= len(sources):
                issues.append(f"존재하지 않는 출처 [{n}]")
            elif support_ratio(line, sources[n - 1]) < min_support:
                issues.append(f"출처 [{n}] 로 뒷받침되지 않는 문장: {clip(line)}")
    return issues
