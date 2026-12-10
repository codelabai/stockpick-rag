"""Day024~029: 파싱·마스킹·청킹"""
import base64
import json
import re

from app.chunking import chunk_fixed, chunk_section
from app.config import settings
from app.masking import mask_pii
from app.ocr import Page, normalize_old_text, process_page
from app.parsers import parse_html, parse_hwpx, parse_markdown, parse_xlsx

RAW = settings.data_dir / "raw"


def test_markdown_sections_and_paragraph_acl():
    secs = parse_markdown(RAW / "reports/hanbit_semi_2027-03.md")
    restricted = [s for s in secs if s.roles]
    assert len(restricted) == 1 and restricted[0].roles == ["analyst"]
    assert "목표주가" in restricted[0].heading


def test_html_keeps_article_headings():
    secs = parse_html(RAW / "compliance/solicitation_rules.html")
    assert any(s.heading.startswith("제5조") for s in secs)


def test_xlsx_row_becomes_sentence_with_header():
    secs = parse_xlsx(RAW / "disclosures/disclosure_2027Q1.xlsx")
    assert len(secs) == 7
    assert "종목코드: 900050" in secs[-1].text and "1,500원" in secs[-1].text


def test_mask_pii_counts_each_type():
    text, counts = mask_pii("연락처 010-1234-5678, 계좌 123-45-678901, 주민 800101-1234567")
    assert counts == {"주민등록번호": 1, "계좌번호": 1, "휴대전화": 1}
    assert not re.search(r"\d{4}-\d{4}", text)


def test_mask_pii_with_trailing_particle():
    # 숫자 바로 뒤에 한글 조사가 붙어도 마스킹되어야 한다 (\b는 한글을 단어 문자로 보아 실패하는 회귀 방지)
    text, counts = mask_pii("주민 800101-1234567은 고객 A 것이고 계좌 123-45-678901로 입금, 메일 a.b@kvic.kr에 회신")
    assert "1234567" not in text and "678901" not in text and "a.b@kvic.kr" not in text
    assert counts == {"주민등록번호": 1, "계좌번호": 1, "이메일": 1}


def test_no_raw_pii_in_index(index):
    raw = re.compile(r"01[016789]-\d{3,4}-\d{4}|\d{3}-\d{2}-\d{6}|\d{6}-[1-4]\d{6}")
    assert not any(raw.search(c.text) for c in index.chunks)
    assert index.docs["CUS-VIP"].masked["휴대전화"] == 2


def test_section_chunking_keeps_sentences_whole():
    text = "첫 문장입니다. " * 30
    assert all(c.endswith(".") for c in chunk_section(text, 100))
    assert not all(c.endswith(".") for c in chunk_fixed(text, 100))  # 고정 길이는 문장을 자른다


def test_hwpx_articles_and_tables(index):
    """Day025: HWPX 규정 문서는 '제n조'와 표 행으로 풀린다."""
    secs = parse_hwpx(RAW / "compliance/internal_control.hwpx")
    assert any(s.heading.startswith("제2조") for s in secs)
    table_rows = [s for s in secs if s.heading.startswith("표")]
    assert len(table_rows) == 4
    assert "면직 및 고발 조치" in table_rows[0].text
    assert index.docs["CMP-INTERNAL"].chunks > 0


def test_scan_ocr_fallback_chain(index):
    """Day027: 빠른 OCR → 정확한 OCR → 사람 검토 폴백. needs_review 페이지는 색인되지 않는다."""
    payload = json.loads((RAW / "reports/hanbit_annual_2024.scan").read_text(encoding="utf-8"))
    results = [process_page(Page(pg["number"], image=base64.b64decode(pg["image_b64"]))) for pg in payload["pages"]]
    methods = [r.method for r in results]
    assert methods == ["ocr_fast", "ocr_accurate", "needs_review"]
    assert results[1].cost > results[0].cost  # 2차 OCR 까지 간 페이지가 비용이 더 크다
    scan_chunks = [c for c in index.chunks if c.doc_id == "RPT-HANBIT-2024"]
    assert len(scan_chunks) == 2  # needs_review 페이지는 없다
    assert all("신뢰도" in c.heading for c in scan_chunks)


def test_old_document_normalization():
    """Day027: 전각 문자와 한자 용어가 정리된다."""
    text, notes = normalize_old_text("2024년 賣上（연간）은 15조 원이다ㆍ")
    assert "매출(賣上)" in text and "·" in text and "(연간)" in text
    assert any("賣上" in n for n in notes)
