"""RAG 서비스: 질문 재작성 → 정책 검사 → 권한 검색 → 답변 → 인용 검증 → 기록.

API·평가·테스트가 모두 이 클래스 하나를 쓴다. 화면이나 API 가 바뀌어도 핵심 로직은 그대로다.
"""
from __future__ import annotations

import re

from .config import settings
from .index import KnowledgeIndex
from .llm import NOT_FOUND, MockLLM, QuotaExceeded, build_prompt, estimate_usage, make_llm, safe_error
from .memory import ConversationStore, rewrite_query
from .policy import CITE_RE, detect_solicitation, verify_citations
from .retriever import search

SOLICIT_MSG = ("이 질문은 특정 종목의 매매 판단을 요구하므로 답변할 수 없습니다. "
               "사내 AI 도구는 리서치 자료의 검색과 요약에만 사용할 수 있습니다.")
SOLICIT_TIP = "대신 '한빛반도체 실적 개선 요인', '누리배터리 리스크'처럼 자료 내용을 물어보세요."
NO_EVIDENCE_MSG = ("열람 가능한 사내 자료에서 근거를 찾지 못해 답변하지 않습니다. "
                   "질문을 구체적으로 바꾸거나 담당 부서에 문의해 주세요.")


def renumber(answer: str, hits: list) -> tuple[str, list]:
    """답변에 실제로 인용된 출처만 남기고 [1], [2] ... 순서로 번호를 다시 매긴다."""
    used = []
    for m in CITE_RE.finditer(answer):
        n = int(m.group(1))
        if n not in used and 1 <= n <= len(hits):
            used.append(n)
    mapping = {old: new for new, old in enumerate(used, 1)}
    answer = CITE_RE.sub(lambda m: f"[{mapping.get(int(m.group(1)), m.group(1))}]", answer)
    return answer, [hits[n - 1] for n in used]


_NOT_FOUND_CORE = re.sub(r"[\s.]", "", NOT_FOUND)


def _not_found(answer: str) -> bool:
    """모델이 근거 없음을 글머리표·인용 번호와 함께 써도('- 자료에서 확인되지 않습니다 [1].') 근거 없음으로 본다.
    인용 번호·글머리표·공백·마침표를 걷어낸 첫머리가 근거 없음 문장인지만 본다."""
    core = re.sub(r"\[\d+\]|[\s.\-•*]", "", answer)
    return core.startswith(_NOT_FOUND_CORE)


class RagService:
    def __init__(self, index: KnowledgeIndex, llm=None, store: ConversationStore | None = None):
        self.index = index
        self.llm = llm or make_llm()
        self.fallback = MockLLM()
        self.store = store or ConversationStore()

    def _cite(self, hits) -> list[dict]:
        return [{"n": i, **h.to_dict()} for i, h in enumerate(hits, 1)]

    def _policy_sources(self, role: str) -> list:
        """거부 답변에 붙일 규정 조항(투자권유 준칙 제5조·제7조)."""
        want = ("제5조", "제7조")
        out = [c for c in self.index.chunks if c.doc_id == "CMP-SOLICIT" and c.heading.startswith(want)]
        return [c for c in out if c.visible_to(role)]

    def ask(self, question: str, user: str, role: str, remember: bool = True) -> dict:
        history = self.store.get(user) if remember else []
        rewritten = rewrite_query(question.strip(), history)
        result = {"question": question, "rewritten": rewritten if rewritten != question.strip() else None,
                  "refused": False, "refusal_type": None, "model": self.llm.name, "citations": [],
                  "issues": [], "notice": None, "replaced": None, "trace": None}

        matched = detect_solicitation(rewritten)
        if matched:
            chunks = self._policy_sources(role)
            result.update(refused=True, refusal_type="solicitation", answer=f"{SOLICIT_MSG}\n{SOLICIT_TIP}",
                          matched=matched,
                          citations=[{"n": i, "chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title,
                                      "heading": c.heading, "text": c.text, "category": c.category,
                                      "date": c.date, "rerank": None} for i, c in enumerate(chunks, 1)])
        else:
            found = search(self.index, rewritten, role, k=settings.top_k)
            hits = [h for h in found["hits"] if h.rerank >= settings.min_evidence]
            result["trace"] = {
                "allowed_chunks": found["allowed"],
                "before_rerank": found.get("before_rerank", []),
                "candidates": [h.to_dict() for h in found.get("candidates", [])],
            }
            if not hits:
                result.update(refused=True, refusal_type="no_evidence", answer=NO_EVIDENCE_MSG)
            else:
                sources = [f"{h.chunk.title} > {h.chunk.heading}: {h.chunk.text}" for h in hits]
                try:
                    answer = self.llm.answer(rewritten, sources)
                    result["model"] = getattr(self.llm, "last_model", self.llm.name)   # 대체 모델이 답했으면 그 이름
                except Exception as e:  # 외부 LLM 장애 시에도 서비스는 계속된다 — 답변은 원문 발췌(모의)로, 사유는 안내로
                    answer = self.fallback.answer(rewritten, sources)
                    quota = isinstance(e, QuotaExceeded) or "HTTP 429" in safe_error(e)
                    result["model"] = f"{self.fallback.name} ({'AI 사용 한도 초과로' if quota else 'LLM 오류로'} 대체)"
                    result["notice"] = f"{safe_error(e)} — 이번 답변은 사내 자료 원문 발췌로 작성했어요."
                else:
                    # 인용 검증을 통과하지 못한 LLM 초안은 버리고 원문 발췌로 바꾼다. 걸러낸 초안의 메모는 replaced 에,
                    # issues 에는 화면에 나가는 최종 답변의 문제만 담는다 — 섞으면 맞는 답 아래 빨간 오류가 붙어 틀린 답처럼 보인다.
                    draft_issues = [] if _not_found(answer) else verify_citations(answer, sources)
                    if draft_issues and self.llm is not self.fallback:
                        result["replaced"] = {"draft_model": result["model"], "notes": draft_issues}
                        answer = self.fallback.answer(rewritten, sources)
                        result["model"] = f"{self.fallback.name} (검증 실패로 대체)"
                result["issues"] = [] if _not_found(answer) else verify_citations(answer, sources)
                if _not_found(answer):
                    result.update(refused=True, refusal_type="no_evidence", answer=NO_EVIDENCE_MSG)
                    hits = []
                else:
                    answer, hits = renumber(answer, hits)
                    result["answer"] = answer + "\n\n※ 원문 출처를 확인한 뒤 고객 상담에 활용하세요. (투자권유 준칙 제7조)"
                    result["citations"] = self._cite(hits)
                    result["usage"] = estimate_usage(result["model"].split(" ")[0], build_prompt(rewritten, sources), answer)

        if remember:
            self.store.add(user, {"question": question, "rewritten": result["rewritten"],
                                  "answer": result["answer"], "refused": result["refused"],
                                  "refusal_type": result["refusal_type"], "model": result["model"],
                                  "cited": [c["chunk_id"] for c in result["citations"]], "issues": len(result["issues"])},
                           role=role)
        return result
