"""디자인 자산과 화면 조각 — 웹폰트·아이콘·사진, 시세 전광판, 분류 배지, 리서치 노트(답변)·각주(출처) 카드.

HTML 은 st.html 로 그린다(DOMPurify 정화). 인라인 <svg>·data:image/svg+xml 은 지워지므로 아이콘은 Font Awesome <i> 를 쓰고,
로고 마크는 <style> 안의 CSS 배경으로 넣는다.
"""
from __future__ import annotations

import base64
import html as _html
import re
from pathlib import Path

import streamlit as st

UI = Path(__file__).resolve().parent
ASSETS = UI / "assets"
WEB_FONTS = ("https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700;900"
             "&family=JetBrains+Mono:wght@500;600;700;800&display=swap",
             "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.2/css/all.min.css")

# ---------------------------------------------------------------- 사진 (Unsplash 무료 라이선스 — 장면을 직접 보고 골랐다)
IMG = {"hero": "1640340434855-6084b1f4901c",     # 어두운 화면 위 캔들 차트 — 히어로 배경
       "gate": "1486406146926-c627a92ad1ab",     # 올려다본 금융가 빌딩 숲 — 사내 접속 게이트
       "paper": "1579532537598-459ecdaf39cc",    # 경제 신문 지면 — 지원 형식 섹션
       "desk": "1611974789855-9c2a0a7236a3"}     # 화면 가득한 캔들·이동평균선 — 마무리 CTA


def unsplash(photo_id: str, w: int = 1600, h: int | None = None) -> str:
    return f"https://images.unsplash.com/photo-{photo_id}?auto=format&fit=crop&w={w}{f'&h={h}' if h else ''}&q=80"


# 맨 위로 버튼(푸터의 data-totop) — Streamlit 은 window 가 아니라 stMain 이 스크롤하므로 가장 가까운 스크롤 컨테이너를 올린다.
# DOMPurify 가 onclick 속성을 지우므로 문서에 위임 리스너를 한 번만 심는다(세션마다 window 플래그로 중복 방지). 담긴 요소는 theme.css 가 숨긴다.
TOTOP_JS = """<script id="totop-js">(() => {
  if (window.__totop) return; window.__totop = true;
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest && ev.target.closest("[data-totop]");
    if (!btn) return;
    ev.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    for (let n = btn.parentElement; n && n !== document.documentElement; n = n.parentElement) {
      const oy = getComputedStyle(n).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && n.scrollHeight > n.clientHeight + 1) { n.scrollTo({top: 0, behavior}); return; }
    }
    window.scrollTo({top: 0, behavior});
  });
})();</script>"""


def load_assets() -> None:
    """웹폰트·아이콘(@import) → 디자인 시스템(theme.css) → Tailwind 유틸리티 → 로고 마크. 스타일만 있는 st.html 은 공간을 차지하지 않는다."""
    st.html("<style>" + "".join(f'@import url("{u}");' for u in WEB_FONTS) + "</style>")
    st.html(UI / "theme.css")
    st.html(UI / "tailwind.css")
    st.html(TOTOP_JS, unsafe_allow_javascript=True)
    mark = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    st.html(f'<style>.sp-mark,.st-key-logo button::before{{background-image:url("data:image/svg+xml;base64,{mark}")}}</style>')


def totop() -> str:
    """푸터의 맨 위로 버튼 — 꾸밈은 theme.css 의 .sp-top, 동작은 TOTOP_JS."""
    return ('<button type="button" class="sp-top" data-totop aria-label="맨 위로 이동" title="맨 위로"><span class="sp-top-bars" aria-hidden="true"></span><span class="sp-top-sym">TOP</span><i class="fa-solid fa-caret-up sp-top-tri" aria-hidden="true"></i><span class="sp-top-chg">맨 위로</span></button>')


# ---------------------------------------------------------------- 기본 조각
def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


def html(x: str, width="stretch") -> None:
    st.html(x, width=width)


def icon(name: str, extra: str = "") -> str:
    return f'<i class="fa-solid fa-{name} {extra}"></i>'


TONE = {"gray": "bg-paper text-ink ring-1 ring-line", "navy": "bg-navy text-white", "gold": "bg-gold-soft text-gold-dark",
        "up": "bg-up-soft text-up", "down": "bg-down-soft text-down", "ok": "bg-ok-soft text-ok", "violet": "bg-violet-soft text-violet",
        "glass": "bg-white/10 text-white ring-1 ring-white/25"}
AVATAR_TONE = {"down": "bg-down-soft text-down ring-down/30", "ok": "bg-ok-soft text-ok ring-ok/30", "gold": "bg-gold-soft text-gold-dark ring-gold/40"}


def pill(text: str, tone: str = "gray", ic: str = "") -> str:
    return f'<span class="sp-pill {TONE.get(tone, TONE["gray"])}">{icon(ic) if ic else ""}{esc(text)}</span>'


