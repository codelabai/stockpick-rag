"""가상 종목 사전. 종목코드·종목명·별칭을 서로 연결한다."""
COMPANIES = {
    "900010": ("한빛반도체", ["한빛반도체", "한빛반도"]),
    "900020": ("누리배터리", ["누리배터리", "누리"]),
    "900030": ("솔빛바이오", ["솔빛바이오", "솔빛"]),
    "900040": ("다온모빌리티", ["다온모빌리티", "다온"]),
    "900050": ("온새미로푸드", ["온새미로푸드", "온새미로"]),
}


def find_companies(text: str) -> list[str]:
    """문장에 등장하는 종목코드 목록을 돌려준다."""
    found = []
    for code, (_, aliases) in COMPANIES.items():
        if code in text or any(a in text for a in aliases):
            found.append(code)
    return found


def name_of(code: str) -> str:
    return COMPANIES.get(code, (code, []))[0]
