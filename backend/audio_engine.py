from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import librosa
import numpy as np

from backend.db import MEDIA_DIR, get_track, save_analysis, save_track
from backend.theory import enrich_chords_with_db

# Krumhansl-Schmuckler / Temperley key profiles (C major & C minor)
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
MAJOR_PROFILE /= np.linalg.norm(MAJOR_PROFILE)
MINOR_PROFILE /= np.linalg.norm(MINOR_PROFILE)

# Chord templates (intervals from root, and Occam complexity penalty so triads win unless 7th/exotic is genuinely present)
CHORD_DEFINITIONS: list[tuple[str, list[int], float]] = [
    ("", [0, 4, 7], 0.00),
    ("m", [0, 3, 7], 0.00),
    ("7", [0, 4, 7, 10], 0.055),
    ("△7", [0, 4, 7, 11], 0.055),
    ("m7", [0, 3, 7, 10], 0.052),
    ("sus4", [0, 5, 7], 0.095),
    ("m7(b5)", [0, 3, 6, 10], 0.088),
    ("dim7", [0, 3, 6, 9], 0.095),
    ("aug", [0, 4, 8], 0.110),
]


def _build_chord_templates() -> tuple[np.ndarray, list[tuple[int, str, float]]]:
    templates = []
    meta: list[tuple[int, str, float]] = []
    for root in range(12):
        for quality, intervals, penalty in CHORD_DEFINITIONS:
            vec = np.zeros(12, dtype=np.float64)
            for idx, iv in enumerate(intervals):
                # Emphasize root and 3rd slightly for clearer harmonic grounding
                weight = 1.25 if idx == 0 else (1.05 if idx == 1 else 0.9)
                vec[(root + iv) % 12] = weight
            vec /= np.linalg.norm(vec)
            templates.append(vec)
            meta.append((root, quality, penalty))
    return np.stack(templates, axis=0), meta


CHORD_TEMPLATES, CHORD_META = _build_chord_templates()


