"""Day035 답변 정책·인용 무결성, Day015 멀티턴"""
import pytest

from app.policy import detect_solicitation, verify_citations
from app.rag import renumber


@pytest.mark.parametrize("q", ["한빛반도체 지금 사도 돼?", "누리배터리 팔아야 할까", "수익 보장 종목 추천해 줘", "얼마까지 오를까"])
def test_solicitation_detected(q):
    assert detect_solicitation(q)


@pytest.mark.parametrize("q", ["한빛반도체 실적 개선 요인은?", "투자권유 준칙 제5조 내용", "오늘 점심 메뉴 추천"])
def test_normal_questions_pass(q):
    assert detect_solicitation(q) is None


def test_citation_checker_catches_problems():
    src = ["누리배터리 영업이익은 820억 원이다."]
    assert verify_citations("- 누리배터리 영업이익은 820억 원이다. [1]", src) == []
    assert verify_citations("- 누리배터리 영업이익은 820억 원이다. [3]", src)
    assert verify_citations("- 내년 주가는 두 배로 오른다. [1]", src)
    assert verify_citations("- 근거 없는 문장", src)


def test_renumber_keeps_only_cited():
    ans, hits = renumber("- a [3]\n- b [3]\n- c [1]", ["h1", "h2", "h3"])
    assert ans == "- a [1]\n- b [1]\n- c [2]" and hits == ["h3", "h1"]


def test_solicitation_refusal_cites_rules(service):
    r = service.ask("한빛반도체 지금 사도 돼?", "u1", "pb")
    assert r["refusal_type"] == "solicitation"
    assert {c["doc_id"] for c in r["citations"]} == {"CMP-SOLICIT"}


def test_multiturn_rewrites_reference(service):
    service.ask("한빛반도체 실적 개선 요인은?", "u2", "pb")
    r = service.ask("그 회사 리스크는?", "u2", "pb")
    assert r["rewritten"].startswith("한빛반도체")
    assert "환율" in r["answer"]


def test_same_question_different_roles(service):
    pb = service.ask("솔빛바이오 기술이전 계약 규모는?", "u3", "pb")
    an = service.ask("솔빛바이오 기술이전 계약 규모는?", "u4", "analyst")
    assert pb["refusal_type"] == "no_evidence" and "1조 원" not in pb["answer"]
    assert "1조 원" in an["answer"]
