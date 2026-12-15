"""전 페이지 공통 셸 — 상단바(로고·메뉴·사용자)·시세 전광판·플래시·페이지 머리·푸터.

상단바는 st.container(key="sp-topbar", horizontal=True) 하나에 로고·메뉴·버튼을 같은 줄로 넣는다(스크롤해도 붙어 있다).
"""
from __future__ import annotations

import streamlit as st

from sp_client import PAGES, go, logout, persona, ss
from sp_kit import avatar, esc, html, icon, pill, ticker_html, totop


def brand_html(dark: bool = False) -> str:
    return (f'<span class="inline-flex items-center gap-2.5"><span class="sp-mark h-9 w-9"></span><span class="leading-none">'
            f'<b class="block text-[1.2rem] font-black tracking-tight {"text-white" if dark else "text-navy"}">STOCK<i class="not-italic text-gold">PICK</i><span class="ml-1.5 rounded bg-gold px-1.5 py-0.5 align-middle font-mono text-[.6rem] font-extrabold tracking-[.14em] text-navy">RAG</span></b>'
            f'<small class="mt-1 block font-mono text-[.58rem] font-bold tracking-[.2em] {"text-gold-light" if dark else "text-sub"}">RESEARCH DESK</small></span></span>')


def topbar() -> None:
    u = ss.user
    with st.container(key="sp-topbar", horizontal=True, vertical_alignment="center"):
        if st.button("STOCKPICK", key="logo", type="tertiary", help="처음으로"):
            go("chat" if u else "landing")
        if not u:
            if ss.page == "landing":
                html('<nav class="sp-navlinks hidden items-center gap-1 pl-3 lg:flex"><a href="#badge">권한별 답</a><a href="#pipeline">RAG 파이프라인</a>'
                     '<a href="#proof">검증 결과</a><a href="#never">하지 않는 말</a></nav>', width="content")
            st.space("stretch")
            if ss.page != "login" and st.button("데스크 접속", key="top_login", type="primary", icon=":material/badge:"):
                go("login")
        else:
            with st.container(key="sp-nav", horizontal=True, vertical_alignment="center", gap=None):
                for key, (label, ic, *_rest) in PAGES.items():
                    if st.button(label, key=f"nav_{key}", icon=ic, type="primary" if ss.page == key else "tertiary"):
                        go(key)
            st.space("stretch")
            p = persona(u["username"])
            html(f'''<div class="sp-hide-sm flex items-center gap-2.5">{avatar(p, "h-9 w-9 text-[.9rem]")}
              <span class="leading-tight"><b class="block text-sm text-navy">{esc(u["name"])}</b>
              <span class="text-[.78rem] text-sub">{esc(u["dept"])} · {esc(u["role_label"])}</span></span></div>''', width="content")
            if st.button("로그아웃", key="nav_out", type="tertiary", icon=":material/logout:"):
                logout()
    html(ticker_html())


def flash() -> None:
    if ss.flash:
        html(f'<div class="flex items-center gap-3 rounded-xl border border-ok/30 bg-ok-soft px-4 py-3 text-sm font-semibold text-ok">'
             f'{icon("circle-check")}<span>{esc(ss.flash)}</span></div>')
        ss.flash = None


STORE_LABEL = {"postgres": "Postgres", "redis": "Redis", "memory": "메모리"}


def store_label(backend: str | None) -> str:
    """'postgres+redis' → 'Postgres · Redis' (대화 원장 · 대화 맥락)."""
    return " · ".join(STORE_LABEL.get(b, b) for b in backend.split("+")) if backend else "-"


def page_head(page: str, h: dict) -> None:
    """화면 코드가 붙은 페이지 머리 — 오른쪽은 서버 상태(모델·기록 저장소·청크 수)."""
    label, _, code, title, desc = PAGES[page]
    up = bool(h)
    stat = "".join(f'<span class="sp-stat {"on" if up else ""}"><small>{k}</small><b>{esc(v)}</b></span>' for k, v in (
        ("API", "정상" if up else "연결 안 됨"), ("모델", h.get("model") or "-"), ("기록", store_label(h.get("memory"))),
        ("청크", h.get("chunks", 0))))
    html(f'''<div class="sp-pagehead flex flex-wrap items-end justify-between gap-4">
      <div class="min-w-0 max-w-3xl"><div class="flex items-center gap-2"><span class="sp-code">{esc(code)}</span>
        <span class="font-mono text-[.82rem] font-bold uppercase tracking-[.03em] text-sub">{esc(label)}</span></div>
        <h1 class="mt-2 font-display text-[1.6rem] font-black tracking-tight text-navy md:text-[1.95rem]">{esc(title)}</h1>
        <p class="mt-1.5 text-[.9rem] leading-6 text-sub">{esc(desc)}</p></div>
      <div class="flex flex-wrap gap-1.5">{stat}</div></div>''')


def footer() -> None:
    html(f'''<footer class="sp-footer"><div class="mx-auto grid max-w-site gap-8 px-5 py-12 md:grid-cols-[1.4fr_1fr_1fr_1fr] md:px-10">
      <div>{brand_html(dark=True)}<p class="mt-4 max-w-sm text-[.82rem] leading-6 text-[#9aa6c0]">한빛증권(가상) 사내 리서치·공시·규정을 직무 권한에 맞게 찾아
        출처와 함께 답하는 RAG 지식 챗봇. 매매 판단은 하지 않습니다.</p>
        <div class="mt-4 flex flex-wrap gap-1.5">{pill("교육용 가상 데이터", "glass", "flask")}{pill("시세는 연출용", "glass", "tower-broadcast")}</div></div>
      <div><h5>RAG</h5><span>하이브리드 검색 · RRF</span><span>GraphRAG 채널</span><span>리랭킹 · 근거 기준</span><span>인용 검증</span></div>
      <div><h5>보안</h5><span>OAuth 2.1 + PKCE</span><span>문단 단위 권한</span><span>개인정보 마스킹</span><span>step-up 감사</span></div>
      <div><h5>품질</h5><span>골든셋 30문항</span><span>Ragas 4지표</span><span>유출 점검</span><span>품질 게이트</span></div></div>
      <div class="border-t border-white/10"><div class="mx-auto flex max-w-site flex-wrap items-center justify-between gap-2 px-5 py-4 text-[.78rem] text-[#77839d] md:px-10">
        <span>© 2027 STOCKPICK Research Desk · LG CNS AI캠퍼스 RAG 프로젝트 · 투자 권유가 아닙니다</span>
        <span>사진 Unsplash · 아이콘 Font Awesome · 글꼴 Pretendard(눈누) · Noto Serif KR · JetBrains Mono(Google Fonts)</span>{totop()}</div></div></footer>''')
