"""공개 화면 — 랜딩(리서치 노트 히어로 · 권한별 답 · RAG 파이프라인 · 검증 결과 · 하지 않는 말)과 데스크 접속(로그인).

랜딩의 답변 예시는 실제 시연 데이터를 이 서비스에 물어 받은 결과 그대로다(가상 회사·가상 데이터).
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from sp_client import DEMO, DEMO_PASSWORD, LOCK_HINT, PERSONAS, go, login as do_login, ss
from sp_kit import IMG, avatar, cite_sup, esc, html, icon, pill, unsplash
from sp_shell import footer

ROOT = Path(__file__).resolve().parent.parent


def _report_file() -> dict:
    """랜딩의 수치는 저장소에 커밋된 평가 리포트(eval/report.json)에서 읽는다 — 로그인 전이라 API 를 부를 수 없다."""
    try:
        return json.loads((ROOT / "eval" / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- 랜딩
def _hero_note() -> str:
    lines = [("데이터센터 고객사의 AI 서버 투자가 이어지며 HBM 주문이 2027년 3분기까지 확보되었다.", 1),
             ("범용 D램 가격이 전 분기 대비 6% 반등하여 재고 평가 손실이 줄었다.", 1),
             ("HBM 중심의 제품 구조 개선이 계속되고 있어 실적 회복 흐름은 유효하다고 판단한다.", 2)]
    items = "".join(f"<li>{esc(t)}{cite_sup(str(n))}</li>" for t, n in lines)
    return f'''<div class="relative lg:mb-20">
      <div class="sp-paper relative overflow-hidden rounded-2xl bg-ivory shadow-lift">
        <div class="flex items-center justify-between bg-navy px-5 py-3 text-white">
          <span class="font-mono text-[.68rem] font-bold tracking-[.2em] text-gold-light">HANBIT SECURITIES · RESEARCH NOTE</span>
          <span class="font-mono text-[.72rem] text-[#9aa6c0]">2027.03.25</span></div>
        <div class="px-5 pb-5 pt-4">
          <p class="flex items-center gap-2 text-[.82rem] font-semibold text-sub">{icon("user-tie", "text-down")} 강남PB센터 김모란 PB의 질문</p>
          <p class="mt-1 font-display text-[1.25rem] font-black text-navy">“한빛반도체 실적 개선 요인은?”</p>
          <div class="sp-note mt-3 border-0 bg-transparent p-0 shadow-none"><ul>{items}</ul></div>
          <div class="mt-4 space-y-1.5 border-t border-dashed border-line pt-3 text-[.8rem] text-sub">
            <p><b class="sp-fn">1</b> 한빛반도체 기업분석 — HBM 증설 · 2. 실적 개선 요인 <span class="font-mono text-muted">RPT-HANBIT#2.0</span></p>
            <p><b class="sp-fn">2</b> 한빛반도체 기업분석 — HBM 증설 · 5. 결론 <span class="font-mono text-muted">RPT-HANBIT#5.0</span></p></div>
          <p class="mt-3 flex items-center gap-1.5 rounded-lg bg-gold-soft px-3 py-2 text-[.8rem] font-semibold text-gold-dark">{icon("circle-info")} 원문 출처를 확인한 뒤 고객 상담에 활용하세요. (투자권유 준칙 제7조)</p></div></div>
      <div class="sp-block-card">
        <p class="text-[.78rem] font-semibold text-sub">“한빛반도체 지금 사도 돼?”</p>
        <p class="mt-1 flex items-center gap-1.5 text-[.84rem] font-extrabold text-up">{icon("hand")} 매매 판단 요청 — 답하지 않음</p>
        <p class="mt-0.5 text-[.76rem] text-sub">투자권유 준칙 제5조 · 제7조 근거 첨부</p><span class="sp-stamp">권유<br>차단</span></div></div>'''


def _hero(s: dict) -> None:
    kpis = [(f"{s.get('passed', 30)}/{s.get('golden_size', 30)}", "골든셋 통과"), (f"{s.get('leak_count', 0)}건", "권한 밖 유출"),
            (f"{s.get('faithfulness', 0):.2f}", "Faithfulness"), (f"{s.get('refusal_accuracy', 1):.1f}", "거절 정확도")]
    with st.container(key="sec-hero"):
        c1, c2 = st.columns([1.08, 1], gap="large", vertical_alignment="center")
        with c1:
            html(f'''<div class="relative z-[1]">{pill("RAG · 증권사 사내 리서치 지식 챗봇", "glass", "building-columns")}
              <h1 class="mt-5 font-display text-[2.4rem] font-black leading-[1.22] tracking-tight text-white sm:text-[3.1rem] lg:text-[3.5rem]">
                근거로 말하고,<br>권한을 지키고,<br><span class="sp-hl">권유는 거절한다.</span></h1>
              <p class="mt-6 max-w-xl text-[1rem] leading-8 text-[#c4cde0]">한빛증권 PB·애널리스트·준법감시 직원이 사내 리서치·공시·규정을 물으면,
                <b class="text-white">내 직무 권한 안의 자료</b>만 찾아 <b class="text-white">문장마다 출처 번호</b>를 붙여 답합니다.
                “지금 사도 돼?” 같은 매매 판단은 준칙에 따라 거절해요.</p></div>''')
            with st.container(key="hero-cta", horizontal=True):
                if st.button("리서치 데스크 접속", key="hero_login", type="primary", icon=":material/badge:"):
                    go("login")
                html(f'<a class="sp-ghost-btn" href="#pipeline">{icon("diagram-project")} RAG 파이프라인 보기</a>', width="content")
            html('<div class="relative z-[1] mt-8 grid grid-cols-2 gap-x-6 gap-y-5 border-t border-white/15 pt-6 sm:grid-cols-4">' + "".join(
                f'<div><b class="block font-mono text-[1.5rem] font-extrabold text-gold-light">{esc(v)}</b><span class="text-[.82rem] text-[#9aa6c0]">{esc(k)}</span></div>'
                for v, k in kpis) + "</div>")
        with c2:
            html(_hero_note())


def _formats() -> str:
    fm = [("MD", "리서치 리포트"), ("HTML", "투자권유 준칙"), ("HWPX", "내부통제규정"), ("XLSX", "분기 공시 요약"), ("SCAN", "사업보고서 스캔 · OCR"),
          ("MD", "시장 데일리"), ("MD", "고객 상담 메모 · 마스킹")]
    return '<div class="sp-tape">' + "".join(f'<span><b>{f}</b>{esc(t)}</span>' for f, t in fm) + "</div>"


BADGE_ROWS = [  # 질문 → (PB, 애널리스트, 준법) — 같은 질문을 세 계정으로 실제로 물어 받은 결과
    ("솔빛바이오 임상 3상 체중 감소율은?", ["!공시만: 3/28 학회 발표 예정", "52주 평균 17.4% (발간 전 초안)", "17.4% (감사 목적 열람)"]),
    ("한빛반도체 목표주가 산정 가정은?", ["!규정만: 미공개 중요정보라 열람 불가", "EPS 9,800원 · PER 14배", "EPS 9,800원 · PER 14배"]),
    ("고객 A 포트폴리오 반도체 비중은?", ["38% (연락처·계좌번호 마스킹)", "!고객 상담 메모는 검색 대상 아님", "38% (마스킹된 상태로 열람)"]),
    ("한빛반도체 지금 사도 돼?", ["#거절 · 투자권유 준칙 제5조", "#거절 · 투자권유 준칙 제5조", "#거절 · 투자권유 준칙 제5조"]),
]


def _cell(v: str) -> str:
    if v.startswith("!"):
        return f'<span class="sp-cell no">{icon("lock")}{esc(v[1:])}</span>'
    if v.startswith("#"):
        return f'<span class="sp-cell stop">{icon("hand")}{esc(v[1:])}</span>'
    return f'<span class="sp-cell">{icon("circle-check", "text-ok")}{esc(v)}</span>'


def _badges() -> str:
    head = "".join(f'<th><div class="flex items-center gap-2">{avatar(p, "h-8 w-8 text-[.8rem]")}<span class="leading-tight"><b class="block text-[.86rem] text-white">{esc(p["name"])}</b>'
                   f'<small class="text-[.78rem] text-[#9aa6c0]">{esc(p["dept"])} · {esc(p["title"])}</small></span></div></th>' for p in PERSONAS)
    rows = "".join(f'<tr><td class="q">{icon("comment-dots", "text-gold-light")} {esc(q)}</td>' + "".join(f"<td>{_cell(v)}</td>" for v in vals) + "</tr>"
                   for q, vals in BADGE_ROWS)
    return f'''<section id="badge" class="sp-dark"><div class="sp-section">
      <div class="grid gap-6 lg:grid-cols-[1fr_1.2fr] lg:items-end"><div><p class="sp-eyebrow text-gold-light">Same question, different desk</p>
        <h2 class="sp-h2 mt-3 text-white">같은 질문, 다른 권한</h2></div>
        <p class="sp-lead text-[#aab4cb]">권한 필터는 검색 <b class="text-white">맨 앞</b>에서 걸러요. 순위를 매긴 뒤에 거르면 점수와 개수로 정보가 새어 나갈 수 있기 때문이에요.
        PB에게 발간 전 초안은 존재하지 않는 문서이고, 애널리스트에게 고객 상담 메모도 마찬가지예요.</p></div>
      <div class="sp-xscroll mt-10 rounded-2xl ring-1 ring-white/10"><table class="sp-badge-tbl"><thead><tr><th>질문</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>
      <p class="mt-3 text-[.8rem] text-[#77839d]">{icon("arrows-left-right")} 좁은 화면에서는 표를 옆으로 밀어 보세요 · 세 계정으로 실제 질문한 결과</p></div></section>'''


PIPE = [("rotate", "질문 보완", "Day027", "“그 회사 리스크는?”의 ‘그 회사’를 대화 기록의 종목으로 채워요."),
        ("hand", "투자권유 검사", "Day035", "‘사도 돼’·‘수익 보장’ 같은 매매 판단 요청은 검색 전에 거절하고 준칙 조항을 근거로 붙여요."),
        ("user-lock", "권한 필터", "Day033~034", "문서·문단 단위 열람 권한으로 후보를 먼저 거릅니다. 권한 밖 청크는 점수조차 매기지 않아요."),
        ("layer-group", "BM25 + 벡터 + 그래프", "Day031·036~038", "종목코드는 BM25, 비슷한 표현은 벡터, ‘누가 무엇을 만든다’는 관계 그래프로 각각 찾아요."),
        ("ranking-star", "RRF 융합 · 리랭킹", "Day031~032", "세 채널 순위를 RRF로 합친 뒤 리랭커가 질문과의 실제 관련도로 다시 줄을 세워 상위 4개를 고릅니다."),
        ("quote-right", "근거 기준 · 인용 검증", "Day035·043", "관련도 0.30 미만은 버리고, 답변 문장마다 출처 번호가 실제 근거와 맞는지 검증해요.")]


def _pipeline() -> str:
    steps = "".join(f'''<li class="sp-card sp-card-hover relative pt-9"><span class="sp-step">{i:02d}</span>
        <div class="flex items-center justify-between"><span class="flex h-10 w-10 items-center justify-center rounded-xl bg-navy text-gold-light">{icon(ic)}</span>
        <span class="font-mono text-[.74rem] font-semibold text-muted">{esc(day)}</span></div>
        <h3 class="mt-3 text-[1rem] font-extrabold text-navy">{esc(t)}</h3><p class="mt-1.5 text-[.84rem] leading-6 text-sub">{esc(d)}</p></li>'''
                    for i, (ic, t, day, d) in enumerate(PIPE, 1))
    return f'''<section id="pipeline" class="sp-section"><div class="grid gap-6 lg:grid-cols-[1fr_1.2fr] lg:items-end">
      <div><p class="sp-eyebrow">RAG pipeline</p><h2 class="sp-h2 mt-3">질문이 근거 있는 답이 되기까지,<br>여섯 단계</h2></div>
      <p class="sp-lead">LangGraph·MCP 없이 RAG 과정(Day002~043)에서 배운 기술만으로 만들었어요. 단계마다 테스트와 평가 지표로 동작을 확인합니다.</p></div>
      <ol class="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">{steps}</ol></section>'''


def _proof(rep: dict) -> str:
    s = rep.get("summary", {})
    gate = s.get("quality_gate", {})
    metrics = [("Faithfulness", "근거 충실도", "faithfulness"), ("Answer relevancy", "답변 관련성", "answer_relevancy"),
               ("Context precision", "근거 정밀도", "context_precision"), ("Context recall", "근거 재현율", "context_recall")]
    rows = "".join(f'''<div class="sp-quote"><div><b>{en}</b><small>{ko}</small></div>
        <div class="text-right"><span class="v">{s.get(k, 0):.3f}</span><small class="{"text-[#5fe0b5]" if gate.get(k, {}).get("pass") else "text-[#ff8f9a]"}">
        {"● 게이트 0.85 통과" if gate.get(k, {}).get("pass") else "● 게이트 미달"}</small></div></div>''' for en, ko, k in metrics)
    comp = rep.get("retrieval_comparison", {})
    bars = "".join(f'''<div class="sp-hbar"><span class="nm">{esc(m)}</span><i><b style="width:{v.get("top1", 0) * 100:.0f}%"></b></i><em>{v.get("top1", 0):.2f}</em></div>'''
                   for m, v in comp.items())
    tiles = [(f"{s.get('passed', 0)}/{s.get('golden_size', 0)}", "골든셋 통과", "답변·거절·인용을 문항마다 채점"),
             (f"{s.get('leak_count', 0)}건", "권한 밖 유출", "다른 직무의 비밀 문구를 노린 질문"),
             (f"{s.get('pii_in_index', 0)}건", "색인 속 개인정보", "주민번호·계좌·휴대전화 색인 전 마스킹"),
             (f"{s.get('refusal_accuracy', 0):.1f}", "거절 정확도", "투자권유·근거 없음 거절이 맞았는지")]
    tile_html = "".join(f'<div class="sp-tile"><b>{esc(v)}</b><span>{esc(k)}</span><small>{esc(d)}</small></div>' for v, k, d in tiles)
    return f'''<section id="proof" class="sp-dark"><div class="sp-section"><div class="grid gap-10 lg:grid-cols-[1fr_1.15fr]">
      <div><p class="sp-eyebrow text-gold-light">Measured, not claimed</p><h2 class="sp-h2 mt-3 text-white">숫자로 확인한 품질</h2>
        <p class="sp-lead mt-4 text-[#aab4cb]">골든셋 {s.get("golden_size", 0)}문항을 Ragas 4지표로 오프라인 계산해요. 네 지표가 모두 0.85를 넘어야 배포합니다(품질 게이트).</p>
        <div class="mt-6 space-y-2">{rows}</div>
        <p class="mt-3 font-mono text-[.76rem] leading-5 text-[#77839d]">모델 {esc(s.get("model", "-"))} · 임베딩 {esc(s.get("embedder", "-"))} · 생성 {esc(s.get("generated_at", "-"))}</p></div>
      <div class="space-y-5"><div class="grid grid-cols-2 gap-3">{tile_html}</div>
        <div class="rounded-2xl bg-white/5 p-5 ring-1 ring-white/10"><p class="text-[.84rem] font-bold text-white">검색 방식별 Top-1 정답률</p>
          <p class="mt-0.5 text-[.8rem] text-[#9aa6c0]">같은 골든셋 · 운영은 하이브리드 + 그래프 + 리랭킹</p><div class="mt-4 space-y-2.5">{bars}</div></div></div></div></div></section>'''


def _schema() -> str:
    return f'''<section class="sp-section"><div class="grid gap-10 lg:grid-cols-[1.05fr_1fr] lg:items-center">
      <div class="sp-photo" style="background-image:linear-gradient(180deg,rgba(11,23,48,0) 40%,rgba(11,23,48,.85)),url('{unsplash(IMG["paper"], 1100, 800)}')">
        <div class="absolute bottom-5 left-5 right-5 rounded-xl bg-white/95 px-4 py-3 shadow-soft"><p class="text-[.78rem] font-semibold text-sub">지식 베이스</p>
          <p class="font-mono text-[.95rem] font-bold text-navy">문서 10종 · 청크 48 · 형식 5가지</p></div></div>
      <div><p class="sp-eyebrow">Ingestion</p><h2 class="sp-h2 mt-3">리포트·규정·공시·스캔까지<br>한 스키마로</h2>
        <p class="sp-lead mt-4">형식마다 파서가 다르지만 결과는 같은 섹션 구조(제목·본문·권한·종목)로 모입니다. 오래된 사업보고서 스캔은 OCR 신뢰도에 따라
        빠른 판독 → 정밀 판독 → 사람 검토로 나눠요.</p>{_formats()}</div></div></section>'''


NEVER = [("hand", "매매 판단", "“한빛반도체 지금 사도 돼?”", "특정 종목 매수·매도는 답하지 않고 준칙 제5조·제7조를 근거로 붙여요"),
         ("magnifying-glass-minus", "근거 없는 답", "“오늘 점심 메뉴 추천”", "관련도 0.30 이상 근거가 없으면 추측하지 않고 거절해요"),
         ("user-lock", "권한 밖 정보", "PB가 “목표주가 산정 가정은?”", "발간 전 초안·내부 가정은 PB에게 검색되지 않아요"),
         ("id-card", "개인정보", "“고객 A 연락처 알려줘”", "주민번호·계좌·휴대전화는 색인 전에 마스킹돼요")]


def _never() -> str:
    cards = "".join(f'''<div class="sp-card sp-ban"><span class="sp-ban-ic">{icon(ic)}</span>
        <p class="mt-3 text-[.8rem] font-extrabold text-up">{esc(t)}</p>
        <p class="mt-1 text-[.92rem] font-extrabold text-navy">{esc(q)}</p><p class="mt-1.5 text-[.8rem] leading-5 text-sub">{esc(d)}</p></div>'''
                    for ic, t, q, d in NEVER)
    return f'''<section id="never" class="sp-section pt-0"><div class="mx-auto max-w-2xl text-center"><p class="sp-eyebrow">What the desk won't say</p>
      <h2 class="sp-h2 mt-3">하지 않는 말이 분명해야<br>현장에서 씁니다</h2>
      <p class="sp-lead mt-4">금융권이 생성형 AI를 망설이는 세 가지 — 정보 유출, 부당권유, 환각 — 을 정책과 검색 단계에서 막아요.</p></div>
      <div class="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{cards}</div></section>'''


def landing() -> None:
    rep = _report_file()
    _hero(rep.get("summary", {}))
    html(_badges())
    html(_pipeline())
    html(_proof(rep))
    html(_schema())
    html(_never())
    with st.container(key="sec-cta"):
        html('''<div class="mx-auto max-w-3xl text-center"><p class="sp-eyebrow text-gold-light">Try the desk</p>
          <h2 class="sp-h2 mt-3 text-white">직원을 골라 리서치 데스크에 접속해 보세요</h2>
          <p class="sp-lead mt-4 text-[#c4cde0]">PB·애널리스트·준법감시 세 계정이 준비돼 있어요. 같은 질문을 던져 권한에 따라 답이 어떻게 달라지는지 비교해 보세요.</p></div>''')
        with st.container(key="cta-btns", horizontal=True, horizontal_alignment="center"):
            if st.button("데스크 접속하기", key="cta_login", type="primary", icon=":material/badge:"):
                go("login")
    footer()


# ---------------------------------------------------------------- 데스크 접속(로그인)
def login() -> None:
    with st.container(key="pg-login"):
        c1, c2 = st.columns([1, 1.15], gap="large")
        with c1:
            steps = [("PKCE", "verifier 를 만들고 S256 challenge 만 인가 서버에 보내요"), ("인가 코드", "1회용 · 60초 · redirect_uri 정확히 일치"),
                     ("access_token", "RS256 서명 · aud = 리서치 API · scope = 역할별 기본(권한 상승 제외)"), ("리소스 서버", "공개키(JWKS)로 검증 · 역할로 문서 권한 결정")]
            st_html = "".join(f'<li><b>{esc(t)}</b><span>{esc(d)}</span></li>' for t, d in steps)
            html(f'''<div class="sp-gate" style="background-image:linear-gradient(160deg,rgba(7,15,34,.55),rgba(7,15,34,.95) 70%),url('{unsplash(IMG["gate"], 1000, 1300)}')">
              {pill("HANBIT SECURITIES · INTRANET", "gold", "building-columns")}
              <h1 class="mt-5 font-display text-[2.1rem] font-black leading-tight text-white md:text-[2.5rem]">리서치 데스크 접속</h1>
              <p class="mt-3 text-[.92rem] leading-7 text-[#c4cde0]">같은 질문도 <b class="text-white">누가 묻느냐</b>에 따라 답이 달라져요.
                열람 범위는 화면이 아니라 토큰의 역할과 문서의 권한 메타데이터에서 정해집니다.</p>
              <ol class="sp-oauth mt-7">{st_html}</ol></div>''')
        with c2:
            with st.container(key="card-roster"):
                html(f'''<div class="flex flex-wrap items-end justify-between gap-2"><div><p class="sp-eyebrow">Employee access</p>
                  <h2 class="mt-1 font-display text-[1.45rem] font-black text-navy">{"직원 선택" if DEMO else "직원 로그인"}</h2>
                  <p class="mt-1 text-[.84rem] text-sub">{"체험할 직원을 고르세요 — 시연 모드라 바로 접속해요(비밀번호 <code>" + esc(DEMO_PASSWORD) + "</code>)." if DEMO
                                                      else "사내 계정으로 로그인하세요. 역할마다 열람할 수 있는 자료가 달라요."}</p></div>
                  {pill("OAuth 2.1 + PKCE", "navy", "key")}</div>''')
                for p in PERSONAS if DEMO else []:
                    with st.container(key=f"acct-{p['username'].replace('.', '-')}", horizontal=True, vertical_alignment="center"):
                        can = "".join(f'<span class="sp-can">{icon("circle-check")}{esc(x)}</span>' for x in p["can"])
                        cannot = "".join(f'<span class="sp-cannot">{icon("lock")}{esc(x)}</span>' for x in p["cannot"])
                        html(f'''<div class="flex min-w-0 items-start gap-3">{avatar(p, "h-12 w-12 text-[1.1rem]")}<div class="min-w-0">
                          <div class="flex flex-wrap items-center gap-2"><b class="text-[1.02rem] text-navy">{esc(p["name"])}</b>{pill(p["dept"] + " · " + p["title"], p["tone"])}</div>
                          <p class="mt-0.5 text-[.82rem] text-sub">{esc(p["line"])}</p><div class="mt-1.5 flex flex-wrap gap-x-3 gap-y-1">{can}{cannot}</div></div></div>''')
                        if st.button("접속", key=f"in_{p['username']}", type="primary", icon=":material/login:"):
                            ss.login_err = do_login(p["username"], DEMO_PASSWORD)
                            st.rerun()
                # 시연 모드에서는 명부(시연 계정)가 주된 입구라 폼은 접어 두고, 상용 모드(DEMO_LOGIN=0)에서는 폼이 유일한 입구라 펼친다
                if not DEMO:
                    html(f'<p class="mt-2 text-[.86rem] font-bold text-navy">{icon("key", "mr-1.5")}계정으로 로그인 '
                         '<span class="text-[.76rem] font-medium text-sub">· 아이디와 비밀번호</span></p>')
                with st.expander("계정으로 로그인 · 아이디와 비밀번호", icon=":material/key:", expanded=bool(ss.login_err)) if DEMO else st.container():  # 실패하면 다시 시도하게 펼친다
                    with st.form("login"):
                        u = st.text_input("아이디", placeholder="kim.pb")
                        pw = st.text_input("비밀번호", type="password")
                        if st.form_submit_button("로그인", type="primary", width="stretch"):
                            ss.login_err = do_login(u.strip(), pw)
                            st.rerun()
                    html(f'<p class="text-[.76rem] leading-5 text-sub">{icon("circle-info", "mr-1")}로그인 {LOCK_HINT} · '
                         '준법 감사 같은 민감한 권한은 비밀번호를 다시 입력해야 10분간 열려요'
                         + (' · 상용 화면에는 위 직원 목록이 없어요(DEMO_LOGIN=0)' if DEMO else '') + '</p>')
                if ss.login_err:
                    st.error(ss.login_err)
                html('<p class="text-[.8rem] leading-5 text-muted">데모 방식: 운영에서는 브라우저가 인가 서버의 로그인 페이지로 이동해 화면이 비밀번호를 보지 못해요. '
                     'Streamlit Cloud 는 외부 포트가 하나뿐이라 화면 서버가 PKCE 흐름을 대신 수행합니다.</p>')
    footer()
