"""외부 LLM 오류가 화면에 API 키를 드러내지 않는지 (2026-12-15 라이브에서 Gemini 404 오류 URL 에 키가 노출된 사건)."""
import httpx

from app import llm
from app.llm import RemoteLLM, redact, safe_error
from app.memory import ConversationStore
from app.rag import RagService

FAKE_KEY = "AQ.Ab8FakeKeyForTests_1234567890abcdefXYZ"


def _status_error(url: str, status: int = 404, body: dict | None = None) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", url)
    res = httpx.Response(status, request=req, json=body or {"error": {"message": "This model is no longer available."}})
    return httpx.HTTPStatusError(f"Client error '{status}' for url '{url}'", request=req, response=res)


def test_redact_masks_key_patterns():
    text = (f"url ...:generateContent?key={FAKE_KEY}&alt=json · Bearer sk-proj-abcdefghijklmnopqrstuvwxyz"
            " · AIzaSyA1234567890abcdefghijklmnopqrstu")
    out = redact(text)
    assert FAKE_KEY not in out and "sk-proj-abcdefghijklmnop" not in out and "AIzaSyA1234567890" not in out
    assert "key=***" in out


def test_safe_error_drops_url_and_key():
    e = _status_error(f"https://generativelanguage.googleapis.com/v1beta/models/x:generateContent?key={FAKE_KEY}")
    msg = safe_error(e)
    assert FAKE_KEY not in msg and "googleapis" not in msg
    assert msg.startswith("HTTP 404") and "no longer available" in msg
    assert safe_error(httpx.ReadTimeout("timed out")) == "응답 시간 초과"


def test_gemini_key_sent_in_header_not_url(monkeypatch):
    seen = {}

    def fake_post(url, **kw):
        seen["url"], seen["params"], seen["headers"] = url, kw.get("params"), kw.get("headers") or {}
        req = httpx.Request("POST", url)
        return httpx.Response(200, request=req, json={"candidates": [{"content": {"parts": [{"text": "- 답 [1]"}]}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    RemoteLLM("gemini", FAKE_KEY).answer("질문", ["출처"])
    assert FAKE_KEY not in seen["url"] and not seen["params"]
    assert seen["headers"].get("x-goog-api-key") == FAKE_KEY


def test_service_shows_safe_issue_when_llm_fails(index):
    class Broken:
        name = "gemini-test"

        def answer(self, q, sources):
            raise _status_error(f"https://generativelanguage.googleapis.com/v1beta/models/x:generateContent?key={FAKE_KEY}")

    svc = RagService(index, llm=Broken(), store=ConversationStore(redis_url=""))
    r = svc.ask("한빛반도체 실적 개선 요인은?", "kim.pb", "pb", remember=False)
    joined = " ".join(r["issues"])
    assert r["issues"] and "LLM 오류: HTTP 404" in joined
    assert FAKE_KEY not in joined and "googleapis" not in joined
    assert "LLM 오류로 대체" in r["model"]


def test_bulleted_not_found_is_clean_refusal(index):
    class SaysNotFound:
        name = "gemini-test"

        def answer(self, q, sources):
            return "- 자료에서 확인되지 않습니다."

    svc = RagService(index, llm=SaysNotFound(), store=ConversationStore(redis_url=""))
    r = svc.ask("한빛반도체 실적 개선 요인은?", "kim.pb", "pb", remember=False)
    assert r["refused"] and r["refusal_type"] == "no_evidence" and r["issues"] == []
