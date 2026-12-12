"""Extract clipping rules from a campaign PDF, public rule URL, or pasted brief text, and verify clips against them."""
import html
import io
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from . import accounts, ai, campaigns, creators, templates

MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_PDF_PAGES = 40
MAX_URL_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 12000

AUDIO_MODES = ("original", "sfx_plus_music", "sfx_only", "mute_all")

RULE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "focus": {"type": "STRING"},
        "must_include": {"type": "ARRAY", "items": {"type": "STRING"}},
        "must_avoid": {"type": "ARRAY", "items": {"type": "STRING"}},
        "banned_words": {"type": "ARRAY", "items": {"type": "STRING"}},
        "hashtags": {"type": "ARRAY", "items": {"type": "STRING"}},
        "required_mentions": {"type": "ARRAY", "items": {"type": "STRING"}},
        "overlay_text": {"type": "STRING"},
        "min_len": {"type": "INTEGER"},
        "max_len": {"type": "INTEGER"},
        "min_score": {"type": "INTEGER"},
        "aspect": {"type": "STRING"},
        "logo_required": {"type": "BOOLEAN"},
        "allow_bg_music": {"type": "BOOLEAN"},
        "audio_mode": {"type": "STRING"},
        "sfx_vol": {"type": "INTEGER"},
        "allow_voiceover": {"type": "BOOLEAN"},
        "visual_only": {"type": "BOOLEAN"},
        "no_tagging": {"type": "BOOLEAN"},
        "official_audio": {"type": "BOOLEAN"},
        "checklist": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["summary", "focus", "must_include", "must_avoid", "hashtags", "checklist"],
}

_RULE_PROMPT = """You extract structured video-clipping rules from a creator campaign brief or PDF document.
Read the document carefully and fill the JSON fields accurately:
- summary: 1-2 short plain sentences describing what the campaign wants.
- focus: Clear concise instructions telling a clip editor what exact moments/scenes to pick from long videos or livestreams.
- must_include: Specific mandatory items to include in clips or captions (each item concise, max 100 chars).
- must_avoid: Specific disqualifying content, topics, or scenes to exclude (each item concise, max 100 chars).
- banned_words: Specific restricted words, competitor names, or band/song names forbidden in captions or account names.
- hashtags: Required hashtags without '#' (e.g. ["ad", "brand"]). Empty array [] if brief forbids hashtags/captions or requires none.
- required_mentions: Required @handles to tag in post captions. Empty array [] if tagging/mentioning is forbidden.
- overlay_text: Any required short on-screen text, watermark handle, or promo code (empty string if none, max 60 chars).
- min_len / max_len: Clip duration bounds in seconds ONLY if stated in rules (otherwise 0).
- min_score: Quality threshold 0-100 ONLY if strict selectivity is stated (otherwise 0).
- aspect: "9:16", "1:1", "4:5", or "16:9" if a specific aspect ratio / format is required, else "".
- logo_required: true if the brief requires a brand logo, watermark, or visual asset on clips.
- allow_bg_music: false ONLY if rules forbid adding unrelated background music or require a specific song / original SFX only; otherwise true.
- audio_mode: "sfx_plus_music" if brief says to use a specific campaign song as main audio with quiet SFX/muted trailer music; "sfx_only" if brief only wants quiet SFX (for platform Official Audio); "mute_all" if original audio must be muted completely; otherwise "original".
- sfx_vol: 0-50 integer percentage for original game/video SFX when music replaces dialogue (15 is typical when SFX must be quieter than music; 100 when original audio stays main).
- allow_voiceover: false if brief forbids talking, voiceovers, commentary, or game dialogue; otherwise true.
- visual_only: true if clips are primarily visual edits, gameplay, trailers, memes, or on-screen text storytelling without spoken dialogue; otherwise false.
- no_tagging: true if brief says do NOT tag or @mention the brand/artist or collaborators; otherwise false.
- official_audio: true if brief asks to use Instagram or TikTok Official Audio links; otherwise false.
- checklist: 3 to 12 crisp bullet rules summarizing every important requirement for the clipper.

Document text:
{text}
"""


def _clean_line(v, limit=140) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]+", " ", str(v or ""))).strip()[:limit]


