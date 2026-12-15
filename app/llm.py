"""LLM 계층. (Day003 LLM API, Day023 프롬프트 엔지니어링)

- MockLLM: API 키 없이 동작. 검색된 출처에서 질문과 가장 겹치는 문장을 골라 인용과 함께 엮는다(추출형 요약).
  결과가 항상 같아서 테스트·평가·시연이 흔들리지 않는다.
- RemoteLLM: .env 에 OPENAI_API_KEY(우선) 또는 GEMINI_API_KEY 가 있으면 실제 모델을 호출한다.
  어떤 모델이든 답변은 policy.verify_citations 를 통과해야 하며, 실패하면 MockLLM 답변으로 대체한다.
"""
from __future__ import annotations

import re
import time

import httpx2 as httpx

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


ENDINGS = re.compile(r"(인가요|인가|이야|야|나요|까|는지|은지|인지|줘|세요|어요|아요|여쭤|죠|니|냐|뭐야|어때|었어|였어|어|은|는|을|를|이|가)\s*[?？!。.]*$")
NOUN_TAIL = re.compile(r"(은|는|이|가|을|를|이야|야|인가요|인가)$")
WH_WORDS = re.compile(r"(얼마나|얼마|무엇|뭐|어디|언제|어떻게|왜|누구|어떤 것|어떤게|뭔가요)(였어|었어|인가요|인가|야|나요|까|는지|은지|인지|어)?\s*[?？!。.]*\s*$")


def strip_endings(text: str) -> str:
    """문장 끝의 의문 어미·조사 꼬리를 벗겨 주제만 남긴다."""
    topic = WH_WORDS.sub("", text.strip()).strip()  # 의문사는 주제가 아니라서 통째로 뺀다
    for _ in range(3):
        stripped = ENDINGS.sub("", topic).strip()
        if stripped == topic:
            break
        topic = stripped
    return topic


def echo_frame(question: str) -> str:
    """질문의 주제를 그대로 되울리는 첫 문장. 답변이 질문에 직접 답하고 있다는 것을 보여 준다."""
    q = question.strip()
    topic = strip_endings(q)
    if len(topic) < 2:
        return "사내 자료에서 확인한 내용입니다."
    nominal = WH_WORDS.search(q) or NOUN_TAIL.search(q.rstrip("?？!。. ")) or (topic == q and not q.endswith(("?", "？")))
    if not nominal:  # '전달할 수 있어?'처럼 동사로 끝나면 어미를 벗길 때 '있에 대해'가 되므로 질문을 그대로 인용한다
        return f"질문하신 \"{q}\"에 대해 사내 자료에서 확인한 내용입니다."
    return f"{topic}에 대해 사내 자료에서 확인한 내용입니다."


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
        # 판독 불가 글자(□)가 섞여 서술어로 끝나지 않는 스캔 조각('… 사업보고서(□□□간).')은 답변 문장으로 쓰지 않는다
        return [s for s in split_sentences(body) if not s.startswith("작성:")
                and not ("□" in s and not s.rstrip(" .").endswith(("다", "요")))]

    PARTICLES = re.compile(r"(에서|으로|은|는|이|가|을|를|의|에|로|도|만|처럼|부터|까지)$")

    @classmethod
    def stem(cls, word: str) -> str:
        """조사를 떼낸 어간. '매출은' → '매출' — OCR 정규화의 '매출(賣上)' 같은 형태와도 맞게 한다."""
        prev = None
        while prev != word and len(word) >= 2:
            prev = word
            word = cls.PARTICLES.sub("", word)
        return word

    YEAR_RE = re.compile(r"\d{4}(?=년)")

    def answer(self, question: str, sources: list[str]) -> str:
        aliases = {a for _, al in COMPANIES.values() for a in al}
        topic = []
        for w in words(question):
            w = self.stem(w)
            if len(w) >= 2 and w not in aliases and w not in self.GENERIC:
                topic.append(w)
        topic_grams = set(bigrams(" ".join(topic)))
        q_grams = set(bigrams(question))
        q_years = set(self.YEAR_RE.findall(question))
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
                # 질문에 연도가 있는데 문장의 연도가 하나도 겹치지 않으면 시제가 다른 문장이다
                if q_years:
                    s_years = set(self.YEAR_RE.findall(ctx))
                    if s_years and not (q_years & s_years):
                        score *= 0.3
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
        return "\n".join([echo_frame(question), *lines])


_COOLDOWN: dict[str, float] = {}   # 모델 → 다시 불러도 되는 시각(time.monotonic). 한도 초과 모델을 매번 두드리지 않는다
MAX_COOLDOWN = 3600.0


class QuotaExceeded(Exception):
    """쓸 수 있는 Gemini 모델이 모두 한도 초과(429)·과부하(503)로 쉬는 중."""

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def _retry_seconds(resp: httpx.Response, default: float = 60.0) -> float:
    """429 응답이 알려 준 재시도 대기(RetryInfo.retryDelay 또는 Retry-After). 없으면 기본 60초."""
    try:
        for d in resp.json().get("error", {}).get("details", []):
            if d.get("retryDelay"):
                return float(str(d["retryDelay"]).rstrip("s"))
    except Exception:
        pass
    ra = resp.headers.get("retry-after", "")
    return float(ra) if ra.isdigit() else default


