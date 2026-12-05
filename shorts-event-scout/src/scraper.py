"""Fast YouTube Shorts flat scraper + conditional multi-threaded enrichment."""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set, Tuple

import pandas as pd
import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

from src.config import (
    IP_BLOCK_THRESHOLD,
    MAX_ENRICH_WORKERS,
    PRIORITY_1_MIN_DAYS,
    PRIORITY_2_MAX_DAYS,
    TRANSCRIPT_MAX_CHARS,
)


def normalize_shorts_channel_url(raw_url: str) -> str:
    """Normalize any channel URL or @handle into a clean base YouTube channel URL."""
    url = raw_url.strip()
    if not url:
        return ""
    if url.startswith("@"):
        url = f"https://www.youtube.com/{url}"
    elif not url.startswith(("http://", "https://")):
        if "youtube.com" in url or "youtu.be" in url:
            url = f"https://{url}"
        else:
            url = f"https://www.youtube.com/@{url.lstrip('/')}"

    url = url.split("?")[0].rstrip("/")
    for suffix in (
        "/shorts",
        "/videos",
        "/featured",
        "/streams",
        "/playlists",
        "/community",
        "/about",
    ):
        if url.lower().endswith(suffix):
            url = url[: -len(suffix)]
            break
    return url


def parse_channel_list(raw_text: str) -> List[str]:
    """Deduplicate and normalize user-entered channel lines."""
    channels: List[str] = []
    seen: Set[str] = set()
    for line in raw_text.splitlines():
        norm = normalize_shorts_channel_url(line)
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            channels.append(norm)
    return channels


def fetch_channel_shorts_flat(
    base_url: str,
    max_videos: int,
) -> Tuple[str, List[Dict], Optional[str]]:
    """Fast flat scrape of /shorts tab: extracts only video_id, views, and fallback_title."""
    target_url = f"{base_url}/shorts"
    ydl_opts = {
        "extract_flat": True,
        "quiet": True,
        "ignoreerrors": True,
        "no_warnings": True,
        "skip_download": True,
        "playlistend": int(max_videos),
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=False)
    except Exception as exc:
        return base_url.split("/")[-1], [], f"Lỗi yt-dlp: {exc}"

    if not info or not info.get("entries"):
        return base_url.split("/")[-1], [], "Không tìm thấy Shorts nào trên kênh này."

    channel_name = (
        info.get("channel")
        or info.get("uploader")
        or info.get("title", "").replace(" - Shorts", "")
        or base_url.split("/")[-1]
    )

    records: List[Dict] = []
    for idx, entry in enumerate(info["entries"], start=1):
        if not isinstance(entry, dict):
            continue
        vid_id = entry.get("id")
        raw_views = entry.get("view_count")
        if not vid_id or raw_views is None:
            continue
        try:
            views = int(float(raw_views))
        except (TypeError, ValueError):
            continue
        if views <= 0:
            continue

        records.append(
            {
                "video_id": vid_id,
                "channel": channel_name,
                "position": idx,
                "views": views,
                "fallback_title": (entry.get("title") or "").strip(),
                "link": f"https://www.youtube.com/shorts/{vid_id}",
            }
        )

    return channel_name, records, None


def _clean_transcript_text(raw_segments: List[Dict], max_chars: int) -> str:
    """Clean auto-captions ([Music], filler noise, duplicate consecutive words) and trim."""
    parts: List[str] = []
    total_len = 0
    prev_word = ""

    for seg in raw_segments:
        txt = re.sub(r"\[.*?\]", " ", str(seg.get("text", "")))
        txt = re.sub(r"\s+", " ", txt.replace("\n", " ")).strip()
        if not txt:
            continue
        # Remove immediate repeated stutter words from auto-ASR (e.g. "the the")
        cleaned_words = []
        for w in txt.split(" "):
            if w.lower() != prev_word:
                cleaned_words.append(w)
                prev_word = w.lower()
        chunk = " ".join(cleaned_words).strip()
        if not chunk:
            continue
        parts.append(chunk)
        total_len += len(chunk) + 1
        if total_len >= max_chars:
            break

    return " ".join(parts).strip()[:max_chars]


