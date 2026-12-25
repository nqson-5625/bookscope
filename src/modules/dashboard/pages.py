"""The four BookScope views for librarians and data operators."""

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

from modules.dashboard import data
from modules.dashboard.presentation import (
    FORMATS, MODES, REASONS, STATUS, checkout_chart, cohort_metrics, context, csv_download, format_share,
    incident_note, local_time, month_label, monthly_totals, next_incidents, number, page_heading, percent,
    observed_formats, ranking_shelf, record_select, shift, table, totals,
)


def overview_page(pin: data.Publication) -> None:
    rows = data.overview(pin)
    months = sorted({row["month_start"] for row in rows})
    if not months:
        st.info("Chưa có dữ liệu tổng hợp cho publication này.")
        return
    available = observed_formats(rows)
    heading = st.container()
    with st.container(horizontal=True, vertical_alignment="center", key="chart_controls"):
        view = st.segmented_control("Hiển thị", ["Tổng", "Theo định dạng"], default="Tổng",
                                    label_visibility="collapsed")
        average = st.checkbox("Trung bình 3 tháng", value=True,
                              help="Tính từ tháng hiện tại và hai tháng liền trước trong khoảng đang xem.")
        format_key = st.selectbox("Định dạng", (None, *available), width=190, label_visibility="collapsed",
                                  format_func=lambda key: FORMATS.get(key, "Tất cả định dạng"))
    chart = st.container()
    start, end = months[0], months[-1]
    if len(months) > 1:
        start, end = st.select_slider("Khoảng thời gian", months, value=(start, end),
                                      format_func=month_label, label_visibility="collapsed")
    formats = (format_key,) if format_key else available
    period = f"{month_label(start)} – {month_label(end)}"
    media = FORMATS.get(format_key, "Tất cả định dạng")
    selected = [r for r in rows if start <= r["month_start"] <= end and r["format_key"] in formats]
    incident_rows = next_incidents(data.incidents(pin), formats, start, end)
    all_count, latest, mom, yoy = totals(rows, formats, start, end, all_eligible=format_key is None)
    with heading:
        page_heading("Lượt mượn tại Thư viện Công cộng Seattle",
                     f"{number(all_count)} lượt mượn - {media} - {period}", overview=True)
    with chart:
        if selected:
            split = view == "Theo định dạng"
            if split:
                series = [dict(row, format_key=fmt) for fmt in formats
                          for row in monthly_totals(rows, (fmt,), start, end)]
            else:
                series = monthly_totals(rows, formats, start, end, all_eligible=format_key is None)
            checkout_chart(series, incident_rows, by_format=split, average=average)
        else:
            st.info("Không có quan sát trong phạm vi đã chọn.")
    with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
        st.caption("Nguồn - Seattle Public Library, Checkouts by Title")
        if selected:
            csv_download([{"scope_id": data.OVERVIEW, "publication_version": pin.data_version, **row}
                          for row in selected], "overview")
    incident_note(incident_rows)
    context(pin, data.OVERVIEW, period, media)
    cards = st.columns(4)
    cards[0].metric("Tổng lượt mượn", number(all_count), help="Tổng của các tháng và định dạng đang chọn.")
    cards[1].metric(f"Lượt mượn {month_label(end)}", number(latest))
    for card, title, (value, status) in ((cards[2], "So với tháng trước", mom),
                                         (cards[3], "So với cùng kỳ năm trước", yoy)):
        card.metric(title, percent(value, signed=True), help=STATUS.get(status, status))
    st.subheader("Tỷ trọng định dạng")
    st.caption(f"{period} - Tất cả định dạng có dữ liệu")
    if totals(rows, available, start, end)[0] is None:
        st.info("Một số tháng thiếu định dạng. Tổng và tỷ trọng chỉ tính các quan sát có trên nguồn.")
    format_share([r for r in rows if start <= r["month_start"] <= end])
    if selected:
        with st.expander("Dữ liệu theo tháng và snapshot nguồn"):
            table(selected, ["month_start", "format_key", "checkouts", "mom_change",
                             "yoy_change", "source_snapshot_id"])


