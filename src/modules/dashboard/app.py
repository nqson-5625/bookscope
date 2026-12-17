"""Streamlit entry point and page routing."""

import logging
from pathlib import Path

from dotenv import load_dotenv
import psycopg
import streamlit as st

from modules.dashboard import data
from modules.dashboard.layout import SECTIONS, footer, header, landing
from modules.dashboard.pages import decision_page, explorer_page, overview_page, reliability_page


ROOT = Path(__file__).resolve().parents[3]
LOGGER = logging.getLogger(__name__)


def main() -> None:
    load_dotenv(ROOT / ".env")
    st.set_page_config(page_title="BookScope · Seattle Public Library", layout="wide",
                       page_icon=":material/auto_stories:")
    st.html(Path(__file__).with_name("style.css"))
    try:
        pin = data.publication()
    except (psycopg.Error, ValueError):
        LOGGER.exception("Cannot select the BookScope publication")
        header(None)
        st.error("Không thể kết nối hoặc đọc publication từ PostgreSQL. Hãy kiểm tra dịch vụ và cấu hình .env.")
        return
    header(pin)
    if pin is None:
        st.info("Chưa có dữ liệu Gold đã công bố. Dashboard sẽ hiển thị sau khi có publication.")
        return

    def home():
        landing(pin)

    def overview():
        overview_page(pin)

    def explorer():
        explorer_page(pin)

    def decision():
        decision_page(pin)

    def reliability():
        reliability_page(pin)

    views = {"overview": overview, "books": explorer, "decision": decision, "reliability": reliability}
    page = st.navigation([
        st.Page(home, title="BookScope", default=True),
        *(st.Page(views[path], title=title, url_path=path) for path, (title, _) in SECTIONS.items()),
    ], position="hidden")
    if pin.waiting_for_decision:
        st.info("Dashboard đang phục vụ bộ dữ liệu đã công bố gần nhất trong khi phiên bản mới chờ Decision Support.")
    try:
        page.run()
    except psycopg.Error:
        LOGGER.exception("Cannot read the selected BookScope dashboard page")
        st.error("PostgreSQL chưa trả được dữ liệu của trang này. Hãy thử tải lại.")
    footer(pin)


if __name__ == "__main__":
    main()
