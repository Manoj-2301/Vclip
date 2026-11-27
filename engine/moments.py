"""Multimodal moment finder: Audio + Visual + OCR + YouTube Heatmap + Ollama/OpenRouter LLM."""

from __future__ import annotations

import json
import os
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import requests

SAMPLE_RATE = 16000
FRAME_SAMPLES = SAMPLE_RATE // 20  # 50ms


def _rolling_median(arr: np.ndarray, win: int) -> np.ndarray:
    n = len(arr)
    if n == 0:
        return arr
    out = np.empty(n, dtype=np.float32)
    half = win // 2
    for i in range(n):
        out[i] = float(np.median(arr[max(0, i - half) : min(n, i + half + 1)]))
    return out


def _percentile_norm(arr: np.ndarray) -> np.ndarray:
    if arr.size == 0:
        return arr
    hi = float(np.percentile(arr, 98))
    lo = float(np.percentile(arr, 10))
    if hi - lo < 1e-6:
        return np.zeros_like(arr, dtype=np.float32)
    return np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def extract_audio_signals(video_path: Path) -> dict[str, np.ndarray]:
    """Stream per-second loudness, spike, burst, and noisiness via FFmpeg in small chunks (<5 MB RAM)."""
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None

    fps = SAMPLE_RATE // FRAME_SAMPLES  # 20 frames/sec
    sec_bytes = SAMPLE_RATE * 2  # int16 mono = 32,000 bytes/sec
    chunk_secs = 30
    chunk_bytes = sec_bytes * chunk_secs

    loudness_list: list[float] = []
    noisiness_list: list[float] = []
    rms_rows: list[np.ndarray] = []

    try:
        leftover = b""
        while True:
            raw = proc.stdout.read(chunk_bytes)
            if not raw:
                break
            buf = leftover + raw
            n_full_secs = len(buf) // sec_bytes
            used = n_full_secs * sec_bytes
            leftover = buf[used:]
            if n_full_secs == 0:
                continue

            pcm = np.frombuffer(buf[:used], dtype=np.int16).astype(np.float32) / 32768.0
            frames = pcm.reshape(n_full_secs * fps, FRAME_SAMPLES)
            frame_rms = np.sqrt((frames ** 2).mean(axis=1))
            zcr = np.mean(np.abs(np.diff(np.signbit(frames), axis=1)), axis=1).astype(np.float32)

            rms_sec = frame_rms.reshape(n_full_secs, fps)
            zcr_sec = zcr.reshape(n_full_secs, fps)
            loudness_list.extend(rms_sec.mean(axis=1).tolist())
            noisiness_list.extend(zcr_sec.mean(axis=1).tolist())
            rms_rows.append(rms_sec)
    finally:
        proc.stdout.close()
        proc.wait()

    if proc.returncode != 0 or not loudness_list:
        return {}

    loudness = np.array(loudness_list, dtype=np.float32)
    noisiness = np.array(noisiness_list, dtype=np.float32)
    rms_all = np.vstack(rms_rows)

    med30 = np.maximum(_rolling_median(loudness, 30), 1e-6)
    spike = np.clip(loudness / med30, 0.0, 5.0)

    rms_diff = np.maximum(0.0, np.diff(rms_all, axis=1, prepend=rms_all[:, :1]))
    burst = (rms_diff > (med30[:, None] * 0.5)).mean(axis=1).astype(np.float32)

    return {
        "loudness": _percentile_norm(loudness),
        "spike": _percentile_norm(spike),
        "burst": _percentile_norm(burst),
        "noisiness": _percentile_norm(noisiness),
    }


