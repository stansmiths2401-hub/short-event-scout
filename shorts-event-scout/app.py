"""Shorts Event Scout — Main Application Entrypoint (v3.1: All Times Filter + 1-Based Index)."""

from datetime import datetime
from typing import List
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st

from src.ai_extractor import build_manual_copy_prompt, extract_events_with_cache
from src.config import APP_TITLE, DEFAULT_LANGUAGES
from src.ranking import filter_shorts_by_views, tag_zones_and_sort_by_views
from src.scraper import (
    enrich_shorts_concurrently,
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
# 1. HANDLE SCAN PIPELINE (0 API TOKENS — PURE VIEWS RANKING)
# ------------------------------------------------------------------------------
if controls["run_scan"]:
    channels = parse_channel_list(controls["raw_channels"])
    if not channels:
        st.error("Vui lòng nhập ít nhất 1 kênh YouTube hợp lệ ở thanh bên trái.")
        st.stop()

    progress = st.progress(0, text="Đang quét danh sách Views từ /shorts...")
    view_frames: List[pd.DataFrame] = []
    scan_logs: List[str] = []
    total_scanned = 0

    for idx, ch_url in enumerate(channels, start=1):
        pct = int((idx / (len(channels) + 1)) * 45)
        progress.progress(pct, text=f"Quét phẳng Shorts ({idx}/{len(channels)}): {ch_url}")
        ch_name, records, err = fetch_channel_shorts_flat(ch_url, controls["max_videos"])
        if err or not records:
            scan_logs.append(f"{ch_url}: {err or 'Không có Shorts'}")
            continue

        total_scanned += len(records)
        df_hit = filter_shorts_by_views(records, min_views=controls["min_views"])
        if not df_hit.empty:
            view_frames.append(df_hit)
        scan_logs.append(f"{ch_name}: {len(records)} Shorts -> {len(df_hit)} video đạt ngưỡng Views")

    if not view_frames:
        progress.empty()
        st.warning("Không tìm thấy Short nào đạt ngưỡng Views tối thiểu hiện tại.")
        with st.expander("Nhật ký quét"):
            for line in scan_logs:
                st.write(f"- {line}")
        st.stop()

    df_candidates = (
        pd.concat(view_frames, ignore_index=True)
        .drop_duplicates(subset=["video_id"])
        .sort_values(by="views", ascending=False)
        .head(int(controls["max_enrich"]))
        .reset_index(drop=True)
    )

    cached_ids = storage.get_cached_video_ids()

    def _on_enrich_progress(done: int, total: int) -> None:
        pct = 45 + int((done / max(total, 1)) * 52)
        progress.progress(pct, text=f"Đa luồng kiểm tra ngày đăng, mô tả & thoại ({done}/{total})...")

    df_enriched, ip_blocked = enrich_shorts_concurrently(
        df_candidates=df_candidates,
        cached_video_ids=cached_ids,
        languages=DEFAULT_LANGUAGES,
        progress_cb=_on_enrich_progress,
    )
    df_final = tag_zones_and_sort_by_views(df_enriched)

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

# Ensure clean native data types so every column sorts accurately in st.dataframe
df_scan["views"] = pd.to_numeric(df_scan["views"], errors="coerce").fillna(0).astype("int64")
df_scan["age_days_clean"] = df_scan["age_days"].apply(
    lambda x: int(x) if pd.notna(x) and int(x) >= 0 else pd.NA
).astype("Int64")
df_scan["upload_date_dt"] = pd.to_datetime(df_scan["upload_date"], format="%Y-%m-%d", errors="coerce")

cached_map = storage.get_cached_events(df_scan["video_id"].tolist())
df_scan["is_cached"] = df_scan["video_id"].isin(cached_map.keys())
df_scan["game_name"] = df_scan["video_id"].map(lambda x: cached_map.get(x, {}).get("game_name", ""))
df_scan["event_summary"] = df_scan["video_id"].map(lambda x: cached_map.get(x, {}).get("event_summary", ""))
df_scan["research_query"] = df_scan["video_id"].map(lambda x: cached_map.get(x, {}).get("research_query", ""))
df_scan["status_display"] = [
    format_status_label(st_code, is_c)
    for st_code, is_c in zip(df_scan["transcript_status"], df_scan["is_cached"])
]

render_kpi_strip(
    total_scanned=int(meta.get("total_scanned", len(df_scan))),
    df_shorts=df_scan,
    cached_in_scan=int(df_scan["is_cached"].sum()),
    channels_count=int(meta.get("channels_count", df_scan["channel"].nunique())),
)

if meta.get("ip_blocked"):
    st.info("IP máy chủ tạm bị giới hạn phụ đề — hệ thống tự dùng Tiêu đề + Mô tả video để Gemini vẫn nhận diện sự kiện chính xác.")

# ------------------------------------------------------------------------------
# 3. DUAL-VIEW WORKSPACE: TOP VIEWS RADAR & AI EVENT EXTRACTOR
# ------------------------------------------------------------------------------
tab_radar, tab_events = st.tabs(["1. Radar Top Views Shorts", "2. Kho Chủ Đề & Sự Kiện Gaming"])

with tab_radar:
    available_zones = df_scan["zone_label"].unique().tolist()
    zone_options = ["All times"] + available_zones

    selected_zones = st.multiselect(
        "Lọc theo khung thời gian (bấm vào tiêu đề bất kỳ cột nào trong bảng để sắp xếp):",
        options=zone_options,
        default=["All times"],
        key="radar_selected_zones",
    )
    if "All times" in selected_zones:
        df_radar = df_scan.sort_values(by="views", ascending=False).reset_index(drop=True)
    else:
        df_radar = (
            df_scan[df_scan["zone_label"].isin(selected_zones)]
            .sort_values(by="views", ascending=False)
            .reset_index(drop=True)
        )

    radar_view = df_radar[
        [
            "fallback_title",
            "views",
            "upload_date_dt",
            "age_days_clean",
            "channel",
            "status_display",
            "link",
        ]
    ].rename(
        columns={
            "fallback_title": "Tiêu đề video",
            "views": "Views",
            "upload_date_dt": "Ngày đăng",
            "age_days_clean": "Tuổi (ngày)",
            "channel": "Kênh",
            "status_display": "Trạng thái",
            "link": "Shorts",
        }
    )
    radar_view.index = range(1, len(radar_view) + 1)

    st.dataframe(
        radar_view,
        use_container_width=True,
        hide_index=False,
        height=480,
        column_config={
            "Tiêu đề video": st.column_config.TextColumn("Tiêu đề video", width="large"),
            "Views": st.column_config.NumberColumn("Views", format="compact"),
            "Ngày đăng": st.column_config.DateColumn("Ngày đăng", format="YYYY-MM-DD"),
            "Tuổi (ngày)": st.column_config.NumberColumn("Tuổi (ngày)", format="%d"),
            "Shorts": st.column_config.LinkColumn("Mở Shorts", display_text="Xem ↗"),
        },
    )

with tab_events:
    col_scope, col_limit = st.columns([2.4, 1.0])
    with col_scope:
        scope_choice = st.radio(
            "Phạm vi lọc video để trích xuất (xếp theo Views giảm dần):",
            options=[
                "All times",
                "Chỉ P1 (60–180d)",
                "Chỉ P2 (180–540d)",
                "Cả P1 + P2 (60–540d)",
                "Đồng bộ bộ lọc Tab 1",
            ],
            index=0,
            horizontal=True,
        )

    if scope_choice == "All times":
        df_pool = df_scan.sort_values(by="views", ascending=False).copy()
    elif scope_choice == "Chỉ P1 (60–180d)":
        df_pool = df_scan[df_scan["zone_code"] == "P1"].sort_values(by="views", ascending=False).copy()
    elif scope_choice == "Chỉ P2 (180–540d)":
        df_pool = df_scan[df_scan["zone_code"] == "P2"].sort_values(by="views", ascending=False).copy()
    elif scope_choice == "Cả P1 + P2 (60–540d)":
        df_pool = df_scan[df_scan["zone_code"].isin(["P1", "P2"])].sort_values(by="views", ascending=False).copy()
    else:
        synced_zones = st.session_state.get("radar_selected_zones", ["All times"])
        if "All times" in synced_zones:
            df_pool = df_scan.sort_values(by="views", ascending=False).copy()
        else:
            df_pool = df_scan[df_scan["zone_label"].isin(synced_zones)].sort_values(by="views", ascending=False).copy()

    with col_limit:
        max_pick = min(80, len(df_pool))
        if max_pick > 1:
            batch_limit = st.slider("Số Top video xử lý:", 1, max_pick, min(25, max_pick))
        else:
            batch_limit = max_pick

    if df_pool.empty:
        st.warning("Chưa có Short nào nằm trong phân vùng lọc này. Hãy đổi bộ lọc hoặc tăng số Shorts quét ở Sidebar.")
    else:
        df_batch = df_pool.head(batch_limit).reset_index(drop=True)
        uncached_df = df_batch[~df_batch["is_cached"]].reset_index(drop=True)
        already_cached = len(df_batch) - len(uncached_df)

        force_refresh = st.checkbox(
            f"Trích xuất lại toàn bộ {len(df_batch)} video đang lọc (ghi đè Cache cũ để lấy chi tiết sự kiện & từ khóa Google mới)",
            value=False,
        )
        send_df = df_batch if force_refresh else uncached_df
        send_count = len(send_df)

        if force_refresh:
            note_html = (
                f'Chế độ <b>Trích xuất lại (Ghi đè Cache)</b>: sẽ tự động chia batch 25 video/lượt để gửi <b>{send_count}</b> video '
                f'lên <code>{controls["model_name"]}</code>.'
            )
        else:
            note_html = (
                f'Đang lọc Top <b>{len(df_batch)}</b> Shorts nhiều Views nhất (<i>{scope_choice}</i>): '
                f'<b>{already_cached}</b> đã có trong Cache (0 token) • '
                f'<b>{send_count}</b> video mới sẽ gửi lên <code>{controls["model_name"]}</code>.'
            )
        st.markdown(f'<div class="panel-note">{note_html}</div>', unsafe_allow_html=True)

        act1, act2 = st.columns(2)
        with act1:
            if force_refresh:
                btn_label = f"Trích xuất lại {send_count} video (Ghi đè Cache)"
            elif send_count > 0:
                btn_label = f"Trích xuất {send_count} video mới bằng Gemini"
            else:
                btn_label = "Tất cả đã có trong Cache (Tick ô trên để trích xuất lại)"

            run_ai = st.button(
                btn_label,
                type="primary",
                use_container_width=True,
                disabled=(send_count == 0),
            )
        with act2:
            show_prompt = st.button(
                "Xem Prompt siêu nén (Copy dùng ngoài)",
                use_container_width=True,
                disabled=(send_count == 0),
            )

        if run_ai:
            ai_progress = st.progress(0, text=f"Đang gửi {send_count} video sang {controls['model_name']}...")

            def _on_ai_chunk(done_c: int, total_c: int) -> None:
                ai_progress.progress(
                    int((done_c / max(total_c, 1)) * 100),
                    text=f"Đang trích xuất cụm {done_c}/{total_c} với {controls['model_name']}...",
                )

            res = extract_events_with_cache(
                df_target=df_batch,
                storage=storage,
                api_key=controls["api_key"],
                model_name=controls["model_name"],
                force_refresh=force_refresh,
                progress_cb=_on_ai_chunk,
            )
            ai_progress.empty()
            if res["ok"]:
                st.success(f"Đã trích xuất & lưu {res.get('saved_new', 0)} sự kiện vào SQLite.")
                st.rerun()
            else:
                st.error(res["error"])

        if show_prompt and not send_df.empty:
            with st.expander("Prompt đã nén tối đa (Copy dán sang Gemini/ChatGPT)", expanded=True):
                st.code(build_manual_copy_prompt(send_df), language="text")

        # Render extracted events table (all columns natively sortable)
        df_extracted = df_batch[df_batch["event_summary"].str.len() > 0].copy()
        if not df_extracted.empty:
            df_extracted["google_link"] = df_extracted.apply(
                lambda r: (
                    f"https://www.google.com/search?q={quote_plus(r['research_query'])}"
                    if str(r.get("research_query", "")).strip()
                    else f"https://www.google.com/search?q={quote_plus(str(r.get('game_name', '')) + ' ' + str(r.get('fallback_title', '')))}"
                ),
                axis=1,
            )

            events_view = df_extracted[
                [
                    "fallback_title",
                    "game_name",
                    "event_summary",
                    "research_query",
                    "google_link",
                    "views",
                    "upload_date_dt",
                    "channel",
                    "link",
                ]
            ].rename(
                columns={
                    "fallback_title": "Tiêu đề video",
                    "game_name": "Tên Game",
                    "event_summary": "Chi tiết sự kiện / News",
                    "research_query": "Từ khóa Google (EN)",
                    "google_link": "Tra Google",
                    "views": "Views",
                    "upload_date_dt": "Ngày đăng",
                    "channel": "Kênh",
                    "link": "Shorts",
                }
            )
            events_view.index = range(1, len(events_view) + 1)

            st.dataframe(
                events_view,
                use_container_width=True,
                hide_index=False,
                height=460,
                column_config={
                    "Tiêu đề video": st.column_config.TextColumn("Tiêu đề video", width="medium"),
                    "Chi tiết sự kiện / News": st.column_config.TextColumn("Chi tiết sự kiện / News", width="large"),
                    "Từ khóa Google (EN)": st.column_config.TextColumn("Từ khóa Google (EN)", width="medium"),
                    "Tra Google": st.column_config.LinkColumn("Tra Google", display_text="Search ↗"),
                    "Views": st.column_config.NumberColumn("Views", format="compact"),
                    "Ngày đăng": st.column_config.DateColumn("Ngày đăng", format="YYYY-MM-DD"),
                    "Shorts": st.column_config.LinkColumn("Mở Shorts", display_text="Xem ↗"),
                },
            )

            export_df = events_view.copy()
            export_df["Ngày đăng"] = df_extracted["upload_date"].values
            export_df["Khung thời gian"] = df_extracted["zone_label"].values
            csv_data = export_df.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                label="Xuất danh sách sự kiện (.csv)",
                data=csv_data,
                file_name=f"gaming_shorts_events_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
            )
        else:
            st.caption("Nhóm lọc này chưa có video nào được trích xuất. Bấm nút màu xanh phía trên để Gemini trích xuất.")
