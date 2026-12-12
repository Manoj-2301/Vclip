"""Post queue: decides when each finished clip goes to which account, posts it, and tracks views."""
import re
import secrets
import threading
import time
from pathlib import Path

import json

from . import accounts, alerts, config, creators, ctx, jobs, live

_lock = threading.RLock()
_FILE = config.DATA_DIR / "posts.json"
try:
    _posts: list = json.loads(_FILE.read_text(encoding="utf-8")) if _FILE.exists() else []
except ValueError:
    _posts = []


def _mine() -> list:
    u = ctx.uid()
    return [p for p in _posts if p.get("user") == u]
OPEN = ("scheduled", "posting")


def _save():
    with _lock:
        tmp = _FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_posts, indent=1), encoding="utf-8")
        tmp.replace(_FILE)


def forget(uid: str):
    """Drop everything queued or recorded for a deleted account, so nothing is posted or retried for it any more."""
    with _lock:
        for p in _posts:
            if p.get("user") == uid:
                p["status"] = "deleted"          # the posting loop may be holding this one already: it then skips it
        _posts[:] = [p for p in _posts if p.get("user") != uid]
        _save()


def _day(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _mirror(p):
    """Copy the post's state onto its clip so the clip card can show it."""
    job = jobs.get(p["job"])
    clip = next((c for c in job["clips"] if c["id"] == p["clip"]), None) if job else None
    if clip is not None:
        clip.setdefault("posts", {})[p["id"]] = {k: p.get(k) for k in ("account", "account_name", "platform", "status", "url", "due_at", "error", "processing", "yt_native", "yt_stage")}
        jobs.save(job)


def _next_slot(account_id, gap_min, cap):
    """Earliest time that respects the gap between posts and the daily cap for this account."""
    mine = [p for p in _mine() if p["account"] == account_id and p["status"] in OPEN + ("posted",)]
    # no gap: as soon as it's made, whatever else is queued; with a gap: that long after the account's last post
    t = time.time() if not gap_min else max(time.time(), max((p.get("posted_at") or p["due_at"] for p in mine), default=0) + gap_min * 60)
    for _ in range(30):
        if sum(1 for p in mine if _day(p.get("posted_at") or p["due_at"]) == _day(t)) < cap:
            break
        lt = time.localtime(t + 86400)
        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 9, 0, 0, 0, 0, -1))  # 9:00 next day
    return t


MAX_AHEAD = 366 * 86400      # a post can be planned up to a year ahead


def _when(at) -> float:
    """A time picked by hand on the schedule: a Unix time, now or later (a minute's slack for a slow click)."""
    try:
        t = float(at)
    except (TypeError, ValueError):
        raise ValueError("Pick a date and time for this post.")
    if t != t or t < time.time() - 60:
        raise ValueError("That time has already passed. Pick a time from now on.")
    if t > time.time() + MAX_AHEAD:
        raise ValueError("Posts can be planned up to a year ahead.")
    return max(t, time.time())


def effective_banned(job: dict) -> list:
    """Account + creator restricted words, deduplicated."""
    uid = ctx.uid_or_none() or (job or {}).get("user")
    if not uid:
        return []
    def _read_words():
        c = creators.get(job["creator"]) if (job or {}).get("creator") else None
        camp = creators.campaign(c, (job or {}).get("campaign")) if (job or {}).get("campaign") else None
        raw = (list(accounts.settings().get("banned_words") or [])
               + list((c or {}).get("banned_words") or [])
               + list(((camp or {}).get("rules") or {}).get("banned_words") or []))
        return accounts.clean_banned_words(raw)
    if ctx.uid_or_none() == uid:
        return _read_words()
    with ctx.as_user(uid):
        return _read_words()


def find_banned(clip: dict, words: list = None, banned: list = None) -> list:
    """Return any restricted terms appearing in clip title/hook/description/hashtags or spoken words."""
    terms = accounts.clean_banned_words(banned or [])
    if not terms:
        return []
    parts = [clip.get("title") or "", clip.get("hook") or "", clip.get("description") or "",
             " ".join(str(t) for t in (clip.get("hashtags") or []))]
    if words:
        parts.append(" ".join(str(w.get("w") or "") for w in words))
    hay = "\n".join(parts)
    if not hay.strip():
        return []
    matched = []
    for term in terms:
        pat = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
        if re.search(pat, hay, re.IGNORECASE):
            matched.append(term)
    return matched


def check_clip_safety(job: dict, clip: dict, words: list = None) -> list:
    """Tag clip with flagged_words and needs_review when any restricted word matches."""
    if words is None and job and job.get("dir"):
        try:
            all_w = json.loads((Path(job["dir"]) / "words.json").read_text(encoding="utf-8"))
            s, e = float(clip.get("start") or 0), float(clip.get("end") or 0)
            words = [w for w in all_w if s - 0.5 <= float(w.get("s") or 0) <= e + 0.5]
        except Exception:  # noqa: BLE001
            words = []
    matched = find_banned(clip, words, effective_banned(job))
    if matched:
        clip["flagged_words"] = matched
        clip["needs_review"] = not bool(clip.get("review_cleared"))
    else:
        clip.pop("flagged_words", None)
        clip.pop("needs_review", None)
    return matched


_PEAK_WINDOWS = {
    "youtube": [(18, 15, 1.00), (20, 30, 0.96), (12, 15, 0.90), (16, 0, 0.87), (21, 45, 0.84), (9, 30, 0.72)],
    "instagram": [(18, 30, 1.00), (11, 30, 0.95), (20, 15, 0.93), (15, 0, 0.86), (21, 30, 0.82), (9, 0, 0.78)],
    "tiktok": [(19, 0, 1.00), (21, 0, 0.97), (13, 0, 0.91), (17, 30, 0.89), (22, 15, 0.82), (10, 30, 0.78)],
}
_BEST_TIME_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "best_index": {"type": "INTEGER"},
        "reason": {"type": "STRING"},
    },
    "required": ["best_index", "reason"],
}


