from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.audio_engine import analyze_section, ingest_upload, ingest_youtube
from backend.db import (
    ROOT_DIR,
    get_analysis,
    get_categories,
    get_track,
    init_db,
    list_analyses,
    list_chord_meanings,
    list_patterns,
    list_tracks,
    upsert_chord_meaning,
)

init_db()

app = FastAPI(
    title="和声マジック研究所 / Harmonic Magic Lab Analyzer",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class YouTubeIngestRequest(BaseModel):
    url: str = Field(..., min_length=5)


class AnalyzeRequest(BaseModel):
    track_id: str
    start_sec: float = 0.0
    end_sec: float = 30.0
    key_override_root: int | None = None
    key_override_mode: str | None = None
    sensitivity: str = "normal"


class ChordMeaningUpsertRequest(BaseModel):
    roman: str
    key_mode: str = "major"
    category: str = "diatonic"
    function_role: str
    short_tagline: str
    emotional_tags: list[str] = Field(default_factory=list)
    meaning_detail: str
    voice_leading_tip: str = ""
    example_tracks: list[str] = Field(default_factory=list)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/categories")
def api_categories() -> dict[str, Any]:
    return {"categories": get_categories()}


@app.get("/api/chords")
def api_chords(
    key_mode: str | None = None,
    category: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    return {"chords": list_chord_meanings(key_mode=key_mode, category=category, search=search)}


@app.post("/api/chords")
def api_upsert_chord(req: ChordMeaningUpsertRequest) -> dict[str, Any]:
    item = upsert_chord_meaning(req.model_dump())
    return {"chord": item}


@app.get("/api/patterns")
def api_patterns(key_mode: str | None = None) -> dict[str, Any]:
    return {"patterns": list_patterns(key_mode=key_mode)}


@app.post("/api/tracks/youtube")
def api_ingest_youtube(req: YouTubeIngestRequest) -> dict[str, Any]:
    try:
        track = ingest_youtube(req.url.strip())
        return {"track": track}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tracks/upload")
async def api_ingest_upload(file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        content = await file.read()
        if not content:
            raise ValueError("ファイルが空です。")
        track = ingest_upload(file.filename or "upload.mp3", content)
        return {"track": track}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/tracks")
def api_list_tracks() -> dict[str, Any]:
    return {"tracks": list_tracks()}


@app.get("/api/tracks/{track_id}")
def api_get_track(track_id: str) -> dict[str, Any]:
    track = get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    return {"track": track}


@app.get("/api/tracks/{track_id}/audio")
def api_track_audio(track_id: str) -> FileResponse:
    track = get_track(track_id)
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")
    audio_path = Path(track["audio_path"])
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="Audio file missing")
    return FileResponse(path=str(audio_path), media_type="audio/mpeg", filename=audio_path.name)


@app.post("/api/analyze")
def api_analyze(req: AnalyzeRequest) -> dict[str, Any]:
    try:
        result = analyze_section(
            track_id=req.track_id,
            start_sec=req.start_sec,
            end_sec=req.end_sec,
            key_override_root=req.key_override_root,
            key_override_mode=req.key_override_mode,
            sensitivity=req.sensitivity,
        )
        return {"analysis": result}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/analyses")
def api_list_analyses(track_id: str | None = None) -> dict[str, Any]:
    return {"analyses": list_analyses(track_id=track_id)}


@app.get("/api/analyses/{analysis_id}")
def api_get_analysis(analysis_id: str) -> dict[str, Any]:
    an = get_analysis(analysis_id)
    if not an:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return {"analysis": an}


FRONTEND_DIR = ROOT_DIR / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))
