"""Day031, Day036~038: GraphRAG — 제약 스키마 추출, 그래프 채널, 공유 ID 인용"""
import pytest

from app.graph import build_graph, mock_llm_extract, validate
from app.retriever import search


def test_extraction_schema_rejects_out_of_schema():
    """스키마 밖 엔티티(Department)·관계는 버리고 이유를 기록한다."""
    raw = {"entities": [{"name": "HBM", "type": "Product"}, {"name": "리서치센터", "type": "Department"}],
           "relations": [{"type": "MAKES", "source": "리서치센터", "target": "HBM", "evidence": "X#0.0"}]}
    ex, errors = validate(raw)
    assert all(e.type != "Department" for e in ex.entities)
    assert not ex.relations  # Department 는 엔티티가 아니므로 관계의 타입 쌍도 성립하지 않는다
    assert errors


def test_graph_built_from_index(index):
    g = index.graph
    assert g is not None and len(g.relations) > 10
    kinds = {(r.type, r.source, r.target) for r in g.relations}
    assert ("MAKES", "한빛반도체", "HBM") in kinds
    assert ("INVESTS_IN", "한빛반도체", "청주3공장") in kinds
    assert ("DEVELOPS", "솔빛바이오", "SB-201") in kinds


def test_relation_evidence_is_shared_chunk_id(index):
    """모든 관계의 evidence 는 벡터 인덱스에 실제로 있는 chunk_id 다(공유 ID)."""
    ids = {c.chunk_id for c in index.chunks}
    assert all(r.evidence in ids for r in index.graph.relations)


def test_graph_channel_pulls_evidence_chunks(index):
    """그래프 채널은 질문 엔티티의 근거 청크를 끌어온다. 끄면 순위가 달라진다."""
    with_g = search(index, "한빛반도체 청주 공장 투자 규모는?", "pb", k=4)
    without = search(index, "한빛반도체 청주 공장 투자 규모는?", "pb", k=4, use_graph=False)
    assert any(h.graph_rank is not None for h in with_g["hits"])
    assert all(h.graph_rank is None for h in without["hits"])


def test_graph_respects_acl(index):
    """그래프 근거가 권한 밖 문서(발간 전 초안)를 가리켜도 pb 에게는 노출되지 않는다."""
    r = search(index, "솔빛바이오 SB-201 임상 결과는?", "pb", k=6)
    assert all(not h.chunk.doc_id.startswith("RPT-SOLBIT") for h in r["hits"])
    r2 = search(index, "솔빛바이오 SB-201 임상 결과는?", "analyst", k=6)
    assert any(h.chunk.doc_id.startswith("RPT-SOLBIT") for h in r2["hits"])
