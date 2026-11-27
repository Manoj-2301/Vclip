"""CPU-friendly automatic streamer facecam detection, tracking, and expression estimation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger("clip_studio.facecam")

_CASCADE_FRONTAL = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
_CASCADE_ALT = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_alt2.xml")

# Clips-studio aligned constants
MIN_CONFIDENCE = 0.40
MIN_PRESENCE = 0.50
OVERLAY_MAX_AREA = 0.35
OVERLAY_SPREAD = 0.35
SNAP_SEARCH = 0.08
SNAP_STRENGTH = 3.0
SNAP_FLOOR = 6.0
SNAP_INSET = 0.004
SNAP_BACK = 0.006
STILLS_WIDTH = 960
SAME_CAM_IOU = 0.50

_POSE_MODEL: Any = None
_POSE_LOAD_FAILED = False


def _get_pose_model():
    """Lazy-load yolov8n-pose.pt once per process; return None if unavailable."""
    global _POSE_MODEL, _POSE_LOAD_FAILED
    if _POSE_LOAD_FAILED:
        return None
    if _POSE_MODEL is not None:
        return _POSE_MODEL
    try:
        from ultralytics import YOLO

        _POSE_MODEL = YOLO("yolov8n-pose.pt")
        return _POSE_MODEL
    except Exception as exc:
        logger.info("YOLOv8-pose unavailable (%s); using OpenCV Haar fallback.", exc)
        _POSE_LOAD_FAILED = True
        return None


def _load_face_cascades() -> list[cv2.CascadeClassifier]:
    cascades = []
    for path in (_CASCADE_FRONTAL, _CASCADE_ALT):
        clf = cv2.CascadeClassifier(path)
        if not clf.empty():
            cascades.append(clf)
    return cascades


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax1 + aw, bx1 + bw), min(ay1 + ah, by1 + bh)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(1e-6, union)


def expand_face_to_webcam_rect(
    face_box: tuple[float, float, float, float],
    frame_w: int,
    frame_h: int,
    *,
    pad_x: float = 0.85,
    pad_top: float = 0.65,
    pad_bottom: float = 0.95,
) -> list[int]:
    """Expand a face bounding box into a stable webcam crop preserving forehead & chin."""
    fx, fy, fw, fh = face_box
    x1 = max(0, int(round(fx - fw * pad_x)))
    y1 = max(0, int(round(fy - fh * pad_top)))
    x2 = min(frame_w, int(round(fx + fw * (1.0 + pad_x))))
    y2 = min(frame_h, int(round(fy + fh * (1.0 + pad_bottom))))

    w = max(64, x2 - x1)
    h = max(64, y2 - y1)
    w = min(frame_w - x1, w - (w % 2))
    h = min(frame_h - y1, h - (h % 2))
    return [int(x1), int(y1), max(2, int(w)), max(2, int(h))]


def _edge_bonus(cx_norm: float, cy_norm: float) -> float:
    """Give a mild prior to regions near screen edges/corners without assuming top-left."""
    dist_x = min(cx_norm, 1.0 - cx_norm)
    dist_y = min(cy_norm, 1.0 - cy_norm)
    if dist_x < 0.25 and dist_y < 0.28:
        return 1.0
    if dist_x < 0.28 or dist_y < 0.25:
        return 0.65
    return 0.2


def snap_to_webcam_border(
    box_px: tuple[float, float, float, float],
    stills_gray: list[np.ndarray],
    src_w: int,
    src_h: int,
) -> list[int]:
    """
    Grow/snap a detected streamer box outward to the webcam overlay's own border
    using the temporal median of greyscale stills (clips-studio snap_details).
    Insets slightly (SNAP_INSET) so border lines/adjacent chat don't bleed in.
    """
    x, y, w, h = box_px
    if not stills_gray:
        return [max(0, int(x)), max(0, int(y)), max(2, int(w) // 2 * 2), max(2, int(h) // 2 * 2)]

    med = np.median(np.stack(stills_gray).astype(np.float32), axis=0)
    fh, fw = med.shape
    gx = np.abs(np.diff(med, axis=1))
    gy = np.abs(np.diff(med, axis=0))

    x1 = round((x / src_w) * fw)
    x2 = round(((x + w) / src_w) * fw)
    y1 = round((y / src_h) * fh)
    y2 = round(((y + h) / src_h) * fh)

    out_x, out_y = max(2, round(SNAP_SEARCH * fw)), max(2, round(SNAP_SEARCH * fh))
    ix, iy = max(1, round(SNAP_INSET * fw)), max(1, round(SNAP_INSET * fh))
    bx, by = max(1, round(SNAP_BACK * fw)), max(1, round(SNAP_BACK * fh))

    rows = slice(max(0, y1), min(fh, y2))
    cols = slice(max(0, x1), min(fw, x2))
    if rows.stop <= rows.start or cols.stop <= cols.start:
        return [max(0, int(x)), max(0, int(y)), max(2, int(w) // 2 * 2), max(2, int(h) // 2 * 2)]

    col_line = np.percentile(gx[rows], 25, axis=0)
    row_line = np.percentile(gy[:, cols], 25, axis=1)

    def _edge(profile: np.ndarray, lo: int, hi: int, near: int) -> int | None:
        if hi - lo < 3:
            return None
        strong = []
        for c in range(lo, hi):
            left = profile[max(0, c - 7) : max(0, c - 1)]
            right = profile[c + 2 : c + 8]
            around = max(float(np.median(left)) if left.size else 0.0, float(np.median(right)) if right.size else 0.0)
            if profile[c] >= max(SNAP_FLOOR, SNAP_STRENGTH * around):
                strong.append(c)
        return min(strong, key=lambda c: abs(c - near)) if strong else None

    l_idx = _edge(col_line, max(0, x1 - out_x), min(len(col_line), x1 + bx), x1)
    r_idx = _edge(col_line, max(0, x2 - bx), min(len(col_line), x2 + out_x), x2)
    t_idx = _edge(row_line, max(0, y1 - out_y), min(len(row_line), y1 + by), y1)
    b_idx = _edge(row_line, max(0, y2 - by), min(len(row_line), y2 + out_y), y2)

    nx1 = ((l_idx + 1 + ix) / fw) * src_w if l_idx is not None else x
    nx2 = ((r_idx + 1 - ix) / fw) * src_w if r_idx is not None else (x + w)
    ny1 = ((t_idx + 1 + iy) / fh) * src_h if t_idx is not None else y
    ny2 = ((b_idx + 1 - iy) / fh) * src_h if b_idx is not None else (y + h)

    rx = max(0, int(nx1) // 2 * 2)
    ry = max(0, int(ny1) // 2 * 2)
    rw = max(2, min(src_w - rx, int(nx2 - rx) // 2 * 2))
    rh = max(2, min(src_h - ry, int(ny2 - ry) // 2 * 2))
    return [rx, ry, rw, rh]


def detect_head_in_box(
    video_path: Path,
    cam_rect: list[int],
    *,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> tuple[float, float, float] | None:
    """Return median (centre_x, top, chin) of the streamer's head in source px inside `cam_rect`."""
    cascades = _load_face_cascades()
    pose_model = _get_pose_model()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        dur = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / max(1.0, fps)
        t0 = max(0.0, start_sec)
        t1 = min(dur, end_sec) if (end_sec and end_sec > t0) else dur
        if t1 <= t0:
            t0, t1 = 0.0, max(1.0, dur)

        fx, fy, fw, fh = [int(v) for v in cam_rect]
        x1, y1 = max(0, fx), max(0, fy)
        x2, y2 = min(src_w, fx + fw), min(src_h, fy + fh)
        if x2 - x1 < 16 or y2 - y1 < 16:
            return None

        heads: list[tuple[float, float, float]] = []
        for ts in np.linspace(t0 + 0.2, max(t0 + 0.2, t1 - 0.2), num=5):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            roi = frame[y1:y2, x1:x2]
            if pose_model is not None:
                res = pose_model.predict(roi, conf=MIN_CONFIDENCE, verbose=False, imgsz=320)
                if res and len(res[0].keypoints) > 0:
                    kpts = res[0].keypoints.xy.cpu().numpy()[0]
                    face_pts = [pt for pt in kpts[:5] if pt[0] > 0 and pt[1] > 0]
                    if len(face_pts) >= 2:
                        arr = np.array(face_pts)
                        span = max(20.0, float(arr[:, 0].max() - arr[:, 0].min()) * 1.6)
                        cy = float(arr[:, 1].mean())
                        heads.append((x1 + float(arr[:, 0].mean()), max(float(y1), y1 + cy - span * 0.65), min(float(y2), y1 + cy + span * 0.75)))
                        continue
            if cascades:
                gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                faces = cascades[0].detectMultiScale(gray, 1.12, 4, minSize=(20, 20))
                if len(faces) > 0:
                    bx, by, bw, bh = max(faces, key=lambda b: b[2] * b[3])
                    heads.append((x1 + bx + bw * 0.5, float(y1 + by), float(y1 + by + bh)))
        if not heads:
            return None
        med = np.median(np.array(heads), axis=0)
        return (float(med[0]), float(med[1]), float(med[2]))
    finally:
        cap.release()


