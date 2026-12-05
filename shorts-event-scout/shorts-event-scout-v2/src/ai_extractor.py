"""Token-optimized Gemini API extractor with factual event details & Google research queries."""

from typing import Dict, List

import pandas as pd

from src.config import DESCRIPTION_MAX_CHARS, TRANSCRIPT_MAX_CHARS
from src.storage import ScoutStorage

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False


SYSTEM_INSTRUCTION = (
    "You are an expert Gaming History & News researcher. For each YouTube Short below, identify the EXACT real-world or in-game event, drama, glitch, player, boss, or news behind it using both the provided context and your verified gaming knowledge.\n"
    "Rules:\n"
    "1. NEVER write vague summaries. Always include concrete proper nouns (exact player handle, character/boss/item/city/glitch/event name, and year if known).\n"
    "2. Write the Event Summary in concise, factual Vietnamese (1-2 crisp sentences, ~25-40 words) so the user immediately understands the full story.\n"
    "3. Provide a precise English Google Search Query (3-7 words with exact proper nouns) so the user can research the original event directly on Google.\n"
    "4. Output ONLY pipe-separated lines with zero preamble, zero markdown, and zero headers:\n"
    "ID|Game Name|Event Summary (VI)|Google Search Query (EN)"
)


def build_compact_prompt(df_rows: pd.DataFrame) -> str:
    """Build minimal pipe-separated payload: ID|Title|Context (transcript or description)."""
    lines = ["ID|Title|Context"]
    for _, row in df_rows.iterrows():
        title = str(row.get("fallback_title", "")).replace("|", " ").replace("\n", " ").strip()[:110]
        transcript = str(row.get("transcript_snippet", "")).strip()
        desc = str(row.get("description_snippet", "")).strip()

        if transcript:
            ctx = transcript[:TRANSCRIPT_MAX_CHARS]
        elif desc:
            ctx = desc[:DESCRIPTION_MAX_CHARS]
        else:
            ctx = ""

        ctx_clean = ctx.replace("|", " ").replace("\n", " ").strip()
        lines.append(f"{row['video_id']}|{title}|{ctx_clean}")
    return "\n".join(lines)


def parse_pipe_response(raw_text: str) -> List[Dict[str, str]]:
    """Parse strict `ID|Game Name|Event Summary (VI)|Google Search Query (EN)` lines."""
    parsed: List[Dict[str, str]] = []
    seen = set()
    for line in raw_text.splitlines():
        clean = line.strip().strip("`").strip("|").strip()
        if not clean or clean.lower().startswith("id|") or set(clean) <= set("-| "):
            continue
        parts = [p.strip() for p in clean.split("|")]
        if len(parts) >= 4:
            vid_id = parts[0]
            game_name = parts[1]
            research_query = parts[-1]
            event_summary = " | ".join(parts[2:-1])
        elif len(parts) == 3:
            vid_id = parts[0]
            game_name = parts[1]
            event_summary = parts[2]
            research_query = f"{game_name} {event_summary[:40]}".strip()
        else:
            continue

        if vid_id and vid_id not in seen:
            seen.add(vid_id)
            parsed.append(
                {
                    "video_id": vid_id,
                    "game_name": game_name,
                    "event_summary": event_summary,
                    "research_query": research_query,
                }
            )
    return parsed


def extract_events_with_cache(
    df_target: pd.DataFrame,
    storage: ScoutStorage,
    api_key: str,
    model_name: str,
    force_refresh: bool = False,
) -> Dict:
    """
    Per-video cache diffing pipeline:
    - If force_refresh=False: send ONLY uncached video_ids to Gemini API (0 tokens for cached items).
    - If force_refresh=True: re-extract all videos in df_target and overwrite SQLite cache.
    """
    if df_target.empty:
        return {"ok": False, "error": "Không có video nào để trích xuất.", "sent_count": 0, "cached_hits": 0}

    if force_refresh:
        df_to_send = df_target.reset_index(drop=True)
        cached_hits = 0
    else:
        all_ids = df_target["video_id"].astype(str).tolist()
        existing_map = storage.get_cached_events(all_ids)
        df_to_send = df_target[~df_target["video_id"].isin(existing_map.keys())].reset_index(drop=True)
        cached_hits = len(df_target) - len(df_to_send)

    if df_to_send.empty:
        return {
            "ok": True,
            "error": None,
            "sent_count": 0,
            "cached_hits": cached_hits,
            "saved_new": 0,
            "prompt": "",
        }

    prompt_payload = build_compact_prompt(df_to_send)

    if not HAS_GENAI:
        return {
            "ok": False,
            "error": "Thư viện `google-genai` chưa được cài đặt.",
            "sent_count": len(df_to_send),
            "cached_hits": cached_hits,
            "prompt": prompt_payload,
        }

    if not api_key.strip():
        return {
            "ok": False,
            "error": "Chưa có Gemini API Key. Hãy cấu hình Streamlit Secrets hoặc dùng nút Copy Prompt.",
            "sent_count": len(df_to_send),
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
            "sent_count": len(df_to_send),
            "cached_hits": cached_hits,
            "saved_new": saved_new,
            "prompt": prompt_payload,
            "raw_output": raw_output,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Lỗi Gemini API ({model_name}): {exc}",
            "sent_count": len(df_to_send),
            "cached_hits": cached_hits,
            "prompt": prompt_payload,
        }


def build_manual_copy_prompt(df_rows: pd.DataFrame) -> str:
    """Full standalone prompt when user copies manually into external AI web UI."""
    payload = build_compact_prompt(df_rows)
    return f"{SYSTEM_INSTRUCTION}\n\n{payload}"
