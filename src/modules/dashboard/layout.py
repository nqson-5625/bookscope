"""Shared masthead, landing page and footer."""

from base64 import b64encode
from html import escape

import streamlit as st

from modules.dashboard import data
from modules.dashboard.presentation import (
    FORMATS, checkout_chart, local_time, month_label, monthly_totals, number, totals,
)


SECTIONS = {
    "overview": ("Tổng quan", "Xem lượt mượn từng tháng và so sánh các định dạng sách."),
    "books": ("Sách & Xếp hạng", "Tìm sách, tác giả và xem những cuốn được mượn nhiều nhất."),
    "decision": ("Hỗ trợ quyết định", "Xem những cuốn sách được ưu tiên và cách tính điểm cho từng bản ghi."),
    "reliability": ("Độ tin cậy dữ liệu", "Kiểm tra chất lượng dữ liệu, các kỳ có sự cố và lịch sử xử lý."),
}
SOURCE = "https://data.seattle.gov/Community-and-Culture/Checkouts-by-Title/tmmm-ytt6"
# Seattle skyline rising from an open book. Embed as an image because st.html filters SVG elements.
_MARK = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" fill="#151719">
<path d="M23 62V38h7v-7h5v33zm40 0V37h5V25l9 4v31zM54 68V46h7v19z"/>
<path d="M45 1h2l1 14 3 4 1 4 10 5-3 3H33l-3-3 10-5 1-4 3-4zm-8 32h18l-4 4q-2 12 3 32h-4l-4-24-4 22h-5q6-23 4-30z"/>
<path fill="#fff" d="M5 49q25-1 43 15 18-16 43-15v29L48 92 5 78z"/>
<path d="M8 53q24 1 38 14v20Q29 75 8 74zm80 0q-24 1-38 14v20q17-12 38-13z"/>
<path d="M2 60h3v17q25 2 43 13 18-11 43-13V60h3v21q-23 1-46 14Q25 82 2 81z"/>
<path fill="#3f88cc" d="M64 58l10-4v19l-5-3-5 7z"/></svg>"""
LOGO = '<img alt="" class="bs-logo" src="data:image/svg+xml;base64,' + b64encode(_MARK).decode() + '">'
LINKS = "".join(f'<a href="./{path}">{escape(title)}</a>' for path, (title, _) in SECTIONS.items())


def header(pin: data.Publication | None) -> None:
    versions = ""
    if pin:
        versions = "".join(f"<dt>{label}</dt><dd>{escape(value)}</dd>" for label, value in (
            ("Công bố", local_time(pin.published_at)), ("Gold", pin.data_version),
            ("Trend", pin.trend), ("Incident", pin.incident), ("Decision", pin.score),
        ) if value)
    st.html(f"""
        <header class="bs-mast">
          <a class="bs-brand" href="./">{LOGO} BookScope</a>
          <a class="bs-search" href="./books" aria-label="Tìm sách hoặc tác giả"></a>
          <button class="bs-about" popovertarget="bs-about">Giới thiệu</button>
          <button class="bs-burger" aria-label="Mở menu" popovertarget="bs-menu"><i></i></button>
        </header>
        <nav id="bs-menu" class="bs-panel" popover="auto" aria-label="Menu">
          <button class="bs-close" popovertarget="bs-menu" aria-label="Đóng menu">×</button>
          <a href="./">{LOGO} BookScope</a>
          <small>Khám phá</small>{LINKS}
          <small>Dự án</small>
          <button popovertarget="bs-about">Giới thiệu</button>
          <a href="{SOURCE}" target="_blank">Dữ liệu nguồn ↗</a>
        </nav>
        <aside id="bs-about" class="bs-panel" popover="auto" aria-label="Giới thiệu">
          <button class="bs-close" popovertarget="bs-about" aria-label="Đóng">×</button>
          <h2>Giới thiệu BookScope</h2>
          <p>BookScope phân tích lượt mượn sách tại Thư viện Công cộng Seattle.
          Tổng quan bao gồm toàn bộ lượt mượn đủ điều kiện. Xếp hạng theo phạm vi chi tiết của phiên bản.
          Điểm ưu tiên chỉ áp dụng cho nhóm sách đã chọn (cohort).</p>
          <h3>Phiên bản đang đọc</h3><dl>{versions}</dl>
        </aside>""")


def landing(pin: data.Publication) -> None:
    rows = data.overview(pin)
    months = sorted({row["month_start"] for row in rows})
    period = f" từ {month_label(months[0])} đến {month_label(months[-1])}" if months else ""
    cards = "".join(f"""
        <a class="bs-card" href="./{path}">
          <h2>{escape(title)}</h2>
          <img src="./app/static/{path}.png" alt="" width="990" height="600">
          <span>{escape(description)}<b>Khám phá →</b></span>
        </a>""" for path, (title, description) in SECTIONS.items())
    st.html(f"""
        <section class="bs-home">
          <div class="bs-hero">
            {LOGO}<h1>Seattle đang đọc gì?</h1>
            <p>Khám phá xu hướng mượn sách tại Thư viện Công cộng Seattle{period}
            <span>Công bố {local_time(pin.published_at).split()[0]}</span></p>
          </div>
          <details class="bs-guide">
            <summary>Lần đầu dùng BookScope? Tìm hiểu cách đọc dữ liệu.<b>Hướng dẫn →</b></summary>
            <ol>
              <li>Chọn khoảng tháng và định dạng trong <a href="./overview">Tổng quan</a>.</li>
              <li>Tra theo tên sách hoặc tác giả trong <a href="./books">Sách &amp; Xếp hạng</a>.
              Khoảng trống là tháng thiếu quan sát. Số 0 là tháng ghi nhận không có lượt mượn.</li>
              <li>Đối chiếu điểm ưu tiên với độ phủ của nhóm sách và các kỳ có sự cố trước khi ra quyết định.</li>
            </ol>
          </details>
          <nav class="bs-cards" aria-label="Khám phá">{cards}</nav>
        </section>""")
    if months:
        start, end = months[0], months[-1]
        count = totals(rows, FORMATS, start, end, all_eligible=True)[0]
        with st.container(key="featured"):
            st.metric("Tổng lượt mượn", number(count))
            st.caption(f"{month_label(start)} – {month_label(end)} - Tất cả định dạng - {data.OVERVIEW}")
            checkout_chart(monthly_totals(rows, FORMATS, start, end, all_eligible=True), data.incidents(pin))
            st.html('<a class="bs-action" href="./overview">Xem toàn bộ xu hướng →</a>')


def footer(pin: data.Publication) -> None:
    st.html(f"""
        <footer class="bs-footer">
          <section>
            <a href="./" class="bs-wordmark">{LOGO} BookScope</a>
            <p>Xu hướng mượn sách tại Thư viện Công cộng Seattle.</p>
            <a href="{SOURCE}" target="_blank">Seattle Public Library, Checkouts by Title ↗</a>
          </section>
          <nav aria-label="Các trang"><small>Khám phá</small>{LINKS}</nav>
          <section><small>Dữ liệu</small>
            <p>Công bố lúc {local_time(pin.published_at)}<br>(giờ Việt Nam)</p>
            <button popovertarget="bs-about">Phiên bản đang đọc →</button>
          </section>
        </footer>""")