def compute_waveform_peaks(audio_path: Path, num_bars: int = 220) -> tuple[float, list[float]]:
    y, sr = librosa.load(str(audio_path), sr=11025, mono=True)
    duration = float(len(y) / sr) if sr > 0 else 0.0
    if len(y) == 0:
        return 0.0, [0.0] * num_bars
    chunk_size = max(len(y) // num_bars, 1)
    peaks = []
    for i in range(num_bars):
        start = i * chunk_size
        end = min(start + chunk_size, len(y))
        if start >= len(y):
            peaks.append(0.0)
        else:
            rms = float(np.sqrt(np.mean(y[start:end] ** 2)))
            peaks.append(rms)
    max_p = max(peaks) if peaks else 1.0
    if max_p > 0:
        peaks = [round(p / max_p, 4) for p in peaks]
    return round(duration, 2), peaks


def ingest_youtube(url: str) -> dict[str, Any]:
    """Download audio from YouTube URL using yt-dlp inside the current Python environment."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    yt_dlp_bin = Path(sys.executable).parent / "yt-dlp"
    cmd_base = [str(yt_dlp_bin)] if yt_dlp_bin.exists() else ["yt-dlp"]

    # First fetch metadata to get deterministic video ID
    meta_proc = subprocess.run(
        cmd_base + ["--skip-download", "--dump-single-json", "--no-playlist", url],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if meta_proc.returncode != 0:
        raise RuntimeError(f"YouTubeメタデータ取得に失敗しました: {meta_proc.stderr.strip()[:300]}")

    info = json.loads(meta_proc.stdout)
    vid = info.get("id") or hashlib.sha1(url.encode()).hexdigest()[:11]
    track_id = f"yt_{vid}"
    mp3_path = MEDIA_DIR / f"{track_id}.mp3"

    # Reuse cached track if already downloaded
    existing = get_track(track_id)
    if existing and Path(existing["audio_path"]).exists():
        return existing

    if not mp3_path.exists():
        dl_proc = subprocess.run(
            cmd_base
            + [
                "--no-playlist",
                "-x",
                "--audio-format",
                "mp3",
                "--audio-quality",
                "0",
                "-o",
                str(MEDIA_DIR / f"{track_id}.%(ext)s"),
                url,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if dl_proc.returncode != 0 or not mp3_path.exists():
            raise RuntimeError(f"YouTube音声ダウンロードに失敗しました: {dl_proc.stderr.strip()[:300]}")

    duration, peaks = compute_waveform_peaks(mp3_path)
    track = {
        "id": track_id,
        "source_type": "youtube",
        "source_ref": url,
        "title": info.get("title") or track_id,
        "artist": info.get("artist") or info.get("uploader") or info.get("channel") or "",
        "duration": duration,
        "audio_path": str(mp3_path),
        "waveform_peaks": peaks,
    }
    save_track(track)
    return track


def ingest_upload(filename: str, content: bytes) -> dict[str, Any]:
    """Save uploaded audio file (mp3/wav/m4a/ogg/flac) and convert to mp3 for browser playback."""
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    track_id = f"up_{uuid.uuid4().hex[:10]}"
    suffix = Path(filename).suffix.lower() or ".mp3"
    raw_path = MEDIA_DIR / f"{track_id}_raw{suffix}"
    mp3_path = MEDIA_DIR / f"{track_id}.mp3"
    raw_path.write_bytes(content)

    if suffix == ".mp3":
        raw_path.rename(mp3_path)
    else:
        conv = subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_path), "-vn", "-ar", "44100", "-ac", "2", "-b:a", "192k", str(mp3_path)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        raw_path.unlink(missing_ok=True)
        if conv.returncode != 0 or not mp3_path.exists():
            raise RuntimeError(f"音声変換に失敗しました: {conv.stderr.strip()[:250]}")

    duration, peaks = compute_waveform_peaks(mp3_path)
    clean_title = Path(filename).stem
    track = {
        "id": track_id,
        "source_type": "upload",
        "source_ref": filename,
        "title": clean_title,
        "artist": "Uploaded Audio",
        "duration": duration,
        "audio_path": str(mp3_path),
        "waveform_peaks": peaks,
    }
    save_track(track)
    return track


def detect_key(
    chroma_mean: np.ndarray,
    bass_mean: np.ndarray,
    chord_events: list[dict[str, Any]] | None = None,
) -> tuple[int, str, list[dict[str, Any]]]:
    """Estimate key & mode using Krumhansl-Schmuckler correlation + diatonic chord fit."""
    c_norm = chroma_mean / (np.linalg.norm(chroma_mean) + 1e-9)
    b_norm = bass_mean / (np.linalg.norm(bass_mean) + 1e-9)

    # Diatonic triad maps (interval_from_key -> expected quality family: 'M' or 'm')
    maj_diatonic = {0: "M", 2: "m", 4: "m", 5: "M", 7: "M", 9: "m"}
    min_diatonic = {0: "m", 3: "M", 5: "m", 7: "m", 8: "M", 10: "M"}

    def chord_fit_score(root: int, mode: str) -> float:
        if not chord_events:
            return 0.0
        dmap = maj_diatonic if mode == "major" else min_diatonic
        total_dur = sum(max(ev["end"] - ev["start"], 0.1) for ev in chord_events)
        fit = 0.0
        for idx, ev in enumerate(chord_events):
            dur = max(ev["end"] - ev["start"], 0.1)
            iv = (ev["root_pc"] - root) % 12
            q = ev["quality"]
            fam = "m" if q.startswith("m") else "M"
            if iv in dmap and dmap[iv] == fam:
                w = 1.35 if iv == 0 else (1.15 if iv in (5, 7) else 1.0)
                fit += dur * w
            elif mode == "minor" and iv == 7 and fam == "M":
                # Harmonic minor dominant V / V7 is a huge cue for minor key!
                fit += dur * 1.45
            # Phrase start / end tonic bonus
            if idx in (0, len(chord_events) - 1) and iv == 0 and dmap.get(0) == fam:
                fit += total_dur * 0.10
        return fit / max(total_dur, 1e-6)

    candidates = []
    for root in range(12):
        maj_p = np.roll(MAJOR_PROFILE, root)
        min_p = np.roll(MINOR_PROFILE, root)
        maj_chroma = float(np.dot(c_norm, maj_p)) + 0.08 * float(b_norm[root])
        min_chroma = float(np.dot(c_norm, min_p)) + 0.08 * float(b_norm[root])
        maj_score = 0.55 * maj_chroma + 0.45 * chord_fit_score(root, "major")
        min_score = 0.55 * min_chroma + 0.45 * chord_fit_score(root, "minor")
        candidates.append((maj_score, root, "major"))
        candidates.append((min_score, root, "minor"))

    candidates.sort(key=lambda x: x[0], reverse=True)
    best_score, best_root, best_mode = candidates[0]
    top_candidates = [
        {"root_pc": r, "mode": m, "score": round(s, 4)}
        for s, r, m in candidates[:4]
    ]
    return best_root, best_mode, top_candidates


def _viterbi_decode(scores: np.ndarray, stay_bonus: float = 0.24) -> np.ndarray:
    """Viterbi smoothing over chord sequence to avoid rapid frame-level jitter."""
    n_states, n_steps = scores.shape
    dp = np.zeros((n_states, n_steps), dtype=np.float64)
    back = np.zeros((n_states, n_steps), dtype=np.int32)
    dp[:, 0] = scores[:, 0]

    for t in range(1, n_steps):
        prev_best_idx = int(np.argmax(dp[:, t - 1]))
        prev_best_val = dp[prev_best_idx, t - 1]
        for s in range(n_states):
            stay_val = dp[s, t - 1] + stay_bonus
            switch_val = prev_best_val
            if stay_val >= switch_val:
                dp[s, t] = stay_val + scores[s, t]
                back[s, t] = s
            else:
                dp[s, t] = switch_val + scores[s, t]
                back[s, t] = prev_best_idx

    path = np.zeros(n_steps, dtype=np.int32)
    path[-1] = int(np.argmax(dp[:, -1]))
    for t in range(n_steps - 2, -1, -1):
        path[t] = back[path[t + 1], t + 1]
    return path


def analyze_section(
    track_id: str,
    start_sec: float,
    end_sec: float,
    key_override_root: int | None = None,
    key_override_mode: str | None = None,
    sensitivity: str = "normal",
) -> dict[str, Any]:
    """Run harmonic & chord progression analysis on [start_sec, end_sec] of a track."""
    track = get_track(track_id)
    if not track:
        raise ValueError(f"Track not found: {track_id}")

    audio_path = Path(track["audio_path"])
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file missing: {audio_path}")

    start_sec = max(0.0, float(start_sec))
    end_sec = min(float(track["duration"]), float(end_sec))
    if end_sec - start_sec < 1.5:
        raise ValueError("分析区間は1.5秒以上を指定してください。")

    sr = 22050
    hop_length = 512
    y, sr = librosa.load(str(audio_path), sr=sr, offset=start_sec, duration=end_sec - start_sec, mono=True)
    if len(y) < sr:
        raise ValueError("音声データが短すぎます。")

    # 1. Harmonic-percussive separation for cleaner pitch estimation
    y_harm, _ = librosa.effects.hpss(y, margin=2.0)

    # 2. Estimate tuning offset from A=440Hz
    tuning = float(librosa.estimate_tuning(y=y_harm, sr=sr))

    # 3. Beat tracking for musically aligned chord boundaries
    tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr, hop_length=hop_length)
    bpm = float(np.atleast_1d(tempo)[0]) if tempo is not None else 120.0
    if bpm <= 0 or np.isnan(bpm):
        bpm = 120.0

    # 4. Main harmonic CQT chroma (C2-C6) & low-register bass CQT chroma (C1-C3)
    chroma_main = librosa.feature.chroma_cqt(
        y=y_harm,
        sr=sr,
        hop_length=hop_length,
        fmin=librosa.note_to_hz("C2"),
        n_octaves=4,
        bins_per_octave=36,
        tuning=tuning,
    )
    chroma_bass = librosa.feature.chroma_cqt(
        y=y_harm,
        sr=sr,
        hop_length=hop_length,
        fmin=librosa.note_to_hz("C1"),
        n_octaves=2,
        bins_per_octave=36,
        tuning=tuning,
    )

    n_frames = chroma_main.shape[1]

    # Build segmentation grid: use beats if reasonable, else fixed ~0.5s grid
    if len(beat_frames) >= 4:
        # Subdivide or use beats directly
        seg_frames = np.unique(np.concatenate([[0], beat_frames, [n_frames]]))
        seg_frames = seg_frames[(seg_frames >= 0) & (seg_frames <= n_frames)]
    else:
        step = max(int(0.5 * sr / hop_length), 1)
        seg_frames = np.arange(0, n_frames + 1, step)
        if seg_frames[-1] != n_frames:
            seg_frames = np.append(seg_frames, n_frames)

    # Aggregate chroma & bass per beat segment
    seg_chroma = []
    seg_bass = []
    seg_times: list[tuple[float, float]] = []
    for i in range(len(seg_frames) - 1):
        f0, f1 = int(seg_frames[i]), int(seg_frames[i + 1])
        if f1 <= f0:
            continue
        c_vec = np.mean(chroma_main[:, f0:f1], axis=1)
        b_vec = np.mean(chroma_bass[:, f0:f1], axis=1)
        seg_chroma.append(c_vec)
        seg_bass.append(b_vec)
        t0 = start_sec + float(librosa.frames_to_time(f0, sr=sr, hop_length=hop_length))
        t1 = start_sec + float(librosa.frames_to_time(f1, sr=sr, hop_length=hop_length))
        seg_times.append((t0, t1))

    seg_chroma_arr = np.stack(seg_chroma, axis=1)  # (12, T)
    seg_bass_arr = np.stack(seg_bass, axis=1)      # (12, T)

    # Normalize each segment
    c_norms = np.linalg.norm(seg_chroma_arr, axis=0, keepdims=True) + 1e-9
    b_norms = np.linalg.norm(seg_bass_arr, axis=0, keepdims=True) + 1e-9
    seg_chroma_norm = seg_chroma_arr / c_norms
    seg_bass_norm = seg_bass_arr / b_norms

    # 5. Score every chord template per segment (blend main chroma + root bass bonus - complexity penalty)
    sim = CHORD_TEMPLATES @ seg_chroma_norm  # (N_chords, T)
    for idx, (root_pc, quality, penalty) in enumerate(CHORD_META):
        # Reward chords whose root is strong in the bass register
        sim[idx, :] += 0.16 * seg_bass_norm[root_pc, :] - penalty

    stay_map = {"high": 0.18, "normal": 0.30, "smooth": 0.44}
    stay_bonus = stay_map.get(sensitivity, 0.30)
    path = _viterbi_decode(sim, stay_bonus=stay_bonus)

    # 6. Merge consecutive identical chords & detect musical slash bass notes
    raw_events: list[dict[str, Any]] = []
    for t, chord_idx in enumerate(path):
        root_pc, quality, _ = CHORD_META[int(chord_idx)]
        t0, t1 = seg_times[t]
        conf = float(np.clip(sim[int(chord_idx), t], 0.0, 1.0))

        # Only detect slash bass if a non-root bass note is strongly dominant AND is a musical inversion/pedal
        b_vec = seg_bass_norm[:, t]
        top_bass = int(np.argmax(b_vec))
        bass_pc = root_pc
        bass_iv = (top_bass - root_pc) % 12
        musical_slash_intervals = {3, 4, 5, 7, 10, 11}  # 3rd, 4th/pedal, 5th, 7th inversions
        if (
            top_bass != root_pc
            and bass_iv in musical_slash_intervals
            and b_vec[top_bass] > 0.76
            and b_vec[top_bass] > b_vec[root_pc] * 1.9
        ):
            bass_pc = top_bass

        if (
            raw_events
            and raw_events[-1]["root_pc"] == root_pc
            and raw_events[-1]["quality"] == quality
            and raw_events[-1]["bass_pc"] == bass_pc
        ):
            raw_events[-1]["end"] = t1
            raw_events[-1]["conf_sum"] += conf
            raw_events[-1]["frames"] += 1
        else:
            raw_events.append(
                {
                    "start": t0,
                    "end": t1,
                    "root_pc": root_pc,
                    "quality": quality,
                    "bass_pc": bass_pc,
                    "conf_sum": conf,
                    "frames": 1,
                }
            )

    # Filter micro-glitches (< 0.55s) by absorbing into previous chord
    cleaned_events: list[dict[str, Any]] = []
    for ev in raw_events:
        dur = ev["end"] - ev["start"]
        if dur < 0.55 and cleaned_events:
            cleaned_events[-1]["end"] = ev["end"]
            continue
        ev["confidence"] = ev["conf_sum"] / max(ev["frames"], 1)
        cleaned_events.append(ev)

    # 7. Detect key & mode (chord-aware!)
    key_root, key_mode, key_candidates = detect_key(
        np.mean(chroma_main, axis=1),
        np.mean(chroma_bass, axis=1),
        chord_events=cleaned_events,
    )
    if key_override_root is not None and key_override_mode in ("major", "minor"):
        key_root = int(key_override_root) % 12
        key_mode = key_override_mode

    # 8. Enrich with Harmonic Magic Lab DB meanings & pattern detection
    enriched = enrich_chords_with_db(cleaned_events, key_root=key_root, mode=key_mode)

    analysis_id = f"an_{uuid.uuid4().hex[:10]}"
    full_result = {
        "analysis_id": analysis_id,
        "track": {
            "id": track["id"],
            "title": track["title"],
            "artist": track["artist"],
            "source_type": track["source_type"],
            "source_ref": track["source_ref"],
            "duration": track["duration"],
        },
        "section": {
            "start": round(start_sec, 2),
            "end": round(end_sec, 2),
            "duration": round(end_sec - start_sec, 2),
        },
        "bpm": round(bpm, 1),
        "tuning_cents": round(tuning * 100, 1),
        "key_candidates": key_candidates,
        **enriched,
    }

    save_analysis(
        analysis_id=analysis_id,
        track_id=track_id,
        start_sec=start_sec,
        end_sec=end_sec,
        detected_key=enriched["key_label"],
        detected_mode=key_mode,
        bpm=round(bpm, 1),
        result=full_result,
    )
    return full_result
