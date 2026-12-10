from __future__ import annotations

from collections import Counter
from typing import Any

from backend.db import get_categories, list_chord_meanings, list_patterns

NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

# Keys that conventionally prefer flats
FLAT_KEYS_MAJOR = {1, 3, 5, 8, 10}  # Db, Eb, F, Ab, Bb
FLAT_KEYS_MINOR = {0, 2, 5, 7, 10}  # Cm, Dm, Fm, Gm, Bbm

DEGREE_LABELS_MAJOR = {
    0: "I",
    1: "bII",
    2: "II",
    3: "bIII",
    4: "III",
    5: "IV",
    6: "#IV",
    7: "V",
    8: "bVI",
    9: "VI",
    10: "bVII",
    11: "VII",
}

DEGREE_LABELS_MINOR = {
    0: "I",
    1: "bII",
    2: "II",
    3: "bIII",
    4: "III",
    5: "IV",
    6: "#IV",
    7: "V",
    8: "bVI",
    9: "VI",
    10: "bVII",
    11: "VII",
}


def note_name(pc: int, use_flats: bool = False) -> str:
    pc = pc % 12
    return NOTE_NAMES_FLAT[pc] if use_flats else NOTE_NAMES_SHARP[pc]


def prefer_flats(key_root: int, mode: str) -> bool:
    if mode == "minor":
        return (key_root % 12) in FLAT_KEYS_MINOR
    return (key_root % 12) in FLAT_KEYS_MAJOR


def format_chord_symbol(root_pc: int, quality: str, bass_pc: int | None, use_flats: bool) -> str:
    base = f"{note_name(root_pc, use_flats)}{quality}"
    if bass_pc is not None and (bass_pc % 12) != (root_pc % 12):
        return f"{base}/{note_name(bass_pc, use_flats)}"
    return base


def chord_to_roman(
    root_pc: int,
    quality: str,
    bass_pc: int | None,
    key_root: int,
    mode: str,
) -> tuple[str, str]:
    """Return (full_roman, base_roman_without_slash)."""
    interval = (root_pc - key_root) % 12
    deg_map = DEGREE_LABELS_MINOR if mode == "minor" else DEGREE_LABELS_MAJOR
    deg = deg_map[interval]
    base_roman = f"{deg}{quality}"
    if bass_pc is not None and (bass_pc % 12) != (root_pc % 12):
        bass_interval = (bass_pc - key_root) % 12
        bass_deg = deg_map[bass_interval]
        return f"{base_roman}/{bass_deg}", base_roman
    return base_roman, base_roman