def verify_or_redetect_clip_cam(
    video_path: Path,
    cam_rect: list[int],
    start_sec: float,
    end_sec: float,
    *,
    analysis_height: int = 480,
) -> list[int] | None:
    """
    Per-clip verification: check if the streamer is still at `cam_rect` during [start_sec, end_sec].
    If not present, run detection inside this clip in case the webcam moved mid-stream.
    """
    cascades = _load_face_cascades()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return cam_rect
    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        fx, fy, fw, fh = [int(v) for v in cam_rect]
        x1, y1 = max(0, fx), max(0, fy)
        x2, y2 = min(src_w, fx + fw), min(src_h, fy + fh)
        hits, checks = 0, 0
        for ts in np.linspace(start_sec + 0.3, max(start_sec + 0.3, end_sec - 0.3), num=4):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            checks += 1
            roi = frame[y1:y2, x1:x2]
            if roi.size > 0 and cascades:
                gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
                if len(cascades[0].detectMultiScale(gray, 1.15, 4, minSize=(20, 20))) > 0:
                    hits += 1
        if checks == 0 or hits >= 1:
            return cam_rect
    finally:
        cap.release()

    # Streamer not at expected cam_rect in this clip — check if webcam moved
    moved = detect_facecam_region(
        video_path,
        sample_count=6,
        analysis_height=analysis_height,
        start_sec=start_sec,
        end_sec=end_sec,
    )
    return moved["rect"] if moved.get("detected") and moved.get("rect") else cam_rect