def extract_visual_signals(video_path: Path) -> dict[str, np.ndarray]:
    """Stream per-second motion, scene_cut, and flash at 160x90 @ 2fps via FFmpeg (<5 MB RAM)."""
    sample_fps = 2
    w, h = 160, 90
    frame_bytes = w * h
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(video_path),
        "-vf", f"fps={sample_fps},scale={w}:{h},format=gray",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdout is not None

    batch_frames = 120  # ~1.7 MB per read
    diffs_list: list[float] = []
    bright_list: list[float] = []
    prev_frame: np.ndarray | None = None

    try:
        leftover = b""
        while True:
            raw = proc.stdout.read(frame_bytes * batch_frames)
            if not raw:
                break
            buf = leftover + raw
            n_full = len(buf) // frame_bytes
            used = n_full * frame_bytes
            leftover = buf[used:]
            if n_full == 0:
                continue

            batch = np.frombuffer(buf[:used], dtype=np.uint8).reshape(n_full, h, w).astype(np.float32)
            for i in range(n_full):
                f = batch[i]
                bright_list.append(float(f.mean()))
                if prev_frame is None:
                    diffs_list.append(0.0)
                else:
                    diffs_list.append(float(np.abs(f - prev_frame).mean()))
                prev_frame = f
    finally:
        proc.stdout.close()
        proc.wait()

    n_frames = len(diffs_list)
    if proc.returncode != 0 or n_frames < 2:
        return {}

    diffs = np.array(diffs_list, dtype=np.float32)
    brightness = np.array(bright_list, dtype=np.float32)
    flash_raw = np.abs(np.concatenate([[0.0], np.diff(brightness)]))

    baseline = _rolling_median(diffs, sample_fps * 30)
    cuts_raw = (diffs > np.maximum(3.0 * baseline, 15.0)).astype(np.float32)

    n_secs = n_frames // sample_fps
    if n_secs == 0:
        return {}

    motion = diffs[: n_secs * sample_fps].reshape(n_secs, sample_fps).mean(axis=1)
    scene_cut = cuts_raw[: n_secs * sample_fps].reshape(n_secs, sample_fps).max(axis=1)
    flash = flash_raw[: n_secs * sample_fps].reshape(n_secs, sample_fps).max(axis=1)

    return {
        "motion": _percentile_norm(motion),
        "scene_cut": scene_cut,
        "flash": _percentile_norm(flash),
    }


def scan_ocr_text_for_window(video_path: Path, timestamp_sec: float) -> str:
    """Optional RapidOCR check at a candidate moment (detects killfeed/banners/score boxes)."""
    try:
        import cv2
        from rapidocr import RapidOCR

        cap = cv2.VideoCapture(str(video_path))
        cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000.0)
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return ""
        engine = RapidOCR()
        res = engine(frame)
        texts = []
        if hasattr(res, "txts") and res.txts:
            texts = [str(t).strip() for t in res.txts if str(t).strip()]
        elif isinstance(res, tuple) and res[0]:
            texts = [str(item[1]).strip() for item in res[0] if len(item) > 1]
        return " | ".join(texts[:6])
    except Exception:
        return ""


def _call_llm_json(
    prompt: str,
    *,
    backend: str = "ollama",
    model: str = "gemma3:4b",
    api_key: str = "",
) -> dict[str, Any] | None:
    """Call local Ollama or OpenRouter/OpenAI-compatible API, returning parsed JSON or None."""
    try:
        if backend == "ollama":
            url = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/") + "/api/chat"
            resp = requests.post(
                url,
                json={
                    "model": model or "gemma3:4b",
                    "messages": [{"role": "user", "content": prompt}],
                    "format": "json",
                    "stream": False,
                },
                timeout=45,
            )
            if resp.status_code != 200:
                return None
            content = resp.json().get("message", {}).get("content", "")
            return json.loads(content)

        if backend in ("openrouter", "openai"):
            key = api_key or os.getenv("OPENROUTER_API_KEY" if backend == "openrouter" else "OPENAI_API_KEY", "")
            if not key:
                return None
            base = (
                "https://openrouter.ai/api/v1/chat/completions"
                if backend == "openrouter"
                else "https://api.openai.com/v1/chat/completions"
            )
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            if backend == "openrouter":
                headers["HTTP-Referer"] = "http://127.0.0.1:5000"
                headers["X-Title"] = "Clipping-Second Studio"
            selected_model = model
            if backend == "openrouter" and (not selected_model or selected_model == "gemma3:4b"):
                selected_model = "openrouter/free"
            elif backend == "openai" and (not selected_model or selected_model == "gemma3:4b"):
                selected_model = "gpt-4o-mini"
            resp = requests.post(
                base,
                headers=headers,
                json={
                    "model": selected_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                },
                timeout=45,
            )
            if resp.status_code != 200:
                return None
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)
    except Exception:
        return None
    return None


def _text_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


