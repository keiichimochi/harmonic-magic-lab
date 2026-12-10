from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SEED_PATH = DATA_DIR / "chord_meanings.json"
DB_PATH = DATA_DIR / "harmonic_magic.db"
MEDIA_DIR = DATA_DIR / "media"


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(force_reseed: bool = False) -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            color TEXT NOT NULL,
            description TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chord_meanings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            roman TEXT NOT NULL,
            key_mode TEXT NOT NULL DEFAULT 'major',
            category TEXT NOT NULL,
            function_role TEXT NOT NULL,
            short_tagline TEXT NOT NULL,
            emotional_tags TEXT NOT NULL,
            meaning_detail TEXT NOT NULL,
            voice_leading_tip TEXT NOT NULL,
            example_tracks TEXT NOT NULL,
            UNIQUE(roman, key_mode)
        );

        CREATE TABLE IF NOT EXISTS progression_patterns (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sequence TEXT NOT NULL,
            key_mode TEXT NOT NULL DEFAULT 'major',
            category TEXT NOT NULL,
            tagline TEXT NOT NULL,
            detail TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tracks (
            id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_ref TEXT NOT NULL,
            title TEXT NOT NULL,
            artist TEXT NOT NULL DEFAULT '',
            duration REAL NOT NULL,
            audio_path TEXT NOT NULL,
            waveform_peaks TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS analyses (
            id TEXT PRIMARY KEY,
            track_id TEXT NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            detected_key TEXT NOT NULL,
            detected_mode TEXT NOT NULL,
            bpm REAL NOT NULL,
            result_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(track_id) REFERENCES tracks(id)
        );
        """
    )

    if force_reseed:
        cur.execute("DELETE FROM categories")
        cur.execute("DELETE FROM chord_meanings")
        cur.execute("DELETE FROM progression_patterns")

    existing = cur.execute("SELECT COUNT(*) FROM chord_meanings").fetchone()[0]
    if existing == 0 and SEED_PATH.exists():
        seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
        for cat_id, cat in seed["meta"]["categories"].items():
            cur.execute(
                "INSERT OR REPLACE INTO categories (id, label, color, description) VALUES (?, ?, ?, ?)",
                (cat_id, cat["label"], cat["color"], cat["description"]),
            )
        for ch in seed["chords"]:
            cur.execute(
                """
                INSERT OR REPLACE INTO chord_meanings
                (roman, key_mode, category, function_role, short_tagline, emotional_tags, meaning_detail, voice_leading_tip, example_tracks)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ch["roman"],
                    ch.get("key_mode", "major"),
                    ch["category"],
                    ch["function_role"],
                    ch["short_tagline"],
                    json.dumps(ch["emotional_tags"], ensure_ascii=False),
                    ch["meaning_detail"],
                    ch["voice_leading_tip"],
                    json.dumps(ch["example_tracks"], ensure_ascii=False),
                ),
            )
        for pat in seed["patterns"]:
            cur.execute(
                """
                INSERT OR REPLACE INTO progression_patterns
                (id, name, sequence, key_mode, category, tagline, detail)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pat["id"],
                    pat["name"],
                    json.dumps(pat["sequence"], ensure_ascii=False),
                    pat.get("key_mode", "major"),
                    pat["category"],
                    pat["tagline"],
                    pat["detail"],
                ),
            )

    conn.commit()
    conn.close()


def get_categories() -> dict[str, dict[str, str]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM categories").fetchall()
    conn.close()
    return {r["id"]: dict(r) for r in rows}


def list_chord_meanings(
    key_mode: str | None = None,
    category: str | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_conn()
    cats = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM categories").fetchall()}
    query = "SELECT * FROM chord_meanings WHERE 1=1"
    params: list[Any] = []
    if key_mode:
        query += " AND key_mode = ?"
        params.append(key_mode)
    if category:
        query += " AND category = ?"
        params.append(category)
    if search:
        query += " AND (roman LIKE ? OR short_tagline LIKE ? OR meaning_detail LIKE ? OR emotional_tags LIKE ? OR function_role LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like, like, like])
    query += " ORDER BY key_mode, id"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    out = []
    for r in rows:
        item = dict(r)
        item["emotional_tags"] = json.loads(item["emotional_tags"])
        item["example_tracks"] = json.loads(item["example_tracks"])
        cat_info = cats.get(item["category"], {})
        item["color"] = cat_info.get("color", "#F8FAFC")
        item["category_label"] = cat_info.get("label", item["category"])
        out.append(item)
    return out


def upsert_chord_meaning(data: dict[str, Any]) -> dict[str, Any]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO chord_meanings
        (roman, key_mode, category, function_role, short_tagline, emotional_tags, meaning_detail, voice_leading_tip, example_tracks)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(roman, key_mode) DO UPDATE SET
            category = excluded.category,
            function_role = excluded.function_role,
            short_tagline = excluded.short_tagline,
            emotional_tags = excluded.emotional_tags,
            meaning_detail = excluded.meaning_detail,
            voice_leading_tip = excluded.voice_leading_tip,
            example_tracks = excluded.example_tracks
        """,
        (
            data["roman"],
            data.get("key_mode", "major"),
            data["category"],
            data["function_role"],
            data["short_tagline"],
            json.dumps(data.get("emotional_tags", []), ensure_ascii=False),
            data["meaning_detail"],
            data.get("voice_leading_tip", ""),
            json.dumps(data.get("example_tracks", []), ensure_ascii=False),
        ),
    )
    conn.commit()
    row = cur.execute(
        "SELECT * FROM chord_meanings WHERE roman = ? AND key_mode = ?",
        (data["roman"], data.get("key_mode", "major")),
    ).fetchone()
    cats = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM categories").fetchall()}
    conn.close()
    item = dict(row)
    item["emotional_tags"] = json.loads(item["emotional_tags"])
    item["example_tracks"] = json.loads(item["example_tracks"])
    cat_info = cats.get(item["category"], {})
    item["color"] = cat_info.get("color", "#F8FAFC")
    item["category_label"] = cat_info.get("label", item["category"])
    return item


