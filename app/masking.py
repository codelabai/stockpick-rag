"""개인정보 마스킹. 색인 전에 지워서 검색·답변 어디에도 원문이 남지 않게 한다. (Day029)"""
from __future__ import annotations

import re

PATTERNS = [
    ("주민등록번호", re.compile(r"\b\d{6}-[1-4]\d{6}\b"), "******-*******"),
    ("계좌번호", re.compile(r"\b\d{3}-\d{2}-\d{6}\b"), "***-**-******"),
    ("휴대전화", re.compile(r"\b01[016789]-\d{3,4}-\d{4}\b"), "010-****-****"),
    ("이메일", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "***@***"),
]


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for name, pat, repl in PATTERNS:
        text, n = pat.subn(repl, text)
        if n:
            counts[name] = n
    return text, counts