def _clean_list(items, limit=10, item_max=120) -> list:
    if isinstance(items, str):
        items = re.split(r"[\n;]+", items)
    if not isinstance(items, list):
        return []
    out, seen = [], set()
    for raw in items:
        s = _clean_line(raw, item_max).lstrip("-*• ").strip()
        key = s.lower()
        if s and key not in seen:
            seen.add(key)
            out.append(s)
            if len(out) >= limit:
                break
    return out


def _clean_mentions(items, limit=6) -> list:
    if isinstance(items, str):
        items = re.split(r"[\s,;]+", items)
    if not isinstance(items, list):
        return []
    out, seen = [], set()
    for raw in items:
        m = re.sub(r"[^A-Za-z0-9_.@]", "", str(raw or "").strip())
        if not m:
            continue
        if not m.startswith("@"):
            m = "@" + m
        m = m.rstrip(".")
        if len(m) > 2 and m.lower() not in seen:
            seen.add(m.lower())
            out.append(m[:32])
            if len(out) >= limit:
                break
    return out


def _validate_public_url(url: str) -> str:
    url = str(url or "").strip()[:1000]
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Enter a valid public https:// link.")
    host = p.hostname.lower().rstrip(".")
    if host in ("localhost", "ip6-localhost") or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Private or local network links cannot be fetched.")
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as e:
        raise ValueError(f"Could not reach that link ({host}).") from e
    if not infos:
        raise ValueError("Could not resolve that link's address.")
    for info in infos:
        ip_str = info[4][0].split("%", 1)[0]
        ip = ipaddress.ip_address(ip_str)
        if not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise ValueError("Private or non-public network addresses are not allowed.")
    return url


def _rewrite_rule_url(url: str) -> str:
    """Turn Google Docs view links into clean plain-text export URLs when possible."""
    m = re.match(r"^https://docs\.google\.com/document/d/([A-Za-z0-9_-]{10,})", url)
    if m:
        return f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt"
    return url


def _fetch_public(url: str) -> tuple[bytes, str, str]:
    cur = _validate_public_url(_rewrite_rule_url(url))
    headers = {"User-Agent": "Mozilla/5.0 VClip/1.0", "Accept": "text/html,application/pdf,text/plain;q=0.9,*/*;q=0.5"}
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        for _ in range(4):
            _validate_public_url(cur)
            r = client.get(cur, headers=headers)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                cur = urljoin(cur, r.headers["location"])
                continue
            if r.status_code in (401, 403):
                raise ValueError("That link requires sign-in or access permission. Download the rules as PDF or paste the text directly.")
            r.raise_for_status()
            if len(r.content) > MAX_URL_BYTES:
                raise ValueError("That rule file is too large (over 10 MB).")
            return r.content, (r.headers.get("content-type") or "").lower(), cur
    raise ValueError("Too many redirects while reading that link.")


def extract_pdf_text(data: bytes) -> str:
    """Extract selectable text from a PDF document."""
    if not data:
        raise ValueError("The uploaded PDF is empty.")
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("PDF is too large (max 15 MB).")
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:
        raise ValueError("Could not read that PDF file. Make sure it is a valid PDF.") from e
    parts = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        if t.strip():
            parts.append(t.strip())
    text = re.sub(r"\n{3,}", "\n\n", "\n\n".join(parts)).strip()
    if len(text) < 25:
        raise ValueError("No selectable text was found in this PDF (it may be scanned images). Copy and paste the rule text instead.")
    return text[:MAX_TEXT_CHARS]


def _html_to_text(raw: str) -> str:
    clean = re.sub(r"(?is)<(script|style|noscript|svg|template)[^>]*>.*?</\1>", " ", raw)
    clean = re.sub(r"(?i)</?(p|div|li|br|tr|h[1-6]|section|article)[^>]*>", "\n", clean)
    clean = re.sub(r"<[^>]+>", " ", clean)
    clean = html.unescape(clean)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in clean.splitlines()]
    text = "\n".join(ln for ln in lines if ln)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_url_text(url: str) -> tuple[str, str]:
    """Fetch a public rule link or PDF URL and return (plain_text, resolved_url)."""
    data, ctype, final_url = _fetch_public(url)
    if "pdf" in ctype or final_url.lower().split("?", 1)[0].endswith(".pdf") or data[:5] == b"%PDF-":
        return extract_pdf_text(data), final_url
    raw = data.decode("utf-8", errors="ignore")
    text = raw.strip() if ("text/plain" in ctype) else _html_to_text(raw)
    low = text[:1500].lower()
    if len(text) < 40 or any(k in low for k in ("enable javascript to run", "sign in to continue", "just a moment...")):
        raise ValueError("Could not read rules from that link (it may require sign-in or JavaScript). Download it as PDF or paste the rules directly.")
    return text[:MAX_TEXT_CHARS], final_url