def avatar(p: dict, size: str = "h-11 w-11 text-[1.05rem]") -> str:
    return f'<span class="sp-av {size} {AVATAR_TONE[p["tone"]]}">{icon(p["icon"])}</span>'


# ---------------------------------------------------------------- 시세 전광판 (연출용 가상 시세 — 국내 관례대로 상승 빨강·하락 파랑)
TICKS = [("KOSPI", "3,184.22", 1.20), ("한빛반도체", "128,400", 2.81), ("누리배터리", "212,000", -1.94),
         ("솔빛바이오", "54,300", 0.74), ("다온모빌리티", "31,750", 4.48), ("온새미로푸드", "48,150", -0.31),
         ("USD/KRW", "1,268.0", -0.55), ("KOSDAQ", "912.40", 0.62)]


def ticker_html() -> str:
    items = "".join(f'<span class="tk"><b>{esc(n)}</b>{esc(p)}<em class="{"up" if c > 0 else "dn"}">{"▲" if c > 0 else "▼"} {abs(c):.2f}%</em></span>'
                    for n, p, c in TICKS)
    return (f'<div class="sp-ticker" aria-label="연출용 가상 시세"><span class="lbl">{icon("tower-broadcast")} MARKET · 연출용</span>'
            f'<div class="sp-ticker-viewport"><div class="sp-ticker-track">{items}{items}</div></div></div>')


# ---------------------------------------------------------------- 문서 분류 · 형식
CAT = {"리서치": ("down", "file-lines"), "리서치(초안)": ("up", "file-pen"), "공시": ("ok", "building-columns"),
       "규정": ("gold", "scale-balanced"), "고객": ("violet", "address-card"), "시황": ("gray", "chart-column")}
FMT_ICON = {"MD": "file-lines", "HTML": "code", "HWPX": "file-word", "XLSX": "file-excel", "SCAN": "camera"}


def cat_badge(category: str) -> str:
    tone, ic = CAT.get(category, ("gray", "file"))
    return pill(category, tone, ic)


def fmt_chip(path: str) -> str:
    f = Path(path).suffix[1:].upper()
    return f'<span class="sp-fmt">{icon(FMT_ICON.get(f, "file"))}{esc(f)}</span>'


# ---------------------------------------------------------------- 리서치 노트(답변) · 각주(출처)
def cite_sup(n: str) -> str:
    return f'<sup class="sp-cite">{n}</sup>'


def answer_html(text: str) -> str:
    """답변을 리서치 노트처럼 그린다 — 첫 줄은 요지, '- ' 줄은 본문 항목, [n] 은 각주 번호, ※ 줄은 준칙 고지."""
    lead, items, notes = "", [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        body = re.sub(r"\s*\[(\d+)\]", lambda m: cite_sup(m.group(1)), esc(line.lstrip("- ").strip()))
        if line.startswith("※"):
            notes.append(body)
        elif line.startswith("-"):
            items.append(f"<li>{body}</li>")
        elif not lead:
            lead = body
        else:
            items.append(f"<li>{body}</li>")
    return (f'<div class="sp-note"><p class="lead">{lead}</p>{f"<ul>{chr(10).join(items)}</ul>" if items else ""}'
            + "".join(f'<p class="law">{icon("circle-info")} {n.lstrip("※ ")}</p>' for n in notes) + "</div>")


def sources_html(cites: list[dict]) -> str:
    rows = []
    for c in cites:
        score = c.get("rerank")
        bar = (f'<div class="rel"><span>관련도</span><i><b style="width:{min(score, 1) * 100:.0f}%"></b></i><em>{score:.2f}</em></div>'
               if score is not None else "")
        rows.append(f'''<li class="sp-foot"><span class="n">{c["n"]}</span><div class="min-w-0 flex-1">
          <div class="flex flex-wrap items-center gap-1.5"><b class="text-[.86rem] text-navy">{esc(c["title"])}</b>{cat_badge(c["category"])}</div>
          <p class="where">{esc(c["heading"])} · {esc(c["date"])} · {esc(c["chunk_id"])}</p>
          <p class="body">{esc(c["text"])}</p>{bar}</div></li>''')
    return f'<ol class="sp-foots">{"".join(rows)}</ol>'


def refusal_html(kind: str, answer: str, matched: str | None = None) -> str:
    if kind == "solicitation":
        hit = f'<span class="kw">감지된 표현 “{esc(matched)}”</span>' if matched else ""
        return (f'<div class="sp-refuse solicit"><div class="stamp">투자권유<br>차단</div><p class="ttl">{icon("hand")} 투자권유 준칙에 따라 답변을 제한했어요</p>'
                f'{hit}<p>{esc(answer).replace(chr(10), "<br>")}</p></div>')
    return (f'<div class="sp-refuse none"><p class="ttl">{icon("magnifying-glass-minus")} 근거 없음 — 추측하지 않습니다</p>'
            f'<p>{esc(answer)}</p></div>')
