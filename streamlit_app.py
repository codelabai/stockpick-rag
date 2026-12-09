"""Streamlit Community Cloud 배포용 진입점.

Streamlit Cloud 는 requirements.txt 를 진입점 파일과 같은 폴더에서 찾으므로,
프로젝트 루트에 이 진입점을 두어 `stockpick-rag/requirements.txt` 가 인식되게 한다.
로컬 개발에서는 `streamlit run ui/app.py` 를 그대로 사용해도 된다. 동작은 동일하다.

배포 시 진입점 경로: stockpick-rag/streamlit_app.py
"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).parent / "ui" / "app.py"), run_name="__main__")
