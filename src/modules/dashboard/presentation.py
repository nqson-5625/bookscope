"""Shared formatting and charts for the Streamlit pages."""

from base64 import b64encode
from datetime import date
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from modules.gold_analytics_marts.kpi_reference import rate


FORMATS = {"EBOOK": "Sách điện tử", "PRINT_BOOK": "Sách in"}
FONT_FAMILY = "Arial"
COLORS = {"EBOOK": "#17786b", "PRINT_BOOK": "#b57833"}
MODES = ("FLAGGED", "RAW", "EXCLUDED")
STATUS = {
    "READY": "Đủ bằng chứng", "CONTEXT": "Có bối cảnh sự cố",
    "INSUFFICIENT_RELIABLE_DATA": "Thiếu dữ liệu đáng tin cậy",
    "INSUFFICIENT_HISTORY": "Thiếu lịch sử", "UNDEFINED_GROWTH": "Mẫu số bằng 0",
    "INSUFFICIENT_COMPARISON_SET": "Tập so sánh quá nhỏ", "NEW_ACTIVITY": "Hoạt động mới",
    "NO_ACTIVITY": "Không có hoạt động", "MISSING": "Thiếu quan sát", "RISING": "Tăng",
    "FALLING": "Giảm", "STABLE": "Ổn định", "LOW_VOLUME": "Lượt mượn thấp",
    "HIGH": "Cao bất thường", "LOW": "Thấp bất thường", "NONE": "Trong ngưỡng",
    "ZERO_MAD": "MAD bằng 0", "OK": "Đủ dữ liệu",
}
REASONS = {
    "HIGH_VOLUME": "Lượt mượn cao", "POSITIVE_GROWTH": "Tăng trưởng tích cực",
    "STABLE_ACTIVITY": "Lượt mượn ổn định", "NO_STRONG_SIGNAL": "Chưa có tín hiệu mạnh",
    "SELECTED_COHORT_ONLY": "Chỉ áp dụng trong cohort đã chọn",
    "UNVALIDATED_WEIGHTS": "Trọng số thử nghiệm", "INCIDENT_CONTEXT": "Có bối cảnh sự cố",
    "MISSING_OBSERVATIONS": "Thiếu quan sát", "ZERO_BASELINE": "Mẫu số bằng 0",
    "INCIDENT_WINDOW": "Cửa sổ chạm kỳ sự cố", "SMALL_COMPARISON_SET": "Tập so sánh nhỏ",
}
LABELS = {
    "rank": "Hạng", "title_display": "Tên sách", "creator_raw": "Tác giả",
    "checkouttype_raw": "Kênh", "month_start": "Tháng", "checkouts": "Lượt mượn",
    "rolling_3m_sum": "Lượt mượn 3 tháng", "book_growth_3m": "Tăng trưởng 3 tháng",
    "trend_label": "Xu hướng", "anomaly_status": "Bất thường", "score": "Điểm / 100",
    "reliability_status": "Độ tin cậy", "records": "Số bản ghi", "status": "Trạng thái",
    "format_key": "Định dạng", "incident_mode": "Chế độ", "source_row_number": "Dòng nguồn",
    "source_snapshot_id": "Snapshot nguồn", "source_record_count": "Số dòng nguồn",
    "metric_code": "Phép kiểm", "field": "Trường", "rate_percent": "Tỷ lệ (%)",
    "severity": "Mức kiểm tra", "observed_value": "Giá trị quan sát", "expected_value": "Giá trị kỳ vọng",
    "run_id": "Mã lần chạy", "operation": "Thao tác", "step_name": "Bước",
    "started_at": "Bắt đầu (giờ Việt Nam)", "finished_at": "Kết thúc (giờ Việt Nam)",
    "elapsed_seconds": "Thời gian (giây)", "data_version": "Publication", "error_json": "Chi tiết lỗi",
}


def number(value) -> str:
    return "—" if value is None else f"{value:,d}".replace(",", ".")


def percent(value, *, signed: bool = False, precision: int = 1) -> str:
    return "—" if value is None else format(value, f"{'+' if signed else ''}.{precision}%").replace(".", ",")


def month_label(value: date) -> str:
    return value.strftime("%m/%Y")


