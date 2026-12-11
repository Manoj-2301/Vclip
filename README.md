# VClip

Turn long videos and live streams into captioned 9:16 vertical clips, ready to post. Free and open source by **Manoj Thapa ([Manoj-2301](https://github.com/Manoj-2301/Vclip))** — run it on your own computer or server with your own AI key.

Paste a YouTube, Twitch or Kick link (or upload a file) and VClip finds the moments worth clipping, frames them in 9:16, adds word-by-word captions and a hook, and can schedule or post them straight to your connected accounts. It can also record a creator's live stream 24/7 and clip highlights while the stream is still running.

## What it does

- **Clips from any video.** Transcribes the audio locally via `sherpa-onnx`, asks an AI which moments hold attention, and renders each one with customizable templates and word-level captions.
- **Live clipping.** Records a stream into a rolling buffer (with Twitch stitched-ad skipping) and clips as it happens using loudness, unique-chatter spikes, trigger words, and the transcript.
- **Workspaces per creator.** Channels, clip settings, posting rules, templates, and an activity log for each creator you clip.
- **Posting & Scheduler.** Connect YouTube, Instagram, and TikTok via OAuth, then queue, schedule on the calendar, or auto-post finished clips with spacing and daily caps (see [DEPLOY.md](DEPLOY.md#connecting-youtube-instagram-and-tiktok)).
- **Campaigns.** Discover Content Rewards clipping campaigns, attach brand logos/rules, and auto-apply required tags.
- **Local-first or multi-user.** Opens straight into the Cinema Graphite workspace on your own machine; turn on `VCLIP_ACCOUNTS=1` on a shared server for email/Google sign-in and `/admin`.
- **Your own AI.** Gemini, OpenAI, Grok, Groq, OpenRouter, Claude, DeepSeek, Mistral, Ollama, LM Studio, or any OpenAI-compatible endpoint.

## Quick start

You need Python 3.10+ and `ffmpeg`. On Windows: `winget install Gyan.FFmpeg`. On macOS: `brew install ffmpeg`. On Linux: `sudo apt install ffmpeg`.

```bash
git clone https://github.com/Manoj-2301/Vclip
cd Vclip
pip install -r requirements.txt
python -m studio.server
```


Docker cobalt for fast render and clipping
docker app download to run the docker and cobalt in it.

### Start (or recreate after edits) :
```bash
docker compose -f deploy/cobalt/docker-compose.yml up -d --remove-orphans
```

### Restart:
```bash
docker compose -f deploy/cobalt/docker-compose.yml restart
 ```

### STOP:
```bash
docker compose -f deploy/cobalt/docker-compose.yml down
 ```

### Check status / logs:
```bash
docker compose -f deploy/cobalt/docker-compose.yml ps
docker compose -f deploy/cobalt/docker-compose.yml logs -f
```

Or on Windows, double-click `run_windows.bat`. Open `http://127.0.0.1:8765` (or your configured `PORT`).

## Tests

```bash
python tests/run.py
```

## Licence & Trademarks

Code is released under the [MIT License](LICENSE) (Copyright (c) 2026 Manoj Thapa).
The **VClip** name and brand artwork in `web/brand/` are covered separately under [TRADEMARKS.md](TRADEMARKS.md).
