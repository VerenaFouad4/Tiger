import json
from datetime import date, datetime, timedelta
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Pharmaceutical Water System Microbial Monitoring",
    page_icon="💧",
    layout="wide",
)

BASE_DIR = Path(__file__).parent
MASTER_POINTS_FILE = BASE_DIR / "master_points.json"
LOGS_FILE = BASE_DIR / "water_system_logs.json"

DAYS_ORDER = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
CLASSES = [
    "All",
    "City Water",
    "Pretreated Water",
    "Treated Water",
    "Purified Water",
    "WFI",
    "Pure Steam",
]


@st.cache_data
def load_master_points() -> list[dict]:
    if not MASTER_POINTS_FILE.exists():
        return []
    return json.loads(MASTER_POINTS_FILE.read_text(encoding="utf-8"))


def evaluate_result(count: float, alert_limit: float, action_limit: float) -> tuple[str, str]:
    if count > action_limit:
        return "🟣 ACTION HIT (OOS)", "🚨 ACTION EXCEEDED"
    if count > alert_limit:
        return "🔴 ALERT HIT", "⚠️ ALERT EXCEEDED"
    if count >= 0.8 * alert_limit:
        return "🔷 NEAR ALERT", "📈 DRIFT NEAR ALERT"
    return "✔ PASSED", "✅ STABLE"


