"""한국어 토큰화 도우미. 형태소 분석기 없이 동작하도록 '어절 + 글자 2-gram' 을 함께 쓴다.

조사 때문에 '한빛반도체의'와 '한빛반도체'가 다른 단어가 되는 문제를 2-gram 이 보완한다.
"""
from __future__ import annotations

import re

WORD_RE = re.compile(r"[가-힣]+|[A-Za-z]+|\d+(?:[.,]\d+)*")
STOP = {"은", "는", "이", "가", "을", "를", "의", "에", "에서", "와", "과", "도", "로", "으로",
        "알려", "알려줘", "줘", "주세요", "뭐야", "무엇", "어떻게", "어때", "대해", "대한", "있어", "있나요", "요"}
JOSA = ("에서", "으로", "에게", "부터", "까지", "은", "는", "이", "가", "을", "를", "의", "에", "와", "과", "도", "로", "요")


def strip_josa(w: str) -> str:
    for j in JOSA:
        if len(w) > len(j) + 1 and w.endswith(j):
            return w[: -len(j)]
    return w


def words(text: str) -> list[str]:
    out = []
    for w in WORD_RE.findall(text.lower()):
        w = strip_josa(w)
        if w not in STOP:
            out.append(w)
    return out


def bigrams(text: str) -> list[str]:
    grams = []
    for w in words(text):
        if re.fullmatch(r"[가-힣]+", w) and len(w) >= 2:
            grams += [w[i:i + 2] for i in range(len(w) - 1)]
    return grams


def tokens(text: str) -> list[str]:
    """BM25·임베딩 공용 토큰: 어절 + 한글 2-gram."""
    return words(text) + [f"#{g}" for g in bigrams(text)]
