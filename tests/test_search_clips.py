"""Targeted moment search tests: options, storyboard extraction, Stage 1 transcript/chapters, Stage 2 visual fallback, and /search API."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["VCLIP_DATA"] = tempfile.mkdtemp(prefix="pc-search-")
os.environ.update(DATABASE_URL="", VCLIP_VERIFY_EMAIL="0", VCLIP_ACCOUNTS="1", VCLIP_PUBLIC_URL="https://clips.example.com")
sys.path.insert(0, ".")

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from studio import ai, auth, brain, config, ctx, db, jobs, media, server, ui_patch  # noqa: E402

db.init()
fails = []


def check(name, cond, detail=""):
    ok = bool(cond)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def _synth_video(out: Path, secs: int = 24):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=10:duration={secs}",
         "-f", "lavfi", "-i", f"sine=frequency=520:duration={secs}",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(out)],
        check=True,
    )


# 1. Option cleaning & limits
co = jobs.clean_options({"query": "  speed   backflip  ", "deep_scan": True, "max_clips": 3})
check("clean_options keeps trimmed query and deep_scan", co.get("query") == "speed backflip" and co.get("deep_scan") is True, str(co))
check("clean_options ignores non-bool deep_scan coercion safely", jobs.clean_options({"deep_scan": False}).get("deep_scan") is False)

# 2. Candidate timestamp prioritization (heatmap + audio spikes + grid, standard vs deep)
act = np.zeros(300, dtype=bool)
act[142] = True
cand_std = jobs._search_candidates(0.0, 300.0, replay=[{"s": 60, "e": 70, "v": 0.9}], action=act, deep=False)
cand_deep = jobs._search_candidates(0.0, 300.0, replay=[{"s": 60, "e": 70, "v": 0.9}], action=act, deep=True)
check("_search_candidates includes replay & audio spike", 65.0 in cand_std and 142.0 in cand_std, f"std={cand_std[:6]}")
check("_search_candidates scales count with deep_scan", len(cand_std) <= 20 and len(cand_deep) > len(cand_std), f"std={len(cand_std)} deep={len(cand_deep)}")

# 3. Synthetic video storyboard extraction (real cv2/ffmpeg + Pillow)
work_tmp = Path(os.environ["VCLIP_DATA"]) / "_vidtmp"
work_tmp.mkdir(parents=True, exist_ok=True)
vid_path = work_tmp / "vod.mp4"
_synth_video(vid_path, secs=26)
sheets = media.make_storyboard([2.0, 6.0, 10.0, 14.0, 18.0, 22.0], video_path=vid_path, cols=3, per_sheet=4)
check("make_storyboard splits frames into JPEG contact sheets", len(sheets) == 2 and len(sheets[0][1]) == 4 and len(sheets[1][1]) == 2)
img0 = Image.open(io.BytesIO(sheets[0][0]))
check("make_storyboard produces expected 3x2 sheet dimensions", img0.size == (960, 360), str(img0.size))

# 4. Stage 1 brain.find_search_clips (prioritizing query windows + chapters, returning [] on miss)
words = []
for i in range(6):
    words.append({"s": 10.0 + i * 2.5, "e": 12.0 + i * 2.5, "w": w} for w in ["chat", "look", "he", "did", "a", "backflip!"][i:i + 1])
# flatten clean multi-word transcript across two regions
words = []
for t0, sentence in [
    (2.0, "Welcome back to the stream today we are walking in Tokyo."),
    (25.0, "Look at that building over there."),
    (1200.0, "Yo chat watch this right now I am about to do a backflip in public!"),
    (1206.0, "Oh my god Speed just landed the cleanest backflip ever!"),
    (1214.0, "Chat is going crazy right now."),
]:
    cur = t0
    for tok in sentence.split():
        words.append({"s": cur, "e": cur + 0.35, "w": tok})
        cur += 0.45

seen_prompts = []
orig_ask = brain.ask_ai
orig_ready = ai.ready
try:
    ai.ready = lambda: True

    def fake_ask(prompt, schema=None, purpose="", timeout=None, temperature=0.4, images=None):
        seen_prompts.append((purpose, bool(images), prompt))
        if "Video: visual moment search" in purpose:
            return ([{"index": 3, "score": 92, "hook": "BACKFLIP!", "title": "Speed lands a backflip",
                      "description": "Wild flip", "hashtags": ["ishowspeed"], "reason": "Frame #3 shows flip"}], "mock", 40)
        if "CHAPTER: Speed Backflip" in prompt and "backflip" in prompt.lower() and not images:
            if "cleaned" in purpose or "no dialogue" in prompt or "landed the cleanest backflip" in prompt:
                return ([{"start": 1199.5, "end": 1215.5, "score": 95, "category": "stunt", "hook": "SPEED BACKFLIP",
                          "title": "Speed backflip in Tokyo", "description": "Crazy flip", "hashtags": ["speed"], "reason": "Exact query match"}], "mock", 55)
        if "matching" in prompt.lower() and "unrelated pizza" in prompt.lower():
            return ([], "mock", 15)
        return ([], "mock", 20)

    brain.ask_ai = fake_ask
    chapters = [{"s": 1195.0, "e": 1225.0, "title": "Speed Backflip Stunt"}]
    c_hit, meta_hit = brain.find_search_clips(words, np.zeros(1230, dtype=np.float32), 1230.0,
                                              "speed backflip", title="IShowSpeed IRL", uploader="IShowSpeed",
                                              max_clips=2, min_len=12, max_len=30, chapters=chapters)
    check("Stage 1 find_search_clips finds requested chapter/transcript moment", len(c_hit) == 1 and 1198 <= c_hit[0]["start"] <= 1202, str(c_hit))
    c_miss, _ = brain.find_search_clips(words, np.zeros(1230, dtype=np.float32), 1230.0,
                                        "unrelated pizza", max_clips=2, min_len=12, max_len=30)
    check("Stage 1 returns [] when query is unrelated", c_miss == [])

    # Chapter-only sparse/no-dialogue VOD
    c_ch, _ = brain.find_search_clips([], np.zeros(1230, dtype=np.float32), 1230.0,
                                      "speed backflip", chapters=chapters, max_clips=1, min_len=12, max_len=30)
    check("Stage 1 handles chapter-only query when transcript is empty", len(c_ch) == 1 and c_ch[0]["start"] == 1199.5, str(c_ch))

    # Stage 2 Vision search mapping index -> [start, end]
    v_hit, v_meta = brain.find_visual_search_clips(26.0, "backflip", sheets, title="Silent VOD", max_clips=2, min_len=10, max_len=16)
    check("Stage 2 find_visual_search_clips sends images & expands frame #3 to clip window",
          len(v_hit) == 1 and v_hit[0]["start"] < 10.0 < v_hit[0]["end"] and any(im for _p, im, _pr in seen_prompts), str(v_hit))

    # 5. End-to-end jobs._run_job Stage 2 auto fallback + /api/jobs/{jid}/search endpoint preserving prior clips
    u, _ = auth._create("searchtest@example.com", "Searcher", password_hash="x")
    orig_render = jobs.render_one
    try:
        def fake_render(job, clip, wlist):
            mp4 = Path(job["dir"]) / "clips" / f"{clip['id']}.mp4"
            mp4.parent.mkdir(parents=True, exist_ok=True)
            mp4.write_bytes(b"mp4")
            clip.update(status="done", file=mp4.name, took=0.1)
            jobs.save(job)
        jobs.render_one = fake_render

        with ctx.as_user(u.id):
            j_auto = jobs.create({"type": "file", "path": str(vid_path), "name": "vod.mp4"},
                                 {"query": "silent backflip", "min_len": 10, "max_len": 16, "max_clips": 2, "captions": False},
                                 enqueue=False)
            local_src = Path(j_auto["dir"]) / "source.mp4"
            shutil.copy2(vid_path, local_src)
            j_auto["source"]["path"] = str(local_src)
            j_auto["source_path"] = str(local_src)
            (Path(j_auto["dir"]) / "words.json").write_text(json.dumps([{"s": 1.0, "e": 1.4, "w": "hello"}, {"s": 2.0, "e": 2.4, "w": "guys"}]), encoding="utf-8")
            # Run Stage 1 (empty match) -> auto Stage 2 fallback on real synthetic video
            j_auto["options"]["search_only"] = True
            jobs._run_job(j_auto)
            check("jobs._run_job triggers Stage 2 visual fallback when Stage 1 yields 0 hits",
                  j_auto["status"] == "done" and len(j_auto["clips"]) == 1
                  and j_auto["clips"][0].get("search_query") == "silent backflip"
                  and j_auto["clips"][0].get("asked") is True,
                  f"status={j_auto['status']} clips={j_auto['clips']} stage={j_auto.get('stage')}")

        # Test POST /api/jobs/{jid}/search preserves existing clips and queues re-search
        BASE = "https://clips.example.com"
        H = {"Origin": BASE}
        c_client = TestClient(server.app, base_url=BASE, follow_redirects=False)
        c_client.cookies.set(auth.COOKIE, auth.start_session(u.id))
        orig_need = server._need_ai
        orig_slots = server._job_slots
        orig_qput = jobs._q.put
        queued_reqs = []
        server._need_ai = lambda: None
        server._job_slots = lambda: None
        jobs._q.put = lambda item, user=None: queued_reqs.append((item, user))
        try:
            r_bad = c_client.post(f"/api/jobs/{j_auto['id']}/search", json={"query": "a"}, headers=H)
            check("POST /search rejects too-short query", r_bad.status_code == 400, r_bad.text)
            r_ok = c_client.post(f"/api/jobs/{j_auto['id']}/search", json={"query": "speed backflip", "deep_scan": True, "max_clips": 4}, headers=H)
            check("POST /search queues re-search with search_only & preserves existing clips",
                  r_ok.status_code == 200 and r_ok.json()["status"] == "queued" and len(queued_reqs) == 1 and j_auto["options"].get("search_only") is True and len(j_auto["clips"]) == 1,
                  f"code={r_ok.status_code} body={r_ok.text[:200]}")
        finally:
            server._need_ai = orig_need
            server._job_slots = orig_slots
            jobs._q.put = orig_qput
    finally:
        jobs.render_one = orig_render
finally:
    brain.ask_ai = orig_ask
    ai.ready = orig_ready

# 6. UI patch verification
html_in = Path("web/index.html").read_text(encoding="utf-8").replace("\r\n", "\n")
misses = [i for i, (old, _new) in enumerate(ui_patch._PATCHES) if old not in html_in]
check("all ui_patch entries apply cleanly", not misses, f"missing={misses}")
patched_html = ui_patch.apply(html_in)
check("UI exposes composer search (#o_query), deep scan (#o_deep), mode (#o_mode), and job card search (jobsearch / togglesearch)",
      all(tok in patched_html for tok in ("id=\"o_query\"", "id=\"o_deep\"", "id=\"o_mode\"", "data-act=\"togglesearch\"", "data-act=\"jobsearch\"", "/search")))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
db.engine.dispose()
shutil.rmtree(os.environ["VCLIP_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