def load_logs() -> list[dict]:
    if "water_logs" not in st.session_state:
        if LOGS_FILE.exists():
            try:
                st.session_state.water_logs = json.loads(LOGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                st.session_state.water_logs = []
        else:
            st.session_state.water_logs = []
    return st.session_state.water_logs


def save_logs(records: list[dict]) -> None:
    st.session_state.water_logs = records
    try:
        LOGS_FILE.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        # On read-only/ephemeral hosts, keep in session_state and allow JSON backup export
        pass


def get_scheduled_points(master_points: list[dict], day_name: str, class_filter: str) -> list[dict]:
    if day_name in ("Friday", "Saturday"):
        return []
    pts = [p for p in master_points if p["schedule"] == day_name or p["schedule"] == "Daily (Sun-Thu)"]
    if class_filter != "All":
        pts = [p for p in pts if p["classification"] == class_filter]
    return pts


def format_dmy(iso_date: str) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d.%m.%Y")
    except Exception:
        return iso_date


master_points = load_master_points()
points_by_id = {p["id"]: p for p in master_points}
logs = load_logs()

st.title("💧 Pharmaceutical Water System Microbial Monitoring & Traceability")
st.caption("Water System Bioburden Tracking, Microbial Trend Drift & Data Integrity Analysis | Developed by Gerges Fouad")

tab_daily, tab_history, tab_master_log, tab_master_points = st.tabs([
    "📅 Daily Routine Entry",
    "📈 Point Integrity & Trends",
    "🗄️ Master Historical Log",
    "📋 Master Point Specifications",
])

# ---------------------------------------------------------------------------
# TAB 1: DAILY ROUTINE ENTRY
# ---------------------------------------------------------------------------
with tab_daily:
    st.subheader("Daily Sampling Routine Entry")

    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.4, 1.2])
    with c1:
        default_date = st.session_state.get("daily_date", date.today())
        selected_date = st.date_input("Sampling Date", value=default_date, key="daily_date_picker")
        st.session_state["daily_date"] = selected_date

    computed_day_idx = (selected_date.weekday() + 1) % 7  # Monday=0 -> Sunday=0
    computed_day_name = DAYS_ORDER[computed_day_idx]

    with c2:
        selected_day = st.selectbox(
            "Schedule Day",
            DAYS_ORDER,
            index=computed_day_idx,
            key="daily_day_select",
        )
        if selected_day != computed_day_name:
            delta_days = DAYS_ORDER.index(selected_day) - computed_day_idx
            adjusted_date = selected_date + timedelta(days=delta_days)
            if adjusted_date != selected_date:
                st.session_state["daily_date"] = adjusted_date
                selected_date = adjusted_date

    with c3:
        class_filter = st.selectbox("Filter by Water Classification", CLASSES, key="daily_class_filter")

    with c4:
        default_zero = st.checkbox("Auto-default blank CFU to 0 on save", value=True)

    iso_date_str = selected_date.isoformat()
    scheduled_pts = get_scheduled_points(master_points, selected_day, class_filter)

    st.info(f"Scheduled Points for **{selected_day} ({format_dmy(iso_date_str)})**: **{len(scheduled_pts)}**")

    if not scheduled_pts:
        st.warning("No water samples scheduled for this day / filter (Weekend or no matching points).")
    else:
        existing_map = {
            r["pointId"]: r
            for r in logs
            if r.get("date") == iso_date_str
        }

        rows = []
        for idx, pt in enumerate(scheduled_pts, start=1):
            prev = existing_map.get(pt["id"], {})
            rows.append({
                "#": idx,
                "Point ID": pt["id"],
                "Location": pt["location"],
                "Classification": pt["classification"],
                "Loop": pt["loop"],
                "Count (CFU)": float(prev["count"]) if "count" in prev and prev["count"] is not None else None,
                "Unit": pt["unit"],
                "Alert Limit": pt["alert"],
                "Action Limit": pt["action"],
                "Organism ID": prev.get("organism", ""),
                "Remarks": prev.get("remarks", ""),
            })

        df_input = pd.DataFrame(rows)

        col_a, col_b, _ = st.columns([1.2, 1.2, 3])
        if col_a.button("⚡ Set All Visible to 0 CFU"):
            df_input["Count (CFU)"] = 0.0
            st.session_state["force_zero_df"] = df_input
        if col_b.button("🧹 Clear Visible Counts"):
            df_input["Count (CFU)"] = None
            st.session_state["force_zero_df"] = df_input

        working_df = st.session_state.pop("force_zero_df", df_input)

        edited_df = st.data_editor(
            working_df,
            use_container_width=True,
            hide_index=True,
            disabled=["#", "Point ID", "Location", "Classification", "Loop", "Unit", "Alert Limit", "Action Limit"],
            column_config={
                "Count (CFU)": st.column_config.NumberColumn("Count (CFU)", min_value=0.0, step=0.5),
            },
            key=f"editor_{iso_date_str}_{class_filter}",
        )

        # Live preview of compliance
        preview_records = []
        for _, r in edited_df.iterrows():
            val = r["Count (CFU)"]
            if pd.isna(val):
                if default_zero:
                    val = 0.0
                else:
                    continue
            status_text, behavior_text = evaluate_result(float(val), float(r["Alert Limit"]), float(r["Action Limit"]))
            preview_records.append({
                "Point ID": r["Point ID"],
                "Count (CFU)": float(val),
                "Status": status_text,
                "Behavior": behavior_text,
            })

        if preview_records:
            st.markdown("**Live Evaluation Preview**")
            st.dataframe(pd.DataFrame(preview_records), use_container_width=True, hide_index=True)

        b1, b2, b3 = st.columns([1.4, 1.4, 2])
        if b1.button("💾 Save Results to Master Log", type="primary"):
            updated_logs = [
                r for r in logs
                if not (r.get("date") == iso_date_str and r.get("pointId") in {p["id"] for p in scheduled_pts})
            ]
            saved_count = 0
            for _, r in edited_df.iterrows():
                val = r["Count (CFU)"]
                if pd.isna(val):
                    if default_zero:
                        val = 0.0
                    else:
                        continue
                pt = points_by_id[r["Point ID"]]
                count_num = float(val)
                status_text, behavior_text = evaluate_result(count_num, float(pt["alert"]), float(pt["action"]))
                updated_logs.append({
                    "date": iso_date_str,
                    "day": selected_day,
                    "pointId": pt["id"],
                    "location": pt["location"],
                    "classification": pt["classification"],
                    "loop": pt["loop"],
                    "count": count_num,
                    "unit": pt["unit"],
                    "alert": pt["alert"],
                    "action": pt["action"],
                    "status": status_text,
                    "behavior": behavior_text,
                    "organism": str(r.get("Organism ID") or "").strip(),
                    "remarks": str(r.get("Remarks") or "").strip(),
                })
                saved_count += 1

            save_logs(updated_logs)
            logs = updated_logs
            st.success(f"Saved {saved_count} records for {format_dmy(iso_date_str)}.")

        if logs:
            day_df = pd.DataFrame([r for r in logs if r.get("date") == iso_date_str])
            if not day_df.empty:
                b2.download_button(
                    "📥 Export Day CSV",
                    data=day_df.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"Water_System_Report_{iso_date_str}.csv",
                    mime="text/csv",
                )

