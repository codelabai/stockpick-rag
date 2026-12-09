"""임베딩. (Day030 임베딩 모델 비교)

기본값은 API 키 없이 동작하는 '해시 임베딩'이다. 토큰을 해시로 768차원에 흩뿌린 뒤
정규화한다. 의미를 이해하지는 못하지만 글자가 비슷한 문장끼리 가까워져서 실습과 테스트를
결정적으로(항상 같은 결과로) 돌릴 수 있다. 실제 서비스에서는 이 클래스만 바꾸면 된다.
"""
from __future__ import annotations

import hashlib
import math

from .textutil import tokens

# 같은 뜻의 다른 표현을 같은 차원에 모아 '의미 검색' 흉내를 낸다.
SYNONYMS = {
    "전망": "outlook", "예상": "outlook", "추정": "outlook",
    "위험": "risk", "리스크": "risk", "우려": "risk",
    "실적": "earnings", "영업이익": "earnings", "매출": "earnings",
    "배당": "dividend", "배당금": "dividend",
    "증설": "capex", "시설투자": "capex", "투자": "capex",
    "하향": "downgrade", "낮췄": "downgrade",
}


class HashEmbedder:
    name = "hash-768 (mock)"

    def __init__(self, dim: int = 768):
        self.dim = dim

    def _idx(self, tok: str) -> tuple[int, float]:
        h = hashlib.md5(tok.encode("utf-8")).digest()
        return int.from_bytes(h[:4], "little") % self.dim, (1.0 if h[4] % 2 else -1.0)

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        toks = tokens(text)
        for w in list(toks):
            for k, v in SYNONYMS.items():
                if k in w:
                    toks.append(f"@{v}")
        for t in toks:
            i, sign = self._idx(t)
            vec[i] += sign * (0.5 if t.startswith("#") else 1.0)
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
