"""Audio editor filters (word/section mute, speed, fades, loudnorm) + Piper TTS dubbing."""

from __future__ import annotations

import wave
from pathlib import Path


def parse_mute_ranges(raw: str) -> list[tuple[float, float]]:
    """Parse '1.5-2.3, 8.0-9.1' into [(1.5, 2.3), (8.0, 9.1)]."""
    ranges: list[tuple[float, float]] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if "-" not in part:
            continue
        a_s, b_s = part.split("-", 1)
        try:
            a, b = float(a_s.strip()), float(b_s.strip())
            if b > a >= 0:
                ranges.append((a, b))
        except ValueError:
            continue
    return ranges


def build_audio_filter(
    *,
    volume: float = 1.0,
    mute_all: bool = False,
    mute_ranges: list[tuple[float, float]] | None = None,
    speed: float = 1.0,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    total_duration: float = 30.0,
    loudnorm: bool = True,
) -> str:
    """Build an FFmpeg audio filter chain for [ac]."""
    parts: list[str] = []

    if mute_ranges:
        expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in mute_ranges)
        parts.append(f"volume=0:enable='{expr}'")

    f = max(0.5, min(4.0, float(speed)))
    while f > 2.0:
        parts.append("atempo=2.0")
        f /= 2.0
    if abs(f - 1.0) >= 0.01:
        parts.append(f"atempo={f:.4f}")

    if mute_all:
        parts.append("volume=0")
    elif abs(volume - 1.0) >= 0.01:
        parts.append(f"volume={volume:.2f}")

    if fade_in > 0:
        parts.append(f"afade=t=in:st=0:d={fade_in:.2f}")
    if fade_out > 0:
        st = max(0.0, total_duration - fade_out)
        parts.append(f"afade=t=out:st={st:.3f}:d={fade_out:.2f}")

    if loudnorm and not mute_all:
        parts.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    parts.append("aresample=async=1")
    return ",".join(parts)


def synthesize_piper_tts(text: str, out_wav: Path, model_path: Path | None = None) -> Path | None:
    """Synthesize local AI voiceover/dubbing via piper-tts if a .onnx voice model is available."""
    if not text or not text.strip():
        return None
    if model_path is None or not model_path.exists():
        return None
    try:
        from piper.voice import PiperVoice

        voice = PiperVoice.load(str(model_path))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_wav), "wb") as wf:
            voice.synthesize(text.strip(), wf)
        return out_wav if out_wav.exists() else None
    except Exception:
        return None
