"""Video ingestion: YouTube RSS channel scanner + smart H.264 yt-dlp downloader."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import requests
from defusedxml import ElementTree as ET

RSS_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
_ATOM_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
}


def extract_video_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([0-9A-Za-z_-]{11})", url or "")
    return m.group(1) if m else None


def _base_ydl_opts(
    *,
    cookies_file: str | None = None,
    cookies_browser: str | None = None,
    proxy: str | None = None,
    geo_bypass: bool = False,
) -> dict[str, Any]:
    opts: dict[str, Any] = {"quiet": True, "no_warnings": True}
    if shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}
    if cookies_file:
        opts["cookiefile"] = cookies_file
    if cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
    if proxy:
        opts["proxy"] = proxy
    if geo_bypass:
        opts["geo_bypass"] = True
    return opts


_SESSION_STATE = {"ipv4_only": False}


def _extract_with_fallback(url: str, base_opts: dict[str, Any], *, download: bool = False) -> dict[str, Any]:
    """Run yt-dlp extract_info with IPv4 fallback + player_client fallback on bot check."""
    import yt_dlp

    # Try ordinary vs forced IPv4 first (matches clipperbotgithub's ytdlp_common),
    # then mobile/TV player_client fallbacks over IPv4.
    if _SESSION_STATE["ipv4_only"]:
        attempts: list[tuple[str | None, list[str] | None]] = [
            ("0.0.0.0", None),
            (None, None),
            ("0.0.0.0", ["android_vr"]),
            ("0.0.0.0", ["tv"]),
            ("0.0.0.0", ["ios"]),
        ]
    else:
        attempts = [
            (None, None),
            ("0.0.0.0", None),
            ("0.0.0.0", ["android_vr"]),
            ("0.0.0.0", ["tv"]),
            ("0.0.0.0", ["ios"]),
        ]

    last_exc: Exception | None = None
    for src_addr, client in attempts:
        opts = dict(base_opts)
        if src_addr is not None:
            opts["source_address"] = src_addr
        if client is not None:
            ea = dict(opts.get("extractor_args") or {})
            yt_args = dict(ea.get("youtube") or {})
            yt_args["player_client"] = client
            ea["youtube"] = yt_args
            opts["extractor_args"] = ea
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=download)
                if info is not None:
                    if src_addr == "0.0.0.0" and client is None:
                        _SESSION_STATE["ipv4_only"] = True
                    if download:
                        target = Path(ydl.prepare_filename(info))
                        info["_resolved_path"] = str(target)
                    return info
        except yt_dlp.utils.DownloadError as exc:
            last_exc = exc
            msg = str(exc).lower()
            if "sign in to confirm you" in msg or "not a bot" in msg or "403" in msg or "forbidden" in msg:
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("yt-dlp returned no metadata")


def resolve_channel(query: str) -> dict[str, str]:
    """Resolve @handle, channel URL, video URL, or UC... channel_id into {channel_id, name}."""
    q = (query or "").strip().strip('"')
    if not q:
        raise ValueError("Channel query cannot be empty")

    if re.fullmatch(r"UC[0-9A-Za-z_-]{22}", q):
        return {"channel_id": q, "name": _channel_name_from_rss(q)}

    if q.startswith("@"):
        url = f"https://www.youtube.com/{q}"
    elif q.startswith(("http://", "https://")):
        url = q
    elif re.fullmatch(r"[\w.-]+", q):
        url = f"https://www.youtube.com/@{q}"
    else:
        raise ValueError(f"Cannot interpret {query!r} as a YouTube channel handle, URL, or UC... ID")

    opts = {**_base_ydl_opts(), "extract_flat": True, "playlist_items": "1"}
    try:
        info = _extract_with_fallback(url, opts, download=False)
        channel_id = info.get("channel_id") or info.get("uploader_id") or ""
        name = info.get("channel") or info.get("uploader") or info.get("title") or channel_id
    except Exception:
        # Fallback: scrape channelId directly from YouTube HTML (avoids yt-dlp bot check)
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=15,
        )
        resp.raise_for_status()
        m = re.search(r'"(?:channelId|externalId)"\s*:\s*"(UC[0-9A-Za-z_-]{22})"', resp.text)
        if not m:
            m = re.search(r'itemprop="identifier"\s+content="(UC[0-9A-Za-z_-]{22})"', resp.text)
        channel_id = m.group(1) if m else ""
        name = _channel_name_from_rss(channel_id) if channel_id else ""

    if not channel_id.startswith("UC"):
        raise ValueError(f"Could not resolve a channel ID from {query!r}")
    return {"channel_id": channel_id, "name": name}


def _channel_name_from_rss(channel_id: str) -> str:
    try:
        resp = requests.get(RSS_URL.format(channel_id), timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        return root.findtext("atom:title", default=channel_id, namespaces=_ATOM_NS)
    except Exception:
        return channel_id


def poll_youtube_rss(channel_query: str, limit: int = 12) -> dict[str, Any]:
    """Scan a YouTube channel's RSS feed (free, zero API quota) for recent uploads."""
    chan = resolve_channel(channel_query)
    resp = requests.get(RSS_URL.format(chan["channel_id"]), timeout=20)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)

    entries: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", _ATOM_NS)[:limit]:
        vid = entry.findtext("yt:videoId", default="", namespaces=_ATOM_NS)
        if not vid:
            continue
        link = entry.find("atom:link", _ATOM_NS)
        href = link.get("href", "") if link is not None else ""
        entries.append(
            {
                "video_id": vid,
                "title": entry.findtext("atom:title", default="", namespaces=_ATOM_NS),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "published": entry.findtext("atom:published", default="", namespaces=_ATOM_NS),
                "short": "/shorts/" in href,
            }
        )
    return {"channel": chan, "videos": entries}