def local_time(value) -> str:
    return value.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m/%Y %H:%M") if value else "—"


def shift(month: date, offset: int) -> date:
    year, index = divmod(month.year * 12 + month.month - 1 + offset, 12)
    return date(year, index + 1, 1)


def totals(rows, formats, start, end):
    lookup = {(row["month_start"], row["format_key"]): row["checkouts"] for row in rows}

    def complete(month):
        values = [lookup.get((month, fmt)) for fmt in formats]
        return None if None in values else sum(values)

    count = (end.year - start.year) * 12 + end.month - start.month + 1
    months = [complete(shift(start, i)) for i in range(count)]
    latest = complete(end)
    return (None if None in months else sum(months), latest,
            rate(latest, complete(shift(end, -1))), rate(latest, complete(shift(end, -12))))


def hero() -> None:
    image = Path(__file__).with_name("library-shelves.webp")
    background = ""
    if image.is_file():
        encoded = b64encode(image.read_bytes()).decode("ascii")
        background = (
            "background-image:linear-gradient(90deg,#113a35 38%,#113a35cf 58%,#113a3522),"
            f"url('data:image/webp;base64,{encoded}');"
        )
    st.html(f"""<section class="bookscope-hero" style="{background}">
        <p>Seattle Public Library</p><h1>Tổng quan lượt mượn</h1>
        <div>Lượt mượn sách điện tử và sách in theo tháng</div>
    </section>""")


def context(pin, scope: str, period: str, formats: str, version: str | None = None) -> None:
    fields = [("Phạm vi", scope), ("Kỳ", period), ("Định dạng", formats),
              ("Publication", pin.data_version)]
    if version:
        fields.append(("Quy tắc", version))
    parts = [f'<span><small>{escape(label)}</small><strong title="{escape(value)}">'
             f'{escape(value[:12] + "…" if label == "Publication" else value)}</strong></span>'
             for label, value in fields]
    st.html(f'<div class="bookscope-context">{"".join(parts)}</div>')


def cohort_metrics(summary: dict | None) -> None:
    values = summary or {}
    records, coverage = st.columns(2)
    records.metric("Bản ghi cohort có quan sát", number(values.get("active_book_records")),
                   help="Số bản ghi cohort có quan sát trong tháng và định dạng đang chọn, kể cả 0 lượt mượn.")
    coverage.metric("Độ phủ lượt mượn của cohort", percent(values.get("cohort_coverage"), precision=2),
                    help="Lượt mượn của cohort chia tổng lượt mượn cùng tháng và định dạng trong phạm vi tổng quan.")
    st.caption("Quy mô và độ phủ theo tháng, định dạng và publication ở trên. "
               "Tìm kiếm, Top-K và chế độ sự cố không thay đổi phạm vi cohort; tập so sánh chấm điểm phụ thuộc cửa sổ bằng chứng.")
    if summary is None:
        st.info("Chưa có chỉ số quy mô và độ phủ cohort cho phạm vi đã chọn.")


def next_incidents(rows, formats, start, end):
    return [row for row in rows if row["start_month"] <= end and row["end_month"] >= start
            and set(row["context_formats"]).intersection(formats)]


def incident_note(rows) -> None:
    if rows:
        covered = ", ".join(f"{month_label(row['start_month'])}–{month_label(row['end_month'])}"
                            for row in rows)
        st.warning(f"Có kỳ được gắn cờ sự cố trong {covered}. Hãy xem bối cảnh khi diễn giải biến động.",
                   icon=":material/info:")


