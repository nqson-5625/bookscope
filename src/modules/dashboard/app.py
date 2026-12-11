"""Streamlit entry point and page routing."""

import logging
from pathlib import Path

from dotenv import load_dotenv
import psycopg
import streamlit as st

from modules.dashboard import data
from modules.dashboard.pages import decision_page, explorer_page, overview_page, reliability_page
from modules.dashboard.presentation import local_time


ROOT = Path(__file__).resolve().parents[3]
LOGGER = logging.getLogger(__name__)


def main() -> None:
    load_dotenv(ROOT / ".env")
    st.set_page_config(page_title="BookScope · Seattle Public Library", layout="wide",
                       initial_sidebar_state="auto", page_icon=":material/auto_stories:")
    st.html(Path(__file__).with_name("style.css"))
    with st.sidebar:
        st.html('<div class="bookscope-brand"><i class="bookscope-mark" aria-hidden="true"></i>BookScope</div>')
        st.caption("Seattle Public Library")

    try:
        pin = data.publication()
    except (psycopg.Error, ValueError):
        LOGGER.exception("Cannot select the BookScope publication")
        st.error("Không thể kết nối hoặc đọc publication từ PostgreSQL. Hãy kiểm tra dịch vụ và cấu hình .env.")
        return
    if pin is None:
        st.info("Chưa có dữ liệu Gold đã công bố. Dashboard sẽ hiển thị sau khi có publication.")
        return

    def overview():
        overview_page(pin)

    def explorer():
        explorer_page(pin)

    def decision():
        decision_page(pin)

    def reliability():
        reliability_page(pin)

    page = st.navigation([
        st.Page(overview, title="Tổng quan", icon=":material/space_dashboard:", default=True),
        st.Page(explorer, title="Sách & Xếp hạng", icon=":material/manage_search:", url_path="books"),
        st.Page(decision, title="Hỗ trợ quyết định", icon=":material/leaderboard:", url_path="decision"),
        st.Page(reliability, title="Độ tin cậy dữ liệu", icon=":material/verified_user:", url_path="reliability"),
    ])
    with st.sidebar:
        st.divider()
        st.caption(f"Dữ liệu công bố · {local_time(pin.published_at)}")
        with st.expander("Phiên bản đang đọc"):
            st.code(pin.data_version, language=None, wrap_lines=True)
            if pin.trend:
                st.text(pin.trend)
            if pin.incident:
                st.text(pin.incident)
            if pin.score:
                st.text(pin.score)
    if pin.waiting_for_decision:
        st.info("Dashboard đang phục vụ bộ dữ liệu đã công bố gần nhất trong khi phiên bản mới chờ Decision Support.")
    try:
        page.run()
    except psycopg.Error:
        LOGGER.exception("Cannot read the selected BookScope dashboard page")
        st.error("PostgreSQL chưa trả được dữ liệu của trang này. Hãy thử tải lại.")


if __name__ == "__main__":
    main()
