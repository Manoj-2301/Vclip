"""Movie-mode clip finding, full-film search, and lightweight FFmpeg shot-cut boundary snapping."""
import re
from pathlib import Path

import numpy as np

from . import brain, media

MOVIE_HEAD = """You are a short-form video editor who finds the best moments in movies and shows (YouTube Shorts, Reels, TikTok).
Below is a timestamped transcript of part of a movie. Each line starts with [seconds]. Lines marked (LOUD)
are where the audio got much louder than usual. Lines marked (ACTION) had sudden sound spikes or impacts.
Lines marked (REPLAY) sit on viewer replay peaks.

Movie / Video title: {title}
Source: {uploader}

Pick up to {n} self-contained moments that work as standalone clips for someone who has never seen the movie:
- hook: the opening line grabs attention (a question, a threat, a bold claim, a shock)
- payoff: a punchline, twist, reveal, comeback, or emotional peak lands before the end
- quotable: an iconic or memorable line people would repeat or comment on
- tension / emotion: confrontation, argument, standoff, confession, grief, love, triumph, or suspense
- self-contained: makes sense without needing earlier plot exposition

Reject exposition or small talk with no payoff, clips that need earlier context to make sense, or mid-sentence cuts.
"""

_PTS_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
_SEARCH_MAX_CHUNKS = 32


def find_clips(words, db, duration, title="", uploader="", max_clips=6, min_len=15, max_len=60,
               log=print, force=False, focus="", action=None, replay=None):
    """Pick standalone movie moments from a timestamped transcript using film/storytelling criteria."""
    z = brain.loud_zscore(db)
    lines = brain.make_lines(words, z, action=action, replay=replay)
    if not lines:
        return [], {"model": None, "note": "No speech found."}
    found, used_model, tokens = [], None, 0
    failed, why = 0, ""
    t = 0.0
    windows = []
    while t < duration:
        windows.append((t, min(duration, t + brain.WINDOW_SEC)))
        t += brain.WINDOW_SEC - brain.OVERLAP_SEC
    per_window = max(2, min(8, int(np.ceil(max_clips * 1.5 / max(1, len(windows)))) + 1))
    for a, b in windows:
        chunk = [l for l in lines if a <= l["s"] < b]
        if len(chunk) < 3:
            continue
        prompt = (MOVIE_HEAD.format(title=brain._safe(title) or "unknown", uploader=brain._safe(uploader) or "unknown", n=per_window)
                  + (brain.FORCE_NOTE.format(n=per_window) if force else "")
                  + brain._focus(focus)
                  + brain._rules(min_len, max_len, brain._fmt(chunk)))
        if force:
            prompt = prompt.replace(
                "Skip weak moments. Fewer strong clips beat many weak ones. Return [] if nothing is worth clipping.",
                "Pick the strongest moments there are, even if they are only mildly good. Never return [].",
            )
        try:
            out, used_model, spent = brain.ask_ai(prompt, purpose="Movie: finding clips")
            tokens += spent
            out = out if isinstance(out, list) else [out] if isinstance(out, dict) else []
            found += [c for c in out if isinstance(c, dict) and a - 5 <= brain._num(c.get("start"), -1) < b]
        except Exception as e:  # noqa: BLE001
            failed, why = failed + 1, str(e)
            log(f"AI movie window {a:.0f}-{b:.0f}s failed: {e}")
    if failed and not used_model:
        raise brain.NoAI(f"{why[:300]}")
    note = "Part of the movie was skipped because the AI didn't answer." if failed else ""
    clips = []
    for c in sorted(found, key=lambda c: -brain._num(c.get("score"))):
        s, e = brain._snap(c, lines, words, min_len, max_len, duration)
        if e - s < min(min_len, duration) - 1:
            continue
        if brain._overlaps(s, e, clips):
            continue
        clips.append(brain._tidy(c, s, e))
        if len(clips) >= max_clips:
            break
    clips.sort(key=lambda c: c["start"])
    return clips, {"model": used_model, "tokens": tokens, "note": note}