PROFILES: dict[str, dict[str, Any]] = {
    "default": {
        "loudness": 0.40, "spike": 0.35, "burst": 0.25, "noisiness": 0.0,
        "motion": 0.50, "scene_cut": 0.25, "flash": 0.25,
        "audio_w": 0.55, "visual_w": 0.45,
        "motion_relative": False,
        "face_w": 0.20, "heatmap_w": 0.20,
        "smooth_secs": 1,
        "peak_blend": 0.0,
        "peak_pos": None,
        "step_div": 4,
        "ocr_bonus": 0.0,
        "ocr_keywords": (),
        "llm_context": "",
    },
    "gaming": {
        "loudness": 0.15, "spike": 0.40, "burst": 0.30, "noisiness": 0.15,
        "motion": 0.35, "scene_cut": 0.15, "flash": 0.50,
        "audio_w": 0.55, "visual_w": 0.30,
        "motion_relative": True,
        "face_w": 0.25, "heatmap_w": 0.25,
        "smooth_secs": 3,
        "peak_blend": 0.5,
        "peak_pos": 0.35,
        "step_div": 6,
        "ocr_bonus": 8.0,
        "ocr_keywords": (
            "eliminated", "elimination", "victory", "winner", "champion", "knocked",
            "headshot", "defeated", "wasted", "busted", "mission passed", "ace", "clutch",
            "kill", "streak", "you died",
        ),
        "llm_context": (
            "These are gameplay clips, often with streamer commentary. Favor clutch plays, kill "
            "streaks, near-misses, funny fails, and strong hype or rage reactions. Penalize menus, "
            "loading screens, idle exploration, and quiet stretches. "
        ),
    },
}


