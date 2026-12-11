"""Phase 1 & 2 verification: audio spikes, YouTube Most Replayed hints, banned-words pre-post guard,
PiP/circle/side layouts, multi-aspect rendering, and opt-in clip polish (progress, credit, outro, bleep, music)."""
import os, subprocess, sys, tempfile, time
os.environ["VCLIP_DATA"] = tempfile.mkdtemp(prefix="pc-p12-")
os.environ.update(DATABASE_URL="", VCLIP_ACCOUNTS="0", VCLIP_PUBLIC_URL="http://127.0.0.1:8765", VCLIP_UPDATE_CHECK="0")
sys.path.insert(0, ".")
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from studio import accounts, brain, creators, ctx, db, jobs, media, posting, render, server, templates  # noqa: E402

db.init()
render.install_fonts()
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {extra}" if extra and not ok else ""))
    if not ok:
        fails.append(name)


# ---- 1. Audio spikes + Most Replayed heatmap
sr = 16000
t = np.arange(sr * 20, dtype=np.float32) / sr
audio = (np.sin(2 * np.pi * 220 * t) * 400).astype(np.int16)
# Add a 3 kHz shout/gunfire spike at seconds 10..12
s0, s1 = 10 * sr, 12 * sr
audio[s0:s1] = (np.sin(2 * np.pi * 3000 * t[s0:s1]) * 18000).astype(np.int16)
db_lvl = media.loudness_per_second(audio)
spikes = media.audio_spikes(audio, db_lvl)
t0 = time.perf_counter()
spikes = media.audio_spikes(audio, db_lvl)
dt_ms = (time.perf_counter() - t0) * 1000
check("audio_spikes detects 3 kHz burst at t=10..11", bool(spikes[10] and spikes[11]) and not bool(spikes[2]), f"{spikes[8:13]} ({dt_ms:.1f}ms)")
check("audio_spikes runs fast in-memory", dt_ms < 200, f"{dt_ms:.1f}ms")

peaks = media._heatmap_peaks([
    {"start_time": 10.0, "end_time": 15.0, "value": 0.92},
    {"start_time": 11.0, "end_time": 14.0, "value": 0.70},
    {"start_time": 50.0, "end_time": 55.0, "value": 0.30},
    {"start_time": 80.0, "end_time": 85.0, "value": 0.65},
])
check("heatmap peaks keep strong non-overlapping entries", len(peaks) == 2 and peaks[0]["s"] == 10.0 and peaks[1]["s"] == 80.0, str(peaks))

words = [{"w": "hello", "s": 1.0, "e": 1.4}, {"w": "world", "s": 1.5, "e": 1.9},
         {"w": "watch", "s": 10.0, "e": 10.4}, {"w": "out", "s": 10.5, "e": 10.9}]
lines = brain.make_lines(words, brain.loud_zscore(db_lvl), action=spikes, replay=peaks)
txt = brain._fmt(lines)
check("brain prompt lines tag (ACTION) and (REPLAY)", "(ACTION)" in txt and "(REPLAY)" in txt, txt)