def find_search_clips(words, db, duration, query: str, title="", uploader="", max_clips=3, min_len=15, max_len=60,
                      chapters=None, action=None, replay=None, focus=""):
    """Search across all windows of a long movie (beyond the 8-chunk stream limit) for a specific moment."""
    q = brain._safe(query, 180)
    chap_lines = [f"[{c['s']:.0f}-{c['e']:.0f}] CHAPTER: {brain._safe(c['title'], 120)}"
                  for c in (chapters or []) if isinstance(c, dict) and c.get("title")]
    if not q or (not words and not chap_lines):
        return [], {"model": None, "tokens": 0, "note": ""}
    q_words = [w for w in re.findall(r"[a-z0-9]+", q.lower()) if len(w) >= 2 and w not in brain._SEARCH_STOP]
    lines = brain.make_lines(words, brain.loud_zscore(db), action=action, replay=replay) if words else []
    if not lines and not chap_lines:
        return [], {"model": None, "tokens": 0, "note": ""}

    hit_times = [ln["s"] for ln in lines if q.lower() in ln["text"].lower() or any(k in ln["text"].lower() for k in q_words)]
    hit_times += [(c["s"] + c["e"]) / 2 for c in (chapters or []) if any(k in str(c.get("title", "")).lower() for k in q_words)]

    chunks = []
    if not lines or len(words) < 60 or duration <= brain.WINDOW_SEC:
        chunks.append((0.0, float(duration), lines))
    else:
        a = 0.0
        while a < duration:
            b = min(float(duration), a + brain.WINDOW_SEC)
            sub = [ln for ln in lines if a - 2 <= ln["s"] < b]
            if sub:
                chunks.append((a, b, sub))
            if b >= duration:
                break
            a += brain.WINDOW_SEC - brain.OVERLAP_SEC
        if hit_times:
            chunks.sort(key=lambda ch: -sum(1 for t in hit_times if ch[0] <= t <= ch[1]))

    found, tokens, used_model = [], 0, None
    chap_block = ("\nChapters:\n" + "\n".join(chap_lines[:40]) + "\n") if chap_lines else ""
    for a, b, sub in chunks[:_SEARCH_MAX_CHUNKS]:
        body_txt = brain._fmt(sub) if sub else "(no dialogue; match the relevant CHAPTER window above)"
        prompt = (
            f"You are searching a movie for a SPECIFIC moment requested by the user.\n"
            f"USER SEARCH QUERY: \"{q}\"\n"
            f"Movie title: {brain._safe(title) or 'unknown'}\nSource: {brain._safe(uploader) or 'unknown'}\n"
            + chap_block + brain._focus(focus)
            + f"\nReturn ONLY up to {max_clips} clips whose transcript or chapter/action clearly matches \"{q}\".\n"
            + "CRITICAL RULE: Do NOT fill the list with unrelated clips. If this part of the movie does not contain the requested moment, return [].\n"
            + brain._rules(min_len, max_len, body_txt)
        )
        try:
            out, used_model, spent = brain.ask_ai(prompt, purpose="Movie: search moment", temperature=0.2)
            tokens += spent
            found += [c for c in brain._items(out) if a - 5 <= brain._num(c.get("start"), -1) < b]
        except Exception:  # noqa: BLE001
            continue
        if len(found) >= max_clips * 3 and not hit_times:
            break

    clips = []
    for c in sorted(found, key=lambda c: -brain._num(c.get("score"))):
        if words and lines:
            s, e = brain._snap(c, lines, words, min_len, max_len, duration)
        else:
            s0, e0 = max(0.0, brain._num(c.get("start"), -1)), min(float(duration), brain._num(c.get("end"), -1))
            s, e = (round(s0, 2), round(max(e0, min(float(duration), s0 + min_len)), 2)) if s0 >= 0 and e0 > s0 else (0.0, 0.0)
        if e - s < min(min_len, duration) - 1 or brain._overlaps(s, e, clips):
            continue
        clips.append(brain._tidy(c, s, e))
        if len(clips) >= max_clips:
            break
    clips.sort(key=lambda c: c["start"])
    return clips, {"model": used_model, "tokens": tokens, "note": ""}


def _probe_cuts_window(video_path: Path, win_start: float, win_dur: float, threshold: float) -> list[float]:
    """Run FFmpeg scene-change filter on one short window and return absolute cut timestamps."""
    import subprocess
    if win_dur <= 0.2:
        return []
    cmd = [
        "ffmpeg", "-y", "-ss", f"{win_start:.2f}", "-t", f"{win_dur:.2f}",
        "-i", str(video_path), "-an",
        "-vf", f"select='gt(scene,{threshold:.2f})',showinfo",
        "-f", "null", "-",
    ]
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            creationflags=media.NO_WINDOW, timeout=20,
        )
    except Exception:  # noqa: BLE001
        return []
    cuts = []
    for m in _PTS_RE.finditer(p.stderr or ""):
        try:
            t_rel = float(m.group(1))
        except ValueError:
            continue
        if 0.05 < t_rel < win_dur - 0.05:
            cuts.append(round(win_start + t_rel, 2))
    return cuts


def scene_cuts_near(video_path: Path, t_start: float, t_end: float, pad: float = 3.0, threshold: float = 0.30) -> list[float]:
    """Detect visual shot cuts only in ±pad windows around a clip's start and end (fast even on 2h+ movies)."""
    p = Path(video_path) if video_path else None
    if not p or not p.is_file():
        return []
    a0 = max(0.0, float(t_start) - pad)
    a_dur = float(t_start) + pad - a0
    b0 = max(0.0, float(t_end) - pad)
    b_dur = float(t_end) + pad - b0
    cuts = _probe_cuts_window(p, a0, a_dur, threshold)
    if b0 > a0 + a_dur - 0.5:
        cuts += _probe_cuts_window(p, b0, b_dur, threshold)
    elif float(t_end) + pad > a0 + a_dur:
        cuts = _probe_cuts_window(p, a0, float(t_end) + pad - a0, threshold)
    return sorted(set(cuts))


def snap_clip_cuts(clip: dict, src: Path, words: list, min_len: float, max_len: float, duration: float,
                   tolerance: float = 1.2) -> dict:
    """Align clip start/end to nearby visual shot cuts without cutting off opening or closing spoken words."""
    if not src or not Path(src).is_file():
        return clip
    s0, e0 = float(clip["start"]), float(clip["end"])
    cuts = scene_cuts_near(src, s0, e0)
    if not cuts:
        return clip

    inside = [w for w in (words or []) if s0 - 0.3 <= float(w.get("s", -1)) <= e0 + 0.3]
    first_s = float(inside[0]["s"]) if inside else s0
    last_e = float(inside[-1]["e"]) if inside else e0

    s_new, e_new = s0, e0
    s_cands = [c for c in cuts if abs(c - s0) <= tolerance and c <= first_s + 0.05]
    if s_cands:
        s_new = min(s_cands, key=lambda c: abs(c - s0))

    e_cands = [c for c in cuts if abs(c - e0) <= tolerance and c >= last_e - 0.05 and c <= duration]
    if e_cands:
        cand_e = min(e_cands, key=lambda c: abs(c - e0))
        if min_len <= cand_e - s_new <= max_len:
            e_new = cand_e

    if min_len <= e_new - s_new <= max_len and e_new <= duration:
        clip["start"], clip["end"] = round(max(0.0, s_new), 2), round(e_new, 2)
    return clip