def find_best_moments(
    video_path: Path,
    *,
    clip_length: float = 30.0,
    max_clips: int = 3,
    transcript: list[dict[str, Any]] | None = None,
    heatmap: list[dict[str, Any]] | None = None,
    ai_backend: str = "ollama",
    ai_model: str = "gemma3:4b",
    api_key: str = "",
    use_ocr: bool = False,
    facecam_rect: list[int] | None = None,
    content_type: str = "default",
) -> list[dict[str, Any]]:
    """Find top non-overlapping viral moments using multimodal signals + optional expression & LLM rerank."""
    p = PROFILES.get(content_type, PROFILES["default"])

    audio = extract_audio_signals(video_path)
    visual = extract_visual_signals(video_path)

    n_secs = 0
    for d in (audio, visual):
        for arr in d.values():
            n_secs = max(n_secs, len(arr))
    if n_secs == 0:
        return [{"start": 0.0, "end": clip_length, "score": 50.0, "hook": "BEST MOMENT", "reason": "Default window"}]

    # Combine per-second excitement curve
    curve = np.zeros(n_secs, dtype=np.float32)
    if audio:
        a_score = (
            p["loudness"] * audio["loudness"][:n_secs]
            + p["spike"] * audio["spike"][:n_secs]
            + p["burst"] * audio["burst"][:n_secs]
            + p["noisiness"] * audio["noisiness"][:n_secs]
        )
        curve[: len(a_score)] += p["audio_w"] * a_score
    if visual:
        motion = visual["motion"][:n_secs]
        if p["motion_relative"]:
            baseline = np.maximum(_rolling_median(motion, 30), 0.05)
            motion = _percentile_norm(np.clip(motion / baseline, 0.0, 5.0))
        v_score = p["motion"] * motion + p["scene_cut"] * visual["scene_cut"][:n_secs] + p["flash"] * visual["flash"][:n_secs]
        curve[: len(v_score)] += p["visual_w"] * v_score

    # Optional heuristic facial expression ranking signal
    if facecam_rect and len(facecam_rect) == 4:
        try:
            from engine.facecam import analyze_facecam_expressions

            exp_scores = analyze_facecam_expressions(video_path, facecam_rect, n_secs)
            curve[: len(exp_scores)] += p["face_w"] * exp_scores[:n_secs]
        except Exception:
            pass

    # Add optional YouTube heatmap bonus
    if heatmap:
        for h_item in heatmap:
            st = int(float(h_item.get("start_time", 0)))
            en = min(n_secs, int(float(h_item.get("end_time", st + 1))))
            val = float(h_item.get("value", 0))
            if st < n_secs and en > st:
                curve[st:en] += p["heatmap_w"] * val

    k = int(p["smooth_secs"])
    if k > 1:
        curve = np.convolve(curve, np.ones(k, dtype=np.float32) / k, mode="same")

    win = max(5, int(round(clip_length)))
    if n_secs <= win:
        return [{"start": 0.0, "end": float(n_secs), "score": 80.0, "hook": "FULL CLIP", "reason": "Video shorter than clip length"}]

    # Sliding window average excitement, optionally blended with window peak
    cs = np.concatenate([[0.0], np.cumsum(curve)])
    starts = np.arange(0, n_secs - win + 1, max(1, int(win // p["step_div"])))
    win_scores = (cs[starts + win] - cs[starts]) / float(win)
    if p["peak_blend"] > 0:
        from numpy.lib.stride_tricks import sliding_window_view

        peaks = sliding_window_view(curve, win)[starts].max(axis=1)
        win_scores = (1.0 - p["peak_blend"]) * win_scores + p["peak_blend"] * peaks
    ranked_idx = np.argsort(-win_scores)

    candidates: list[dict[str, Any]] = []
    for idx in ranked_idx:
        st = float(starts[idx])
        peak_t = st + float(np.argmax(curve[int(st) : int(st) + win]))

        if p["peak_pos"] is not None:
            st = peak_t - p["peak_pos"] * clip_length

        if transcript:
            for s in transcript:
                if abs(s["start"] - st) <= 4.0:
                    st = float(s["start"])
                    break

        st = max(0.0, min(st, n_secs - clip_length))
        en = st + clip_length

        # Prevent >40% overlap
        if any(max(0.0, min(en, c["end"]) - max(st, c["start"])) > 0.4 * clip_length for c in candidates):
            continue

        seg_text = ""
        if transcript:
            seg_text = " ".join(
                s["text"] for s in transcript if s["end"] >= st and s["start"] <= en
            ).strip()

        if any(_text_similarity(seg_text, c["transcript_text"]) > 0.70 for c in candidates if seg_text):
            continue

        signal = float(win_scores[idx]) * 100.0
        ocr_note = scan_ocr_text_for_window(video_path, peak_t) if use_ocr else ""
        if ocr_note and any(kw in ocr_note.lower() for kw in p["ocr_keywords"]):
            signal = min(100.0, signal + p["ocr_bonus"])

        candidates.append(
            {
                "start": round(st, 2),
                "end": round(en, 2),
                "peak": round(peak_t, 2),
                "signal_score": round(signal, 1),
                "score": round(signal, 1),
                "transcript_text": seg_text,
                "ocr_text": ocr_note,
                "hook": "HIGHLIGHT MOMENT",
                "reason": "Audio + Visual peak",
            }
        )
        if len(candidates) >= max(max_clips * 2, 6):
            break

    # Optional LLM scoring + hook generation + head-to-head rerank
    if ai_backend != "none" and candidates:
        summary_lines = []
        for i, c in enumerate(candidates):
            summary_lines.append(
                f"[{i}] {c['start']}s-{c['end']}s | Signal={c['signal_score']} | OCR={c['ocr_text'] or 'none'} | Text={c['transcript_text'][:220] or '(no speech)'}"
            )
        prompt = (
            "You are a viral short-form video editor. "
            + p["llm_context"]
            + "Score these candidate moments (0-100) for TikTok/Reels/Shorts, "
            "write a punchy 2-5 word uppercase hook for each, and return JSON:\n"
            '{"items": [{"index": 0, "score": 88, "hook": "INSANE CLUTCH PLAY", "reason": "high energy"}]}\n\n'
            + "\n".join(summary_lines)
        )
        llm_res = _call_llm_json(prompt, backend=ai_backend, model=ai_model, api_key=api_key)
        if llm_res and isinstance(llm_res.get("items"), list):
            by_idx = {int(x["index"]): x for x in llm_res["items"] if "index" in x}
            for i, c in enumerate(candidates):
                if i in by_idx:
                    item = by_idx[i]
                    llm_score = float(item.get("score", c["signal_score"]))
                    c["score"] = round(0.55 * llm_score + 0.45 * c["signal_score"], 1)
                    if item.get("hook"):
                        c["hook"] = str(item["hook"]).strip()[:42].upper()
                    if item.get("reason"):
                        c["reason"] = str(item["reason"]).strip()[:120]

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:max_clips]


def find_best_moments_remote(
    *,
    duration: float,
    clip_length: float = 30.0,
    max_clips: int = 3,
    transcript: list[dict[str, Any]] | None = None,
    heatmap: list[dict[str, Any]] | None = None,
    audio_path: Path | None = None,
    ai_backend: str = "ollama",
    ai_model: str = "gemma3:4b",
    api_key: str = "",
) -> list[dict[str, Any]]:
    """
    Phase 1 remote moment finder (zero video download):
    Combines YouTube Most Replayed heatmap + transcript + optional low-bitrate audio peaks
    and scores candidate windows with the configured LLM (Ollama / OpenRouter / OpenAI).
    """
    audio = extract_audio_signals(audio_path) if (audio_path and audio_path.exists()) else {}
    n_secs = max(int(duration), max((len(v) for v in audio.values()), default=0))
    if n_secs <= 0 and transcript:
        n_secs = int(max(s["end"] for s in transcript))
    if n_secs <= 0:
        return [{"start": 0.0, "end": clip_length, "score": 50.0, "hook": "HIGHLIGHT MOMENT", "reason": "Default window"}]

    curve = np.zeros(n_secs, dtype=np.float32)
    if heatmap:
        for h_item in heatmap:
            st = max(0, int(float(h_item.get("start_time", 0))))
            en = min(n_secs, int(float(h_item.get("end_time", st + 1))))
            val = float(h_item.get("value", 0))
            if st < n_secs and en > st:
                curve[st:en] += 0.65 * val
    if audio:
        a_score = 0.4 * audio["loudness"][:n_secs] + 0.35 * audio["spike"][:n_secs] + 0.25 * audio["burst"][:n_secs]
        curve[: len(a_score)] += 0.45 * a_score

    # Fallback density from transcript if neither heatmap nor audio is present
    if float(curve.max()) <= 1e-6 and transcript:
        for s in transcript:
            st_i = max(0, int(s["start"]))
            en_i = min(n_secs, int(s["end"]) + 1)
            curve[st_i:en_i] += 0.35

    win = max(5, int(round(clip_length)))
    if n_secs <= win:
        return [{"start": 0.0, "end": float(n_secs), "score": 80.0, "hook": "FULL CLIP", "reason": "Video shorter than clip length"}]

    cs = np.concatenate([[0.0], np.cumsum(curve)])
    starts = np.arange(0, n_secs - win + 1, max(1, win // 4))
    win_scores = (cs[starts + win] - cs[starts]) / float(win)
    ranked_idx = np.argsort(-win_scores)

    candidates: list[dict[str, Any]] = []
    for idx in ranked_idx:
        st = float(starts[idx])
        en = float(st + clip_length)
        if any(max(0.0, min(en, c["end"]) - max(st, c["start"])) > 0.4 * clip_length for c in candidates):
            continue
        seg_text = ""
        if transcript:
            seg_text = " ".join(s["text"] for s in transcript if s["end"] >= st and s["start"] <= en).strip()
            for s in transcript:
                if abs(s["start"] - st) <= 4.0:
                    st = float(s["start"])
                    en = st + clip_length
                    break
        if any(_text_similarity(seg_text, c["transcript_text"]) > 0.70 for c in candidates if seg_text):
            continue
        candidates.append({
            "start": round(st, 2),
            "end": round(en, 2),
            "signal_score": round(float(win_scores[idx]) * 100.0, 1),
            "score": round(float(win_scores[idx]) * 100.0, 1),
            "transcript_text": seg_text,
            "hook": "HIGHLIGHT MOMENT",
            "reason": "Heatmap + Transcript peak",
        })
        if len(candidates) >= max(max_clips * 2, 8):
            break

    if ai_backend != "none" and candidates:
        summary_lines = [
            f"[{i}] {c['start']}s-{c['end']}s | Signal={c['signal_score']} | Text={c['transcript_text'][:240] or '(no speech)'}"
            for i, c in enumerate(candidates)
        ]
        prompt = (
            "You are a viral short-form video editor. Pick the strongest 20-60s segments for TikTok/Reels/Shorts, "
            "score each (0-100), write a punchy 2-5 word uppercase hook, and return JSON:\n"
            '{"items": [{"index": 0, "score": 88, "hook": "INSANE CLUTCH PLAY", "reason": "high replay + speech"}]}\n\n'
            + "\n".join(summary_lines)
        )
        llm_res = _call_llm_json(prompt, backend=ai_backend, model=ai_model, api_key=api_key)
        if llm_res and isinstance(llm_res.get("items"), list):
            by_idx = {int(x["index"]): x for x in llm_res["items"] if "index" in x}
            for i, c in enumerate(candidates):
                if i in by_idx:
                    item = by_idx[i]
                    llm_score = float(item.get("score", c["signal_score"]))
                    c["score"] = round(0.55 * llm_score + 0.45 * c["signal_score"], 1)
                    if item.get("hook"):
                        c["hook"] = str(item["hook"]).strip()[:42].upper()
                    if item.get("reason"):
                        c["reason"] = str(item["reason"]).strip()[:120]

    candidates.sort(key=lambda x: x["score"], reverse=True)
    return candidates[:max_clips]
