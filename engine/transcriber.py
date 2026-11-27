"""Local word-level transcription via faster-whisper + speaker turn tagging."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np


def _detect_device() -> tuple[str, str]:
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def transcribe_video(
    video_path: Path,
    cache_dir: Path,
    *,
    model_size: str = "base",
    language: str | None = None,
) -> list[dict[str, Any]]:
    """Transcribe video with word-level timestamps and cache JSON in cache_dir."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{video_path.stem}.transcript.json"
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass

    from faster_whisper import WhisperModel

    device, compute_type = _detect_device()
    kwargs = {"device": device, "compute_type": compute_type}
    if device == "cpu":
        kwargs["cpu_threads"] = 2
        kwargs["num_workers"] = 1

    try:
        model = WhisperModel(model_size, **kwargs)
    except Exception as exc:
        if "malloc" in str(exc).lower() or isinstance(exc, MemoryError):
            model = WhisperModel("tiny", **kwargs)
        else:
            raise
    # Decode 16kHz mono float32 PCM via FFmpeg directly so we bypass PyAV's
    # `av.open(..., metadata_errors="ignore")` compatibility error on older av builds.
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
        capture_output=True,
    )
    if proc.returncode != 0 or len(proc.stdout) < 1600:
        raise RuntimeError(f"FFmpeg audio decode failed for transcription: {proc.stderr.decode('utf-8', 'ignore')[:300]}")
    audio_np = np.frombuffer(proc.stdout, dtype=np.float32)

    segments_iter, info = model.transcribe(
        audio_np,
        word_timestamps=True,
        vad_filter=True,
        language=language or None,
    )

    out: list[dict[str, Any]] = []
    prev_end = 0.0
    speaker_idx = 0
    for seg in segments_iter:
        # Lightweight turn-change heuristic based on pause gap (>1.1s) so 2nd-speaker
        # caption coloring works reliably without external HuggingFace gated weights.
        if seg.start - prev_end > 1.15 and out:
            speaker_idx = 1 - speaker_idx
        prev_end = float(seg.end)

        words = []
        for w in getattr(seg, "words", None) or []:
            words.append(
                {
                    "word": (w.word or "").strip(),
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                }
            )
        out.append(
            {
                "start": round(float(seg.start), 3),
                "end": round(float(seg.end), 3),
                "text": (seg.text or "").strip(),
                "speaker": speaker_idx,
                "language": getattr(info, "language", "en"),
                "words": words,
            }
        )

    cache_file.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
