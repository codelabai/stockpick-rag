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


def test_citation_issue_reported_once_per_sentence():
    """같은 번호를 한 문장에 두 번 달아도 메모는 한 번만, 긴 문장은 '…' 로 줄여 보여 준다."""
    src = ["누리배터리 영업이익은 820억 원이다."]
    issues = verify_citations("- 내년 주가는 두 배로 오르고 신공장 증설로 매출이 크게 늘어날 것으로 보인다 [1][1]", src)
    assert len(issues) == 1 and issues[0].endswith("…")


class _DraftLLM:
    """출처에 없는 숫자를 섞어 쓰는 외부 LLM 흉내 — 인용 검증에서 걸려야 한다(2026-12-15 라이브 사례)."""
    name = "draft-llm"

    def answer(self, question, sources):
        return "한빛반도체 2024년 매출입니다.\n- 한빛반도체의 2024년 매출은 1조 5,800억 원이 아니라 다른 숫자라고 볼 수도 있다 [1][1]"


class _BrokenLLM:
    name = "broken-llm"

    def answer(self, question, sources):
        raise RuntimeError("503 Service Unavailable")


def _svc(index, llm):
    from app.memory import ConversationStore
    from app.rag import RagService
    return RagService(index, llm=llm, store=ConversationStore(redis_url=""))


def test_rejected_llm_draft_is_reported_apart_from_final_answer(index):
    r = _svc(index, _DraftLLM()).ask("한빛반도체 2024년 매출은?", "u5", "pb", remember=False)
    assert r["model"].endswith("(검증 실패로 대체)")
    assert r["replaced"]["draft_model"] == "draft-llm" and len(r["replaced"]["notes"]) == 1
    assert r["issues"] == []  # 화면에 나간 최종 답변은 출처와 일치 — 걸러낸 초안의 메모를 최종 답변의 오류처럼 보이지 않게
    assert "15조 8,000억 원" in r["answer"]


def test_llm_error_fallback_is_not_relabelled_as_citation_failure(index):
    r = _svc(index, _BrokenLLM()).ask("한빛반도체 2024년 매출은?", "u6", "pb", remember=False)
    assert r["model"].endswith("(LLM 오류로 대체)") and r["notice"] and r["replaced"] is None
    assert r["issues"] == [] and "15조 8,000억 원" in r["answer"]
