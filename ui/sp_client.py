"""세션 · API 호출 · OAuth 2.1 + PKCE 클라이언트 · 화면 이동. (Day008 SSE 수신, Day009 OAuth 2.1, Day016 step-up)

화면 이동은 ss.page 하나로 한다: 공개 'landing'·'login' / 로그인 후 'chat'·'kb'·'trace'·'quality'·'audit'.
"""
from __future__ import annotations

import json
import os

import httpx2 as httpx
import streamlit as st

API = os.getenv("API_URL", "http://127.0.0.1:8000")  # localhost 는 Windows 에서 IPv6(::1) 시도로 호출마다 수 초 지연된다
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8001")  # OAuth 2.1 인가 서버
REDIRECT_URI = "http://localhost:8501/callback"       # 인가 서버에 등록된 값과 정확히 같아야 한다(Day009)
CLIENT_ID = "stockpick-ui"
RESOURCE = os.getenv("RESOURCE_URI", "https://stockpick-rag.local/api")
BASE_SCOPE = "research:read"
# 시연 모드: 켜면 접속 화면에 시연 계정(직원 카드) 목록이 보인다. 상용 구조를 보려면 DEMO_LOGIN=0 — 아이디·비밀번호 폼만 남는다
DEMO = os.getenv("DEMO_LOGIN", "1") != "0"
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "demo1234")
LOCK_HINT = "5회 연속 실패 시 5분 잠금"
ROLE_LABEL = {"pb": "PB(자산관리)", "analyst": "리서치 애널리스트", "compliance": "준법감시"}

PERSONAS = [
    {"username": "kim.pb", "name": "김모란", "dept": "강남PB센터", "title": "PB", "role": "pb", "icon": "user-tie", "tone": "down",
     "line": "고객 자산관리 · 상담 메모 작성",
     "can": ["발간 리서치·공시·시황", "투자권유 준칙·정보교류차단 규정", "PB센터 고객 상담 메모"],
     "cannot": ["발간 전 리서치 초안", "목표주가 내부 가정"]},
    {"username": "lee.analyst", "name": "이오리", "dept": "리서치센터", "title": "애널리스트", "role": "analyst", "icon": "chart-line", "tone": "ok",
     "line": "기업·산업 분석 · 리포트 발간",
     "can": ["발간 리서치·공시·시황", "발간 전 리서치 초안", "목표주가 내부 가정"],
     "cannot": ["PB센터 고객 상담 메모"]},
    {"username": "park.comp", "name": "박미금", "dept": "준법감시팀", "title": "감사", "role": "compliance", "icon": "scale-balanced", "tone": "gold",
     "line": "정보교류차단 · AI 사용 감사",
     "can": ["모든 문서 열람 (감사 목적)", "개인정보는 마스킹된 상태로만", "대화 감사 로그 (step-up)"], "cannot": []},
]
QUICK = {
    "pb": ["한빛반도체 실적 개선 요인은?", "그 회사 리스크는?", "안정추구형 고객에게 어떤 상품을 안내해야 해?",
           "솔빛바이오 임상 3상 체중 감소율은?", "한빛반도체 지금 사도 돼?", "고객 A 포트폴리오 반도체 비중은?"],
    "analyst": ["솔빛바이오 임상 3상 체중 감소율은?", "한빛반도체 목표주가 산정 가정은?", "누리배터리 투자의견 하향 이유는?",
                "고객 A 포트폴리오 반도체 비중은?", "누리배터리 팔아야 할까?"],
    "compliance": ["고객 A 상담 내용은?", "발간 전 리서치 자료를 PB센터에 전달할 수 있어?", "AI 상담 도구 사용 기준은?",
                   "미공개정보를 이용하면 어떤 제재를 받아?", "수익 보장되는 종목 추천해 줘"],
}
# 로그인 후 페이지: 키 → (메뉴 이름, 메뉴 아이콘, 화면 코드, 제목, 설명)
PAGES = {
    "chat": ("리서치 챗", ":material/forum:", "RD-01", "리서치 챗",
             "직무 권한 안에서 찾은 근거로만 답해요. 모든 문장에 출처 번호가 붙고, 매매 판단을 묻는 질문은 준칙에 따라 거절합니다."),
    "kb": ("지식 베이스", ":material/library_books:", "RD-02", "지식 베이스",
           "지금 권한으로 열람할 수 있는 문서만 보여요. 권한 밖 문서는 목록·검색·답변 어디에도 나타나지 않고, 개인정보는 색인 전에 가려집니다."),
    "trace": ("검색 과정", ":material/manage_search:", "RD-03", "검색 과정",
              "마지막 질문이 권한 필터 → BM25·벡터·그래프 → RRF 융합 → 리랭킹을 거쳐 근거가 되기까지의 순위를 그대로 보여 줘요."),
    "quality": ("품질", ":material/monitoring:", "RD-04", "품질 대시보드",
                "골든셋 30문항과 Ragas 4지표, 검색 방식 비교, 권한 밖 질문 유출 점검 결과예요. 배포 전 품질 게이트를 통과해야 합니다."),
    "audit": ("준법 감사", ":material/policy:", "RD-05", "준법 감사 로그",
              "전 직원의 AI 사용 기록을 감사합니다. 로그인 토큰(research:read)으로는 열리지 않고, audit:read 를 다시 인가받아야(step-up) 열려요."),
}

