"""AI best-time post scheduler tests: analytics weighting, conflict/cap avoidance, AI selection, /best-time & /posts?auto API, and UI patches."""
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["VCLIP_DATA"] = tempfile.mkdtemp(prefix="pc-sched-")
os.environ.update(DATABASE_URL="", VCLIP_VERIFY_EMAIL="0", VCLIP_ACCOUNTS="1", VCLIP_PUBLIC_URL="https://clips.example.com")
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402
from studio import accounts, ai, auth, brain, ctx, db, jobs, posting, server, ui_patch  # noqa: E402

db.init()
fails = []


def check(name, cond, detail=""):
    ok = bool(cond)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


u, _ = auth._create("schedtest@example.com", "Sched", password_hash="x")
BASE = "https://clips.example.com"
H = {"Origin": BASE}
cl = TestClient(server.app, base_url=BASE, follow_redirects=False)
cl.cookies.set(auth.COOKIE, auth.start_session(u.id))

with ctx.as_user(u.id):
    accounts._put({"id": "yt_1", "user_id": u.id, "platform": "youtube", "name": "@SpeedShorts", "token": "t", "token_time": 9e9})
    j = jobs.create({"type": "url", "url": "https://youtube.com/watch?v=dQw4w9WgXcQ", "name": "Speed VOD"}, {}, enqueue=False)
    clip = {"id": "clip01", "status": "done", "start": 0.0, "end": 22.0, "score": 91, "title": "Crazy Backflip", "hook": "WAIT FOR IT", "file": "clip01.mp4", "cover": "clip01.jpg", "version": 1}
    j["clips"].append(clip)
    jobs.save(j)

    # 1. Default peaks without history
    rec_def = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=330, tz_name="Asia/Kolkata", use_ai=False)
    check("best_time returns future peak slot with alternatives",
          rec_def["at"] > time.time() + 10 * 60 and rec_def["source"] == "peaks" and len(rec_def["alternatives"]) >= 1,
          str(rec_def))

    # 2. Seed historical view analytics favoring 14:xx local time (tz_offset=0 for deterministic hour math)
    utc = timezone.utc
    now_utc = datetime.now(utc)
    for d_back in range(1, 5):
        hi_ts = (now_utc - timedelta(days=d_back)).replace(hour=14, minute=10, second=0, microsecond=0).timestamp()
        lo_ts = (now_utc - timedelta(days=d_back)).replace(hour=18, minute=10, second=0, microsecond=0).timestamp()
        posting._posts.append({"id": f"h_hi_{d_back}", "user": u.id, "job": "old_job", "clip": f"c_hi_{d_back}", "account": "yt_1", "platform": "youtube",
                               "status": "posted", "due_at": hi_ts, "posted_at": hi_ts, "views": 42000})
        posting._posts.append({"id": f"h_lo_{d_back}", "user": u.id, "job": "old_job", "clip": f"c_lo_{d_back}", "account": "yt_1", "platform": "youtube",
                               "status": "posted", "due_at": lo_ts, "posted_at": lo_ts, "views": 350})
    posting._save()

    rec_an = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=0, use_ai=False)
    check("best_time learns highest-view hour from real post history",
          rec_an["source"] == "analytics" and rec_an["hour"] == 14,
          f"picked={rec_an}")

    # 3. Conflict avoidance: occupy the chosen slot and confirm next pick shifts away (>= 90m)
    posting._posts.append({"id": "busy_slot", "user": u.id, "account": "yt_1", "platform": "youtube",
                           "status": "scheduled", "due_at": rec_an["at"], "job": j["id"], "clip": "other"})
    posting._save()
    rec_noclash = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=0, use_ai=False)
    check("best_time avoids already scheduled slot by >= 90 minutes",
          abs(rec_noclash["at"] - rec_an["at"]) >= 90 * 60,
          f"first={rec_an['at']} next={rec_noclash['at']}")

    # 4. Daily cap avoidance: fill all remaining day_limit slots on rec_noclash's day
    d0 = rec_noclash["day_ts"]
    for idx in range(5):
        posting._posts.append({"id": f"cap_{idx}", "user": u.id, "account": "yt_1", "platform": "youtube",
                               "status": "scheduled", "due_at": d0 + 3600 * (idx + 1), "job": j["id"], "clip": f"c_{idx}"})
    posting._save()
    rec_nextday = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=0, use_ai=False)
    check("best_time skips full day when platform day_limit is reached",
          rec_nextday["day_ts"] != d0,
          f"full_day={d0} picked_day={rec_nextday['day_ts']}")

    # 5. AI ranking + graceful fallback
    orig_ready, orig_ask = ai.ready, brain.ask_ai
    try:
        ai.ready = lambda: True
        brain.ask_ai = lambda *a, **kw: ({"best_index": 1, "reason": "Audience surges late evening for Shorts."}, "mock", 12)
        rec_ai = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=0, use_ai=True)
        check("best_time applies AI choice & tailored reason",
              rec_ai["source"] == "analytics+ai" and "Audience surges" in rec_ai["reason"],
              str(rec_ai))

        def boom(*a, **kw):
            raise RuntimeError("AI down")
        brain.ask_ai = boom
        rec_fb = posting.best_time(["yt_1"], job=j, clip=clip, tz_offset_min=0, use_ai=True)
        check("best_time falls back safely when AI raises",
              rec_fb["at"] > time.time() and rec_fb["source"] == "analytics", str(rec_fb))
    finally:
        ai.ready, brain.ask_ai = orig_ready, orig_ask