def _friendly_dl_error(msg: str) -> str | None:
    if "Could not copy" in msg and "cookie database" in msg:
        return (
            "Windows locked that browser's cookie database because the browser is still running "
            "(including background processes). Switch Browser Cookies to 'Firefox', or export a "
            "cookies.txt file, or set Browser Cookies back to 'Auto Bypass (No Cookies)'."
        )
    if "403" in msg or "Forbidden" in msg:
        return (
            "YouTube returned HTTP 403 Forbidden. Try passing a cookies.txt file, "
            "enabling Geo-Bypass, turning off VPN, or using a different network."
        )
    if "confirm your age" in msg or "age-restricted" in msg.lower():
        return "This video is age-restricted. Supply a YouTube cookies.txt file to download it."
    if "Sign in to confirm you're not a bot" in msg or "bot" in msg.lower():
        return "YouTube flagged this network as a bot. Supply a fresh cookies.txt file or wait and retry."
    return None


def download_video(
    url: str,
    out_dir: Path,
    file_id: str,
    *,
    quality: str = "1080p",
    start_sec: float | None = None,
    duration_sec: float | None = None,
    cookies_file: str | None = None,
    cookies_browser: str | None = None,
    proxy: str | None = None,
    geo_bypass: bool = False,
) -> dict[str, Any]:
    """Download YouTube/Twitch/Kick video preferring H.264 (avc1) over AV1 for fast decoding.

    Supports optional section-only download when start_sec and duration_sec are given.
    """
    import yt_dlp

    out_dir.mkdir(parents=True, exist_ok=True)
    height_cap = {"720p": 720, "1080p": 1080, "1440p": 1440, "2160p": 2160}.get(quality, 1080)

    if quality == "best":
        fmt = "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*[vcodec!^=av01]+ba[ext=m4a]/bv*+ba/b"
    else:
        fmt = (
            f"bv*[height<={height_cap}][vcodec^=avc1]+ba[ext=m4a]"
            f"/bv*[height<={height_cap}][ext=mp4][vcodec!^=av01]+ba[ext=m4a]"
            f"/bv*[height<={height_cap}]+ba/b[height<={height_cap}]/b"
        )

    probe_opts = {
        **_base_ydl_opts(
            cookies_file=cookies_file,
            cookies_browser=cookies_browser,
            proxy=proxy,
            geo_bypass=geo_bypass,
        ),
        "format": fmt,
        "noplaylist": True,
    }

    try:
        probe_info = _extract_with_fallback(url, probe_opts, download=False)
    except yt_dlp.utils.DownloadError as exc:
        friendly = _friendly_dl_error(str(exc))
        raise RuntimeError(friendly or str(exc)) from exc

    if probe_info.get("is_live"):
        raise RuntimeError("This is an active live stream. Wait until the VOD finishes before clipping.")

    target = out_dir / f"{file_id}.mp4"
    used_section = False

    # Fast path for section downloads: seek directly on the resolved stream URLs via FFmpeg
    if start_sec is not None and duration_sec is not None and start_sec >= 0 and duration_sec > 0:
        import subprocess

        req_fmts = probe_info.get("requested_formats") or []
        stream_urls = [f["url"] for f in req_fmts if f.get("url")]
        if not stream_urls and probe_info.get("url"):
            stream_urls = [probe_info["url"]]

        if stream_urls:
            sec_len = duration_sec + 6.0
            ff_cmd = ["ffmpeg", "-y", "-v", "error"]
            for idx_u, su in enumerate(stream_urls[:2]):
                fmt_obj = req_fmts[idx_u] if idx_u < len(req_fmts) else probe_info
                hdrs = fmt_obj.get("http_headers") or probe_info.get("http_headers") or {}
                if hdrs:
                    hdr_str = "".join(f"{k}: {v}\r\n" for k, v in hdrs.items())
                    ff_cmd.extend(["-headers", hdr_str])
                ff_cmd.extend([
                    "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "2",
                    "-ss", f"{max(0.0, start_sec):.3f}", "-t", f"{sec_len:.3f}",
                    "-i", su,
                ])
            if len(stream_urls) >= 2:
                ff_cmd.extend(["-map", "0:v:0", "-map", "1:a:0?"])
            ff_cmd.extend(["-c", "copy", "-movflags", "+faststart", str(target)])
            try:
                res = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=60)
                if res.returncode == 0 and target.exists() and target.stat().st_size > 10_000:
                    return {
                        "path": target,
                        "filename": target.name,
                        "title": probe_info.get("title", file_id),
                        "channel": probe_info.get("channel") or probe_info.get("uploader") or "",
                        "duration": float(probe_info.get("duration") or 0),
                        "heatmap": probe_info.get("heatmap") or [],
                        "used_section": True,
                    }
                print(f"[sources] FFmpeg fast-seek fallback ({res.returncode}): {res.stderr[:300]}")
            except Exception as exc:
                print(f"[sources] FFmpeg fast-seek exception: {exc}")

    ydl_opts: dict[str, Any] = {
        **probe_opts,
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / f"{file_id}.%(ext)s"),
        "retries": 5,
        "fragment_retries": 5,
    }

    if start_sec is not None and duration_sec is not None and start_sec >= 0 and duration_sec > 0:
        end_sec = start_sec + duration_sec + 8.0  # keyframe buffer
        ydl_opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(start_sec, end_sec)])
        used_section = True

    try:
        info = _extract_with_fallback(url, ydl_opts, download=True)
        target = Path(info.get("_resolved_path") or (out_dir / f"{file_id}.mp4"))
        if not target.exists():
            for ext in (".mp4", ".mkv", ".webm"):
                cand = target.with_suffix(ext)
                if cand.exists():
                    target = cand
                    break
    except yt_dlp.utils.DownloadError as exc:
        friendly = _friendly_dl_error(str(exc))
        raise RuntimeError(friendly or str(exc)) from exc

    if not target.exists():
        matches = list(out_dir.glob(f"{file_id}.*"))
        if not matches:
            raise FileNotFoundError(f"Downloaded file not found for {file_id}")
        target = matches[0]

    return {
        "path": target,
        "filename": target.name,
        "title": info.get("title", file_id),
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": float(info.get("duration") or 0),
        "heatmap": info.get("heatmap") or [],
        "used_section": used_section,
    }