def _fallback_parse(text: str) -> dict:
    """Deterministic fallback extractor when AI is unavailable or to augment AI results."""
    brief = campaigns.read_brief(text)
    lines = [_clean_line(ln, 130).lstrip("-*• ").strip() for ln in text.splitlines() if len(ln.strip()) >= 8]
    summary = " ".join(lines[:2])[:260]
    checklist = _clean_list(lines, limit=8, item_max=130)
    min_l = max_l = 0
    m = re.search(r"(\d{1,3})\s*(?:-|to|–)\s*(\d{1,3})\s*(?:s|sec|secs|seconds)\b", text, re.I)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if 5 <= a < b <= 180:
            min_l, max_l = a, b
    aspect = ""
    for asp in ("9:16", "1:1", "4:5", "16:9"):
        if asp in text:
            aspect = asp
            break
    if not aspect and re.search(r"\b(?:vertical|shorts|reels|tiktok)\b", text, re.I):
        aspect = "9:16"
    low = text.lower()
    allow_music = not bool(re.search(r"\b(?:no background music|no music|original audio only|no copyright music)\b", low))
    logo_req = bool(re.search(r"\b(?:watermark|brand logo|campaign logo|include logo|must show logo)\b", low))
    no_voice = bool(re.search(r"\b(?:no talking|avoid(?: any)? voiceover|no voiceover|no dialogue|no commentary|no game dialogue)\b", low))
    sfx_quiet = bool(re.search(r"\b(?:quieter than the music|mute (?:the )?(?:original )?(?:trailer )?music|main audio)\b", low))
    official_aud = bool(re.search(r"\bofficial audio\b", low))
    no_tag = bool(re.search(r"\b(?:do not tag|don't tag|never tag|no mention|do not mention)\b", low))
    visual_only = no_voice or bool(re.search(r"\b(?:on-screen text|tell the story with on-screen|gameplay views|memes & edits|edits & gameplay)\b", low))
    audio_mode = "sfx_plus_music" if sfx_quiet else ("sfx_only" if (official_aud or no_voice) else "original")
    sfx_vol = 15 if audio_mode in ("sfx_plus_music", "sfx_only") else 100
    must_inc = [ln for ln in checklist if re.search(r"\b(?:must|include|require|always|use|tag|mention|feature)\b", ln, re.I)][:6]
    must_av = [ln for ln in checklist if re.search(r"\b(?:do not|don't|never|avoid|no |prohibit|forbid|ban|exclude)\b", ln, re.I)][:6]
    focus = "; ".join(must_inc[:3] or checklist[:2])[:400]
    return {
        "summary": summary,
        "focus": focus,
        "must_include": must_inc,
        "must_avoid": must_av,
        "banned_words": [],
        "hashtags": [] if re.search(r"\bno longer a required caption\b", low) else brief["tags"],
        "required_mentions": [] if no_tag else ["@" + n for n in brief["names"]],
        "overlay_text": "",
        "min_len": min_l,
        "max_len": max_l,
        "min_score": 0,
        "aspect": aspect,
        "logo_required": logo_req,
        "allow_bg_music": allow_music,
        "audio_mode": audio_mode,
        "sfx_vol": sfx_vol,
        "allow_voiceover": not no_voice,
        "visual_only": visual_only,
        "no_tagging": no_tag,
        "official_audio": official_aud,
        "checklist": checklist,
    }


