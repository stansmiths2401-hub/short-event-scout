"""Shorts Event Scout — Main Application Entrypoint."""

from datetime import datetime
from typing import List

import pandas as pd
import streamlit as st

from src.ai_extractor import build_manual_copy_prompt, extract_events_with_cache
from src.config import APP_TITLE, DEFAULT_LANGUAGES
from src.outlier import apply_time_priority_ranking, compute_channel_outliers
from src.scraper import (
    enrich_outliers_concurrently,
    fetch_channel_shorts_flat,
    parse_channel_list,
)
from src.storage import ScoutStorage
from src.ui.components import (
    format_status_label,
    render_empty_state,
    render_header,
    render_kpi_strip,
    render_sidebar,
)
from src.ui.styles import inject_design_system

st.set_page_config(
    page_title=APP_TITLE,
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_design_system()
storage = ScoutStorage()
controls = render_sidebar(storage)

# ------------------------------------------------------------------------------
# 1. HANDLE SCAN PIPELINE (0 API TOKENS)
# ------------------------------------------------------------------------------
if controls["run_scan"]:
    channels = parse_channel_list(controls["raw_channels"])
    if not channels:
        st.error("Vui lòng nhập ít nhất 1 kênh YouTube hợp lệ ở thanh bên trái.")
        st.stop()

    progress = st.progress(0, text="Đang quét danh sách Views từ /shorts...")
    outlier_frames: List[pd.DataFrame] = []
    scan_logs: List[str] = []
    total_scanned = 0

    for idx, ch_url in enumerate(channels, start=1):
        pct = int((idx / (len(channels) + 1)) * 45)
        progress.progress(pct, text=f"Quét phẳng Shorts ({idx}/{len(channels)}): {ch_url}")
        ch_name, records, err = fetch_channel_shorts_flat(ch_url, controls["max_videos"])
        if err or len(records) < 5:
            scan_logs.append(f"{ch_url}: {err or 'Quá ít Shorts (<5)'}")
            continue

        total_scanned += len(records)
        df_hit = compute_channel_outliers(
            records,
            min_outlier=controls["min_outlier"],
            min_views=controls["min_views"],
        )
        if not df_hit.empty:
            outlier_frames.append(df_hit)
        scan_logs.append(f"{ch_name}: {len(records)} Shorts -> {len(df_hit)} Outlier")

    if not outlier_frames:
        progress.empty()
        st.warning("Không tìm thấy Short nào đạt ngưỡng Outlier & Views hiện tại.")
        with st.expander("Nhật ký quét"):
            for line in scan_logs:
                st.write(f"- {line}")
        st.stop()

    df_candidates = (
        pd.concat(outlier_frames, ignore_index=True)
        .drop_duplicates(subset=["video_id"])
        .sort_values(by=["outlier_score", "views"], ascending=[False, False])
        .head(int(controls["max_enrich"]))
        .reset_index(drop=True)
    )

    cached_ids = storage.get_cached_video_ids()

    def _on_enrich_progress(done: int, total: int) -> None:
        pct = 45 + int((done / max(total, 1)) * 52)
        progress.progress(pct, text=f"Đa luồng kiểm tra ngày đăng & 250 ký tự thoại ({done}/{total})...")

    df_enriched, ip_blocked = enrich_outliers_concurrently(
        df_candidates=df_candidates,
        cached_video_ids=cached_ids,
        languages=DEFAULT_LANGUAGES,
        progress_cb=_on_enrich_progress,
    )
    df_final = apply_time_priority_ranking(df_enriched)

    storage.save_last_scan(
        df_final,
        meta={
            "last_scan_time": datetime.now().strftime("%H:%M • %d/%m"),
            "total_scanned": total_scanned,
            "channels_count": len(channels),
            "ip_blocked": ip_blocked,
            "scan_logs": scan_logs,
        },
    )
    progress.progress(100, text="Hoàn tất & đã lưu phiên vào SQLite.")
    progress.empty()
    st.rerun()

# ------------------------------------------------------------------------------
# 2. AUTO-RESTORE WORKSPACE FROM SQLITE (SURVIVES F5 / TAB SWITCH)
# ------------------------------------------------------------------------------
df_scan, meta = storage.load_last_scan()
cached_total = storage.count_cached_events()
render_header(last_scan_time=meta.get("last_scan_time", ""), cached_total=cached_total)

if df_scan.empty:
    render_empty_state()
    st.stop()

cached_map = storage.get_cached_events(df_scan["video_id"].tolist())
df_scan["is_cached"] = df_scan["video_id"].isin(cached_map.keys())
df_scan["game_name"] = df_scan["video_id"].map(lambda x: cached_map.get(x, {}).get("game_name", ""))
df_scan["event_summary"] = df_scan["video_id"].map(lambda x: cached_map.get(x, {}).get("event_summary", ""))
df_scan["status_display"] = [
    format_status_label(st_code, is_c)
    for st_code, is_c in zip(df_scan["transcript_status"], df_scan["is_cached"])
]

render_kpi_strip(
    total_scanned=int(meta.get("total_scanned", len(df_scan))),
    df_outliers=df_scan,
    cached_in_scan=int(df_scan["is_cached"].sum()),
    channels_count=int(meta.get("channels_count", df_scan["channel"].nunique())),
)

if meta.get("ip_blocked"):
    st.info("IP máy chủ tạm bị giới hạn phụ đề ở một số video — hệ thống tự chuyển sang chế độ dự phòng không gián đoạn.")

# ------------------------------------------------------------------------------
# 3. DUAL-VIEW WORKSPACE: OUTLIER RADAR & AI EVENT EXTRACTOR
# ------------------------------------------------------------------------------
tab_radar, tab_events = st.tabs(["1. Radar Outlier Shorts", "2. Kho Chủ Đề & Sự Kiện Gaming"])

with tab_radar:
    available_zones = df_scan["zone_label"].unique().tolist()
    default_zones = [z for z in available_zones if z.startswith(("P1", "P2"))] or available_zones

    selected_zones = st.multiselect(
        "Lọc theo phân vùng thời gian:",
        options=available_zones,
        default=default_zones,
    )
    df_radar = df_scan[df_scan["zone_label"].isin(selected_zones)].reset_index(drop=True)

    radar_view = df_radar[
        [
            "zone_label",
            "priority_score",
            "outlier_score",
            "views",
            "upload_date",
            "age_days",
            "channel",
            "status_display",
            "link",
        ]
    ].rename(
        columns={
            "zone_label": "Vùng ưu tiên",
            "priority_score": "Điểm ưu tiên",
            "outlier_score": "Outlier (x)",
            "views": "Views",
            "upload_date": "Ngày đăng",
            "age_days": "Tuổi (ngày)",
            "channel": "Kênh",
            "status_display": "Trạng thái",
            "link": "Shorts",
        }
    )

    st.dataframe(
        radar_view,
        use_container_width=True,
        height=470,
        column_config={
            "Views": st.column_config.NumberColumn(format="%d"),
            "Outlier (x)": st.column_config.NumberColumn(format="%.2fx"),
            "Điểm ưu tiên": st.column_config.NumberColumn(format="%.2f"),
            "Shorts": st.column_config.LinkColumn("Mở Shorts", display_text="Xem ↗"),
        },
    )

with tab_events:
    col_scope, col_limit = st.columns([1.8, 1.2])
    with col_scope:
        scope_choice = st.radio(
            "Phạm vi trích xuất sự kiện:",
            options=[
                "Chỉ P1 (60–180 ngày) — Ưu tiên nhất",
                "Cả P1 + P2 (60–540 ngày)",
            ],
            index=0,
            horizontal=True,
        )

    if scope_choice.startswith("Chỉ P1"):
        df_pool = df_scan[df_scan["zone_code"] == "P1"].copy()
    else:
        df_pool = df_scan[df_scan["zone_code"].isin(["P1", "P2"])].copy()

    with col_limit:
        max_pick = min(30, len(df_pool))
        if max_pick > 1:
            batch_limit = st.slider("Số Top video xử lý:", 1, max_pick, min(20, max_pick))
        else:
            batch_limit = max_pick

    if df_pool.empty:
        st.warning("Chưa có Short nào nằm trong phân vùng thời gian đã chọn. Thử mở rộng sang P1 + P2 hoặc tăng số video quét.")
    else:
        df_batch = df_pool.head(batch_limit).reset_index(drop=True)
        uncached_df = df_batch[~df_batch["is_cached"]].reset_index(drop=True)
        already_cached = len(df_batch) - len(uncached_df)

        st.markdown(
            f'<div class="panel-note">'
            f'Đang chọn <b>{len(df_batch)}</b> Shorts: <b>{already_cached}</b> đã có sẵn trong SQLite (0 token) • '
            f'Chỉ cần gửi <b>{len(uncached_df)}</b> video mới lên <code>{controls["model_name"]}</code>.'
            f'</div>',
            unsafe_allow_html=True,
        )

        act1, act2 = st.columns(2)
        with act1:
            run_ai = st.button(
                f"Trích xuất {len(uncached_df)} video mới bằng Gemini" if len(uncached_df) > 0 else "Tất cả đã có trong Cache (0 token)",
                type="primary",
                use_container_width=True,
                disabled=(len(uncached_df) == 0),
            )
        with act2:
            show_prompt = st.button(
                "Xem Prompt siêu nén (Copy dùng ngoài)",
                use_container_width=True,
                disabled=(len(uncached_df) == 0),
            )

        if run_ai:
            with st.spinner(f"Đang gửi {len(uncached_df)} video mới sang {controls['model_name']}..."):
                res = extract_events_with_cache(
                    df_target=df_batch,
                    storage=storage,
                    api_key=controls["api_key"],
                    model_name=controls["model_name"],
                )
            if res["ok"]:
                st.success(f"Đã trích xuất & lưu {res.get('saved_new', 0)} sự kiện mới vào SQLite.")
                st.rerun()
            else:
                st.error(res["error"])

        if show_prompt and not uncached_df.empty:
            with st.expander("Prompt đã nén tối đa (chỉ gồm các video chưa có trong Cache)", expanded=True):
                st.code(build_manual_copy_prompt(uncached_df), language="text")

        # Render extracted events table (combines cached + newly extracted)
        df_extracted = df_batch[df_batch["event_summary"].str.len() > 0].copy()
        if not df_extracted.empty:
            events_view = df_extracted[
                [
                    "zone_label",
                    "game_name",
                    "event_summary",
                    "outlier_score",
                    "views",
                    "upload_date",
                    "channel",
                    "link",
                ]
            ].rename(
                columns={
                    "zone_label": "Vùng",
                    "game_name": "Tên Game",
                    "event_summary": "Chủ đề / Sự kiện gốc",
                    "outlier_score": "Outlier (x)",
                    "views": "Views",
                    "upload_date": "Ngày đăng",
                    "channel": "Kênh",
                    "link": "Shorts",
                }
            )
            st.dataframe(
                events_view,
                use_container_width=True,
                height=440,
                column_config={
                    "Views": st.column_config.NumberColumn(format="%d"),
                    "Outlier (x)": st.column_config.NumberColumn(format="%.2fx"),
                    "Shorts": st.column_config.LinkColumn("Mở Shorts", display_text="Xem ↗"),
                },
            )
            csv_data = events_view.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                label="Xuất danh sách sự kiện (.csv)",
                data=csv_data,
                file_name=f"gaming_shorts_events_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
            )
        else:
            st.caption("Bấm nút trích xuất phía trên để AI xuất bảng Tên Game & Chủ đề sự kiện.")
