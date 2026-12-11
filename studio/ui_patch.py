"""Runtime UI enhancements injected into web/index.html when serving /app, keeping web/index.html unmodified."""

_PATCHES = [
    (
        '      <div class="ttl2" title="${esc(c.title || c.hook || "")}">${esc(c.title || c.hook || "Untitled clip")}</div>\n'
        '      ${c.status === "done" ? clipWhere(c) : ""}',
        '      <div class="ttl2" title="${esc(c.title || c.hook || "")}">${esc(c.title || c.hook || "Untitled clip")}</div>\n'
        '      ${c.needs_review && !c.review_cleared ? `<div style="margin:4px 0"><span class="pill warn" title="Matched: ${esc((c.flagged_words || []).join(", "))}">Check before posting</span></div>` : ""}\n'
        '      ${c.status === "done" ? clipWhere(c) : ""}',
    ),
    (
        '        <label class="f">Who can see posts (YouTube, TikTok)<select data-k="privacy">${opts({public:"Public", unlisted:"Unlisted", private:"Private"}, c.privacy)}</select></label></div></div>',
        '        <label class="f">Who can see posts (YouTube, TikTok)<select data-k="privacy">${opts({public:"Public", unlisted:"Unlisted", private:"Private"}, c.privacy)}</select></label>\n'
        '        <label class="f span">Restricted words (hold auto-post for review)<input data-k="banned_words" value="${esc((c.banned_words || []).join(", "))}" placeholder="sponsor, swearword, competitor"><small class="sub" style="font-weight:400">Comma-separated words. Clips matching any word in title, hook, caption, or speech are held for manual approval.</small></label></div></div>',
    ),
    (
        'const creatorForm = () => { const d = {}; $$("#cform [data-k]").forEach(i => { if (i.type === "radio") { if (i.checked) d[i.dataset.k] = i.value; } else d[i.dataset.k] = i.type === "checkbox" ? i.checked : i.dataset.json ? JSON.parse(i.value) : i.value; }); if (S.ctab !== "campaign") d.accounts = $$("#cform [data-acc]:checked").map(i => i.value); return d; };',
        'const creatorForm = () => { const d = {}; $$("#cform [data-k]").forEach(i => { if (i.type === "radio") { if (i.checked) d[i.dataset.k] = i.value; } else if (i.dataset.k === "banned_words") { d[i.dataset.k] = i.value.split(/[\\n,]+/).map(x => x.trim()).filter(Boolean); } else d[i.dataset.k] = i.type === "checkbox" ? i.checked : i.dataset.json ? JSON.parse(i.value) : i.value; }); if (S.ctab !== "campaign") d.accounts = $$("#cform [data-acc]:checked").map(i => i.value); return d; };',
    ),
    (
        '  const band = look.layout === "podcast" ? half("up") + half("low")\n'
        '    : g.stack ? `<div class="tp9-band" style="top:${pct(g.top)};height:${pct(g.h)}"${vb}>${mov}</div>`\n'
        '    : look.layout === "crop" ? `<div class="tp9-band full"${vb}>${mov}</div>` : `${fill}<div class="tp9-band" style="top:${pct(g.top)};height:${pct(g.h)}"${vb}>${mov}</div>`;\n'
        '  // the cam box: the real cam from the preview video (where it was drawn, else where it was found), else a placeholder;\n'
        '  // it plays only in the editor (a page of styles shows its first picture, to stay light)\n'
        '  const m = look.layout === "podcast" ? null : look.cam, sc = look.cam_src || S.tpl.sample_cam, view = sc ? tplInset(sc) : "";\n'
        '  const real = sc ? (o.video === "full" ? tplVid(view) : `<img src="${tplSrc("jpg")}" alt="" decoding="async" style="${view}">`) : "";\n'
        '  // corners: % of the cam box\'s shorter side (50: fully round), as the clip draws them\n'
        '  const cs = look.cam_style || {}, cst = (cs.r && m ? `border-radius:${tplPx(Math.min(cs.r, 50) / 100 * Math.min(m.w * 10.8, m.h * 19.2))};` : "") + (cs.bw ? `--cb:inset 0 0 0 ${tplPx(cs.bw)} #${cs.bc || "FFFFFF"};` : "");\n'
        '  const cam = m ? `<div class="tp9-cam${o.edit ? " drag" : ""}${g.stack ? " stack" : ""}${real ? " real" : ""}${cs.r || cs.bw ? " styled" : ""}" data-drag="cam" data-name="Streamer cam" style="left:${m.x}%;top:${m.y}%;width:${m.w}%;height:${m.h}%;${cst}">${real || CAM_ART}${o.mini ? "" : "<b>Streamer cam</b>"}${o.edit ? `${RS}` : ""}</div>` : "";',
        '  const isSide = look.layout === "side" && !look.cam;\n'
        '  const fullCam = ["crop", "gameplay", "pip_tl", "pip_tr", "pip_bl", "pip_br", "circle"].includes(look.layout);\n'
        '  const band = look.layout === "podcast" ? half("up") + half("low")\n'
        '    : isSide ? `<div class="tp9-band" style="top:0;left:36%;right:0;height:100%"${vb}>${mov}</div>`\n'
        '    : g.stack ? `<div class="tp9-band" style="top:${pct(g.top)};height:${pct(g.h)}"${vb}>${mov}</div>`\n'
        '    : fullCam ? `<div class="tp9-band full"${vb}>${mov}</div>` : `${fill}<div class="tp9-band" style="top:${pct(g.top)};height:${pct(g.h)}"${vb}>${mov}</div>`;\n'
        '  const autoCam = !look.cam && ({\n'
        '    pip_tl: {x: 3, y: 4, w: 36, h: 15}, pip_tr: {x: 61, y: 4, w: 36, h: 15},\n'
        '    pip_bl: {x: 3, y: 75, w: 36, h: 15}, pip_br: {x: 61, y: 75, w: 36, h: 15},\n'
        '    circle: {x: 33, y: 4, w: 34, h: 19.1}, side: {x: 0, y: 0, w: 36, h: 100},\n'
        '  }[look.layout] || null);\n'
        '  const m = look.layout === "podcast" ? null : (look.cam || autoCam), sc = look.cam_src || S.tpl.sample_cam, view = sc ? tplInset(sc) : "";\n'
        '  const real = sc ? (o.video === "full" ? tplVid(view) : `<img src="${tplSrc("jpg")}" alt="" decoding="async" style="${view}">`) : "";\n'
        '  const cs = look.layout === "circle" ? {r: 50, bw: look.cam_style?.bw || 4, bc: look.cam_style?.bc || "FFFFFF"} : (look.cam_style || {});\n'
        '  const cst = (cs.r && m ? `border-radius:${tplPx(Math.min(cs.r, 50) / 100 * Math.min(m.w * 10.8, m.h * 19.2))};` : "") + (cs.bw ? `--cb:inset 0 0 0 ${tplPx(cs.bw)} #${cs.bc || "FFFFFF"};` : "");\n'
        '  const cam = m ? `<div class="tp9-cam${o.edit && look.cam ? " drag" : ""}${g.stack ? " stack" : ""}${real ? " real" : ""}${cs.r || cs.bw ? " styled" : ""}" data-drag="cam" data-name="Streamer cam" style="left:${m.x}%;top:${m.y}%;width:${m.w}%;height:${m.h}%;${cst}">${real || CAM_ART}${o.mini ? "" : "<b>Streamer cam</b>"}${o.edit && look.cam ? `${RS}` : ""}</div>` : "";',
    ),
    (
        '  if (o.play) S.tplPlay[o.play] = look;\n'
        '  const n = Math.max(1, Math.min(look.cap.per, 5)), group = o.play ? Math.floor(performance.now() / 1000 / TPL_STEP / n) : null;\n'
        '  return `<div class="tp9${o.mini ? " mini" : ""}${o.focus ? " f-" + o.focus : ""}"${o.play ? ` data-play="${esc(o.play)}"` : ""}>${band}${cam}${hook}${tplCap(look, {...o, group})}${o.edit ? `<div class="tp9-guide" hidden></div>` : ""}</div>`;',
        '  const pol = look.polish || {};\n'
        '  const pbar = pol.progress ? `<div style="position:absolute;left:0;bottom:0;width:62%;height:4px;background:#${esc(pol.progress_color || "FF2E63")};z-index:8"></div>` : "";\n'
        '  const cred = pol.credit && !o.mini ? `<div style="position:absolute;left:0;right:0;bottom:2.4%;text-align:center;font-size:${tplPx(28)};color:rgba(255,255,255,.85);text-shadow:0 1px 3px #000;z-index:7">${esc(pol.credit)}</div>` : "";\n'
        '  if (o.play) S.tplPlay[o.play] = look;\n'
        '  const n = Math.max(1, Math.min(look.cap.per, 5)), group = o.play ? Math.floor(performance.now() / 1000 / TPL_STEP / n) : null;\n'
        '  const asp = !o.mini && look.aspect && look.aspect !== "9:16" ? ` style="aspect-ratio:${look.aspect.replace(":", "/")}"` : "";\n'
        '  return `<div class="tp9${o.mini ? " mini" : ""}${o.focus ? " f-" + o.focus : ""}"${asp}${o.play ? ` data-play="${esc(o.play)}"` : ""}>${band}${cam}${hook}${tplCap(look, {...o, group})}${cred}${pbar}${o.edit ? `<div class="tp9-guide" hidden></div>` : ""}</div>`;',
    ),
    (
        '  ["Split screen", {layout: "split", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Gameplay + facecam", {layout: "gameplay", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '];',
        '  ["Split screen", {layout: "split", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Gameplay + facecam", {layout: "gameplay", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Cam top-left", {layout: "pip_tl", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Cam top-right", {layout: "pip_tr", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Cam bottom-left", {layout: "pip_bl", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Cam bottom-right", {layout: "pip_br", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '  ["Circle cam", {layout: "circle", cam: null, cam_style: {r: 50, bw: 4, bc: "FFFFFF"}}],\n'
        '  ["Side by side", {layout: "side", cam: null, cam_style: NO_CAM_LOOK}],\n'
        '];',
    ),
    (
        '[["captions", "Captions"], ["heading", "Heading"], ["layout", "Layout"]]',
        '[["captions", "Captions"], ["heading", "Heading"], ["layout", "Layout"], ["polish", "Polish"]]',
    ),
    (
        'const key = E.look.layout + JSON.stringify([E.look.cam, E.look.cam_style, E.look.cam_src, E.look.game_src]);',
        'const key = E.look.layout + (E.look.aspect || "9:16") + JSON.stringify([E.look.cam, E.look.cam_style, E.look.cam_src, E.look.game_src, E.look.polish]);',
    ),
    (
        '  } else {\n'
        '    const lay = Object.entries(S.tpl.layouts || {}).map(([k, l]) => tile("layout", k, `${tplPrev({...E.look, layout: k, cam: k === "podcast" ? null : E.look.cam, hook: {...E.look.hook, show: false}, cap: {...c, y: null}}, {mini: true})}<em>${esc(l)}</em>`, E.look.layout === k)).join("");\n'
        '    const pod = E.look.layout === "podcast";\n'
        '    E.look.cam_style ||= {r: 0, bw: 0, bc: "FFFFFF"};\n'
        '    const m = E.look.cam, at = (k, l, v) => `<button type="button" class="btn sm${m && JSON.stringify(m) === JSON.stringify(v) ? " primary" : ""}" data-act="tplcam" data-k="${k}">${l}</button>`;\n'
        '    const pre = presets(LAYOUT_PRESETS, E.look, v => ({...E.look, ...v, hook: {...E.look.hook, show: false}}));\n'
        '    box.innerHTML = `${pre}<div class="tpe-sec"><h4>Video</h4><div class="tpe-lays">${lay}</div>',
        '  } else if (E.tab === "polish") {\n'
        '    E.look.polish ||= {progress: false, progress_color: "FF2E63", outro_text: "", outro_sec: 3, credit: "", bleep: false, music: false, music_vol: 18, music_riser: true};\n'
        '    const p = E.look.polish;\n'
        '    const textInput = (path, label, val, ph, max) => `<div class="tpe-row"><span>${label}</span><input class="tpe-tx" style="flex:1;max-width:220px;padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--ink)" data-tx="${path}" value="${esc(val || "")}" placeholder="${esc(ph)}" maxlength="${max}"></div>`;\n'
        '    box.innerHTML = `<div class="tpe-sec"><h4>Progress bar</h4>${toggle("polish.progress", "Show playback progress bar", !!p.progress)}${p.progress ? colors("polish.progress_color", "Bar colour") : ""}</div>\n'
        '      <div class="tpe-sec"><h4>Credit &amp; Outro ribbon</h4>${textInput("polish.credit", "Credit line", p.credit, "Clip: @channel", 50)}\n'
        '        ${textInput("polish.outro_text", "Outro ribbon", p.outro_text, "Follow for Part 2", 60)}\n'
        '        ${p.outro_text ? range("polish.outro_sec", "Outro duration", 2, 10, p.outro_sec || 3, v => v + " s") : ""}</div>\n'
        '      <div class="tpe-sec"><h4>Safety censoring</h4>${toggle("polish.bleep", "Bleep &amp; blur restricted words", !!p.bleep)}<p class="tpe-note">Mutes audio with a soft bleep and blurs the facecam during restricted words set in Settings → Safety or Creator Setup.</p></div>\n'
        '      <div class="tpe-sec"><h4>Background music bed</h4>\n'
        '        <div class="row" style="margin-bottom:10px"><button type="button" class="btn sm" data-act="tplmusic">${ic("up")}${S.tpl.has_music ? "Replace music file" : "Upload music (MP3/WAV)"}</button>\n'
        '          ${S.tpl.has_music ? `<button type="button" class="btn sm ghost" data-act="tplmusicdel">${ic("trash")}Remove</button>` : ""}</div>\n'
        '        ${toggle("polish.music", "Mix music under clip", !!p.music)}\n'
        '        ${p.music ? `${range("polish.music_vol", "Music volume", 5, 60, p.music_vol || 18, v => v + "%")}${toggle("polish.music_riser", "Rise in final 3 seconds", p.music_riser !== false)}` : ""}</div>`;\n'
        '  } else {\n'
        '    const aspects = Object.entries(S.tpl.aspects || {"9:16": "Vertical (9:16)", "1:1": "Square (1:1)", "4:5": "Portrait (4:5)", "16:9": "Landscape (16:9)"}).map(([k, l]) =>\n'
        '      tile("aspect", k, `<span>${esc(k)}</span><em>${esc(l.replace(/\\s*\\(.+\\)/, ""))}</em>`, (E.look.aspect || "9:16") === k)).join("");\n'
        '    const lay = Object.entries(S.tpl.layouts || {}).map(([k, l]) => tile("layout", k, `${tplPrev({...E.look, layout: k, cam: k === "podcast" ? null : E.look.cam, hook: {...E.look.hook, show: false}, cap: {...c, y: null}}, {mini: true})}<em>${esc(l)}</em>`, E.look.layout === k)).join("");\n'
        '    const pod = E.look.layout === "podcast";\n'
        '    E.look.cam_style ||= {r: 0, bw: 0, bc: "FFFFFF"};\n'
        '    const m = E.look.cam, at = (k, l, v) => `<button type="button" class="btn sm${m && JSON.stringify(m) === JSON.stringify(v) ? " primary" : ""}" data-act="tplcam" data-k="${k}">${l}</button>`;\n'
        '    const pre = presets(LAYOUT_PRESETS, E.look, v => ({...E.look, ...v, hook: {...E.look.hook, show: false}}));\n'
        '    box.innerHTML = `${pre}<div class="tpe-sec"><h4>Aspect ratio</h4><div class="seg" style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px">${aspects}</div></div>\n'
        '      <div class="tpe-sec"><h4>Video</h4><div class="tpe-lays">${lay}</div>',
    ),
    (
        '    : t.dataset.tr === "cam_style.bw" ? (Number(t.value) ? t.value + " px" : "None") : (Number(t.value) || "None"); }\n'
        '  if (t.dataset.tc) { tplSet(t.dataset.tc, t.value.slice(1).toUpperCase()); }',
        '    : t.dataset.tr === "cam_style.bw" ? (Number(t.value) ? t.value + " px" : "None")\n'
        '    : t.dataset.tr === "polish.outro_sec" ? t.value + " s"\n'
        '    : t.dataset.tr === "polish.music_vol" ? t.value + "%" : (Number(t.value) || "None"); }\n'
        '  if (t.dataset.tx && t.closest("#tpectl")) { tplSet(t.dataset.tx, t.value); }\n'
        '  if (t.dataset.tc) { tplSet(t.dataset.tc, t.value.slice(1).toUpperCase()); }',
    ),
    (
        '  if (a === "tplvideo") return tplVideoDlg();\n'
        '  if (a === "gotpls") { closePicks(); for (const x of ["#tpldlg", "#clipdlg"]) if ($(x)?.open) $(x).close(); return go("styles"); }',
        '  if (a === "tplvideo") return tplVideoDlg();\n'
        '  if (a === "tplmusic") {\n'
        '    const pick = document.createElement("input");\n'
        '    pick.type = "file"; pick.accept = ".mp3,.wav,.m4a,.aac,.ogg,.flac,audio/*";\n'
        '    pick.onchange = async () => {\n'
        '      const f = pick.files[0]; if (!f) return;\n'
        '      if (f.size > 25 * 1024 * 1024) return toast("That audio file is over 25 MB.", "bad");\n'
        '      const fd = new FormData(); fd.append("file", f);\n'
        '      try { S.tpl = await api("/api/templates/music", {method: "POST", body: fd}); toast("Music uploaded.", "ok"); tplCtl(); }\n'
        '      catch (er) { toast(er.message, "bad"); }\n'
        '    };\n'
        '    return pick.click();\n'
        '  }\n'
        '  if (a === "tplmusicdel") { S.tpl = await api("/api/templates/music", {method: "DELETE"}); toast("Music removed.", "ok"); return tplCtl(); }\n'
        '  if (a === "gotpls") { closePicks(); for (const x of ["#tpldlg", "#clipdlg"]) if ($(x)?.open) $(x).close(); return go("styles"); }',
    ),
    (
        '  ["apps", "Connected apps", "plug", "Where your clips get posted"],',
        '  ["apps", "Connected apps", "plug", "Where your clips get posted"],\n'
        '  ["safety", "Safety", "warn", "Restricted words held for review"],',
    ),
    (
        '    if (tab === "apps") {',
        '    if (tab === "safety") {\n'
        '      const st = await api("/api/settings");\n'
        '      body.innerHTML = `<section class="set-sec"><h2>Safety &amp; restricted words</h2><p class="help">Clips whose title, hook, description, hashtags, or spoken words match any restricted word are flagged <b>Check before posting</b> and held from auto-posting until you approve them.</p>\n'
        '        <div class="fields"><label class="f span">Restricted words (comma or newline separated)<textarea id="safe_words" rows="4" placeholder="swearword, sponsorname, competitor">${esc((st.banned_words || []).join(", "))}</textarea></label></div>\n'
        '        <div class="row" style="margin-top:14px"><button class="btn primary" data-act="safesave">${ic("check")}Save words</button></div></section>`;\n'
        '    }\n'
        '    if (tab === "apps") {',
    ),
    (
        '          <button class="btn icon ghost sm" data-act="closedlg" aria-label="Close">${ic("x")}</button></div>',
        '          <button class="btn icon ghost sm" data-act="closedlg" aria-label="Close">${ic("x")}</button></div>\n'
        '        ${c.needs_review && !c.review_cleared ? `<div class="note" style="margin:8px 0">${ic("warn")}<span><b>Check before posting:</b> matched ${esc((c.flagged_words || []).join(", "))}. <button type="button" class="btn sm" data-act="cdapprove">Approve for posting</button></span></div>` : ""}',
    ),
    (
        '    if (a === "cdremake") { const v = $("#cd_tpl")?.value; if (!v) return;\n'
        '      await send(`/api/jobs/${D.jid}/clips/${D.cid}/render`, {template: v}); toast("Making it again in this style. Posts wait for the new version.", "ok"); await tick(); return drawClipDlg(true); }',
        '    if (a === "cdremake") { const v = $("#cd_tpl")?.value; if (!v) return;\n'
        '      await send(`/api/jobs/${D.jid}/clips/${D.cid}/render`, {template: v}); toast("Making it again in this style. Posts wait for the new version.", "ok"); await tick(); return drawClipDlg(true); }\n'
        '    if (a === "cdapprove") {\n'
        '      await send(`/api/jobs/${D.jid}/clips/${D.cid}/approve`, {}); toast("Approved for posting.", "ok"); await tick(); return drawClipDlg(true);\n'
        '    }\n'
        '    if (a === "safesave") {\n'
        '      await send("/api/settings", {banned_words: $("#safe_words").value}, "PUT"); toast("Restricted words saved.", "ok"); return drawSettings();\n'
        '    }',
    ),
]


def apply(html: str) -> str:
    norm = html.replace("\r\n", "\n")
    for old, new in _PATCHES:
        if old in norm:
            norm = norm.replace(old, new, 1)
    return norm
