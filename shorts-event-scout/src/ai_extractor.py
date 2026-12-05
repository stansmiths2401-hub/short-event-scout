"""Token-optimized Gemini API extractor with per-video cache diffing."""

from typing import Dict, List

import pandas as pd

from src.config import TRANSCRIPT_MAX_CHARS
from src.storage import ScoutStorage

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False


SYSTEM_INSTRUCTION = (
    "You extract the exact gaming topic or historical gaming event from short YouTube transcript snippets. "
    "Return ONLY pipe-separated lines with zero preamble, zero markdown headers, and zero explanations.\n"
    "Format: ID|Game Name|Core Event (1 concise Vietnamese sentence, max 20 words)"
)


def build_compact_prompt(df_uncached: pd.DataFrame) -> str:
    """Build minimal pipe-separated payload containing ONLY uncached videos."""
    lines = ["ID|Snippet"]
    for _, row in df_uncached.iterrows():
        text = str(row.get("transcript_snippet", "")).strip()
        if not text:
            text = str(row.get("fallback_title", "")).strip()
        clean = text.replace("|", " ").replace("\n", " ")[:TRANSCRIPT_MAX_CHARS]
        lines.append(f"{row['video_id']}|{clean}")
    return "\n".join(lines)


def parse_pipe_response(raw_text: str) -> List[Dict[str, str]]:
    """Parse strict `ID|Game Name|Core Event` lines returned by Gemini."""
    parsed: List[Dict[str, str]] = []
    seen = set()
    for line in raw_text.splitlines():
        clean = line.strip().strip("`").strip("|").strip()
        if not clean or clean.lower().startswith("id|") or set(clean) <= set("-| "):
            continue
        parts = [p.strip() for p in clean.split("|")]
        if len(parts) >= 3:
            vid_id = parts[0]
            game_name = parts[1]
            event_summary = " | ".join(parts[2:])
            if vid_id and vid_id not in seen:
                seen.add(vid_id)
                parsed.append(
                    {
                        "video_id": vid_id,
                        "game_name": game_name,
                        "event_summary": event_summary,
                    }
                )
    return parsed


def extract_events_with_cache(
    df_target: pd.DataFrame,
    storage: ScoutStorage,
    api_key: str,
    model_name: str,
) -> Dict:
    """
    Per-video cache diffing pipeline:
    1. Look up all target video_ids in SQLite.
    2. Send ONLY uncached video_ids to Gemini API.
    3. Persist newly extracted events immediately to SQLite.
    """
    if df_target.empty:
        return {"ok": False, "error": "Không có video nào để trích xuất.", "sent_count": 0, "cached_hits": 0}

    all_ids = df_target["video_id"].astype(str).tolist()
    existing_map = storage.get_cached_events(all_ids)
    df_uncached = df_target[~df_target["video_id"].isin(existing_map.keys())].reset_index(drop=True)

    cached_hits = len(df_target) - len(df_uncached)

    # 100% cache hit -> 0 API tokens spent!
    if df_uncached.empty:
        return {
            "ok": True,
            "error": None,
            "sent_count": 0,
            "cached_hits": cached_hits,
            "saved_new": 0,
            "prompt": "",
        }

    prompt_payload = build_compact_prompt(df_uncached)

    if not HAS_GENAI:
        return {
            "ok": False,
            "error": "Thư viện `google-genai` chưa được cài đặt.",
            "sent_count": len(df_uncached),
            "cached_hits": cached_hits,
            "prompt": prompt_payload,
        }

    if not api_key.strip():
        return {
            "ok": False,
            "error": "Chưa có Gemini API Key. Hãy cấu hình Streamlit Secrets hoặc dùng nút Copy Prompt.",
            "sent_count": len(df_uncached),
            "cached_hits": cached_hits,
            "prompt": prompt_payload,
        }

    try:
        client = genai.Client(api_key=api_key.strip())
        response = client.models.generate_content(
            model=model_name,
            contents=prompt_payload,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.1,
            ),
        )
        raw_output = (response.text or "").strip()
        records = parse_pipe_response(raw_output)
        saved_new = storage.upsert_ai_events(records, model_used=model_name)
        return {
            "ok": True,
            "error": None,
            "sent_count": len(df_uncached),
            "cached_hits": cached_hits,
            "saved_new": saved_new,
            "prompt": prompt_payload,
            "raw_output": raw_output,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Lỗi Gemini API ({model_name}): {exc}",
            "sent_count": len(df_uncached),
            "cached_hits": cached_hits,
            "prompt": prompt_payload,
        }


def build_manual_copy_prompt(df_uncached: pd.DataFrame) -> str:
    """Full standalone prompt when user copies manually into external AI web UI."""
    payload = build_compact_prompt(df_uncached)
    return f"{SYSTEM_INSTRUCTION}\n\n{payload}"
