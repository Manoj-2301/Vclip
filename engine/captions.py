"""Word-synced ASS caption generator with word highlighting, 2nd-speaker color, & multi-script fonts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

SCRIPT_FONTS: list[tuple[tuple[int, int], str]] = [
    ((0x0900, 0x097F), "Nirmala UI"),       # Devanagari (Hindi/Marathi)
    ((0x0980, 0x09FF), "Nirmala UI"),       # Bengali
    ((0x0B80, 0x0BFF), "Nirmala UI"),       # Tamil
    ((0x0C00, 0x0C7F), "Nirmala UI"),       # Telugu
    ((0x0600, 0x06FF), "Arial"),            # Arabic/Urdu
    ((0x4E00, 0x9FFF), "Microsoft YaHei"),  # CJK
    ((0x3040, 0x30FF), "Yu Gothic UI"),     # Japanese
    ((0xAC00, 0xD7AF), "Malgun Gothic"),    # Korean
]


def _pick_font(text: str, default_font: str = "Arial") -> str:
    for ch in text:
        cp = ord(ch)
        for (lo, hi), font in SCRIPT_FONTS:
            if lo <= cp <= hi:
                return font
    return default_font


def _hex_to_ass(hex_rgb: str) -> str:
    h = (hex_rgb or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}"


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_ass_subtitles(
    transcript: list[dict[str, Any]],
    out_ass: Path,
    *,
    clip_start: float,
    clip_end: float,
    words_per_group: int = 3,
    position: str = "bottom",
    font_size: int = 84,
    primary_color: str = "#FFFFFF",
    highlight_color: str = "#FFE600",
    second_speaker_color: str = "#5CE1FF",
    uppercase: bool = True,
    highlight_words: bool = True,
    second_speaker: bool = True,
) -> Path:
    """Generate an ASS subtitle file synced to [clip_start, clip_end] in local clip time (0..duration)."""
    alignment = {"bottom": 2, "middle": 5, "top": 8}.get(position, 2)
    margin_v = {"bottom": 260, "middle": 0, "top": 240}.get(position, 260)

    sample_text = " ".join(s.get("text", "") for s in transcript[:15])
    font_name = _pick_font(sample_text)

    c_primary = _hex_to_ass(primary_color)
    c_highlight = _hex_to_ass(highlight_color)
    c_speaker2 = _hex_to_ass(second_speaker_color)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{c_primary},{c_highlight},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,{alignment},60,60,{margin_v},1
Style: Speaker2,{font_name},{font_size},{c_speaker2},{c_highlight},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,{alignment},60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for seg in transcript:
        if seg["end"] < clip_start or seg["start"] > clip_end:
            continue
        style = "Speaker2" if (second_speaker and int(seg.get("speaker", 0)) == 1) else "Default"
        words = seg.get("words") or []
        if not words:
            txt = (seg.get("text") or "").strip()
            if uppercase:
                txt = txt.upper()
            st = max(0.0, seg["start"] - clip_start)
            en = max(st + 0.2, min(clip_end - clip_start, seg["end"] - clip_start))
            events.append(f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(en)},{style},,0,0,0,,{txt}")
            continue

        # Group into N words per caption
        for i in range(0, len(words), max(1, words_per_group)):
            grp = words[i : i + max(1, words_per_group)]
            g_start = max(0.0, grp[0]["start"] - clip_start)
            g_end = max(g_start + 0.15, min(clip_end - clip_start, grp[-1]["end"] - clip_start))
            if g_end <= 0 or grp[0]["start"] > clip_end:
                continue
            if highlight_words:
                parts = []
                for w in grp:
                    dur_cs = max(5, int(round((w["end"] - w["start"]) * 100)))
                    wt = (w["word"] or "").upper() if uppercase else (w["word"] or "")
                    parts.append(f"{{\\kf{dur_cs}}}{wt}")
                line_txt = " ".join(parts)
            else:
                line_txt = " ".join((w["word"] or "").upper() if uppercase else (w["word"] or "") for w in grp)
            events.append(f"Dialogue: 0,{_fmt_ass_time(g_start)},{_fmt_ass_time(g_end)},{style},,0,0,0,,{line_txt}")

    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_ass
