"""Movie mode tests: options, blur default, MOVIE_HEAD prompt, long-film search, FFmpeg shot-cut snapping, and NoSpeech survival."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["VCLIP_DATA"] = tempfile.mkdtemp(prefix="pc-movie-")
os.environ.update(DATABASE_URL="", VCLIP_VERIFY_EMAIL="0", VCLIP_ACCOUNTS="1", VCLIP_PUBLIC_URL="https://clips.example.com")
sys.path.insert(0, ".")

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from studio import ai, auth, brain, ctx, db, jobs, movie, render, server, templates  # noqa: E402

db.init()
fails = []


def check(name, cond, detail=""):
    ok = bool(cond)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def _synth_two_scene_video(out: Path):
    """Create a 10s video with an abrupt visual scene change at t=5.0s."""
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=5",
         "-f", "lavfi", "-i", "smptebars=size=320x180:rate=15:duration=5",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=10",
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
         "-map", "[v]", "-map", "2:a",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(out)],
        check=True,
    )


# 1. Option cleaning & default blur layout for movies
check("clean_options accepts mode=movie", jobs.clean_options({"mode": "movie"}).get("mode") == "movie")
check("clean_options falls back to stream on invalid mode", jobs.clean_options({"mode": "invalid"}).get("mode") == "stream")

u, _ = auth._create("movietest@example.com", "Cinephile", password_hash="x")
with ctx.as_user(u.id):
    # Force default template to a non-blur cam layout temporarily to verify movie defaults to blur
    orig_pick = templates.pick
    templates.pick = lambda tid=None, c=None: ("b-podcast", templates._look(layout="podcast"))
    try:
        jm = jobs.create({"type": "file", "path": "", "name": "inception.mp4"}, {"mode": "movie"}, enqueue=False)
        check("movie mode defaults layout to blur when no style is picked",
              jm["options"]["mode"] == "movie" and jm["options"]["layout"] == "blur" and jm["options"]["look"]["layout"] == "blur",
              str(jm["options"]))
    finally:
        templates.pick = orig_pick

# 2. MOVIE_HEAD prompt & full-movie (>2h) search
seen = []
orig_ask = brain.ask_ai
orig_ready = ai.ready
try:
    ai.ready = lambda: True

    def fake_ask(prompt, schema=None, purpose="", timeout=None, temperature=0.4, images=None):
        seen.append((purpose, prompt))
        if "Movie: finding clips" in purpose:
            return ([{"start": 10.0, "end": 28.0, "score": 88, "category": "story",
                      "hook": "He knew the truth all along", "title": "The confession",
                      "description": "Dramatic twist.", "hashtags": ["cinema"], "reason": "Strong tension"}], "mock", 30)
        if "Movie: search moment" in purpose:
            if "final showdown at the dock" in prompt:
                return ([{"start": 8500.0, "end": 8522.0, "score": 92, "category": "shock",
                          "hook": "Final showdown", "title": "Dock confrontation",
                          "description": "Ending twist.", "hashtags": ["movie"], "reason": "Matches late scene"}], "mock", 30)
            return ([], "mock", 10)
        return ([], "mock", 10)

    brain.ask_ai = fake_ask
    words_short = [{"s": float(i), "e": float(i) + 0.6, "w": tok}
                   for i, tok in enumerate(["Wait.", "You", "knew", "about", "this", "the", "entire", "time?",
                                           "Tell", "me", "everything", "right", "now.", "I", "had", "no", "choice.",
                                           "Nobody", "could", "know.", "Leave", "now.", "It", "is", "done."], start=10)]
    m_clips, _ = movie.find_clips(words_short, np.zeros(45, dtype=np.float32), 45.0,
                                  title="Valorant Film", max_clips=2, min_len=10, max_len=30)
    check("movie.find_clips uses MOVIE_HEAD without gaming bias",
          len(m_clips) == 1 and any("movies and shows" in p and "gaming and streaming" not in p for _, p in seen),
          str(m_clips))

    # Build a 2.5-hour (9000s) transcript with the searched moment near 8500s (beyond chunk 8)
    long_words = []
    for t in range(10, 8450, 20):
        long_words.append({"s": float(t), "e": float(t) + 0.5, "w": "filler"})
    for idx, tok in enumerate("This is the final showdown at the dock right now.".split()):
        long_words.append({"s": 8500.0 + idx * 0.8, "e": 8500.5 + idx * 0.8, "w": tok})
    long_words.append({"s": 8520.0, "e": 8520.8, "w": "End."})
    s_clips, _ = movie.find_search_clips(long_words, np.zeros(9010, dtype=np.float32), 9010.0,
                                         "rooftop finale", title="Action Movie", max_clips=2, min_len=10, max_len=35)
    check("movie.find_search_clips scans past 8 chunks on 2.5h movies",
          len(s_clips) == 1 and 8498 <= s_clips[0]["start"] <= 8502, str(s_clips))
finally:
    brain.ask_ai = orig_ask
    ai.ready = orig_ready

# 3. FFmpeg shot-cut detection and word-safe snapping
work_tmp = Path(os.environ["VCLIP_DATA"]) / "_movietmp"
work_tmp.mkdir(parents=True, exist_ok=True)
vid = work_tmp / "scenes.mp4"
_synth_two_scene_video(vid)
cuts = movie.scene_cuts_near(vid, 4.5, 9.0, pad=2.5, threshold=0.30)
check("movie.scene_cuts_near detects visual scene change around t=5.0s",
      any(4.7 <= c <= 5.3 for c in cuts), f"cuts={cuts}")

# Case A: cut at ~5.0s is BEFORE first spoken word (5.2s) -> snaps start to cut
clip_ok = {"start": 4.4, "end": 9.5}
snap_words = [{"s": 5.2, "e": 5.8, "w": "Hello"}, {"s": 8.8, "e": 9.3, "w": "world."}]
movie.snap_clip_cuts(clip_ok, vid, snap_words, min_len=3, max_len=15, duration=10.0, tolerance=1.2)
check("snap_clip_cuts aligns start to shot cut before opening word",
      4.7 <= clip_ok["start"] <= 5.2, str(clip_ok))

# Case B: cut at ~5.0s is AFTER opening word (4.3s) -> must NOT slice off opening word
clip_protect = {"start": 4.2, "end": 9.5}
prot_words = [{"s": 4.3, "e": 4.7, "w": "Don't"}, {"s": 8.8, "e": 9.3, "w": "cut."}]
movie.snap_clip_cuts(clip_protect, vid, prot_words, min_len=3, max_len=15, duration=10.0, tolerance=1.2)
check("snap_clip_cuts protects opening word from late shot cut",
      clip_protect["start"] == 4.2, str(clip_protect))

# 4. NoSpeech survival for Movie mode & searched clips (asked=True) vs Stream auto-drop
orig_can = jobs.can_listen
orig_listen = jobs._listen
orig_rc = render.render_clip
try:
    jobs.can_listen = lambda: True

    def raise_nospeech(*args, **kwargs):
        raise brain.NoSpeech("No talking")

    jobs._listen = raise_nospeech
    def fake_render_clip(src, out_dir, cid, clip, words, w, h, extras=None):
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        return {"file": f"{cid}.mp4", "cover": f"{cid}.jpg"}
    render.render_clip = fake_render_clip

    with ctx.as_user(u.id):
        # Stream unasked -> dropped
        j_str = jobs.create({"type": "file", "path": str(vid), "name": "stream.mp4"}, {"mode": "stream", "captions": False}, enqueue=False)
        j_str.update(source_path=str(vid), duration=10.0, width=320, height=180)
        c_drop = {"id": "clip01", "start": 1.0, "end": 6.0, "style": "bounce", "layout": "blur", "captions": False, "score": 70, "hook": "H", "title": "T"}
        j_str["clips"] = [c_drop]
        jobs.render_one(j_str, c_drop, [])
        check("stream unasked silent clip is still dropped on NoSpeech", c_drop["status"] == "dropped", str(c_drop))

        # Stream searched (asked=True) -> kept
        c_asked = {"id": "clip02", "start": 1.0, "end": 6.0, "style": "bounce", "layout": "blur", "captions": False,
                   "score": 80, "hook": "H", "title": "T", "description": "", "hashtags": [], "asked": True}
        j_str["clips"].append(c_asked)
        jobs.render_one(j_str, c_asked, [])
        check("searched silent clip (asked=True) survives NoSpeech", c_asked["status"] == "done", str(c_asked))

        # Movie mode -> kept even without asked=True
        j_mov = jobs.create({"type": "file", "path": str(vid), "name": "movie.mp4"}, {"mode": "movie", "captions": False}, enqueue=False)
        local_mov = Path(j_mov["dir"]) / "source.mp4"
        shutil.copy2(vid, local_mov)
        j_mov["source"]["path"] = str(local_mov)
        j_mov.update(source_path=str(local_mov), duration=10.0, width=320, height=180)
        c_mov = {"id": "clip01", "start": 1.0, "end": 6.0, "style": "bounce", "layout": "blur", "captions": False,
                 "score": 85, "hook": "H", "title": "T", "description": "", "hashtags": []}
        j_mov["clips"] = [c_mov]
        jobs.render_one(j_mov, c_mov, [])
        check("movie mode silent clip survives NoSpeech", c_mov["status"] == "done", str(c_mov))

        # 5. POST /search works when words.json wasn't written on a finished job and accepts mode=movie
        j_mov.update(status="done")
        jobs.save(j_mov)
        BASE = "https://clips.example.com"
        client = TestClient(server.app, base_url=BASE, follow_redirects=False)
        client.cookies.set(auth.COOKIE, auth.start_session(u.id))
        orig_need, orig_slots, orig_qput = server._need_ai, server._job_slots, jobs._q.put
        server._need_ai = lambda: None
        server._job_slots = lambda: None
        jobs._q.put = lambda item, user=None: None
        try:
            r = client.post(f"/api/jobs/{j_mov['id']}/search",
                            json={"query": "car chase", "mode": "movie", "range_start": None, "range_end": None},
                            headers={"Origin": BASE})
            check("POST /search works on finished job without words.json and accepts mode=movie",
                  r.status_code == 200 and r.json()["options"]["mode"] == "movie" and (Path(j_mov["dir"]) / "words.json").is_file(),
                  f"code={r.status_code} body={r.text[:200]}")
        finally:
            server._need_ai, server._job_slots, jobs._q.put = orig_need, orig_slots, orig_qput
finally:
    jobs.can_listen = orig_can
    jobs._listen = orig_listen
    render.render_clip = orig_rc

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
db.engine.dispose()
shutil.rmtree(os.environ["VCLIP_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