def _simplify_for_pattern(roman: str) -> str:
    """Normalize chord roman numeral for pattern matching (strip slash & 7th extensions except key ones)."""
    base = roman.split("/")[0]
    if base in ("#IVm7(b5)", "IIm7(b5)", "III7", "I7", "bII7"):
        return base
    for suffix in ("△7", "maj7", "sus4", "add9"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    if base.endswith("m7"):
        base = base[:-1]  # Keep 'm'
    elif base.endswith("m6"):
        base = base[:-1]
    elif base.endswith("7") and base not in ("III7", "I7", "bII7"):
        base = base[:-1]
    return base


def _fallback_meaning(
    full_roman: str,
    base_roman: str,
    quality: str,
    mode: str,
    categories: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Synthesize a Harmonic Magic Lab-style meaning if exact chord isn't in DB."""
    if "/" in full_roman:
        cat = "slash_voicing"
        role = "分数コード / ベースライン演出"
        tagline = "ベースラインで滑らかに繋ぐ色彩演出"
        detail = f"{full_roman} はコード構成音やペダル音をベースに置くことで、滑らかな声部連結と洗練された浮遊感を生み出します。"
        tags = ["ベースライン", "洗練", "滑らか"]
    elif "dim" in quality or "aug" in quality or "(b5)" in quality:
        cat = "chromatic_magic"
        role = "クロマチック / 緊張和音"
        tagline = "半音の引力が生む、ドラマチックなスパイス"
        detail = f"{full_roman} は非ダイアトニックな半音の動きを含み、次のコードへ吸い込まれるような強い推進力と色気を与えます。"
        tags = ["緊張感", "ドラマチック", "半音階"]
    elif quality == "7" and not full_roman.startswith("V7"):
        cat = "secondary_dominant"
        role = "セカンダリードミナント / 借用ドミナント"
        tagline = "一時的な転調感と推進力を生むドミナント"
        detail = f"{full_roman} はダイアトニック外の導音を導入し、次のターゲットコードへ強く引き寄せる推進力を生み出します。"
        tags = ["推進力", "色彩変化", "ドラマ"]
    elif base_roman.startswith(("b", "#")):
        cat = "modal_interchange"
        role = "モーダルインターチェンジ (借用和音)"
        tagline = "一瞬で景色と湿度を変える和声マジック"
        detail = f"{full_roman} は同主調や他モードからの借用和音。予想を外した色彩変化で聴き手の心を一瞬で掴みます。"
        tags = ["浮遊感", "意外性", "色彩変化"]
    else:
        cat = "diatonic"
        role = "ダイアトニック和音"
        tagline = "楽曲の骨格を支える自然な響き"
        detail = f"{full_roman} はキーのダイアトニックスケール上で安定した和声の流れを作ります。"
        tags = ["自然", "安定", "骨格"]

    cat_info = categories.get(cat, {"color": "#F8FAFC", "label": cat})
    return {
        "roman": full_roman,
        "key_mode": mode,
        "category": cat,
        "category_label": cat_info.get("label", cat),
        "color": cat_info.get("color", "#F8FAFC"),
        "function_role": role,
        "short_tagline": tagline,
        "emotional_tags": tags,
        "meaning_detail": detail,
        "voice_leading_tip": "前後のコードとの共通音やベースラインの順次進行を意識すると響きの理由が見えてきます。",
        "example_tracks": [],
        "matched_from_db": False,
    }


def enrich_chords_with_db(
    chord_events: list[dict[str, Any]],
    key_root: int,
    mode: str,
) -> dict[str, Any]:
    """Attach Roman numerals, DB chord meanings, detected patterns, and summary commentary."""
    use_flats = prefer_flats(key_root, mode)
    categories = get_categories()
    db_chords = list_chord_meanings(key_mode=mode)
    db_map = {c["roman"]: c for c in db_chords}

    # Also build fallback lookup from opposite mode for modal interchange awareness
    other_mode = "minor" if mode == "major" else "major"
    other_map = {c["roman"]: c for c in list_chord_meanings(key_mode=other_mode)}

    enriched: list[dict[str, Any]] = []
    emotion_counter: Counter[str] = Counter()
    category_counter: Counter[str] = Counter()

    for idx, ev in enumerate(chord_events):
        root_pc = ev["root_pc"]
        quality = ev["quality"]
        bass_pc = ev.get("bass_pc")

        symbol = format_chord_symbol(root_pc, quality, bass_pc, use_flats)
        full_roman, base_roman = chord_to_roman(root_pc, quality, bass_pc, key_root, mode)

        # Lookup priority:
        # 1. Exact full_roman in current mode
        # 2. Exact base_roman in current mode
        # 3. Simplified quality (e.g. m7 -> m, △7 -> triad, 7 -> triad) in current mode
        # 4. Exact match in opposite mode (if borrowed)
        # 5. Synthesized fallback
        meaning = None
        is_slash = "/" in full_roman
        if full_roman in db_map:
            meaning = {**db_map[full_roman], "matched_from_db": True}
        elif base_roman in db_map:
            base_m = db_map[base_roman]
            meaning = {**base_m, "matched_from_db": True}
            if is_slash:
                meaning["short_tagline"] = f"ベース演出({full_roman})：{base_m['short_tagline']}"
                meaning["voice_leading_tip"] = (
                    f"分数コード {symbol} ({full_roman}) としてベースラインを滑らかに繋いでいます。"
                    + base_m["voice_leading_tip"]
                )
        else:
            # Try stripping 7th/△7/sus4
            stripped = base_roman
            for suf in ("△7", "m7", "m6", "7", "sus4"):
                if stripped.endswith(suf):
                    cand = stripped[: -len(suf)] + ("m" if suf.startswith("m") else "")
                    if cand in db_map:
                        meaning = {**db_map[cand], "matched_from_db": True}
                        break
            if meaning is None and base_roman in other_map:
                meaning = {**other_map[base_roman], "matched_from_db": True}
            if meaning is None:
                meaning = _fallback_meaning(full_roman, base_roman, quality, mode, categories)

        # Check bass movement from previous chord
        bass_motion = ""
        if idx > 0:
            prev_bass = chord_events[idx - 1].get("bass_pc")
            if prev_bass is None:
                prev_bass = chord_events[idx - 1]["root_pc"]
            cur_bass = bass_pc if bass_pc is not None else root_pc
            diff = (cur_bass - prev_bass) % 12
            if diff == 0:
                bass_motion = "ペダル (同音持続)"
            elif diff == 1:
                bass_motion = "半音上昇 (+1)"
            elif diff == 11:
                bass_motion = "半音下降 (-1)"
            elif diff == 2:
                bass_motion = "全音上昇 (+2)"
            elif diff == 10:
                bass_motion = "全音下降 (-2)"
            elif diff == 5:
                bass_motion = "強進行 (完全4度上行 / 5度下降)"
            elif diff == 7:
                bass_motion = "完全5度上行"

        for tag in meaning.get("emotional_tags", []):
            emotion_counter[tag] += 1
        category_counter[meaning["category"]] += 1

        enriched.append(
            {
                "index": idx,
                "start": round(ev["start"], 2),
                "end": round(ev["end"], 2),
                "duration": round(ev["end"] - ev["start"], 2),
                "symbol": symbol,
                "roman": full_roman,
                "base_roman": base_roman,
                "root": note_name(root_pc, use_flats),
                "quality": quality,
                "bass": note_name(bass_pc, use_flats) if bass_pc is not None else note_name(root_pc, use_flats),
                "confidence": round(ev.get("confidence", 0.0), 3),
                "bass_motion": bass_motion,
                "category": meaning["category"],
                "category_label": meaning.get("category_label", meaning["category"]),
                "color": meaning.get("color", "#F8FAFC"),
                "function_role": meaning["function_role"],
                "short_tagline": meaning["short_tagline"],
                "emotional_tags": meaning.get("emotional_tags", []),
                "meaning_detail": meaning["meaning_detail"],
                "voice_leading_tip": meaning.get("voice_leading_tip", ""),
                "example_tracks": meaning.get("example_tracks", []),
                "matched_from_db": meaning.get("matched_from_db", False),
            }
        )

    # Pattern detection (collapse consecutive identical simplified degrees so slash inversions like C -> C/G don't break pattern matches)
    patterns_db = list_patterns(key_mode=mode)
    collapsed: list[tuple[str, int, int]] = []  # (simplified_roman, start_idx, end_idx)
    for idx, c in enumerate(enriched):
        simp = _simplify_for_pattern(c["roman"])
        if collapsed and collapsed[-1][0] == simp:
            collapsed[-1] = (simp, collapsed[-1][1], idx)
        else:
            collapsed.append((simp, idx, idx))

    simplified_seq = [item[0] for item in collapsed]
    detected_patterns: list[dict[str, Any]] = []
    seen_pat_spans: set[tuple[str, int]] = set()

    for pat in patterns_db:
        target = pat["sequence"]
        tlen = len(target)
        if tlen == 0 or len(simplified_seq) < tlen:
            continue
        for i in range(len(simplified_seq) - tlen + 1):
            window = simplified_seq[i : i + tlen]
            if window == target and (pat["id"], i) not in seen_pat_spans:
                seen_pat_spans.add((pat["id"], i))
                s_idx = collapsed[i][1]
                e_idx = collapsed[i + tlen - 1][2]
                detected_patterns.append(
                    {
                        "id": pat["id"],
                        "name": pat["name"],
                        "sequence": target,
                        "matched_chords": [enriched[j]["symbol"] for j in range(s_idx, e_idx + 1)],
                        "matched_romans": [enriched[j]["roman"] for j in range(s_idx, e_idx + 1)],
                        "start_index": s_idx,
                        "end_index": e_idx,
                        "start": enriched[s_idx]["start"],
                        "end": enriched[e_idx]["end"],
                        "category": pat["category"],
                        "color": pat["color"],
                        "tagline": pat["tagline"],
                        "detail": pat["detail"],
                    }
                )

    # Highlighted "Harmonic Magic Moments" (non-diatonic or slash chords)
    magic_moments = [
        {
            "index": c["index"],
            "start": c["start"],
            "symbol": c["symbol"],
            "roman": c["roman"],
            "category": c["category"],
            "category_label": c["category_label"],
            "color": c["color"],
            "short_tagline": c["short_tagline"],
            "meaning_detail": c["meaning_detail"],
        }
        for c in enriched
        if c["category"] != "diatonic"
    ]

    total = max(len(enriched), 1)
    non_diatonic_count = sum(1 for c in enriched if c["category"] != "diatonic")
    magic_ratio = round(non_diatonic_count / total * 100, 1)
    top_emotions = [e for e, _ in emotion_counter.most_common(5)]

    key_label = f"{note_name(key_root, use_flats)}" + ("m" if mode == "minor" else "")
    key_display = f"{note_name(key_root, use_flats)} {'Minor' if mode == 'minor' else 'Major'}"

    # Build Harmonic Magic Lab-style narrative summary
    summary_parts = [f"推定キーは **{key_display}**（{key_label}）。"]
    if top_emotions:
        summary_parts.append(f"全体の響きは「{'・'.join(top_emotions[:3])}」が軸になっています。")
    if detected_patterns:
        pat_names = "、".join(dict.fromkeys(p["name"] for p in detected_patterns[:3]))
        summary_parts.append(f"進行の中に **{pat_names}** が現れており、強い物語性を生んでいます。")
    if magic_moments:
        first_m = magic_moments[0]
        summary_parts.append(
            f"ノンダイアトニック／色彩コード比率は **{magic_ratio}%**。"
            f"特に **{first_m['symbol']} ({first_m['roman']})** での「{first_m['short_tagline']}」が和声マジックのハイライトです。"
        )
    else:
        summary_parts.append(
            "ダイアトニックコードを中心に端正に構築されており、メロディとベースラインの美しさが際立つアレンジです。"
        )

    return {
        "key_root": key_root,
        "key_label": key_label,
        "key_display": key_display,
        "mode": mode,
        "use_flats": use_flats,
        "chord_count": len(enriched),
        "magic_ratio": magic_ratio,
        "top_emotions": top_emotions,
        "category_breakdown": dict(category_counter),
        "summary": " ".join(summary_parts),
        "chords": enriched,
        "patterns": detected_patterns,
        "magic_moments": magic_moments[:8],
    }
