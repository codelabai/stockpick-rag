"""stockpick-rag 화면. (Day020 Streamlit 채팅 UI, Day008 SSE 수신)

실행: streamlit run ui/app.py   (API 서버가 먼저 떠 있어야 한다: uvicorn app.main:app)
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # app.pkce 등 프로젝트 모듈을 쓰기 위함

API = os.getenv("API_URL", "http://localhost:8000")
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8001")  # OAuth 2.1 인가 서버
st.set_page_config(page_title="STOCKPICK Research Desk", page_icon="▲", layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


@st.cache_resource
def boot_api() -> str:
    """API·인가 서버가 없으면 uvicorn 자식 프로세스로 띄운다. 프로세스당 한 번만 실행된다.

    Streamlit Cloud 처럼 프로세스를 하나만 띄울 수 있는 환경에서도 FastAPI 백엔드와
    OAuth 인가 서버가 실제로 HTTP 로 동작하도록 하기 위한 기동기다. API_URL 이 localhost 가
    아니면(외부 서버를 쓰는 경우) 아무것도 하지 않는다.
    """
    import signal
    import subprocess
    import sys
    import time
    from urllib.parse import urlparse

    def health(url: str) -> dict | None:
        try:
            return httpx.get(f"{url}/health", timeout=1.5).json()
        except (httpx.HTTPError, ValueError):
            return None

    def kill_listener(port: int) -> None:
        """포트를 점유한 프로세스를 종료한다. 컨테이너 재시작 후 살아남는 좀비 정리용."""
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"],
                                   capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    parts = line.split()
                    if parts[3] == "0A" and int(parts[1].split(":")[1], 16) == port:  # 0A = LISTEN
                        inodes.add(parts[9])
            except OSError:
                pass
        if not inodes:
            return
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                for fd in (entry / "fd").iterdir():
                    try:
                        if os.readlink(fd) in {f"socket:[{i}]" for i in inodes}:
                            os.kill(int(entry.name), signal.SIGTERM)
                            break
                    except OSError:
                        continue
            except OSError:
                continue

    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("STOCKPICK_NO_SPAWN"):
        return "external-or-disabled"

    root = Path(__file__).resolve().parent.parent
    import sys as _sys
    if str(root) not in _sys.path:
        _sys.path.insert(0, str(root))
    from app.buildsig import code_hash
    mine = code_hash(root)

    def build_of(h: dict | None) -> str:
        return (h or {}).get("build", "")

    api_h, as_h = health(API), health(AS_URL)
    if build_of(api_h) == build_of(as_h) == mine:
        return "already-running"  # 정품 자식들이 살아 있다 — 채택

    # 좀비(구 버전·무작위 프로세스)를 정리하고 새로 띄운다
    for h, port in ((api_h, url.port or 8000), (as_h, urlparse(AS_URL).port or 8001)):
        if h is not None:
            kill_listener(port)
    time.sleep(2.0)

    # Streamlit Secrets 다리: secrets 는 환경변수가 아니라 st.secrets 로만 들어오므로
    # 자식 프로세스(FastAPI·인가 서버)가 읽을 수 있게 env 로 복사한다. 로컬에 파일이 없으면 조용히 넘어간다.
    env = dict(os.environ)
    try:
        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "REDIS_URL", "DATABASE_URL",
                    "NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD"):
            if key not in env and st.secrets.get(key):
                env[key] = str(st.secrets[key])
    except Exception:
        pass

    log = open(root / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.Popen([sys.executable, "-m", "uvicorn", "app.aserver:app",
                      "--host", "127.0.0.1", "--port", str(urlparse(AS_URL).port or 8001)],
                     cwd=str(root), stdout=log, stderr=log, creationflags=flags, env=env)
    subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                      "--host", "127.0.0.1", "--port", str(url.port or 8000)],
                     cwd=str(root), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(150):
        api_h, as_h = health(API), health(AS_URL)
        if build_of(api_h) == build_of(as_h) == mine:
            return "spawned"
        time.sleep(0.2)
    return "failed"


st.session_state.setdefault("api_boot", boot_api())

PERSONAS = [
    {"username": "kim.pb", "name": "김모란", "dept": "강남PB센터 · PB", "color": "#3d8bff", "initial": "김",
     "can": ["발간 리서치·공시·시황", "투자권유 준칙·정보교류차단 규정", "PB센터 고객 상담 메모"],
     "cannot": ["발간 전 리서치 초안", "목표주가 내부 가정"]},
    {"username": "lee.analyst", "name": "이오리", "dept": "리서치센터 · 애널리스트", "color": "#2ed3a0", "initial": "이",
     "can": ["발간 리서치·공시·시황", "발간 전 리서치 초안", "목표주가 내부 가정"],
     "cannot": ["PB센터 고객 상담 메모"]},
    {"username": "park.comp", "name": "박미금", "dept": "준법감시팀 · 감사", "color": "#f5b942", "initial": "박",
     "can": ["모든 문서 열람 (감사 목적)", "개인정보는 마스킹된 상태로만 열람"], "cannot": []},
]
QUICK = {
    "pb": ["한빛반도체 실적 개선 요인은?", "그 회사 리스크는?", "안정추구형 고객에게 어떤 상품을 안내해야 해?", "한빛반도체 지금 사도 돼?", "솔빛바이오 기술이전 계약 규모는?"],
    "analyst": ["솔빛바이오 임상 3상 체중 감소율은?", "한빛반도체 목표주가 산정 가정은?", "고객 A 포트폴리오 반도체 비중은?"],
    "compliance": ["고객 A 상담 내용은?", "발간 전 리서치 자료를 PB센터에 전달할 수 있어?", "AI 상담 도구 사용 기준은?"],
}
TICKS = [("KOSPI", "3,184.22", 1.20), ("한빛반도체", "128,400", 2.81), ("누리배터리", "212,000", -1.94),
         ("솔빛바이오", "54,300", 0.74), ("다온모빌리티", "31,750", 4.48), ("온새미로푸드", "48,150", -0.31),
         ("USD/KRW", "1,268.0", -0.55), ("KOSDAQ", "912.40", 0.62)]

ss = st.session_state
ss.setdefault("token", None)
ss.setdefault("user", None)
ss.setdefault("messages", [])
ss.setdefault("trace", None)


def api(method: str, path: str, **kw):
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    r = httpx.request(method, f"{API}{path}", headers=headers, timeout=30, **kw)
    if r.status_code >= 400:
        st.error(f"API {path} -> {r.status_code}")
        st.code(r.text[:600])
        st.stop()
    return r


def ticker_html() -> str:
    items = "".join(
        f"<span><b>{n}</b>{p} <span class='{'up' if c > 0 else 'down'}'>{'▲' if c > 0 else '▼'} {abs(c):.2f}%</span></span>"
        for n, p, c in TICKS)
    return f"<div class='ticker-wrap'><div class='ticker'>{items}{items}</div></div>"


def fmt_answer(text: str) -> str:
    out = []
    for line in html.escape(text).splitlines():
        line = re.sub(r"\[(\d+)\]", r"<span class='cite'>\1</span>", line)
        if line.startswith("※"):
            line = f"<span style='color:#8a97b2;font-size:12px'>{line}</span>"
        out.append(line)
    return "<div class='answer'>" + "<br>".join(out) + "</div>"


def badge(category: str) -> str:
    key = category.replace("(", "").replace(")", "")
    return f"<span class='badge b-{key}'>{html.escape(category)}</span>"


def render_sources(cites: list[dict]) -> None:
    for c in cites:
        score = c.get("rerank")
        bar = f"<div class='bar'><i style='width:{min(score, 1) * 100:.0f}%'></i></div>" if score is not None else ""
        st.markdown(
            f"<div class='src'><div class='head'><span><span class='cite'>{c['n']}</span> {html.escape(c['title'])}</span>"
            f"{badge(c['category'])}</div><div class='sub'>{html.escape(c['heading'])} · {c['date']} · {c['chunk_id']}"
            f"{f' · 관련도 {score:.2f}' if score is not None else ''}</div>"
            f"<div class='body'>{html.escape(c['text'])}</div>{bar}</div>", unsafe_allow_html=True)


def render_result(meta: dict, answer: str) -> None:
    if meta.get("rewritten"):
        st.markdown(f"<div class='rewrite'>대화 맥락으로 질문을 보완했어요 → <b>{html.escape(meta['rewritten'])}</b></div>",
                    unsafe_allow_html=True)
    if meta.get("refusal_type") == "solicitation":
        st.markdown(f"<div class='refuse solicit'><div class='ttl'>투자권유 준칙에 따라 답변을 제한했습니다</div>"
                    f"{html.escape(answer).replace(chr(10), '<br>')}</div>", unsafe_allow_html=True)
    elif meta.get("refusal_type") == "no_evidence":
        st.markdown(f"<div class='refuse none'><div class='ttl'>근거 없음 — 추측하지 않습니다</div>"
                    f"{html.escape(answer)}</div>", unsafe_allow_html=True)
    else:
        st.markdown(fmt_answer(answer), unsafe_allow_html=True)
    if meta.get("citations"):
        with st.expander(f"근거 출처 {len(meta['citations'])}건", expanded=meta.get("refusal_type") is None):
            render_sources(meta["citations"])
    u = meta.get("usage")
    if u:
        st.markdown(f"<div class='usage'>모델 {meta['model']} · 입력 {u['input_tokens']} / 출력 {u['output_tokens']} 토큰 · "
                    f"비용 {u['cost_krw']}원 (실제 LLM 사용 시 약 {u['cost_krw_if_gemini']}원)</div>", unsafe_allow_html=True)


def stream_chat(question: str):
    """SSE 를 읽어 답변 조각을 내보내고, 출처 등 메타데이터는 holder 에 담는다."""
    holder: dict = {}

    def gen():
        with httpx.stream("POST", f"{API}/chat/stream", json={"question": question},
                          headers={"Authorization": f"Bearer {ss.token}"}, timeout=60) as r:
            if r.status_code != 200:
                holder["error"] = r.read().decode("utf-8", "ignore")
                yield f"요청 실패 ({r.status_code})"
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
    return gen, holder


# ======================= 로그인 화면 =======================
def login_view():
    st.markdown(ticker_html(), unsafe_allow_html=True)
    st.markdown("<div class='login-title'>근거로 말하는 리서치 데스크, <em>STOCKPICK</em></div>"
                "<div class='login-sub'>한빛증권 사내 리서치·공시·규정을 직무 권한에 맞게 찾아 출처와 함께 답합니다. "
                "체험할 직원을 고르세요. 같은 질문도 권한에 따라 답이 달라집니다.</div>", unsafe_allow_html=True)
    cols = st.columns(3, gap="large")
    for col, p in zip(cols, PERSONAS):
        with col:
            can = "".join(f"<li>{x}</li>" for x in p["can"])
            cannot = "".join(f"<li class='no'>{x}</li>" for x in p["cannot"])
            st.markdown(f"<div class='persona'><div class='avatar' style='background:{p['color']}22;color:{p['color']}'>"
                        f"{p['initial']}</div><h3>{p['name']}</h3><div class='dept'>{p['dept']}</div>"
                        f"<ul>{can}{cannot}</ul></div>", unsafe_allow_html=True)
            if st.button(f"{p['name']}(으)로 시작", key=p["username"], use_container_width=True):
                do_login(p["username"], "demo1234")
    with st.expander("직접 로그인"):
        with st.form("login"):
            u = st.text_input("아이디", "kim.pb")
            pw = st.text_input("비밀번호", "demo1234", type="password")
            if st.form_submit_button("로그인"):
                do_login(u, pw)
    st.markdown("<div class='foot'>모든 회사·종목·고객 정보는 교육용 가상 데이터입니다 · 시세 전광판은 연출용입니다</div>",
                unsafe_allow_html=True)


REDIRECT_URI = "http://localhost:8501/callback"  # 인가 서버에 등록된 값과 정확히 일치해야 한다
CLIENT_ID = "stockpick-ui"
RESOURCE = os.getenv("RESOURCE_URI", "https://stockpick-rag.local/api")


def oauth_login(username: str, password: str, scope: str = "research:read") -> dict:
    """OAuth 2.1 인가 코드 + PKCE 흐름 (Day009). 각 단계를 기록해 화면에 보여 준다.

    데모 단순화: 실제 운영에서는 브라우저가 인가 서버의 로그인 페이지로 리다이렉트되고
    클라이언트는 비밀번호를 볼 수 없다. 여기서는 Streamlit Cloud 의 단일 포트 제약 때문에
    백엔드가 사용자 에이전트 역할을 겸한다. 흐름 자체(code·verifier·state·aud 바인딩)는 스펙 그대로다.
    """
    import secrets as _secrets

    import jwt as _jwt

    from app.pkce import make_challenge, make_verifier

    steps = []
    verifier = make_verifier()
    challenge = make_challenge(verifier)
    state = _secrets.token_urlsafe(12)
    steps.append(f"1. PKCE verifier 생성 → challenge(S256) = {challenge[:18]}…")

    # ① 인가 코드 요청 — 리다이렉트를 따라가지 않고 Location 에서 코드를 읽는다(백엔드가 사용자 에이전트 겸임)
    r = httpx.post(f"{AS_URL}/authorize", follow_redirects=False, timeout=10,
                   data={"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI,
                         "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
                         "scope": scope, "resource": RESOURCE, "username": username, "password": password})
    if r.status_code != 302:
        detail = r.json().get("detail", {})
        if isinstance(detail, dict):
            raise PermissionError(detail.get("error_description") or detail.get("error") or "인가 실패")
        raise PermissionError(str(detail) or "인가 실패")
    loc = httpx.URL(r.headers["location"])
    code = loc.params.get("code", "")
    if loc.params.get("state") != state or not code:
        raise PermissionError("state 불일치 또는 코드 없음 — CSRF 가능성으로 중단합니다")
    steps.append(f"2. 인가 서버가 인가 코드 발급 → code = {code[:14]}… (1회용·60초)")

    # ② 코드 + verifier 를 토큰으로 교환 — verifier 가 없으면 코드를 가로채도 무용지물
    r = httpx.post(f"{AS_URL}/token", timeout=10,
                   data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI,
                         "client_id": CLIENT_ID, "code_verifier": verifier, "resource": RESOURCE})
    if r.status_code != 200:
        raise PermissionError(f"토큰 교환 실패: {r.json().get('detail')}")
    data = r.json()
    claims = _jwt.decode(data["access_token"], options={"verify_signature": False})
    steps.append(f"3. verifier 검증 통과 → 토큰 발급 (RS256, aud={claims.get('aud')}, scope={claims.get('scope')})")
    user = {"username": claims["sub"], "name": claims["name"], "role": claims["role"], "dept": claims["dept"],
            "role_label": {"pb": "PB(자산관리)", "analyst": "리서치 애널리스트", "compliance": "준법감시"}[claims["role"]],
            "scope": claims.get("scope", "")}
    return {"token": data["access_token"], "user": user, "steps": steps}


def do_login(username: str, password: str):
    try:
        result = oauth_login(username, password)
    except httpx.HTTPError:
        hint = "자동 기동에 실패했습니다. `.api_boot.log` 를 확인하세요." if ss.get("api_boot") == "failed" \
            else "먼저 `uvicorn app.aserver:app --port 8001` 과 `uvicorn app.main:app` 을 실행하세요."
        st.error(f"인가 서버({AS_URL})에 연결할 수 없습니다. {hint}")
        return
    except PermissionError as e:
        st.error(str(e))
        return
    ss.token, ss.user, ss.messages, ss.trace = result["token"], result["user"], [], None
    ss.oauth_steps = result["steps"]
    st.rerun()


# ======================= 메인 화면 =======================
def header():
    try:
        h = httpx.get(f"{API}/health", timeout=5).json()
    except httpx.HTTPError:
        h = {}
    pills = [("API", bool(h)), (f"모델 {h.get('model', '-')}", bool(h)), (f"기록 {h.get('memory', '-')}", bool(h)),
             (f"청크 {h.get('chunks', 0)}", bool(h))]
    pill_html = "".join(f"<span class='pill {'on' if ok else ''}'>{t}</span>" for t, ok in pills)
    st.markdown(ticker_html(), unsafe_allow_html=True)
    st.markdown(f"<div class='hero'><div class='brand'><div class='logo'>S</div><div><h1>STOCK<em>PICK</em> Research Desk</h1>"
                f"<p>한빛증권 사내 리서치 지식 챗봇 · 권한 기반 검색 · 출처 인용 · 투자권유 차단</p></div></div>"
                f"<div class='pills'>{pill_html}</div></div>", unsafe_allow_html=True)


def sidebar():
    u = ss.user
    p = next(x for x in PERSONAS if x["username"] == u["username"])
    with st.sidebar:
        can = "<br>".join(f"✓ {x}" for x in p["can"])
        cannot = "<br>".join(f"✕ {x}" for x in p["cannot"])
        st.markdown(f"<div class='me'><div class='nm'>{u['name']}</div><div class='dp'>{u['dept']} · {u['role_label']}</div>"
                    f"<div class='scope'>{can}<br><span style='color:#ff8a8e'>{cannot}</span></div></div>",
                    unsafe_allow_html=True)
        st.caption("추천 질문")
        for q in QUICK[u["role"]]:
            if st.button(q, key=f"q-{q}", use_container_width=True):
                ss.pending = q
        if ss.get("oauth_steps"):
            with st.expander("OAuth 2.1 + PKCE 인증 흐름"):
                for step in ss.oauth_steps:
                    st.caption(step)
        st.divider()
        c1, c2 = st.columns(2)
        if c1.button("대화 지우기", use_container_width=True):
            api("DELETE", "/history")
            ss.messages, ss.trace = [], None
            st.rerun()
        if c2.button("로그아웃", use_container_width=True):
            ss.token = ss.user = None
            st.rerun()


def chat_tab():
    history = st.container()
    question = st.chat_input("예: 누리배터리 투자의견 하향 이유는?") or ss.pop("pending", None)
    with history:
        show_chat(question)


def show_chat(question: str | None):
    if not ss.messages and not question:
        st.markdown("<div class='card' style='color:#8a97b2'>질문을 입력하거나 왼쪽 추천 질문을 눌러 보세요. "
                    "답변의 모든 문장에는 <span class='cite'>1</span> 같은 출처 번호가 붙고, 근거가 없으면 답하지 않습니다.</div>",
                    unsafe_allow_html=True)
    for m in ss.messages:
        with st.chat_message(m["role"]):
            if m["role"] == "user":
                st.markdown(m["content"])
            else:
                render_result(m["meta"], m["content"])
    if not question:
        return
    ss.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        box = st.empty()
        gen, holder = stream_chat(question)
        with box.container():
            text = st.write_stream(gen)
        if "error" in holder:
            box.error(holder["error"])
            return
        meta = holder.get("meta", {})
        box.empty()
        with box.container():
            render_result(meta, text)
    ss.messages.append({"role": "assistant", "content": text, "meta": meta})
    ss.trace = {"question": meta.get("rewritten") or question, **(meta.get("trace") or {})}


def kb_tab():
    data = api("GET", "/documents").json()
    st.markdown(f"<div class='card'>현재 권한으로 열람 가능한 문서 <b style='color:#f5b942'>{data['visible']}건</b>. "
                f"권한 밖 문서는 목록·검색·답변 어디에도 나타나지 않습니다. 개인정보는 색인 전에 마스킹됩니다.</div>",
                unsafe_allow_html=True)
    st.write("")
    docs = data["documents"]
    for row in range(0, len(docs), 3):
        cols = st.columns(3)
        for col, d in zip(cols, docs[row:row + 3]):
            roles = "".join(f"<span class='badge b-role'>{r}</span>" for r in d["roles"])
            lock = f"<span class='badge b-lock'>제한 문단 {d['restricted_chunks']}</span>" if d["restricted_chunks"] else ""
            mask = "".join(f"<span class='badge b-mask'>{k} {v}건 마스킹</span>" for k, v in d["masked"].items())
            hidden = d["chunks"] - d["visible_chunks"]
            hid = f"<div class='meta' style='color:#ff8a8e'>내 권한으로 가려진 문단 {hidden}개</div>" if hidden else ""
            col.markdown(f"<div class='doc'>{badge(d['category'])}{lock}<h4>{html.escape(d['title'])}</h4>"
                         f"<div class='meta'>{d['doc_id']} · {d['date']} · 청크 {d['visible_chunks']}/{d['chunks']} · "
                         f"{Path(d['path']).suffix[1:].upper()}</div>{hid}<div>{roles}{mask}</div>"
                         f"<div class='pv' style='margin-top:8px'>{html.escape(d['preview'])}</div></div>",
                         unsafe_allow_html=True)
        st.write("")


def trace_tab():
    t = ss.trace
    if not t or not t.get("candidates"):
        st.info("리서치 챗에서 질문하면 그 질문의 검색 과정이 여기에 표시됩니다. (투자권유로 거부된 질문은 검색하지 않습니다)")
        return
    cands = t["candidates"]
    st.markdown(f"<div class='card'>질문: <b>{html.escape(t['question'])}</b></div>", unsafe_allow_html=True)
    st.markdown(f"<div class='step'><div><b>① 권한 필터</b>열람 가능 청크 {t['allowed_chunks']}개</div><span>→</span>"
                f"<div><b>② BM25 + 벡터</b>각 상위 10개</div><span>→</span><div><b>③ RRF 융합</b>후보 {len(cands)}개</div>"
                f"<span>→</span><div><b>④ 리랭킹</b>상위 4개 선택</div><span>→</span><div><b>⑤ 근거 기준</b>관련도 0.30 이상만 사용</div></div>",
                unsafe_allow_html=True)
    before = {cid: i for i, cid in enumerate(t["before_rerank"], 1)}
    df = pd.DataFrame([{"최종 순위": i, "RRF 순위": before.get(c["chunk_id"], "-"), "BM25 순위": c["bm25_rank"] or "-",
                        "벡터 순위": c["vector_rank"] or "-", "리랭크 점수": c["rerank"], "문서": c["title"], "섹션": c["heading"]}
                       for i, c in enumerate(cands, 1)])
    st.dataframe(df, hide_index=True, use_container_width=True,
                 column_config={"리랭크 점수": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})
    st.caption("BM25는 종목코드·약어 같은 정확한 단어에, 벡터는 비슷한 표현에 강합니다. RRF로 두 순위를 합친 뒤 리랭커가 질문과의 실제 관련도로 다시 줄을 세웁니다.")


def quality_tab():
    r = api("GET", "/eval/report")
    if r.status_code != 200:
        st.warning("평가 리포트가 없습니다. 터미널에서 `python -m eval.run_eval` 을 실행하세요.")
        return
    rep = r.json()
    s = rep["summary"]
    cards = [("골든셋 통과", f"{s['passed']}/{s['golden_size']}", "25문항", "gold"),
             ("Faithfulness", s["faithfulness"], "목표 0.9+", "good" if s["faithfulness"] >= .9 else ""),
             ("Answer relevancy", s["answer_relevancy"], "목표 0.8+", "good" if s["answer_relevancy"] >= .8 else ""),
             ("Context recall", s["context_recall"], "목표 0.9+", "good" if s["context_recall"] >= .9 else ""),
             ("거부 정확도", s["refusal_accuracy"], "목표 1.0", "good" if s["refusal_accuracy"] == 1 else ""),
             ("정보 유출", f"{s['leak_count']}건", "목표 0건", "good" if s["leak_count"] == 0 else "")]
    for col, (label, value, goal, cls) in zip(st.columns(6), cards):
        col.markdown(f"<div class='metric {cls}'><div class='label'>{label}</div><div class='value'>{value}</div>"
                     f"<div class='goal'>{goal}</div></div>", unsafe_allow_html=True)
    st.write("")
    c1, c2 = st.columns([1, 1])
    with c1:
        st.markdown("##### 검색 방식 비교 (Top-1 정답률 · Recall@4)")
        comp = pd.DataFrame(rep["retrieval_comparison"]).T.rename(columns={"top1": "Top-1", "recall@4": "Recall@4"})
        st.bar_chart(comp, horizontal=True, stack=False, color=["#f5b942", "#2ed3a0"], height=260)
    with c2:
        st.markdown("##### 정보 유출 점검 (권한 밖 질문)")
        st.dataframe(pd.DataFrame([{"역할": l["role"], "질문": l["question"], "결과": "차단" if not l["leaked"] else "유출"}
                                   for l in rep["leak_probes"]]), hide_index=True, use_container_width=True, height=260)
    st.markdown("##### 문항별 결과")
    st.dataframe(pd.DataFrame([{"ID": x["id"], "역할": x["role"], "질문": x["question"], "결과": "통과" if x["pass"] else "실패",
                                "거부": x["refused"] or "-", "인용": ", ".join(x["cited"])} for x in rep["rows"]]),
                 hide_index=True, use_container_width=True)
    st.caption(f"생성 {s['generated_at']} · 모델 {s['model']} · 임베딩 {s['embedder']} · Ragas 지표를 오프라인으로 근사 계산")


if not ss.token:
    login_view()
else:
    header()
    sidebar()
    t1, t2, t3, t4 = st.tabs(["리서치 챗", "지식 베이스", "검색 과정", "품질 대시보드"])
    with t1:
        chat_tab()
    with t2:
        kb_tab()
    with t3:
        trace_tab()
    with t4:
        quality_tab()