def best_time(account_ids: list, job: dict = None, clip: dict = None, tz_offset_min: int | None = None,
              tz_name: str = "", use_ai: bool = True) -> dict:
    """Recommend the highest-view conflict-free posting slot from real account view history, platform peaks, and AI."""
    from datetime import datetime, timedelta, timezone
    from . import ai, brain

    if tz_offset_min is None:
        lt = time.localtime()
        tz = timezone(timedelta(seconds=lt.tm_gmtoff))
    else:
        off = max(-720, min(840, int(tz_offset_min)))
        tz = timezone(timedelta(minutes=off))

    accs = [accounts.get(aid) for aid in (account_ids or [])]
    accs = [a for a in accs if a]
    plats = list(dict.fromkeys(a["platform"] for a in accs)) or ["youtube"]
    acc_set = {a["id"] for a in accs}

    mine = _mine()
    now = time.time()
    # 1. Learn from user's own posted clips with tracked view counts
    all_hist = [p for p in mine if p.get("status") == "posted" and p.get("views") is not None and (p.get("posted_at") or p.get("due_at"))]
    scoped = [p for p in all_hist if p.get("account") in acc_set] if acc_set else []
    if len(scoped) < 3:
        scoped = [p for p in all_hist if p.get("platform") in plats]
    if len(scoped) < 3:
        scoped = all_hist

    hour_views: dict[int, list[float]] = {}
    wd_views: dict[int, list[float]] = {}
    for p in scoped:
        dt_p = datetime.fromtimestamp(float(p.get("posted_at") or p["due_at"]), tz=tz)
        v = max(0.0, float(p.get("views") or 0))
        hour_views.setdefault(dt_p.hour, []).append(v)
        wd_views.setdefault(dt_p.weekday(), []).append(v)

    has_analytics = len(scoped) >= 3 and any(sum(vs) > 0 for vs in hour_views.values())
    avg_all = (sum(v for vs in hour_views.values() for v in vs) / max(1, sum(len(vs) for vs in hour_views.values()))) if has_analytics else 0.0
    max_hr_avg = max((sum(vs) / len(vs) for vs in hour_views.values()), default=1.0) if has_analytics else 1.0
    max_wd_avg = max((sum(vs) / len(vs) for vs in wd_views.values()), default=1.0) if has_analytics else 1.0

    # Include top personal hours even if outside default priors
    base_slots: dict[tuple[int, int], float] = {}
    for pl in plats:
        for h, m, sc in _PEAK_WINDOWS.get(pl, _PEAK_WINDOWS["youtube"]):
            cur = base_slots.get((h, m), 0.0)
            base_slots[(h, m)] = max(cur, sc)
    if has_analytics:
        for h, vs in sorted(hour_views.items(), key=lambda kv: -(sum(kv[1]) / len(kv[1])))[:4]:
            if not any(abs(bh - h) <= 0 for bh, _ in base_slots):
                base_slots[(h, 15)] = max(base_slots.get((h, 15), 0.0), 0.92)

    # 2. Generate next 7 days of conflict-free slots respecting daily cap & spacing gap
    cr = creators.get(job["creator"]) if (job and job.get("creator")) else None
    gap_sec = max(90, int((cr or {}).get("post_gap_min", 90))) * 60
    dcap = max(1, int(accounts.settings().get("day_limit", 3)))
    active_times = [
        float(p.get("posted_at") or p["due_at"])
        for p in mine
        if p.get("status") in OPEN + ("posted",) and (not acc_set or p.get("account") in acc_set or p.get("platform") in plats)
    ]

    now_dt = datetime.fromtimestamp(now, tz=tz)
    today0 = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    candidates = []
    for day_off in range(14):
        day_dt = today0 + timedelta(days=day_off)
        day_start = day_dt.timestamp()
        day_end = day_start + 86400
        # Check daily platform capacity for chosen accounts
        day_full = False
        for pl in plats:
            need = sum(1 for a in accs if a["platform"] == pl) or 1
            used = sum(1 for p in mine if p.get("status") in OPEN + ("posted",)
                       and p.get("platform") == pl and day_start <= float(p.get("posted_at") or p["due_at"]) < day_end)
            if used + need > dcap:
                day_full = True
                break
        if day_full:
            continue

        wd = day_dt.weekday()
        wd_mult = 1.06 if wd in (4, 5, 6) else 1.0  # slightly higher Fri-Sun watch traffic
        if has_analytics and wd in wd_views and max_wd_avg > 0:
            wd_avg = sum(wd_views[wd]) / len(wd_views[wd])
            wd_mult = 0.92 + 0.16 * (wd_avg / max_wd_avg)

        for (h, m), base_sc in base_slots.items():
            slot_dt = day_dt.replace(hour=h, minute=m, second=0, microsecond=0)
            ts = slot_dt.timestamp()
            if ts < now + 15 * 60:
                continue
            if any(abs(ts - t0) < gap_sec for t0 in active_times):
                continue

            hr_norm = base_sc
            hr_avg = 0.0
            if has_analytics and (h in hour_views) and max_hr_avg > 0:
                hr_avg = sum(hour_views[h]) / len(hour_views[h])
                hr_norm = 0.65 * (hr_avg / max_hr_avg) + 0.35 * base_sc
            elif has_analytics:
                hr_norm = 0.25 * (avg_all / max(1.0, max_hr_avg)) + 0.75 * base_sc

            # Slight decay per day out so today/tomorrow prime slots beat 6 days later unless full
            freshness = max(0.76, 1.0 - 0.035 * day_off)
            score = round(hr_norm * wd_mult * freshness, 4)
            hr_12 = f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
            lbl = f"{slot_dt.strftime('%a')} {slot_dt.day}, {hr_12}"
            candidates.append({
                "at": ts, "day_ts": day_start, "hour": h, "minute": m, "label": lbl,
                "score": score, "hr_avg": round(hr_avg), "weekday": slot_dt.strftime("%A"),
            })

    if not candidates:
        # Fallback if every peak is tight: next clean hour respecting _next_slot
        fallback_ts = max(now + 1800, max((_next_slot(a["id"], 90, dcap) for a in accs), default=now + 1800))
        sdt = datetime.fromtimestamp(fallback_ts, tz=tz)
        m5 = (sdt.minute // 5) * 5
        sdt = sdt.replace(minute=m5, second=0, microsecond=0)
        if sdt.timestamp() <= now + 60:
            sdt += timedelta(minutes=15)
        h, m = sdt.hour, sdt.minute
        hr_12 = f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
        candidates = [{
            "at": sdt.timestamp(), "day_ts": sdt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(),
            "hour": h, "minute": m, "label": f"{sdt.strftime('%a')} {sdt.day}, {hr_12}",
            "score": 0.7, "hr_avg": 0, "weekday": sdt.strftime("%A"),
        }]

    candidates.sort(key=lambda c: (-c["score"], c["at"]))
    top = candidates[:6]
    chosen_idx = 0
    best = top[0]
    if has_analytics and best["hr_avg"] > 0:
        reason = f"Your {best['label'].split(', ')[1]} slot averages {best['hr_avg']:,} views across past posts."
        source = "analytics"
    else:
        plat_label = "/".join({"youtube": "Shorts", "instagram": "Reels", "tiktok": "TikTok"}.get(p, p) for p in plats)
        reason = f"Prime {best['weekday']} peak window for {plat_label} (clear of your scheduled queue)."
        source = "peaks"

    # 3. Optional AI ranking & tailored explanation
    if use_ai and ai.ready() and len(top) >= 1:
        try:
            title = str((clip or {}).get("title") or (clip or {}).get("hook") or (job or {}).get("title") or "Short clip")[:100]
            game = str((job or {}).get("game") or "")
            cat = str((clip or {}).get("category") or "")
            slot_txt = "\n".join(
                f"{i}: {s['label']} (rank_score={s['score']:.2f}"
                + (f", your_avg_views={s['hr_avg']}" if s["hr_avg"] else "") + ")"
                for i, s in enumerate(top)
            )
            prompt = (
                f"Pick the single highest-view publish slot index (0..{len(top)-1}) for this short-form video.\n"
                f"Clip: {title}\nPlatforms: {', '.join(plats)}"
                + (f" | Game/niche: {game}" if game else "")
                + (f" | Category: {cat}" if cat else "")
                + (f" | Timezone: {tz_name}" if tz_name else "")
                + f"\nConflict-free candidate slots:\n{slot_txt}\n"
                + "Return JSON with `best_index` and a concise 1-sentence `reason` (<=105 chars) explaining why that slot maximizes views."
            )
            ans, _m, _tok = brain.ask_ai(prompt, schema=_BEST_TIME_SCHEMA, purpose="Schedule: AI best time",
                                         timeout=10, temperature=0.2, cheap=True)
            if isinstance(ans, dict) and isinstance(ans.get("best_index"), int) and 0 <= ans["best_index"] < len(top):
                chosen_idx = ans["best_index"]
                if str(ans.get("reason") or "").strip():
                    reason = str(ans["reason"]).strip()[:130]
                source = "analytics+ai" if has_analytics else "ai"
        except Exception:  # noqa: BLE001 - deterministic top slot stays valid
            pass

    best = top[chosen_idx]
    alts = [c for i, c in enumerate(top) if i != chosen_idx][:3]
    return {
        "at": best["at"],
        "day_ts": best["day_ts"],
        "hour": best["hour"],
        "minute": best["minute"],
        "label": best["label"],
        "reason": reason,
        "source": source,
        "history_count": len(scoped),
        "alternatives": [{"at": x["at"], "day_ts": x["day_ts"], "hour": x["hour"], "minute": x["minute"], "label": x["label"]} for x in alts],
    }


def enqueue(job, clip, account_ids, now=False, at=None, day=None, gap_min=None, cap=None, allow_flagged=False,
            tz_offset_min=None) -> list:
    if not allow_flagged and clip.get("needs_review") and not clip.get("review_cleared"):
        issues = clip.get("flagged_words") or (clip.get("compliance") or {}).get("issues") or []
        bad = ", ".join(issues) or "review required"
        raise ValueError(f"This clip needs review before posting ({bad}). Review and approve it first.")
    camp_obj = creators.campaign(None, job.get("campaign")) if (job and job.get("campaign")) else None
    if camp_obj and not allow_flagged:
        from . import campaign_rules
        for aid in account_ids:
            acc = accounts.get(aid)
            acc_bad = campaign_rules.check_account(acc, camp_obj)
            if acc_bad:
                raise ValueError(acc_bad[0])
    c = creators.get(job["creator"]) or creators.DEFAULTS
    gap_min = c["post_gap_min"] if gap_min is None else gap_min    # a campaign's auto-post brings its own spacing
    cap = c["daily_cap"] if cap is None else cap
    if not now and at == "auto":
        rec = best_time(account_ids, job=job, clip=clip, tz_offset_min=tz_offset_min)
        at = rec["at"]
    at = None if now or at is None else _when(at)
    made = []
    with _lock:
        if day is not None and at is not None:  # added from a day on the calendar: that day's limit counts
            d0 = float(day)   # the limit is per platform: three a day means three on YouTube, three on Instagram, three on TikTok
            dcap = int(accounts.settings().get("day_limit", 3))
            want = {}
            for aid in account_ids:
                a = accounts.get(aid)
                if a:
                    want[a["platform"]] = want.get(a["platform"], 0) + 1
            for plat, n in want.items():
                used = sum(1 for p in _mine() if p["status"] in OPEN + ("posted",) and p.get("platform") == plat
                           and d0 <= (p.get("posted_at") or p["due_at"]) < d0 + 86400)
                if used + n > dcap:
                    name = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok"}.get(plat, plat)
                    raise ValueError(f"{name} already has {used} of {dcap} posts on this day. Pick another day for {name}.")
        for aid in account_ids:
            acc = accounts.get(aid)
            if not acc:
                continue
            if any(p.get("job") == job["id"] and p.get("clip") == clip["id"] and p.get("account") == aid
                   and p["status"] in OPEN + ("posted",) for p in _mine()):
                continue  # never post the same clip to the same account twice
            due = time.time() if now else at if at is not None else _next_slot(aid, gap_min, cap)
            yt_pending = (acc["platform"] == "youtube" and not now and due > time.time() + 120 and (creators.get(job["creator"]) or creators.DEFAULTS).get("privacy", "public") == "public")
            p = {"id": secrets.token_hex(8), "user": ctx.uid(), "job": job["id"], "clip": clip["id"], "creator": job["creator"],
                 "account": aid, "account_name": acc["name"], "platform": acc["platform"], "status": "scheduled",
                 "due_at": due, "created": time.time(), "title": clip.get("title") or clip.get("hook") or "Clip",
                 "score": clip.get("score", 0), "tries": 0, "url": "", "remote_id": "", "error": None, "views": None,
                 "now": bool(now), "yt_native": False, "yt_stage": "pending" if yt_pending else ""}
            _posts.append(p)
            made.append(p)
        _save()
    for p in made:
        _mirror(p)
    return made


def enqueue_batch(job: dict, account_ids: list, mode: str = "ai", gap_min: int = 180,
                  tz_offset_min: int | None = None, tz_name: str = "", clip_ids: list = None) -> dict:
    """Schedule all eligible finished clips of a video automatically across peak view slots or fixed intervals."""
    if not account_ids:
        raise ValueError("Pick at least one connected account first.")
    ready_clips = [c for c in job.get("clips", []) if c.get("status") == "done"]
    if clip_ids:
        want_ids = set(clip_ids)
        ready_clips = [c for c in ready_clips if c["id"] in want_ids]
    if not ready_clips:
        raise ValueError("This video has no finished clips to schedule.")

    scheduled_posts = []
    skipped_review = 0
    already_queued = 0
    for idx, clip in enumerate(ready_clips):
        if clip.get("needs_review") and not clip.get("review_cleared"):
            skipped_review += 1
            continue
        # Only queue accounts that do not already hold an active/posted post for this clip
        todo_accs = [aid for aid in account_ids if not any(
            p.get("job") == job["id"] and p.get("clip") == clip["id"] and p.get("account") == aid
            and p["status"] in OPEN + ("posted",) for p in _mine()
        )]
        if not todo_accs:
            already_queued += 1
            continue
        if mode == "spread":
            dcap = max(1, int(accounts.settings().get("day_limit", 3)))
            step_gap = max(15, int(gap_min or 180))
            due = _next_slot(todo_accs[0], step_gap if scheduled_posts or any(p["account"] in todo_accs and p["status"] in OPEN for p in _mine()) else 0, dcap)
            due = max(time.time() + 180, due)
            made = enqueue(job, clip, todo_accs, now=False, at=due, tz_offset_min=tz_offset_min)
        else:
            rec = best_time(todo_accs, job=job, clip=clip, tz_offset_min=tz_offset_min, tz_name=tz_name, use_ai=(idx == 0))
            made = enqueue(job, clip, todo_accs, now=False, at=rec["at"], tz_offset_min=tz_offset_min)
        scheduled_posts.extend(made)

    if not scheduled_posts:
        if skipped_review:
            raise ValueError(f"{skipped_review} clip(s) need review before scheduling. Approve them first.")
        if already_queued:
            raise ValueError("All clips in this video are already scheduled or posted to the selected account(s).")
        raise ValueError("No clips could be scheduled.")

    return {
        "scheduled": len(scheduled_posts),
        "clips": len({p["clip"] for p in scheduled_posts}),
        "skipped_review": skipped_review,
        "already_queued": already_queued,
        "slots": [{"clip": p["clip"], "title": p["title"], "account_name": p["account_name"],
                   "platform": p["platform"], "due_at": p["due_at"], "yt_pending": p.get("yt_stage") == "pending"}
                  for p in scheduled_posts],
    }


def on_clip_ready(job, clip):
    """Called once when a clip first finishes rendering. A clip made for a campaign with auto-post on goes by the
    campaign's settings (from a video, an upload or a recording alike); otherwise by its streamer's auto-post."""
    if clip.get("needs_review") and not clip.get("review_cleared"):
        issues = clip.get("flagged_words") or (clip.get("compliance") or {}).get("issues") or []
        bad = ", ".join(issues)
        if job.get("creator"):
            creators.log(job["creator"], f"Held from auto-post for review ({bad}): {clip.get('title') or clip.get('hook')}")
        alerts.notify(f"clip held for review ({bad}): {clip.get('title') or clip.get('hook') or clip['id']}", kind="post")
        return
    e = creators.campaign(None, job.get("campaign")) if job.get("campaign") else None
    ap = (e or {}).get("autopost") or {}
    if e and e.get("ready", True) and ap.get("on") and ap.get("accounts"):
        if clip.get("score", 0) < ap["min_score"]:
            return  # includes hand-made clips (score 0): those wait for you to press Post
        from . import campaign_rules
        mine = {a["id"] for a in accounts.list_accounts()}
        ok_accs, skipped = [], []
        for aid in ap["accounts"]:
            if aid not in mine:
                continue
            acc_bad = campaign_rules.check_account(accounts.get(aid), e)
            if acc_bad:
                skipped.append(acc_bad[0])
            else:
                ok_accs.append(aid)
        if skipped and job.get("creator"):
            creators.log(job["creator"], f"Skipped non-compliant account(s): {'; '.join(skipped)}")
        if not ok_accs:
            return
        made = enqueue(job, clip, ok_accs, gap_min=ap["gap_min"], cap=ap["cap"])
        if made and job.get("creator"):
            creators.log(job["creator"], f"{e['name']}: queued for {len(made)} account(s): {clip.get('title') or clip.get('hook')}")
        return
    c = creators.get(job["creator"])
    if not c or not c["autopost"] or not c["accounts"]:
        return
    if clip.get("score", 0) < c["post_min_score"]:
        return  # includes hand-made clips (score 0): those wait for you to press Post
    made = enqueue(job, clip, c["accounts"])
    if made:
        creators.log(c["id"], f"Queued for {len(made)} account(s): {clip.get('title') or clip.get('hook')}")


def _caption(clip, creator):
    # A description the person wrote themselves is posted as it is, without the AI's hashtags added to it, and
    # one that already ends with its hashtags does not get them twice.
    tags = "" if clip.get("fixed_description") or clip.get("hashtags_in_description") else " ".join("#" + h for h in clip.get("hashtags", []))
    return "\n\n".join(x for x in (clip.get("description", ""), tags, creator.get("post_footer", "")) if x)


_yt_pause = [0.0]          # YouTube posts wait until this time (the app's daily allowance from Google is used up)


def _pacific_midnight() -> float:
    """The next midnight in California, when Google's daily API allowance resets."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("America/Los_Angeles"))
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()


def _post(p):
    if p.get("platform") == "youtube" and time.time() < _yt_pause[0]:
        p.update(due_at=_yt_pause[0] + 60)
        _save()
        return
    job = jobs.get(p["job"])
    clip = next((c for c in job["clips"] if c["id"] == p["clip"]), None) if job else None
    acc = accounts.get(p["account"])
    try:
        if clip and clip.get("status") in ("queued", "rendering"):
            # the clip is being made again with new changes: post the new version once it's ready
            p.update(status="scheduled", due_at=time.time() + 30)
            _save()
            return
        if not clip or clip.get("status") != "done":
            raise RuntimeError("The clip no longer exists or is not finished.")
        if not acc:
            raise RuntimeError("That account was disconnected.")
        path = Path(job["dir"]) / "clips" / clip["file"]
        creator = creators.get(job["creator"]) or dict(creators.DEFAULTS, name="clips")
        title, cap = clip.get("title") or clip.get("hook") or "Clip", _caption(clip, creator)
        native_sched = (acc["platform"] == "youtube" and p.get("yt_stage") == "pending"
                        and float(p.get("due_at") or 0) > time.time() + 120 and creator.get("privacy", "public") == "public")
        if acc["platform"] == "youtube":
            try:
                rid, url = accounts.youtube_upload(acc, path, title, cap + "\n\n#Shorts", clip.get("hashtags", []),
                                                   creator["privacy"], publish_at=p["due_at"] if native_sched else None)
            except Exception as yt_err:
                if native_sched and any(tok in str(yt_err).lower() for tok in ("publishat", "publish_at", "invalidpublishat", "scheduled")):
                    # Channel or privacy cannot accept YouTube native publishAt -> fall back to VClip local schedule timer
                    p.update(status="scheduled", yt_native=False, yt_stage="local", error=None)
                    _save()
                    _mirror(p)
                    return
                raise
        elif acc["platform"] == "instagram":
            rid, url = accounts.instagram_upload(acc, path, f"{title}\n\n{cap}", job["id"])
        elif acc["platform"] == "tiktok":
            rid, url = accounts.tiktok_upload(acc, path, f"{title}\n\n{cap}", creator["privacy"])
        else:
            raise RuntimeError("That kind of account is no longer supported.")
        if acc["platform"] == "youtube" and p.get("status") == "cancelled":
            try:
                accounts.youtube_delete(acc, rid)
            except Exception:  # noqa: BLE001
                pass
            return
        if acc["platform"] == "youtube" and native_sched:
            p.update(status="scheduled", yt_native=True, yt_stage="scheduled", processing=True,
                     uploaded_at=time.time(), remote_id=rid, url=url, error=None)
            creators.log(p["creator"], f"Scheduled directly on YouTube ({acc['name']}): {title}")
        elif acc["platform"] == "youtube":
            # the file is there, but YouTube still processes it (its link shows "processing" until then): the post
            # stays "posting" and becomes "posted" once YouTube says it's ready to watch (_processing below)
            p.update(status="posting", processing=True, uploaded_at=time.time(), remote_id=rid, url=url, error=None)
        else:
            p.update(status="posted", posted_at=time.time(), remote_id=rid, url=url, error=None)
            creators.log(p["creator"], f"Posted to {acc['name']}: {title}")
    except Exception as e:  # noqa: BLE001
        if "quotaExceeded" in str(e) or "dailyLimitExceeded" in str(e):
            # the app's own daily allowance from Google (every channel together) is used up: every YouTube post waits
            # until it resets (midnight Pacific time), then goes out in order. Nothing fails.
            _yt_pause[0] = _pacific_midnight()
            p.update(status="scheduled", due_at=_yt_pause[0] + 60,
                     error="YouTube's daily upload allowance is used up. It will post after it resets.")
            _save()
            _mirror(p)
            return
        if ("uploadLimitExceeded" in str(e) or "exceeded the number of videos" in str(e)) and p.get("waited", 0) < 3:
            # YouTube's own limit on how many videos this channel may upload in a day: trying again in 10 minutes
            # only fails again, so this clip waits for tomorrow (up to three days), and the card says why.
            p["waited"] = p.get("waited", 0) + 1
            lt = time.localtime(time.time() + 86400)
            p.update(status="scheduled", due_at=time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 9, 0, 0, 0, 0, -1)),
                     error="YouTube's daily upload limit for this channel was reached. It will post tomorrow.")
            _save()
            _mirror(p)
            return
        p["tries"] += 1
        p["error"] = str(e)[-300:]
        if p["tries"] < 3 and clip and acc:
            p.update(status="scheduled", due_at=time.time() + 600)  # try again in 10 minutes
        else:
            p["status"] = "failed"
            creators.log(p["creator"], f"Post failed on {p['account_name']}: {p['error']}")
            alerts.notify(f"post failed on {p['account_name']} ({p['title']}): {p['error'][:200]}", kind="post")
    _save()
    _mirror(p)


def _go(p):
    try:
        with ctx.as_user(p["user"]):
            _post(p)
    except Exception:  # noqa: BLE001
        pass


def _run():
    # Posts go out on time: future YouTube posts upload ahead of time via YouTube publishAt; others wait for due_at.
    while True:
        time.sleep(3)
        now = time.time()
        for p in list(_posts):
            if p["status"] != "scheduled" or not p.get("user"):
                continue
            try:
                with ctx.as_user(p["user"]):
                    if p.get("yt_native"):
                        if p["due_at"] <= now:
                            with _lock:
                                if p["status"] == "scheduled" and p.get("yt_native"):
                                    p.update(status="posted", posted_at=p["due_at"], processing=False, yt_stage="published", error=None)
                                    _save()
                            _mirror(p)
                            creators.log(p.get("creator"), f"Published on YouTube ({p['account_name']}): {p.get('title', '')}")
                        continue
                    paused = accounts.settings()["paused"]
                    want_local = p["due_at"] <= now and (not paused or p.get("now"))
                    want_yt_ahead = (p.get("platform") == "youtube" and p.get("yt_stage") == "pending"
                                     and p["due_at"] > now + 120 and not paused)
                    if not (want_local or want_yt_ahead):
                        continue
                    with _lock:
                        if p["status"] != "scheduled":
                            continue
                        p["status"] = "posting"
                threading.Thread(target=_go, args=(p,), daemon=True).start()
            except Exception:  # noqa: BLE001
                pass


PROCESSING_MAX = 3 * 3600      # YouTube is still busy after this long: counted as posted (the video is there)
REASONS = {"duplicate": "YouTube found it's the same as a video already on the channel.",
           "length": "YouTube says the video is too long.", "copyright": "YouTube rejected it for copyright.",
           "uploadAborted": "The upload stopped before it finished.", "tooSmall": "YouTube says the file is too small.",
           "codec": "YouTube couldn't read the video."}


def _processing():
    """Every 20 seconds: YouTube uploads still being processed by YouTube become posted once it's done, or failed
    (with YouTube's reason) if it turned them down."""
    while True:
        time.sleep(20)
        check_processing()


GONE_CHECK, _gone_at = 6 * 3600, [0.0]


def check_gone(days=14):
    """Every few hours: YouTube posts from the last two weeks that YouTube no longer has (deleted on the channel, or
    taken down) stop showing as posted, and say what happened."""
    recent = [p for p in list(_posts) if p.get("platform") == "youtube" and p["status"] == "posted" and p.get("remote_id")
              and p.get("user") and time.time() - float(p.get("posted_at") or 0) < days * 86400]
    changed = False
    for uid in {p["user"] for p in recent}:
        try:
            with ctx.as_user(uid):
                for aid in {p["account"] for p in recent if p["user"] == uid}:
                    acc = accounts.get(aid)
                    ps = [p for p in recent if p["user"] == uid and p["account"] == aid]
                    if not acc:
                        continue
                    states = accounts.youtube_states(acc, [p["remote_id"] for p in ps])
                    for p in ps:
                        state, why = states.get(p["remote_id"], ("processed", ""))
                        if state in ("deleted", "rejected"):
                            p.update(status="failed", removed=True, error=REASONS.get(why) or "This video is no longer on YouTube: it was deleted on the channel or taken down by YouTube.")
                            _mirror(p)
                            changed = True
        except Exception:  # noqa: BLE001 - looked at again next time
            pass
    if changed:
        _save()


def check_processing():
    if time.time() - _gone_at[0] > GONE_CHECK:
        _gone_at[0] = time.time()
        try:
            check_gone()
        except Exception:  # noqa: BLE001
            pass
    """YouTube uploads still being processed: posted once YouTube is done, failed if it turned them down."""
    waiting = [p for p in list(_posts) if p.get("user") and (
        (p["status"] == "posting" and p.get("processing"))
        or (p["status"] == "scheduled" and p.get("yt_native") and (p.get("processing") or p["due_at"] <= time.time()))
    )]
    for uid in {p["user"] for p in waiting}:
        try:
            with ctx.as_user(uid):
                mine = [p for p in waiting if p["user"] == uid]
                for aid in {p["account"] for p in mine}:
                    acc = accounts.get(aid)
                    ps = [p for p in mine if p["account"] == aid]
                    if not acc:
                        for p in ps:
                            p.update(status="failed", processing=False, error="That account was disconnected.")
                            _mirror(p)
                        continue
                    states = accounts.youtube_states(acc, [p["remote_id"] for p in ps if p.get("remote_id")])
                    for p in ps:
                        if not p.get("remote_id"):
                            continue
                        state, why = states.get(p["remote_id"], ("uploaded", ""))
                        late = time.time() - p.get("uploaded_at", time.time()) > PROCESSING_MAX
                        if p["status"] == "scheduled" and p.get("yt_native"):
                            if state in ("failed", "rejected", "deleted"):
                                msg = REASONS.get(why) or ("The video was deleted on YouTube." if state == "deleted" else f"YouTube couldn't finish the video ({why or state}).")
                                p.update(status="failed", processing=False, yt_native=False, yt_stage="", error=msg)
                                creators.log(p["creator"], f"Scheduled post failed on {p['account_name']}: {msg}")
                            elif p["due_at"] <= time.time() and state in ("processed", "uploaded"):
                                p.update(status="posted", processing=False, posted_at=p["due_at"], yt_stage="published", error=None)
                                creators.log(p["creator"], f"Published on YouTube ({p['account_name']}): {p.get('title', '')}")
                            elif state == "processed" and p.get("processing"):
                                p.update(processing=False, error=None)
                            else:
                                continue
                            _mirror(p)
                            continue
                        if state == "processed" or (state == "uploaded" and late):
                            p.update(status="posted", processing=False, posted_at=time.time(), error=None)
                            creators.log(p["creator"], f"Posted to {p['account_name']}: {p.get('title', '')}")
                        elif state in ("failed", "rejected", "deleted"):
                            msg = REASONS.get(why) or ("The video was deleted on YouTube." if state == "deleted" else f"YouTube couldn't finish the video ({why or state}).")
                            p.update(status="failed", processing=False, error=msg)
                            creators.log(p["creator"], f"Post failed on {p['account_name']}: {msg}")
                            alerts.notify(f"post failed on {p['account_name']} ({p.get('title', '')}): {msg}", kind="post")
                        else:
                            continue
                        _mirror(p)
        except Exception:  # noqa: BLE001 - asked again in 20 seconds
            pass
    if waiting:
        _save()


def _stats_for(recent):
    for aid in {p["account"] for p in recent if p["platform"] == "youtube"}:
        acc = accounts.get(aid)
        if acc:
            views = accounts.youtube_views(acc, [p["remote_id"] for p in recent if p["account"] == aid])
            for p in recent:
                if p["account"] == aid and p["remote_id"] in views:
                    p["views"] = views[p["remote_id"]]
    for p in recent:
        acc = accounts.get(p["account"]) if p["platform"] == "instagram" else None
        if acc:
            v = accounts.instagram_views(acc, p["remote_id"])
            if v is not None:
                p["views"] = v


def _stats():
    while True:
        for uid in {p.get("user") for p in _posts if p.get("user")}:
            try:
                with ctx.as_user(uid):
                    _stats_for([p for p in _mine() if p["status"] == "posted" and time.time() - p["posted_at"] < 14 * 86400])
            except Exception:  # noqa: BLE001
                pass
        _save()
        time.sleep(1800)


def cancel(pid) -> dict:
    yt_rm = None
    with _lock:
        p = next((p for p in _mine() if p["id"] == pid), None)
        if not p or (p["status"] != "scheduled" and not (p["status"] == "posting" and p.get("yt_stage") == "pending")):
            raise ValueError("Only posts that are still waiting can be cancelled.")
        if p.get("yt_native") and p.get("remote_id"):
            yt_rm = (p["account"], p["remote_id"])
        p["status"] = "cancelled"
        p["yt_native"] = False
        _save()
    yt_deleted, note = False, ""
    if yt_rm:
        try:
            acc = accounts.get(yt_rm[0])
            if acc:
                accounts.youtube_delete(acc, yt_rm[1])
                yt_deleted = True
        except Exception:  # noqa: BLE001
            note = "Cancelled in VClip, but YouTube refused deletion (reconnect YouTube in Settings or delete the Private draft in YouTube Studio)."
    _mirror(p)
    return {"yt_deleted": yt_deleted, "note": note}


def retry(pid):
    with _lock:
        p = next((p for p in _mine() if p["id"] == pid), None)
        if not p or p["status"] not in ("failed", "cancelled"):
            raise ValueError("Only failed or cancelled posts can be retried.")
        p.update(status="scheduled", due_at=time.time(), tries=0, error=None, yt_native=False, yt_stage="")
        _save()
    _mirror(p)


def move(pid, at):
    """Give a waiting post a new time, picked on the schedule. Syncs native YouTube schedule if already uploaded."""
    t = _when(at)
    with _lock:
        p = next((p for p in _mine() if p["id"] == pid), None)
        if not p or p["status"] != "scheduled":
            raise ValueError("Only posts that are still waiting can be moved.")
        if p.get("yt_native") and p.get("remote_id"):
            acc = accounts.get(p["account"])
            if acc:
                accounts.youtube_reschedule(acc, p["remote_id"], t)
        p.update(due_at=t, waited=0)
        _save()
    _mirror(p)
    return _row(p, {})


def post_now(pid):
    """Send a waiting post straight away, even while posting is paused (publishes native YouTube uploads at once)."""
    with _lock:
        p = next((p for p in _mine() if p["id"] == pid), None)
        if not p or p["status"] != "scheduled":
            raise ValueError("Only posts that are still waiting can be posted now.")
        if p.get("yt_native") and p.get("remote_id"):
            acc = accounts.get(p["account"])
            if acc:
                accounts.youtube_reschedule(acc, p["remote_id"], None)
            p.update(status="posted", posted_at=time.time(), due_at=time.time(), processing=False, yt_stage="published", now=True, error=None)
        else:
            p.update(due_at=time.time(), now=True, yt_stage="")
        _save()
    _mirror(p)


def waiting() -> int:
    """How many of the signed-in user's posts are still to go out: the count beside Schedule in the sidebar."""
    return sum(1 for p in _mine() if p["status"] in OPEN)


def posted() -> int:
    """How many of the signed-in user's posts have gone out: the sidebar turns its dot green when this grows."""
    return sum(1 for p in _mine() if p["status"] == "posted")


def _row(p, names) -> dict:
    """One post as the schedule shows it: never the owner's id, plus the clip's cover picture when it still exists."""
    r = {k: v for k, v in p.items() if k not in ("user", "remote_id", "tries", "waited")}
    r["creator_name"] = names.get(p.get("creator"), "")
    r["at"] = p.get("posted_at") if p["status"] == "posted" and p.get("posted_at") else p["due_at"]
    job = jobs.get(p["job"])
    clip = next((c for c in job["clips"] if c["id"] == p["clip"]), None) if job else None
    r["cover"] = f"/media/{job['id']}/{clip['cover']}?v={clip.get('version', 0)}" if clip and clip.get("cover") else ""
    r["clip_ok"] = bool(clip and clip.get("status") == "done")
    return r


def schedule(start, end) -> dict:
    """Every post of the signed-in user whose time falls in [start, end): waiting ones by when they go out, posted
    ones by when they went out. Cancelled ones are included so the page can show them when asked."""
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        raise ValueError("Pick the days to show.")
    if not (start == start and end == end) or end <= start or end - start > 62 * 86400:
        raise ValueError("Show at most two months at a time.")
    names = {c["id"]: c["name"] for c in creators.all_creators()}
    rows = []
    for p in _mine():
        t = p.get("posted_at") if p["status"] == "posted" and p.get("posted_at") else p["due_at"]
        if start <= t < end:
            rows.append(_row(p, names))
    rows.sort(key=lambda r: r["at"])
    return {"posts": rows, "paused": accounts.settings()["paused"],
            "accounts": [{"id": a["id"], "platform": a["platform"], "name": a["name"]} for a in accounts.list_accounts()],
            "waiting": waiting(), "day_limit": int(accounts.settings().get("day_limit", 3))}


def overview() -> dict:
    today = _day(time.time())
    _posts = _mine()  # everything below is about the signed-in user only
    rows = []
    all_cs, all_js = creators.all_creators(), jobs.list_jobs()
    for c in all_cs:
        js = [j for j in all_js if j["creator"] == c["id"]]
        clips = [k for j in js for k in j["clips"] if k.get("status") == "done"]
        ps = [p for p in _posts if p["creator"] == c["id"]]
        views = sum(p["views"] or 0 for p in ps)
        rows.append({
            "id": c["id"], "name": c["name"],
            "state": "recording" if live.active_for(c["id"]) else "waiting" if c["auto_watch"] and c["channel"] else "idle",
            "autopost": c["autopost"] and bool(c["accounts"]),
            "clips_today": sum(1 for k in clips if _day(k.get("made_at", 0)) == today), "clips_total": len(clips),
            "posted_today": sum(1 for p in ps if p["status"] == "posted" and _day(p["posted_at"]) == today),
            "posted_total": sum(1 for p in ps if p["status"] == "posted"),
            "queued": sum(1 for p in ps if p["status"] in OPEN), "failed": sum(1 for p in ps if p["status"] == "failed"),
            "views": views, "earnings": round(views / 1000 * c["rate_per_1k"], 2)})
    names = {c["id"]: c["name"] for c in all_cs}
    queue = sorted((p for p in _posts if p["status"] in OPEN), key=lambda p: p["due_at"])
    done = sorted((p for p in _posts if p["status"] in ("posted", "failed")), key=lambda p: -(p.get("posted_at") or p["due_at"]))[:15]
    show = [{**{k: v for k, v in p.items() if k != "user"}, "creator_name": names.get(p["creator"], "")} for p in queue + done]
    # last 14 days, oldest first, for the home graph
    days = [_day(time.time() - 86400 * i) for i in range(13, -1, -1)]
    made, posted, views = {d: 0 for d in days}, {d: 0 for d in days}, {d: 0 for d in days}
    for j in all_js:
        for k in j["clips"]:
            d = _day(k.get("made_at") or j["created"])
            if k.get("status") == "done" and d in made:
                made[d] += 1
    for p in _posts:
        if p["status"] == "posted" and _day(p["posted_at"]) in posted:
            posted[_day(p["posted_at"])] += 1
            views[_day(p["posted_at"])] += p["views"] or 0
    daily = [{"day": d, "clips": made[d], "posted": posted[d], "views": views[d]} for d in days]
    return {"paused": accounts.settings()["paused"], "creators": rows, "posts": show, "daily": daily,
            "alerts": alerts.configured(), "recording": len(live.active_mine())}


def digest_text() -> str:
    o = overview()
    lines = ["VClip daily summary"]
    for r in o["creators"]:
        lines.append(f"- {r['name']}: {r['state']}, {r['clips_today']} clips today, {r['posted_today']} posted today, "
                     f"{r['queued']} waiting, {r['failed']} failed, {r['views']} views")
    if not o["creators"]:
        lines.append("No creators set up yet.")
    if o["paused"]:
        lines.append("Posting is paused.")
    return "\n".join(lines)


def start():
    with _lock:
        for p in _posts:
            if p["status"] == "posting" and not p.get("processing"):  # interrupted mid-upload last time
                p.update(status="failed", error="The studio closed during this upload. Check the account, then retry.")
        _save()
    jobs.on_clip_ready.append(on_clip_ready)
    threading.Thread(target=_run, daemon=True).start()
    threading.Thread(target=_stats, daemon=True).start()
    threading.Thread(target=_processing, daemon=True).start()
    threading.Thread(target=alerts.digest_loop, args=(digest_text,), daemon=True).start()
    threading.Thread(target=alerts.keep_awake_loop,
                     args=(lambda: bool(live.active()) or any(p["status"] in OPEN for p in _posts),), daemon=True).start()
