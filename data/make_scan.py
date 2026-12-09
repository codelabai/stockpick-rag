"""스캔 문서 샘플을 만든다. (Day027 OCR — 모의 스캔 이미지)

'스캔 이미지'는 원문 바이트 두 벌을 싣고 일부를 훼손한 것이다.
- 독립 훼손: 스캔 품질이 낮아 생기는 노이즈. 두 벌에 서로 다른 위치로 생겨 2차 OCR 이 복원한다.
- 공유 훼손: 문서 자체의 얼룩·찢김. 두 벌 같은 위치가 지워져 2차로도 복원할 수 없다.
"""
import base64
import json
import random
from pathlib import Path

# 2024년 사업보고서 스캔 — 전각 문자（）ㆍ와 한자 용어(賣上·營業利益)가 섞인 노후 문서
PAGES = [
    {"heading": "실적 요약", "damage": 0.04, "shared": 0.0,
     "text": "한빛반도체 2024년 사업보고서（연간）. 2024년 賣上은 15조 8,000억 원, 營業利益은 2조 1,000억 원이다. "
             "전년 대비 賣上은 18% 증가하였다."},
    {"heading": "HBM 사업 현황", "damage": 0.18, "shared": 0.0,
     "text": "HBM 賣上 비중은 2024년 12%에서 2026년 31%로 확대되었다. 청주 1ㆍ2공장에서 HBM을 생산하며, "
             "3공장 증설이 완료되면 생산능력이 2배로 늘어난다."},
    {"heading": "종속회사 현황", "damage": 0.10, "shared": 0.30,
     "text": "종속회사인 한빛시스템즈는 반도체 검사 장비를 제조한다. 2024년 종속회사 賣上은 4,200억 원이다."},
]


def make_image(text: str, damage: float, shared: float, seed: int) -> bytes:
    """글자 단위 훼손: 실제 OCR 처럼 글자 하나가 통째로 인식 실패한다(바이트 일부가 아니라)."""
    raw = text.encode("utf-8")
    c1, c2 = bytearray(raw), bytearray(raw)
    rng = random.Random(seed)
    # 각 글자의 바이트 오프셋
    offsets, pos = [], 0
    for ch in text:
        offsets.append((pos, len(ch.encode("utf-8"))))
        pos += len(ch.encode("utf-8"))
    idx = list(range(len(offsets)))
    for i in rng.sample(idx, int(len(idx) * shared)):  # 문서 자체 훼손: 두 벌 모두 같은 글자
        o, ln = offsets[i]
        c1[o:o + ln] = c2[o:o + ln] = bytes(ln)
    for c in (c1, c2):  # 스캔 노이즈: 벌마다 다른 글자
        for i in rng.sample(idx, int(len(idx) * damage)):
            o, ln = offsets[i]
            c[o:o + ln] = bytes(ln)
    return len(raw).to_bytes(4, "little") + bytes(c1) + bytes(c2)


def main() -> None:
    pages = []
    for i, pg in enumerate(PAGES, 1):
        img = make_image(pg["text"], pg["damage"], pg["shared"], seed=101 + i)
        pages.append({"number": i, "heading": pg["heading"], "image_b64": base64.b64encode(img).decode()})
    out = Path(__file__).parent / "raw" / "reports" / "hanbit_annual_2024.scan"
    out.write_text(json.dumps({"format": "mock-scan-v1", "pages": pages}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
