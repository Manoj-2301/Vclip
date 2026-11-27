"""Guarded publisher stub. This sandbox intentionally never posts automatically.
Use --dry-run to validate metadata and create an approval manifest.
"""
import argparse, json, re, hashlib
from pathlib import Path
from datetime import datetime, timezone

BASE=Path(__file__).resolve().parent
LEDGER=BASE/"data"/"publisher_ledger.json"
BLOCKED={"official","leak","leaks","early access","early-play","giveaway","free copy"}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--video",required=True); p.add_argument("--caption",required=True)
    p.add_argument("--platform",choices=["instagram","tiktok","both"],default="both")
    p.add_argument("--credit",required=True); p.add_argument("--dry-run",action="store_true")
    p.add_argument("--scheduled-time",default="")
    a=p.parse_args()
    video=(BASE/a.video).resolve()
    if not video.exists(): raise SystemExit("Video file does not exist.")
    caption=a.caption.strip()
    if not a.credit.strip() or a.credit.lower() not in caption.lower(): raise SystemExit("Caption must include the exact creator credit.")
    if "—" in caption: raise SystemExit("Em dash is not allowed by the guide's publisher rules.")
    if len(re.findall(r"#\w+",caption))>5: raise SystemExit("Maximum 5 hashtags.")
    low=caption.lower()
    if any(word in low for word in BLOCKED): raise SystemExit("Caption contains a blocked term.")
    digest=hashlib.sha256(video.read_bytes()).hexdigest()
    ledger=json.loads(LEDGER.read_text()) if LEDGER.exists() else []
    if any(x.get("sha256")==digest and x.get("platform")==a.platform for x in ledger):
        raise SystemExit("Duplicate submission blocked by ledger.")
    manifest={"sha256":digest,"video":str(video.relative_to(BASE)),"platform":a.platform,
      "caption":caption,"credit":a.credit,"scheduled_time":a.scheduled_time,
      "created_at":datetime.now(timezone.utc).isoformat(),"status":"DRY_RUN_ONLY"}
    if not a.dry_run:
        raise SystemExit("Safety lock: this sandbox has no live-post mode. Run with --dry-run to create a review manifest.")
    ledger.append(manifest); LEDGER.write_text(json.dumps(ledger,indent=2))
    out=BASE/"data"/"approval_manifest.json"; out.write_text(json.dumps(manifest,indent=2))
    print(f"Validated only. No upload or post occurred. Manifest: {out.relative_to(BASE)}")
if __name__=="__main__": main()
