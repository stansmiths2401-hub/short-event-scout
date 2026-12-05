"""SaaS Dark Mode Design System (Linear / Nexlev inspired tokens)."""

import streamlit as st

DESIGN_SYSTEM_CSS = """
<style>
    :root {
        --bg-canvas: #0B0F17;
        --bg-surface: #111827;
        --bg-surface-hover: #161F30;
        --border-subtle: #1F2937;
        --border-strong: #374151;
        --text-primary: #F3F4F6;
        --text-secondary: #9CA3AF;
        --text-muted: #6B7280;
        --accent-p1: #10B981;
        --accent-p1-bg: rgba(16, 185, 129, 0.12);
        --accent-p2: #F59E0B;
        --accent-p2-bg: rgba(245, 158, 11, 0.12);
        --accent-info: #38BDF8;
        --radius-sm: 6px;
        --radius-md: 10px;
    }

    /* Layout spacing */
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1380px;
    }

    /* Sidebar polish */
    section[data-testid="stSidebar"] {
        background-color: #0E131D;
        border-right: 1px solid var(--border-subtle);
    }
    section[data-testid="stSidebar"] .stMarkdown h3 {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--text-muted);
        margin-top: 0.8rem;
        margin-bottom: 0.4rem;
    }

    /* Compact SaaS Header */
    .app-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 14px 18px;
        background: var(--bg-surface);
        border: 1px solid var(--border-subtle);
        border-radius: var(--radius-md);
        margin-bottom: 1rem;
    }
    .app-header-title {
        font-size: 1.25rem;
        font-weight: 700;
        color: var(--text-primary);
        letter-spacing: -0.02em;
        margin: 0;
    }
    .app-header-sub {
        font-size: 0.82rem;
        color: var(--text-secondary);
        margin: 2px 0 0 0;
    }
    .status-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        border: 1px solid var(--border-subtle);
        background: rgba(16, 185, 129, 0.08);
        color: var(--accent-p1);
        white-space: nowrap;
    }
    .status-pill-muted {
        background: rgba(107, 114, 128, 0.12);
        color: var(--text-secondary);
    }

    /* Compact KPI Strip with tabular-nums */
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin-bottom: 1.1rem;
    }
    .kpi-tile {
        background: var(--bg-surface);
        border: 1px solid var(--border-subtle);
        border-radius: var(--radius-md);
        padding: 12px 16px;
        transition: border-color 0.15s ease;
    }
    .kpi-tile:hover {
        border-color: var(--border-strong);
    }
    .kpi-label {
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--text-muted);
        margin-bottom: 4px;
    }
    .kpi-val {
        font-size: 1.45rem;
        font-weight: 700;
        color: var(--text-primary);
        font-variant-numeric: tabular-nums;
        line-height: 1.2;
    }
    .kpi-val-p1 { color: var(--accent-p1); }
    .kpi-val-p2 { color: var(--accent-p2); }
    .kpi-val-info { color: var(--accent-info); }
    .kpi-meta {
        font-size: 0.75rem;
        color: var(--text-secondary);
        margin-top: 3px;
        font-variant-numeric: tabular-nums;
    }

    /* Tabular numbers inside dataframes */
    [data-testid="stDataFrame"] {
        font-variant-numeric: tabular-nums;
    }

    /* Section divider label */
    .panel-note {
        font-size: 0.8rem;
        color: var(--text-secondary);
        background: var(--bg-surface);
        border: 1px solid var(--border-subtle);
        border-left: 3px solid var(--accent-p1);
        border-radius: var(--radius-sm);
        padding: 8px 12px;
        margin-bottom: 0.8rem;
    }

    /* Empty onboarding card */
    .empty-state {
        background: var(--bg-surface);
        border: 1px dashed var(--border-strong);
        border-radius: var(--radius-md);
        padding: 32px 24px;
        text-align: center;
        margin-top: 1rem;
    }
    .empty-state h4 {
        color: var(--text-primary);
        margin: 0 0 8px 0;
        font-size: 1.05rem;
    }
    .empty-state p {
        color: var(--text-secondary);
        font-size: 0.86rem;
        margin: 0 auto;
        max-width: 560px;
        line-height: 1.55;
    }

    /* Responsive fallback */
    @media (max-width: 900px) {
        .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
</style>
"""


def inject_design_system() -> None:
    """Inject the unified SaaS design tokens into the Streamlit page."""
    st.markdown(DESIGN_SYSTEM_CSS, unsafe_allow_html=True)
