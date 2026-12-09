"""Day031~034: 하이브리드 검색·리랭킹·권한 필터"""
import json

from app.config import settings
from app.retriever import search


def test_code_query_finds_disclosure_first(index):
    r = search(index, "900010 공급계약", "pb")
    assert r["hits"][0].chunk.chunk_id == "DIS-2027Q1#0.0"


def test_rerank_promotes_matching_section(index):
    r = search(index, "누리배터리 투자의견 하향 이유", "pb")
    assert r["hits"][0].chunk.heading.startswith("3. 투자의견 하향")


def test_acl_prefilter_hides_restricted_chunks_from_pb(index):
    golden = [json.loads(l) for l in (settings.data_dir.parent / "eval/golden.jsonl").read_text(encoding="utf-8").splitlines()]
    for g in golden:
        r = search(index, g["question"], "pb", k=10)
        ids = {h.chunk.chunk_id for h in r["candidates"]} | {h.chunk.doc_id for h in r["candidates"]}
        assert "RPT-HANBIT#4.0" not in ids and "RPT-SOLBIT-DRAFT" not in ids


def test_analyst_sees_internal_assumptions(index):
    r = search(index, "목표주가 산정 가정", "analyst")
    assert r["hits"][0].chunk.chunk_id == "RPT-HANBIT#4.0"


def test_compliance_is_auditor(index):
    assert search(index, "x", "compliance")["allowed"] == len(index.chunks)
    assert search(index, "x", "pb")["allowed"] < len(index.chunks)
