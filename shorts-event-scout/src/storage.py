"""SQLite persistence layer for F5 session recovery and per-video AI event caching."""

import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import pandas as pd

from src.config import DB_PATH


class ScoutStorage:
    """Lightweight SQLite store (~1 KB/video). Includes seamless v1 -> v2 schema migration."""

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, col_name: str, col_def: str) -> None:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ai_events (
                    video_id TEXT PRIMARY KEY,
                    game_name TEXT NOT NULL,
                    event_summary TEXT NOT NULL,
                    research_query TEXT DEFAULT '',
                    model_used TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS last_scan_videos (
                    video_id TEXT PRIMARY KEY,
                    channel TEXT NOT NULL,
                    views INTEGER NOT NULL,
                    rolling_median INTEGER NOT NULL,
                    outlier_score REAL NOT NULL,
                    priority_score REAL NOT NULL,
                    zone_code TEXT NOT NULL,
                    zone_label TEXT NOT NULL,
                    upload_date TEXT NOT NULL,
                    age_days INTEGER NOT NULL,
                    transcript_snippet TEXT DEFAULT '',
                    description_snippet TEXT DEFAULT '',
                    transcript_status TEXT DEFAULT '',
                    fallback_title TEXT DEFAULT '',
                    link TEXT NOT NULL,
                    rank_order INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            # Safe forward migration if upgrading from v1 SQLite database
            self._ensure_column(conn, "ai_events", "research_query", "TEXT DEFAULT ''")
            self._ensure_column(conn, "last_scan_videos", "description_snippet", "TEXT DEFAULT ''")

    # ------------------------------------------------------------------
    # Per-Video AI Cache (Token Saver)
    # ------------------------------------------------------------------
    def get_cached_events(self, video_ids: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, str]]:
        """Return {video_id: {game_name, event_summary, research_query, model_used, updated_at}}."""
        with self._connect() as conn:
            if video_ids is None:
                rows = conn.execute("SELECT * FROM ai_events").fetchall()
            else:
                id_list = [str(v) for v in video_ids if v]
                if not id_list:
                    return {}
                placeholders = ",".join(["?"] * len(id_list))
                rows = conn.execute(
                    f"SELECT * FROM ai_events WHERE video_id IN ({placeholders})",
                    id_list,
                ).fetchall()

        return {
            r["video_id"]: {
                "game_name": r["game_name"],
                "event_summary": r["event_summary"],
                "research_query": r["research_query"] or "",
                "model_used": r["model_used"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        }

    def get_cached_video_ids(self) -> Set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT video_id FROM ai_events").fetchall()
        return {r["video_id"] for r in rows}

    def upsert_ai_events(self, records: List[Dict[str, str]], model_used: str = "") -> int:
        """Save or overwrite extracted events per video_id."""
        if not records:
            return 0
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        payload = [
            (
                str(r["video_id"]).strip(),
                str(r["game_name"]).strip(),
                str(r["event_summary"]).strip(),
                str(r.get("research_query", "")).strip(),
                model_used,
                now_iso,
            )
            for r in records
            if r.get("video_id") and r.get("event_summary")
        ]
        if not payload:
            return 0

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO ai_events (
                    video_id, game_name, event_summary, research_query, model_used, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    game_name = excluded.game_name,
                    event_summary = excluded.event_summary,
                    research_query = excluded.research_query,
                    model_used = excluded.model_used,
                    updated_at = excluded.updated_at
                """,
                payload,
            )
        return len(payload)

    def count_cached_events(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM ai_events").fetchone()
        return int(row["cnt"]) if row else 0

    def export_cache_json(self) -> bytes:
        """Export entire AI event cache as compact JSON for manual backup across Cloud sleeps."""
        events = self.get_cached_events()
        payload = {
            "schema_version": 2,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "count": len(events),
            "events": events,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    def import_cache_json(self, raw_bytes: bytes) -> Tuple[int, Optional[str]]:
        """Restore AI event cache from an exported JSON file (supports both v1 and v2 backups)."""
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
            events_map = data.get("events", data) if isinstance(data, dict) else {}
            if not isinstance(events_map, dict):
                return 0, "Cấu trúc file JSON không hợp lệ."

            records = []
            for vid_id, item in events_map.items():
                if isinstance(item, dict) and item.get("event_summary"):
                    records.append(
                        {
                            "video_id": vid_id,
                            "game_name": item.get("game_name", "Unknown"),
                            "event_summary": item.get("event_summary", ""),
                            "research_query": item.get("research_query", ""),
                        }
                    )
            saved = self.upsert_ai_events(records, model_used="imported")
            return saved, None
        except Exception as exc:
            return 0, f"Không đọc được file backup: {exc}"

    # ------------------------------------------------------------------
    # Workspace Persistence (Auto-restore on F5 / Refresh)
    # ------------------------------------------------------------------
    def save_last_scan(self, df: pd.DataFrame, meta: Dict[str, Any]) -> None:
        """Persist latest scan DataFrame and summary stats so F5 restores immediately."""
        with self._connect() as conn:
            conn.execute("DELETE FROM last_scan_videos")
            if not df.empty:
                rows = []
                for idx, r in df.reset_index(drop=True).iterrows():
                    rows.append(
                        (
                            str(r["video_id"]),
                            str(r["channel"]),
                            int(r["views"]),
                            int(r["rolling_median"]),
                            float(r["outlier_score"]),
                            float(r["priority_score"]),
                            str(r["zone_code"]),
                            str(r["zone_label"]),
                            str(r["upload_date"]),
                            int(r["age_days"]),
                            str(r.get("transcript_snippet", "")),
                            str(r.get("description_snippet", "")),
                            str(r.get("transcript_status", "")),
                            str(r.get("fallback_title", "")),
                            str(r["link"]),
                            idx,
                        )
                    )
                conn.executemany(
                    """
                    INSERT INTO last_scan_videos (
                        video_id, channel, views, rolling_median, outlier_score,
                        priority_score, zone_code, zone_label, upload_date, age_days,
                        transcript_snippet, description_snippet, transcript_status,
                        fallback_title, link, rank_order
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )

            for k, v in meta.items():
                conn.execute(
                    """
                    INSERT INTO app_meta (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (str(k), json.dumps(v, ensure_ascii=False)),
                )

    def load_last_scan(self) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """Restore latest scan DataFrame + metadata on page reload."""
        with self._connect() as conn:
            video_rows = conn.execute(
                "SELECT * FROM last_scan_videos ORDER BY rank_order ASC"
            ).fetchall()
            meta_rows = conn.execute("SELECT key, value FROM app_meta").fetchall()

        meta: Dict[str, Any] = {}
        for r in meta_rows:
            try:
                meta[r["key"]] = json.loads(r["value"])
            except Exception:
                meta[r["key"]] = r["value"]

        if not video_rows:
            return pd.DataFrame(), meta

        df = pd.DataFrame([dict(r) for r in video_rows])
        if "description_snippet" not in df.columns:
            df["description_snippet"] = ""
        return df, meta

    def clear_last_scan(self) -> None:
        """Clear current workspace table while preserving AI event cache."""
        with self._connect() as conn:
            conn.execute("DELETE FROM last_scan_videos")
            conn.execute("DELETE FROM app_meta")