def checkout_chart(rows, incidents, *, by_format: bool = False) -> None:
    chart_rows = [{"month": row["month_start"], "checkouts": row["checkouts"],
                   "format": FORMATS[row["format_key"]] if by_format else "Bản ghi"} for row in rows]
    axis = alt.X("month:T", title=None, axis=alt.Axis(format="%m/%y", tickCount=8))
    line = alt.Chart(pd.DataFrame(chart_rows)).encode(
        x=axis, y=alt.Y("checkouts:Q", title="Lượt mượn", axis=alt.Axis(format="~s")),
        color=alt.Color("format:N", title=None, scale=alt.Scale(domain=list(FORMATS.values()),
                        range=list(COLORS.values())), legend=alt.Legend(orient="top"))
        if by_format else alt.value(COLORS["EBOOK"]),
        tooltip=[alt.Tooltip("month:T", title="Tháng", format="%m/%Y"),
                 alt.Tooltip("format:N", title="Chuỗi"),
                 alt.Tooltip("checkouts:Q", title="Lượt mượn", format=",.0f")],
    )
    layers = []
    if incidents:
        first, last = rows[0]["month_start"], rows[-1]["month_start"]
        shading = [{"start": max(row["start_month"], first),
                    "end": min(shift(row["end_month"], 1), shift(last, 1)),
                    "name": row["incident_id"]} for row in incidents]
        layers.append(alt.Chart(pd.DataFrame(shading)).mark_rect(color="#e8ba69", opacity=0.22)
                      .encode(x="start:T", x2="end:T", tooltip=alt.Tooltip("name:N", title="Sự cố")))
    layers.extend([line.mark_line(strokeWidth=3, invalid="break-paths-show-domains"),
                   line.mark_circle(size=48, opacity=0.9)])
    st.altair_chart(alt.layer(*layers).properties(height=260).configure(font=FONT_FAMILY).configure_view(stroke=None)
                    .configure_axis(labelColor="#51605b", gridColor="#e7eeea", domain=False),
                    width="stretch", theme=None)


def format_share(rows) -> None:
    amounts = {key: sum(row["checkouts"] for row in rows if row["format_key"] == key)
               for key in FORMATS}
    denominator = sum(amounts.values())
    if denominator == 0:
        st.info("Tỷ trọng chưa xác định vì tổng lượt mượn bằng 0.")
        return
    frame = pd.DataFrame([{"format": FORMATS[key], "count": value, "share": value / denominator}
                          for key, value in amounts.items()])
    chart = alt.Chart(frame).mark_arc(innerRadius=65, outerRadius=94, cornerRadius=3).encode(
        theta="count:Q", color=alt.Color("format:N", title=None,
            scale=alt.Scale(domain=list(FORMATS.values()), range=list(COLORS.values())), legend=None),
        tooltip=[alt.Tooltip("format:N", title="Định dạng"),
                 alt.Tooltip("count:Q", title="Lượt mượn", format=",.0f"),
                 alt.Tooltip("share:Q", title="Tỷ trọng", format=".1%")],
    ).properties(height=195).configure(font=FONT_FAMILY)
    st.altair_chart(chart, width="stretch", theme=None)
    for key, val in amounts.items():
        st.html(f'<div class="bookscope-share"><i style="background:{COLORS[key]}"></i>'
                f'<span>{FORMATS[key]}</span><strong>{percent(val / denominator)}</strong></div>')


def table(rows, columns=None, *, height="auto") -> None:
    frame = pd.DataFrame(rows, columns=columns)
    for column in ("started_at", "finished_at"):
        if column in frame:
            frame[column] = [local_time(row.get(column)) for row in rows]
    for column in ("book_growth_3m", "mom_change", "yoy_change"):
        if column in frame:
            frame[column] = [percent(row.get(column), signed=True) for row in rows]
    for column in ("trend_label", "anomaly_status", "reliability_status"):
        if column in frame:
            frame[column] = frame[column].map(lambda value: STATUS.get(value, value))
    st.dataframe(frame.rename(columns=LABELS), hide_index=True, width="stretch", height=height)


def csv_download(rows, name, label="Tải CSV") -> None:
    safe = [{key: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
             else value for key, value in row.items()} for row in rows]
    csv = pd.DataFrame(safe).to_csv(index=False).encode("utf-8-sig")
    st.download_button(label, csv, f"bookscope-{name}.csv", "text/csv", icon=":material/download:",
                       on_click="ignore")


def record_select(rows, label, key):
    labels = {row["book_record_key"]: (f"{row['title_display']} · {row['creator_raw'] or 'Chưa rõ tác giả'}"
              f" · {row['checkouttype_raw']} · {row['book_record_key'][:8]}") for row in rows}
    return st.selectbox(label, labels, format_func=labels.__getitem__, key=key)