# ---- 2. Banned-words pre-post guard
with ctx.as_user(server.auth.local_user().id):
    accounts.save_settings({"banned_words": "badword, sponsorx"})
    check("account banned_words cleaned", accounts.settings()["banned_words"] == ["badword", "sponsorx"])
    accounts._put({"id": "acc_yt", "platform": "youtube", "name": "Chan", "added": time.time()})
    cr = creators.create({"name": "Clipper", "autopost": True, "accounts": ["acc_yt"], "post_min_score": 50, "banned_words": ["leak"]})
    j = jobs.create({"type": "file", "path": "", "name": "v.mp4"}, {}, enqueue=False, creator=cr["id"])
    clip = {"id": "clip01", "status": "done", "file": "clip01.mp4", "cover": "clip01.jpg",
            "title": "Crazy badword moment", "hook": "Wait for it", "description": "no leak here",
            "hashtags": ["gaming"], "score": 90, "start": 0.0, "end": 10.0}
    j["clips"].append(clip)
    jobs.save(j)
    matched = posting.check_clip_safety(j, clip, [])
    check("check_clip_safety flags account and creator banned words", set(matched) == {"badword", "leak"} and clip.get("needs_review") is True, str(matched))
    posting.on_clip_ready(j, clip)
    check("auto-post holds flagged clip from queue", not [p for p in posting._mine() if p["job"] == j["id"]])
    try:
        posting.enqueue(j, clip, ["acc_yt"])
        check("manual enqueue rejects unapproved flagged clip", False)
    except ValueError:
        check("manual enqueue rejects unapproved flagged clip", True)

    client = TestClient(server.app, base_url="http://127.0.0.1:8765")
    H = {"Origin": "http://127.0.0.1:8765"}
    r = client.post(f"/api/jobs/{j['id']}/clips/clip01/approve", headers=H)
    check("approve endpoint clears needs_review", r.status_code == 200 and not r.json()["clips"][0].get("needs_review"))
    made = posting.enqueue(j, jobs.get(j["id"])["clips"][0], ["acc_yt"])
    check("approved clip can be queued", len(made) == 1)

    # Editing out banned words also clears needs_review on fresh clip
    clip2 = {"id": "clip02", "status": "done", "file": "clip02.mp4", "cover": "clip02.jpg",
             "title": "Oops badword", "hook": "Hi", "description": "clean", "hashtags": [], "score": 90, "start": 0.0, "end": 10.0}
    j2 = jobs.get(j["id"])
    j2["clips"].append(clip2)
    jobs.save(j2)
    posting.check_clip_safety(j2, clip2, [])
    check("clip02 initially flagged", clip2.get("needs_review") is True)
    jobs.save_post_text(j2, clip2, {"title": "Fixed clean title"})
    check("editing out restricted words clears needs_review", not clip2.get("needs_review") and not clip2.get("flagged_words"))

# ---- 3. New layouts, aspect ratios, and opt-in polish rendering
d = Path(os.environ["VCLIP_DATA"]) / "render_test"
d.mkdir(parents=True, exist_ok=True)
vid = d / "src.mp4"
mus = d / "music.wav"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=3:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:d=3", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", str(vid)], check=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:d=4",
                "-c:a", "pcm_s16le", str(mus)], check=True)

words_r = [{"w": "testing", "s": 0.2, "e": 0.6}, {"w": "badword", "s": 0.8, "e": 1.3}, {"w": "clip", "s": 1.5, "e": 2.0}]
cam_box = [40, 40, 240, 180]

for lay, asp, want_wh in [("pip_tr", "1:1", (1080, 1080)), ("circle", "4:5", (1080, 1350)), ("side", "16:9", (1920, 1080))]:
    lk = templates.clean_look({"layout": lay, "aspect": asp})
    out = render.render_clip(vid, d / lay, "c1", {"start": 0.0, "end": 2.5, "hook": "Look at this", "look": lk, "facecam": cam_box},
                             words_r, 1280, 720)
    mp4 = d / lay / out["file"]
    meta = media.probe(mp4)
    check(f"{lay} ({asp}) renders at {want_wh}", (meta["width"], meta["height"]) == want_wh and mp4.stat().st_size > 10000, str(meta))

lk_pol = templates.clean_look({
    "layout": "pip_tl",
    "aspect": "9:16",
    "polish": {"progress": True, "progress_color": "00FF88", "credit": "Clip: @tester",
               "outro_text": "Follow for more", "outro_sec": 2, "bleep": True, "music": True, "music_vol": 20, "music_riser": True},
})
out_pol = render.render_clip(
    vid, d / "polish", "p1",
    {"start": 0.0, "end": 2.5, "hook": "Polished clip", "look": lk_pol, "facecam": cam_box},
    words_r, 1280, 720, extras={"music": str(mus), "censor_spans": [(0.75, 1.35)]},
)
ass_txt = (d / "polish" / "p1.ass").read_text(encoding="utf-8")
check("opt-in polish renders cleanly", (d / "polish" / out_pol["file"]).stat().st_size > 10000)
check("polish ASS includes credit and outro ribbon", "Clip: @tester" in ass_txt and "Follow for more" in ass_txt)

print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
