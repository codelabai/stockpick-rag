"""Day024~029: 파싱·마스킹·청킹"""
import re

from app.chunking import chunk_fixed, chunk_section
from app.config import settings
from app.masking import mask_pii
from app.parsers import parse_html, parse_markdown, parse_xlsx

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


def test_no_raw_pii_in_index(index):
    raw = re.compile(r"01[016789]-\d{3,4}-\d{4}|\d{3}-\d{2}-\d{6}|\d{6}-[1-4]\d{6}")
    assert not any(raw.search(c.text) for c in index.chunks)
    assert index.docs["CUS-VIP"].masked["휴대전화"] == 2


def test_section_chunking_keeps_sentences_whole():
    text = "첫 문장입니다. " * 30
    assert all(c.endswith(".") for c in chunk_section(text, 100))
    assert not all(c.endswith(".") for c in chunk_fixed(text, 100))  # 고정 길이는 문장을 자른다
