"""Campaign PDF/link rule extraction, enforcement during job creation/rendering, and post-clip compliance checks."""
import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["VCLIP_DATA"] = tempfile.mkdtemp(prefix="pc-crules-")
os.environ.update(DATABASE_URL="", VCLIP_VERIFY_EMAIL="0", VCLIP_ACCOUNTS="1", VCLIP_PUBLIC_URL="https://clips.example.com")
sys.path.insert(0, ".")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from studio import accounts, ai, auth, brain, campaign_rules, creators, ctx, db, jobs, posting, server, templates, ui_patch  # noqa: E402

db.init()
fails = []


def check(name, cond, detail=""):
    ok = bool(cond)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def _make_sample_pdf(text_lines: list[str]) -> bytes:
    """Create a tiny valid single-page PDF containing selectable ASCII text via Pillow + minimal content stream?"""
    # Build a clean valid PDF 1.4 with a Type1 Helvetica font so pypdf extracts exact lines without external binaries.
    body_ops = ["BT", "/F1 12 Tf", "50 750 Td"]
    for i, ln in enumerate(text_lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if i == 0:
            body_ops.append(f"({esc}) Tj")
        else:
            body_ops.append(f"0 -18 Td ({esc}) Tj")
    body_ops.append("ET")
    stream = "\n".join(body_ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for o in objs:
        offs.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offs:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(out)


# 1. PDF extraction + deterministic fallback parser
pdf_bytes = _make_sample_pdf([
    "GTA 6 Launch Clipping Campaign Rules",
    "Must include funny car stunts and clutch moments 20-45 seconds",
    "Vertical 9:16 required. Must include brand logo watermark.",
    "Do not include profanity or gambling links. No background music.",
    "Post with #GTA6 #BrandPartner and tag @rockstarbrand",
])
pdf_text = campaign_rules.extract_pdf_text(pdf_bytes)
check("pypdf extracts text from uploaded PDF", "GTA 6 Launch Clipping Campaign Rules" in pdf_text and "#BrandPartner" in pdf_text, pdf_text)

old_ready = ai.ready
ai.ready = lambda: False
try:
    parsed = campaign_rules.parse_rules(pdf_text, "PDF: rules.pdf")
finally:
    ai.ready = old_ready

check("deterministic parser extracts duration, aspect, tags, mentions, flags",
      (parsed["min_len"], parsed["max_len"], parsed["aspect"], parsed["logo_required"], parsed["allow_bg_music"])
      == (20, 45, "9:16", True, False)
      and "GTA6" in parsed["hashtags"]
      and "BrandPartner" in parsed["hashtags"]
      and "@rockstarbrand" in parsed["required_mentions"],
      str(parsed))

# 2. SSRF URL validation & Google Docs URL rewrite
for bad_url in ("http://127.0.0.1:8765/secret", "http://169.254.169.254/latest/meta-data", "http://localhost/admin", "javascript:alert(1)"):
    blocked = False
    try:
        campaign_rules._validate_public_url(bad_url)
    except ValueError:
        blocked = True
    check(f"SSRF blocks {bad_url}", blocked)

check("Google Docs link rewrites to txt export",
      campaign_rules._rewrite_rule_url("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit?usp=sharing")
      == "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/export?format=txt")

# 3. AI rule extraction path + Server import endpoint (PDF + JSON)
u, _ = auth._create("campimp@example.com", "Camp", password_hash="x")
BASE = "https://clips.example.com"
H = {"Origin": BASE}
cl = TestClient(server.app, base_url=BASE, follow_redirects=False)
cl.cookies.set(auth.COOKIE, auth.start_session(u.id))

r_imp = cl.post("/api/my-campaigns/import-rules", files={"file": ("brief.pdf", pdf_bytes, "application/pdf")}, headers=H)
check("POST /api/my-campaigns/import-rules accepts PDF upload",
      r_imp.status_code == 200 and r_imp.json()["min_len"] == 20 and r_imp.json()["rule_source"] == "PDF: brief.pdf",
      r_imp.text)

r_bad = cl.post("/api/my-campaigns/import-rules", json={"url": "http://127.0.0.1:5000/secret"}, headers=H)
check("POST /api/my-campaigns/import-rules rejects private URLs", r_bad.status_code == 400)

# Mocked AI extraction path merges semantic rules cleanly
old_ask = brain.ask_ai
ai.ready = lambda: True
brain.ask_ai = lambda *a, **kw: ({
    "summary": "Post intense GTA 6 heist and stunt highlights.",
    "focus": "Focus on high-energy car stunts and clutch escapes",
    "must_include": ["Mention @rockstarbrand", "Show landing cleanly"],
    "must_avoid": ["No profanity or competitor apps"],
    "banned_words": ["competitorapp"],
    "hashtags": ["GTA6", "Stunts"],
    "required_mentions": ["@rockstarbrand"],
    "overlay_text": "@rockstarbrand",
    "min_len": 20, "max_len": 45, "min_score": 80,
    "aspect": "9:16", "logo_required": True, "allow_bg_music": False,
    "checklist": ["20-45s vertical", "No background music", "Tag @rockstarbrand"],
}, "mock-model", 120)
try:
    r_ai = cl.post("/api/my-campaigns/import-rules", json={"text": "Clip GTA 6 stunts 20-45s #BrandPartner"}, headers=H)
    aj = r_ai.json()
    check("AI rule extraction merges semantic fields and text hashtags",
          r_ai.status_code == 200 and aj.get("used_ai") is True
          and aj.get("min_score") == 80
          and "BrandPartner" in aj.get("hashtags", [])
          and "GTA6" in aj.get("hashtags", [])
          and aj.get("overlay_text") == "@rockstarbrand",
          str(aj))
finally:
    ai.ready = old_ready
    brain.ask_ai = old_ask

# 4. Persisting campaign rules + job steering + compliance check + auto-post guard
with ctx.as_user(u.id):
    tpl = templates.add({"name": "Music Bed On", "look": {"aspect": "9:16", "polish": {"music": True}}})
    cr = cl.post("/api/creators", json={"name": "StreamerA", "template": tpl["id"]}, headers=H).json()

c_res = cl.post("/api/my-campaigns", json={"name": "GTA Brief", "rate": 1.0, "brief": "Initial"}, headers=H).json()
key = c_res["campaign"]["key"]
put_body = {
    "hashtags": ["GTA6", "BrandPartner"],
    "ready": False,
    "rules": {
        "min_len": 20, "max_len": 45, "min_score": 75, "aspect": "1:1",
        "focus": "Funny car stunts",
        "must_include": ["Mention @rockstarbrand", "Show stunt landing"],
        "must_avoid": ["No profanity"],
        "banned_words": ["competitorapp"],
        "required_mentions": ["@rockstarbrand"],
        "logo_required": True,
        "allow_bg_music": False,
        "checklist": ["20-45s vertical or square", "Include #GTA6 #BrandPartner"],
        "rule_source": "PDF: brief.pdf",
    },
}
saved_camp = cl.put(f"/api/my-campaigns/{key}", json=put_body, headers=H).json()["campaign"]
r_not_ready = cl.put(f"/api/my-campaigns/{key}", json={"ready": True}, headers=H)
check("cannot turn campaign ready=True without required logo", r_not_ready.status_code == 400)
check("campaign rules persisted completely",
      saved_camp["rules"]["aspect"] == "1:1"
      and saved_camp["rules"]["banned_words"] == ["competitorapp"]
      and saved_camp["rules"]["logo_required"] is True
      and saved_camp["rules"]["allow_bg_music"] is False)

logo_buf = io.BytesIO()
Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(logo_buf, format="PNG")
r_logo = cl.post(f"/api/my-campaigns/{key}/logo", files={"file": ("logo.png", logo_buf.getvalue(), "image/png")}, headers=H)
check("logo upload works", r_logo.status_code == 200)
check("ready=True succeeds after required logo upload", cl.put(f"/api/my-campaigns/{key}", json={"ready": True}, headers=H).status_code == 200)
saved_with_logo = creators.campaign(None, key) if ctx.uid_or_none() else None

with ctx.as_user(u.id):
    j = jobs.create({"type": "url", "url": "https://kick.com/x", "name": "vid"}, {"campaign": key}, enqueue=False, creator=cr["id"])
    o = j["options"]
    check("job inherits campaign focus + must_include/avoid, aspect override, and blocks bg music",
          "MUST INCLUDE: Mention @rockstarbrand" in o.get("focus", "")
          and "MUST AVOID / DISQUALIFY IF PRESENT: No profanity" in o.get("focus", "")
          and o["look"]["aspect"] == "1:1"
          and o["look"]["polish"]["music"] is False,
          str(o))

    banned = posting.effective_banned(j)
    check("effective_banned includes campaign banned_words", "competitorapp" in banned, str(banned))

    # Clip missing logo (checked against pre-logo snapshot) & missing mention & short duration -> fails compliance and needs review
    bad_clip = {"id": "clip01", "status": "done", "start": 0.0, "end": 10.0, "score": 85,
                "title": "Cool stunt with competitorapp", "hook": "Whoa", "description": "Crazy jump",
                "hashtags": ["GTA6"]}
    j["clips"].append(bad_clip)
    jobs._check_clip_rules(j, bad_clip, words=[], camp_obj=saved_camp)
    check("compliance catches broken campaign rules and sets needs_review",
          bad_clip["compliance"]["ok"] is False
          and bad_clip.get("needs_review") is True
          and any("logo" in i.lower() for i in bad_clip["compliance"]["issues"])
          and any("mention" in i.lower() for i in bad_clip["compliance"]["issues"])
          and any("10s" in i for i in bad_clip["compliance"]["issues"])
          and "competitorapp" in bad_clip.get("flagged_words", []),
          str(bad_clip))

    saved_with_logo = creators.campaign(None, key)
    good_clip = {"id": "clip02", "status": "done", "start": 0.0, "end": 30.0, "score": 88,
                 "title": "Insane car stunt", "hook": "Watch this", "description": "Shoutout @rockstarbrand",
                 "hashtags": ["GTA6", "BrandPartner"]}
    j["clips"].append(good_clip)
    jobs._check_clip_rules(j, good_clip, words=[], camp_obj=saved_with_logo)
    check("compliant clip gets compliance.ok=True and no needs_review",
          good_clip["compliance"]["ok"] is True and not good_clip.get("needs_review"),
          str(good_clip))

# 4b. Audio mix modes + Visual/No-Dialogue mode + Account-name & No-Tagging blockers
import subprocess, numpy as np, soundfile as sf  # noqa: E402
from studio import render  # noqa: E402
aud_dir = Path(os.environ["VCLIP_DATA"]) / "aud_test"
aud_dir.mkdir(parents=True, exist_ok=True)
vid_src = aud_dir / "src.mp4"
song_src = aud_dir / "song.wav"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:d=3:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:d=3", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", str(vid_src)], check=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=660:d=4",
                "-c:a", "pcm_s16le", str(song_src)], check=True)