def explorer_page(pin: data.Publication) -> None:
    cohort = pin.detail_scope == data.DETAIL
    label = "cohort BookScope" if cohort else "toàn bộ sách thuộc các mã đã duyệt"
    page_heading("Sách & Xếp hạng", f"Tra cứu lượt mượn theo tên sách hoặc tác giả trong {label}.")
    months = data.calendar(pin)
    if not months:
        st.info("Chưa có lịch dữ liệu sách.")
        return
    search = st.text_input("Tên sách hoặc tác giả", placeholder="Tìm tên sách hoặc tác giả",
                           icon=":material/search:", label_visibility="collapsed", width=560, max_chars=120).strip()
    period, medium, ranking = st.columns(3)
    month = period.selectbox("Tháng xếp hạng", months, format_func=month_label, key="books_month")
    fmt = medium.selectbox("Định dạng", observed_formats(data.overview(pin)),
                           format_func=FORMATS.__getitem__, key="books_format")
    metric = ranking.selectbox("Xếp theo", ("volume", "growth"),
        format_func={"volume": "Lượt mượn 3 tháng", "growth": "Tăng trưởng 3 tháng"}.__getitem__)
    rows = data.rankings(pin, month, fmt, metric, search)
    if rows and not search:
        heading = "Sách được mượn nhiều nhất" if metric == "volume" else "Sách tăng trưởng cao nhất"
        ranking_shelf(rows[:5], metric, f"{heading} trong {label} - {month_label(month)}")
    context(pin, pin.detail_scope, month_label(month), FORMATS[fmt], pin.trend)
    summary = data.cohort_summary(pin, month, fmt)
    if cohort:
        cohort_metrics(summary)
        config = Path(__file__).resolve().parents[3] / "configs/project_foundation.json"
        selection = json.loads(config.read_bytes())["detail_selection"]
        cutoff = date.fromisoformat(selection["backtest_earliest_evaluation_month"] + "-01")
        if month < cutoff:
            st.info(f"Xếp hạng cohort trước {month_label(cutoff)} chỉ dùng để mô tả lịch sử.")
    elif summary:
        st.metric("Bản ghi sách có quan sát", number(summary["active_book_records"]))
    st.caption("Mỗi dòng nhóm theo tên, tác giả, định dạng và kênh mượn.")
    incident_rows = data.incidents(pin)
    incident_note(next_incidents(incident_rows, (fmt,), shift(month, -5 if metric == "growth" else -2), month))
    if not rows:
        st.info("Không tìm thấy bản ghi phù hợp với bộ lọc này.")
        return
    with st.container():
        st.subheader("Kết quả tra cứu" if search else "Bảng xếp hạng")
        st.caption("Tối đa 50 kết quả. Hạng được tính trong cùng phạm vi, tháng và định dạng.")
        table(rows, ["rank", "title_display", "creator_raw", "checkouttype_raw", "checkouts",
                     "rolling_3m_sum", "book_growth_3m"], height=300)
        csv_download([{"scope_id": pin.detail_scope, "publication_version": pin.data_version,
                       "month_start": month, "format_key": fmt, "ranking_metric": metric, **row}
                      for row in rows], "rankings")

    st.subheader("Lịch sử bản ghi")
    selection, horizon = st.columns([3, 1])
    with selection:
        key = record_select(rows, "Bản ghi sách", "books_record")
    windows = sorted({min(n, len(months)) for n in (12, 24, len(months))})
    window = horizon.selectbox("Cửa sổ lịch sử", windows, index=len(windows) - 1,
                               format_func=lambda n: f"{n} tháng", key="books_window")
    history = data.book_history(pin, key, month, window)
    if not history:
        st.info("Bản ghi này chưa có lịch sử tại kỳ đã chọn.")
        return
    start, end = history[0]["month_start"], history[-1]["month_start"]
    context(pin, pin.detail_scope, f"{month_label(start)} – {month_label(end)}", FORMATS[fmt], pin.trend)
    st.caption(f"{number(sum(row['observed'] for row in history))}/{len(history)} tháng có quan sát. "
               "Khoảng trống trên đồ thị là tháng thiếu dữ liệu. Điểm 0 là tháng quan sát được 0 lượt.")
    events = next_incidents(incident_rows, (fmt,), start, end)
    incident_note(events)
    average = st.checkbox("Trung bình 3 tháng", value=True)
    checkout_chart(history, events, average=average)
    with st.expander("Quan sát, xu hướng và snapshot nguồn"):
        table(history)
        csv_download([{"scope_id": pin.detail_scope, "publication_version": pin.data_version,
                       "format_key": fmt, "book_record_key": key, "trend_rules_version": pin.trend, **row}
                      for row in history], "book-history")


