"""하이브리드 검색 + 리랭킹 + 권한 필터. (Day031 하이브리드, Day032 리랭킹, Day033~034 권한)

순서가 중요하다.
1) 권한 필터를 '가장 먼저' 적용한다. 순위를 매긴 뒤 거르면 점수·개수로 정보가 새어 나갈 수 있다.
2) BM25(키워드) 와 벡터(의미) 결과를 RRF(Reciprocal Rank Fusion)로 합친다.
3) 상위 후보만 리랭커로 다시 정렬한다. 리랭커는 비싸므로 후보를 줄인 뒤에 쓴다.
"""
from __future__ import annotations

from dataclasses import dataclass

from .companies import find_companies
from .embedding import cosine
from .index import Chunk, KnowledgeIndex
from .textutil import bigrams, words

RRF_K = 60


@dataclass
class Hit:
    chunk: Chunk
    bm25_rank: int | None
    vector_rank: int | None
    rrf: float
    graph_rank: int | None = None
    rerank: float = 0.0

    def to_dict(self) -> dict:
        return {"chunk_id": self.chunk.chunk_id, "doc_id": self.chunk.doc_id, "title": self.chunk.title,
                "heading": self.chunk.heading, "text": self.chunk.text, "category": self.chunk.category,
                "date": self.chunk.date, "bm25_rank": self.bm25_rank, "vector_rank": self.vector_rank,
                "graph_rank": self.graph_rank, "rrf": round(self.rrf, 4), "rerank": round(self.rerank, 3)}


def graph_channel(index: KnowledgeIndex, query: str, allowed: list[int]) -> dict[int, int]:
    """그래프 검색 채널 (Day031 vector+BM25+graph, Day037 공유 ID).

    질문에 등장하는 엔티티의 이웃 관계가 가리키는 근거 청크를 순위로 돌려준다.
    관계의 evidence 는 벡터 인덱스와 같은 chunk_id 라서 바로 연결된다.
    키워드도 의미도 아닌 '사실 관계' 로 찾는 경로라서, 두 채널이 놓치는 청크를 끌어온다.
    """
    if index.graph is None:
        return {}
    pos = {c.chunk_id: i for i, c in enumerate(index.chunks)}
    allowed_set = set(allowed)
    ranking: dict[int, int] = {}
    rank = 0
    for ent in index.graph.find_entities_in(query):
        for rel in index.graph.neighbors(ent, hops=1):
            i = pos.get(rel.evidence)
            if i is not None and i in allowed_set and i not in ranking:
                rank += 1
                ranking[i] = rank
    return ranking


def rerank_score(query: str, chunk: Chunk, vec_sim: float) -> float:
    """가벼운 교차 점수(cross-score) 리랭커. 실제 서비스에서는 BGE-Reranker 등으로 교체한다.

    = 0.55 x 질문 핵심어 포함 비율 + 0.25 x 벡터 유사도 + 0.20 x 종목 일치 가산
    """
    body = f"{chunk.title} {chunk.heading} {chunk.text}"
    q_words = [w for w in words(query) if len(w) >= 2]
    q_grams = set(bigrams(query))
    b_grams = set(bigrams(body))
    word_hit = sum(1 for w in q_words if w in body.lower()) / max(len(q_words), 1)
    gram_hit = len(q_grams & b_grams) / max(len(q_grams), 1)
    coverage = 0.5 * word_hit + 0.5 * gram_hit
    q_codes = set(find_companies(query))
    if not q_codes or not chunk.tickers:  # 종목 없는 질문, 또는 규정처럼 종목과 무관한 문서는 중립
        ticker = 0.5
    else:
        ticker = 1.0 if q_codes & set(chunk.tickers) else 0.0
    return 0.55 * coverage + 0.25 * max(vec_sim, 0.0) + 0.20 * ticker


def search(index: KnowledgeIndex, query: str, role: str, k: int = 4, candidates: int = 10,
             use_graph: bool = True) -> dict:
    allowed = [i for i, c in enumerate(index.chunks) if c.visible_to(role)]
    if not allowed:
        return {"hits": [], "candidates": [], "allowed": 0}
    qv = index.embedder.embed(query)
    bm = sorted(((index.bm25.score(query, i), i) for i in allowed), reverse=True)
    vs = sorted(((cosine(qv, index.chunks[i].vector), i) for i in allowed), reverse=True)
    bm_rank = {i: r for r, (s, i) in enumerate(bm[:candidates], 1) if s > 0}
    vec_rank = {i: r for r, (_, i) in enumerate(vs[:candidates], 1)}
    vec_sim = {i: s for s, i in vs}
    g_rank = graph_channel(index, query, allowed) if use_graph else {}
    fused: dict[int, float] = {}
    for ranks in (bm_rank, vec_rank, g_rank):
        for i, r in ranks.items():
            fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r)
    pool = sorted(fused, key=fused.get, reverse=True)[:candidates]
    hits = [Hit(index.chunks[i], bm_rank.get(i), vec_rank.get(i), fused[i], g_rank.get(i)) for i in pool]
    before = [h.chunk.chunk_id for h in hits]
    for h, i in zip(hits, pool):
        h.rerank = rerank_score(query, h.chunk, vec_sim[i])
    hits.sort(key=lambda h: h.rerank, reverse=True)
    return {"hits": hits[:k], "candidates": hits, "before_rerank": before, "allowed": len(allowed)}
