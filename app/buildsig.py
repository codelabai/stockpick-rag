"""코드 해시 — 기동 중인 서버가 현재 코드와 같은 버전인지 판별한다.

Streamlit Cloud 같은 환경에서는 부모(Streamlit)가 재시작되어도 자식(uvicorn)이
좀비로 살아남는다. 재배포로 코드가 바뀌었는데 좀비를 채택하면 구 버전 API와
신 버전 화면이 섞여 인증·스키마 불일치가 발생한다. /health 가 보고하는 코드 해시와
부팅 측이 계산한 해시를 비교해 정품만 채택한다.
"""
import hashlib
from pathlib import Path


def code_hash(root: Path | None = None) -> str:
    root = root or Path(__file__).resolve().parent.parent
    h = hashlib.sha256()
    for f in sorted((root / "app").glob("*.py")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]
