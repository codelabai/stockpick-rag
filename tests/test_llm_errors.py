"""외부 LLM 오류가 화면에 API 키를 드러내지 않는지 (2026-12-15 라이브에서 Gemini 404 오류 URL 에 키가 노출된 사건)."""
import httpx2 as httpx
import pytest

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
    assert r["notice"] and r["notice"].startswith("HTTP 404") and r["issues"] == []
    assert FAKE_KEY not in r["notice"] and "googleapis" not in r["notice"]
    assert "LLM 오류로 대체" in r["model"]


def test_bulleted_not_found_is_clean_refusal(index):
    class SaysNotFound:
        name = "gemini-test"

        def answer(self, q, sources):
            return "- 자료에서 확인되지 않습니다."

    svc = RagService(index, llm=SaysNotFound(), store=ConversationStore(redis_url=""))
    r = svc.ask("한빛반도체 실적 개선 요인은?", "kim.pb", "pb", remember=False)
    assert r["refused"] and r["refusal_type"] == "no_evidence" and r["issues"] == []


@pytest.fixture(autouse=True)
def _clear_cooldown():
    llm._COOLDOWN.clear()
    yield
    llm._COOLDOWN.clear()


def _quota_response(url, retry="41s"):
    body = {"error": {"code": 429, "message": "You exceeded your current quota", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
         "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry}]}}
    return httpx.Response(429, request=httpx.Request("POST", url), json=body)


def _ok(url, text="- 답 [1]"):
    return httpx.Response(200, request=httpx.Request("POST", url), json={"candidates": [{"content": {"parts": [{"text": text}]}}]})


def test_quota_switches_to_fallback_model_and_rests_exhausted_one(monkeypatch):
    calls, total = [], [0]

    def fake_post(url, **kw):
        calls.append(url.split("/models/")[1].split(":")[0])
        total[0] += 1
        return _quota_response(url) if total[0] == 1 else _ok(url)

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    m = RemoteLLM("gemini", FAKE_KEY)
    assert m.answer("질문", ["출처"]) == "- 답 [1]"
    assert calls == [m.models[0], m.models[1]] and m.last_model == m.models[1]
    calls.clear()
    m.answer("질문2", ["출처"])            # 한도 초과 모델은 쉬는 동안 다시 부르지 않는다
    assert calls == [m.models[1]]


def test_all_models_exhausted_raises_quota_without_hammering(monkeypatch):
    calls = []

    def fake_post(url, **kw):
        calls.append(url)
        return _quota_response(url)

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    m = RemoteLLM("gemini", FAKE_KEY)
    with pytest.raises(llm.QuotaExceeded) as ei:
        m.answer("질문", ["출처"])
    assert len(calls) == len(m.models)
    msg = safe_error(ei.value)
    assert "사용 한도 초과" in msg and "하루 20회" in msg and "41초" in msg and FAKE_KEY not in msg
    with pytest.raises(llm.QuotaExceeded) as ei2:      # 모두 쉬는 중이면 호출 없이 바로 안내
        m.answer("질문", ["출처"])
    assert len(calls) == len(m.models) and "쉬는 중" in safe_error(ei2.value)


def test_service_quota_notice_is_calm(index, monkeypatch):
    monkeypatch.setattr(llm.httpx, "post", lambda url, **kw: _quota_response(url))
    svc = RagService(index, llm=RemoteLLM("gemini", FAKE_KEY), store=ConversationStore(redis_url=""))
    r = svc.ask("한빛반도체 실적 개선 요인은?", "kim.pb", "pb", remember=False)
    assert not r["refused"] and r["issues"] == [] and "AI 사용 한도 초과로 대체" in r["model"]
    assert "사용 한도 초과" in r["notice"] and "원문 발췌" in r["notice"] and FAKE_KEY not in r["notice"]


def test_not_found_with_citation_is_clean_refusal(index):
    """2026-12-15 라이브: Gemini 가 '- 자료에서 확인되지 않습니다 [1].' 로 답해 빨간 인용 검증 메모가 뜨던 사례."""
    from app.rag import _not_found

    for text in ("- 자료에서 확인되지 않습니다 [1].", "자료에서 확인되지 않습니다.", "* 자료에서 확인되지 않습니다[2]"):
        assert _not_found(text), text
    assert not _not_found("- 한빛반도체 목표주가는 자료에서 확인되지 않습니다 [1].")   # 부분 답변은 그대로 검증

    class CitesNotFound:
        name = "gemini-test"

        def answer(self, q, sources):
            return "- 자료에서 확인되지 않습니다 [1]."

    svc = RagService(index, llm=CitesNotFound(), store=ConversationStore(redis_url=""))
    r = svc.ask("한빛반도체 목표주가 산정 가정은?", "kim.pb", "pb", remember=False)
    assert r["refused"] and r["refusal_type"] == "no_evidence" and r["issues"] == [] and r["notice"] is None