# 6. HTTP API tests (/api/posts/best-time and /api/posts with auto=True)
orig_ready, orig_ask = ai.ready, brain.ask_ai
ai.ready = lambda: False
try:
    r_bt = cl.post("/api/posts/best-time", json={"job": j["id"], "clip": "clip01", "accounts": ["yt_1"], "tz_offset": 330, "tz_name": "Asia/Kolkata"}, headers=H)
    check("POST /api/posts/best-time returns recommendation",
          r_bt.status_code == 200 and r_bt.json().get("at") and r_bt.json().get("label") and r_bt.json().get("reason"),
          r_bt.text)

    r_auto = cl.post("/api/posts", json={"job": j["id"], "clip": "clip01", "accounts": ["yt_1"], "auto": True, "tz_offset": 330}, headers=H)
    check("POST /api/posts auto=True schedules at AI-picked time",
          r_auto.status_code == 200 and r_auto.json().get("queued") == 1 and r_auto.json().get("due_at") > time.time(),
          r_auto.text)
finally:
    ai.ready, brain.ask_ai = orig_ready, orig_ask

# 7. Native YouTube publishAt scheduling, move/post_now/cancel sync, and /api/jobs/{jid}/schedule-all
with ctx.as_user(u.id):
    # Create a multi-clip video for batch scheduling & native YouTube upload tests
    j2 = jobs.create({"type": "url", "url": "https://youtube.com/watch?v=9bZkp7q19f0", "name": "Batch VOD"}, {}, enqueue=False)
    for k in range(1, 4):
        mp4 = Path(j2["dir"]) / "clips" / f"clip0{k}.mp4"
        mp4.parent.mkdir(parents=True, exist_ok=True)
        mp4.write_bytes(b"mp4data")
        j2["clips"].append({"id": f"clip0{k}", "status": "done", "start": 0.0, "end": 20.0,
                            "score": 88 - k, "title": f"Moment {k}", "hook": f"Hook {k}",
                            "file": mp4.name, "cover": f"clip0{k}.jpg", "version": 1})
    j2["clips"].append({"id": "clip04", "status": "done", "start": 0.0, "end": 20.0, "score": 80,
                        "title": "Blocked", "hook": "No", "needs_review": True, "file": "clip03.mp4", "cover": "clip03.jpg", "version": 1})
    jobs.save(j2)

    orig_yt_token = accounts._yt_token
    orig_hpost = accounts.httpx.post
    orig_hput = accounts.httpx.put
    orig_hdel = accounts.httpx.delete
    yt_calls = []

    class _FakeResp:
        headers = {"Location": "https://upload.example.com/1"}
        def __init__(self, payload=None, status_code=200):
            self._p = payload or {"id": "yt_vid_999"}
            self.status_code = status_code
            self.text = json.dumps(self._p)
        def json(self):
            return self._p

    try:
        accounts._yt_token = lambda acc: "tok"
        accounts.httpx.post = lambda url, **kw: (yt_calls.append(("post", kw.get("json"))), _FakeResp())[1]
        accounts.httpx.put = lambda url, **kw: (yt_calls.append(("put", kw.get("json"))), _FakeResp({"id": "yt_vid_999"}))[1]
        accounts.httpx.delete = lambda url, **kw: (yt_calls.append(("delete", kw.get("params"))), _FakeResp())[1]

        # Test batch schedule-all API (schedules 3 clips, skips clip04 needing review, spreads slots across days/peaks)
        ai.ready = lambda: False
        r_all = cl.post(f"/api/jobs/{j2['id']}/schedule-all", json={"accounts": ["yt_1"], "mode": "ai", "tz_offset": 0}, headers=H)
        check("POST /api/jobs/{jid}/schedule-all schedules eligible clips & skips flagged",
              r_all.status_code == 200 and r_all.json().get("clips") == 3 and r_all.json().get("skipped_review") == 1
              and all(s["yt_pending"] for s in r_all.json().get("slots", [])),
              r_all.text)

        # Verify distinct slots >= 90 min apart on all 3 scheduled clips
        dues = sorted(s["due_at"] for s in r_all.json()["slots"])
        check("schedule-all spaces clips cleanly (>= 90m apart)",
              all(dues[i + 1] - dues[i] >= 90 * 60 for i in range(len(dues) - 1)), str(dues))

        # Trigger _post on one pending YouTube future post -> sends privacyStatus=private + publishAt directly to YouTube
        p_first = next(p for p in posting._mine() if p.get("job") == j2["id"] and p.get("yt_stage") == "pending")
        posting._post(p_first)
        post_meta = next((pl for kind, pl in yt_calls if kind == "post"), {})
        check("YouTube native upload sets privacyStatus=private and publishAt ISO timestamp",
              post_meta.get("status", {}).get("privacyStatus") == "private"
              and str(post_meta.get("status", {}).get("publishAt", "")).endswith("Z")
              and p_first["status"] == "scheduled" and p_first.get("yt_native") is True and p_first.get("remote_id") == "yt_vid_999",
              f"meta={post_meta} p={p_first}")

        # Move / Reschedule updates YouTube directly
        new_t = p_first["due_at"] + 7200
        posting.move(p_first["id"], new_t)
        resched = [pl for kind, pr in [] for kind, pl in []] if False else [pl for kind, pl in yt_calls if kind == "put" and pl and pl.get("id") == "yt_vid_999"]
        check("posting.move syncs publishAt directly with YouTube", len(resched) == 1 and resched[0]["status"]["privacyStatus"] == "private", str(resched))

        # Cancel via HTTP API deletes scheduled unpublished video on YouTube and reports yt_deleted=True
        r_can = cl.post(f"/api/posts/{p_first['id']}/cancel", headers=H)
        dels = [pr for kind, pr in yt_calls if kind == "delete"]
        check("POST /cancel deletes scheduled unpublished video on YouTube & returns yt_deleted=True",
              r_can.status_code == 200 and r_can.json().get("yt_deleted") is True and dels == [{"id": "yt_vid_999"}],
              f"resp={r_can.text} dels={dels}")

        # If YouTube returns 403 on delete (old token without force-ssl), cancel still succeeds locally with warning note
        p_second = next(p for p in posting._mine() if p.get("job") == j2["id"] and p.get("id") != p_first["id"] and p["status"] == "scheduled")
        posting._post(p_second)
        p_third = next(p for p in posting._mine() if p.get("job") == j2["id"] and p["id"] not in (p_first["id"], p_second["id"]) and p["status"] == "scheduled")
        posting._post(p_third)
        accounts.httpx.delete = lambda url, **kw: _FakeResp({"error": {"message": "insufficientPermissions"}}, status_code=403)
        r_can403 = cl.post(f"/api/posts/{p_third['id']}/cancel", headers=H)
        check("POST /cancel returns clear note if YouTube rejects remote delete",
              r_can403.status_code == 200 and r_can403.json().get("yt_deleted") is False and "YouTube Studio" in (r_can403.json().get("note") or ""),
              r_can403.text)
        check("YT_SCOPES includes youtube.force-ssl for remote cancel/delete", "youtube.force-ssl" in accounts.YT_SCOPES)

        # post_now on a yt_native post flips YouTube privacyStatus=public directly
        posting.post_now(p_second["id"])
        pub_now = [pl for kind, pl in yt_calls if kind == "put" and pl and pl.get("status", {}).get("privacyStatus") == "public"]
        check("posting.post_now flips YouTube privacyStatus=public immediately", len(pub_now) == 1 and p_second["status"] == "posted", str(pub_now))
    finally:
        accounts._yt_token = orig_yt_token
        accounts.httpx.post = orig_hpost
        accounts.httpx.put = orig_hput
        accounts.httpx.delete = orig_hdel

# 8. UI patch verification
html_in = Path("web/index.html").read_text(encoding="utf-8").replace("\r\n", "\n")
misses = [i for i, (o, _) in enumerate(ui_patch._PATCHES) if o not in html_in]
check("all ui_patch entries apply cleanly", not misses, f"missing={misses}")
patched = ui_patch.apply(html_in)
check("UI renders Best time (AI), job Schedule button (schjob), /schedule-all, and YouTube scheduled label",
      all(tok in patched for tok in ("Best time (AI)", "cdDrawAi", "cdFetchBestTime", "/api/posts/best-time", "schbest", "pickaislot", "schjob", "schjobgo", "/schedule-all", "Scheduled on YouTube")))

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
db.engine.dispose()
shutil.rmtree(os.environ["VCLIP_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