def list_patterns(key_mode: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    cats = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM categories").fetchall()}
    if key_mode:
        rows = conn.execute(
            "SELECT * FROM progression_patterns WHERE key_mode = ? ORDER BY id", (key_mode,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM progression_patterns ORDER BY id").fetchall()
    conn.close()
    out = []
    for r in rows:
        item = dict(r)
        item["sequence"] = json.loads(item["sequence"])
        cat_info = cats.get(item["category"], {})
        item["color"] = cat_info.get("color", "#F8FAFC")
        item["category_label"] = cat_info.get("label", item["category"])
        out.append(item)
    return out


def save_track(track: dict[str, Any]) -> None:
    conn = get_conn()
    conn.execute(
        """
        INSERT OR REPLACE INTO tracks
        (id, source_type, source_ref, title, artist, duration, audio_path, waveform_peaks)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            track["id"],
            track["source_type"],
            track["source_ref"],
            track["title"],
            track.get("artist", ""),
            track["duration"],
            track["audio_path"],
            json.dumps(track["waveform_peaks"]),
        ),
    )
    conn.commit()
    conn.close()


def get_track(track_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    conn.close()
    if not row:
        return None
    item = dict(row)
    item["waveform_peaks"] = json.loads(item["waveform_peaks"])
    return item


def list_tracks() -> list[dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, source_type, source_ref, title, artist, duration, created_at FROM tracks ORDER BY created_at DESC LIMIT 30"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_analysis(
    analysis_id: str,
    track_id: str,
    start_sec: float,
    end_sec: float,
    detected_key: str,
    detected_mode: str,
    bpm: float,
    result: dict[str, Any],
) -> None:
    conn = get_conn()
    conn.execute(
        """
        INSERT OR REPLACE INTO analyses
        (id, track_id, start_sec, end_sec, detected_key, detected_mode, bpm, result_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            analysis_id,
            track_id,
            start_sec,
            end_sec,
            detected_key,
            detected_mode,
            bpm,
            json.dumps(result, ensure_ascii=False),
        ),
    )
    conn.commit()
    conn.close()


def list_analyses(track_id: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    if track_id:
        rows = conn.execute(
            "SELECT id, track_id, start_sec, end_sec, detected_key, detected_mode, bpm, created_at FROM analyses WHERE track_id = ? ORDER BY created_at DESC",
            (track_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT a.id, a.track_id, t.title, a.start_sec, a.end_sec, a.detected_key, a.detected_mode, a.bpm, a.created_at FROM analyses a LEFT JOIN tracks t ON a.track_id = t.id ORDER BY a.created_at DESC LIMIT 20"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_analysis(analysis_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    row = conn.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    conn.close()
    if not row:
        return None
    item = dict(row)
    item["result"] = json.loads(item["result_json"])
    del item["result_json"]
    return item
