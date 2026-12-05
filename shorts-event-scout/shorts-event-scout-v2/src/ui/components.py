"""Reusable UI components for the Shorts Event Scout workspace."""

from datetime import datetime
from typing import Dict

import pandas as pd
import streamlit as st

from src.config import (
    APP_SUBTITLE,
    APP_TITLE,
    DEFAULT_CHANNELS,
    GEMINI_FREE_MODELS,
    format_compact_views,
)
from src.storage import ScoutStorage


def render_header(last_scan_time: str = "", cached_total: int = 0) -> None:
    """Render compact SaaS top bar with session persistence status."""
    if last_scan_time:
        pill = f'<span class="status-pill">● Đã lưu phiên • {last_scan_time} • Cache: {cached_total} sự kiện</span>'
    else:
        pill = f'<span class="status-pill status-pill-muted">○ Sẵn sàng quét • Cache: {cached_total} sự kiện</span>'

    st.markdown(
        f"""
        <div class="app-header">
            <div>
                <h1 class="app-header-title">{APP_TITLE}</h1>
                <p class="app-header-sub">{APP_SUBTITLE}</p>
            </div>
            <div>{pill}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_strip(
    total_scanned: int,
    df_outliers: pd.DataFrame,
    cached_in_scan: int,
    channels_count: int,
) -> None:
    """Render 4-tile compact numeric strip with tabular-nums alignment."""
    p1_count = int((df_outliers["zone_code"] == "P1").sum()) if not df_outliers.empty else 0
    p2_count = int((df_outliers["zone_code"] == "P2").sum()) if not df_outliers.empty else 0
    in_window = p1_count + p2_count
    max_views = format_compact_views(df_outliers["views"].max()) if not df_outliers.empty else "0"

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-tile">
                <div class="kpi-label">Shorts Đã Quét</div>
                <div class="kpi-val">{total_scanned:,}</div>
                <div class="kpi-meta">{channels_count} kênh • Khung Rolling 41</div>
            </div>
            <div class="kpi-tile">
                <div class="kpi-label">Priority #1 (60–180d)</div>
                <div class="kpi-val kpi-val-p1">{p1_count:,}</div>
                <div class="kpi-meta">Trọng số x1.5 • Ưu tiên remake</div>
            </div>
            <div class="kpi-tile">
                <div class="kpi-label">Priority #2 (180–540d)</div>
                <div class="kpi-val kpi-val-p2">{p2_count:,}</div>
                <div class="kpi-meta">Tổng khung 1.5 năm: {in_window} video</div>
            </div>
            <div class="kpi-tile">
                <div class="kpi-label">Đã Cache Sự Kiện</div>
                <div class="kpi-val kpi-val-info">{cached_in_scan}/{len(df_outliers)}</div>
                <div class="kpi-meta">Đỉnh Views: {max_views} • 0 Token khi lặp</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _read_secret_api_key() -> str:
    """Safely read GEMINI_API_KEY from Streamlit Secrets without crashing locally."""
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def render_sidebar(storage: ScoutStorage) -> Dict:
    """Render structured sidebar controls & SQLite cache backup/restore."""
    with st.sidebar:
        st.markdown("### 1. Nguồn Kênh Shorts")
        raw_channels = st.text_area(
            "Danh sách kênh (mỗi dòng 1 link hoặc @handle):",
            value=DEFAULT_CHANNELS,
            height=108,
            label_visibility="collapsed",
            placeholder="https://www.youtube.com/@PatchedOut\n@60SecondQuest",
        )
        max_videos = st.slider(
            "Số Shorts quét mỗi kênh",
            min_value=100,
            max_value=600,
            value=350,
            step=50,
            help="300–400 Shorts thường phủ trọn 1.5 năm (540 ngày).",
        )

        st.markdown("### 2. Bộ Lọc Views & Outlier")
        c1, c2 = st.columns(2)
        with c1:
            min_outlier = st.number_input(
                "Outlier ≥ (x)",
                min_value=1.5,
                max_value=30.0,
                value=2.5,
                step=0.5,
            )
        with c2:
            min_views = st.number_input(
                "Views ≥",
                min_value=0,
                max_value=50_000_000,
                value=100_000,
                step=50_000,
            )

        max_enrich = st.slider(
            "Top Outlier kiểm tra ngày & thoại",
            min_value=10,
            max_value=120,
            value=50,
            step=5,
            help="Chạy 4 luồng song song. Tự động lấy thêm mô tả video nếu IP bị chặn phụ đề.",
        )

        st.markdown("### 3. Gemini API (Free Tier)")
        secret_key = _read_secret_api_key()
        if secret_key:
            api_key = secret_key
            st.caption("🔒 Đã kết nối `GEMINI_API_KEY` từ Secrets")
        else:
            api_key = st.text_input(
                "Gemini API Key:",
                type="password",
                placeholder="Dán key hoặc để trống dùng Copy Prompt",
                label_visibility="collapsed",
            )

        model_name = st.selectbox(
            "Model trích xuất:",
            options=GEMINI_FREE_MODELS,
            index=0,
            help="Khuyên dùng gemini-3.8-flash hoặc gemini-4-hydrogen để ra tên sự kiện/nhân vật chính xác nhất.",
        )

        st.markdown("")
        run_scan = st.button(
            "Bắt đầu quét Shorts",
            type="primary",
            use_container_width=True,
        )

        # Backup / Restore SQLite Cache
        st.markdown("### 4. Quản Lý Cache (Tiết Kiệm Token)")
        cached_cnt = storage.count_cached_events()
        st.download_button(
            label=f"Tải Backup Cache ({cached_cnt} video)",
            data=storage.export_cache_json(),
            file_name=f"shorts_event_cache_{datetime.now().strftime('%Y%m%d')}.json",
            mime="application/json",
            use_container_width=True,
            disabled=(cached_cnt == 0),
        )

        uploaded = st.file_uploader(
            "Nạp lại file Backup (.json)",
            type=["json"],
            label_visibility="collapsed",
        )
        if uploaded is not None:
            file_sig = f"{uploaded.name}_{uploaded.size}"
            if st.session_state.get("_last_imported_sig") != file_sig:
                count, err = storage.import_cache_json(uploaded.getvalue())
                st.session_state["_last_imported_sig"] = file_sig
                if err:
                    st.error(err)
                else:
                    st.success(f"Đã khôi phục {count} sự kiện vào Cache.")
                    st.rerun()

        if st.button("Xóa bảng quét hiện tại", use_container_width=True):
            storage.clear_last_scan()
            st.rerun()

    return {
        "raw_channels": raw_channels,
        "max_videos": max_videos,
        "min_outlier": min_outlier,
        "min_views": min_views,
        "max_enrich": max_enrich,
        "api_key": api_key,
        "model_name": model_name,
        "run_scan": run_scan,
    }


def render_empty_state() -> None:
    """Render minimal SaaS empty state before first scan."""
    st.markdown(
        """
        <div class="empty-state">
            <h4>Sẵn sàng săn Gaming Events trên YouTube Shorts</h4>
            <p>
                Nhập danh sách kênh đối thủ ở thanh bên trái rồi bấm <b>Bắt đầu quét Shorts</b>.
                Hệ thống lọc thuần theo <b>Views (Rolling Median)</b>, ưu tiên khung <b>60–180 ngày (P1)</b>,
                tự lấy mô tả + thoại rút gọn cho Gemini trích xuất đầy đủ <b>Tên sự kiện &amp; Từ khóa Google Research</b>.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def format_status_label(transcript_status: str, is_cached: bool) -> str:
    if is_cached:
        return "Đã có sự kiện (0 token)"
    mapping = {
        "ok": "Sẵn sàng (Có thoại)",
        "desc_only": "Sẵn sàng (Có mô tả)",
        "fallback": "Sẵn sàng (Tiêu đề)",
        "ip_blocked": "Sẵn sàng (Tiêu đề)",
        "skipped_window": "Ngoài khung 60–540d",
        "cached": "Đã có sự kiện (0 token)",
    }
    return mapping.get(transcript_status, "Chưa xử lý")