def _fetch_single_upload_date(video_id: str) -> Optional[datetime]:
    """Fetch exact upload date for a single Short."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(
                f"https://www.youtube.com/watch?v={video_id}",
                download=False,
            )
            raw_date = info.get("upload_date")
            if raw_date and len(str(raw_date)) == 8:
                return datetime.strptime(str(raw_date), "%Y%m%d")
    except Exception:
        pass
    return None


def _fetch_single_transcript(
    video_id: str,
    languages: List[str],
    max_chars: int = TRANSCRIPT_MAX_CHARS,
) -> Tuple[str, str]:
    """Fetch minimal transcript snippet (~250 chars) for AI event identification."""
    try:
        ytt = YouTubeTranscriptApi()
        if hasattr(ytt, "fetch"):
            raw_segments = ytt.fetch(video_id, languages=languages).to_raw_data()
        else:
            raw_segments = YouTubeTranscriptApi.get_transcript(
                video_id, languages=languages
            )
        if not raw_segments:
            return "", "fallback"
        snippet = _clean_transcript_text(raw_segments, max_chars=max_chars)
        return (snippet, "ok") if snippet else ("", "fallback")
    except Exception as exc:
        err = str(exc).lower()
        if any(
            k in err
            for k in (
                "ipblocked",
                "requestblocked",
                "429",
                "too many requests",
                "cloud provider",
            )
        ):
            return "", "ip_blocked"
        return "", "fallback"


def enrich_outliers_concurrently(
    df_candidates: pd.DataFrame,
    cached_video_ids: Set[str],
    languages: List[str],
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> Tuple[pd.DataFrame, bool]:
    """
    Conditional multi-threaded enrichment:
    1. Fetch upload_date across 4 workers.
    2. Short-circuit transcript fetch if:
       - Video is outside 60-540 days window, OR
       - Video is already cached in SQLite ai_events (saves time & IP quota), OR
       - IP block circuit breaker has tripped.
    """
    if df_candidates.empty:
        return df_candidates, False

    df = df_candidates.copy().reset_index(drop=True)
    now = datetime.now()
    lock = threading.Lock()
    state = {"consec_ip_blocks": 0, "ip_blocked": False}

    def process_row(idx: int, video_id: str) -> Tuple[int, str, int, str, str]:
        pub_dt = _fetch_single_upload_date(video_id)
        if pub_dt:
            upload_str = pub_dt.strftime("%Y-%m-%d")
            age_days = max(0, (now - pub_dt).days)
        else:
            upload_str = "N/A"
            age_days = -1

        in_window = PRIORITY_1_MIN_DAYS <= age_days <= PRIORITY_2_MAX_DAYS

        if video_id in cached_video_ids:
            return idx, upload_str, age_days, "", "cached"
        if not in_window:
            return idx, upload_str, age_days, "", "skipped_window"

        with lock:
            blocked_now = state["ip_blocked"]
        if blocked_now:
            return idx, upload_str, age_days, "", "ip_blocked"

        snippet, status = _fetch_single_transcript(
            video_id, languages=languages, max_chars=TRANSCRIPT_MAX_CHARS
        )
        with lock:
            if status == "ip_blocked":
                state["consec_ip_blocks"] += 1
                if state["consec_ip_blocks"] >= IP_BLOCK_THRESHOLD:
                    state["ip_blocked"] = True
            else:
                state["consec_ip_blocks"] = 0

        time.sleep(0.08)
        return idx, upload_str, age_days, snippet, status

    total = len(df)
    results: Dict[int, Tuple[str, int, str, str]] = {}

    with ThreadPoolExecutor(max_workers=MAX_ENRICH_WORKERS) as executor:
        futures = {
            executor.submit(process_row, idx, str(row["video_id"])): idx
            for idx, row in df.iterrows()
        }
        completed = 0
        for fut in as_completed(futures):
            idx, u_str, age, snip, st_code = fut.result()
            results[idx] = (u_str, age, snip, st_code)
            completed += 1
            if progress_cb:
                progress_cb(completed, total)

    df["upload_date"] = [results[i][0] for i in range(total)]
    df["age_days"] = [results[i][1] for i in range(total)]
    df["transcript_snippet"] = [results[i][2] for i in range(total)]
    df["transcript_status"] = [results[i][3] for i in range(total)]

    return df, state["ip_blocked"]
