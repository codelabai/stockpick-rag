"""내부통제규정 HWPX 샘플을 만든다. (Day025 HWPX 파싱 — 한국 금융권 규정 문서는 현실적으로 HWP 형식)

HWPX 는 ZIP 안에 XML(OWPML)이 들어 있는 개방형 형식이다. 실제 한글 프로그램 파일보다
단순한 최소 구조지만, 파서가 다루는 문단·표·'제n조' 구조는 동일하다.
"""
from pathlib import Path
from zipfile import ZipFile

HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"


def p(text: str) -> str:
    return f"<hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p>"


def cell(text: str) -> str:
    return f"<hp:tc><hp:subList>{p(text)}</hp:subList></hp:tc>"


def table(rows: list[list[str]]) -> str:
    trs = "".join("<hp:tr>" + "".join(cell(c) for c in row) + "</hp:tr>" for row in rows)
    return f"<hp:p><hp:run><hp:tbl>{trs}</hp:tbl></hp:run></hp:p>"


PARAS = [
    "한빛증권 내부통제규정",
    "제1조(목적) 이 규정은 한빛증권 임직원이 업무를 수행할 때 지켜야 할 내부통제 기준을 정함을 목적으로 한다.",
    "제2조(정보교류차단) 리서치센터와 PB센터 사이에서는 미공개 정보를 교류할 수 없다.",
    "발간 전 리서치 초안은 리서치센터 내부에서만 열람하며, PB센터 직원이 요청하더라도 제공하지 않는다.",
    "정보 교류의 세부 기준은 정보교류차단 규정을 따른다.",
    "제3조(투자권유의 준수사항) 고객에게 투자를 권유할 때는 투자권유 준칙이 정한 설명의무를 지켜야 한다.",
    "수익률을 단정적으로 표현하거나 손실 가능성을 알리지 않는 권유는 금지한다.",
    "제4조(위반 시 제재) 이 규정을 위반한 임직원은 아래 표의 기준에 따라 제재한다.",
]

SANCTION_TABLE = [
    ["위반유형", "제재수준", "근거조항"],
    ["미공개정보 이용", "면직 및 고발 조치", "제2조"],
    ["발간 전 초안 유출", "감봉 이상", "제2조"],
    ["투자권유 절차 위반", "견책 이상", "제3조"],
    ["설명의무 위반", "경고 이상", "제3조"],
]

TAIL = ["제5조(시행일) 이 규정은 2027년 1월 1일부터 시행한다."]


def main() -> None:
    body = "".join(p(t) for t in PARAS) + table(SANCTION_TABLE) + "".join(p(t) for t in TAIL)
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>'
           f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">{body}</hs:sec>')
    out = Path(__file__).parent / "raw" / "compliance" / "internal_control.hwpx"
    with ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", xml)
    print("saved", out)


if __name__ == "__main__":
    main()