class RemoteLLM:
    def __init__(self, provider: str, key: str):
        self.provider, self.key = provider, key
        self.name = settings.gemini_model if provider == "gemini" else settings.openai_model
        self.models = [self.name] + ([m for m in settings.gemini_fallback_models if m != self.name] if provider == "gemini" else [])
        self.last_model = self.name

    def _gemini(self, body: dict) -> str:
        """기본 모델 → 대체 모델 순서로 호출. 무료 등급 한도는 모델별이라, 한 모델이 429 면 다음 모델은 대개 살아 있다.
        429·503 을 받은 모델은 Google 이 알려 준 시간만큼 쉬게 하고, 모두 쉬는 중이면 호출 없이 QuotaExceeded."""
        last = None
        for m in self.models:
            if _COOLDOWN.get(m, 0.0) > time.monotonic():
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            r = httpx.post(url, headers={"x-goog-api-key": self.key}, json=body, timeout=30)  # 키를 URL 에 넣지 않는다 — 오류 메시지·로그에 URL 이 찍힌다
            if r.status_code in (429, 503):
                _COOLDOWN[m] = time.monotonic() + min(_retry_seconds(r), MAX_COOLDOWN)
                last = r
                continue
            r.raise_for_status()
            self.last_model = m
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        if last is not None:
            raise QuotaExceeded(_quota_text(last))
        wait = max(0, int(min(_COOLDOWN.get(m, 0.0) for m in self.models) - time.monotonic()))
        raise QuotaExceeded(f"Gemini 사용 한도 초과 — 모델 {len(self.models)}개 모두 쉬는 중, 약 {wait}초 후 다시 시도")

    def answer(self, question: str, sources: list[str]) -> str:
        prompt = build_prompt(question, sources)
        if self.provider == "gemini":
            return self._gemini({"system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                                 "contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}})
        r = httpx.post("https://api.openai.com/v1/chat/completions", timeout=30,
                       headers={"Authorization": f"Bearer {self.key}"},
                       json={"model": self.name, "temperature": 0,
                             "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                          {"role": "user", "content": prompt}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


_SECRET_PATTERNS = [re.compile(r"(?i)([?&]key=)[^&\s'\"]+"), re.compile(r"(?i)(bearer\s+)[\w.\-]+"),
                    re.compile(r"()\bAIza[\w\-]{20,}"), re.compile(r"()\bAQ\.[\w.\-]{20,}"), re.compile(r"()\bsk-[\w\-]{16,}")]


def redact(text: str) -> str:
    """API 키처럼 보이는 값을 가린다(쿼리 key=, Bearer 토큰, Gemini AIza·AQ. 키, OpenAI sk- 키)."""
    for p in _SECRET_PATTERNS:
        text = p.sub(lambda m: m.group(1) + "***", text)
    return text


def _quota_text(resp: httpx.Response) -> str:
    """429·503 응답을 사람이 읽을 한 줄로 — 어떤 한도(분당·일일)인지와 재시도 대기만. 키·URL 은 넣지 않는다."""
    kind = "사용 한도 초과" if resp.status_code == 429 else "일시 과부하"
    limit = ""
    try:
        for d in resp.json().get("error", {}).get("details", []):
            for v in d.get("violations", []):
                qid, qv = str(v.get("quotaId", "")), v.get("quotaValue")
                per = "하루" if "PerDay" in qid else "분당" if "PerMinute" in qid else ""
                if per and qv:
                    limit = f" · {per} {qv}회 한도"
                    break
    except Exception:
        pass
    return redact(f"Gemini {kind}(HTTP {resp.status_code}){limit} · 약 {int(_retry_seconds(resp))}초 후 다시 시도")


def safe_error(e: Exception) -> str:
    """화면에 보여도 되는 LLM 오류 요약 — 요청 URL·헤더는 넣지 않고 상태 코드와 제공자 메시지만, 키는 가린다."""
    if isinstance(e, QuotaExceeded):
        return e.detail
    if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (429, 503):
        return _quota_text(e.response)
    if isinstance(e, httpx.HTTPStatusError):
        try:
            msg = e.response.json().get("error", {}).get("message", "")
        except Exception:
            msg = ""
        return redact(f"HTTP {e.response.status_code} {e.response.reason_phrase} {msg[:160]}".strip())
    if isinstance(e, httpx.TimeoutException):
        return "응답 시간 초과"
    if isinstance(e, httpx.HTTPError):
        return f"네트워크 오류({type(e).__name__})"
    return redact(f"{type(e).__name__}: {e}")[:200]


def make_llm():
    if settings.openai_key:
        return RemoteLLM("openai", settings.openai_key)
    if settings.gemini_key:
        return RemoteLLM("gemini", settings.gemini_key)
    return MockLLM()


# 비용 계산 (Day004). 단가는 예시 가정값이며 실제 계약 단가로 바꿔서 쓴다.
PRICE_PER_1M = {"mock-extractive": (0.0, 0.0), "gemini-2.5-flash": (0.30, 2.50), "gpt-4o-mini": (0.15, 0.60)}
DEFAULT_PRICE = (0.30, 2.50)  # 표에 없는 모델(예: GEMINI_MODEL 로 바꾼 모델)은 이 가정값으로 계산한다
USD_KRW = 1400


def estimate_usage(model: str, prompt: str, answer: str) -> dict:
    tin, tout = max(1, len(prompt) // 2), max(1, len(answer) // 2)  # 한국어는 대략 2글자 = 1토큰
    pin, pout = PRICE_PER_1M.get(model, DEFAULT_PRICE)
    shadow_in, shadow_out = PRICE_PER_1M.get(settings.gemini_model, DEFAULT_PRICE)
    cost = (tin * pin + tout * pout) / 1e6 * USD_KRW
    shadow = (tin * shadow_in + tout * shadow_out) / 1e6 * USD_KRW
    return {"input_tokens": tin, "output_tokens": tout, "cost_krw": round(cost, 3),
            "cost_krw_if_gemini": round(shadow, 3)}
