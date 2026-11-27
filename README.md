# Faceless Clipping Sandbox

A local, beginner-friendly starter project based on the uploaded 22-page guide. It includes:
- Local browser dashboard and scoreboard.
- Source-video upload.
- JSON clip specs and an FFmpeg renderer for 1080x1920 / 30 fps stacked clips.
- Basic hook and creator-credit overlays, optional SRT subtitles, teaser + keep segments, and a transition flash.
- Guarded publisher validator with a dry-run manifest and duplicate ledger.
- Tracking/playbook files and a sample workflow.

## Important: rights and platform safety

This is a production **sandbox**, not a permission to repost other people's streams. A public Twitch clip URL, streamer credit, or heavy editing does not automatically grant reuse rights or make a repost eligible for recommendation/monetization. Use footage you own or have explicit permission/licensing to edit and publish. Keep proof of permission. Do not remove attribution or third-party watermarks to conceal origin. If permission is unclear, do not publish.

The PDF's example focuses on streamer facecam + gameplay and credits the streamer. This project preserves that workflow, but adds an explicit rights gate. No auto-scraping of TikTok/Instagram, no browser automation, no live publishing, no DMs, no profile edits, and no paid services are enabled. The publisher is deliberately dry-run only. This avoids accidental account actions and API misuse.

## Requirements

- Windows 10/11, macOS, or Linux.
- Python 3.10+.
- FFmpeg and FFprobe installed and available on PATH.
- For local dashboard: Python package Flask (installed by launcher).

## Start on Windows

1. Extract the ZIP.
2. Install FFmpeg if you do not already have it. Add its `bin` folder to PATH.
3. Double-click `run_windows.bat`.
4. Open http://127.0.0.1:5000 in your browser.
5. Upload a video you own or are licensed to use.
6. Open **Clip specs**, edit the generated JSON using the guide below, and click **Render**.

## Start on macOS/Linux

```bash
chmod +x run_mac_linux.sh
./run_mac_linux.sh
```
Then open http://127.0.0.1:5000.

## Prepare a source video

The renderer needs a source where facecam and gameplay are both visible in the same frame (for example, a stream recording layout). It crops two rectangles from that source and stacks them. The default rectangles are placeholders; you must change them to match your source resolution and layout.

Use FFprobe to inspect the video:
```bash
ffprobe -v error -show_entries stream=width,height -of csv=s=x:p=0 uploads/your-video.mp4
```
The rectangles use `[x, y, width, height]` in source pixels:
- `facecam`: rectangle around the facecam.
- `game`: rectangle around the gameplay.

If your source is a single gameplay video with no facecam, use the same rectangle for both only for testing, or change the workflow/layout yourself. Do not imply a creator reacted if no facecam exists.

## Edit a clip spec

Example:
```json
{
  "src": "uploads/YOUR_SOURCE.mp4",
  "out": "my_first_clip.mp4",
  "credit": "@creator (Twitch)",
  "layout": "stack",
  "facecam": [20, 20, 600, 338],
  "game": [0, 360, 1280, 720],
  "teaser": {"start": 22.4, "end": 24.9},
  "teaser_text": "GTA 6 COPS HAD OTHER PLANS",
  "keep": [[14.8, 27.8]],
  "punchlines": [],
  "subtitles": "",
  "volume": 1.0
}
```

- `teaser` is played first; `keep` ranges follow it.
- Times are seconds from the original source file.
- Ensure the teaser and keep ranges make a coherent 12-20 second result.
- Set rectangles within the source video's dimensions.
- `subtitles` may be a path to an SRT file placed in this project.
- Use exact, proofread words only. Never guess dialogue.
- The script adds the hook during the teaser, creator credit, and a brief white flash at the transition. The `punchlines` field is reserved for future manual edit work and is not yet rendered.

Run from terminal:
```bash
python clip.py data/YOUR_SPEC.json
```
Rendered MP4 files appear in `renders/`.

## Publisher dry-run

This validates caption metadata only. It never connects to Instagram or TikTok and never uploads:
```bash
python publisher.py --video renders/my_first_clip.mp4 --caption "That escalated quickly 😂 Credit: @creator (Twitch) #gta6 #gaming #funny" --credit "@creator (Twitch)" --platform both --dry-run
```
Review `data/approval_manifest.json`. Do not add live publishing without official platform APIs, explicit account-owner authorization, creator rights, and a separate review of platform rules.

## Scoreboard

Use **Log a post** in the dashboard to add metrics you manually read from each platform. Do not fabricate unavailable metrics; leave them blank. `data/scoreboard.csv` is the source of truth.

## Folders

- `uploads/` source videos (you control these).
- `renders/` finished clips.
- `proof/` permission records, source proof frames, and review images.
- `data/` specs, scoreboard, logs, and publisher dry-run ledger.

## First-run checklist

- [ ] Confirm permission/license for the source clip and any music/audio.
- [ ] Save permission evidence in `proof/`.
- [ ] Verify the game shown is actually the game in your niche; category tags/title are not proof.
- [ ] Confirm the moment is fresh and not already widely reposted.
- [ ] Write an original hook and a short caption.
- [ ] Run the render and inspect the complete output, including audio and subtitle sync.
- [ ] Credit the creator prominently.
- [ ] Get human approval before publishing.
- [ ] Log the result in the scoreboard.
