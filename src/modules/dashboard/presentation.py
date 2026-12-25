"""Shared formatting and charts for the Streamlit pages."""

from datetime import date
from html import escape
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

from modules.book_formats import FORMAT_LABELS as FORMATS
from modules.gold_analytics_marts.kpi_reference import rate


FONT_FAMILY = "Inter"
BLUE = "#3f88cc"
COLORS = {"EBOOK": "#ed8b00", "PRINT_BOOK": "#71529e", "AUDIOBOOK": "#147e74", "COMIC": "#b4496b"}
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


def monthly_totals(rows, formats, start, end, *, all_eligible=False):
    """Keep missing calendar months and partial totals distinct from observed zeros."""
    lookup = {(row["month_start"], row["format_key"]): row["checkouts"] for row in rows}
    series = []
    month = start
    while month <= end:
        values = [lookup.get((month, fmt)) for fmt in formats]
        if all_eligible:
            # A verified overview may have only one eligible format for this month.
            values = [value for value in values if value is not None]
        series.append({"month_start": month, "checkouts": sum(values) if values and None not in values else None})
        month = shift(month, 1)
    return series


def totals(rows, formats, start, end, *, all_eligible=False):
    series = monthly_totals(rows, formats, min(start, shift(end, -12)), end, all_eligible=all_eligible)
    months = [r["checkouts"] for r in series if r["month_start"] >= start]
    latest = months[-1]
    return (None if None in months else sum(months), latest,
            rate(latest, series[-2]["checkouts"]), rate(latest, series[-13]["checkouts"]))


def page_heading(title: str, description: str, *, overview: bool = False) -> None:
    style = "bs-overview" if overview else "bs-heading"
    st.html(f'<div class="{style}"><h1>{escape(title)}</h1><p>{escape(description)}</p></div>')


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
    st.caption("Quy mô và độ phủ tính cho toàn cohort trong tháng và định dạng đã chọn, "
               "không đổi theo tìm kiếm, Top-K hay chế độ sự cố.")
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


def chart_values(rows, *, by_format: bool, average: bool):
    """Trailing means require all three observations, even across a year boundary."""
    series = {(r["month_start"], r.get("format_key")): r["checkouts"] for r in rows}
    values = []
    for (month, fmt), count in sorted(series.items()):
        window = [series.get((shift(month, -i), fmt)) for i in range(3)]
        mean = sum(window) / 3 if None not in window else None
        values.append({"month": month.isoformat(), "label": month_label(month),
                       "count": count, "value": mean if average else count,
                       "format": FORMATS[fmt] if by_format else "Tổng"})
    return values


