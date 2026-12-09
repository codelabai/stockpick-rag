"""LLM 계층. (Day003 LLM API, Day023 프롬프트 엔지니어링)

- MockLLM: API 키 없이 동작. 검색된 출처에서 질문과 가장 겹치는 문장을 골라 인용과 함께 엮는다(추출형 요약).
  결과가 항상 같아서 테스트·평가·시연이 흔들리지 않는다.
- RemoteLLM: .env 에 GEMINI_API_KEY 또는 OPENAI_API_KEY 가 있으면 실제 모델을 호출한다.
  어떤 모델이든 답변은 policy.verify_citations 를 통과해야 하며, 실패하면 MockLLM 답변으로 대체한다.
"""
from __future__ import annotations

import re

import httpx

from .chunking import split_sentences
from .companies import COMPANIES
from .config import settings
from .textutil import bigrams, words

NOT_FOUND = "자료에서 확인되지 않습니다."

SYSTEM_PROMPT = """너는 한빛증권 PB 직원을 돕는 리서치 지식 도우미다.
규칙:
1. 아래 [출처]에 있는 내용만 사용한다. 출처에 없는 내용은 추측하지 말고 "자료에서 확인되지 않습니다"라고 쓴다.
2. 사실 문장은 '- ' 글머리표로 쓰고, 문장 끝에 근거 출처 번호를 [1] 처럼 붙인다.
3. 특정 종목의 매수·매도 판단이나 수익 전망을 단정하지 않는다.
4. 한국어로 짧고 정확하게 답한다."""


def build_prompt(question: str, sources: list[str]) -> str:
    ctx = "\n".join(f"[{i}] {s}" for i, s in enumerate(sources, 1))
    return f"[출처]\n{ctx}\n\n[질문]\n{question}\n\n[답변]"


class MockLLM:
    name = "mock-extractive"
    GENERIC = {"얼마", "얼마야", "얼마나", "내용", "무엇", "언제", "누구", "어디", "이유", "알려줘", "정리", "요약",
               "어떤", "어떻게", "해야", "있어", "인가", "인가요", "뭐야", "궁금해"}

    @staticmethod
    def _body(src: str) -> tuple[str, str]:
        """'문서 > 섹션: 본문' 형식에서 (섹션 제목, 본문)을 분리한다."""
        head, _, body = src.partition(": ")
        return (head.split(" > ")[-1], body) if " > " in head else ("", src)

    @staticmethod
    def _sentences(heading: str, body: str) -> list[str]:
        if "주요내용:" in body:  # 공시 표의 한 행 → 사람이 읽는 한 문장으로
            date = re.search(r"공시일: (\S+)", body)
            main = body.split("주요내용:", 1)[1].strip()
            return [f"{heading}: {main} (공시일 {date.group(1) if date else '-'})"]
        return [s for s in split_sentences(body) if not s.startswith("작성:")]

    def answer(self, question: str, sources: list[str]) -> str:
        aliases = {a for _, al in COMPANIES.values() for a in al}
        topic = [w for w in words(question) if len(w) >= 2 and w not in aliases and w not in self.GENERIC]
        topic_grams = set(bigrams(" ".join(topic)))
        q_grams = set(bigrams(question))
        scored = []
        for n, src in enumerate(sources, 1):
            heading, body = self._body(src)
            for pos, sent in enumerate(self._sentences(heading, body)):
                ctx = f"{heading} {sent}"
                g = set(bigrams(ctx))
                topical = not topic or any(w in ctx for w in topic) or (
                    len(topic_grams & g) / max(len(topic_grams), 1) >= 0.34)
                if not topical:
                    continue
                score = len(q_grams & g) / max(len(q_grams), 1) + 0.3 * sum(w in ctx for w in topic)
                scored.append((score - pos * 0.01, n, pos, sent))
        if not scored:
            return NOT_FOUND
        best = max(s[0] for s in scored)
        picked, per_src = [], {}
        for score, n, pos, sent in sorted(scored, reverse=True):
            if score < best * 0.5 or per_src.get(n, 0) >= 2 or len(picked) >= 4:
                continue
            per_src[n] = per_src.get(n, 0) + 1
            picked.append((n, pos, sent))
        picked.sort(key=lambda x: (x[0], x[1]))
        lines = [f"- {sent} [{n}]" for n, _, sent in picked]
        return "\n".join(["사내 자료에서 확인한 내용입니다.", *lines])


class RemoteLLM:
    def __init__(self, provider: str, key: str):
        self.provider, self.key = provider, key
        self.name = "gemini-2.5-flash" if provider == "gemini" else "gpt-4o-mini"

    def answer(self, question: str, sources: list[str]) -> str:
        prompt = build_prompt(question, sources)
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.name}:generateContent"
            body = {"system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}}
            r = httpx.post(url, params={"key": self.key}, json=body, timeout=30)
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=30,
                       headers={"Authorization": f"Bearer {self.key}"},
                       json={"model": self.name, "temperature": 0,
                             "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                          {"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def make_llm():
    if settings.gemini_key:
        return RemoteLLM("gemini", settings.gemini_key)
    if settings.openai_key:
        return RemoteLLM("openai", settings.openai_key)
    return MockLLM()


# 비용 계산 (Day004). 단가는 예시 가정값이며 실제 계약 단가로 바꿔서 쓴다.
PRICE_PER_1M = {"mock-extractive": (0.0, 0.0), "gemini-2.5-flash": (0.30, 2.50), "gpt-4o-mini": (0.15, 0.60)}
USD_KRW = 1400


def estimate_usage(model: str, prompt: str, answer: str) -> dict:
    tin, tout = max(1, len(prompt) // 2), max(1, len(answer) // 2)  # 한국어는 대략 2글자 = 1토큰
    pin, pout = PRICE_PER_1M.get(model, (0.30, 2.50))
    shadow_in, shadow_out = PRICE_PER_1M["gemini-2.5-flash"]
    cost = (tin * pin + tout * pout) / 1e6 * USD_KRW
    shadow = (tin * shadow_in + tout * shadow_out) / 1e6 * USD_KRW
    return {"input_tokens": tin, "output_tokens": tout, "cost_krw": round(cost, 3),
            "cost_krw_if_gemini": round(shadow, 3)}