def decision_page(pin: data.Publication) -> None:
    page_heading("Hỗ trợ quyết định", "Xem điểm ưu tiên, bằng chứng và độ tin cậy của từng sách trong cohort.")
    if pin.detail_scope != data.DETAIL:
        st.info("Điểm ưu tiên chỉ áp dụng cho phiên bản cohort. Phiên bản này dùng toàn bộ sách đủ điều kiện.")
        return
    months = data.calendar(pin, decision=True) if pin.score else []
    if not months:
        context(pin, pin.detail_scope, "Chưa có kỳ chấm điểm", "Tất cả định dạng")
        st.info("Chưa có phiên bản Decision Support đã công bố cho dashboard.")
        return
    period, medium, handling, limit = st.columns(4)
    month = period.selectbox("Kỳ đánh giá", months, format_func=month_label, key="decision_month")
    fmt = medium.selectbox("Định dạng", observed_formats(data.overview(pin)),
                           format_func=FORMATS.__getitem__, key="decision_format")
    mode = handling.selectbox("Chế độ sự cố", MODES, help="FLAGGED để trống điểm nếu cửa sổ bằng chứng chạm sự cố. "
                             "RAW giữ dữ liệu gốc. EXCLUDED loại các tháng theo chính sách.")
    k = limit.selectbox("Ngưỡng hạng Top-K", (10, 20, 50), index=1)
    search = st.text_input("Tìm bản ghi để xem giải thích", placeholder="Tìm sách hoặc tác giả để xem giải thích",
                           icon=":material/search:", label_visibility="collapsed", width=560, max_chars=120).strip()
    context(pin, pin.detail_scope, month_label(month), FORMATS[fmt], pin.score)
    cohort_metrics(data.cohort_summary(pin, month, fmt))
    counts, rows = data.decision_candidates(pin, month, fmt, mode, k, search)
    incident_note(next_incidents(data.incidents(pin), (fmt,), shift(month, -5), month))
    with st.expander("Độ tin cậy của toàn nhóm", expanded=not rows):
        table(counts, ["reliability_status", "records"])
    if not rows:
        st.info("Không có ứng viên phù hợp. Bạn có thể tra tên sách hoặc tác giả để xem lý do một bản ghi thiếu điểm." if not search
                else "Không tìm thấy sách hoặc tác giả trong nhóm đã chọn.")
        return

    with st.container():
        st.subheader("Kết quả tra cứu" if search else f"Top {k} ứng viên trong cohort")
        if not search:
            st.caption("Giữ các bản ghi đồng hạng tại ngưỡng đã chọn.")
        table(rows, ["rank", "title_display", "creator_raw", "score", "reliability_status"], height=300)
        csv_download([{"scope_id": pin.detail_scope, "publication_version": pin.data_version,
                       "trend_rules_version": pin.trend, "incident_policy_version": pin.incident,
                       "score_version": pin.score, "evaluation_month": month, "format_key": fmt,
                       "incident_mode": mode, **row, **row["summary_metrics"]} for row in rows],
                     "decision-support")

    st.subheader("Giải thích điểm")
    key = record_select(rows, "Bản ghi cần xem xét", "decision_record")
    evidence = data.decision_evidence(pin, month, key)
    selected = next(row for row in evidence if row["incident_mode"] == mode)
    metrics, window = selected["summary_metrics"], selected["evidence_window"]
    values = selected["component_scores"] or {}
    total, volume, growth, stability = st.columns(4)
    total.metric("Điểm ưu tiên", f"{selected['score']:.2f} / 100" if selected["score"] is not None else "—")
    for card, code, name in ((volume, "V", "V - Lượt mượn"), (growth, "G", "G - Tăng trưởng"),
                             (stability, "S", "S - Ổn định")):
        value = values.get(code)
        card.metric(name, f"{value:.3f}" if value is not None else "—", help="Điểm thành phần trên thang 0–1.")
    start = window.get("start_month")
    start_label = month_label(date.fromisoformat(start)) if start else "—"
    end_label = month_label(date.fromisoformat(window["end_month"]))
    with st.container(border=True):
        st.markdown(f"**{STATUS.get(selected['reliability_status'], selected['reliability_status'])}**")
        st.write(f"Cửa sổ bằng chứng **{start_label} – {end_label}** - {window['observed_months']}/6 tháng có quan sát")
        st.write(f"Lượt mượn 3 tháng trước **{number(metrics['previous_3m_checkouts'])}** - "
                 f"3 tháng gần nhất **{number(metrics['recent_3m_checkouts'])}** - "
                 f"Tăng trưởng **{percent(metrics['growth_3m'], signed=True)}**")
        st.write(f"Tập so sánh **{number(metrics['comparison_books'])}** bản ghi")
        for title, field in (("Lý do", "reason_codes"), ("Giới hạn", "limitation_codes"),
                             ("Kỳ có cờ sự cố", "context_months"), ("Kỳ bị loại", "excluded_months")):
            items = selected[field]
            if items:
                st.write(f"**{title}** - " + ", ".join(month_label(v) if isinstance(v, date) else
                                                        REASONS.get(v, STATUS.get(v, v)) for v in items))
        with st.expander("So sánh RAW, FLAGGED và EXCLUDED"):
            table(evidence, ["incident_mode", "rank", "score", "reliability_status",
                             "context_months", "excluded_months"])


