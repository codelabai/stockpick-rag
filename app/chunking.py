"""청킹: 제목 경계를 지키는 문장 단위 재귀 분할. (Day028 청킹 전략)

- section 전략(기본): 섹션 경계를 넘지 않고, 문장 단위로 max_chars 까지 모은다.
  각 청크 앞에 '문서 제목 > 섹션 제목' 을 붙여 짧은 청크도 맥락을 잃지 않게 한다.
- fixed 전략(비교용): 글자 수로만 자른다. 문장 중간이 잘리는 문제를 보여 주는 대조군.
"""
from __future__ import annotations

import re

SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text) if s and s.strip()]


def chunk_section(text: str, max_chars: int = 220) -> list[str]:
    chunks, cur = [], ""
    for s in split_sentences(text):
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def chunk_fixed(text: str, size: int = 220) -> list[str]:
    flat = " ".join(text.split())
    return [flat[i:i + size] for i in range(0, len(flat), size)]
