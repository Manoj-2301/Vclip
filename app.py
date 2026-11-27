from __future__ import annotations

import csv
import datetime
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import cv2
from flask import Flask, Response, flash, jsonify, redirect, render_template, request, send_from_directory, url_for

from engine.captions import build_ass_subtitles
from engine.facecam import detect_facecam_region, detect_head_in_box, verify_or_redetect_clip_cam
from engine.framing import LAYOUT_PRESETS, SAFE_ZONES
from engine.moments import find_best_moments, find_best_moments_remote
from engine.ops_logger import append_production_log, sync_experiments_and_learning
from engine.sources import download_audio_only, download_video, fetch_remote_signals, poll_youtube_rss
from engine.transcriber import transcribe_video

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("clip_studio")

BASE = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", str(BASE / "data" / ".ultralytics"))

# Load .env into os.environ without extra dependencies
_ENV_FILE = BASE / ".env"
if _ENV_FILE.exists():
    for _line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
UPLOADS, RENDERS, DATA, PROOF = [BASE / x for x in ("uploads", "renders", "data", "proof")]
for p in (UPLOADS, RENDERS, DATA, PROOF):
    p.mkdir(exist_ok=True)

SETTINGS_FILE = DATA / "settings.json"
DEFAULT_SETTINGS = {
    "output_dir": "renders",
    "analysis_height": 720,
    "default_quality": "1080p",
}


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            return {**DEFAULT_SETTINGS, **data}
        except Exception as exc:
            logger.warning("Failed to read settings.json: %s", exc)
    return dict(DEFAULT_SETTINGS)


def get_output_dir() -> Path:
    cfg = load_settings()
    raw = str(cfg.get("output_dir") or "renders").strip()
    out = Path(raw) if Path(raw).is_absolute() else (BASE / raw)
    out.mkdir(parents=True, exist_ok=True)
    return out


app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.secret_key = os.getenv("FLASK_SECRET", "local-dev-only-change-me")
JOBS: dict[str, dict] = {}
CANCELLED_JOBS: set[str] = set()
CSV = DATA / "scoreboard.csv"
FIELDS = [
    "post_id", "date", "platform", "streamer", "hook", "length_seconds",
    "plays", "likes", "shares", "comments", "saves", "post_url", "status", "notes",
]
if not CSV.exists():
    with CSV.open("w", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writeheader()


def read_rows():
    with CSV.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def parse_time(ts_str: str) -> float:
    if not ts_str:
        return 0.0
    ts_str = str(ts_str).strip()
    parts = ts_str.split(":")
    try:
        if len(parts) == 1:
            return max(0.0, float(parts[0]))
        if len(parts) == 2:
            return max(0.0, float(parts[0]) * 60 + float(parts[1]))
        if len(parts) == 3:
            return max(0.0, float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2]))
    except ValueError:
        pass
    return 0.0


