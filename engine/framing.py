"""9:16 vertical framing, 11 Gaming/Reaction layouts, safe zones, and YOLOv8 tracking."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

CANVAS_W, CANVAS_H = 1080, 1920

SAFE_ZONES: dict[str, dict[str, int | str]] = {
    "tiktok": {"label": "TikTok", "top": 180, "bottom": 420, "left": 60, "right": 190},
    "reels": {"label": "Instagram Reels", "top": 245, "bottom": 400, "left": 60, "right": 205},
    "shorts": {"label": "YouTube Shorts", "top": 250, "bottom": 350, "left": 60, "right": 190},
    "all": {"label": "All three", "top": 250, "bottom": 420, "left": 60, "right": 205},
    "none": {"label": "None", "top": 0, "bottom": 0, "left": 0, "right": 0},
}

LAYOUT_PRESETS: dict[str, dict[str, Any]] = {
    "split": {"label": "Split (Cam Top 28% / Game Bottom 72%)", "type": "stack", "order": "cam_top", "ratio": 0.28},
    "basecam": {"label": "Basecam (Game Top / Cam Bottom)", "type": "stack", "order": "game_top", "ratio": 0.28},
    "half": {"label": "Half (50/50 Split)", "type": "stack", "order": "cam_top", "ratio": 0.50},
    "fullscreen": {"label": "Fullscreen (Center Crop)", "type": "full", "fit": "fill"},
    "blurred": {"label": "Blurred Background (16:9 Fit)", "type": "full", "fit": "blur"},
    "small_cam": {"label": "Small Facecam (Rect PiP)", "type": "pip", "shape": "rect", "pip_w": 0.42},
    "circle_cam": {"label": "Circle Facecam (Circle PiP)", "type": "pip", "shape": "circle", "pip_w": 0.36},
    "game_ui": {"label": "Game UI (Cam + Game + HUD)", "type": "stack", "order": "cam_top", "ratio": 0.33},
    "mosaic": {"label": "Mosaic (Cam + UI + Game)", "type": "stack", "order": "cam_top", "ratio": 0.30},
    "dual_cam": {"label": "Dual Facecam (2x PiP)", "type": "pip", "shape": "circle", "pip_w": 0.34, "dual": True},
    "duo_split": {"label": "Duo Split (2x Cam Top)", "type": "stack", "order": "cam_top", "ratio": 0.35, "dual": True},
    "track": {"label": "AI Subject Tracking (YOLOv8)", "type": "track"},
}


HEADROOM = 0.06
MAX_SHIFT = 0.30


def cam_crop_head_safe(
    box: list[int],
    head: tuple[float, float, float] | None,
    dest_w: int,
    dest_h: int,
    safe_zone_name: str = "all",
    *,
    is_top: bool = True,
) -> tuple[tuple[int, int, int, int], int]:
    """
    Head-safe facecam crop (clips-studio framing.py):
    Enforces 6% headroom and platform top-bar clearance. If the streamer sits
    too high in the webcam, returns a vertical `shift` (px) to push the image
    down and fill the gap above with a blur of itself.
    """
    bx, by, bw, bh = box
    aspect = dest_w / max(1, dest_h)
    if bw / max(1, bh) > aspect:
        ch = float(bh)
        cw = ch * aspect
    else:
        cw = float(bw)
        ch = cw / aspect
    if head is None:
        x = bx + (bw - cw) / 2.0
        y = by + (bh - ch) / 2.0
        return (max(0, int(x) // 2 * 2), max(0, int(y) // 2 * 2), max(2, int(cw) // 2 * 2), max(2, int(ch) // 2 * 2)), 0

    hx, top, chin = head
    scale = dest_h / max(1.0, ch)
    safe = SAFE_ZONES.get(safe_zone_name, SAFE_ZONES["all"])
    want_top = HEADROOM * dest_h
    if is_top:
        want_top = max(want_top, float(safe["top"]))
    want_top = min(want_top, dest_h - (chin - top + 2.0) * scale)
    x = max(float(bx), min(float(bx + bw) - cw, hx - cw / 2.0))
    y = max(float(by), min(float(by + bh) - ch, top - want_top / max(0.01, scale)))
    lands = (top - y) * scale
    shift = int(round(min(max(0.0, want_top - lands), MAX_SHIFT * dest_h))) if is_top else 0
    return (max(0, int(x) // 2 * 2), max(0, int(y) // 2 * 2), max(2, int(cw) // 2 * 2), max(2, int(ch) // 2 * 2)), shift


def build_static_layout_filter(
    layout: str,
    facecam: list[int],
    game: list[int],
    *,
    input_label: str = "0:v",
    fc_input_label: str | None = None,
    out_label: str = "vbase",
    facecam_settings: dict[str, Any] | None = None,
    gameplay_settings: dict[str, Any] | None = None,
    safe_zone: str = "all",
    head: tuple[float, float, float] | None = None,
) -> list[str]:
    """Return FFmpeg filtergraph stages producing a 1080x1920 stream named [out_label]."""
    preset = LAYOUT_PRESETS.get(layout, LAYOUT_PRESETS["split"])
    ptype = preset["type"]
    fx, fy, fw, fh = facecam
    gx, gy, gw, gh = game
    fc_cfg = facecam_settings or {}
    gm_cfg = gameplay_settings or {}

    if ptype == "full":
        if preset.get("fit") == "fill":
            return [
                f"[{input_label}]scale={CANVAS_W}:{CANVAS_H}:force_original_aspect_ratio=increase,"
                f"crop={CANVAS_W}:{CANVAS_H},setsar=1[{out_label}]"
            ]
        # Blurred background fit (no stretch)
        return [
            f"[{input_label}]split=2[_bg][_fg]",
            f"[_bg]scale={CANVAS_W}:{CANVAS_H}:force_original_aspect_ratio=increase,"
            f"crop={CANVAS_W}:{CANVAS_H},boxblur=25:5[_bg_blur]",
            f"[_fg]scale={CANVAS_W}:-2:force_original_aspect_ratio=decrease[_fg_scaled]",
            f"[_bg_blur][_fg_scaled]overlay=(W-w)/2:(H-h)/2,setsar=1[{out_label}]",
        ]

    if ptype == "pip":
        pip_w = int(CANVAS_W * float(preset.get("pip_w", 0.38)))
        pip_w -= pip_w % 2
        pip_h = int(pip_w * 0.75) if preset.get("shape") == "rect" else pip_w
        pip_h -= pip_h % 2
        filters = [
            f"[{input_label}]split=2[_gsrc][_csrc]",
            f"[_gsrc]crop={gw}:{gh}:{gx}:{gy},scale={CANVAS_W}:{CANVAS_H}:force_original_aspect_ratio=increase,"
            f"crop={CANVAS_W}:{CANVAS_H}[_gfill]",
            f"[_csrc]crop={fw}:{fh}:{fx}:{fy},scale={pip_w}:{pip_h}:force_original_aspect_ratio=increase,"
            f"crop={pip_w}:{pip_h}[_cpip]",
        ]
        if preset.get("shape") == "circle":
            r = pip_w // 2
            filters.append(
                f"[_cpip]format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
                f"a='if(lte(hypot(X-{r},Y-{r}),{r}),255,0)'[_cpip_masked]"
            )
            c_lbl = "_cpip_masked"
        else:
            c_lbl = "_cpip"
        filters.append(f"[_gfill][{c_lbl}]overlay=W-w-40:60,setsar=1[{out_label}]")
        return filters

    # Stack layouts (split, basecam, half, game_ui, mosaic, duo_split)
    raw_ratio = float(fc_cfg.get("ratio", preset.get("ratio", 0.28)))
    ratio = raw_ratio / 100.0 if raw_ratio > 1.0 else raw_ratio
    ratio = max(0.18, min(0.55, ratio))
    cam_h = int(CANVAS_H * ratio)
    cam_h -= cam_h % 2
    game_h = CANVAS_H - cam_h
    order = "game_top" if fc_cfg.get("position") == "bottom" else preset.get("order", "cam_top")
    is_top = order != "game_top"

    filters: list[str] = []
    if fc_input_label:
        filters.append(
            f"[{fc_input_label}]setpts=PTS-STARTPTS,fps=30,scale={CANVAS_W}:{cam_h}:force_original_aspect_ratio=increase,"
            f"crop={CANVAS_W}:{cam_h}[_fc_raw]"
        )
        filters.append(f"[{input_label}]null[_gmsrc]")
    else:
        (cx, cy, cw, ch), shift = cam_crop_head_safe(
            facecam, head, CANVAS_W, cam_h, safe_zone, is_top=is_top
        )
        filters.append(f"[{input_label}]split=2[_fcsrc][_gmsrc]")
        if shift > 8:
            filters.extend([
                f"[_fcsrc]crop={cw}:{ch}:{cx}:{cy},scale={CANVAS_W}:{cam_h}:flags=lanczos,split=2[_fcb][_fcf]",
                f"[_fcb]boxblur=20:5[_fcbg]",
                f"[_fcbg][_fcf]overlay=0:{shift}[_fc_raw]",
            ])
        else:
            filters.append(
                f"[_fcsrc]crop={cw}:{ch}:{cx}:{cy},scale={CANVAS_W}:{cam_h}:flags=lanczos[_fc_raw]"
            )

    # Optional facecam framing (rounded-style dark card pad + accent border, CPU/RAM safe)
    fc_lbl = "_fc_raw"
    if fc_cfg.get("rounded_corners"):
        pad = 12
        rw, rh = CANVAS_W - pad * 2, cam_h - pad * 2
        filters.append(
            f"[{fc_lbl}]scale={rw}:{rh}:force_original_aspect_ratio=increase,crop={rw}:{rh},"
            f"pad={CANVAS_W}:{cam_h}:{pad}:{pad}:#101114[_fc_pad]"
        )
        fc_lbl = "_fc_pad"
    if fc_cfg.get("border"):
        filters.append(f"[{fc_lbl}]drawbox=x=0:y=0:w=iw:h=ih:color=#D65353:t=6[_fc]")
    else:
        filters.append(f"[{fc_lbl}]null[_fc]")

    # Optional webcam masking inside gameplay (blur patch over mask_rect or facecam rect)
    gm_lbl = "_gmsrc"
    if gm_cfg.get("mask_enabled", False):
        m_raw = str(gm_cfg.get("mask_rect") or "").strip()
        m_rect = facecam
        if m_raw:
            try:
                parts = [int(float(v.strip())) for v in m_raw.split(",")]
                if len(parts) == 4 and parts[2] >= 4 and parts[3] >= 4:
                    m_rect = parts
            except Exception:
                pass
        mx, my, mw, mh = m_rect
        if mw >= 8 and mh >= 8:
            filters.extend([
                f"[{gm_lbl}]split=2[_gm_base][_gm_patch_src]",
                f"[_gm_patch_src]crop={mw}:{mh}:{mx}:{my},boxblur=22:5[_gm_patch]",
                f"[_gm_base][_gm_patch]overlay={mx}:{my}[_gm_masked]",
            ])
            gm_lbl = "_gm_masked"

    # Gameplay crop with configurable horizontal offset & scale (never stretches)
    h_offset = max(-100.0, min(100.0, float(gm_cfg.get("h_offset", 0.0)))) / 100.0
    gm_scale = max(1.0, min(1.6, float(gm_cfg.get("scale", 1.0))))
    if gm_cfg.get("bg_blur"):
        filters.extend([
            f"[{gm_lbl}]crop={gw}:{gh}:{gx}:{gy},split=2[_gm_bg][_gm_fg]",
            f"[_gm_bg]scale={CANVAS_W}:{game_h}:force_original_aspect_ratio=increase,"
            f"crop={CANVAS_W}:{game_h},boxblur=25:5[_gm_bg_b]",
            f"[_gm_fg]scale={int(CANVAS_W * gm_scale)}:-2:force_original_aspect_ratio=decrease[_gm_fg_s]",
            f"[_gm_bg_b][_gm_fg_s]overlay=(W-w)/2+{h_offset:.3f}*(W-w)/2:(H-h)/2[_gm]",
        ])
    else:
        scaled_w = int(CANVAS_W * gm_scale)
        scaled_w -= scaled_w % 2
        scaled_h = int(game_h * gm_scale)
        scaled_h -= scaled_h % 2
        offset_factor = 0.5 + 0.5 * h_offset
        crop_x_expr = f"(iw-{CANVAS_W})*{offset_factor:.4f}"
        filters.append(
            f"[{gm_lbl}]crop={gw}:{gh}:{gx}:{gy},"
            f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase,"
            f"crop={CANVAS_W}:{game_h}:{crop_x_expr}:(ih-{game_h})/2[_gm]"
        )

    if order == "game_top":
        filters.append(f"[_gm][_fc]vstack=inputs=2,setsar=1[{out_label}]")
    else:
        filters.append(f"[_fc][_gm]vstack=inputs=2,setsar=1[{out_label}]")
    return filters


def render_tracked_vertical(
    src_video: Path,
    out_video: Path,
    start_sec: float,
    duration_sec: float,
    *,
    target_mode: str = "person",  # "person" or "ball"
) -> Path:
    """Track active person (YOLOv8n-pose/YOLOv8n) or sports ball with HoldMove smoothing -> 1080x1920."""
    from ultralytics import YOLO

    model_name = "yolov8n-pose.pt" if target_mode == "person" else "yolov8n.pt"
    model = YOLO(model_name)
    target_cls = 0 if target_mode == "person" else 32  # COCO: 0=person, 32=sports ball

    cap = cv2.VideoCapture(str(src_video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    cap.set(cv2.CAP_PROP_POS_MSEC, start_sec * 1000.0)

    crop_w = min(src_w, max(2, int(round(src_h * 9.0 / 16.0))))
    crop_w -= crop_w % 2

    tmp_raw = out_video.with_suffix(".track_raw.mp4")
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(tmp_raw), fourcc, min(fps, 30.0), (CANVAS_W, CANVAS_H))

    max_frames = int(round(duration_sec * fps))
    cx = src_w / 2.0
    prev_thumb = None
    detect_every = max(1, int(round(fps / 6.0)))  # 6 Hz detection

    for idx in range(max_frames):
        ok, frame = cap.read()
        if not ok or frame is None:
            break

        thumb = cv2.cvtColor(cv2.resize(frame, (48, 27)), cv2.COLOR_BGR2GRAY).astype(np.float32)
        is_hard_cut = prev_thumb is not None and float(np.abs(thumb - prev_thumb).mean()) > 25.0
        prev_thumb = thumb

        if idx % detect_every == 0 or is_hard_cut:
            res = model.predict(frame, classes=[target_cls], verbose=False, imgsz=480)
            if res and len(res[0].boxes) > 0:
                boxes = res[0].boxes.xyxy.cpu().numpy()
                # Largest/most prominent subject
                areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
                best = boxes[int(np.argmax(areas))]
                target_cx = float((best[0] + best[2]) * 0.5)
                if is_hard_cut:
                    cx = target_cx  # Snap on camera cut
                elif abs(target_cx - cx) > src_w * 0.04:  # HoldMove deadband
                    cx = 0.72 * cx + 0.28 * target_cx

        x1 = int(max(0, min(src_w - crop_w, round(cx - crop_w / 2.0))))
        cropped = frame[:, x1 : x1 + crop_w]
        resized = cv2.resize(cropped, (CANVAS_W, CANVAS_H), interpolation=cv2.INTER_LINEAR)
        writer.write(resized)

    cap.release()
    writer.release()

    # Re-encode with original audio segment
    cmd = [
        "ffmpeg", "-y",
        "-i", str(tmp_raw),
        "-ss", f"{start_sec:.3f}", "-t", f"{duration_sec:.3f}", "-i", str(src_video),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-pix_fmt", "yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-threads", "2", "-x264-params", "rc-lookahead=10:threads=2:lookahead-threads=1",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        str(out_video),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if tmp_raw.exists():
        tmp_raw.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-2000:])
    return out_video