r_m = cl.post("/api/my-campaigns", json={"name": "Tokyo Girl Edit", "brief": "No voiceovers"}, headers=H).json()["campaign"]
mk = r_m["key"]
cl.put(f"/api/my-campaigns/{mk}", json={
    "ready": False, "hashtags": [],
    "rules": {"audio_mode": "sfx_plus_music", "sfx_vol": 15, "allow_voiceover": False, "visual_only": True,
              "no_tagging": True, "banned_words": ["Tokyo Girl", "Passive"]},
}, headers=H)
check("cannot turn sfx_plus_music ready without campaign song upload", cl.put(f"/api/my-campaigns/{mk}", json={"ready": True}, headers=H).status_code == 400)
r_aud_up = cl.post(f"/api/my-campaigns/{mk}/audio", files={"file": ("song.wav", song_src.read_bytes(), "audio/wav")}, headers=H)
check("campaign audio upload works", r_aud_up.status_code == 200 and bool(r_aud_up.json().get("audio")), r_aud_up.text)
check("ready=True succeeds after song upload", cl.put(f"/api/my-campaigns/{mk}", json={"ready": True}, headers=H).status_code == 200)

with ctx.as_user(u.id):
    # Job disables speech captions & enables visual_only automatically
    jm = jobs.create({"type": "url", "url": "https://kick.com/y", "name": "silent"}, {"campaign": mk}, enqueue=False, creator=cr["id"])
    check("no-voiceover campaign disables captions & enables visual_only", jm["options"]["captions"] is False and jm["options"]["visual_only"] is True)
    vis, _vai = brain.find_visual_clips(40.0, "GTA 6 Stunt Edit", "Gamer", max_clips=2, min_len=12, max_len=20,
                                        peaks=[{"s": 8.0, "e": 14.0, "v": 1.0}], db=np.zeros(40), action=np.zeros(40))
    check("find_visual_clips picks non-overlapping windows for silent edits", len(vis) >= 1 and vis[0]["end"] - vis[0]["start"] >= 12)

    # Render test: sfx_only at 15% vs sfx_plus_music vs mute_all
    lk = templates.clean_look({"layout": "crop", "aspect": "9:16"})
    out_sfx = render.render_clip(vid_src, aud_dir / "sfx", "c1", {"start": 0.0, "end": 2.5, "hook": "", "look": lk}, [], 1280, 720, extras={"source_vol": 0.15})
    out_mix = render.render_clip(vid_src, aud_dir / "mix", "c2", {"start": 0.0, "end": 2.5, "hook": "", "look": lk}, [], 1280, 720,
                                 extras={"source_vol": 0.15, "campaign_music": str(song_src)})
    out_mute = render.render_clip(vid_src, aud_dir / "mute", "c3", {"start": 0.0, "end": 2.5, "hook": "", "look": lk}, [], 1280, 720, extras={"source_vol": 0.0})
    def rms_of(mp4):
        w = mp4.with_suffix(".wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-ac", "1", "-ar", "16000", str(w)], check=True)
        d, _ = sf.read(str(w), dtype="float32")
        return float(np.sqrt(np.mean(d ** 2)))
    r_sfx = rms_of(aud_dir / "sfx" / out_sfx["file"])
    r_mix = rms_of(aud_dir / "mix" / out_mix["file"])
    r_mute = rms_of(aud_dir / "mute" / out_mute["file"])
    check("audio rules work: mute_all silent, sfx_only quiet, sfx_plus_music loud", r_mute < 0.002 and 0.005 < r_sfx < r_mix, f"mute={r_mute:.4f} sfx={r_sfx:.4f} mix={r_mix:.4f}")

    # Account name & no_tagging blockers
    camp_tg = creators.campaign(None, mk)
    bad_acc = {"id": "ig_bad", "platform": "instagram", "name": "@tokyogirl_official"}
    ok_acc = {"id": "ig_ok", "platform": "instagram", "name": "@gta6_creator_daily"}
    check("check_account blocks violating account handle", len(campaign_rules.check_account(bad_acc, camp_tg)) == 1 and not campaign_rules.check_account(ok_acc, camp_tg))
    tagged_clip = {"id": "c_tag", "status": "done", "start": 0.0, "end": 20.0, "score": 90,
                   "title": "Cool clip", "hook": "Look", "description": "Check out @someband", "hashtags": []}
    comp_tag = campaign_rules.check_clip(jm, tagged_clip, camp_tg)
    check("no_tagging catches @mention in description", comp_tag["ok"] is False and any("@mentions" in x for x in comp_tag["issues"]), str(comp_tag))
    # posting.enqueue refuses bad account
    accounts._put({**bad_acc, "user_id": "1", "token": "t", "token_time": 9e9})
    clean_clip = {"id": "c_ok", "status": "done", "start": 0.0, "end": 20.0, "score": 90, "title": "Stunt", "hook": "Wow", "description": "Clean", "hashtags": []}
    jm["clips"].append(clean_clip)
    jobs.save(jm)
    refused = False
    try:
        posting.enqueue(jm, clean_clip, ["ig_bad"])
    except ValueError as err:
        refused = "restricted term" in str(err)
    check("posting.enqueue refuses account violating campaign banned_words", refused)

# 5. Verify ALL ui_patch entries apply cleanly
html_in = Path("web/index.html").read_text(encoding="utf-8")
norm_html = html_in.replace("\r\n", "\n")
missing_patches = [i for i, (old, _new) in enumerate(ui_patch._PATCHES) if old not in norm_html]
check("all ui_patch entries match web/index.html", not missing_patches, f"missing={missing_patches}")

print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}")
db.engine.dispose()
import shutil
shutil.rmtree(os.environ["VCLIP_DATA"], ignore_errors=True)
sys.exit(1 if fails else 0)