# ---------------------------------------------------------------------------
# TAB 2: POINT INTEGRITY & TRENDS
# ---------------------------------------------------------------------------
with tab_history:
    st.subheader("Single Point Historical Integrity & Microbial Trend Analysis")

    if not master_points:
        st.error("master_points.json not found.")
    else:
        labels = [f"{p['id']} — {p['location']} ({p['classification']})" for p in master_points]
        selected_label = st.selectbox("Select Sampling Point", labels)
        selected_pt = master_points[labels.index(selected_label)]

        st.markdown(
            f"**Location:** {selected_pt['location']} | **Loop:** {selected_pt['loop']} | "
            f"**Alert:** {selected_pt['alert']} {selected_pt['unit']} | **Action:** {selected_pt['action']} {selected_pt['unit']}"
        )

        pt_records = sorted(
            [r for r in logs if r.get("pointId") == selected_pt["id"]],
            key=lambda x: x.get("date", ""),
        )

        today_dt = date.today()
        def calc_stats(days_window: int | None) -> tuple[int, float, str]:
            if days_window is None:
                sub = pt_records
            else:
                cutoff = (today_dt - timedelta(days=days_window)).isoformat()
                sub = [r for r in pt_records if r.get("date", "") >= cutoff]
            if not sub:
                return 0, 0.0, "N/A"
            passed = sum(1 for r in sub if "PASSED" in r.get("status", "") or "NEAR" in r.get("status", ""))
            max_val = max(float(r.get("count", 0)) for r in sub)
            return len(sub), max_val, f"{(passed / len(sub)) * 100:.1f}%"

        m1, m2, m3, m4 = st.columns(4)
        for col, title, days in [
            (m1, "Last 30 Days", 30),
            (m2, "Last 90 Days", 90),
            (m3, "Last 365 Days", 365),
            (m4, "All Time", None),
        ]:
            cnt, mx, comp = calc_stats(days)
            col.metric(title, f"{cnt} tests", f"Max: {mx} | Comp: {comp}")

        fig = go.Figure()
        if pt_records:
            dates_fmt = [format_dmy(r["date"]) for r in pt_records]
            counts = [float(r["count"]) for r in pt_records]
            fig.add_trace(go.Scatter(x=dates_fmt, y=counts, mode="lines+markers", name=f"Count ({selected_pt['unit']})"))
            fig.add_hline(y=selected_pt["alert"], line_dash="dash", line_color="orange", annotation_text="Alert")
            fig.add_hline(y=selected_pt["action"], line_dash="dot", line_color="red", annotation_text="Action")
        fig.update_layout(height=360, xaxis_title="Date", yaxis_title=selected_pt["unit"])
        st.plotly_chart(fig, use_container_width=True)

        if pt_records:
            hist_df = pd.DataFrame([
                {
                    "Test #": i + 1,
                    "Date": format_dmy(r["date"]),
                    "Day": r["day"],
                    "Count": r["count"],
                    "Alert": r["alert"],
                    "Action": r["action"],
                    "Status": r["status"],
                    "Drift": r.get("behavior", "--"),
                    "Organism": r.get("organism") or "--",
                    "Remarks": r.get("remarks") or "--",
                }
                for i, r in enumerate(pt_records)
            ])
            st.dataframe(hist_df, use_container_width=True, hide_index=True)
        else:
            st.info("No historical records for this point yet.")