def reliability_page(pin: data.Publication) -> None:
    page_heading("Độ tin cậy dữ liệu", "Theo dõi chất lượng dữ liệu, truy vết snapshot và kiểm tra các lần chạy pipeline.")
    facts = data.reliability(pin)
    snapshots = facts["snapshots"]
    latest_data = max((row["month_start"] for row in snapshots), default=None)
    oldest_data = min((row["month_start"] for row in snapshots), default=None)
    period = f"{month_label(oldest_data)} – {month_label(latest_data)}" if latest_data else "—"
    context(pin, f"{data.OVERVIEW} - {pin.detail_scope}", period, "Tất cả định dạng")
    approved = next((row for row in facts["dq_runs"] if row["run_id"] == pin.dq_run_id), None)
    gate = facts["gate"] or {}
    quality, coverage, warnings, freshness = st.columns(4)
    quality.metric("Gate hiện tại", gate.get("status") or "—")
    coverage.metric("Phạm vi kỳ khớp", f"{number(gate.get('matched_period_scopes'))} / "
                    f"{number(gate.get('expected_period_scopes'))}")
    warnings.metric("Cảnh báo DQ công bố", number(approved["warning_count"]) if approved else "—")
    freshness.metric("Tháng mới nhất", month_label(latest_data) if latest_data else "—")
    latest_extraction = max((row["extracted_at"] for row in snapshots), default=None)
    st.caption(f"Snapshot mới nhất được trích xuất lúc {local_time(latest_extraction)} - "
               f"Công bố lúc {local_time(pin.published_at)} (giờ Việt Nam)")
    checks, events, history = st.tabs(("Kiểm tra chất lượng", "Timeline sự cố", "Pipeline & lineage"))

    with checks:
        options = {row["run_id"]: f"{row['status']} - {local_time(row['finished_at'])} - "
                   f"{'DQ của publication' if row['run_id'] == pin.dq_run_id else 'DQ mới nhất'}"
                   for row in facts["dq_runs"]}
        if options:
            run, when, level = st.columns([2, 1, 1])
            run_id = run.selectbox("Lần kiểm tra DQ", options, format_func=options.__getitem__)
            months = sorted({row["month_start"] for row in snapshots}, reverse=True)
            month = when.selectbox("Kỳ DQ", (None, *months),
                                   format_func=lambda value: month_label(value) if value else "Tất cả các kỳ")
            severity = level.selectbox("Mức kiểm tra", ("", "BLOCK", "WARN", "CONTEXT"),
                                       format_func=lambda value: value or "Tất cả")
            summary = next(row for row in facts["dq_runs"] if row["run_id"] == run_id)
            st.caption(f"{number(summary['result_count'])} kết quả - {number(summary['block_count'])} BLOCK - "
                       f"{number(summary['warning_count'])} WARN - {summary['contract_version']}")
            rows, failures = data.dq_results(run_id, month, severity)
            if rows:
                table(rows, height=290)
                st.caption("Hiển thị tối đa 200 kết quả, ưu tiên trạng thái BLOCK và WARN.")
            else:
                st.info("Không có kết quả DQ khớp bộ lọc.")
            st.subheader("Bản ghi bị cách ly")
            if failures:
                table(failures, height=260)
                st.caption("Hiển thị tối đa 100 lỗi thuộc snapshot và hợp đồng của lần kiểm tra đã chọn.")
            else:
                st.info("Không tìm thấy bản ghi bị cách ly trong phạm vi này.")
        else:
            st.info("Chưa có lần kiểm tra DQ để hiển thị.")

    with events:
        incidents = data.incidents(pin)
        if not incidents:
            st.info("Publication này chưa có bản ghi sự cố.")
        for incident in incidents:
            with st.container(border=True):
                st.subheader(f"{incident['event_date']:%d/%m/%Y} - {incident['incident_id']}")
                affected = ", ".join(FORMATS.get(code, code) for code in incident["context_formats"])
                st.caption(f"{month_label(incident['start_month'])} – {month_label(incident['end_month'])} - {affected}")
                st.text(incident["evidence_note"])
                for index, url in enumerate(incident["source_urls"], start=1):
                    if urlsplit(url).scheme == "https" and urlsplit(url).netloc:
                        st.link_button(f"Nguồn sự cố {index}", url, icon=":material/open_in_new:")

    with history:
        st.subheader("Lịch sử chạy pipeline")
        if facts["runs"]:
            table(facts["runs"], height=260)
            if facts["steps"]:
                run_id = st.selectbox("Chi tiết lần chạy", [row["run_id"] for row in facts["runs"]], key="pipeline_run")
                steps = [row for row in facts["steps"] if row["run_id"] == run_id]
                if steps:
                    table(steps, ["step_name", "status", "elapsed_seconds", "started_at", "finished_at",
                                  "data_version", "error_json"])
                    for step in steps:
                        if step["error_json"]:
                            with st.expander(f"Chi tiết lỗi - {step['step_name']}"):
                                st.json(step["error_json"])
                else:
                    st.caption("Lần chạy này chưa có bước được ghi nhận.")
        else:
            st.info("Chưa có lịch sử chạy pipeline.")
        st.subheader("Snapshot của publication")
        if snapshots:
            table(snapshots, height=345)
            csv_download([{"publication_version": pin.data_version, **row} for row in snapshots], "lineage")
        else:
            st.info("Publication này chưa có snapshot để truy vết.")