def _parse_json3_subtitles(raw_json: str) -> list[dict[str, Any]]:
    """Convert YouTube json3 captions into [{start, end, text, words}]."""
    import json

    data = json.loads(raw_json)
    segments: list[dict[str, Any]] = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        text = "".join(str(s.get("utf8", "")) for s in segs).replace("\n", " ").strip()
        if not text:
            continue
        st = float(ev.get("tStartMs", 0)) / 1000.0
        dur = float(ev.get("dDurationMs", 2000)) / 1000.0
        segments.append({"start": round(st, 3), "end": round(st + max(0.3, dur), 3), "text": text, "words": []})
    return segments


def _parse_vtt_subtitles(raw_vtt: str) -> list[dict[str, Any]]:
    """Fallback WebVTT parser into [{start, end, text, words}]."""
    def _ts(s: str) -> float:
        parts = s.strip().replace(",", ".").split(":")
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        return float(parts[0])

    segments: list[dict[str, Any]] = []
    lines = raw_vtt.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if "-->" in line:
            a_s, b_s = line.split("-->", 1)
            b_s = b_s.strip().split(" ")[0]
            try:
                st, en = _ts(a_s), _ts(b_s)
            except Exception:
                i += 1
                continue
            i += 1
            txt_lines = []
            while i < len(lines) and lines[i].strip():
                cleaned = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if cleaned:
                    txt_lines.append(cleaned)
                i += 1
            txt = " ".join(txt_lines).strip()
            if txt and (not segments or segments[-1]["text"] != txt):
                segments.append({"start": round(st, 3), "end": round(max(st + 0.3, en), 3), "text": txt, "words": []})
        i += 1
    return segments


