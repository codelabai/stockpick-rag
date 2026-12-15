"""stockpick-rag 화면 — 부팅 · 라우터. (Day020 Streamlit 채팅 UI, Day008 SSE 수신)

실행: streamlit run ui/app.py
API(:8000)·인가 서버(:8001)가 떠 있지 않으면 boot_api() 가 두 서버를 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면 구성 — '리서치 데스크'
  sp_client  세션 · API · OAuth 2.1 + PKCE · step-up · 이동(go)    sp_kit    디자인 자산 · 시세 전광판 · 분류 배지 · 리서치 노트·각주
  sp_shell   상단바 · 페이지 머리 · 푸터                            sp_public 랜딩 · 데스크 접속(로그인)
  sp_work    리서치 챗 · 지식 베이스 · 검색 과정 · 품질 대시보드 · 준법 감사
디자인: Tailwind 유틸리티(ui/tailwind.css, `npm run build:css` 로 생성) + theme.css(위젯·테마 장식) · Pretendard(눈누) · 구글 폰트 · Font Awesome · Unsplash.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx2 as httpx
import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
UI = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(UI))  # sp_* 모듈용. 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="STOCKPICK Research Desk · 증권사 리서치 지식 챗봇", page_icon=str(UI / "assets" / "favicon.png"),
                   layout="wide", initial_sidebar_state="collapsed")

from sp_client import API, AS_URL, PAGES, health, init_session, ss  # noqa: E402
from app.buildsig import code_hash  # noqa: E402
from sp_kit import load_assets  # noqa: E402
from sp_public import landing, login  # noqa: E402
from sp_shell import topbar  # noqa: E402
from sp_work import work  # noqa: E402


@st.cache_resource
def boot_api(mine: str) -> str:
    """API·인가 서버가 없으면 uvicorn 자식 프로세스로 띄운다. 코드 해시(mine)가 바뀔 때만 다시 실행된다.

    - 이미 떠 있는 서버는 /health 의 코드 해시가 지금 코드와 같을 때만 쓴다(재배포 후 살아남은 옛 서버 배제)
    - Streamlit Cloud 의 Secrets 는 환경변수가 아니라 st.secrets 로만 들어오므로 자식 프로세스 환경으로 복사한다
    - API_URL 이 localhost 가 아니면(외부 서버를 쓰는 경우) 아무것도 하지 않는다
    - 코드 해시(mine)를 캐시 키로 받는다 — Streamlit Cloud 는 푸시를 받으면 프로세스를 재시작하지 않고 화면만 다시 그려서, 인자 없이 캐시하면 app/ 이 바뀌어도 옛 API 가 계속 돈다
    """
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse


    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("STOCKPICK_NO_SPAWN"):
        return "external-or-disabled"

    def build_of(u: str) -> str | None:
        try:
            return httpx.get(f"{u}/health", timeout=1.5).json().get("build")
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        """포트를 점유한 프로세스를 종료한다. 컨테이너 재시작 후 살아남는 좀비 정리용."""
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace").stdout  # 한글 Windows 머리글(cp949) 대비
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:  # 0A = LISTEN
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    ports = {API: url.port or 8000, AS_URL: urlparse(AS_URL).port or 8001}
    builds = {u: build_of(u) for u in ports}
    if all(b == mine for b in builds.values()):
        return "already-running"  # 정품 자식들이 살아 있다 — 채택
    for u, b in builds.items():
        if b is not None:  # 옛 버전 서버가 포트를 쥐고 있다
            kill_port(ports[u])
    time.sleep(1.5)
    env = dict(os.environ)
    try:
        for key, val in st.secrets.items():
            if key not in env and isinstance(val, (str, int, float, bool)) and str(val):
                env[key] = str(val)
    except Exception:  # 로컬에 secrets.toml 이 없으면 조용히 넘어간다
        pass
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, u in (("app.aserver:app", AS_URL), ("app.main:app", API)):
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(ports[u])],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(200):
        if all(build_of(u) == mine for u in ports):
            return "spawned"
        time.sleep(0.2)
    return "failed"


BOOT = boot_api(code_hash(ROOT))
init_session()
load_assets()

if ss.token and ss.page not in PAGES:
    ss.page = "chat"
elif not ss.token and ss.page in PAGES:
    ss.page = "landing"
topbar()
if ss.scroll_top:  # 화면을 바꾸면 Streamlit 은 스크롤 위치를 그대로 두므로 맨 위로 올린다
    ss.scroll_top = False
    st.html("<script>document.querySelector('[data-testid=stMain]')?.scrollTo({top: 0})</script>", unsafe_allow_javascript=True)
if BOOT == "failed":
    st.error("API·인가 서버 자동 기동에 실패했어요. 저장소 루트의 `.api_boot.log` 를 확인하세요.")
if not ss.token and ss.page == "login":
    login()
elif not ss.token:
    landing()
else:
    work(ss.page, health())
