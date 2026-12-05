"""Application constants, time-window thresholds, and Gemini model presets."""

from dataclasses import dataclass
from typing import List

APP_TITLE = "Shorts Event Scout"
APP_SUBTITLE = "YouTube Shorts Top Views Radar & Gaming Event Extractor"
DB_PATH = "scout_store.db"

# Default channels for quick onboarding
DEFAULT_CHANNELS = (
    "https://www.youtube.com/@PatchedOut\n"
    "https://www.youtube.com/@60SecondQuest"
)

# Gemini API Free Tier models
GEMINI_FREE_MODELS: List[str] = [
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
]

# Time Window (1.5 years = 540 days)
PRIORITY_1_MIN_DAYS = 60
PRIORITY_1_MAX_DAYS = 180
PRIORITY_2_MAX_DAYS = 540

# Transcript, Description, Batching & Concurrency limits
TRANSCRIPT_MAX_CHARS = 250
DESCRIPTION_MAX_CHARS = 220
AI_BATCH_CHUNK_SIZE = 25
DEFAULT_LANGUAGES = ["en", "en-US", "en-GB"]
MAX_ENRICH_WORKERS = 4
IP_BLOCK_THRESHOLD = 3


@dataclass(frozen=True)
class TimeZoneSpec:
    code: str
    label: str
    in_target_window: bool


ZONES = {
    "P1": TimeZoneSpec("P1", "P1 • 60–180d", True),
    "P2": TimeZoneSpec("P2", "P2 • 180–540d", True),
    "RECENT": TimeZoneSpec("RECENT", "Mới (<60d)", False),
    "OLD": TimeZoneSpec("OLD", "Cũ (>540d)", False),
    "UNKNOWN": TimeZoneSpec("UNKNOWN", "Không rõ ngày", False),
}


def classify_age_days(age_days: int) -> TimeZoneSpec:
    """Classify a Short's age (in days) into its time window."""
    if age_days < 0:
        return ZONES["UNKNOWN"]
    if PRIORITY_1_MIN_DAYS <= age_days <= PRIORITY_1_MAX_DAYS:
        return ZONES["P1"]
    if PRIORITY_1_MAX_DAYS < age_days <= PRIORITY_2_MAX_DAYS:
        return ZONES["P2"]
    if age_days < PRIORITY_1_MIN_DAYS:
        return ZONES["RECENT"]
    return ZONES["OLD"]


def format_compact_views(num: float) -> str:
    """Format view counts cleanly for KPI tiles (e.g., 18M, 9.9M, 768K)."""
    try:
        val = float(num or 0)
    except (TypeError, ValueError):
        return "0"

    if val >= 1_000_000_000:
        text = f"{val / 1_000_000_000:.2f}".rstrip("0").rstrip(".")
        return f"{text}B"
    if val >= 1_000_000:
        text = f"{val / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{text}M"
    if val >= 100_000:
        return f"{int(round(val / 1_000))}K"
    if val >= 1_000:
        text = f"{val / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{text}K"
    return f"{int(val):,}"