# ---------------------------------------------------------------------------
# TAB 3: MASTER HISTORICAL LOG & BACKUP
# ---------------------------------------------------------------------------
with tab_master_log:
    st.subheader("Cumulative Master Historical Log & Backup")

    f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.4, 1.2])
    with f1:
        from_date = st.date_input("From Date", value=None, key="log_from_date")
    with f2:
        to_date = st.date_input("To Date", value=None, key="log_to_date")
    with f3:
        log_class = st.selectbox("Water Class", CLASSES, key="log_class_filter")
    with f4:
        if st.button("🗑️ Clear Master Log"):
            save_logs([])
            logs = []
            st.rerun()

    filtered_logs = logs
    if from_date:
        filtered_logs = [r for r in filtered_logs if r.get("date", "") >= from_date.isoformat()]
    if to_date:
        filtered_logs = [r for r in filtered_logs if r.get("date", "") <= to_date.isoformat()]
    if log_class != "All":
        filtered_logs = [r for r in filtered_logs if r.get("classification") == log_class]

    # Backup / Restore JSON (essential for Streamlit Cloud persistence)
    b_col1, b_col2, b_col3 = st.columns([1.3, 1.3, 2.4])
    backup_payload = json.dumps(
        {
            "version": "1.0",
            "developer": "Gerges Fouad",
            "exportDate": datetime.utcnow().isoformat(),
            "records": logs,
        },
        indent=2,
        ensure_ascii=False,
    )
    b_col1.download_button(
        "💾 Export JSON Backup",
        data=backup_payload.encode("utf-8"),
        file_name=f"WaterSystem_Backup_{date.today().isoformat()}.json",
        mime="application/json",
    )
    uploaded_backup = b_col2.file_uploader("📂 Restore JSON Backup", type=["json"], label_visibility="collapsed")
    if uploaded_backup is not None:
        try:
            parsed = json.loads(uploaded_backup.read().decode("utf-8"))
            if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
                save_logs(parsed["records"])
                st.success(f"Restored {len(parsed['records'])} records.")
                st.rerun()
            else:
                st.error("Invalid backup JSON structure.")
        except Exception as exc:
            st.error(f"Failed to restore backup: {exc}")

    if filtered_logs:
        log_df = pd.DataFrame(filtered_logs)
        st.download_button(
            "📥 Export Filtered CSV",
            data=log_df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"Water_System_Log_{date.today().isoformat()}.csv",
            mime="text/csv",
        )

        # Charts
        c_left, c_right = st.columns(2)
        daily_avg = (
            log_df.groupby("date", as_index=False)["count"]
            .mean()
            .sort_values("date")
        )
        fig_trend = go.Figure(go.Scatter(
            x=[format_dmy(d) for d in daily_avg["date"]],
            y=daily_avg["count"],
            mode="lines+markers",
            name="Avg CFU",
        ))
        fig_trend.update_layout(title="Average CFU Trend", height=300)
        c_left.plotly_chart(fig_trend, use_container_width=True)

        loop_avg = log_df.groupby("loop", as_index=False)["count"].mean()
        fig_loop = go.Figure(go.Bar(x=loop_avg["loop"], y=loop_avg["count"], name="Avg CFU"))
        fig_loop.update_layout(title="Average CFU by Loop", height=300)
        c_right.plotly_chart(fig_loop, use_container_width=True)

        display_df = log_df.iloc[::-1].copy()
        display_df["date"] = display_df["date"].apply(format_dmy)
        st.dataframe(display_df, use_container_width=True, hide_index=True)
    else:
        st.info("No records match the current filters.")

# ---------------------------------------------------------------------------
# TAB 4: MASTER POINTS SPECIFICATIONS
# ---------------------------------------------------------------------------
with tab_master_points:
    st.subheader(f"Master Sampling Points Specifications ({len(master_points)} Points)")
    if master_points:
        pts_df = pd.DataFrame(master_points)
        st.dataframe(pts_df, use_container_width=True, hide_index=True)