def fetch_remote_signals(
    url: str,
    *,
    cookies_file: str | None = None,
    cookies_browser: str | None = None,
    proxy: str | None = None,
    geo_bypass: bool = False,
) -> dict[str, Any]:
    """
    Phase 1 (Zero-Video): Fetch metadata, Most Replayed heatmap, and subtitle transcript
    (a few KB) without downloading the video.
    """
    import yt_dlp

    opts = {
        **_base_ydl_opts(
            cookies_file=cookies_file,
            cookies_browser=cookies_browser,
            proxy=proxy,
            geo_bypass=geo_bypass,
        ),
        "writesubtitles": True,
        "writeautomaticsub": True,
        "noplaylist": True,
    }
    try:
        info = _extract_with_fallback(url, opts, download=False)
    except yt_dlp.utils.DownloadError as exc:
        friendly = _friendly_dl_error(str(exc))
        raise RuntimeError(friendly or str(exc)) from exc

    if info.get("is_live"):
        raise RuntimeError("This is an active live stream. Wait until the VOD finishes before clipping.")

    transcript: list[dict[str, Any]] = []
    subs_sources = [info.get("subtitles") or {}, info.get("automatic_captions") or {}]
    chosen_track = None
    for sub_map in subs_sources:
        if not sub_map:
            continue
        for lang in ("en", "en-US", "en-GB", "hi"):
            if lang in sub_map and sub_map[lang]:
                chosen_track = sub_map[lang]
                break
        if chosen_track:
            break
        first_lang = next(iter(sub_map.values()), None)
        if first_lang:
            chosen_track = first_lang
            break

    if chosen_track:
        # Prefer json3, fallback to vtt
        json3_item = next((x for x in chosen_track if x.get("ext") == "json3" and x.get("url")), None)
        vtt_item = next((x for x in chosen_track if x.get("ext") == "vtt" and x.get("url")), None)
        item = json3_item or vtt_item
        if item:
            try:
                resp = requests.get(item["url"], timeout=15)
                if resp.status_code == 200:
                    if item["ext"] == "json3":
                        transcript = _parse_json3_subtitles(resp.text)
                    else:
                        transcript = _parse_vtt_subtitles(resp.text)
            except Exception:
                transcript = []

    return {
        "title": info.get("title", ""),
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": float(info.get("duration") or 0.0),
        "heatmap": info.get("heatmap") or [],
        "transcript": transcript,
    }


def download_audio_only(
    url: str,
    out_dir: Path,
    file_id: str,
    *,
    cookies_file: str | None = None,
    cookies_browser: str | None = None,
    proxy: str | None = None,
    geo_bypass: bool = False,
) -> Path:
    """Download low-bitrate audio only (a few dozen MB even for hours) for signal analysis."""
    import yt_dlp

    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        **_base_ydl_opts(
            cookies_file=cookies_file,
            cookies_browser=cookies_browser,
            proxy=proxy,
            geo_bypass=geo_bypass,
        ),
        "format": "ba[abr<=64]/ba/worstaudio",
        "outtmpl": str(out_dir / f"{file_id}_audio.%(ext)s"),
        "noplaylist": True,
        "retries": 4,
    }
    info = _extract_with_fallback(url, opts, download=True)
    target = Path(info.get("_resolved_path") or "")
    if not target.exists():
        matches = list(out_dir.glob(f"{file_id}_audio.*"))
        if not matches:
            raise FileNotFoundError(f"Audio download failed for {file_id}")
        target = matches[0]
    return target