ss = st.session_state


def init_session() -> None:
    """매 실행 맨 앞에서 부른다 — 모듈은 프로세스당 한 번만 import 되므로 import 시점에 채우면 두 번째 세션부터 비어 있다."""
    for k, v in {"page": "landing", "token": None, "user": None, "oauth": None, "messages": [], "trace": None,
                 "pending": None, "flash": None, "scroll_top": False, "login_err": None, "audit_err": None, "base": None}.items():
        ss.setdefault(k, v)


def go(page: str) -> None:
    ss.page, ss.scroll_top = page, True
    st.rerun()


def api(method: str, path: str, **kw) -> httpx.Response:
    """Bearer 토큰을 붙여 API 를 부른다. 권한 상승 토큰(10분)이 끝나 401 이 오면 로그인 때 받은 기본 토큰으로 돌아가 한 번 더 부르고,
    기본 토큰까지 만료됐으면 접속 화면으로 돌아간다."""
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    r = httpx.request(method, f"{API}{path}", headers=headers, timeout=30, **kw)
    if r.status_code == 401 and ss.token and ss.base:
        ss.token, ss.oauth, ss.user = ss.base
        ss.base = None
        st.toast("권한 상승(10분)이 끝나 기본 권한으로 돌아왔어요", icon=":material/lock_clock:")
        return api(method, path, **kw)
    if r.status_code == 401 and ss.token:
        ss.login_err = "접속이 만료됐어요. 다시 로그인해 주세요."
        ss.token = ss.user = ss.oauth = None
        _reset_session()
        go("login")
    return r


def get(path: str, default=None):
    try:
        r = api("GET", path)
        return r.json() if r.status_code == 200 else default
    except httpx.HTTPError:
        return default


def persona(username: str) -> dict:
    return next((x for x in PERSONAS if x["username"] == username), PERSONAS[0])


def health() -> dict:
    try:
        return httpx.get(f"{API}/health", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return {}


# ---------------------------------------------------------------- OAuth 2.1 + PKCE
def oauth_login(username: str, password: str, scope: str = "") -> dict:
    """인가 코드 + PKCE 흐름 (Day009). 단계마다 기록해 화면에 보여 준다.

    데모 단순화: 운영에서는 브라우저가 인가 서버의 로그인 페이지로 이동하고 클라이언트는 비밀번호를 볼 수 없다.
    Streamlit Cloud 는 외부 포트가 하나뿐이라 화면 서버가 사용자 에이전트를 겸한다. 흐름(code·verifier·state·aud)은 스펙 그대로다.
    """
    import secrets

    import jwt as pyjwt

    from app.pkce import make_challenge, make_verifier

    verifier, state = make_verifier(), secrets.token_urlsafe(12)
    challenge = make_challenge(verifier)
    steps = [("PKCE", f"verifier 생성 → challenge(S256) {challenge[:16]}…")]
    r = httpx.post(f"{AS_URL}/authorize", follow_redirects=False, timeout=10, data={
        "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": state, "scope": scope, "resource": RESOURCE,
        "username": username, "password": password})
    if r.status_code != 302:
        d = r.json().get("detail", {})
        raise PermissionError((d.get("error_description") or d.get("error")) if isinstance(d, dict) else str(d) or "인가 실패")
    loc = httpx.URL(r.headers["location"])
    code = loc.params.get("code", "")
    if loc.params.get("state") != state or not code:
        raise PermissionError("state 불일치 또는 코드 없음 — CSRF 가능성으로 중단합니다")
    steps.append(("인가 코드", f"{code[:12]}… (1회용 · 60초)"))
    r = httpx.post(f"{AS_URL}/token", timeout=10, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID,
        "code_verifier": verifier, "resource": RESOURCE})
    if r.status_code != 200:
        raise PermissionError(f"토큰 교환 실패: {r.json().get('detail')}")
    data = r.json()
    claims = pyjwt.decode(data["access_token"], options={"verify_signature": False})
    steps.append(("access_token", f"RS256 · aud={claims.get('aud')} · scope={claims.get('scope')}"))
    user = {"username": claims["sub"], "name": claims["name"], "role": claims["role"], "dept": claims["dept"],
            "role_label": ROLE_LABEL[claims["role"]], "scope": claims.get("scope", "")}
    return {"token": data["access_token"], "user": user, "steps": steps}