def detect_facecam_region(
    video_path: Path,
    *,
    sample_count: int = 14,
    analysis_height: int = 480,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> dict[str, Any]:
    """
    Sample frames across the video and cluster face detections to locate the streamer's webcam.
    Distinguishes a persistent webcam overlay from transient in-game characters via temporal
    presence, position stability, and webcam-scale heuristics.
    """
    cascades = _load_face_cascades()
    if not cascades:
        return {
            "ok": False,
            "detected": False,
            "confidence": 0.0,
            "rect": None,
            "warning": "OpenCV Haar cascades not available; use Manual Facecam Selection.",
        }

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return {
            "ok": False,
            "detected": False,
            "confidence": 0.0,
            "rect": None,
            "warning": "Could not open video file for facecam detection.",
        }

    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = total_frames / max(1.0, fps)

        t0 = max(0.0, float(start_sec))
        t1 = min(duration, float(end_sec)) if (end_sec and end_sec > t0) else duration
        if t1 <= t0:
            t0, t1 = 0.0, max(1.0, duration)

        times = np.linspace(t0 + 0.5, max(t0 + 0.5, t1 - 0.5), num=max(4, sample_count))
        scale = min(1.0, float(analysis_height) / max(1, src_h))
        proc_w = max(160, int(round(src_w * scale)))
        proc_h = max(90, int(round(src_h * scale)))

        detections: list[tuple[float, float, float, float]] = []
        stills_gray: list[np.ndarray] = []
        pose_model = _get_pose_model()
        frames_checked = 0

        for idx_t, ts in enumerate(times):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            frames_checked += 1
            if len(stills_gray) < 6 and (idx_t % max(1, len(times) // 6) == 0):
                sh = max(2, round(src_h * STILLS_WIDTH / src_w))
                stills_gray.append(cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (STILLS_WIDTH, sh)))

            small = cv2.resize(frame, (proc_w, proc_h), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
            frame_faces: list[tuple[float, float, float, float]] = []

            # Prefer YOLOv8n-pose person+head detection when available, fallback to Haar
            if pose_model is not None:
                res = pose_model.predict(small, classes=[0], conf=MIN_CONFIDENCE, verbose=False, imgsz=480)
                if res and len(res[0].boxes) > 0:
                    inv = 1.0 / scale
                    boxes = res[0].boxes.xyxy.cpu().numpy()
                    for b in boxes:
                        px1, py1, px2, py2 = float(b[0]) * inv, float(b[1]) * inv, float(b[2]) * inv, float(b[3]) * inv
                        pw, ph = px2 - px1, py2 - py1
                        if (pw * ph) / max(1.0, src_w * src_h) <= OVERLAY_MAX_AREA:
                            frame_faces.append((px1, py1, pw, ph))

            if not frame_faces:
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                gray = cv2.equalizeHist(gray)
                for clf in cascades:
                    boxes = clf.detectMultiScale(
                        gray,
                        scaleFactor=1.12,
                        minNeighbors=5,
                        minSize=(max(20, int(proc_w * 0.035)), max(20, int(proc_h * 0.05))),
                    )
                    if len(boxes) > 0:
                        inv = 1.0 / scale
                        for (bx, by, bw, bh) in boxes:
                            frame_faces.append((bx * inv, by * inv, bw * inv, bh * inv))
                        break

            detections.extend(frame_faces)

        if frames_checked == 0 or not detections:
            return {
                "ok": True,
                "detected": False,
                "confidence": 0.0,
                "rect": None,
                "warning": "No consistent facecam detected. Please use Manual Facecam Selection.",
            }

        # Cluster detections by spatial proximity (IoU >= 0.25 or center distance < 10% width)
        clusters: list[list[tuple[float, float, float, float]]] = []
        for det in detections:
            dcx = det[0] + det[2] * 0.5
            dcy = det[1] + det[3] * 0.5
            placed = False
            for cl in clusters:
                med = np.median(np.array(cl), axis=0)
                mcx = med[0] + med[2] * 0.5
                mcy = med[1] + med[3] * 0.5
                dist = np.hypot(dcx - mcx, dcy - mcy)
                if _iou(det, tuple(med)) >= 0.20 or dist < src_w * 0.09:
                    cl.append(det)
                    placed = True
                    break
            if not placed:
                clusters.append([det])

        best_score = 0.0
        best_cluster = None
        for cl in clusters:
            arr = np.array(cl, dtype=np.float32)
            presence = min(1.0, len(cl) / max(1.0, float(frames_checked)))
            med_box = np.median(arr, axis=0)
            cx_norm = float((med_box[0] + med_box[2] * 0.5) / src_w)
            cy_norm = float((med_box[1] + med_box[3] * 0.5) / src_h)
            std_pos = float(np.std(arr[:, 0] + arr[:, 2] * 0.5) / src_w + np.std(arr[:, 1] + arr[:, 3] * 0.5) / src_h)
            stability = max(0.0, 1.0 - std_pos * 5.0)
            size_ratio = float(med_box[2] / src_w)
            size_score = 1.0 if 0.04 <= size_ratio <= 0.24 else 0.45
            edge = _edge_bonus(cx_norm, cy_norm)

            score = 0.48 * presence + 0.27 * stability + 0.15 * edge + 0.10 * size_score
            if score > best_score:
                best_score = score
                best_cluster = (med_box, presence, stability)

        if best_cluster is None or best_score < 0.42 or best_cluster[1] < 0.40 or len(detections) < 2:
            return {
                "ok": True,
                "detected": False,
                "confidence": round(float(best_score), 3),
                "rect": None,
                "warning": "Low confidence detecting streamer facecam (in-game faces or no webcam). Please select manually.",
            }

        med_box, presence, stability = best_cluster
        expanded = expand_face_to_webcam_rect(tuple(med_box), src_w, src_h)
        rect = snap_to_webcam_border(tuple(expanded), stills_gray, src_w, src_h)
        return {
            "ok": True,
            "detected": True,
            "confidence": round(float(best_score), 3),
            "presence": round(float(presence), 3),
            "stability": round(float(stability), 3),
            "rect": rect,
            "warning": "",
        }
    finally:
        cap.release()


_SMILE_CASCADE = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_smile.xml"))
_EYE_CASCADE = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_eye.xml"))


def estimate_expression_from_roi(face_gray: np.ndarray) -> tuple[str, float]:
    """
    Heuristic facial expression estimation from a grayscale face ROI.
    Categories: Surprise, Laughter / Smile, Angry, Excited, Neutral.
    """
    if face_gray.size == 0:
        return "Neutral", 0.0

    roi = cv2.resize(face_gray, (96, 96), interpolation=cv2.INTER_AREA)
    roi_eq = cv2.equalizeHist(roi)

    # Geometric sub-regions on 96x96 normalized face
    brow_zone = roi_eq[14:30, 18:78]
    eye_zone = roi_eq[22:48, 14:82]
    mouth_zone = roi_eq[58:86, 22:74]

    # Mouth openness proxy: dark pixel ratio + vertical gradient energy
    mouth_dark = float((mouth_zone < 55).mean())
    mouth_edges = float(np.abs(cv2.Sobel(mouth_zone, cv2.CV_32F, 0, 1, ksize=3)).mean()) / 255.0

    # Brow tension proxy: vertical edge density between eyebrows
    brow_center = brow_zone[:, 20:40]
    brow_tension = float(np.abs(cv2.Sobel(brow_center, cv2.CV_32F, 1, 0, ksize=3)).mean()) / 255.0

    # Eye openness / count
    eyes = _EYE_CASCADE.detectMultiScale(eye_zone, scaleFactor=1.1, minNeighbors=3, minSize=(10, 10)) if not _EYE_CASCADE.empty() else ()
    eye_energy = min(1.0, len(eyes) * 0.35 + float(np.std(eye_zone)) / 95.0)

    # Smile detection
    smiles = _SMILE_CASCADE.detectMultiScale(mouth_zone, scaleFactor=1.25, minNeighbors=8, minSize=(18, 10)) if not _SMILE_CASCADE.empty() else ()
    smile_score = min(1.0, 0.75 if len(smiles) > 0 else mouth_edges * 1.4)

    if mouth_dark > 0.28 and eye_energy > 0.55:
        return "Surprise", round(min(1.0, 0.55 + mouth_dark + eye_energy * 0.25), 3)
    if len(smiles) > 0 or smile_score > 0.62:
        if mouth_dark > 0.18:
            return "Excited", round(min(1.0, 0.50 + smile_score * 0.35 + mouth_dark * 0.3), 3)
        return "Laughter / Smile", round(min(1.0, 0.45 + smile_score * 0.45), 3)
    if brow_tension > 0.24 and mouth_dark < 0.16:
        return "Angry", round(min(1.0, 0.40 + brow_tension * 1.2), 3)
    if mouth_edges > 0.32 or eye_energy > 0.72:
        return "Excited", round(min(1.0, 0.35 + mouth_edges * 0.8), 3)
    return "Neutral", 0.15


def analyze_facecam_expressions(
    video_path: Path,
    facecam_rect: list[int],
    n_secs: int,
    *,
    step_sec: int = 2,
) -> np.ndarray:
    """
    Sample the facecam region every `step_sec` seconds and return a per-second
    expression intensity array in [0, 1] for highlight ranking.
    """
    scores = np.zeros(max(1, n_secs), dtype=np.float32)
    cascades = _load_face_cascades()
    if not cascades or n_secs <= 0 or len(facecam_rect) != 4:
        return scores

    fx, fy, fw, fh = [int(v) for v in facecam_rect]
    if fw < 16 or fh < 16:
        return scores

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return scores

    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        x1 = max(0, min(src_w - 2, fx))
        y1 = max(0, min(src_h - 2, fy))
        x2 = min(src_w, x1 + fw)
        y2 = min(src_h, y1 + fh)

        clf = cascades[0]
        for sec in range(0, n_secs, max(1, step_sec)):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(sec) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            crop = frame[y1:y2, x1:x2]
            if crop.size == 0:
                continue
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            faces = clf.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
            if len(faces) > 0:
                bx, by, bw, bh = max(faces, key=lambda b: b[2] * b[3])
                _, exp_score = estimate_expression_from_roi(gray[by : by + bh, bx : bx + bw])
            else:
                _, exp_score = estimate_expression_from_roi(gray)
            end_s = min(n_secs, sec + step_sec)
            scores[sec:end_s] = float(exp_score)
        return scores
    finally:
        cap.release()


def track_facecam_segment(
    video_path: Path,
    out_video: Path,
    base_rect: list[int],
    start_sec: float,
    end_sec: float,
    target_w: int,
    target_h: int,
    *,
    sensitivity: float = 0.30,
    fps_out: float = 30.0,
) -> Path:
    """
    Smoothly track the streamer's face inside `base_rect` with deadband + EMA smoothing
    and write a cropped `target_w x target_h` video stream (video-only, synced by frame count).
    """
    cascades = _load_face_cascades()
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video for facecam tracking: {video_path}")

    writer = None
    try:
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        dur = max(0.1, float(end_sec) - float(start_sec))
        total_frames = max(1, int(round(dur * src_fps)))

        bx, by, bw, bh = [float(v) for v in base_rect]
        cx = bx + bw * 0.5
        cy = by + bh * 0.5

        # Search window: 25% padding around base_rect so we never lock onto gameplay NPCs
        pad_x, pad_y = bw * 0.25, bh * 0.25
        sx1 = max(0, int(bx - pad_x))
        sy1 = max(0, int(by - pad_y))
        sx2 = min(src_w, int(bx + bw + pad_x))
        sy2 = min(src_h, int(by + bh + pad_y))

        cap.set(cv2.CAP_PROP_POS_MSEC, float(start_sec) * 1000.0)
        out_fps = min(src_fps, float(fps_out))
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_video), fourcc, out_fps, (target_w, target_h))

        detect_every = max(1, int(round(src_fps / 5.0)))  # 5 Hz CPU-friendly tracking
        alpha = max(0.05, min(0.75, float(sensitivity)))
        clf = cascades[0] if cascades else None
        written = 0

        for idx in range(total_frames):
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            if clf is not None and idx % detect_every == 0:
                search_roi = frame[sy1:sy2, sx1:sx2]
                if search_roi.size > 0:
                    gray = cv2.cvtColor(search_roi, cv2.COLOR_BGR2GRAY)
                    faces = clf.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(24, 24))
                    if len(faces) > 0:
                        fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
                        target_cx = sx1 + fx + fw * 0.5
                        target_cy = sy1 + fy + fh * 0.55  # Keep forehead & chin balanced
                        if abs(target_cx - cx) > bw * 0.04:
                            cx = (1.0 - alpha) * cx + alpha * target_cx
                        if abs(target_cy - cy) > bh * 0.04:
                            cy = (1.0 - alpha) * cy + alpha * target_cy

            # Resample to out_fps by timestamp so 60fps sources play at 1.0x speed
            if (written / out_fps) > (idx / src_fps) + 1e-6:
                continue

            x1 = int(max(0, min(src_w - bw, round(cx - bw * 0.5))))
            y1 = int(max(0, min(src_h - bh, round(cy - bh * 0.5))))
            x2 = int(min(src_w, x1 + bw))
            y2 = int(min(src_h, y1 + bh))
            crop = frame[y1:y2, x1:x2]
            if crop.size == 0:
                crop = frame[int(by) : int(by + bh), int(bx) : int(bx + bw)]

            # Aspect-preserving cover crop to (target_w, target_h)
            ch, cw = crop.shape[:2]
            scale = max(target_w / max(1, cw), target_h / max(1, ch))
            rw, rh = max(target_w, int(round(cw * scale))), max(target_h, int(round(ch * scale)))
            resized = cv2.resize(crop, (rw, rh), interpolation=cv2.INTER_LINEAR)
            ox = max(0, (rw - target_w) // 2)
            oy = max(0, (rh - target_h) // 2)
            writer.write(resized[oy : oy + target_h, ox : ox + target_w])
            written += 1

        return out_video
    finally:
        cap.release()
        if writer is not None:
            writer.release()
