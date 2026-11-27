"""Render a vertical 1080x1920 clip from a JSON spec using FFmpeg + Clips Studio engine."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_CONFIG_DIR", str(BASE / "data" / ".ultralytics"))

from engine.audio_tools import build_audio_filter, parse_mute_ranges, synthesize_piper_tts
from engine.facecam import track_facecam_segment
from engine.framing import CANVAS_H, CANVAS_W, LAYOUT_PRESETS, build_static_layout_filter, render_tracked_vertical


def run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-3000:])
    return p.stdout


def probe_duration(src: Path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(src)])
    return float(out.strip())


def esc(s: str) -> str:
    return (
        str(s)
        .replace("\\", "/")
        .replace(":", "\\:")
        .replace("'", "\u2019")
        .replace("%", "\\%")
        .replace(",", "\\,")
    )


def main(spec_file: str) -> None:
    spec = json.loads(Path(spec_file).read_text(encoding="utf-8"))
    src = (BASE / spec["src"]).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Source not found: {src}")

    duration = probe_duration(src)
    face = spec.get("facecam", [0, 0, 640, 360])
    game = spec.get("game", [0, 360, 640, 360])
    teaser = spec.get("teaser", {"start": 0, "end": 0})
    keep = spec.get("keep", [[0, min(16, duration)]])
    layout = spec.get("layout", "split")

    segments: list[tuple[float, float]] = []
    if float(teaser.get("end", 0)) > float(teaser.get("start", 0)):
        segments.append((float(teaser["start"]), float(teaser["end"])))
    segments += [(float(a), float(b)) for a, b in keep]
    segments = [(max(0.0, a), min(duration, b)) for a, b in segments if b > a and a < duration]
    if not segments:
        raise ValueError("No valid teaser/keep segments. Check source timestamps.")

    for label, rect in (("facecam", face), ("game", game)):
        if len(rect) != 4 or min(rect) < 0 or rect[2] < 2 or rect[3] < 2:
            raise ValueError(f"{label} must be [x,y,width,height] with positive dimensions.")

    settings_path = BASE / "data" / "settings.json"
    out_dir = BASE / "renders"
    if settings_path.exists():
        try:
            s_cfg = json.loads(settings_path.read_text(encoding="utf-8"))
            raw_out = str(s_cfg.get("output_dir") or "renders").strip()
            out_dir = Path(raw_out) if Path(raw_out).is_absolute() else (BASE / raw_out)
        except Exception:
            pass
    out = out_dir / spec.get("out", "render.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    total = sum(b - a for a, b in segments)

    # AI Subject Tracking mode (YOLOv8 + OpenCV HoldMove)
    if layout == "track":
        track_target = spec.get("track_target", "person")
        st0 = segments[0][0]
        render_tracked_vertical(src, out, st0, total, target_mode=track_target)
        print(out.name)
        return

    fc_cfg = spec.get("facecam_settings") or {}
    gm_cfg = spec.get("gameplay_settings") or {}
    preset_type = LAYOUT_PRESETS.get(layout, LAYOUT_PRESETS["split"])["type"]
    use_fc_track = (
        preset_type == "stack"
        and fc_cfg.get("enabled", True)
        and float(fc_cfg.get("tracking_sensitivity", 0.0)) > 0.05
    )

    extra_inputs: list[str] = []
    temp_files: list[Path] = []
    raw_ratio = float(fc_cfg.get("ratio", LAYOUT_PRESETS.get(layout, {}).get("ratio", 0.28)))
    ratio = raw_ratio / 100.0 if raw_ratio > 1.0 else raw_ratio
    cam_h = int(CANVAS_H * max(0.18, min(0.55, ratio)))
    cam_h -= cam_h % 2

    try:
        # Standard / Gaming / Reaction FFmpeg pipeline
        filters: list[str] = []
        concat_inputs: list[str] = []
        for i, (a, b) in enumerate(segments):
            filters.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[vs{i}]")
            fc_in_lbl = None
            if use_fc_track:
                fc_tmp = out.with_name(f"._fc_track_{out.stem}_{i}.mp4")
                track_facecam_segment(
                    src,
                    fc_tmp,
                    face,
                    a,
                    b,
                    CANVAS_W,
                    cam_h,
                    sensitivity=float(fc_cfg.get("tracking_sensitivity", 0.30)),
                )
                temp_files.append(fc_tmp)
                in_idx = 1 + len(temp_files) - 1
                extra_inputs.extend(["-i", str(fc_tmp)])
                fc_in_lbl = f"{in_idx}:v"

            filters.extend(
                build_static_layout_filter(
                    layout,
                    face,
                    game,
                    input_label=f"vs{i}",
                    fc_input_label=fc_in_lbl,
                    out_label=f"v{i}",
                    facecam_settings=fc_cfg,
                    gameplay_settings=gm_cfg,
                    safe_zone=spec.get("safe_zone", "all"),
                    head=tuple(spec["head"]) if spec.get("head") else None,
                )
            )
            filters.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]")
            concat_inputs.append(f"[v{i}][a{i}]")

        filters.append("".join(concat_inputs) + f"concat=n={len(segments)}:v=1:a=1[vc][ac]")
        vlabel = "vc"

        font_param = ""
        font_path = Path("C:/Windows/Fonts/arial.ttf")
        if font_path.exists():
            escaped_font = str(font_path).replace("\\", "/").replace(":", "\\:")
            font_param = f":fontfile='{escaped_font}'"

        hook = esc(spec.get("teaser_text", ""))
        credit = esc(spec.get("credit", ""))
        if hook:
            hook_end = min(4.0, segments[0][1] - segments[0][0])
            filters.append(
                f"[{vlabel}]drawtext=text='{hook}'{font_param}:fontcolor=white:fontsize=56:"
                f"borderw=4:bordercolor=black:x=(w-text_w)/2:y=190:enable='between(t,0,{hook_end:.2f})'[vhook]"
            )
            vlabel = "vhook"
        if credit:
            filters.append(
                f"[{vlabel}]drawtext=text='{credit}'{font_param}:fontcolor=white:fontsize=28:"
                f"borderw=3:bordercolor=black:x=40:y=h-120[vcred]"
            )
            vlabel = "vcred"

        # Burn ASS / SRT subtitles if present
        sub_file = spec.get("ass_subtitles") or spec.get("subtitles")
        if sub_file:
            sub_path = (BASE / sub_file).resolve()
            if sub_path.exists():
                sub_filter = "ass" if sub_path.suffix.lower() == ".ass" else "subtitles"
                filters.append(f"[{vlabel}]{sub_filter}='{esc(str(sub_path))}'[vsub]")
                vlabel = "vsub"

        # Subtle flash on teaser -> main transition (only when teaser exists)
        if len(segments) > 1:
            flash_at = segments[0][1] - segments[0][0]
            filters.append(
                f"[{vlabel}]drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:"
                f"enable='between(t,{flash_at:.3f},{flash_at + 0.10:.3f})'[vfinal]"
            )
        else:
            filters.append(f"[{vlabel}]null[vfinal]")

        # Audio chain
        audio_cfg = spec.get("audio") or {}
        af_chain = build_audio_filter(
            volume=float(spec.get("volume", audio_cfg.get("volume", 1.0))),
            mute_all=bool(audio_cfg.get("mute_all", False)),
            mute_ranges=parse_mute_ranges(audio_cfg.get("mute_ranges", "")),
            speed=float(audio_cfg.get("speed", 1.0)),
            fade_in=float(audio_cfg.get("fade_in", 0.0)),
            fade_out=float(audio_cfg.get("fade_out", 0.0)),
            total_duration=total,
            loudnorm=bool(audio_cfg.get("loudnorm", True)),
        )

        # Optional Piper TTS dubbing mix/replace
        dub_text = (audio_cfg.get("dub_text") or "").strip()
        dub_model = audio_cfg.get("dub_model")
        if dub_text and dub_model:
            dub_wav = out.with_suffix(".dub.wav")
            if synthesize_piper_tts(dub_text, dub_wav, Path(dub_model)):
                dub_idx = 1 + len(extra_inputs) // 2
                extra_inputs.extend(["-i", str(dub_wav)])
                filters.append(f"[ac]{af_chain}[abase]")
                filters.append(f"[abase][{dub_idx}:a]amix=inputs=2:duration=first:dropout_transition=2[afinal]")
            else:
                filters.append(f"[ac]{af_chain}[afinal]")
        else:
            filters.append(f"[ac]{af_chain}[afinal]")

        graph = ";".join(filters)
        cmd = [
            "ffmpeg", "-y", "-i", str(src), *extra_inputs,
            "-filter_complex", graph, "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total:.3f}", "-r", "30", "-s", "1080x1920",
            "-pix_fmt", "yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-threads", "2", "-x264-params", "rc-lookahead=10:threads=2:lookahead-threads=1",
            "-c:a", "aac", "-b:a", "192k", "-max_muxing_queue_size", "1024",
            "-movflags", "+faststart", str(out),
        ]
        run(cmd)
        print(out.name)
    finally:
        for tmp in temp_files:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python clip.py data/your_spec.json")
    main(sys.argv[1])