def checkout_chart(rows, incidents, *, by_format: bool = False, average: bool = True) -> None:
    values = chart_values(rows, by_format=by_format, average=average)
    if not any(r["count"] is not None for r in values):
        st.info("Không có quan sát trong khoảng thời gian này.")
        return
    has_line = any(r["value"] is not None for r in values)
    months = sorted({r["month_start"] for r in rows})
    # Ordinal months give each bar and its incident shading exactly the same width.
    ticks = [m.isoformat() for m in months[::max(1, (len(months) + 6) // 7)]]
    x = alt.X("month:O", title=None, axis=alt.Axis(
        values=ticks, labelExpr="substring(datum.value, 5, 7) + '/' + substring(datum.value, 2, 4)",
        labelAngle=0, labelOverlap=True, grid=False, tickSize=0, labelPadding=10))
    scale_axis = alt.Axis(format="~s", tickCount=5, domain=False, ticks=False)
    y = alt.Y("value:Q", title=None, axis=scale_axis)
    counts = alt.Y("count:Q", title=None, axis=scale_axis)
    label = "Trung bình 3 tháng" if average else "Lượt mượn"
    tooltip = [alt.Tooltip("label:N", title="Tháng"),
               alt.Tooltip("count:Q", title="Lượt mượn", format=",.0f")]
    if average and has_line:
        tooltip.append(alt.Tooltip("value:Q", title=label, format=",.1f"))
    if by_format:
        tooltip.insert(1, alt.Tooltip("format:N", title="Định dạng"))
    chart = alt.Chart(pd.DataFrame(values)).encode(x=x, tooltip=tooltip)
    layers = []
    shaded = [{"month": m.isoformat(), "name": event["incident_id"]}
              for event in incidents for m in months if event["start_month"] <= m <= event["end_month"]]
    if shaded:
        layers.append(alt.Chart(pd.DataFrame(shaded)).mark_rect(color="#191919", opacity=0.055)
                      .encode(x=x, tooltip=alt.Tooltip("name:N", title="Sự cố")))
    if by_format:
        color = alt.Color("format:N", title=None, scale=alt.Scale(
            domain=list(FORMATS.values()), range=list(COLORS.values())), legend=None)
        line = chart.encode(y=y, color=color)
        # Preserve individual observations if the mean is unavailable.
        layers.append(chart.mark_circle(size=28, opacity=0.55).encode(y=counts, color=color))
        keys = [(COLORS[key], FORMATS[key]) for key in FORMATS if any(r["format_key"] == key for r in rows)]
    else:
        layers.append(chart.mark_bar(color=BLUE, opacity=0.32, width=alt.RelativeBandSize(band=0.82))
                      .encode(y=counts))
        if any(r["count"] == 0 for r in values):
            layers.append(chart.transform_filter(alt.datum.count == 0).mark_circle(color=BLUE, size=35)
                          .encode(y=counts))
        line = chart.encode(y=y, color=alt.value(BLUE))
        keys = [("#b9d5f0", "Từng tháng")]
        if average and has_line:
            keys.append((BLUE, label))
    if has_line:
        # A single three-month mean needs a point because there is no line segment yet.
        layers.append(line.mark_line(strokeWidth=2, point=average and len(months) == 3,
                                     invalid="break-paths-show-domains"))
    graph = (alt.layer(*layers).properties(height=310).configure(font=FONT_FAMILY)
             .configure_view(stroke=None).configure_axis(labelColor="#727783", gridColor="#e9e7e4",
                                                        domainColor="#9ca3aa", labelFontSize=12))
    st.altair_chart(graph, width="stretch", theme=None)
    if shaded:
        keys.append(("#dedede", "Kỳ có sự cố"))
    labels = "".join(f'<span><i style="background:{color}"></i>{name}</span>' for color, name in keys)
    st.html(f'<div class="bs-legend">{labels}</div>')
    if average and not has_line:
        st.caption("Cần ba tháng có quan sát liên tiếp để tính trung bình.")


def observed_formats(rows) -> tuple[str, ...]:
    observed = {row["format_key"] for row in rows}
    return tuple(fmt for fmt in FORMATS if fmt in observed)


def format_share(rows) -> None:
    amounts = {key: sum(row["checkouts"] for row in rows if row["format_key"] == key)
               for key in observed_formats(rows)}
    denominator = sum(amounts.values())
    if denominator == 0:
        st.info("Tỷ trọng chưa xác định vì tổng lượt mượn bằng 0.")
        return
    bars = "".join(f'<i style="width:{val / denominator:.5%};background:{COLORS[key]}"></i>'
                   for key, val in amounts.items())
    labels = "".join(f'<span><i style="background:{COLORS[key]}"></i>{FORMATS[key]} '
                     f'<strong>{percent(val / denominator)}</strong></span>' for key, val in amounts.items())
    st.html(f'<div class="bs-share">{bars}</div><div class="bs-legend">{labels}</div>')


def ranking_shelf(rows, metric: str, heading: str) -> None:
    """Show ranked books with a shared placeholder for unavailable cover images."""
    books = []
    for row in rows:
        title = escape(row["title_display"])
        author = escape(row["creator_raw"] or "Chưa rõ tác giả")
        value = (f'{number(row["rolling_3m_sum"])} lượt mượn' if metric == "volume"
                 else percent(row["book_growth_3m"], signed=True))
        books.append(f"""
            <li><div class="bs-jacket"><span>{number(row["rank"])}</span>
              <div class="bs-cover-placeholder" aria-hidden="true"></div>
            </div>
            <strong>{title}</strong>{author}<em>{value}</em></li>""")
    st.html(f'<section class="bs-ranking"><h2>{escape(heading)}</h2>'
            f'<ol>{"".join(books)}</ol></section>')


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
    labels = {row["book_record_key"]: (f"{row['title_display']} - {row['creator_raw'] or 'Chưa rõ tác giả'}"
              f" - {row['checkouttype_raw']} - {row['book_record_key'][:8]}") for row in rows}
    return st.selectbox(label, labels, format_func=labels.__getitem__, key=key)