def parse_rules(raw_text: str, source_label: str = "") -> dict:
    """Convert raw rule text from PDF/link/brief into structured clipping rules."""
    text = re.sub(r"\r\n?", "\n", str(raw_text or "")).strip()[:MAX_TEXT_CHARS]
    if len(text) < 15:
        raise ValueError("Provide a PDF, rule link, or at least a few words of campaign rules.")
    base = _fallback_parse(text)
    used_ai = False
    if ai.ready():
        from . import brain
        try:
            out, _m, _tok = brain.ask_ai(_RULE_PROMPT.format(text=text), schema=RULE_SCHEMA,
                                         purpose="Campaign: import rules", timeout=45, temperature=0.1)
            if isinstance(out, dict):
                used_ai = True
                merged = {
                    "summary": _clean_line(out.get("summary"), 500) or base["summary"],
                    "focus": _clean_line(out.get("focus"), 800) or base["focus"],
                    "must_include": _clean_list(out.get("must_include"), 8, 120) or base["must_include"],
                    "must_avoid": _clean_list(out.get("must_avoid"), 8, 120) or base["must_avoid"],
                    "banned_words": accounts.clean_banned_words(out.get("banned_words") or []),
                    "hashtags": creators.tag_list(" ".join(str(x) for x in (out.get("hashtags") or []))) or base["hashtags"],
                    "required_mentions": _clean_mentions(out.get("required_mentions") or []) or base["required_mentions"],
                    "overlay_text": re.sub(r"[\x00-\x1f{}\\\\]+", " ", str(out.get("overlay_text") or "")).strip()[:60],
                    "min_len": int(out.get("min_len") or 0) or base["min_len"],
                    "max_len": int(out.get("max_len") or 0) or base["max_len"],
                    "min_score": int(out.get("min_score") or 0) or base["min_score"],
                    "aspect": str(out.get("aspect") or "").strip() if str(out.get("aspect") or "").strip() in templates.ASPECTS else base["aspect"],
                    "logo_required": bool(out.get("logo_required")) or base["logo_required"],
                    "allow_bg_music": bool(out.get("allow_bg_music", True)) and base["allow_bg_music"],
                    "audio_mode": out.get("audio_mode") if out.get("audio_mode") in AUDIO_MODES else base["audio_mode"],
                    "sfx_vol": max(0, min(100, int(out["sfx_vol"]))) if isinstance(out.get("sfx_vol"), (int, float)) else base["sfx_vol"],
                    "allow_voiceover": bool(out.get("allow_voiceover", True)) and base["allow_voiceover"],
                    "visual_only": bool(out.get("visual_only")) or base["visual_only"],
                    "no_tagging": bool(out.get("no_tagging")) or base["no_tagging"],
                    "official_audio": bool(out.get("official_audio")) or base["official_audio"],
                    "checklist": _clean_list(out.get("checklist"), 12, 140) or base["checklist"],
                }
                if merged["no_tagging"]:
                    merged["required_mentions"] = []
                # Ensure any hashtags explicitly written in text are preserved (unless campaign explicitly forbids/needs none)
                for t in base["hashtags"]:
                    if t.lower() not in [x.lower() for x in merged["hashtags"]] and len(merged["hashtags"]) < 12:
                        merged["hashtags"].append(t)
                for m_tag in ([] if merged["no_tagging"] else base["required_mentions"]):
                    if m_tag.lower() not in [x.lower() for x in merged["required_mentions"]] and len(merged["required_mentions"]) < 5:
                        merged["required_mentions"].append(m_tag)
                base = merged
        except Exception:  # noqa: BLE001 - deterministic fallback still succeeds
            pass
    if base["min_len"] and not (5 <= base["min_len"] <= 120):
        base["min_len"] = 0
    if base["max_len"] and not (10 <= base["max_len"] <= 180):
        base["max_len"] = 0
    if base["min_len"] and base["max_len"] and base["min_len"] >= base["max_len"]:
        base["max_len"] = min(180, max(base["min_len"] + 10, base["max_len"]))
    if base["min_score"] and not (0 <= base["min_score"] <= 100):
        base["min_score"] = 0
    base["rule_source"] = _clean_line(source_label, 300)
    base["used_ai"] = used_ai
    return base


