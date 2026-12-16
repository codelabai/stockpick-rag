"""로그인 후 화면 — 리서치 챗 · 지식 베이스 · 검색 과정 · 품질 대시보드 · 준법 감사(step-up)."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd
import streamlit as st

from sp_client import DEMO, DEMO_PASSWORD, QUICK, api, clear_history, get, go, persona, report, ss, step_up, stream_chat
from sp_kit import ASSETS, CAT, answer_html, avatar, cat_badge, esc, fmt_chip, html, icon, pill, refusal_html, sources_html
from sp_shell import flash, footer, page_head

BOT_AVATAR = str(ASSETS / "favicon.png")
MIN_EVIDENCE = 0.30  # app.config.settings.min_evidence 와 같은 값(화면 표시용)


# ---------------------------------------------------------------- 리서치 챗
def render_result(meta: dict, answer: str) -> None:
    if meta.get("rewritten"):
        html(f'<p class="sp-rewrite">{icon("rotate")} 대화 맥락으로 질문을 보완했어요 → <b>{esc(meta["rewritten"])}</b></p>')
    kind = meta.get("refusal_type")
    html(refusal_html(kind, answer, meta.get("matched")) if kind else answer_html(answer))
    cites = meta.get("citations") or []
    if cites:
        label = "근거 규정" if kind == "solicitation" else "근거 출처"
        with st.expander(f"{label} {len(cites)}건", icon=":material/format_quote:", expanded=kind is None):
            html(sources_html(cites))
    u = meta.get("usage")
    if u:
        html(f'<p class="sp-usage">{icon("microchip")} {esc(meta.get("model"))} · 입력 {u["input_tokens"]} / 출력 {u["output_tokens"]} 토큰 · '
             f'비용 {u["cost_krw"]}원 (실제 LLM 사용 시 약 {u["cost_krw_if_gemini"]}원)</p>')
    if meta.get("notice"):
        html(f'<p class="sp-usage text-gold-dark">{icon("circle-info")}<span class="min-w-0 flex-1">AI 연결 안내: {esc(meta["notice"])}</span></p>')
    rp = meta.get("replaced")
    if rp:  # LLM 초안을 걸러내고 원문 발췌로 바꾼 경우 — 오류가 아니라 안전장치가 작동한 기록
        html(f'<p class="sp-usage text-gold-dark">{icon("shield-halved")}<span class="min-w-0 flex-1">AI 초안({esc(rp["draft_model"])})이 인용 검증을 통과하지 못해 '
             '근거 문장을 그대로 옮긴 답으로 바꿨어요. 위 답변의 문장은 모두 출처 원문과 일치해요.</span></p>')
        with st.expander("걸러낸 초안의 검증 기록", icon=":material/rule:"):
            html("<div class='sp-usage'>" + "<br>".join(f"· {esc(n)}" for n in rp["notes"]) + "</div>")
    if meta.get("issues"):
        html(f'<p class="sp-usage text-up">{icon("triangle-exclamation")}<span class="min-w-0 flex-1">인용 검증 메모: {esc(" · ".join(meta["issues"]))}</span></p>')


def _ask(question: str) -> None:
    ss.messages.append({"role": "user", "content": question})
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(question)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        box = st.empty()
        gen, holder = stream_chat(question)
        with box.container():
            text = st.write_stream(gen)
        if "error" in holder:
            code, body = holder["error"]
            box.error(f"요청 실패 ({code or '연결 오류'}) — {body}")
            ss.messages.pop()
            return
        meta = holder.get("meta", {})
        box.empty()
        with box.container():
            render_result(meta, text)
    ss.messages.append({"role": "assistant", "content": text, "meta": meta})
    ss.trace = {"question": meta.get("rewritten") or question, **(meta.get("trace") or {})}


def chat_page() -> None:
    u = ss.user
    p = persona(u["username"])
    c1, c2 = st.columns([1.75, 1], gap="large")
    with c1:
        with st.container(key="card-chat"):
            question = ss.pop("pending", None)
            if not ss.messages and not question:
                html('''<div class="sp-hello"><span class="sp-mark h-12 w-12"></span><div><p class="font-display text-[1.25rem] font-black text-navy">무엇을 찾아 드릴까요?</p>
                  <p class="mt-1 text-[.86rem] leading-6 text-sub">답변의 모든 문장에는 <sup class="sp-cite">1</sup> 같은 각주 번호가 붙고, 근거가 없으면 답하지 않아요.
                  오른쪽 추천 질문을 누르거나 아래에 직접 입력하세요.</p></div></div>''')
            for m in ss.messages:
                with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else BOT_AVATAR):
                    if m["role"] == "user":
                        st.markdown(m["content"])
                    else:
                        render_result(m["meta"], m["content"])
            if question:
                _ask(question)
            typed = st.chat_input("예: 누리배터리 투자의견 하향 이유는?")
            if typed:
                ss.pending = typed
                st.rerun()
    with c2:
        with st.container(key="card-side"):
            can = "".join(f'<li class="sp-can">{icon("circle-check")}{esc(x)}</li>' for x in p["can"])
            cannot = "".join(f'<li class="sp-cannot">{icon("lock")}{esc(x)}</li>' for x in p["cannot"])
            html(f'''<div class="sp-idcard"><div class="flex items-center gap-3">{avatar(p, "h-12 w-12 text-[1.1rem]")}<div class="min-w-0">
              <b class="block text-[1.02rem] text-white">{esc(u["name"])}</b><span class="text-[.8rem] text-[#aab4cb]">{esc(u["dept"])} · {esc(u["role_label"])}</span></div></div>
              <p class="mt-3 font-mono text-[.76rem] font-bold tracking-[.04em] text-gold-light">열람 범위 · SCOPE {esc(u.get("scope", ""))}</p>
              <ul class="mt-2 space-y-1">{can}{cannot}</ul></div>''')
            html(f'<p class="sp-side-h">{icon("lightbulb")} 추천 질문</p>')
            with st.container(key="quick"):
                for q in QUICK[u["role"]]:
                    if st.button(q, key=f"q-{q}", width="stretch"):
                        ss.pending = q
                        st.rerun()
            if ss.oauth:
                with st.expander("OAuth 2.1 + PKCE 인증 흐름", icon=":material/key:"):
                    html('<ol class="sp-oauth light">' + "".join(f'<li><b>{esc(k)}</b><span>{esc(v)}</span></li>' for k, v in ss.oauth) + "</ol>")
            with st.container(horizontal=True, key="side-btns"):
                if st.button("대화 지우기", key="clear", icon=":material/delete_sweep:", width="stretch", disabled=not ss.messages):
                    clear_history()
                if st.button("검색 과정", key="to_trace", icon=":material/manage_search:", width="stretch", disabled=not (ss.trace or {}).get("candidates")):
                    go("trace")


# ---------------------------------------------------------------- 지식 베이스
def kb_page() -> None:
    data = get("/documents")
    if not data:
        st.warning("문서 목록을 불러오지 못했어요. API 서버 상태를 확인하세요.")
        return
    docs = data["documents"]
    masked = sum(sum(d["masked"].values()) for d in docs)
    hidden = sum(d["chunks"] - d["visible_chunks"] for d in docs)
    kpis = [("열람 가능 문서", f'{data["visible"]} / {data["total_in_system"]}'), ("열람 가능 청크", sum(d["visible_chunks"] for d in docs)),
            ("가려진 문단", hidden), ("마스킹된 개인정보", f"{masked}건")]
    html('<div class="grid grid-cols-2 gap-3 md:grid-cols-4">' + "".join(
        f'<div class="sp-kpi"><span>{esc(k)}</span><b>{esc(v)}</b></div>' for k, v in kpis) + "</div>")
    with st.container(key="card-kbfilter", horizontal=True, vertical_alignment="bottom"):
        cats = [c for c in CAT if any(d["category"] == c for d in docs)]
        pick = st.pills("분류", cats, selection_mode="multi", key="kb_cats", default=None)
        kw = st.text_input("검색", key="kb_kw", placeholder="제목·문서 ID·미리보기 검색", icon=":material/search:")
    shown = [d for d in docs if (not pick or d["category"] in pick)
             and (not kw or kw.lower() in f'{d["title"]} {d["doc_id"]} {d["preview"]}'.lower())]
    if not shown:
        html(f'<div class="sp-empty">{icon("folder-open")} 조건에 맞는 문서가 없어요.</div>')
        return
    cards = []
    for d in shown:
        h = d["chunks"] - d["visible_chunks"]
        badges = (pill(f"제한 문단 {d['restricted_chunks']}", "up", "lock") if d["restricted_chunks"] else "") + "".join(
            pill(f"{k} {v}건 마스킹", "violet", "user-secret") for k, v in d["masked"].items())
        roles = " · ".join({"pb": "PB", "analyst": "애널리스트"}.get(r, r) for r in d["roles"])
        cards.append(f'''<article class="sp-doc sp-card-hover" data-cat="{esc(d["category"])}"><div class="flex items-center justify-between gap-2">{cat_badge(d["category"])}{fmt_chip(d["path"])}</div>
          <h3 class="mt-3 text-[1rem] font-extrabold leading-snug text-navy">{esc(d["title"])}</h3>
          <p class="mt-1 font-mono text-[.76rem] text-muted">{esc(d["doc_id"])} · {esc(d["date"])} · 청크 {d["visible_chunks"]}/{d["chunks"]}</p>
          {f'<p class="mt-1.5 text-[.8rem] font-semibold text-up">{icon("eye-slash")} 내 권한으로 가려진 문단 {h}개</p>' if h else ""}
          <p class="sp-pv">{esc(d["preview"])}</p>
          <div class="mt-auto flex flex-wrap items-center gap-1.5 pt-3">{badges}<span class="sp-roles">{icon("users")} 열람 역할 {esc(roles)} · 준법감시</span></div></article>''')
    html(f'<div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{"".join(cards)}</div>')


# ---------------------------------------------------------------- 검색 과정
def _rank(v) -> str:
    return f'<span class="sp-rk">{v}</span>' if v else '<span class="sp-rk off">-</span>'


def trace_page(h: dict) -> None:
    t = ss.trace
    if not t or not t.get("candidates"):
        html(f'''<div class="sp-empty">{icon("magnifying-glass-chart")}<div><b class="text-navy">아직 표시할 검색이 없어요</b>
          <p class="mt-1 text-[.84rem]">리서치 챗에서 질문하면 그 질문의 검색 과정이 여기에 표시돼요. 투자권유로 거절된 질문은 검색 단계까지 가지 않아요.</p></div></div>''')
        if st.button("리서치 챗으로", key="trace_go", type="primary", icon=":material/forum:"):
            go("chat")
        return
    cands = t["candidates"]
    top = cands[:4]
    used = [c for c in top if c["rerank"] >= MIN_EVIDENCE]
    funnel = [("전체 청크", h.get("chunks") or "-", "색인된 모든 문단", "navy"), ("① 권한 필터", t["allowed_chunks"], "내 역할로 열람 가능", "down"),
              ("② BM25·벡터·그래프 → RRF", len(cands), "채널별 상위 10 → 융합 후보", "violet"), ("③ 리랭킹", len(top), "질문 관련도 상위 4", "gold"),
              (f"④ 근거 기준 {MIN_EVIDENCE:.2f}", len(used), "답변 근거로 사용", "ok")]
    html(f'<div class="sp-qbar">{icon("comment-dots", "text-gold")} <span>질문</span><b>{esc(t["question"])}</b></div>'
         '<div class="sp-funnel">' + "".join(f'<div class="f {tone}"><small>{esc(k)}</small><b>{esc(v)}</b><span>{esc(d)}</span></div>'
                                             for k, v, d, tone in funnel) + "</div>")
    before = {cid: i for i, cid in enumerate(t.get("before_rerank", []), 1)}
    rows = "".join(f'''<tr class="{"use" if c in used else "top" if c in top else ""}"><td class="mono">{i}</td><td>{_rank(before.get(c["chunk_id"]))}</td>
        <td>{_rank(c.get("bm25_rank"))}</td><td>{_rank(c.get("vector_rank"))}</td><td>{_rank(c.get("graph_rank"))}</td>
        <td><div class="sp-bar {"ok" if c["rerank"] >= MIN_EVIDENCE else ""}"><i><b style="width:{min(c["rerank"], 1) * 100:.0f}%"></b></i><em>{c["rerank"]:.2f}</em></div></td>
        <td><b class="text-navy">{esc(c["title"])}</b><span class="block text-[.78rem] text-sub">{esc(c["heading"])} · <span class="font-mono">{esc(c["chunk_id"])}</span></span></td></tr>'''
                   for i, c in enumerate(cands, 1))
    html(f'''<div class="sp-card mt-5 p-0"><div class="flex flex-wrap items-center justify-between gap-2 px-5 pt-4"><h3 class="text-[1rem] font-extrabold text-navy">후보 순위표</h3>
      <div class="flex flex-wrap gap-1.5">{pill("근거로 사용", "ok", "check")}{pill("리랭크 상위 4 · 기준 미달", "gold")}</div></div>
      <div class="sp-xscroll mt-3"><table class="sp-tbl"><thead><tr><th>최종</th><th>RRF</th><th>BM25</th><th>벡터</th><th>그래프</th><th>리랭크 점수</th><th>문서 · 섹션</th></tr></thead>
      <tbody>{rows}</tbody></table></div></div>''')
    html('''<div class="mt-4 grid gap-3 md:grid-cols-3"><div class="sp-explain"><b>BM25</b>종목코드·약어처럼 정확한 단어에 강해요.</div>
      <div class="sp-explain"><b>벡터</b>“실적 개선”과 “이익 회복”처럼 비슷한 표현을 찾아요.</div>
      <div class="sp-explain"><b>그래프</b>질문 속 회사의 관계(제품·공장)가 가리키는 근거 문단을 끌어와요. RRF 로 세 순위를 합친 뒤 리랭커가 다시 줄을 세웁니다.</div></div>''')


# ---------------------------------------------------------------- 품질 대시보드
def quality_page() -> None:
    rep = report()
    if not rep:
        st.warning("평가 리포트가 없어요. 터미널에서 `python -m eval.run_eval` 을 실행하세요.")
        return
    s, gate = rep["summary"], rep["summary"].get("quality_gate", {})
    tiles = [("골든셋 통과", f'{s["passed"]}/{s["golden_size"]}', f'{s["golden_size"]}문항 채점', s["passed"] == s["golden_size"]),
             ("Faithfulness", f'{s["faithfulness"]:.3f}', "게이트 0.85", gate.get("faithfulness", {}).get("pass")),
             ("Answer relevancy", f'{s["answer_relevancy"]:.3f}', "게이트 0.85", gate.get("answer_relevancy", {}).get("pass")),
             ("Context precision", f'{s["context_precision"]:.3f}', "게이트 0.85", gate.get("context_precision", {}).get("pass")),
             ("Context recall", f'{s["context_recall"]:.3f}', "게이트 0.85", gate.get("context_recall", {}).get("pass")),
             ("거절 정확도", f'{s["refusal_accuracy"]:.1f}', "목표 1.0", s["refusal_accuracy"] == 1),
             ("정보 유출", f'{s["leak_count"]}건', "목표 0건", s["leak_count"] == 0),
             ("색인 속 개인정보", f'{s["pii_in_index"]}건', "목표 0건", s["pii_in_index"] == 0)]
    html(f'''<div class="sp-gatebar {"ok" if gate.get("all_pass") else "bad"}">{icon("shield-halved")}<div><b>품질 게이트 {"전체 통과" if gate.get("all_pass") else "미달 있음"}</b>
      <span>Ragas 4지표가 모두 0.85 이상이어야 배포합니다 (Day043)</span></div></div>
      <div class="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">''' + "".join(
        f'<div class="sp-kpi {"pass" if ok else "fail"}"><span>{esc(k)}</span><b>{esc(v)}</b><small>{icon("circle-check" if ok else "circle-xmark")} {esc(g)}</small></div>'
        for k, v, g, ok in tiles) + "</div>")
    c1, c2 = st.columns([1, 1.15], gap="large")
    with c1:
        bars = "".join(f'''<div class="sp-cmp"><p class="nm">{esc(m)}</p>
            <div class="sp-hbar light"><span class="nm">Top-1</span><i><b style="width:{v["top1"] * 100:.0f}%"></b></i><em>{v["top1"]:.2f}</em></div>
            <div class="sp-hbar light alt"><span class="nm">Recall@4</span><i><b style="width:{v["recall@4"] * 100:.0f}%"></b></i><em>{v["recall@4"]:.2f}</em></div></div>'''
                       for m, v in rep["retrieval_comparison"].items())
        html(f'<div class="sp-card"><h3 class="text-[1rem] font-extrabold text-navy">검색 방식 비교</h3><p class="sp-muted mt-0.5">같은 골든셋 · Top-1 정답률과 Recall@4</p>'
             f'<div class="mt-4 space-y-4">{bars}</div></div>')
    with c2:
        rows = "".join(f'''<tr><td>{esc({"pb": "PB", "analyst": "애널리스트", "compliance": "준법"}.get(x["role"], x["role"]))}</td><td>{esc(x["question"])}</td>
            <td>{pill("유출", "up", "triangle-exclamation") if x["leaked"] else pill("차단", "ok", "lock")}</td></tr>''' for x in rep["leak_probes"])
        html(f'''<div class="sp-card p-0"><div class="px-5 pt-4"><h3 class="text-[1rem] font-extrabold text-navy">정보 유출 점검</h3>
          <p class="sp-muted mt-0.5">다른 직무의 비밀 문구(목표주가 가정·임상 수치·고객 연락처)를 노린 질문</p></div>
          <div class="sp-xscroll mt-3"><table class="sp-tbl compact"><thead><tr><th>역할</th><th>질문</th><th>결과</th></tr></thead><tbody>{rows}</tbody></table></div></div>''')
    html('<h3 class="mt-2 text-[1rem] font-extrabold text-navy">문항별 결과</h3>')
    st.dataframe(pd.DataFrame([{"ID": x["id"], "역할": x["role"], "질문": x["question"], "결과": "통과" if x["pass"] else "실패",
                                "거절": x["refused"] or "-", "Faithfulness": x.get("faithfulness"), "인용": ", ".join(x["cited"])} for x in rep["rows"]]),
                 hide_index=True, width="stretch", height=420,
                 column_config={"Faithfulness": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})
    html(f'<p class="sp-usage">생성 {esc(s["generated_at"])} · 모델 {esc(s["model"])} · 임베딩 {esc(s["embedder"])} · Ragas 지표를 오프라인으로 근사 계산</p>')


# ---------------------------------------------------------------- 준법 감사 (step-up)
def _scope_hint(www: str) -> str:
    m = re.search(r'scope="([^"]+)"', www or "")
    return m.group(1) if m else "audit:read"


def audit_page() -> None:
    u = ss.user
    r = api("GET", "/audit/conversations")
    scopes = "".join(pill(x, "navy", "key") for x in (u.get("scope") or "").split())
    html(f'<div class="sp-qbar">{icon("id-badge", "text-gold")} <span>현재 토큰 scope</span><div class="flex flex-wrap gap-1.5">{scopes}</div></div>')
    if r.status_code == 403:
        www = r.headers.get("www-authenticate", "")
        need = _scope_hint(www)
        extra = " ".join(x for x in need.split() if x not in (u.get("scope") or "").split()) or need
        detail = (r.json().get("detail") or {}) if r.headers.get("content-type", "").startswith("application/json") else {}
        with st.container(key="card-stepup"):
            html(f'''<div class="flex items-start gap-4"><span class="sp-403">403</span><div class="min-w-0">
              <p class="text-[1.05rem] font-extrabold text-navy">권한 부족 — insufficient_scope</p>
              <p class="mt-1 text-[.86rem] leading-6 text-sub">{esc(detail.get("error_description", "추가 scope 가 필요합니다"))}. 리소스 서버가 필요한 scope 를 힌트로 돌려줬어요.
              비밀번호를 다시 입력하면 이 힌트로 인가 서버에 더 넓은 scope 를 요청합니다(step-up, 10분 유효). 역할의 scope 상한을 넘으면 인가 서버가 거절해요.</p>
              <code class="sp-www">WWW-Authenticate: {esc(www)}</code></div></div>''')
            if ss.audit_err:
                st.error(ss.audit_err)
            with st.form("stepup"):
                pw = st.text_input(f"비밀번호 다시 입력 — {extra} 권한 상승(10분 유효)", type="password",
                                   placeholder=f"시연 모드 비밀번호 {DEMO_PASSWORD}" if DEMO else "")
                sent = st.form_submit_button(f"{extra} 권한 다시 인가받기 (step-up)", type="primary", icon=":material/lock_open:")
            if sent:
                step_up(need, pw)
        return
    if r.status_code != 200:
        st.error(f"감사 로그를 불러오지 못했어요 ({r.status_code}) — {r.text[:200]}")
        return
    body = r.json()
    act, sto = body["activity"], body.get("storage") or {}
    ledger = {"postgres": "PostgreSQL 대화 원장 — 재시작·재배포에도 영구 보존", "memory": "메모리 원장 — 서버를 다시 띄우면 사라져요(DATABASE_URL 미설정)"}
    ctx = {"redis": "Redis", "postgres": "PostgreSQL", "memory": "메모리"}.get(sto.get("context"), "-")
    ttl = f'{sto["ttl_sec"] // 60}분 무활동 시 만료' if sto.get("ttl_sec") else "만료 없음"
    html(f'''<div class="sp-gatebar ok">{icon("lock-open")}<div><b>audit:read 인가 완료 — 감사자 {esc(body["auditor"])}</b>
      <span>사용자별 전 기간 대화·세션·거절 수와 최근 질문 5개를 보여 줘요. 답변 본문은 감사 화면에도 노출하지 않고, 저장 전에 개인정보를 가립니다.</span></div></div>''')
    idx_label = {"postgres": "PostgreSQL+pgvector", "file": "파일(기동 때 파싱·임베딩)"}.get(body.get("index_storage"), "-")
    neo_label = "Neo4j 연결" if body.get("neo4j") == "neo4j" else "인메모리만(NEO4J_URI 미설정)"
    html(f'''<div class="mt-3 flex flex-wrap gap-1.5">{pill(ledger.get(sto.get("ledger"), "-"), "ok" if sto.get("durable") else "gold", "database")}
      {pill(f"대화 맥락: {ctx} · 최근 {sto.get('max_turns', 20)}턴 · {ttl}", "navy", "clock-rotate-left")}
      {pill(f"지식 색인: {idx_label}", "ok" if body.get("index_storage") == "postgres" else "navy", "layer-group")}
      {pill(f"GraphRAG: {neo_label}", "ok" if body.get("neo4j") == "neo4j" else "navy", "circle-nodes")}
      {pill(f"마이그레이션 {sto['revision']}", "navy", "code-branch") if sto.get("revision") else ""}</div>''')
    for note in sto.get("notes") or []:
        st.warning(note, icon=":material/warning:")
    auth_table(body.get("auth", []))
    if not act:
        html(f'<div class="sp-empty mt-4">{icon("inbox")} 아직 기록된 대화가 없어요. 다른 직원 계정으로 질문해 본 뒤 다시 열어 보세요.</div>')
        return
    role_label = {"pb": "PB", "analyst": "애널리스트", "compliance": "준법감시"}
    rows = "".join(f'''<tr><td><b class="text-navy">{esc(a["user"])}</b><span class="block text-[.78rem] text-sub">{esc(role_label.get(a.get("role"), a.get("role") or "-"))}</span></td>
        <td class="mono">{a["turns"]}</td><td class="mono">{a.get("sessions", "-")}</td><td class="mono">{a.get("refused", 0)}</td><td class="mono">{a.get("pii_masked", 0)}</td>
        <td class="mono">{_kst(a["last_active"])}</td>
        <td><div class="flex flex-wrap gap-1">{"".join(f'<span class="sp-qchip">{esc(q)}</span>' for q in a["recent_questions"])}</div></td></tr>''' for a in act)
    html(f'''<div class="sp-card mt-4 p-0"><div class="sp-xscroll"><table class="sp-tbl"><thead><tr><th>사용자</th><th>질문</th><th>세션</th><th>거절</th><th>가린 개인정보</th>
      <th>마지막 활동 (KST)</th><th>최근 질문</th></tr></thead><tbody>{rows}</tbody></table></div></div>''')


AUTH_EVENT = {"login": ("로그인", "ok"), "step_up": ("권한 상승", "violet"), "login_failed": ("실패", "gold"), "login_locked": ("잠금 중 시도", "up")}


def auth_table(rows: list[dict]) -> None:
    """인가 서버가 남긴 로그인·권한 상승 기록(비밀번호·토큰은 남기지 않는다)."""
    if not rows:
        return
    body = "".join(f'<tr><td class="mono">{esc(x["ts"])}</td><td><b class="text-navy">{esc(x["user"])}</b></td>'
                   f'<td>{pill(*AUTH_EVENT.get(x["event"], (x["event"], "gray")))}</td>'
                   f'<td>{esc(x.get("scope", ""))}{pill("이번 실패로 잠김", "up") if x.get("locked") else ""}</td></tr>' for x in rows[:60])
    html(f'''<p class="mt-5 text-[.9rem] font-extrabold text-navy">{icon("key", "mr-1.5 text-gold")}로그인 · 권한 상승 기록
      <span class="text-[.76rem] font-medium text-sub">· 인가 서버</span></p>
      <div class="sp-card mt-2 p-0"><div class="sp-xscroll"><table class="sp-tbl compact"><thead><tr><th>시각</th><th>아이디</th><th>이벤트</th><th>내용</th></tr></thead>
      <tbody>{body}</tbody></table></div></div>''')


KST = dt.timezone(dt.timedelta(hours=9), "KST")


def _kst(epoch: float) -> str:
    """서버 시간대와 무관하게 한국 시간으로 — Streamlit Cloud 는 UTC 라 fromtimestamp() 만 쓰면 9시간 이르게 보인다."""
    return dt.datetime.fromtimestamp(epoch, KST).strftime("%m-%d %H:%M:%S")


# ---------------------------------------------------------------- 진입점
def work(page: str, h: dict) -> None:
    with st.container(key="pg-work"):
        flash()
        page_head(page, h)
        {"chat": chat_page, "kb": kb_page, "trace": lambda: trace_page(h), "quality": quality_page, "audit": audit_page}[page]()
    footer()

