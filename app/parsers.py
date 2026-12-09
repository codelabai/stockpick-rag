"""문서 파서: Markdown · HTML · XLSX → 섹션 목록. (Day024 인입 도구, Day026 XLSX·HTML 파싱)

섹션 = (제목, 본문, 문단 권한). Markdown 의 `<!-- acl: analyst -->` 주석은
바로 다음 섹션 하나에만 적용되는 문단 단위 권한이다. (Day034 청크 단위 권한)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from openpyxl import load_workbook


@dataclass
class Section:
    heading: str
    text: str
    roles: list[str] | None = None  # None 이면 문서 권한을 그대로 따른다


ACL_RE = re.compile(r"<!--\s*acl:\s*([\w,\s]+?)\s*-->")


def parse_markdown(path: Path) -> list[Section]:
    sections: list[Section] = []
    heading, buf, pending_acl, cur_acl = "개요", [], None, None

    def flush():
        body = "\n".join(l for l in buf if l.strip()).strip()
        if body:
            sections.append(Section(heading, body, cur_acl))

    for line in path.read_text(encoding="utf-8").splitlines():
        m = ACL_RE.search(line)
        if m:
            pending_acl = [r.strip() for r in m.group(1).split(",") if r.strip()]
            continue
        if line.startswith("#"):
            flush()
            heading, buf = line.lstrip("#").strip(), []
            cur_acl, pending_acl = pending_acl, None
            continue
        buf.append(line)
    flush()
    return sections


class _HtmlCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections: list[Section] = []
        self._tag = None
        self._heading = "개요"
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        self._tag = tag

    def handle_endtag(self, tag):
        self._tag = None

    def handle_data(self, data):
        data = data.strip()
        if not data or self._tag in (None, "title", "style", "script"):
            return
        if self._tag in ("h1", "h2", "h3"):
            self._flush()
            self._heading = data
        elif self._tag in ("p", "li", "td"):
            self._buf.append(data)

    def _flush(self):
        if self._buf:
            self.sections.append(Section(self._heading, "\n".join(self._buf)))
            self._buf = []

    def close(self):
        super().close()
        self._flush()


def parse_html(path: Path) -> list[Section]:
    p = _HtmlCollector()
    p.feed(path.read_text(encoding="utf-8"))
    p.close()
    return p.sections


def parse_xlsx(path: Path) -> list[Section]:
    """표의 한 행을 '열이름: 값' 문장 하나로 바꾼다. 표 구조가 검색 문장 안에 남도록 한다."""
    wb = load_workbook(path, read_only=True)
    sections = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h) for h in rows[0]]
        for row in rows[1:]:
            cells = dict(zip(header, ["" if v is None else str(v) for v in row]))
            heading = f"{cells.get('종목명', '')}({cells.get('종목코드', '')}) {cells.get('공시유형', '')}"
            text = " / ".join(f"{k}: {v}" for k, v in cells.items())
            sections.append(Section(heading.strip(), text))
    return sections


PARSERS = {".md": parse_markdown, ".html": parse_html, ".xlsx": parse_xlsx}


def parse_file(path: Path) -> list[Section]:
    try:
        return PARSERS[path.suffix.lower()](path)
    except KeyError:
        raise ValueError(f"지원하지 않는 형식: {path.suffix}") from None