def build_focus(rules: dict) -> str:
    """Format campaign focus + must_include + must_avoid into one crisp AI steering block."""
    r = rules if isinstance(rules, dict) else {}
    parts = []
    f = _clean_line(r.get("focus"), 800)
    if f:
        parts.append(f)
    inc = _clean_list(r.get("must_include"), 8, 120)
    if inc:
        parts.append("MUST INCLUDE: " + "; ".join(inc))
    av = _clean_list(r.get("must_avoid"), 8, 120)
    if av:
        parts.append("MUST AVOID / DISQUALIFY IF PRESENT: " + "; ".join(av))
    return "\n".join(parts)[:1500]


def check_account(acc: dict, campaign: dict) -> list:
    """Return any campaign rule violations on a target social account (e.g. account name has banned words)."""
    if not acc or not campaign:
        return []
    r = campaign.get("rules") or {}
    terms = accounts.clean_banned_words(r.get("banned_words") or [])
    if not terms:
        return []
    name = str(acc.get("name") or "")
    compact_name = re.sub(r"[^a-z0-9]", "", name.lower())
    bad = []
    for t in terms:
        pat = r"(?<!\w)" + re.escape(t) + r"(?!\w)"
        compact_t = re.sub(r"[^a-z0-9]", "", t.lower())
        if re.search(pat, name, re.IGNORECASE) or (len(compact_t) >= 4 and compact_t in compact_name):
            bad.append(f"Account '{name}' contains restricted term '{t}'")
    return bad


def check_clip(job: dict, clip: dict, campaign: dict, words: list = None) -> dict:
    """Fast local rule check on a finished clip. Returns {"ok": bool, "issues": [...]}."""
    if not campaign:
        clip.pop("compliance", None)
        return {"ok": True, "issues": []}
    r = campaign.get("rules") or {}
    issues = []
    dur = max(0.0, float(clip.get("end") or 0) - float(clip.get("start") or 0))
    lo, hi = float(r.get("min_len") or 0), float(r.get("max_len") or 0)
    if lo and dur < max(3.0, lo - 2.0):
        issues.append(f"Clip is {dur:.0f}s (rule min {int(lo)}s)")
    if hi and dur > hi + 2.5:
        issues.append(f"Clip is {dur:.0f}s (rule max {int(hi)}s)")
    score = int(clip.get("score") or 0)
    min_sc = int(r.get("min_score") or 0)
    if score > 0 and min_sc and score < min_sc:
        issues.append(f"Score {score} below rule min {min_sc}")
    want_tags = [str(t).lower() for t in (campaign.get("hashtags") or [])]
    have_tags = {str(t).lower().lstrip("#") for t in (clip.get("hashtags") or [])}
    desc = str(clip.get("description") or "").lower()
    miss_tags = ["#" + t for t in want_tags if t not in have_tags and ("#" + t) not in desc]
    if miss_tags:
        issues.append("Missing hashtags: " + ", ".join(miss_tags[:4]))
    want_mentions = [] if r.get("no_tagging") else [str(m).lower() for m in (r.get("required_mentions") or [])]
    overlay = str(campaign.get("overlay_text") or "").lower()
    miss_mentions = [m for m in want_mentions if m not in desc and m not in overlay]
    if miss_mentions:
        issues.append("Missing mention: " + ", ".join(miss_mentions[:3]))
    if r.get("no_tagging"):
        all_txt = " ".join([clip.get("title") or "", clip.get("hook") or "", clip.get("description") or "", overlay])
        if re.search(r"(?<![\w.])@[A-Za-z0-9_]{2,}", all_txt):
            issues.append("Remove @mentions/tags (campaign forbids tagging)")
    if r.get("logo_required") and not campaign.get("logo"):
        issues.append("Campaign requires a logo (upload one in Campaign Setup)")
    if r.get("audio_mode") == "sfx_plus_music" and not campaign.get("audio"):
        issues.append("Upload campaign music track or switch audio mode")
    if r.get("official_audio") and r.get("audio_mode") != "sfx_plus_music":
        issues.append("Attach platform Official Audio manually before publishing")
    if clip.get("flagged_words"):
        issues.append("Matched restricted words: " + ", ".join(clip["flagged_words"]))
    res = {"ok": not issues, "issues": issues}
    clip["compliance"] = res
    return res
