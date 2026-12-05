"""Application constants, time-priority thresholds, and Gemini model presets."""

from dataclasses import dataclass
from typing import List

APP_TITLE = "Shorts Event Scout"
APP_SUBTITLE = "YouTube Shorts Outlier Radar & Gaming Event Extractor"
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

# Rolling Median window for fair historical outlier scoring
ROLLING_MEDIAN_WINDOW = 41
ROLLING_MEDIAN_MIN_PERIODS = 5

# Time Priority Window (1.5 years = 540 days)
PRIORITY_1_MIN_DAYS = 60
PRIORITY_1_MAX_DAYS = 180
PRIORITY_2_MAX_DAYS = 540

# Transcript, Description & Concurrency limits
TRANSCRIPT_MAX_CHARS = 250
DESCRIPTION_MAX_CHARS = 220
DEFAULT_LANGUAGES = ["en", "en-US", "en-GB"]
MAX_ENRICH_WORKERS = 4
IP_BLOCK_THRESHOLD = 3


@dataclass(frozen=True)
class TimeZoneSpec:
    code: str
    label: str
    weight: float
    in_target_window: bool


ZONES = {
    "P1": TimeZoneSpec("P1", "P1 • 60–180d", 1.5, True),
    "P2": TimeZoneSpec("P2", "P2 • 180–540d", 1.0, True),
    "RECENT": TimeZoneSpec("RECENT", "Mới (<60d)", 0.3, False),
    "OLD": TimeZoneSpec("OLD", "Cũ (>540d)", 0.2, False),
    "UNKNOWN": TimeZoneSpec("UNKNOWN", "Không rõ ngày", 0.5, False),
}


def classify_age_days(age_days: int) -> TimeZoneSpec:
    """Classify a Short's age (in days) into its priority tier."""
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
    """Format view counts cleanly for fast scanning (e.g., 18M, 9.9M, 768K, 12.5K)."""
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