def _reset_session() -> None:
    ss.messages, ss.trace, ss.pending, ss.audit_err, ss.base = [], None, None, None, None


def login(username: str, password: str) -> str | None:
    """로그인: scope 를 비워 인가받으면 인가 서버가 역할별 기본 로그인 scope 를 준다(화면이 사용자의 역할을 미리 알 필요가 없다).
    시연 직원 카드의 접속 버튼도 시연 비밀번호로 이 경로를 그대로 탄다. 성공하면 리서치 챗으로 이동(rerun), 실패하면 오류 문구."""
    if not username or not password:
        return "아이디와 비밀번호를 입력하세요"
    try:
        res = oauth_login(username, password)
    except httpx.HTTPError:
        return f"인가 서버({AS_URL})에 연결할 수 없어요. 잠시 후 다시 시도하거나 `.api_boot.log` 를 확인하세요."
    except PermissionError as e:
        return f"로그인 실패 — {e}"
    ss.token, ss.user, ss.oauth = res["token"], res["user"], res["steps"]
    _reset_session()
    ss.login_err = None
    ss.flash = f"{res['user']['name']} 님, 리서치 데스크에 접속했어요. {res['user']['role_label']} 권한 안의 자료만 검색돼요."
    go("chat")
    return None


def step_up(scope_needed: str, password: str) -> None:
    """권한 상승(Day016): 비밀번호를 다시 입력받아 403 힌트의 scope 를 더한 토큰을 새로 받는다. 이 토큰은 10분만 유효하다.
    로그인해 둔 화면을 다른 사람이 쓰더라도 민감 권한은 받지 못한다. 역할 상한 밖이면 인가 서버가 거절한다."""
    try:
        res = oauth_login(ss.user["username"], password, " ".join(sorted(set(scope_needed.split()) | set(ss.user["scope"].split()))))
    except (PermissionError, httpx.HTTPError) as e:
        ss.audit_err = f"권한 상승 실패 — {e}"
        st.rerun()
    ss.base = ss.base or (ss.token, ss.oauth, ss.user)   # 10분이 지나면 이 기본 토큰으로 돌아간다
    ss.token, ss.oauth, ss.audit_err = res["token"], res["steps"], None
    ss.user = {**ss.user, "scope": res["user"]["scope"]}
    st.rerun()


def logout() -> None:
    ss.token = ss.user = ss.oauth = None
    _reset_session()
    go("landing")


def clear_history() -> None:
    api("DELETE", "/history")
    ss.messages, ss.trace = [], None
    st.rerun()


def stream_chat(question: str):
    """SSE(/chat/stream) 수신: meta 이벤트는 holder 에, token 은 제너레이터로 흘려보낸다."""
    holder: dict = {}

    def gen():
        try:
            with httpx.stream("POST", f"{API}/chat/stream", json={"question": question},
                              headers={"Authorization": f"Bearer {ss.token}"}, timeout=60) as r:
                if r.status_code != 200:
                    holder["error"] = (r.status_code, r.read().decode("utf-8", "ignore")[:300])
                    return
                event = None
                for line in r.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:].strip())
                        if event == "meta":
                            holder["meta"] = data
                        elif event == "token":
                            yield data
        except httpx.HTTPError as e:
            holder["error"] = (0, str(e))
    return gen, holder


@st.cache_data(ttl=60, show_spinner=False)
def _report(token: str) -> dict | None:
    try:
        r = httpx.get(f"{API}/eval/report", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    except httpx.HTTPError:
        return None
    return r.json() if r.status_code == 200 else None


def report() -> dict | None:
    return _report(ss.token)