def probe_video_meta(src_path: Path) -> dict:
    """Probe video dimensions, duration, and FPS safely via ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=width,height,r_frame_rate,codec_type",
            "-of", "json", str(src_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        duration = float(data.get("format", {}).get("duration") or 0.0)
        w, h, fps = 1920, 1080, 30.0
        for s in data.get("streams", []):
            if s.get("codec_type") == "video":
                w = int(s.get("width") or 1920)
                h = int(s.get("height") or 1080)
                rfr = str(s.get("r_frame_rate") or "30/1")
                if "/" in rfr:
                    num, den = rfr.split("/", 1)
                    if float(den) > 0:
                        fps = round(float(num) / float(den), 2)
                break
        return {"width": w, "height": h, "duration": duration, "fps": fps}
    except Exception as exc:
        logger.warning("ffprobe failed for %s: %s", src_path, exc)
        return {"width": 1920, "height": 1080, "duration": 0.0, "fps": 30.0}


def probe_video_dims(src_path: Path) -> tuple[int, int]:
    meta = probe_video_meta(src_path)
    return meta["width"], meta["height"]


@app.get("/")
def home():
    rows = read_rows()
    totals = {}
    for platform in ("Instagram", "TikTok"):
        subset = [r for r in rows if r.get("platform") == platform]
        totals[platform] = {
            "posts": len(subset),
            "views": sum(int(r.get("plays") or 0) for r in subset),
            "shares": sum(int(r.get("shares") or 0) for r in subset),
        }
    clips = sorted(rows, key=lambda r: int(r.get("plays") or 0), reverse=True)[:10]
    return render_template("index.html", totals=totals, clips=clips, rows=rows[-12:][::-1])


@app.post("/scan-rss")
def scan_rss():
    channel = (request.form.get("channel") or (request.json or {}).get("channel", "")).strip()
    if not channel:
        return jsonify({"ok": False, "error": "Enter a YouTube @handle, channel URL, or UC... ID."}), 400
    try:
        data = poll_youtube_rss(channel, limit=12)
        return jsonify({"ok": True, **data})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.get("/job-status/<job_id>")
def job_status(job_id):
    job = JOBS.get(job_id)
    if not job:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    return jsonify({"ok": True, **job})


def _parse_rect(raw: str, fallback: list[int]) -> list[int]:
    if not raw:
        return fallback
    try:
        vals = [int(float(x.strip())) for x in raw.split(",")]
        if len(vals) == 4 and vals[2] >= 2 and vals[3] >= 2 and min(vals) >= 0:
            return vals
    except Exception:
        pass
    return fallback


def _process_upload_job(job_id: str | None, params: dict, local_file_path: Path | None) -> None:
    started_at = time.time()

    def _is_cancelled() -> bool:
        return bool(job_id and job_id in CANCELLED_JOBS)

    def _upd(stage: str, percent: int, message: str, *, done: bool = False, error: str | None = None, redirect_url: str = "", rendered_clips: list | None = None) -> None:
        if job_id and job_id in JOBS:
            if _is_cancelled() and stage != "cancelled":
                return
            elapsed = time.time() - started_at
            eta = int(elapsed * (100 - percent) / max(1, percent)) if (0 < percent < 100 and not done) else 0
            payload: dict = {
                "stage": stage,
                "percent": percent,
                "message": message,
                "eta_seconds": eta,
                "done": done,
                "error": error,
                "redirect_url": redirect_url,
            }
            if rendered_clips is not None:
                payload["rendered_clips"] = rendered_clips
            JOBS[job_id].update(payload)

    try:
        url = params["url"]
        imported_filename = params.get("imported_filename", "")
        duration_sec = params["duration_sec"]
        moment_mode = params["moment_mode"]
        start_raw = params["start_raw"]
        max_clips = params["max_clips"]
        hook_text = params["hook_text"]
        credit_text = params["credit_text"]
        quality = params["quality"]
        cookies_file = params["cookies_file"]
        cookies_browser = params["cookies_browser"]
        proxy = params["proxy"]
        geo_bypass = params["geo_bypass"]
        layout = params["layout"]
        track_target = params["track_target"]
        safe_zone = params["safe_zone"]
        ai_backend = params["ai_backend"]
        ai_model = params["ai_model"]
        api_key = params["api_key"]
        use_ocr = params["use_ocr"]
        content_type = params.get("content_type", "default")
        enable_captions = params["enable_captions"]
        caption_pos = params["caption_pos"]
        highlight_words = params["highlight_words"]
        second_speaker = params["second_speaker"]
        whisper_model = params["whisper_model"]
        audio_cfg = params["audio_cfg"]
        facecam_cfg = params["facecam_cfg"]
        gameplay_cfg = params["gameplay_cfg"]
        file_id = params["file_id"]

        heatmap = []
        used_section = False
        fast_remote = bool(params.get("fast_remote")) and bool(url) and not imported_filename and moment_mode == "auto"

        if fast_remote:
            # Phase 1: Find moments without downloading the full video
            _upd("remote_signals", 15, "Fetching YouTube heatmap & transcript (few KB)...")
            remote = fetch_remote_signals(
                url,
                cookies_file=cookies_file,
                cookies_browser=cookies_browser,
                proxy=proxy,
                geo_bypass=geo_bypass,
            )
            heatmap = remote.get("heatmap") or []
            transcript = remote.get("transcript") or []
            if remote.get("channel") and credit_text == "@creator":
                credit_text = f"@{remote['channel']}"

            audio_tmp: Path | None = None
            try:
                if params.get("fast_remote_audio") or not transcript:
                    _upd("remote_audio", 35, "Downloading low-bitrate audio only for peak/speech analysis...")
                    audio_tmp = download_audio_only(
                        url,
                        UPLOADS,
                        file_id,
                        cookies_file=cookies_file,
                        cookies_browser=cookies_browser,
                        proxy=proxy,
                        geo_bypass=geo_bypass,
                    )
                    if not transcript and enable_captions:
                        _upd("transcribe", 50, f"Transcribing audio with faster-whisper ({whisper_model})...")
                        try:
                            transcript = transcribe_video(audio_tmp, DATA, model_size=whisper_model)
                        except Exception as exc:
                            logger.warning("Remote audio transcription skipped/failed: %s", exc)
                            transcript = []

                _upd("moments", 65, f"Scoring heatmap + transcript with {ai_backend}...")
                moments = find_best_moments_remote(
                    duration=remote.get("duration") or 0.0,
                    clip_length=duration_sec,
                    max_clips=max_clips,
                    transcript=transcript,
                    heatmap=heatmap,
                    audio_path=audio_tmp,
                    ai_backend=ai_backend,
                    ai_model=ai_model,
                    api_key=api_key,
                )
            finally:
                if audio_tmp is not None:
                    audio_tmp.unlink(missing_ok=True)

            if _is_cancelled():
                _upd("cancelled", 100, "Generation cancelled by user.", done=True, error="Generation cancelled by user.")
                return

            generated_specs: list[dict] = []
            # Phase 2: Download ONLY the selected clip time range(s)
            _upd("download_clips", 75, f"Downloading {len(moments)} selected clip range(s) only...")
            manual_fc_raw = facecam_cfg.get("manual_rect", "")
            for idx, m in enumerate(moments, start=1):
                if _is_cancelled():
                    _upd("cancelled", 100, "Generation cancelled by user.", done=True, error="Generation cancelled by user.")
                    return
                st = float(m["start"])
                en = float(m["end"])
                clip_tag = f"{file_id}_c{idx}" if len(moments) > 1 else file_id
                dl_clip = download_video(
                    url,
                    UPLOADS,
                    clip_tag,
                    quality=quality,
                    start_sec=st,
                    duration_sec=max(5.0, en - st),
                    cookies_file=cookies_file,
                    cookies_browser=cookies_browser,
                    proxy=proxy,
                    geo_bypass=geo_bypass,
                )
                clip_path = Path(dl_clip["path"])
                w, h = probe_video_dims(clip_path)
                fc_w, fc_h = min(w, 1280), int(min(h, 720) * 0.5)
                default_fc = [int((w - fc_w) / 2), 0, fc_w, fc_h]
                if manual_fc_raw:
                    clip_fc_rect = _parse_rect(manual_fc_raw, default_fc)
                    game_rect = [0, 0, w, h]
                elif facecam_cfg.get("enabled", True) and facecam_cfg.get("auto_detect", True):
                    cfg = load_settings()
                    fc_res = detect_facecam_region(clip_path, sample_count=6, analysis_height=int(cfg.get("analysis_height", 480)))
                    if fc_res.get("detected") and fc_res.get("rect"):
                        clip_fc_rect = fc_res["rect"]
                        game_rect = [0, 0, w, h]
                    else:
                        clip_fc_rect = default_fc
                        game_rect = [0, fc_h, w, h - fc_h]
                else:
                    clip_fc_rect = default_fc
                    game_rect = [0, fc_h, w, h - fc_h]

                head_box = detect_head_in_box(clip_path, clip_fc_rect) if facecam_cfg.get("enabled", True) else None
                local_dur = max(5.0, en - st)
                ass_rel = ""
                if enable_captions and not transcript:
                    # Fallback: transcribe just the 30s downloaded clip (tiny RAM & ~2s)
                    try:
                        local_tx = transcribe_video(clip_path, DATA, model_size=whisper_model)
                        if local_tx:
                            ass_path = DATA / f"{clip_tag}.ass"
                            build_ass_subtitles(
                                local_tx,
                                ass_path,
                                clip_start=0.0,
                                clip_end=local_dur,
                                position=caption_pos,
                                highlight_words=highlight_words,
                                second_speaker=second_speaker,
                            )
                            ass_rel = f"data/{ass_path.name}"
                    except Exception as exc:
                        logger.warning("Clip transcription fallback failed: %s", exc)
                elif enable_captions and transcript:
                    # Shift transcript timestamps to local 0..local_dur for the cut clip
                    local_tx = [
                        {
                            "start": max(0.0, s["start"] - st),
                            "end": max(0.0, s["end"] - st),
                            "text": s["text"],
                            "words": [
                                {**wd, "start": max(0.0, wd["start"] - st), "end": max(0.0, wd["end"] - st)}
                                for wd in s.get("words", [])
                            ],
                        }
                        for s in transcript
                        if s["end"] >= st and s["start"] <= en
                    ]
                    if local_tx:
                        ass_path = DATA / f"{clip_tag}.ass"
                        build_ass_subtitles(
                            local_tx,
                            ass_path,
                            clip_start=0.0,
                            clip_end=local_dur,
                            position=caption_pos,
                            highlight_words=highlight_words,
                            second_speaker=second_speaker,
                        )
                        ass_rel = f"data/{ass_path.name}"

                teaser_dur = 3.0 if local_dur > 3.0 else 0.0
                teaser_cfg = {"start": 0.0, "end": teaser_dur} if teaser_dur > 0 else {"start": 0, "end": 0}
                spec = {
                    "src": f"uploads/{clip_path.name}",
                    "out": f"clip_{clip_tag}.mp4",
                    "credit": credit_text,
                    "layout": layout if facecam_cfg.get("enabled", True) else "blurred",
                    "track_target": track_target,
                    "safe_zone": safe_zone,
                    "facecam": clip_fc_rect,
                    "head": list(head_box) if head_box else None,
                    "game": game_rect,
                    "facecam_settings": facecam_cfg,
                    "gameplay_settings": gameplay_cfg,
                    "teaser": teaser_cfg,
                    "teaser_text": hook_text or m.get("hook", ""),
                    "keep": [[teaser_dur, local_dur]],
                    "ass_subtitles": ass_rel,
                    "subtitles": "",
                    "audio": audio_cfg,
                    "volume": audio_cfg["volume"],
                    "moment_meta": {
                        "score": m.get("score"),
                        "reason": f"{m.get('reason', '')} (Fast Remote {st:.0f}s-{en:.0f}s)".strip(),
                    },
                }
                spec_path = DATA / f"{clip_tag}.json"
                spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
                generated_specs.append({"spec_path": spec_path, "spec": spec})

            if params.get("auto_render"):
                rendered_clips = []
                for idx, item in enumerate(generated_specs, start=1):
                    if _is_cancelled():
                        _upd("cancelled", 100, "Generation cancelled by user.", done=True, error="Generation cancelled by user.")
                        return
                    pct = 85 + int((idx - 1) * 14 / max(1, len(generated_specs)))
                    _upd("rendering", pct, f"Rendering clip {idx}/{len(generated_specs)} to 1080×1920 MP4...")
                    res = subprocess.run(
                        [sys.executable, str(BASE / "clip.py"), str(item["spec_path"])],
                        cwd=BASE,
                        capture_output=True,
                        text=True,
                        timeout=900,
                    )
                    if res.returncode != 0:
                        raise RuntimeError("Render failed: " + (res.stderr[-1200:] or res.stdout[-1200:]))
                    out_name = item["spec"]["out"]
                    rendered_clips.append({
                        "spec_name": item["spec_path"].name,
                        "out_name": out_name,
                        "video_url": f"/renders/{out_name}",
                        "hook": item["spec"].get("teaser_text", ""),
                        "score": (item["spec"].get("moment_meta") or {}).get("score"),
                    })
                _upd("done", 100, f"Rendered {len(rendered_clips)} MP4 clip(s)!", done=True, rendered_clips=rendered_clips)
                return

            _upd("done", 100, f"Done! Generated {len(moments)} clip spec(s) via Fast Remote Mode.", done=True, redirect_url="/specs")
            return

        if imported_filename and (UPLOADS / imported_filename).exists():
            video_file_name = imported_filename
        elif url:
            _upd("download", 15, f"Downloading video ({quality}) via yt-dlp...")
            manual_start = parse_time(start_raw) if (moment_mode == "manual" and start_raw) else None
            dl_info = download_video(
                url,
                UPLOADS,
                file_id,
                quality=quality,
                start_sec=manual_start,
                duration_sec=duration_sec if manual_start is not None else None,
                cookies_file=cookies_file,
                cookies_browser=cookies_browser,
                proxy=proxy,
                geo_bypass=geo_bypass,
            )
            video_file_name = dl_info["filename"]
            heatmap = dl_info.get("heatmap") or []
            if dl_info.get("channel") and credit_text == "@creator":
                credit_text = f"@{dl_info['channel']}"
            used_section = bool(dl_info.get("used_section"))
        else:
            assert local_file_path is not None
            video_file_name = local_file_path.name

        if _is_cancelled():
            _upd("cancelled", 100, "Job cancelled by user.", done=True, error="Cancelled by user")
            return

        src_full_path = UPLOADS / video_file_name
        _upd("probe", 30, "Reading video dimensions & detecting facecam...")
        w, h = probe_video_dims(src_full_path)

        fc_w, fc_h = min(w, 1280), int(min(h, 720) * 0.5)
        default_fc = [int((w - fc_w) / 2), 0, fc_w, fc_h]
        manual_fc_raw = facecam_cfg.get("manual_rect", "")
        if manual_fc_raw:
            facecam_rect = _parse_rect(manual_fc_raw, default_fc)
            game_rect = [0, 0, w, h]
        elif facecam_cfg.get("enabled", True) and facecam_cfg.get("auto_detect", True):
            cfg = load_settings()
            fc_res = detect_facecam_region(src_full_path, analysis_height=int(cfg.get("analysis_height", 480)))
            if fc_res.get("detected") and fc_res.get("rect"):
                facecam_rect = fc_res["rect"]
                game_rect = [0, 0, w, h]
            else:
                facecam_rect = default_fc
                game_rect = [0, fc_h, w, h - fc_h]
        else:
            facecam_rect = default_fc
            game_rect = [0, fc_h, w, h - fc_h]

        transcript = []
        if enable_captions or moment_mode == "auto":
            _upd("transcribe", 45, f"Transcribing audio with faster-whisper ({whisper_model})...")
            try:
                transcript = transcribe_video(src_full_path, DATA, model_size=whisper_model)
            except Exception as exc:
                logger.warning("Transcription skipped/failed: %s", exc)
                transcript = []

        if _is_cancelled():
            _upd("cancelled", 100, "Job cancelled by user.", done=True, error="Cancelled by user")
            return

        if moment_mode == "auto":
            _upd("moments", 72, f"Analyzing audio + visual + expression signals ({ai_backend})...")
            moments = find_best_moments(
                src_full_path,
                clip_length=duration_sec,
                max_clips=max_clips,
                transcript=transcript,
                heatmap=heatmap,
                ai_backend=ai_backend,
                ai_model=ai_model,
                api_key=api_key,
                use_ocr=use_ocr,
                facecam_rect=facecam_rect if facecam_cfg.get("enabled", True) else None,
                content_type=content_type,
            )
        else:
            st = 0.0 if used_section else parse_time(start_raw or "0")
            moments = [
                {
                    "start": st,
                    "end": st + duration_sec,
                    "score": 100.0,
                    "hook": hook_text or "BEST MOMENT",
                    "reason": "Manual timestamp",
                }
            ]

        if _is_cancelled():
            _upd("cancelled", 100, "Job cancelled by user.", done=True, error="Cancelled by user")
            return

        _upd("specs", 82, f"Writing {len(moments)} clip spec(s) & ASS captions...")
        generated_specs: list[dict] = []
        for idx, m in enumerate(moments, start=1):
            st = float(m["start"])
            en = float(m["end"])
            clip_tag = f"{file_id}_c{idx}" if len(moments) > 1 else file_id

            ass_rel = ""
            if enable_captions and transcript:
                ass_path = DATA / f"{clip_tag}.ass"
                build_ass_subtitles(
                    transcript,
                    ass_path,
                    clip_start=st,
                    clip_end=en,
                    position=caption_pos,
                    highlight_words=highlight_words,
                    second_speaker=second_speaker,
                )
                ass_rel = f"data/{ass_path.name}"

            clip_fc_rect = facecam_rect
            if facecam_cfg.get("enabled", True) and not manual_fc_raw:
                clip_fc_rect = verify_or_redetect_clip_cam(src_full_path, facecam_rect, st, en) or facecam_rect
            head_box = detect_head_in_box(src_full_path, clip_fc_rect, start_sec=st, end_sec=en) if facecam_cfg.get("enabled", True) else None

            clip_out_name = f"clip_{clip_tag}.mp4"
            teaser_dur = 3.0 if (en - st) > 3.0 else 0.0
            teaser_cfg = {"start": st, "end": st + teaser_dur} if teaser_dur > 0 else {"start": 0, "end": 0}
            keep_start = st + teaser_dur
            spec = {
                "src": f"uploads/{video_file_name}",
                "out": clip_out_name,
                "credit": credit_text,
                "layout": layout if facecam_cfg.get("enabled", True) else "blurred",
                "track_target": track_target,
                "safe_zone": safe_zone,
                "facecam": clip_fc_rect,
                "head": list(head_box) if head_box else None,
                "game": game_rect,
                "facecam_settings": facecam_cfg,
                "gameplay_settings": gameplay_cfg,
                "teaser": teaser_cfg,
                "teaser_text": hook_text or m.get("hook", ""),
                "keep": [[keep_start, en]],
                "ass_subtitles": ass_rel,
                "subtitles": "",
                "audio": audio_cfg,
                "volume": audio_cfg["volume"],
                "moment_meta": {
                    "score": m.get("score"),
                    "reason": m.get("reason"),
                },
            }
            spec_path = DATA / f"{clip_tag}.json"
            spec_path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            generated_specs.append({"spec_path": spec_path, "spec": spec})

        if params.get("auto_render"):
            rendered_clips = []
            for idx, item in enumerate(generated_specs, start=1):
                if _is_cancelled():
                    _upd("cancelled", 100, "Generation cancelled by user.", done=True, error="Generation cancelled by user.")
                    return
                pct = 86 + int((idx - 1) * 13 / max(1, len(generated_specs)))
                _upd("rendering", pct, f"Rendering clip {idx}/{len(generated_specs)} to 1080×1920 MP4...")
                res = subprocess.run(
                    [sys.executable, str(BASE / "clip.py"), str(item["spec_path"])],
                    cwd=BASE,
                    capture_output=True,
                    text=True,
                    timeout=900,
                )
                if res.returncode != 0:
                    raise RuntimeError("Render failed: " + (res.stderr[-1200:] or res.stdout[-1200:]))
                out_name = item["spec"]["out"]
                try:
                    append_production_log(BASE, item["spec"], out_name, source_url=url or "")
                except Exception:
                    pass
                rendered_clips.append({
                    "spec_name": item["spec_path"].name,
                    "out_name": out_name,
                    "video_url": f"/renders/{out_name}",
                    "hook": item["spec"].get("teaser_text", ""),
                    "score": (item["spec"].get("moment_meta") or {}).get("score"),
                })
            _upd("done", 100, f"Rendered {len(rendered_clips)} MP4 clip(s)!", done=True, rendered_clips=rendered_clips)
            return

        _upd("done", 100, f"Done! Generated {len(moments)} clip spec(s). Redirecting...", done=True, redirect_url="/specs")
    except Exception as exc:
        logger.exception("Upload pipeline failed")
        _upd("error", 100, str(exc), done=True, error=str(exc))


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if request.method == "POST":
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        url = request.form.get("url", "").strip()
        imported_filename = request.form.get("imported_filename", "").strip()
        file_id = uuid.uuid4().hex[:12]
        local_file_path: Path | None = None

        if imported_filename and (UPLOADS / imported_filename).exists():
            local_file_path = UPLOADS / imported_filename
            file_id = Path(imported_filename).stem.split("_")[0][:12] or file_id
        elif not url:
            f = request.files.get("video")
            if not f or not f.filename:
                msg = "Provide a YouTube/Twitch/Kick URL or choose a local video file."
                if is_ajax:
                    return jsonify({"ok": False, "error": msg}), 400
                flash(msg, "error")
                return redirect(url_for("upload"))
            ext = Path(f.filename).suffix.lower()
            if ext not in (".mp4", ".mov", ".mkv", ".webm"):
                msg = "Supported formats: MP4, MOV, MKV, WEBM."
                if is_ajax:
                    return jsonify({"ok": False, "error": msg}), 400
                flash(msg, "error")
                return redirect(url_for("upload"))
            local_file_path = UPLOADS / f"{file_id}{ext}"
            f.save(local_file_path)

        params = {
            "url": url,
            "imported_filename": imported_filename,
            "file_id": file_id,
            "duration_sec": float(request.form.get("duration") or 30),
            "moment_mode": request.form.get("moment_mode", "auto"),
            "start_raw": request.form.get("start", "").strip(),
            "max_clips": max(1, min(5, int(request.form.get("max_clips") or 1))),
            "hook_text": request.form.get("hook", "").strip(),
            "credit_text": request.form.get("credit", "").strip() or "@creator",
            "quality": request.form.get("quality", "1080p"),
            "cookies_file": request.form.get("cookies_file", "").strip() or None,
            "cookies_browser": request.form.get("cookies_browser", "").strip() or None,
            "proxy": request.form.get("proxy", "").strip() or None,
            "geo_bypass": bool(request.form.get("geo_bypass")),
            "layout": request.form.get("layout", "split"),
            "track_target": request.form.get("track_target", "person"),
            "safe_zone": request.form.get("safe_zone", "all"),
            "ai_backend": request.form.get("ai_backend", "ollama"),
            "ai_model": request.form.get("ai_model", "gemma3:4b").strip(),
            "api_key": request.form.get("api_key", "").strip(),
            "use_ocr": bool(request.form.get("use_ocr")),
            "content_type": request.form.get("content_type", "default"),
            "fast_remote": bool(request.form.get("fast_remote")),
            "fast_remote_audio": bool(request.form.get("fast_remote_audio")),
            "auto_render": bool(request.form.get("auto_render")),
            "enable_captions": bool(request.form.get("enable_captions")),
            "caption_pos": request.form.get("caption_pos", "bottom"),
            "highlight_words": bool(request.form.get("highlight_words")),
            "second_speaker": bool(request.form.get("second_speaker")),
            "whisper_model": request.form.get("whisper_model", "base"),
            "facecam_cfg": {
                "enabled": bool(request.form.get("facecam_enabled")),
                "auto_detect": bool(request.form.get("facecam_auto")),
                "manual_rect": request.form.get("manual_facecam_rect", "").strip(),
                "ratio": float(request.form.get("facecam_ratio") or 0.28),
                "position": request.form.get("facecam_pos", "top"),
                "tracking_sensitivity": float(request.form.get("facecam_sensitivity") or 0.3),
                "rounded_corners": bool(request.form.get("facecam_rounded")),
                "border": bool(request.form.get("facecam_border")),
            },
            "gameplay_cfg": {
                "h_offset": float(request.form.get("gameplay_h_offset") or 0.0),
                "bg_blur": bool(request.form.get("gameplay_blur")),
                "scale": float(request.form.get("gameplay_scale") or 1.0),
                "mask_enabled": bool(request.form.get("gameplay_mask_enabled")),
                "mask_rect": request.form.get("manual_mask_rect", "").strip(),
            },
            "audio_cfg": {
                "volume": float(request.form.get("volume") or 1.0),
                "speed": float(request.form.get("speed") or 1.0),
                "mute_all": bool(request.form.get("mute_all")),
                "mute_ranges": request.form.get("mute_ranges", "").strip(),
                "fade_in": float(request.form.get("fade_in") or 0.0),
                "fade_out": float(request.form.get("fade_out") or 0.0),
                "loudnorm": bool(request.form.get("loudnorm")),
                "dub_text": request.form.get("dub_text", "").strip(),
                "dub_model": request.form.get("dub_model", "").strip(),
            },
        }

        if is_ajax:
            job_id = uuid.uuid4().hex[:12]
            JOBS[job_id] = {
                "stage": "starting",
                "percent": 10,
                "message": "Starting pipeline...",
                "done": False,
                "error": None,
                "redirect_url": "",
            }
            threading.Thread(
                target=_process_upload_job,
                args=(job_id, params, local_file_path),
                daemon=True,
            ).start()
            return jsonify({"ok": True, "job_id": job_id, "status_url": url_for("job_status", job_id=job_id)})

        # Synchronous fallback
        job_id = uuid.uuid4().hex[:12]
        JOBS[job_id] = {"stage": "starting", "percent": 10, "message": "Starting...", "done": False, "error": None, "redirect_url": ""}
        _process_upload_job(job_id, params, local_file_path)
        job = JOBS.pop(job_id, {})
        if job.get("error"):
            flash(f"Pipeline error: {job['error']}", "error")
            return redirect(url_for("upload"))
        flash("Generated clip spec(s). Review or render below.", "success")
        return redirect(url_for("specs"))

    return render_template("upload.html", layouts=LAYOUT_PRESETS, safe_zones=SAFE_ZONES)


@app.get("/specs")
def specs():
    items = sorted(DATA.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    spec_list = []
    for p in items:
        if p.name == "publisher_ledger.json" or p.name.endswith(".transcript.json"):
            continue
        try:
            content = p.read_text(encoding="utf-8")
            data = json.loads(content)
            if "src" not in data:
                continue
            out_file = data.get("out", "")
            rendered = (RENDERS / out_file).exists() if out_file else False
            spec_list.append({
                "name": p.name,
                "content": content,
                "rendered": rendered,
                "render_name": out_file,
                "layout": data.get("layout", "split"),
                "meta": data.get("moment_meta") or {},
            })
        except Exception:
            pass
    return render_template("specs.html", specs=spec_list)


@app.post("/render/<name>")
def render_clip(name):
    spec_path = DATA / name
    if not spec_path.exists() or spec_path.suffix != ".json":
        flash("Spec not found.", "error")
        return redirect(url_for("specs"))
    try:
        result = subprocess.run(
            [sys.executable, str(BASE / "clip.py"), str(spec_path)],
            cwd=BASE,
            capture_output=True,
            text=True,
            timeout=900,
        )
        if result.returncode != 0:
            flash("Render failed: " + (result.stderr[-1200:] or result.stdout[-1200:]), "error")
        else:
            flash("Render complete: " + result.stdout.strip(), "success")
    except subprocess.TimeoutExpired:
        flash("Render exceeded 15 minutes and was stopped.", "error")
    except Exception as e:
        flash(f"Could not render: {e}", "error")
    return redirect(url_for("specs"))


@app.get("/renders/<path:name>")
def rendered_file(name):
    return send_from_directory(RENDERS, name, as_attachment=False)


@app.route("/log", methods=["GET", "POST"])
def log_post():
    if request.method == "POST":
        row = {k: request.form.get(k, "") for k in FIELDS}
        row["post_id"] = row["post_id"] or uuid.uuid4().hex[:10]
        row["date"] = row["date"] or datetime.date.today().isoformat()
        with CSV.open("a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writerow(row)
        try:
            sync_experiments_and_learning(BASE, row)
        except Exception:
            pass
        flash("Scoreboard row saved.", "success")
        return redirect(url_for("home"))
    return render_template("log.html", fields=FIELDS)


@app.get("/health")
def health():
    ff = shutil.which("ffmpeg")
    return {"ok": True, "ffmpeg": bool(ff), "ffmpeg_path": ff, "time": datetime.datetime.now().isoformat()}


@app.route("/api/settings", methods=["GET", "POST"])
def api_settings():
    if request.method == "GET":
        return jsonify({"ok": True, "settings": load_settings()})
    data = request.get_json(silent=True) or {}
    cfg = load_settings()
    if "output_dir" in data and str(data["output_dir"]).strip():
        cfg["output_dir"] = str(data["output_dir"]).strip()
    if "analysis_height" in data:
        cfg["analysis_height"] = max(240, min(1080, int(data["analysis_height"])))
    if "default_quality" in data and str(data["default_quality"]).strip():
        cfg["default_quality"] = str(data["default_quality"]).strip()
    SETTINGS_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    get_output_dir()
    return jsonify({"ok": True, "settings": cfg})


@app.post("/api/open-output-folder")
def api_open_output_folder():
    out_dir = get_output_dir().resolve()
    try:
        if sys.platform == "win32":
            os.startfile(str(out_dir))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(out_dir)])
        else:
            subprocess.Popen(["xdg-open", str(out_dir)])
        return jsonify({"ok": True, "path": str(out_dir)})
    except Exception as exc:
        logger.warning("Failed to open output folder %s: %s", out_dir, exc)
        return jsonify({"ok": False, "error": str(exc), "path": str(out_dir)}), 500


@app.post("/api/cancel-job/<job_id>")
def api_cancel_job(job_id: str):
    if job_id not in JOBS:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    CANCELLED_JOBS.add(job_id)
    JOBS[job_id].update(
        stage="cancelled",
        percent=100,
        message="Generation cancelled by user.",
        done=True,
        error="Generation cancelled by user.",
    )
    return jsonify({"ok": True, "stage": "cancelled", "message": "Generation cancelled by user."})


@app.post("/api/import-source")
def api_import_source():
    """Import a local video or YouTube URL and return metadata for live preview."""
    url = request.form.get("url", "").strip()
    file_id = uuid.uuid4().hex[:12]
    try:
        if url:
            quality = request.form.get("quality", "1080p")
            cookies_file = request.form.get("cookies_file", "").strip() or None
            cookies_browser = request.form.get("cookies_browser", "").strip() or None
            proxy = request.form.get("proxy", "").strip() or None
            geo_bypass = bool(request.form.get("geo_bypass"))
            dl_info = download_video(
                url,
                UPLOADS,
                file_id,
                quality=quality,
                cookies_file=cookies_file,
                cookies_browser=cookies_browser,
                proxy=proxy,
                geo_bypass=geo_bypass,
            )
            filename = dl_info["filename"]
        else:
            f = request.files.get("video")
            if not f or not f.filename:
                return jsonify({"ok": False, "error": "Select a local video file or enter a URL."}), 400
            ext = Path(f.filename).suffix.lower()
            if ext not in (".mp4", ".mov", ".mkv", ".webm"):
                return jsonify({"ok": False, "error": "Supported formats: MP4, MOV, MKV, WEBM."}), 400
            filename = f"{file_id}{ext}"
            f.save(UPLOADS / filename)

        src_path = UPLOADS / filename
        meta = probe_video_meta(src_path)
        return jsonify({
            "ok": True,
            "file_id": file_id,
            "filename": filename,
            **meta,
        })
    except Exception as exc:
        logger.exception("Import source failed")
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.get("/api/frame/<filename>")
def api_frame(filename: str):
    """Return a single JPEG frame at ?t=seconds without loading the whole video into RAM."""
    safe_name = Path(filename).name
    src_path = UPLOADS / safe_name
    if not src_path.exists():
        return jsonify({"ok": False, "error": "Source video not found"}), 404

    t = max(0.0, float(request.args.get("t", 0.0) or 0.0))
    cap = cv2.VideoCapture(str(src_path))
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok or frame is None:
            return jsonify({"ok": False, "error": "Could not decode frame"}), 500
        h, w = frame.shape[:2]
        if w > 960:
            scale = 960.0 / w
            frame = cv2.resize(frame, (960, int(h * scale)), interpolation=cv2.INTER_AREA)
        ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok_enc:
            return jsonify({"ok": False, "error": "JPEG encode failed"}), 500
        return Response(buf.tobytes(), mimetype="image/jpeg")
    finally:
        cap.release()


@app.post("/api/detect-facecam")
def api_detect_facecam():
    """Automatically locate the streamer facecam region in an imported source video."""
    data = request.get_json(silent=True) or {}
    filename = Path(str(data.get("filename") or "")).name
    if not filename or not (UPLOADS / filename).exists():
        return jsonify({"ok": False, "warning": "Import a source video first before running facecam detection."}), 400
    cfg = load_settings()
    res = detect_facecam_region(
        UPLOADS / filename,
        analysis_height=int(cfg.get("analysis_height", 480)),
    )
    return jsonify(res)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
