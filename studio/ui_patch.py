"""Runtime UI enhancements injected into web/index.html when serving /app, keeping web/index.html unmodified."""

_PATCHES = [
    (
        '      <div class="ttl2" title="${esc(c.title || c.hook || "")}">${esc(c.title || c.hook || "Untitled clip")}</div>\n'
        '      ${c.status === "done" ? clipWhere(c) : ""}',
        '      <div class="ttl2" title="${esc(c.title || c.hook || "")}">${esc(c.title || c.hook || "Untitled clip")}</div>\n'
        '      ${(() => { const iss = [...(c.flagged_words || []), ...((c.compliance && !c.compliance.ok ? c.compliance.issues : []) || [])]; return c.needs_review && !c.review_cleared ? `<div style="margin:4px 0"><span class="pill warn" title="${esc(iss.join(" · "))}">Check before posting</span></div>` : (c.compliance && c.compliance.ok && j.campaign ? `<div style="margin:4px 0"><span class="pill ok" title="Matches all campaign rules">Rules OK</span></div>` : ""); })()}\n'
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
        '    const textInput = (path, label, val, ph, max) => `<div class="tpe-row"><span>${label}</span><input class="tpe-tx" style="flex:1;max-width:220px;padding:6px 10px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--text)" data-tx="${path}" value="${esc(val || "")}" placeholder="${esc(ph)}" maxlength="${max}"></div>`;\n'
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
        '        ${(() => { const iss = [...(c.flagged_words || []), ...((c.compliance && !c.compliance.ok ? c.compliance.issues : []) || [])]; return c.needs_review && !c.review_cleared ? `<div class="note" style="margin:8px 0">${ic("warn")}<span><b>Check before posting:</b> ${esc(iss.join(" · ") || "review required")}. <button type="button" class="btn sm" data-act="cdapprove">Approve for posting</button></span></div>` : ""; })()}',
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
        '    }\n'
        '    if (a === "camprulebool") {\n'
        '      const val = b.dataset.v === "true" || b.dataset.v === "1";\n'
        '      cpgDraft(d.key, {rules: {[d.r]: val}}); return drawCampView();\n'
        '    }\n'
        '    if (a === "campaudio") {\n'
        '      const pick = document.createElement("input"); pick.type = "file"; pick.accept = ".mp3,.wav,.m4a,.aac,.ogg,.flac,audio/*";\n'
        '      pick.onchange = async () => {\n'
        '        const f = pick.files[0]; if (!f) return;\n'
        '        if (f.size > 25 * 1024 * 1024) return toast("Audio file must be under 25 MB.", "bad");\n'
        '        const fd = new FormData(); fd.append("file", f);\n'
        '        b.disabled = true; const was = b.innerHTML; b.textContent = "Uploading…";\n'
        '        try { await api(`/api/my-campaigns/${d.key}/audio`, {method: "POST", body: fd}); await loadMyCamps(); toast("Campaign audio track saved.", "ok"); drawCampView(); }\n'
        '        catch (er) { toast(er.message, "bad"); } finally { b.disabled = false; b.innerHTML = was; }\n'
        '      };\n'
        '      return pick.click();\n'
        '    }\n'
        '    if (a === "campaudiodel") {\n'
        '      await send(`/api/my-campaigns/${d.key}/audio`, {}, "DELETE"); await loadMyCamps(); toast("Campaign audio removed.", "ok"); return drawCampView();\n'
        '    }\n'
        '    if (a === "campimportpdf") {\n'
        '      const pick = document.createElement("input"); pick.type = "file"; pick.accept = ".pdf,application/pdf";\n'
        '      pick.onchange = async () => {\n'
        '        const f = pick.files[0]; if (!f) return;\n'
        '        if (f.size > 15 * 1024 * 1024) return toast("PDF must be under 15 MB.", "bad");\n'
        '        const fd = new FormData(); fd.append("file", f);\n'
        '        b.disabled = true; const was = b.innerHTML; b.textContent = "Reading PDF…";\n'
        '        try { const res = await api("/api/my-campaigns/import-rules", {method: "POST", body: fd}); applyImportedCampRules(d.key, res); }\n'
        '        catch (er) { toast(er.message, "bad"); } finally { b.disabled = false; b.innerHTML = was; }\n'
        '      };\n'
        '      return pick.click();\n'
        '    }\n'
        '    if (a === "campimporturl") {\n'
        '      const raw = ($(`#cpg_imp_${d.key}`)?.value || "").trim();\n'
        '      if (!raw) return toast("Paste a rule link or rule text first.", "bad");\n'
        '      const payload = /^https?:\\/\\//i.test(raw) ? {url: raw} : {text: raw};\n'
        '      b.disabled = true; const was = b.innerHTML; b.textContent = "Extracting…";\n'
        '      try { const res = await send("/api/my-campaigns/import-rules", payload); applyImportedCampRules(d.key, res); }\n'
        '      catch (er) { toast(er.message, "bad"); } finally { b.disabled = false; b.innerHTML = was; }\n'
        '    }',
    ),
    (
        '        ${step(1, "What the brand wants", "", `<div class="cpg-brief${e.brief ? "" : " none"}">${esc(e.brief || "No brief yet. Press Edit details to paste what the campaign asks for.")}</div>${e.id ? `<p class="cpg-more" data-more="${esc(e.id)}">${campMore(e.id)}</p>` : ""}`, false)}',
        '        ${step(1, "What the brand wants", "", `<div class="cpg-brief${e.brief ? "" : " none"}">${esc(e.brief || "No brief yet. Press Edit details to paste what the campaign asks for.")}</div>${e.id ? `<p class="cpg-more" data-more="${esc(e.id)}">${campMore(e.id)}</p>` : ""}\n'
        '          <div class="cpg-imp" style="margin-top:12px;padding:12px;border:1px dashed var(--line-2);border-radius:var(--r);background:var(--surface);overflow:hidden;min-width:0">\n'
        '            <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">\n'
        '              <button type="button" class="btn sm" data-act="campimportpdf" data-key="${k}">${ic("up")}Upload Rules PDF</button>\n'
        '              <input class="cpg-in" id="cpg_imp_${k}" style="flex:1;min-width:180px" placeholder="Or paste public rule link (Google Doc / Notion / PDF) or rule text">\n'
        '              <button type="button" class="btn sm primary" data-act="campimporturl" data-key="${k}">Import Rules</button>\n'
        '            </div>\n'
        '            ${r.rule_source ? `<div style="margin-top:10px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:12px;color:var(--dim);min-width:0">\n'
        '              <span class="pill" title="${esc(r.rule_source)}" style="max-width:100%;overflow:hidden;text-overflow:ellipsis">${esc((() => { const s = r.rule_source; const m = s.match(/\\/document\\/d\\/([^/?]+)/) || s.match(/\\/([0-9A-Za-z_-]{16,})(?:\\?|$)/); if (s.includes("googleusercontent.com") || s.includes("docs.google.com")) return "Imported: Google Doc"; try { const u = new URL(s); return "Imported: " + u.hostname; } catch { return "Imported: " + (m ? m[1] : s).slice(0, 48); } })())}</span>\n'
        '              ${r.aspect ? `<span class="pill">${esc(r.aspect)}</span>` : ""}\n'
        '              ${r.logo_required ? `<span class="pill">Logo required</span>` : ""}\n'
        '              ${r.no_tagging ? `<span class="pill">No tagging/@mentions</span>` : ""}\n'
        '              ${r.visual_only ? `<span class="pill">Visual/edit mode</span>` : ""}\n'
        '              ${r.audio_mode && r.audio_mode !== "original" ? `<span class="pill">Audio: ${esc(r.audio_mode)}</span>` : ""}\n'
        '            </div>` : ""}\n'
        '            ${r.official_audio && r.audio_mode !== "sfx_plus_music" ? `<div class="note" style="margin-top:10px;padding:10px 12px;font-size:12.5px">${ic("warn")}<span style="min-width:0;overflow-wrap:anywhere">This brief uses <b>Instagram / TikTok Official Audio</b>. Download the clipped MP4 (quiet SFX) and pick Official Audio inside IG/TikTok, or switch Audio Mode to <b>Song + quiet SFX</b> and upload the MP3 below.</span></div>` : ""}\n'
        '            ${(r.checklist || []).length ? `<ul style="margin:10px 0 0 18px;padding:0;font-size:13px;color:var(--text);line-height:1.5;overflow-wrap:anywhere">${(r.checklist || []).map(it => `<li style="margin:2px 0">${esc(it)}</li>`).join("")}</ul>` : ""}\n'
        '            <div class="row" style="margin-top:10px;gap:8px;align-items:center;flex-wrap:wrap">\n'
        '              <button type="button" class="btn sm" data-act="campaudio" data-key="${k}">${ic("up")}${e.audio ? "Replace campaign song" : "Upload campaign song (MP3/WAV)"}</button>\n'
        '              ${e.audio ? `<span class="pill ok">Song: ${esc(e.audio)}</span><button type="button" class="btn sm ghost" data-act="campaudiodel" data-key="${k}">Remove audio</button>` : ""}\n'
        '            </div>\n'
        '          </div>`, false)}',
    ),
    (
        '          <label class="cpg-row cpg-focus"><span>Look for</span><textarea class="cpg-in" data-mcr="focus" data-key="${k}" rows="2" maxlength="300" placeholder="e.g. clutch plays and big reactions">${esc(r.focus)}</textarea></label>\n'
        '        </details>',
        '          <label class="cpg-row cpg-focus"><span>Look for</span><textarea class="cpg-in" data-mcr="focus" data-key="${k}" rows="2" maxlength="1000" placeholder="e.g. clutch plays and big reactions">${esc(r.focus)}</textarea></label>\n'
        '          <div class="cpg-row"><span>Aspect</span><div class="cpg-chips">${[["", "Use style default"], ["9:16", "9:16"], ["1:1", "1:1"], ["4:5", "4:5"], ["16:9", "16:9"]].map(([v, l]) => chip("camprule", "aspect", v, l, (r.aspect || "") === v)).join("")}</div></div>\n'
        '          <div class="cpg-row"><span>Audio mode</span><div class="cpg-chips">${[["original", "Original"], ["sfx_plus_music", "Song + quiet SFX"], ["sfx_only", "Quiet SFX only"], ["mute_all", "Mute all"]].map(([v, l]) => chip("camprule", "audio_mode", v, l, (r.audio_mode || "original") === v)).join("")}</div></div>\n'
        '          <div class="cpg-row"><span>Source SFX %</span><div class="cpg-nums" style="flex:1">${`<label class="cpg-num"><span>Volume</span><div><input type="number" min="0" max="100" value="${r.sfx_vol ?? 15}" data-mcr="sfx_vol" data-key="${k}"><i>%</i></div></label>`}</div></div>\n'
        '          <div class="cpg-row"><span>Rule flags</span><div class="cpg-chips">\n'
        '            <button type="button" class="cpg-chip${r.logo_required ? " on" : ""}" data-act="camprulebool" data-key="${k}" data-r="logo_required" data-v="${!r.logo_required}">Logo required: ${r.logo_required ? "Yes" : "No"}</button>\n'
        '            <button type="button" class="cpg-chip${r.allow_voiceover === false ? " on" : ""}" data-act="camprulebool" data-key="${k}" data-r="allow_voiceover" data-v="${r.allow_voiceover === false}">Voiceover/subs: ${r.allow_voiceover === false ? "Blocked" : "Allowed"}</button>\n'
        '            <button type="button" class="cpg-chip${r.visual_only ? " on" : ""}" data-act="camprulebool" data-key="${k}" data-r="visual_only" data-v="${!r.visual_only}">Visual/edit mode: ${r.visual_only ? "On" : "Off"}</button>\n'
        '            <button type="button" class="cpg-chip${r.no_tagging ? " on" : ""}" data-act="camprulebool" data-key="${k}" data-r="no_tagging" data-v="${!r.no_tagging}">No tagging/@mentions: ${r.no_tagging ? "Yes" : "No"}</button>\n'
        '            <button type="button" class="cpg-chip${r.allow_bg_music === false ? " on" : ""}" data-act="camprulebool" data-key="${k}" data-r="allow_bg_music" data-v="${r.allow_bg_music === false}">BG music: ${r.allow_bg_music === false ? "Blocked" : "Allowed"}</button>\n'
        '          </div></div>\n'
        '          <label class="cpg-row cpg-focus"><span>Must include</span><textarea class="cpg-in" data-mcrl="must_include" data-sep="nl" data-key="${k}" rows="2" placeholder="One rule per line (moments, keywords, CTA)">${esc((r.must_include || []).join("\\n"))}</textarea></label>\n'
        '          <label class="cpg-row cpg-focus"><span>Must avoid</span><textarea class="cpg-in" data-mcrl="must_avoid" data-sep="nl" data-key="${k}" rows="2" placeholder="One disqualifying rule per line">${esc((r.must_avoid || []).join("\\n"))}</textarea></label>\n'
        '          <label class="cpg-row cpg-focus"><span>Restricted words</span><input class="cpg-in" data-mcrl="banned_words" data-sep="," data-key="${k}" value="${esc((r.banned_words || []).join(", "))}" placeholder="competitor, slur, forbidden term"></label>\n'
        '          <label class="cpg-row cpg-focus"><span>Required @mentions</span><input class="cpg-in" data-mcrl="required_mentions" data-sep="," data-key="${k}" value="${esc((r.required_mentions || []).join(", "))}" placeholder="@brand, @creator"></label>\n'
        '        </details>',
    ),
    (
        '  if (e.target.dataset?.mcf || e.target.dataset?.mcr) {\n'
        '    const t = e.target, k = t.dataset.key, body = t.dataset.mcf ? {[t.dataset.mcf]: t.value} : {rules: {[t.dataset.mcr]: t.value}};\n'
        '    cpgDraft(k, body); return;\n'
        '  }',
        '  if (e.target.dataset?.mcf || e.target.dataset?.mcr || e.target.dataset?.mcrl) {\n'
        '    const t = e.target, k = t.dataset.key;\n'
        '    if (t.dataset.mcrl) {\n'
        '      const arr = t.value.split(t.dataset.sep === "nl" ? /\\n+/ : /[\\n,]+/).map(x => x.trim()).filter(Boolean);\n'
        '      cpgDraft(k, {rules: {[t.dataset.mcrl]: arr}}); return;\n'
        '    }\n'
        '    const body = t.dataset.mcf ? {[t.dataset.mcf]: t.value} : {rules: {[t.dataset.mcr]: t.value}};\n'
        '    cpgDraft(k, body); return;\n'
        '  }',
    ),
    (
        'function cpgDraft(key, body) {',
        'function applyImportedCampRules(key, res) {\n'
        '  const cur = S.mc.list.find(x => x.key === key) || {};\n'
        '  const rules = {focus: res.focus || cur.rules?.focus || "", must_include: res.must_include || [], must_avoid: res.must_avoid || [],\n'
        '    banned_words: res.banned_words || [], required_mentions: res.no_tagging ? [] : (res.required_mentions || []), aspect: res.aspect || "",\n'
        '    logo_required: !!res.logo_required, allow_bg_music: res.allow_bg_music !== false,\n'
        '    audio_mode: res.audio_mode || "original", sfx_vol: res.sfx_vol ?? 15,\n'
        '    allow_voiceover: res.allow_voiceover !== false, visual_only: !!res.visual_only,\n'
        '    no_tagging: !!res.no_tagging, official_audio: !!res.official_audio,\n'
        '    checklist: res.checklist || [], rule_source: res.rule_source || ""};\n'
        '  if (res.min_len) rules.min_len = res.min_len;\n'
        '  if (res.max_len) rules.max_len = res.max_len;\n'
        '  if (res.min_score) rules.min_score = res.min_score;\n'
        '  const patch = {rules};\n'
        '  if (res.summary && (!cur.brief || cur.brief.length < 180)) patch.brief = res.summary;\n'
        '  if (res.hashtags && res.hashtags.length) patch.hashtags = [...new Set([...(cur.hashtags || []), ...res.hashtags])].slice(0, 12);\n'
        '  else if (res.no_tagging || (res.hashtags && !res.hashtags.length && res.rule_source)) patch.hashtags = [];\n'
        '  if (res.overlay_text && !cur.overlay_text) patch.overlay_text = res.overlay_text;\n'
        '  cpgDraft(key, patch); drawCampView();\n'
        '  const bar = $("#cpgbar"); if (bar) bar.hidden = false;\n'
        '  toast(`Extracted ${(res.checklist || []).length || "campaign"} rule(s). Review and click Save changes.`, "ok");\n'
        '}\n'
        'function cpgDraft(key, body) {',
    ),
    (
        'function campNeeds(e) {\n'
        '  const b = (e.brief || "").toLowerCase();\n'
        '  return [\n'
        '    {k: "logo", label: "Logo", need: /logo|watermark|brand mark/.test(b), done: !!e.logo, hint: "Upload the brand\'s logo. It goes on every clip."},\n'
        '    {k: "tags", label: "Hashtags", need: /#|hashtag|tag/.test(b) || true, done: e.hashtags.length > 0, hint: "Add the hashtags the brief asks for."},\n'
        '    {k: "text", label: "Small text", need: /@|link in bio|mention|text on/.test(b), done: !!e.overlay_text, hint: "A handle or line shown under the big text."},\n'
        '  ].filter(x => x.need || x.done);\n'
        '}',
        'function campNeeds(e) {\n'
        '  const b = (e.brief || "").toLowerCase(), r = e.rules || {};\n'
        '  const needTags = r.rule_source ? (e.hashtags.length > 0) : (/no longer a required caption|no required/.test(b) ? false : (/#|hashtag|tag/.test(b) || true));\n'
        '  return [\n'
        '    {k: "logo", label: "Logo", need: !!r.logo_required || /logo|watermark|brand mark/.test(b), done: !!e.logo, hint: "Upload the brand\'s logo. It goes on every clip."},\n'
        '    {k: "audio", label: "Campaign song", need: r.audio_mode === "sfx_plus_music", done: !!e.audio, hint: "Upload the campaign song MP3/WAV to mix over quiet SFX."},\n'
        '    {k: "tags", label: "Hashtags", need: needTags && !r.no_tagging, done: e.hashtags.length > 0, hint: "Add the hashtags the brief asks for."},\n'
        '    {k: "text", label: "Small text", need: !r.no_tagging && /@|link in bio|mention|text on/.test(b), done: !!e.overlay_text, hint: "A handle or line shown under the big text."},\n'
        '  ].filter(x => x.need || x.done);\n'
        '}',
    ),
    (
        '.cp-acts .btn.sm.primary:hover{background:linear-gradient(135deg,#EF4444,#DC2626)!important;border-color:transparent!important;color:#FFFFFF!important;box-shadow:0 6px 18px rgba(239,68,68,.30)}\n'
        '</style>',
        '.cp-acts .btn.sm.primary:hover{background:linear-gradient(135deg,#EF4444,#DC2626)!important;border-color:transparent!important;color:#FFFFFF!important;box-shadow:0 6px 18px rgba(239,68,68,.30)}\n'
        '.msearch{position:relative;display:flex;align-items:center;gap:10px;height:44px;padding:0 14px 0 48px;border-top:1px solid var(--line);background:rgba(0,0,0,.14)}\n'
        '.composer.compact .msearch{padding:0 12px 0 48px;background:rgba(0,0,0,.10)}\n'
        '.msearch>svg{position:absolute;left:20px;width:16px;height:16px;color:var(--faint);pointer-events:none;transition:color .15s ease}\n'
        '.msearch:focus-within>svg{color:var(--brand)}\n'
        '.msearch input[type=text]{flex:1;min-width:0;width:auto;height:42px;margin:0;padding:0;border:0;border-radius:0;background:transparent;color:var(--text);font-size:13.5px;outline:none;box-shadow:none}\n'
        '.msearch input[type=text]::placeholder{color:var(--faint)}\n'
        '.msearch-deep{display:inline-flex;align-items:center;gap:6px;flex:none;height:26px;padding:0 10px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.04);font-size:12px;font-weight:500;color:var(--dim);cursor:pointer;white-space:nowrap;user-select:none;transition:background-color .15s ease,border-color .15s ease,color .15s ease}\n'
        '.msearch-deep:hover{background:rgba(255,255,255,.08);color:var(--text)}\n'
        '.msearch-deep:has(input:checked){background:rgba(239,68,68,.14);border-color:rgba(239,68,68,.38);color:#FCA5A5}\n'
        '.js-ck{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--dim);cursor:pointer;white-space:nowrap;user-select:none}\n'
        '.msearch-deep input,.js-ck input{width:13px;height:13px;margin:0;padding:0;accent-color:var(--brand);cursor:pointer;flex:none}\n'
        '.jsearch{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px;padding:8px 10px 8px 12px;border-radius:12px;background:rgba(255,255,255,.03);border:1px solid var(--line)}\n'
        '.jsearch>svg{width:15px;height:15px;color:var(--faint);flex:none}\n'
        '.jsearch input[type=text]{flex:1;min-width:180px;width:auto;height:32px;background:rgba(0,0,0,.22);border:1px solid var(--line);border-radius:8px;padding:0 10px;color:var(--text);font-size:12.5px;outline:none}\n'
        '.jsearch input[type=text]:focus{border-color:rgba(239,68,68,.55)}\n'
        '.jsearch input[type=text]::placeholder{color:var(--faint)}\n'
        '@media (max-width:560px){.msearch{padding:0 10px 0 42px}.msearch>svg{left:15px}}\n'
        '.job{background:rgba(21,24,32,.62);border:1px solid var(--line);border-radius:16px;padding:15px 18px;margin-bottom:16px;transition:border-color .16s ease}\n'
        '.job:hover{border-color:rgba(255,255,255,.15)}\n'
        '.job-head{margin-bottom:0!important;align-items:center}\n'
        '@media (max-width:720px){.job-head{flex-wrap:wrap}}\n'
        '.jtoggle{height:34px;padding:0 12px;border-radius:999px;background:rgba(255,255,255,.06);border:1px solid var(--line-2);color:var(--text);font-size:12.5px;font-weight:600;gap:7px;transition:background-color .15s ease,border-color .15s ease,color .15s ease}\n'
        '.jtoggle:hover{background:rgba(255,255,255,.11);border-color:rgba(255,255,255,.24)}\n'
        '.jtoggle.on{background:rgba(239,68,68,.14);border-color:rgba(239,68,68,.38);color:#FCA5A5}\n'
        '.jtoggle em{font-style:normal;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;background:rgba(255,255,255,.08);color:var(--dim)}\n'
        '.jtoggle.on em{background:rgba(239,68,68,.24);color:#FFFFFF}\n'
        '.jdrawer[hidden]{display:none}\n'
        '.jdrawer{margin-top:14px;padding:14px;border-radius:12px;background:rgba(8,10,14,.42);border:1px solid rgba(255,255,255,.06)}\n'
        '.jdrawer .jsearch{margin-top:0}\n'
        '.job .grid:not(:empty){margin-top:14px}\n'
        '.clip{transition:transform .18s cubic-bezier(.22,1,.36,1),border-color .18s ease,box-shadow .18s ease}\n'
        '.clip:hover{transform:translateY(-2px);border-color:rgba(255,255,255,.18);box-shadow:0 12px 28px rgba(0,0,0,.35)}\n'
        '.shot .veil span{backdrop-filter:blur(6px);border:1px solid rgba(255,255,255,.20)}\n'
        '.shot img{transition:transform .28s cubic-bezier(.22,1,.36,1)}\n'
        '.shot:hover img{transform:scale(1.02)}\n'
        '.badge{border-radius:999px!important;backdrop-filter:blur(8px);border:1px solid rgba(255,255,255,.12);background:rgba(11,12,16,.78)!important;color:#F4F5F7!important;display:inline-flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}\n'
        '.badge.l i{width:6px;height:6px;border-radius:50%;background:var(--dim);flex:none}\n'
        '.badge.l.s-hi i{background:#10B981}.badge.l.s-mid i{background:#F59E0B}\n'
        '::selection{background:rgba(239,68,68,.28);color:#FFFFFF}\n'
        '.lib-shell{max-width:1216px;margin:0 auto}\n'
        '.libhead{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin:0 0 20px;padding-bottom:16px;border-bottom:1px solid var(--line)}\n'
        '.libhead-t h2{margin:0;font-size:22px;font-weight:600;letter-spacing:-.02em;color:#F4F5F7;line-height:1.2}\n'
        '.libstats{margin:4px 0 0;font-size:13px;color:var(--dim);font-variant-numeric:tabular-nums}\n'
        '.libtools{display:flex;align-items:center;gap:8px;flex-wrap:wrap}\n'
        '.libtabs{display:inline-flex;gap:2px;padding:3px;border-radius:10px;background:#141720;border:1px solid var(--line)}\n'
        '.libtabs button{height:30px;padding:0 11px;border:0;border-radius:7px;background:transparent;color:var(--dim);font-size:12.5px;font-weight:500;cursor:pointer;transition:background-color .15s ease,color .15s ease;font-variant-numeric:tabular-nums}\n'
        '.libtabs button:hover{color:var(--text);background:rgba(255,255,255,.04)}\n'
        '.libtabs button.on{background:rgba(255,255,255,.09);color:#FFFFFF}\n'
        '.libfind{position:relative;display:flex;align-items:center;width:220px}\n'
        '.libfind svg{position:absolute;left:10px;width:14px;height:14px;color:var(--faint);pointer-events:none}\n'
        '.libfind input{height:36px!important;padding:0 12px 0 32px!important;background:#141720!important;border:1px solid var(--line)!important;border-radius:10px!important;font-size:13px!important;color:var(--text)}\n'
        '.libfind input:focus{border-color:rgba(239,68,68,.5)!important}\n'
        '.composer.compact{background:#141720!important;border:1px solid rgba(255,255,255,.09);border-radius:14px;margin-bottom:24px;overflow:hidden}\n'
        '.composer.compact:has(#url:focus){border-color:rgba(239,68,68,.55)}\n'
        '.composer.compact .composer-input input,.composer.compact .composer-input input:focus{height:54px;font-size:15px}\n'
        '.composer.compact .composer-bar{background:#101218;border-top:1px solid var(--line);padding:10px 12px}\n'
        '.composer.compact .chip{background:rgba(255,255,255,.05);border:1px solid var(--line);color:var(--text)}\n'
        '.composer.compact .chip:hover{background:rgba(255,255,255,.09)}\n'
        '.job{background:#141720;border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:12px;transition:border-color .16s ease,background-color .16s ease}\n'
        '.job:hover{border-color:rgba(255,255,255,.14)}\n'
        '.jthumb{width:136px!important;border:1px solid var(--line);background:linear-gradient(135deg,#171B26,#10131A)}\n'
        '.jthumb .du{font-variant-numeric:tabular-nums;background:rgba(9,10,14,.86);border:1px solid rgba(255,255,255,.10)}\n'
        '.job-head h3{font-size:15px;font-weight:600;letter-spacing:-.015em;color:#F4F5F7;margin:0 0 4px}\n'
        '.job-head .sub{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;font-variant-numeric:tabular-nums}\n'
        '.jstat{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--dim)}\n'
        '.jstat i{width:6px;height:6px;border-radius:50%;background:var(--faint)}\n'
        '.jstat.ok i{background:#10B981}.jstat.run i{background:#F59E0B}.jstat.err i{background:#EF4444}\n'
        '.job-head>.row .btn.icon,.job-head>.row .selck{opacity:.76;transition:opacity .15s ease}\n'
        '.job:hover .job-head>.row .btn.icon,.job:hover .job-head>.row .selck,.job:has(input:checked) .selck{opacity:1}\n'
        '.jtoggle:focus-visible,.libtabs button:focus-visible,.vp-b:focus-visible{outline:2px solid rgba(239,68,68,.65);outline-offset:2px}\n'
        '.empty.lib-empty{padding:44px 20px;border:1px dashed var(--line-2);border-radius:14px;background:rgba(20,23,32,.45)}\n'
        '@media (max-width:680px){.libfind{width:100%}.libtools{width:100%;justify-content:space-between}}\n'
        '.ao-ck:has(input:checked){border-color:rgba(239,68,68,.55)!important;background:rgba(239,68,68,.14)!important;color:#FEE2E2!important}\n'
        '.ao-ck:has(input:checked) small{color:#FCA5A5!important}\n'
        '.lp .ok{background:rgba(16,185,129,.14)!important;color:#6EE7B7!important;border:1px solid rgba(16,185,129,.28)}\n'
        '#selbar{background:#181B24!important;color:#F4F5F7!important;border:1px solid rgba(255,255,255,.14)!important;box-shadow:0 18px 44px rgba(0,0,0,.62)}\n'
        '#selbar .btn{color:#E5E7EB!important;border-color:rgba(255,255,255,.16)!important}\n'
        '#selbar .btn:hover{background:rgba(255,255,255,.08)!important}\n'
        '#selbar .btn.primary{background:var(--brand)!important;border-color:var(--brand)!important;color:#FFFFFF!important}\n'
        '.cd-ai{border:1px solid rgba(239,68,68,.28);background:rgba(239,68,68,.07);border-radius:12px;padding:11px 12px;display:flex;flex-direction:column;gap:8px}\n'
        '.cd-ai[hidden]{display:none}\n'
        '.cd-ai-head{display:flex;align-items:center;justify-content:space-between;gap:8px}\n'
        '.cd-ai-tag{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;font-weight:700;color:#FCA5A5}\n'
        '.cd-ai-tag svg{width:13px;height:13px;color:var(--brand)}\n'
        '.cd-ai-time{font-size:14px;font-weight:700;color:#FFFFFF;font-variant-numeric:tabular-nums}\n'
        '.cd-ai-why{margin:0;font-size:12px;line-height:1.45;color:var(--dim)}\n'
        '.cd-ai-alts{display:flex;flex-wrap:wrap;gap:6px;align-items:center}\n'
        '.cd-ai-alts span{font-size:11px;color:var(--faint)}\n'
        '.cd-ai-alt{height:24px;padding:0 9px;border-radius:999px;border:1px solid var(--line-2);background:rgba(255,255,255,.04);color:var(--dim);font-size:11.5px;font-weight:600;cursor:pointer;font-variant-numeric:tabular-nums;transition:border-color .15s ease,color .15s ease,background-color .15s ease}\n'
        '.cd-ai-alt:hover,.cd-ai-alt.on{border-color:rgba(239,68,68,.55);background:rgba(239,68,68,.16);color:#FFFFFF}\n'
        '.sch-tb.ai{border-color:rgba(239,68,68,.38);color:#FCA5A5;background:rgba(239,68,68,.10)}\n'
        '.sch-tb.ai:hover{background:rgba(239,68,68,.18);color:#FFFFFF}\n'
        '.jsch{height:34px!important;padding:0 12px!important;border-radius:999px!important;background:rgba(239,68,68,.14)!important;border:1px solid rgba(239,68,68,.38)!important;color:#FCA5A5!important;font-size:12.5px!important;gap:6px}\n'
        '.jsch:hover{background:rgba(239,68,68,.24)!important;color:#FFFFFF!important}\n'
        '.ce2-l{padding:12px!important;background:#090A0E!important}\n'
        '.vp{border-radius:14px;border:1px solid rgba(255,255,255,.10);box-shadow:0 20px 52px rgba(0,0,0,.62)}\n'
        '.vp-top{position:absolute;left:0;right:0;top:0;display:flex;align-items:center;justify-content:space-between;padding:12px 12px 26px;background:linear-gradient(rgba(0,0,0,.58),transparent);opacity:0;pointer-events:none;transition:opacity .2s ease;z-index:2}\n'
        '.vp:hover .vp-top,.vp.paused .vp-top{opacity:1}\n'
        '.vp-pill{font-size:11.5px;font-weight:700;color:#fff;padding:3px 9px;border-radius:999px;background:rgba(12,14,20,.68);backdrop-filter:blur(8px);border:1px solid rgba(255,255,255,.14)}\n'
        '.vp-big{background:rgba(15,17,24,.74)!important;backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.18)!important;box-shadow:0 12px 32px rgba(0,0,0,.48)}\n'
        '.vp-big:hover{background:var(--brand)!important;border-color:var(--brand)!important}\n'
        '.vp-bar{left:10px!important;right:10px!important;bottom:10px!important;border-radius:12px;flex-direction:column!important;align-items:stretch!important;gap:6px!important;padding:8px 10px 7px!important;background:rgba(12,14,20,.80)!important;backdrop-filter:blur(12px);border:1px solid rgba(255,255,255,.12);box-shadow:0 10px 28px rgba(0,0,0,.45);z-index:3}\n'
        '.vp-seek-w{display:flex;align-items:center;width:100%;height:14px}\n'
        '.vp-seek{width:100%;height:5px!important;transition:height .12s ease}\n'
        '.vp-seek-w:hover .vp-seek{height:7px!important}\n'
        '.vp-seek::-webkit-slider-thumb{width:13px!important;height:13px!important;box-shadow:0 0 8px rgba(239,68,68,.55)}\n'
        '.vp-ctrls{display:flex;align-items:center;gap:4px}\n'
        '.vp-ctrls .grow{flex:1}\n'
        '.vp-spd{width:auto!important;padding:0 8px;font-size:11.5px;font-weight:700;letter-spacing:-.01em;background:rgba(255,255,255,.07)!important}\n'
        '.vp-loop.on{color:var(--brand)!important;background:rgba(239,68,68,.16)!important}\n'
        '#o_mode_btn.on{background:rgba(239,68,68,.14)!important;border-color:rgba(239,68,68,.38)!important;color:#FCA5A5!important}\n'
        '</style>',
    ),
    (
        '      <button type="button" class="chip" data-act="pickfile" title="Upload a video file (or drop it here)">${ic("up")}Upload</button>',
        '      <button type="button" class="chip" data-act="pickfile" title="Upload a video file (or drop it here)">${ic("up")}Upload</button>\n'
        '      <input type="hidden" id="o_mode" value="stream"><button type="button" class="chip" id="o_mode_btn" data-act="togglemode" aria-pressed="false" title="Switch between Stream/Gaming and Movie/Film clipping">${ic("film")}<span>Mode: Stream</span></button>',
    ),
    (
        '    <div class="att" id="att"><div><div class="att-in" id="attIn"></div></div></div>\n'
        '    <div class="composer-bar">',
        '    <div class="msearch">${ic("search")}<input id="o_query" type="text" maxlength="120" autocomplete="off" placeholder="Find specific moment (optional, e.g. speed backflip)" aria-label="Find specific moment"><label class="msearch-deep" title="Also scan more video frames on long multi-hour VODs when the moment isn\'t spoken aloud"><input type="checkbox" id="o_deep">Deep visual scan</label></div>\n'
        '    <div class="att" id="att"><div><div class="att-in" id="attIn"></div></div></div>\n'
        '    <div class="composer-bar">',
    ),
    (
        '  if ($("#o_caplang")?.value) o.cap_lang = $("#o_caplang").value;   // the captions\' language\n'
        '  if (n("#o_from") !== null) o.range_start = n("#o_from") * 60;\n'
        '  if (n("#o_to") !== null) o.range_end = n("#o_to") * 60;\n'
        '  return o;',
        '  if ($("#o_caplang")?.value) o.cap_lang = $("#o_caplang").value;   // the captions\' language\n'
        '  if ($("#o_mode")?.value) o.mode = $("#o_mode").value;\n'
        '  const mq = $("#o_query")?.value?.trim(); if (mq) o.query = mq;\n'
        '  if ($("#o_deep")?.checked) o.deep_scan = true;\n'
        '  if (n("#o_from") !== null) o.range_start = n("#o_from") * 60;\n'
        '  if (n("#o_to") !== null) o.range_end = n("#o_to") * 60;\n'
        '  return o;',
    ),
    (
        'function putJob(el, j) {\n'
        '  const live = j.status === "live", ce = campOf(j);\n'
        '  el.className = el.className.replace(/\\s*\\bcc(t|\\d)\\b/g, "") + (ce ? ` cct cc${ce.color}` : "");      // a light tint of its campaign\'s colour\n'
        '  if (!el.querySelector(":scope > .jtop")) { el.innerHTML = `<div class="jtop"></div><div class="grid"></div>`; cache.delete(el); }\n'
        '  const top = el.querySelector(":scope > .jtop");\n'
        '  if (live) liveRender(top, j);           // drawn once; its numbers, bars and lines then change in place\n'
        '  else { if (top.dataset.shell) { delete top.dataset.shell; LIVE_T.delete(j.id); } put(top, jobHtml(j)); }\n'
        '  const g = el.querySelector(":scope > .grid"); g.classList.toggle("lgrid", live);\n'
        '  putClips(g, j, live ? [...j.clips].reverse() : j.clips);\n'
        '}',
        'function putJob(el, j) {\n'
        '  const live = j.status === "live", ce = campOf(j), open = !!(S.openJobs && S.openJobs.has(j.id));\n'
        '  el.className = el.className.replace(/\\s*\\bcc(t|\\d)\\b/g, "") + (ce ? ` cct cc${ce.color}` : "");      // a light tint of its campaign\'s colour\n'
        '  if (!el.querySelector(":scope > .jtop")) { el.innerHTML = `<div class="jtop"></div><div class="grid"></div>`; cache.delete(el); }\n'
        '  const top = el.querySelector(":scope > .jtop");\n'
        '  if (live) liveRender(top, j);           // drawn once; its numbers, bars and lines then change in place\n'
        '  else { if (top.dataset.shell) { delete top.dataset.shell; LIVE_T.delete(j.id); } put(top, jobHtml(j)); }\n'
        '  const g = el.querySelector(":scope > .grid"); g.classList.toggle("lgrid", live);\n'
        '  const showGrid = live || open;\n'
        '  if (showGrid) putClips(g, j, live ? [...j.clips].reverse() : j.clips);\n'
        '  else if (g.children.length) g.innerHTML = "";\n'
        '}',
    ),
    (
        '  return `<div class="job-head"><div class="jt"><span class="jthumb">${pic}${j.duration ? `<span class="du">${fmt(j.duration)}</span>` : ""}</span><div style="min-width:0"><h3>${esc(j.title || j.source.name)}</h3><p class="sub">${campChip(campOf(j))}${j.video_deleted ? `<span class="pill">Video deleted · clips kept</span> ` : ""}${meta}</p></div></div>\n'
        '      <div class="row" style="flex-wrap:nowrap;gap:4px">${busy ? "" : `\n'
        '        ${j.clips.some(c => c.status === "done") ? `<button class="btn sm icon ghost" data-act="dlall" data-j="${j.id}" title="Download all clips of this video" aria-label="Download all clips of this video">${ic("down")}</button>` : ""}\n'
        '        <button class="btn sm icon ghost" data-act="deljob" data-j="${j.id}" title="Delete" aria-label="Delete this video and its clips">${ic("trash")}</button>\n'
        '        <label class="selck" title="Select this video and its clips"><input type="checkbox" data-sel="j:${j.id}" ${sel().has("j:" + j.id) ? "checked" : ""} aria-label="Select this video"></label>`}</div></div>',
        '  S.openJobs ||= new Set(); S.openSearch ||= new Set();\n'
        '  const open = S.openJobs.has(j.id), searchOpen = S.openSearch.has(j.id);\n'
        '  const mPill = j.options?.mode === "movie" ? `<span class="pill">Movie</span> ` : "";\n'
        '  const qPill = j.options?.query ? `<span class="pill">Search: ${esc(j.options.query)}</span> ` : "";\n'
        '  const canToggle = j.clips.length > 0;\n'
        '  const sBar = j.status === "done" && j.kind !== "live" ? `<div class="jsearch">${ic("search")}<input type="text" data-jsq="${esc(j.id)}" maxlength="120" value="${esc(j.options?.query || "")}" placeholder="Search moment in this video (e.g. speed backflip)" aria-label="Search moment in this video"><label class="js-ck" title="Scan more frames across long VODs when not spoken aloud"><input type="checkbox" data-jsd="${esc(j.id)}" ${j.options?.deep_scan ? "checked" : ""}>Deep scan</label><button type="button" class="btn sm" data-act="jobsearch" data-j="${esc(j.id)}">Find &amp; clip</button></div>` : "";\n'
        '  const drawer = sBar ? `<div class="jdrawer"${searchOpen || !j.clips.length ? "" : " hidden"}>${sBar}</div>` : "";\n'
        '  const statusTag = busy ? `<span class="jstat run"><i></i>Processing</span>` : j.error ? `<span class="jstat err"><i></i>Stopped</span>` : j.clips.length ? `<span class="jstat ok"><i></i>Ready</span>` : `<span class="jstat"><i></i>No clips</span>`;\n'
        '  const doneClips = j.clips.filter(c => c.status === "done");\n'
        '  return `<div class="job-head"><div class="jt"><span class="jthumb">${pic}${j.duration ? `<span class="du">${fmt(j.duration)}</span>` : ""}</span><div style="min-width:0"><h3>${esc(j.title || j.source.name)}</h3><p class="sub">${statusTag}${campChip(campOf(j))}${mPill}${qPill}${j.video_deleted ? `<span class="pill">Video deleted · clips kept</span>` : ""}${meta}</p></div></div>\n'
        '      <div class="row" style="flex-wrap:nowrap;gap:6px">\n'
        '        ${!busy && doneClips.length ? `<button type="button" class="btn sm jsch" data-act="schjob" data-j="${esc(j.id)}" title="Schedule all clips across peak times (uploads YouTube schedules directly)">${ic("cal")}<span>Schedule</span></button>` : ""}\n'
        '        ${sBar && canToggle ? `<button type="button" class="btn sm jtoggle${searchOpen ? " on" : ""}" data-act="togglesearch" data-j="${esc(j.id)}" aria-expanded="${searchOpen}">${ic("search")}<span>Search moment</span></button>` : ""}\n'
        '        ${canToggle ? `<button type="button" class="btn sm jtoggle${open ? " on" : ""}" data-act="toggleclips" data-j="${esc(j.id)}" aria-expanded="${open}">${ic("film")}<span>${open ? "Hide clipped videos" : "Show clipped videos"}</span><em>${j.clips.length}</em></button>` : ""}\n'
        '        ${busy ? "" : `\n'
        '        ${j.clips.some(c => c.status === "done") ? `<button class="btn sm icon ghost" data-act="dlall" data-j="${j.id}" title="Download all clips of this video" aria-label="Download all clips of this video">${ic("down")}</button>` : ""}\n'
        '        <button class="btn sm icon ghost" data-act="deljob" data-j="${j.id}" title="Delete" aria-label="Delete this video and its clips">${ic("trash")}</button>\n'
        '        <label class="selck" title="Select this video and its clips"><input type="checkbox" data-sel="j:${j.id}" ${sel().has("j:" + j.id) ? "checked" : ""} aria-label="Select this video"></label>`}</div></div>',
    ),
    (
        '    ${j.error && isYtRefused(j) ? getVid(j) : j.error ? `<div class="err">${esc(j.error)}<button class="rep" data-act="report" data-ctx="${esc("Video failed: " + (j.title || j.source.name || "") + " | " + j.error)}">Report this</button></div>` : ""}${j.ai?.note ? `<p class="sub">${esc(j.ai.note)}</p>` : ""}`;',
        '    ${j.error && isYtRefused(j) ? getVid(j) : j.error ? `<div class="err">${esc(j.error)}<button class="rep" data-act="report" data-ctx="${esc("Video failed: " + (j.title || j.source.name || "") + " | " + j.error)}">Report this</button></div>` : ""}${j.ai?.note ? `<p class="sub">${esc(j.ai.note)}</p>` : ""}${drawer}`;',
    ),
    (
        '  const stage = c.status === "done" ? `<div class="vp"><video src="${m}${esc(c.file)}?v=${c.version}" poster="${m}${esc(c.cover)}?v=${c.version}" autoplay playsinline></video>\n'
        '      <button type="button" class="vp-big" aria-label="Play">${VP.play}</button>\n'
        '      <div class="vp-bar"><button type="button" class="vp-b vp-pp" aria-label="Play or pause">${VP.pause}</button>\n'
        '        <input type="range" class="vp-seek" min="0" max="1000" value="0" step="1" aria-label="Seek"><span class="vp-t">0:00</span>\n'
        '        <button type="button" class="vp-b vp-mute" aria-label="Sound on or off">${VP.vol}</button><button type="button" class="vp-b vp-fs" aria-label="Full screen">${VP.fs}</button></div></div>`',
        '  const stage = c.status === "done" ? `<div class="vp"><video src="${m}${esc(c.file)}?v=${c.version}" poster="${m}${esc(c.cover)}?v=${c.version}" autoplay loop playsinline></video>\n'
        '      <div class="vp-top"><span class="vp-pill">${c.score ? `Score ${c.score}` : "Clip"}</span><span class="vp-pill">${fmt(c.end - c.start)}</span></div>\n'
        '      <button type="button" class="vp-big" aria-label="Play">${VP.play}</button>\n'
        '      <div class="vp-bar"><div class="vp-seek-w"><input type="range" class="vp-seek" min="0" max="1000" value="0" step="1" aria-label="Seek"></div>\n'
        '        <div class="vp-ctrls"><button type="button" class="vp-b vp-pp" aria-label="Play or pause">${VP.pause}</button><span class="vp-t">0:00 / 0:00</span><span class="grow"></span>\n'
        '        <button type="button" class="vp-b vp-spd" title="Playback speed" aria-label="Playback speed">1x</button>\n'
        '        <button type="button" class="vp-b vp-loop on" title="Loop clip" aria-label="Toggle loop">${VP.loop}</button>\n'
        '        <button type="button" class="vp-b vp-mute" aria-label="Sound on or off">${VP.vol}</button><button type="button" class="vp-b vp-fs" aria-label="Full screen">${VP.fs}</button></div></div></div>`',
    ),
    (
        '  fs: \'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 9V5a1 1 0 0 1 1-1h4M20 9V5a1 1 0 0 0-1-1h-4M4 15v4a1 1 0 0 0 1 1h4M20 15v4a1 1 0 0 1-1 1h-4"/></svg>\'};\n'
        'function vpWire() {\n'
        '  const box = $("#clipdlg .vp"); if (!box || box.dataset.w) return; box.dataset.w = "1";\n'
        '  const v = $("video", box), pp = $(".vp-pp", box), big = $(".vp-big", box), seek = $(".vp-seek", box), t = $(".vp-t", box), mu = $(".vp-mute", box);\n'
        '  const toggle = () => v.paused ? v.play() : v.pause();\n'
        '  const paint = () => { box.classList.toggle("paused", v.paused); pp.innerHTML = v.paused ? VP.play : VP.pause; mu.innerHTML = v.muted ? VP.mute : VP.vol; };\n'
        '  const time = () => { const d = v.duration || 0; seek.value = d ? Math.round(v.currentTime / d * 1000) : 0; seek.style.setProperty("--p", (seek.value / 10) + "%"); t.textContent = `${fmt(v.currentTime)} / ${fmt(d)}`; };\n'
        '  v.addEventListener("click", toggle); big.addEventListener("click", toggle); pp.addEventListener("click", toggle);\n'
        '  ["play", "pause", "volumechange"].forEach(e => v.addEventListener(e, paint));\n'
        '  ["timeupdate", "loadedmetadata"].forEach(e => v.addEventListener(e, time));\n'
        '  seek.addEventListener("input", () => { if (v.duration) v.currentTime = seek.value / 1000 * v.duration; time(); });\n'
        '  mu.addEventListener("click", () => { v.muted = !v.muted; });\n'
        '  $(".vp-fs", box).addEventListener("click", () => document.fullscreenElement ? document.exitFullscreen() : box.requestFullscreen?.());\n'
        '  paint(); time();\n'
        '}',
        '  fs: \'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 9V5a1 1 0 0 1 1-1h4M20 9V5a1 1 0 0 0-1-1h-4M4 15v4a1 1 0 0 0 1 1h4M20 15v4a1 1 0 0 1-1 1h-4"/></svg>\',\n'
        '  loop: \'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M17 2l4 4-4 4"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>\'};\n'
        'function vpWire() {\n'
        '  const box = $("#clipdlg .vp"); if (!box || box.dataset.w) return; box.dataset.w = "1";\n'
        '  const v = $("video", box), pp = $(".vp-pp", box), big = $(".vp-big", box), seek = $(".vp-seek", box), t = $(".vp-t", box), mu = $(".vp-mute", box), spd = $(".vp-spd", box), lp = $(".vp-loop", box);\n'
        '  const speeds = [1, 1.25, 1.5, 2, 0.75]; let si = 0;\n'
        '  const toggle = () => v.paused ? v.play() : v.pause();\n'
        '  const paint = () => { box.classList.toggle("paused", v.paused); pp.innerHTML = v.paused ? VP.play : VP.pause; mu.innerHTML = v.muted ? VP.mute : VP.vol; };\n'
        '  const time = () => { const d = v.duration || 0; seek.value = d ? Math.round(v.currentTime / d * 1000) : 0; seek.style.setProperty("--p", (seek.value / 10) + "%"); t.textContent = `${fmt(v.currentTime)} / ${fmt(d)}`; };\n'
        '  v.addEventListener("click", toggle); big.addEventListener("click", toggle); pp.addEventListener("click", toggle);\n'
        '  ["play", "pause", "volumechange"].forEach(e => v.addEventListener(e, paint));\n'
        '  ["timeupdate", "loadedmetadata"].forEach(e => v.addEventListener(e, time));\n'
        '  seek.addEventListener("input", () => { if (v.duration) v.currentTime = seek.value / 1000 * v.duration; time(); });\n'
        '  mu.addEventListener("click", () => { v.muted = !v.muted; });\n'
        '  if (spd) spd.addEventListener("click", () => { si = (si + 1) % speeds.length; v.playbackRate = speeds[si]; spd.textContent = speeds[si] + "x"; });\n'
        '  if (lp) lp.addEventListener("click", () => { v.loop = !v.loop; lp.classList.toggle("on", v.loop); });\n'
        '  $(".vp-fs", box).addEventListener("click", () => document.fullscreenElement ? document.exitFullscreen() : box.requestFullscreen?.());\n'
        '  if (!$("#clipdlg").dataset.vpKey) { $("#clipdlg").dataset.vpKey = "1"; $("#clipdlg").addEventListener("keydown", ev => {\n'
        '    if (/^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) || ev.target.isContentEditable) return;\n'
        '    const vid = $("#clipdlg .vp video"); if (!vid) return;\n'
        '    if (ev.code === "Space") { ev.preventDefault(); vid.paused ? vid.play() : vid.pause(); }\n'
        '    else if (ev.key === "ArrowLeft") { ev.preventDefault(); vid.currentTime = Math.max(0, vid.currentTime - 5); }\n'
        '    else if (ev.key === "ArrowRight") { ev.preventDefault(); vid.currentTime = Math.min(vid.duration || 0, vid.currentTime + 5); }\n'
        '    else if (ev.key.toLowerCase() === "m") vid.muted = !vid.muted;\n'
        '    else if (ev.key.toLowerCase() === "f") { const bx = $("#clipdlg .vp"); document.fullscreenElement ? document.exitFullscreen() : bx?.requestFullscreen?.(); }\n'
        '  }); }\n'
        '  paint(); time();\n'
        '}',
    ),
    (
        '    if (a === "clipanyway") {\n'
        '      b.disabled = true; const was = b.innerHTML; b.innerHTML = `<span class="spin" style="width:14px;height:14px;border-width:2px"></span>Starting…`;\n'
        '      try {\n'
        '        const nj = await send(`/api/jobs/${encodeURIComponent(d.j)}/clip-anyway`);\n'
        '        const j = jobOf(d.j); if (j) Object.assign(j, nj);\n'
        '        render(); toast("Looking again, closely. The clips show up here in a few minutes.", "ok");\n'
        '      } catch (e) { b.disabled = false; b.innerHTML = was; throw e; }\n'
        '      return tick();\n'
        '    }',
        '    if (a === "clipanyway") {\n'
        '      b.disabled = true; const was = b.innerHTML; b.innerHTML = `<span class="spin" style="width:14px;height:14px;border-width:2px"></span>Starting…`;\n'
        '      try {\n'
        '        const nj = await send(`/api/jobs/${encodeURIComponent(d.j)}/clip-anyway`);\n'
        '        const j = jobOf(d.j); if (j) Object.assign(j, nj);\n'
        '        render(); toast("Looking again, closely. The clips show up here in a few minutes.", "ok");\n'
        '      } catch (e) { b.disabled = false; b.innerHTML = was; throw e; }\n'
        '      return tick();\n'
        '    }\n'
        '    if (a === "toggleclips") {\n'
        '      S.openJobs ||= new Set();\n'
        '      if (S.openJobs.has(d.j)) S.openJobs.delete(d.j); else S.openJobs.add(d.j);\n'
        '      return render();\n'
        '    }\n'
        '    if (a === "togglesearch") {\n'
        '      S.openSearch ||= new Set();\n'
        '      if (S.openSearch.has(d.j)) S.openSearch.delete(d.j); else S.openSearch.add(d.j);\n'
        '      render();\n'
        '      if (S.openSearch.has(d.j)) $(`[data-jsq="${CSS.escape(d.j)}"]`)?.focus();\n'
        '      return;\n'
        '    }\n'
        '    if (a === "togglemode") {\n'
        '      const inp = $("#o_mode"), btn = $("#o_mode_btn");\n'
        '      if (!inp || !btn) return;\n'
        '      const next = inp.value === "movie" ? "stream" : "movie";\n'
        '      inp.value = next;\n'
        '      btn.setAttribute("aria-pressed", String(next === "movie"));\n'
        '      btn.classList.toggle("on", next === "movie");\n'
        '      btn.querySelector("span").textContent = next === "movie" ? "Mode: Movie" : "Mode: Stream";\n'
        '      const qi = $("#o_query");\n'
        '      if (qi) qi.placeholder = next === "movie"\n'
        '        ? "Find specific scene (optional, e.g. rooftop chase or twist reveal)"\n'
        '        : "Find specific moment (optional, e.g. speed backflip)";\n'
        '      return;\n'
        '    }\n'
        '    if (a === "jobsearch") {\n'
        '      S.openJobs ||= new Set(); S.openJobs.add(d.j);\n'
        '      const qi = $(`[data-jsq="${CSS.escape(d.j)}"]`), di = $(`[data-jsd="${CSS.escape(d.j)}"]`);\n'
        '      const query = qi ? qi.value.trim() : "";\n'
        '      if (query.length < 2) { if (qi) qi.focus(); return toast("Type what moment to search for (e.g. speed backflip).", "bad"); }\n'
        '      b.disabled = true; const was = b.innerHTML; b.innerHTML = `<span class="spin" style="width:14px;height:14px;border-width:2px"></span>Searching…`;\n'
        '      try {\n'
        '        const nj = await send(`/api/jobs/${encodeURIComponent(d.j)}/search`, {query, deep_scan: !!di?.checked});\n'
        '        const j = jobOf(d.j); if (j) Object.assign(j, nj);\n'
        '        render(); toast(`Searching for "${query}". Matching clips will show up here shortly.`, "ok");\n'
        '      } catch (e) { b.disabled = false; b.innerHTML = was; throw e; }\n'
        '      return tick();\n'
        '    }\n'
        '    if (a === "libtab") { S.libTab = d.f || "all"; return render(); }\n'
        '    if (a === "libreset") { S.libTab = "all"; S.libQ = ""; const qi = $("#libq"); if (qi) qi.value = ""; return render(); }',
    ),
    (
        '  else if (v === "library") view.innerHTML = `<div id="add"></div><div id="jobs"></div>`;',
        '  else if (v === "library") view.innerHTML = `<div class="lib-shell"><div id="libbar"></div><div id="add"></div><div id="jobs"></div></div>`;',
    ),
    (
        '      <span class="badge l ${scoreCls(c.score)}" title="${c.score ? "AI score" : "Made by hand"}">${c.score ? `Score ${c.score}` : "By hand"}</span><span class="badge r">${fmt(c.end - c.start)}</span>${clipDots(c)}</button>',
        '      <span class="badge l ${scoreCls(c.score)}" title="${c.score ? "AI score" : "Made by hand"}"><i></i>${c.score ? `Score ${c.score}` : "By hand"}</span><span class="badge r">${fmt(c.end - c.start)}</span>${clipDots(c)}</button>',
    ),
    (
        'function drawJobs() {\n'
        '  const root = $("#jobs"); if (!root) return;\n'
        '  const cid = creatorId();\n'
        '  let list = cid ? S.jobs.filter(j => j.creator === cid) : S.jobs;\n'
        '  const liveBox = $("#live");\n'
        '  if (liveBox) { const lj = list.find(j => j.status === "live");\n'
        '    if (!lj) put(liveBox, "");\n'
        '    else if (!liveBox.querySelector(".pick.open")) putJob(liveBox, lj);  // don\'t redraw under an open menu\n'
        '    list = list.filter(j => j.status !== "live"); }\n'
        '  if (!list.length) {\n'
        '    root.querySelectorAll("section").forEach(e => e.remove());\n'
        '    if (!$(".empty", root)) root.innerHTML = `<div class="empty"><img src="/brand/favicon.svg" alt=""><b>${cid ? "No clips for this streamer yet" : "No videos yet"}</b>${cid ? "Start recording their stream, or paste a link to one of their videos above." : "Paste a link above and the studio will find the best moments and turn them into clips."}</div>`;\n'
        '    return;\n'
        '  }',
        'function drawLibBar() {\n'
        '  const bar = $("#libbar"); if (!bar) return;\n'
        '  const all = S.jobs || [];\n'
        '  const clipsN = all.reduce((n, j) => n + (j.clips?.length || 0), 0);\n'
        '  const busyN = all.filter(j => j.status === "queued" || j.status === "running" || j.status === "live").length;\n'
        '  S.libTab ||= "all"; S.libQ ??= "";\n'
        '  const stats = `${all.length} ${all.length === 1 ? "video" : "videos"} · ${clipsN} ${clipsN === 1 ? "clip" : "clips"}${busyN ? ` · ${busyN} active` : ""}`;\n'
        '  if (!$("#libq")) {\n'
        '    bar.innerHTML = `<div class="libhead"><div class="libhead-t"><h2>Videos</h2><p class="libstats" id="libstats">${esc(stats)}</p></div>\n'
        '      <div class="libtools">\n'
        '        <div class="libtabs" role="tablist" aria-label="Filter videos">\n'
        '          <button type="button" data-act="libtab" data-f="all" class="${S.libTab === "all" ? "on" : ""}">All</button>\n'
        '          <button type="button" data-act="libtab" data-f="ready" class="${S.libTab === "ready" ? "on" : ""}">With clips</button>\n'
        '          <button type="button" data-act="libtab" data-f="busy" class="${S.libTab === "busy" ? "on" : ""}">Active</button>\n'
        '          <button type="button" data-act="libtab" data-f="empty" class="${S.libTab === "empty" ? "on" : ""}">No clips</button>\n'
        '        </div>\n'
        '        <label class="libfind">${ic("search")}<input id="libq" type="search" value="${esc(S.libQ)}" placeholder="Filter videos" aria-label="Filter videos"></label>\n'
        '      </div></div>`;\n'
        '    if (!document.body.dataset.libWired) {\n'
        '      document.body.dataset.libWired = "1";\n'
        '      document.addEventListener("input", e => { if (e.target?.id === "libq") { S.libQ = e.target.value; drawJobs(); } });\n'
        '      document.addEventListener("keydown", e => {\n'
        '        if (e.key === "Enter" && e.target?.matches?.("input[data-jsq]")) {\n'
        '          e.preventDefault(); e.target.closest(".jsearch")?.querySelector(\'[data-act="jobsearch"]\')?.click();\n'
        '        }\n'
        '      });\n'
        '    }\n'
        '  } else {\n'
        '    const st = $("#libstats"); if (st && st.textContent !== stats) st.textContent = stats;\n'
        '    $$(".libtabs button[data-f]", bar).forEach(b => b.classList.toggle("on", b.dataset.f === S.libTab));\n'
        '  }\n'
        '}\n'
        'function drawJobs() {\n'
        '  drawLibBar();\n'
        '  const root = $("#jobs"); if (!root) return;\n'
        '  const cid = creatorId();\n'
        '  let list = cid ? S.jobs.filter(j => j.creator === cid) : S.jobs;\n'
        '  const liveBox = $("#live");\n'
        '  if (liveBox) { const lj = list.find(j => j.status === "live");\n'
        '    if (!lj) put(liveBox, "");\n'
        '    else if (!liveBox.querySelector(".pick.open")) putJob(liveBox, lj);  // don\'t redraw under an open menu\n'
        '    list = list.filter(j => j.status !== "live"); }\n'
        '  const totalUnfiltered = list.length;\n'
        '  if (!cid && S.view === "library") {\n'
        '    const f = S.libTab || "all", q = (S.libQ || "").trim().toLowerCase();\n'
        '    if (f === "ready") list = list.filter(j => j.clips?.length > 0 && j.status !== "running" && j.status !== "queued");\n'
        '    else if (f === "busy") list = list.filter(j => j.status === "running" || j.status === "queued" || j.status === "live");\n'
        '    else if (f === "empty") list = list.filter(j => !j.clips?.length && j.status === "done");\n'
        '    if (q) list = list.filter(j => {\n'
        '      const cr = S.creators.find(c => c.id === j.creator)?.name || "";\n'
        '      return `${j.title || ""} ${j.source?.name || ""} ${j.uploader || ""} ${cr}`.toLowerCase().includes(q);\n'
        '    });\n'
        '  }\n'
        '  if (!list.length) {\n'
        '    root.querySelectorAll("section").forEach(e => e.remove());\n'
        '    if (totalUnfiltered > 0 && !cid && S.view === "library") {\n'
        '      root.innerHTML = `<div class="empty lib-empty"><b>No matching videos</b><span>No videos match this filter right now.</span><button type="button" class="btn sm" style="margin-top:8px" data-act="libreset">Show all videos</button></div>`;\n'
        '    } else if (!$(".empty", root) || $(".empty.lib-empty", root)) {\n'
        '      root.innerHTML = `<div class="empty"><img src="/brand/favicon.svg" alt=""><b>${cid ? "No clips for this streamer yet" : "No videos yet"}</b>${cid ? "Start recording their stream, or paste a link to one of their videos above." : "Paste a link above and the studio will find the best moments and turn them into clips."}</div>`;\n'
        '    }\n'
        '    return;\n'
        '  }',
    ),
    (
        '          <div class="seg ce2-when"><button type="button" data-act="cdwhen" data-k="now" aria-pressed="true">Now</button><button type="button" data-act="cdwhen" data-k="later" aria-pressed="false">Later</button></div>\n'
        '          <div id="cdlater" hidden><div id="cdcal"></div><div id="schtp"></div></div>',
        '          <div class="seg ce2-when"><button type="button" data-act="cdwhen" data-k="now" aria-pressed="true">Now</button><button type="button" data-act="cdwhen" data-k="ai" aria-pressed="false">Best time (AI)</button><button type="button" data-act="cdwhen" data-k="later" aria-pressed="false">Later</button></div>\n'
        '          <div id="cdai" class="cd-ai" hidden></div>\n'
        '          <div id="cdlater" hidden><div id="cdcal"></div><div id="schtp"></div></div>',
    ),
    (
        '    cdCal(); schTp(); cdLabel(); vpWire();',
        '    D.aiSlot = null; D.aiLoading = false; cdCal(); schTp(); cdLabel(); vpWire();\n'
        '    $("#clipdlg").addEventListener("change", ev => { if (ev.target?.matches?.("[data-pacc]") && D.when === "ai") cdFetchBestTime(); });',
    ),
    (
        'function cdLabel() {        // the post button says what will happen\n'
        '  const b = $("#clipdlg [data-act=cdgo]"); if (!b) return;\n'
        '  const n = $$("#clipdlg [data-pacc]:checked").length, a = S.schAdd, dt = new Date(a.t); dt.setHours(a.h, a.m, 0, 0);\n'
        '  const who = n ? ` to ${n} account${n > 1 ? "s" : ""}` : "";\n'
        '  b.innerHTML = D.when === "now" ? `${ic("send")}Post now${who}` : `${ic("cal")}Schedule · ${esc(dt.toLocaleDateString([], {weekday: "short", day: "numeric"}))}, ${esc(schHl(a.h).replace(" ", `:${String(a.m).padStart(2, "0")} `))}`;\n'
        '}',
        'function cdDrawAi() {\n'
        '  const box = $("#cdai"); if (!box) return;\n'
        '  if (D.when !== "ai") { box.hidden = true; return; }\n'
        '  box.hidden = false;\n'
        '  if (D.aiLoading) {\n'
        '    box.innerHTML = `<div class="cd-ai-head"><span class="cd-ai-tag">${ic("bolt")}Finding peak view window…</span></div><p class="cd-ai-why">Checking your post history, engagement peaks, and existing schedule queue.</p>`;\n'
        '    return;\n'
        '  }\n'
        '  const r = D.aiSlot;\n'
        '  if (!r) { box.innerHTML = `<p class="cd-ai-why">Click Best time (AI) again to fetch the top time slot.</p>`; return; }\n'
        '  const alts = (r.alternatives || []).map(x => `<button type="button" class="cd-ai-alt${Number(x.at) === Number(r.at) ? " on" : ""}" data-act="pickaislot" data-at="${x.at}" data-day="${x.day_ts}" data-h="${x.hour}" data-m="${x.minute}" data-lbl="${esc(x.label)}">${esc(x.label)}</button>`).join("");\n'
        '  box.innerHTML = `<div class="cd-ai-head"><span class="cd-ai-tag">${ic("bolt")}AI best time</span><span class="cd-ai-time">${esc(r.label)}</span></div>\n'
        '    <p class="cd-ai-why">${esc(r.reason || "")}</p>${alts ? `<div class="cd-ai-alts"><span>Also strong:</span>${alts}</div>` : ""}`;\n'
        '}\n'
        'async function cdFetchBestTime(forSchDlg = false) {\n'
        '  const accs = $$(forSchDlg ? "#schdlg [data-sacc]:checked" : "#clipdlg [data-pacc]:checked").map(i => i.value);\n'
        '  const jobId = forSchDlg ? S.schAdd?.j : D.jid, clipId = forSchDlg ? S.schAdd?.c : D.cid;\n'
        '  if (!forSchDlg) { D.aiLoading = true; cdDrawAi(); cdLabel(); }\n'
        '  try {\n'
        '    const r = await send("/api/posts/best-time", {\n'
        '      job: jobId, clip: clipId, accounts: accs,\n'
        '      tz_offset: -new Date().getTimezoneOffset(),\n'
        '      tz_name: Intl.DateTimeFormat().resolvedOptions().timeZone || "",\n'
        '    });\n'
        '    S.schAdd.t = r.day_ts * 1000; S.schAdd.h = r.hour; S.schAdd.m = r.minute;\n'
        '    if (forSchDlg) { schPick(); schTp(); toast(`AI picked ${r.label}`, "ok"); }\n'
        '    else { D.aiSlot = r; D.aiLoading = false; cdDrawAi(); cdCal(); schTp(); cdLabel(); }\n'
        '    return r;\n'
        '  } catch (e) {\n'
        '    if (!forSchDlg) { D.aiLoading = false; cdDrawAi(); cdLabel(); }\n'
        '    toast(e.message || "Could not compute AI time.", "bad");\n'
        '    return null;\n'
        '  }\n'
        '}\n'
        'function cdLabel() {        // the post button says what will happen\n'
        '  const b = $("#clipdlg [data-act=cdgo]"); if (!b) return;\n'
        '  const n = $$("#clipdlg [data-pacc]:checked").length, a = S.schAdd, dt = new Date(a.t); dt.setHours(a.h, a.m, 0, 0);\n'
        '  const who = n ? ` to ${n} account${n > 1 ? "s" : ""}` : "";\n'
        '  if (D.when === "now") { b.innerHTML = `${ic("send")}Post now${who}`; return; }\n'
        '  if (D.when === "ai") {\n'
        '    b.innerHTML = D.aiLoading ? `${ic("cal")}Finding best time…` : `${ic("bolt")}Schedule · ${esc(D.aiSlot?.label || (dt.toLocaleDateString([], {weekday: "short", day: "numeric"}) + ", " + schHl(a.h).replace(" ", `:${String(a.m).padStart(2, "0")} `)))}${who}`;\n'
        '    return;\n'
        '  }\n'
        '  b.innerHTML = `${ic("cal")}Schedule · ${esc(dt.toLocaleDateString([], {weekday: "short", day: "numeric"}))}, ${esc(schHl(a.h).replace(" ", `:${String(a.m).padStart(2, "0")} `))}${who}`;\n'
        '}',
    ),
    (
        '  box.innerHTML = `<div class="sch-tq">${quick.map(([h, m, l]) => `<button type="button" class="sch-tb${a.h === h && a.m === m ? " on" : ""}" data-act="schtm" data-h="${h}" data-m="${m}"${gone(h, m) ? " hidden" : ""}>${l}<small>${schHl(h)}</small></button>`).join("")}</div>',
        '  box.innerHTML = `<div class="sch-tq"><button type="button" class="sch-tb ai" data-act="schbest">Best time<small>AI pick</small></button>${quick.map(([h, m, l]) => `<button type="button" class="sch-tb${a.h === h && a.m === m ? " on" : ""}" data-act="schtm" data-h="${h}" data-m="${m}"${gone(h, m) ? " hidden" : ""}>${l}<small>${schHl(h)}</small></button>`).join("")}</div>',
    ),
    (
        '    if (a === "cdwhen") { D.when = d.k; $("#cdlater").hidden = d.k !== "later"; $$("#clipdlg .ce-when button").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.k === d.k))); if (d.k === "later") schTp(); return cdLabel(); }',
        '    if (a === "cdwhen") {\n'
        '      D.when = d.k; $("#cdlater").hidden = d.k !== "later";\n'
        '      $$("#clipdlg .ce2-when button, #clipdlg .ce-when button").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.k === d.k)));\n'
        '      if (d.k === "ai") { cdDrawAi(); cdFetchBestTime(false); }\n'
        '      else { if ($("#cdai")) $("#cdai").hidden = true; if (d.k === "later") schTp(); }\n'
        '      return cdLabel();\n'
        '    }\n'
        '    if (a === "schbest") return cdFetchBestTime(!!b.closest("#schdlg"));\n'
        '    if (a === "pickaislot") {\n'
        '      S.schAdd.t = +d.day * 1000; S.schAdd.h = +d.h; S.schAdd.m = +d.m;\n'
        '      if (D.aiSlot) D.aiSlot = {...D.aiSlot, at: +d.at, day_ts: +d.day, hour: +d.h, minute: +d.m, label: d.lbl};\n'
        '      cdDrawAi(); cdCal(); schTp(); return cdLabel();\n'
        '    }',
    ),
    (
        '      } else {\n'
        '        const x = S.schAdd, dt = new Date(x.t); dt.setHours(x.h, x.m, 0, 0);\n'
        '        const r = await send("/api/posts", {job: D.jid, clip: D.cid, accounts: accs, at: dt.getTime() / 1000, day: x.t / 1000});\n'
        '        S.status.waiting_posts = (S.status.waiting_posts || 0) + (r?.queued || 0); drawShell();\n'
        '        toast(r?.paused ? `Scheduled for ${when(dt.getTime() / 1000)}, but posting is paused.` : `Scheduled for ${when(dt.getTime() / 1000)}`, r?.paused ? "" : "ok");\n'
        '      }',
        '      } else {\n'
        '        const x = S.schAdd, dt = new Date(x.t); dt.setHours(x.h, x.m, 0, 0);\n'
        '        const useAuto = D.when === "ai" && !D.aiSlot?.at;\n'
        '        const payload = useAuto ? {job: D.jid, clip: D.cid, accounts: accs, auto: true, tz_offset: -new Date().getTimezoneOffset()}\n'
        '          : {job: D.jid, clip: D.cid, accounts: accs, at: D.when === "ai" && D.aiSlot?.at ? D.aiSlot.at : dt.getTime() / 1000, day: D.when === "ai" && D.aiSlot?.day_ts ? D.aiSlot.day_ts : x.t / 1000};\n'
        '        const r = await send("/api/posts", payload);\n'
        '        const postedAt = r?.due_at || payload.at || (dt.getTime() / 1000);\n'
        '        S.status.waiting_posts = (S.status.waiting_posts || 0) + (r?.queued || 0); drawShell();\n'
        '        toast(r?.paused ? `Scheduled for ${when(postedAt)}, but posting is paused.` : `Scheduled for ${when(postedAt)}`, r?.paused ? "" : "ok");\n'
        '      }',
    ),
    (
        '    const [k, l] = p.status === "posted" ? ["ok", "Posted"] : p.status === "failed" ? ["bad", "Failed"] : p.status === "posting" && p.processing ? ["run", "Processing on YouTube…"] : p.status === "posting" || due ? ["run", "Posting…"]\n'
        '      : retry ? ["warn", `Failed · retry ${clock(p.due_at)}`] : ["wait", `${clock(p.due_at)}`];',
        '    const [k, l] = p.status === "posted" ? ["ok", "Posted"] : p.status === "failed" ? ["bad", "Failed"] : p.status === "posting" && p.processing ? ["run", "Processing on YouTube…"] : p.status === "posting" || due ? ["run", "Posting…"]\n'
        '      : retry ? ["warn", `Failed · retry ${clock(p.due_at)}`] : p.yt_native ? ["ok", `Scheduled on YouTube · ${clock(p.due_at)}`] : p.yt_stage === "pending" ? ["run", `Sending schedule to YouTube…`] : ["wait", `${clock(p.due_at)}`];',
    ),
    (
        '    if (!full || !p.error || p.status === "posted") return row;',
        '    if (full && p.status === "scheduled" && !p.error) return row + `<div class="cw-acts" style="margin:4px 0 6px"><button type="button" class="btn sm" data-act="cpnow" data-id="${esc(p.id)}">${ic("send")}Post now</button><button type="button" class="btn sm ghost" data-act="cpstop" data-id="${esc(p.id)}">Cancel</button></div>`;\n'
        '    if (!full || !p.error || p.status === "posted") return row;',
    ),
    (
        '      if (a === "schcancel" && !await ask("Cancel this post?", `${p.title} will not go to ${plat}. You can post it again later.`, "Cancel post", true)) return;\n'
        '      await api(`/api/posts/${d.id}/${{schnow: "now", schcancel: "cancel", schretry: "retry"}[a]}`, {method: "POST"});\n'
        '      toast(a === "schcancel" ? "Post cancelled" : "Posting now. It shows as Posted once it\'s up.", "ok");',
        '      if (a === "schcancel" && !await ask("Cancel this post?", `${p.title} will not go to ${plat}${p.yt_native ? " (removes the scheduled draft from YouTube too)" : ""}.`, "Cancel post", true)) return;\n'
        '      const r = await api(`/api/posts/${d.id}/${{schnow: "now", schcancel: "cancel", schretry: "retry"}[a]}`, {method: "POST"});\n'
        '      toast(a === "schcancel" ? (r?.note || (r?.yt_deleted ? "Post cancelled and removed from YouTube" : "Post cancelled")) : "Posting now. It shows as Posted once it\'s up.", r?.note ? "bad" : "ok");',
    ),
    (
        '    if (a === "cpstop") { if (!await ask("Cancel this post?", "It won\'t be tried again.", "Cancel post", true)) return; await send(`/api/posts/${d.id}/cancel`, {}); toast("Post cancelled", "ok"); return tick(); }',
        '    if (a === "cpstop") { if (!await ask("Cancel this post?", "It won\'t be tried again (removes any scheduled YouTube draft too).", "Cancel post", true)) return; const r = await send(`/api/posts/${d.id}/cancel`, {}); toast(r?.note || (r?.yt_deleted ? "Post cancelled and removed from YouTube" : "Post cancelled"), r?.note ? "bad" : "ok"); return tick(); }',
    ),
    (
        '    if (a === "dzplay") return dzPlay(d.k);',
        '    if (a === "schjob") {\n'
        '      const j = jobOf(d.j), accs = S.accounts || []; if (!j) return;\n'
        '      if (!accs.length) { toast("Connect a YouTube, Instagram or TikTok account first.", "bad"); return go("settings", "apps"); }\n'
        '      const done = j.clips.filter(c => c.status === "done");\n'
        '      if (!done.length) return toast("No finished clips to schedule yet.", "bad");\n'
        '      const cr = S.creators.find(x => x.id === j.creator), pref = new Set(cr?.accounts || []);\n'
        '      const dlg = $("#formdlg");\n'
        '      dlg.innerHTML = `<form method="dialog" class="dlg"><h2>Schedule all clips (${done.length})</h2>\n'
        '        <p class="help">Automatically schedules all ready clips of <b>${esc(j.title || j.source?.name || "this video")}</b> across peak view windows (YouTube schedules directly via Studio publishAt).</p>\n'
        '        <div class="ao-opts">${accs.map(a => `<label class="ao-opt"><input type="checkbox" data-sa-acc value="${esc(a.id)}"${(pref.size ? pref.has(a.id) : accs.length === 1 || a.platform === "youtube") ? " checked" : ""}><span><b>${esc(a.name)}</b><small>${esc(APPS_BAR[a.platform]?.[0] || a.platform)}</small></span></label>`).join("")}</div>\n'
        '        <div class="ao-opts"><label class="ao-opt"><input type="radio" name="sa_mode" value="ai" checked><span><b>AI best view times (auto-spaced)</b><small>Learns from your top view hours &amp; peak short-form traffic</small></span></label>\n'
        '          <label class="ao-opt"><input type="radio" name="sa_mode" value="spread"><span><b>Even spacing (every 3 hours)</b><small>Spreads clips sequentially while respecting daily limits</small></span></label></div>\n'
        '        <div class="dlg-foot"><button class="btn" value="no">Cancel</button><button type="button" class="btn primary" data-act="schjobgo" data-j="${esc(j.id)}">${ic("cal")}Schedule ${done.length} clip${done.length === 1 ? "" : "s"}</button></div></form>`;\n'
        '      dlg.returnValue = "no"; dlg.showModal(); return;\n'
        '    }\n'
        '    if (a === "schjobgo") {\n'
        '      const dlg = $("#formdlg"), accs = $$("[data-sa-acc]:checked", dlg).map(i => i.value);\n'
        '      if (!accs.length) return toast("Pick at least one account.", "bad");\n'
        '      const mode = $("input[name=sa_mode]:checked", dlg)?.value || "ai";\n'
        '      b.disabled = true; const was = b.innerHTML; b.innerHTML = `<span class="spin" style="width:14px;height:14px;border-width:2px"></span>Scheduling…`;\n'
        '      try {\n'
        '        const r = await send(`/api/jobs/${encodeURIComponent(d.j)}/schedule-all`, {accounts: accs, mode, gap_min: 180, tz_offset: -new Date().getTimezoneOffset(), tz_name: Intl.DateTimeFormat().resolvedOptions().timeZone || ""});\n'
        '        S.status.waiting_posts = (S.status.waiting_posts || 0) + (r?.scheduled || 0); dlg.close(); drawShell();\n'
        '        toast(`Scheduled ${r.clips} clip${r.clips === 1 ? "" : "s"} (${r.scheduled} post${r.scheduled === 1 ? "" : "s"} queued${r?.paused ? ", posting paused" : ""}).`, r?.paused ? "" : "ok");\n'
        '        return tick();\n'
        '      } catch (e) { b.disabled = false; b.innerHTML = was; throw e; }\n'
        '    }\n'
        '    if (a === "dzplay") return dzPlay(d.k);',
    ),
]


def apply(html: str) -> str:
    norm = html.replace("\r\n", "\n")
    for old, new in _PATCHES:
        if old in norm:
            norm = norm.replace(old, new, 1)
    return norm
