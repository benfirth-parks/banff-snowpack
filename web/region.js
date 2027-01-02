// Regional snowpack map (ADR-197, ADR-203): research preview, not yet checked. Reads research-data/region/ written by
// scripts/build_region_map.py. No build step; plain DOM and SVG.
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const BASE = "research-data/region/";
  const SVGNS = "http://www.w3.org/2000/svg";
  const GRAIN = Object.fromEntries(Object.entries(Snow.GRAIN).map(([k, [c, n]]) => [k, [c, n[0].toUpperCase() + n.slice(1)]]));  // common.js
  const gcol = (g) => (GRAIN[g] || GRAIN[String(g).slice(0, 2)] || ["#c3c2b7"])[0];
  const gname = (g) => (GRAIN[g] || GRAIN[String(g).slice(0, 2)] || [null, g])[1];
  const METRICS = {
    mar15: { name: "Snow depth on 15 March", unit: "cm", fmt: (v) => `${Math.round(v)} cm` },
    peak: { name: "Deepest snow of the winter", unit: "cm", fmt: (v) => `${Math.round(v)} cm` },
    crusts: { name: "Crusts in the snowpack on 1 March", unit: "", fmt: (v) => `${v.toFixed(1).replace(/\.0$/, "")}` },
    facet: { name: "Share of facets and depth hoar on 1 March", unit: "%", fmt: (v) => `${Math.round(v)}%` },
    melt: { name: "Melt-out date (2014-15 on)", unit: "", fmt: (v) => dayName(v) },
    instab: { name: "Weakest layer (SK38-CCL, experimental)", unit: "", fmt: (v) => (v / 100).toFixed(2), weekly: true, src: "instability" },
    // ADR-206: treeline and alpine only, experimental (follows bulletins, not checked against pits)
    pslab: { name: "Persistent-slab signal, treeline and alpine (experimental)", unit: "", fmt: (v) => `${Math.round(v)}`, weekly: true, src: "ps_signal" },
    reliab: { name: "How sure the layers are on 1 March (past pits)", unit: "%", fmt: (v) => `${Math.round(v)}%`, rel: true },  // ADR-440
  };
  // this winter (ADR-203): nowcast plus the forecast at the named spots, from research-data/region/live/ (daily build)
  const LIVE_METRICS = {
    hs: { name: "Snow depth", unit: "cm", fmt: (v) => `${Math.round(v)} cm` },
    dhs: { name: "Change in snow depth from now", unit: "cm", fmt: (v) => `${v > 0 ? "+" : ""}${Math.round(v)} cm` },
    instab: { name: "Weakest layer (SK38-CCL, experimental)", unit: "", fmt: (v) => (v / 100).toFixed(2) },
    pslab: { name: "Persistent-slab signal, treeline and alpine (experimental)", unit: "", fmt: (v) => `${Math.round(v)}` },
    facet: { name: "Share of facets and depth hoar", unit: "%", fmt: (v) => `${Math.round(v)}%` },
    crusts: { name: "Crusts in the snowpack", unit: "", fmt: (v) => `${Math.round(v)}` },
    // ADR-365: groups of spots whose modelled profiles look alike (live/groups.json from the daily build); a reading aid
    group: { name: "Groups of similar snowpacks (model only)", unit: "", cat: true, fmt: (v) => { const g = groupInfo(v); return g ? `${g.id}: ${g.name}` : `group ${v}`; } },
    reliab: { name: "How sure the layers are (past pits and ten weather runs)", unit: "%", fmt: (v) => `${Math.round(v)}%`, rel: true },  // ADR-440
  };
  const GROUP_COL = ["#E69F00", "#56B4E9", "#009E73", "#CC79A7", "#0072B2", "#D55E00"];  // Okabe-Ito, colour-blind safe
  const curGroups = (k = liveKeys()[S.lt] || "now") => (S.live && S.live.groups && S.live.groups.times[k]) || null;
  const groupInfo = (id, k) => { const g = curGroups(k); return g ? g.groups.find((x) => x.id === id) : null; };
  const catMetric = () => !!curMetric().cat;
  const mode = (a) => { const c = {}; let best = null; for (const x of a) if (x != null) { c[x] = (c[x] || 0) + 1; if (best == null || c[x] > c[best]) best = x; } return best; };
  const agg = (a) => (catMetric() ? mode(a) : mean(a));
  const REL = window.MapReliability;
  const isLive = () => S.winter === "live" && !!S.live;
  const curMetric = () => (isLive() ? LIVE_METRICS[S.lmetric] : METRICS[S.metric]);
  const HEX = window.MapHex;  // ADR-1027: 2.5 km hexagon layer, this winter only, research preview
  const hexOn = () => !!(HEX && HEX.data && S.hex && isLive());
  const HOT = new Set(["instab", "pslab"]);  // instab: SK38-CCL in hundredths; lower = easier for a skier to initiate (research reading, no cut-off)
  const hotMetric = () => (isLive() ? HOT.has(S.lmetric) : HOT.has(S.metric));
  const weekly = (m = S.metric) => !!(METRICS[m] && METRICS[m].weekly);
  const wkData = (m = S.metric, v = S.variant) => (S.wk[m] || {})[v];
  function mergeLive(layers) {
    // drop empty layers and draw touching layers of the same grain as one (the lowest SK38-CCL kept)
    const out = [];
    for (const l of layers || []) {
      const [th, g, ccl] = l; if (!(th > 0)) continue;
      const last = out[out.length - 1];
      if (last && last[1] === g) { last[0] = +(last[0] + th).toFixed(2); if (ccl != null) last[2] = last[2] == null ? ccl : Math.min(last[2], ccl); } else out.push([th, g, ccl ?? null]);
    }
    return out;
  }
  // ADR-743: ten runs on slightly different weather, for the current profile only
  const liveRuns = (id, t) => (REL && S.unsure ? REL.runsAt(S.unsure, S.unsureFit, S.live.index.run_id, id, t) : null);
  const liveKeys = () => ["now", ...Object.keys((S.live && S.live.forecastKeys) || [])];
  function liveState(rec, k) {
    // layers and weakest layer at the nowcast ("now") or a forecast step ("+24h" ...)
    if (!rec) return null;
    if (k === "now") { const key = rec.nowcast_end in rec.profiles ? rec.nowcast_end : Object.keys(rec.profiles).pop(); return { layers: rec.profiles[key] || [], ccl: (rec.ccl || {})[key], hs: rec.hs_cm_daily[Object.keys(rec.hs_cm_daily).pop()], t: key }; }
    const f = (rec.forecast || {})[k]; return f ? { layers: f.layers || [], ccl: f.ccl, hs: f.hs_cm, t: f.t } : null;
  }
  const fmtHour = (t) => { const d = new Date(`${t.slice(0, 10)}T${(t.slice(11, 13) || "12")}:00:00Z`); return d.toLocaleString("en-CA", { month: "short", day: "numeric", hour: "numeric", timeZone: "America/Edmonton" }); };
  function liveValue(rec, k = liveKeys()[S.lt] || "now", metric = S.lmetric) {
    const st = liveState(rec, k); if (!st) return null;
    if (metric === "group") { const g = curGroups(k); return g && g.spot[rec.id] ? g.spot[rec.id][0] : null; }
    if (metric === "hs") return st.hs ?? st.layers.reduce((a, l) => a + l[0], 0);
    if (metric === "dhs") { const n = liveState(rec, "now"); return st.hs != null && n && n.hs != null ? st.hs - n.hs : null; }
    if (metric === "instab") return st.ccl && st.ccl[0] != null ? st.ccl[0] * 100 : null;
    if (metric === "pslab") return k === "now" ? (rec.ps_signal || {})[st.t] ?? null : ((rec.forecast || {})[k] || {}).ps ?? null;
    if (metric === "reliab") { const e = S.rel && REL.covers(S.rel, st.t) ? REL.expected(S.rel, st.layers, k === "now" ? liveRuns(rec.id, st.t) : null) : null; return e == null ? null : 100 * e; }
    const tot = st.layers.reduce((a, l) => a + (l[0] > 0 ? l[0] : 0), 0); if (!tot) return null;
    if (metric === "facet") return 100 * st.layers.filter((l) => /^(FC|DH)/.test(l[1])).reduce((a, l) => a + l[0], 0) / tot;
    if (metric === "crusts") return mergeLive(st.layers).filter((l) => l[1] === "MFcr").length;
    if (metric.startsWith("rsh")) { const v = rshAt(metric, rec.id); return v ? v[0] : null; }  // ADR-341: depth now
    return null;
  }
  // ADR-341: surface hoar people reported this winter, found in each spot's snowpack by its date (live/reported_hoar.json)
  const rshLayer = (metric = S.lmetric) => (S.rsh && metric.startsWith("rsh") ? S.rsh.layers[+metric.slice(3)] : null);
  const rshAt = (metric, id) => { const L = rshLayer(metric); return L ? L.spots[id] || null : null; };
  const rshFar = (s) => { if (!isLive()) return false; const v = rshAt(S.lmetric, s.id); return !!rshLayer() && (!v || v[2] > S.rsh.radius_km); };
  function rshDepthAt(rec, L, key) {
    // depth of the layer's day surface in a saved profile of this spot (weekly or now); null when not dated or not yet buried
    if (!L.date || !rec.surfaces || !rec.surfaces[key]) return null;
    const i = Math.round((Date.parse(L.date + "T00:00:00Z") - Date.parse(rec.surfaces_from + "T00:00:00Z")) / 864e5);
    const a = rec.surfaces[key]; return i >= 0 && i < a.length ? a[i] : null;
  }
  const RAMP_HOT = ["#fff4d6", "#fdd49e", "#fc9d5a", "#ef6a32", "#c8371e", "#8a1c0e"];
  const RAMP_CCL = [...RAMP_HOT].reverse();
  const cclColour = (v) => { const R = RAMP_CCL, t = Math.max(0, Math.min(1, v / 1.5)) * (R.length - 1), i = Math.min(Math.floor(t), R.length - 2), f = t - i, h = (c) => c.match(/\w\w/g).map((x) => parseInt(x, 16)), a = h(R[i]), b = h(R[i + 1]); return `rgb(${a.map((x, j) => Math.round(x + (b[j] - x) * f)).join(",")})`; };
  const isCcl = () => (isLive() ? S.lmetric : S.metric) === "instab";
  const RAMP = ["#e6f0fb", "#bcd5f3", "#88b4e8", "#5690d6", "#2f6bba", "#1a4785"];
  const ASPECT_LONG = { N: "north", NE: "northeast", E: "east", SE: "southeast", S: "south", SW: "southwest", W: "west", NW: "northwest" };
  const STEEP = { gentle: "Gentle (5-20°)", steep: "Steep (30-40°)" };
  const tip = $("tooltip");

  const S = { idx: null, variant: null, winter: "avg", metric: "mar15", f: { zone: new Set(), z_band: new Set(), aspect: new Set(), steep: new Set() },
    sel: null, dwinter: null, snap: null, chunks: {}, view: null, layer: "both", week: null, wk: {}, heat: false, live: null, liveById: {}, lt: 0, lmetric: "hs", rel: null, pits: false, hex: false, hexBand: "alpine" };

  // ---------- data ----------
  async function getJSON(path) {
    if (window.REGION_DATA && window.REGION_DATA[path]) return window.REGION_DATA[path];
    const r = await fetch(path);
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.json();
  }
  async function getGz(path) {
    if (window.REGION_DATA && window.REGION_DATA[path]) return window.REGION_DATA[path];
    const r = await fetch(path);
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    const buf = new Uint8Array(await r.arrayBuffer());
    if (buf[0] === 0x1f && buf[1] === 0x8b) {  // still gzipped (most servers send .gz as is)
      const s = new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"));
      return JSON.parse(await new Response(s).text());
    }
    return JSON.parse(new TextDecoder().decode(buf));
  }
  async function spotData(spot, variant) {
    const key = `${variant}/${spot.file}`;
    if (!S.chunks[key]) S.chunks[key] = getGz(`${BASE}spots/${variant}/${spot.file}${S.idx.spot_ext || ".json.gz"}`);
    let c;
    try { c = await S.chunks[key]; } catch (e) { return null; }
    return c.spots[spot.id];
  }

  // ---------- helpers ----------
  const el = (tag, attrs = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (k === "text") e.textContent = v; else e.setAttribute(k, v);
    e.append(...kids); return e;
  };
  const sv = (tag, attrs = {}) => { const e = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  function dayName(doy) {
    const d = new Date(Date.UTC(2001, 0, 1) + (Math.round(doy) - 1) * 864e5);
    return d.toLocaleDateString("en-CA", { month: "short", day: "numeric", timeZone: "UTC" });
  }
  const fmtDate = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", day: "numeric", timeZone: "UTC" });
  const fmtDateY = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
  const mean = (a) => { const b = a.filter((x) => x != null && !Number.isNaN(x)); return b.length ? b.reduce((s, x) => s + x, 0) / b.length : null; };
  const quant = (a, q) => { const b = a.filter((x) => x != null).sort((x, y) => x - y); if (!b.length) return null; const i = (b.length - 1) * q; const lo = Math.floor(i); return b[lo] + (b[Math.min(lo + 1, b.length - 1)] - b[lo]) * (i - lo); };
  function showTip(evt, html) { tip.innerHTML = html; tip.hidden = false; const x = Math.min(evt.clientX + 14, window.innerWidth - tip.offsetWidth - 8); tip.style.left = `${x}px`; tip.style.top = `${evt.clientY + 14}px`; }
  const hideTip = () => { tip.hidden = true; };
  const KIND = { hwy: "Highway avalanche path", tour: "Ski touring area" };
  const spotName = (s) => (s.named
    ? `${s.named.name} · ${s.named.role} · ${s.elev.toLocaleString("en-CA")} m · ${ASPECT_LONG[s.aspect]}-facing, ${Math.round(s.slope)}° · ${s.named.park}`
    : `${S.idx.zones[s.zone] || s.zone} · ${s.elev.toLocaleString("en-CA")} m · ${s.steep} ${ASPECT_LONG[s.aspect]}-facing slope`) + (s.alpine ? " · alpine, less certain" : "");
  const sample = (s) => !s.named;

  function value(spot, variant = S.variant, winter = S.winter, metric = S.metric) {
    if (winter === "live") return S.live ? liveValue(S.liveById[spot.id]) : null;
    if (weekly(metric)) {
      const d = wkData(metric, variant); if (!d || d.then || S.week == null) return null;
      const per = d.spots[spot.id]; if (!per) return null;
      if (winter === "avg") return mean(Object.values(per).map((r) => r[S.week]));
      return per[winter] ? per[winter][S.week] : null;
    }
    if (metric === "reliab") {  // counted for the default model setting only
      const a = S.rel && variant === S.rel.variant ? S.rel.march[spot.id] : null; if (!a) return null;
      return winter === "avg" ? mean(a) : a[S.rel.winters.indexOf(winter)] ?? null;
    }
    const k = S.idx.season_keys.indexOf(metric);
    const per = (spot.season[variant] || {});
    if (winter === "avg") return mean(Object.values(per).map((r) => r[k]));
    const r = per[winter]; return r ? r[k] : null;
  }
  const passes = (s, skip) => {
    if (isLive()) return !!S.liveById[s.id] && (!S.f.aspect.size || S.f.aspect.has(s.aspect)) && (!S.f.z_band.size || S.f.z_band.has(s.z_band));
    if (s.named) return S.layer !== "sample" && (!S.f.aspect.size || S.f.aspect.has(s.aspect));
    return S.layer !== "named" && Object.entries(S.f).every(([k, set]) => k === skip || !set.size || set.has(s[k]));
  };

  let scale = { lo: 0, hi: 1 };
  function computeScale() {
    if (hotMetric()) { scale = isCcl() ? { lo: 0, hi: hexOn() ? 100 * HEX.TOP : 150 } : { lo: 0, hi: 100 }; return; }
    if (catMetric()) return;
    const vals = S.idx.spots.filter(isLive() ? (s) => !!S.liveById[s.id] : sample).map((s) => value(s)).filter((v) => v != null);
    scale = { lo: quant(vals, 0.05) ?? 0, hi: quant(vals, 0.95) ?? 1 };
    if (scale.hi <= scale.lo) scale.hi = scale.lo + 1;
  }
  function colour(v) {
    if (v == null) return "#9a9a94";
    if (catMetric()) return GROUP_COL[(v - 1) % GROUP_COL.length];
    const R = isCcl() ? RAMP_CCL : hotMetric() ? RAMP_HOT : RAMP;
    const t = Math.max(0, Math.min(1, (v - scale.lo) / (scale.hi - scale.lo))) * (R.length - 1);
    const i = Math.min(Math.floor(t), R.length - 2); const f = t - i;
    const a = R[i].match(/\w\w/g).map((h) => parseInt(h, 16)); const b = R[i + 1].match(/\w\w/g).map((h) => parseInt(h, 16));
    return `rgb(${a.map((x, j) => Math.round(x + (b[j] - x) * f)).join(",")})`;
  }

  // ---------- controls ----------
  function setupControls() {
    S.variant = S.idx.default_variant || Object.keys(S.idx.variants)[0];
    const ws = $("winter");
    if (S.live) { ws.append(el("option", { value: "live", text: `This winter, ${S.live.index.season.replace(/^(\d{4})-\d\d(\d\d)$/, "$1-$2")}: now and the forecast` })); S.winter = "live"; }
    ws.append(el("option", { value: "avg", text: `Average of ${S.idx.winters.length} winters` }));
    for (const w of [...S.idx.winters].reverse()) ws.append(el("option", { value: w, text: w }));
    ws.value = S.winter;
    ws.onchange = async () => { S.winter = ws.value; fillMetrics(); await ensureInstab(); refresh(); if (S.sel && (isLive() ? S.liveById[S.sel.id] : true)) { if (S.winter !== "avg" && !isLive()) S.dwinter = S.winter; showSpot(S.sel); } };
    fillMetrics();
    const ms = $("metric");
    ms.onchange = async () => { if (isLive()) S.lmetric = ms.value; else S.metric = ms.value; await ensureInstab(); refresh(); };
    $("week").oninput = () => { if (isLive()) S.lt = +$("week").value; else S.week = +$("week").value; refresh(); if (isLive() && S.sel && S.liveById[S.sel.id]) { S.snap = liveSnapKey(); showSpot(S.sel); } };
    $("heat").onchange = () => { S.heat = $("heat").checked; heatGrid = null; draw(); };
    if (HEX && HEX.data) {  // ADR-1027
      const hb = $("hexband"); for (const b of HEX.data.bands) if (HEX.BAND[b]) hb.append(el("option", { value: b, text: HEX.BAND[b] }));
      if (![...hb.options].some((o) => o.value === S.hexBand)) S.hexBand = hb.options[0].value;
      hb.value = S.hexBand; hb.onchange = () => { S.hexBand = hb.value; $("hex-pick").hidden = true; refresh(); };
      if (new URLSearchParams(location.search).has("hex")) { S.hex = true; $("hex").checked = true; $("hex").closest("details").open = true; }  // region.html?hex opens with the layer on
      $("hex").onchange = () => { S.hex = $("hex").checked; $("hex-pick").hidden = true; refresh(); };
    }
    $("pitchecks").closest("label").hidden = !S.rel;
    $("pitchecks").onchange = () => { S.pits = $("pitchecks").checked; draw(); drawLegend(); };
    const ls = $("layer");
    if (S.idx.spots.some((s) => s.named)) {
      ls.onchange = () => { S.layer = ls.value; refresh(); };
    } else ls.closest("label").hidden = true;
    const groups = [["zone", "Zone", Object.keys(S.idx.zones), (k) => S.idx.zones[k].replace(/ \(.*/, "")],
      ["z_band", "Height", S.idx.z_bands, (k) => `${k.replace("-", "–")} m`],
      ["aspect", "Aspect", S.idx.aspects, (k) => k], ["steep", "Steepness", Object.keys(STEEP), (k) => STEEP[k]]];
    const box = $("filters");
    for (const [key, label, opts, name] of groups) {
      const g = el("div", { class: "fgroup" }, el("span", { text: label }));
      for (const o of opts) {
        const b = el("button", { class: "fchip", type: "button", "data-k": key, "data-v": o, text: name(o) });
        b.onclick = () => { const set = S.f[key]; set.has(o) ? set.delete(o) : set.add(o); refresh(); };
        g.append(b);
      }
      box.append(g);
    }
    const clr = el("button", { class: "fchip clear", type: "button", text: "Show all" });
    clr.onclick = () => { for (const s of Object.values(S.f)) s.clear(); refresh(); };
    box.append(clr);
  }
  function fillMetrics() {
    const ms = $("metric"); ms.replaceChildren();
    if (isLive()) { if (S.lmetric === "group" && !S.live.groups) S.lmetric = "hs"; for (const [k, m] of Object.entries(LIVE_METRICS)) if ((!m.rel || S.rel) && (!m.cat || S.live.groups)) ms.append(el("option", { value: k, text: m.name })); ms.value = S.lmetric; }
    else { for (const [k, m] of Object.entries(METRICS)) if ((!m.weekly || Object.keys(S.idx[m.src] || {}).length) && (!m.rel || S.rel)) ms.append(el("option", { value: k, text: m.name })); ms.value = S.metric; }
    for (const b of document.querySelectorAll('.fchip[data-k="zone"], .fchip[data-k="steep"]')) b.disabled = isLive();
  }
  function syncChips() {
    for (const b of document.querySelectorAll(".fchip[data-k]")) b.classList.toggle("on", S.f[b.dataset.k].has(b.dataset.v));
  }

  // ---------- map ----------
  const M = { s: 1, x: 0, y: 0, w: 0, h: 0 };
  function setupMap() {
    const box = $("map"); const img = $("mapimg");
    const m = S.idx.map; M.w = m ? m.px[0] : 1000; M.h = m ? m.px[1] : 1400;
    if (m) { img.src = window.REGION_MAP || BASE + m.file; img.width = M.w; img.height = M.h; }
    const fit = () => { const W = box.clientWidth, H = box.clientHeight; M.s = Math.min(W / M.w, H / M.h); M.x = (W - M.w * M.s) / 2; M.y = (H - M.h * M.s) / 2; draw(); };
    const zoomAt = (f, cx, cy) => { const ns = Math.max(0.15, Math.min(6, M.s * f)); M.x = cx - (cx - M.x) * ns / M.s; M.y = cy - (cy - M.y) * ns / M.s; M.s = ns; draw(); };
    box.addEventListener("wheel", (e) => { e.preventDefault(); const r = box.getBoundingClientRect(); zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    let drag = null, pinch = null; const fingers = new Map();
    const spread = () => { const [a, b] = [...fingers.values()], r = box.getBoundingClientRect(); return { d: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, x: (a[0] + b[0]) / 2 - r.left, y: (a[1] + b[1]) / 2 - r.top }; };
    box.addEventListener("pointerdown", (e) => { fingers.set(e.pointerId, [e.clientX, e.clientY]); if (fingers.size === 2) { drag = null; pinch = spread(); return; } if (e.target.closest("button") || e.target.classList.contains("spot")) return; drag = { x: e.clientX, y: e.clientY, mx: M.x, my: M.y }; box.classList.add("drag"); box.setPointerCapture(e.pointerId); });
    box.addEventListener("pointermove", (e) => { if (fingers.has(e.pointerId)) fingers.set(e.pointerId, [e.clientX, e.clientY]); if (pinch && fingers.size === 2) { const q = spread(); M.x += q.x - pinch.x; M.y += q.y - pinch.y; zoomAt(q.d / pinch.d, q.x, q.y); pinch = q; return; } if (!drag) return; M.x = drag.mx + e.clientX - drag.x; M.y = drag.my + e.clientY - drag.y; draw(); });
    const end = (e) => { fingers.delete(e.pointerId); if (fingers.size < 2) pinch = null; drag = null; box.classList.remove("drag"); };
    box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
    // a tap beside a small dot picks the nearest one within a fingertip
    let down = null;
    box.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
    box.addEventListener("click", (e) => {
      if (e.target.closest("button, .spot, .rshmark, .pitcheck") || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const hx = hexOn() ? document.elementsFromPoint(e.clientX, e.clientY).find((q) => hexHtml.has(q)) : null;  // ADR-1027: a tap keeps the hexagon's numbers under the map
      if (hx) { const p = $("hex-pick"); p.innerHTML = hexHtml.get(hx).replace(/<br>/g, ". ").replace('<span class="tk">', '<span class="muted">'); p.hidden = false; }
      const r = box.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      const far = (s) => Math.hypot(M.x + s.xy[0] * M.w * M.s - x, M.y + s.xy[1] * M.h * M.s - y);
      const s = S.idx.spots.filter((q) => q.xy && passes(q)).reduce((a, q) => (a && far(a) <= far(q) ? a : q), null);
      if (s && far(s) <= 20) { S.dwinter = S.winter === "avg" || isLive() ? null : S.winter; showSpot(s); }
    });
    $("zin").onclick = () => zoomAt(1.4, box.clientWidth / 2, box.clientHeight / 2);
    $("zout").onclick = () => zoomAt(1 / 1.4, box.clientWidth / 2, box.clientHeight / 2);
    $("zfit").onclick = fit;
    window.addEventListener("resize", () => draw());
    fit();
  }
  let heatGrid = null; const hexHtml = new WeakMap();
  function syncHex() {  // ADR-1027: the tick shows under "This winter" only
    const have = !!(HEX && HEX.data), on = hexOn();
    $("hexwrap").hidden = !(have && isLive()); $("hexbandwrap").hidden = !on; $("hex-note").hidden = !on; if (!on) $("hex-pick").hidden = true;
    if (on) $("hex-note").innerHTML = HEX.note(S.hexBand);
  }
  function computeHeat() {
    // smooth the shown spots' values onto a grid over the map picture (Gaussian weights, 7 km), faded where no spot is near
    const b = S.idx.map ? S.idx.map.bounds : [0, 0, 135000, 185000];
    const wkm = (b[2] - b[0]) / 1000, hkm = (b[3] - b[1]) / 1000;
    const GW = 160, GH = Math.round(GW * hkm / wkm), sig = 7;
    const pts = S.idx.spots.filter((s) => s.xy && passes(s)).map((s) => [s.xy[0] * wkm, s.xy[1] * hkm, value(s)]).filter((q) => q[2] != null);
    const c = document.createElement("canvas"); c.width = GW; c.height = GH;
    const g = c.getContext("2d"); const im = g.createImageData(GW, GH);
    const k = -1 / (2 * sig * sig);
    for (let j = 0; j < GH; j++) for (let i = 0; i < GW; i++) {
      const x = (i + 0.5) / GW * wkm, y = (j + 0.5) / GH * hkm;
      let ws = 0, vs = 0;
      for (const [px, py, v] of pts) { const d2 = (px - x) ** 2 + (py - y) ** 2; if (d2 > 9 * sig * sig) continue; const w = Math.exp(d2 * k); ws += w; vs += w * v; }
      if (ws < 0.05) continue;
      const m = colour(vs / ws).match(/\d+/g).map(Number); const o = (j * GW + i) * 4;
      im.data[o] = m[0]; im.data[o + 1] = m[1]; im.data[o + 2] = m[2]; im.data[o + 3] = Math.round(190 * Math.min(1, ws / 0.6));
    }
    g.putImageData(im, 0, 0);
    return c;
  }
  function draw() {
    const img = $("mapimg"); img.style.transform = `translate(${M.x}px, ${M.y}px) scale(${M.s})`;
    const hc = $("heatcanvas"); const box = $("map");
    if (hc.width !== box.clientWidth) { hc.width = box.clientWidth; hc.height = box.clientHeight; }
    const hctx = hc.getContext("2d"); hctx.clearRect(0, 0, hc.width, hc.height);
    if (S.heat && !catMetric()) {  // groups are categories: nothing to smooth
      heatGrid = heatGrid || computeHeat();
      hctx.imageSmoothingEnabled = true; hctx.drawImage(heatGrid, M.x, M.y, M.w * M.s, M.h * M.s);
    }
    const svg = $("mapsvg"); svg.replaceChildren();
    const P = (xy) => [M.x + xy[0] * M.w * M.s, M.y + xy[1] * M.h * M.s];
    if (hexOn()) for (const h of HEX.data.hexagons) {  // ADR-1027: under the roads and the spots
      const g = sv("polygon", { points: h.xy.map((q) => P(q).map((x) => x.toFixed(1)).join(",")).join(" "), class: "hex", ...HEX.style(h, S.hexBand) });
      const html = HEX.describe(h, S.hexBand);
      if (html) {
        g.addEventListener("pointermove", (e) => showTip(e, html)); g.addEventListener("pointerleave", hideTip);
        hexHtml.set(g, html);
      }
      svg.append(g);
    }
    for (const r of S.idx.roads || []) {
      for (const line of r.lines) {
        const d = line.map((q, i) => { const [x, y] = P(q); return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`; }).join("");
        svg.append(sv("path", { d, fill: "none", stroke: "#fff", "stroke-width": 4, opacity: 0.8 }));
        svg.append(sv("path", { d, fill: "none", stroke: "#b8452a", "stroke-width": 2 }));
      }
    }
    const rad = Math.max(4, Math.min(9, 5 * Math.sqrt(M.s / 0.35)));
    const order = [...S.idx.spots].sort((a, b) => passes(a) - passes(b));
    for (const s of order) {
      if (!s.xy || (isLive() && !S.liveById[s.id])) continue; const [x, y] = P(s.xy); const v = value(s); const on = passes(s);
      const rr = s === S.sel ? rad + 2 : rad;
      const cls = `spot${s.named ? " named" : ""}${on ? "" : " dim"}${on && rshFar(s) ? " far" : ""}${s === S.sel ? " sel" : ""}`;
      const c = !s.named ? sv("circle", { cx: x, cy: y, r: rr, fill: colour(v), class: cls })
        : s.named.kind === "hwy" ? sv("path", { d: `M${x},${y - rr * 1.35}L${x + rr * 1.2},${y + rr * 0.8}L${x - rr * 1.2},${y + rr * 0.8}Z`, fill: colour(v), class: cls })
          : sv("path", { d: `M${x},${y - rr * 1.3}L${x + rr * 1.1},${y}L${x},${y + rr * 1.3}L${x - rr * 1.1},${y}Z`, fill: colour(v), class: cls });
      const rv = isLive() ? rshAt(S.lmetric, s.id) : null;
      const rx = rv ? `<br>Model calls the snow just under it ${gname(rv[1] || "")}; nearest report of this layer ${Math.round(rv[2])} km away${rv[2] > S.rsh.radius_km ? " (none within " + S.rsh.radius_km + " km)" : ""}` : "";
      c.addEventListener("pointermove", (e) => showTip(e, `<b>${spotName(s)}</b><br>${curMetric().name}: <span class="tv">${v == null ? "no value" : curMetric().fmt(v)}</span>${rx}<br><span class="tk">${s.named ? KIND[s.named.kind] + ", " : ""}click for the profile and season</span>`));
      c.addEventListener("pointerleave", hideTip);
      c.addEventListener("click", () => { S.dwinter = S.winter === "avg" || isLive() ? null : S.winter; showSpot(s); });
      svg.append(c);
    }
    const RL = isLive() ? rshLayer() : null;
    if (RL) for (const o of RL.sightings) {  // ADR-341: where the layer was reported
      const q = rshXY(o.lat, o.lon); if (!q) continue; const [x, y] = P(q); const a = 6;
      const m = sv("path", { d: `M${x - a},${y - a}L${x + a},${y + a}M${x - a},${y + a}L${x + a},${y - a}`, stroke: "#6a1b9a", "stroke-width": 2.5, class: "rshmark" });
      m.addEventListener("pointermove", (e) => showTip(e, rshSightingHtml(o)));
      m.addEventListener("pointerleave", hideTip);
      if (/^https:\/\//.test(o.url || "")) m.addEventListener("click", () => window.open(o.url, "_blank", "noopener"));
      svg.append(m);
    }
    if (S.rel && S.pits) for (const p of S.rel.places) {  // ADR-440: where past pits checked the map
      const q = rshXY(p.lat, p.lon); if (!q || q[0] < 0 || q[0] > 1 || q[1] < 0 || q[1] > 1) continue; const [x, y] = P(q);
      const c = sv("circle", { cx: x, cy: y, r: 9, class: "pitcheck" }); const t = sv("text", { x, y: y + 3.5, "text-anchor": "middle", class: "pitnum" });
      t.textContent = Math.round(100 * p.match);
      c.addEventListener("pointermove", (e) => showTip(e, `<b>${p.n} past pit${p.n === 1 ? "" : "s"} ${p.plot ? "at a study plot" : "here"}</b>, ${p.elev.toLocaleString("en-CA")} m, ${p.n > 1 ? `${fmtDateY(p.from)} to ${fmtDateY(p.to)}` : fmtDateY(p.from)}<br>Right layer type on <span class="tv">${REL.pct(p.match)}</span> of the depth${p.n > 1 ? ` (worst ${REL.pct(p.worst)}, best ${REL.pct(p.best)})` : ""}<br>Snow depth off by ${p.depth_miss} cm${p.n > 1 ? " on average" : ""}${p.plot ? '<br><span class="tk">the model learned from the plots\' pits, so these flatter it</span>' : ""}`));
      c.addEventListener("pointerleave", hideTip);
      svg.append(c, t);
    }
    for (const p of S.idx.places) {
      if (!p.xy) continue; const [x, y] = P(p.xy);
      if (p.plot) svg.append(sv("circle", { cx: x, cy: y, r: 3, fill: "#184f95" }));
      else svg.append(sv("circle", { cx: x, cy: y, r: 2.5, fill: "#333" }));
      const t = sv("text", { x: x + 6, y: y + 4, class: p.plot ? "plot" : "" }); t.textContent = p.name; svg.append(t);
    }
    for (const st of S.idx.stations) {
      if (!st.xy) continue; const [x, y] = P(st.xy);
      const lrec = isLive() ? S.liveById[`station-${st.id}`] : null;
      const lv = lrec ? liveValue(lrec) : null; const big = lrec ? 6 : 4;
      const r = sv("rect", { x: x - big, y: y - big, width: big * 2, height: big * 2, fill: lrec ? colour(lv) : "#fff", stroke: "#333", "stroke-width": 1.5, class: lrec ? "spot" : "" });
      const obs = lrec && lrec.hs_obs_cm_daily ? Object.entries(lrec.hs_obs_cm_daily).pop() : null;
      r.addEventListener("pointermove", (e) => showTip(e, `<b>${st.name}</b> snow station${lrec ? `<br>${curMetric().name} (model): <span class="tv">${lv == null ? "no value" : curMetric().fmt(lv)}</span>${obs ? `<br>Sensor: ${obs[1]} cm on ${fmtDate(obs[0])}` : ""}<br><span class="tk">click for the model at the station against its sensor</span>` : ""}`));
      r.addEventListener("pointerleave", hideTip);
      if (lrec) r.addEventListener("click", () => showSpot(stationSpot(st)));
      svg.append(r);
    }
  }
  let rshFit = null;
  function rshXY(lat, lon) {
    // map position of a report: a straight-line fit of the spots' map positions to latitude and longitude
    if (!rshFit) {
      const pts = S.idx.spots.filter((s) => s.xy && s.lat != null && s.lon != null);
      if (pts.length < 3) return null;
      const solve = (k) => {  // least squares xy[k] = a + b lat + c lon
        let A = [[0, 0, 0], [0, 0, 0], [0, 0, 0]], r = [0, 0, 0];
        for (const s of pts) { const v = [1, s.lat, s.lon]; for (let i = 0; i < 3; i++) { r[i] += v[i] * s.xy[k]; for (let j = 0; j < 3; j++) A[i][j] += v[i] * v[j]; } }
        for (let i = 0; i < 3; i++) { const p = A[i][i]; for (let j = i + 1; j < 3; j++) { const f = A[j][i] / p; for (let m = i; m < 3; m++) A[j][m] -= f * A[i][m]; r[j] -= f * r[i]; } }
        const x = [0, 0, 0]; for (let i = 2; i >= 0; i--) { let t = r[i]; for (let j = i + 1; j < 3; j++) t -= A[i][j] * x[j]; x[i] = t / A[i][i]; }
        return x;
      };
      rshFit = [solve(0), solve(1)];
    }
    return rshFit.map((c) => c[0] + c[1] * lat + c[2] * lon);
  }
  const rshEsc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));  // report text is other people's
  const rshUrl = (u) => (/^https:\/\//.test(u || "") ? rshEsc(u) : "");
  const RSH_SRC = { min: "MIN report", pit: "Pit", "min-profile": "MIN profile photo" };
  function rshSightingHtml(o) {
    const where = o.where === "buried" ? `buried${o.depth != null ? " " + Math.round(o.depth) + " cm down" : ""}` : "on the surface";
    return `<b>${RSH_SRC[o.src] || "Report"}: ${rshEsc(o.title)}</b><br>${fmtDateY(o.t.slice(0, 10))}${o.elev ? ", " + Math.round(o.elev).toLocaleString("en-CA") + " m" : ""}: surface hoar ${where}${o.size ? `, ${o.size} mm` : ""}`
      + `<br><i>“${rshEsc(o.quote)}”</i><br><span class="tk">${o.by_depth ? "dated by its depth in the nearest spot's snowpack (about)" : "dated by the next snow at the nearest spot"}${o.url ? "; click to open the report" : ""}</span>`;
  }
  function drawRshBox(s, rec) {
    // the reported layers at this spot: depth now, the model's grain there, the reports
    const box = $("rshbox"); if (!box) return;
    if (!S.rsh || !S.rsh.layers.length || s.stationSpot) { box.hidden = true; return; }
    const open = !!(box.firstChild && box.firstChild.open);  // stays open from one spot to the next
    const fold = el("details", { class: "fold" }, el("summary", { text: "Surface hoar people reported this winter" }), el("p", { class: "small", text: S.rsh.note }));
    fold.open = open; box.hidden = false; box.replaceChildren(fold);
    for (const L of S.rsh.layers) {
      const v = L.spots[rec.id], p = el("p", { class: "rsh" });
      p.append(el("b", { text: L.name }), `: ${v ? (L.date ? `${Math.round(v[0])} cm down here now` : "on the surface") : "not placed here"}${v && v[1] ? `, under it the model has ${gname(v[1]).toLowerCase()}` : ""}${v ? `. Nearest report ${Math.round(v[2])} km${v[2] > S.rsh.radius_km ? " (far)" : ""}` : ""}.`);
      const r = el("span", { class: "small" });
      r.innerHTML = " " + L.sightings.map((o) => `${rshUrl(o.url) ? `<a href="${rshUrl(o.url)}" target="_blank" rel="noopener">` : ""}${fmtDate(o.t.slice(0, 10))} ${RSH_SRC[o.src] || ""}${rshUrl(o.url) ? "</a>" : ""}`).join(", ");
      p.append(r); fold.append(p);
    }
    if (S.rsh.mentions.length) {
      const p = el("p", { class: "small" });
      p.innerHTML = `Surface hoar reports the map could not place (no depth given, or no dated layer near that depth): ` + S.rsh.mentions.map((o) => `${rshUrl(o.url) ? `<a href="${rshUrl(o.url)}" target="_blank" rel="noopener">` : ""}${fmtDate(o.t.slice(0, 10))} ${rshEsc(o.title)}${rshUrl(o.url) ? "</a>" : ""}`).join("; ") + ".";
      fold.append(p);
    }
  }
  function drawLegend() {
    legendKey();
    const lg = $("legend"), box = $("legend-note"), rest = [...lg.children].filter((x) => /^·/.test(x.textContent.trim()));
    rest.forEach((x) => { x.innerHTML = x.innerHTML.replace("· ", ""); x.append(". "); });
    box.replaceChildren(...rest);
  }
  function legendKey() {
    const m = curMetric(); const lg = $("legend"); lg.replaceChildren();
    if (catMetric()) {
      const g = curGroups();
      lg.append(el("span", { text: `${m.name}, ${weekLabel()}:` }));
      for (const x of (g ? g.groups : [])) { const k = el("span"); k.innerHTML = `<span class="swatch" style="background:${GROUP_COL[(x.id - 1) % GROUP_COL.length]}"></span>`; k.append(`${x.id} ${x.name} (${x.n})`); lg.append(k); }
      const na = el("span"); na.innerHTML = '<span class="swatch" style="background:#9a9a94"></span>not grouped'; lg.append(na);
      lg.append(el("span", { text: "· Spots the model draws alike; not checked against field pits" }));
      return;
    }
    const ramp = el("span", { class: "ramp" }); ramp.style.background = `linear-gradient(90deg, ${RAMP.join(",")})`;
    ramp.style.background = `linear-gradient(90deg, ${(isCcl() ? RAMP_CCL : hotMetric() ? RAMP_HOT : RAMP).join(",")})`;
    lg.append(el("span", { text: m.name + ":" }), el("span", { text: m.fmt(scale.lo) }), ramp, el("span", { text: m.fmt(scale.hi) }));
    const na = el("span"); na.innerHTML = '<span class="swatch" style="background:#9a9a94"></span>no value';
    lg.append(na);
    if (isLive()) lg.append(el("span", { text: `· This winter's run, at the named places and stations only. Not yet checked` }));
    const pslabNow = isLive() ? S.lmetric === "pslab" : S.metric === "pslab";
    if (pslabNow) lg.append(el("span", { text: `· Experimental. ${S.idx.ps_signal_label || "Treeline and alpine only; follows past bulletins' persistent-slab days but not checked against field pits."}` }));
    else if (hotMetric()) lg.append(el("span", { text: `· Research reading with no cut-off: lower means it would be easier for a skier to initiate an avalanche on that layer in the model. On past winters it sorted the days no better than the weather record alone` }));
    if (isLive() && rshLayer()) { const k = el("span"); k.innerHTML = `· <svg width="12" height="12" viewBox="0 0 12 12" style="vertical-align:-1px"><path d="M2,2L10,10M2,10L10,2" stroke="#6a1b9a" stroke-width="2.5"/></svg> where it was reported; faded spots have no report within ${S.rsh.radius_km} km. The model doesn't keep thin buried surface hoar: this is where that day's snow surface lies, not proof the hoar is there`; lg.append(k); }
    const runsNow = isLive() && S.unsure && liveKeys()[S.lt] === "now";  // ADR-743
    if (curMetric().rel && runsNow) { const F = S.unsureFit, H = F.held_out.spots; lg.append(el("span", { text: `· Low means less sure: ten more runs on slightly different weather disagree there. Where they disagreed most, past pits matched ${REL.pct(H.most)} of the map's layers; where they disagreed least, ${REL.pct(H.least)}. Compare spots at similar heights: at the ${F.high.pits} pits above ${F.high.from_m.toLocaleString("en-CA")} m away from the plots it said ${REL.pct(F.high.said)} and pits showed ${REL.pct(F.high.seen)}` })); }
    else if (curMetric().rel && isLive() && S.unsure) lg.append(el("span", { text: '· The ten weather runs cover the current snowpack only: forecast steps use past pits alone, so don\'t compare them with "now"' }));
    if (curMetric().rel && !runsNow) lg.append(el("span", { text: `· About how much of the profile past pits would show as the same layer type, December to April. It follows which layers are drawn, not the terrain, and it read about 10 points too high at the ${S.rel.by_height[2].pits} high pits away from the plots` }));
    if (S.rel && S.pits) lg.append(el("span", { text: "· White circles: past pits, with the percent of depth where the map had the right layer type" }));
    if (!isLive() && S.metric === "melt") lg.append(el("span", { text: "· Melt-out by aspect is not reliable yet: steep sunny and shady slopes come out only about two weeks apart in the model, even with the melt fix" }));
    if (S.idx.spots.some((s) => s.named)) {
      const k = el("span"); k.innerHTML = '<svg width="12" height="12" viewBox="0 0 12 12" style="vertical-align:-1px"><path d="M6,1L11,10L1,10Z" fill="#88b4e8" stroke="#333"/></svg> highway avalanche path <svg width="12" height="12" viewBox="0 0 12 12" style="vertical-align:-1px"><path d="M6,0.5L11,6L6,11.5L1,6Z" fill="#88b4e8" stroke="#333"/></svg> touring area <span style="display:inline-block;width:14px;border-top:2px solid #b8452a;vertical-align:middle"></span> highway';
      lg.append(k);
    }
    const n = S.idx.spots.filter((s) => passes(s)).length;
    lg.append(el("span", { text: `· ${n} of ${S.idx.spots.length} spots shown` }));
  }

  // ---------- overview ----------
  function drawRose() {
    const box = $("rose"); box.replaceChildren();
    const bands = [...S.idx.z_bands].reverse();  // centre = highest
    const W = 340, c = W / 2, r0 = 22, step = (c - 30 - r0) / bands.length;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${W}`, role: "img", "aria-label": "Average by aspect and height band" });
    S.idx.aspects.forEach((a, i) => {
      const a0 = (i * 45 - 22.5 - 90) * Math.PI / 180, a1 = (i * 45 + 22.5 - 90) * Math.PI / 180;
      bands.forEach((b, j) => {
        const ri = r0 + j * step, ro = ri + step;
        const ss = S.idx.spots.filter((s) => (isLive() ? !!S.liveById[s.id] : sample(s)) && s.aspect === a && s.z_band === b && passes(s, "aspect") && passes(s, "z_band"));
        const v = agg(ss.map((s) => value(s)));
        const pt = (r, t) => `${c + r * Math.cos(t)},${c + r * Math.sin(t)}`;
        const d = `M${pt(ri, a0)} L${pt(ro, a0)} A${ro},${ro} 0 0 1 ${pt(ro, a1)} L${pt(ri, a1)} A${ri},${ri} 0 0 0 ${pt(ri, a0)} Z`;
        const on = S.f.aspect.has(a) && S.f.z_band.has(b);
        const p = sv("path", { d, fill: colour(v), class: on ? "on" : "" });
        p.addEventListener("pointermove", (e) => showTip(e, `<b>${ASPECT_LONG[a]}-facing, ${b.replace("-", "–")} m</b><br>${curMetric().name}: <span class="tv">${v == null ? "no value" : curMetric().fmt(v)}</span><br><span class="tk">${ss.length} spots</span>`));
        p.addEventListener("pointerleave", hideTip);
        p.addEventListener("click", () => {
          if (on) { S.f.aspect.clear(); S.f.z_band.clear(); } else { S.f.aspect = new Set([a]); S.f.z_band = new Set([b]); }
          refresh();
        });
        svg.append(p);
        if (v != null && step > 16) {
          const tm = (a0 + a1) / 2, rm = (ri + ro) / 2;
          const t = sv("text", { x: c + rm * Math.cos(tm), y: c + rm * Math.sin(tm) + 3.5, "text-anchor": "middle", class: "v" });
          t.textContent = catMetric() ? String(v) : !isLive() && S.metric === "melt" ? dayName(v).replace(/ /, " ") : curMetric().fmt(v).replace(" cm", "");
          if (lum(colour(v)) < 0.45) t.setAttribute("style", "fill:#fff");
          svg.append(t);
        }
      });
      const tl = (c - 14);
      const t = sv("text", { x: c + tl * Math.cos((i * 45 - 90) * Math.PI / 180), y: c + tl * Math.sin((i * 45 - 90) * Math.PI / 180) + 4, "text-anchor": "middle" });
      t.textContent = a; svg.append(t);
    });
    box.append(svg);
    if (catMetric()) { $("rose-sub").textContent = "(most common group, named places)"; return; }
    $("rose-sub").textContent = `(${curMetric().name.replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase())}${curMetric().unit === "cm" ? ", cm" : ""}${isLive() ? ", named places" : ""})`;
  }
  function lum(rgb) { const m = /^#/.test(rgb) ? rgb.slice(1).match(/\w\w/g).map((h) => parseInt(h, 16)) : rgb.match(/\d+/g); if (!m) return 1; const [r, g, b] = m.map(Number); return (0.299 * r + 0.587 * g + 0.114 * b) / 255; }
  function drawZoneTable() {
    $("zone-h").textContent = isLive() ? "Model against the snow stations, this winter" : "By zone and height";
    if (isLive()) { drawStationCheck(); return; }
    const t = el("table"); const head = el("tr", {}, el("th", { text: "Height" }));
    const zones = Object.keys(S.idx.zones);
    for (const z of zones) head.append(el("th", { class: "n", text: S.idx.zones[z].replace(/ \(.*/, "") }));
    t.append(head);
    for (const b of [...S.idx.z_bands].reverse()) {
      const tr = el("tr", {}, el("td", { text: `${b.replace("-", "–")} m` }));
      for (const z of zones) {
        const ss = S.idx.spots.filter((s) => sample(s) && s.zone === z && s.z_band === b && passes(s, "zone") && passes(s, "z_band"));
        const v = mean(ss.map((s) => value(s)));
        tr.append(el("td", { class: "n", text: v == null ? "–" : curMetric().fmt(v) }));
      }
      t.append(tr);
    }
    const box = $("zonetable"); box.replaceChildren(t, el("p", { class: "small", text: `${curMetric().name}, ${S.winter === "avg" ? "average of all winters" : S.winter}, averaged over the spots that match the aspect and steepness filters.` }));
  }
  function drawStationCheck() {
    const sc = S.live.index.station_check || [];
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "Station" }), el("th", { class: "n", text: "Model now" }), el("th", { class: "n", text: "Sensor now" }), el("th", { class: "n", text: "Average gap" }), el("th", { class: "n", text: "Days" })));
    for (const r of sc) {
      t.append(el("tr", {}, el("td", { text: stationName(r.station) }), el("td", { class: "n", text: `${Math.round(r.last_model_cm)} cm` }), el("td", { class: "n", text: `${Math.round(r.last_station_cm)} cm` }),
        el("td", { class: "n", text: r.mean_diff_cm == null ? "–" : `${r.mean_diff_cm > 0 ? "+" : ""}${r.mean_diff_cm.toFixed(0)} cm` }), el("td", { class: "n", text: r.days })));
    }
    $("zonetable").replaceChildren(t, el("p", { class: "small", text: `The model run at each snow station this winter, against the station's own snow depth sensor. "Average gap" is the model minus the sensor over the days with a reading (plus means the model is deeper). The station's snowfall boost is fitted on past winters only, so this is a fair check of the snowfall part, not of layers or instability. Last reading ${sc.length ? fmtDate(sc[0].last_day) : "–"}.` }));
  }
  function drawGroups() {
    // ADR-365: the groups as a short list (what each looks like, how many spots, a typical spot to open)
    const card = $("groups-card"); if (!card) return;
    const g = isLive() ? curGroups() : null;
    card.hidden = !g; if (!g) return;
    const byId = {}; for (const s of S.idx.spots) byId[s.id] = s;
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "Group" }), el("th", { class: "n", text: "Spots" }), el("th", { class: "n", text: "Snow depth" }), el("th", { class: "n", text: "Facets, hoar" }), el("th", { text: "Typical spot" })));
    for (const x of g.groups) {
      const sw = el("span", { class: "swatch" }); sw.style.background = GROUP_COL[(x.id - 1) % GROUP_COL.length];
      const name = el("td"); name.append(sw, `${x.id} ${x.name}`);
      const ts = byId[x.typical]; const cell = el("td");
      if (ts) { const a = el("a", { href: "#detail", text: ts.named ? `${ts.named.name}, ${ts.elev.toLocaleString("en-CA")} m ${ts.aspect}` : ts.id }); a.onclick = (e) => { e.preventDefault(); focusOn(ts); if (window.innerWidth > 860) $("controls").scrollIntoView({ behavior: "smooth" }); S.dwinter = null; showSpot(ts); }; cell.append(a); }
      t.append(el("tr", {}, name, el("td", { class: "n", text: x.n }), el("td", { class: "n", text: `${x.hs_cm[0]}–${x.hs_cm[2]} cm` }), el("td", { class: "n", text: `${x.weak_share}%` }), cell));
    }
    $("groups").replaceChildren(t, el("p", { class: "small", text: `${weekLabel()}. ${S.live.groups.label} Spots are grouped by the model's layer types at matching heights (70%) and snow depth (30%); "typical" is the most central spot of its group. Snow depth is the range that holds 8 in 10 of the group's spots. A check on 193 past field pits (2014-15 to 2022-23) could not show that pits near same-group spots are more alike than others, so read the groups as a summary of the model, not of the field. Pick "${LIVE_METRICS.group.name}" under Colour by to see them on the map.` }));
  }
  function drawNamed() {
    const box = $("named"); if (!box) return;
    const named = S.idx.spots.filter((s) => s.named);
    $("named-card").hidden = !named.length;
    if (!named.length) return;
    const groups = {};
    for (const s of named) (groups[`${s.named.kind}|${s.named.name}`] ||= []).push(s);
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "Place" }), el("th", { text: "Park" }), el("th", { text: "Type" }), el("th", { class: "n", text: curMetric().name })));
    const rows = Object.values(groups).sort((a, b) => a[0].named.kind.localeCompare(b[0].named.kind) || a[0].named.park.localeCompare(b[0].named.park) || a[0].named.name.localeCompare(b[0].named.name));
    for (const g of rows) {
      const v = agg(g.map((s) => value(s)));
      const a = el("a", { href: "#detail", text: g[0].named.name });
      a.onclick = (e) => { e.preventDefault(); focusOn(g[0]); if (window.innerWidth > 860) $("controls").scrollIntoView({ behavior: "smooth" }); S.dwinter = S.winter === "avg" || isLive() ? null : S.winter; showSpot(g[0]); };
      const tr = el("tr", {}, el("td"), el("td", { text: g[0].named.park }), el("td", { text: g[0].named.kind === "hwy" ? "highway path" : "touring" }),
        el("td", { class: "n", text: v == null ? (isLive() ? "–" : "run to come") : curMetric().fmt(v) }));
      tr.firstChild.append(a, el("span", { class: "small", text: ` · ${g.length} slopes` }));
      t.append(tr);
    }
    box.replaceChildren(t);
  }
  function focusOn(s) {
    const box = $("map"); if (!s.xy) return;
    M.s = Math.max(M.s, 1.2); M.x = box.clientWidth / 2 - s.xy[0] * M.w * M.s; M.y = box.clientHeight / 2 - s.xy[1] * M.h * M.s; draw();
  }
  async function ensureInstab() {
    const wrap = $("weekwrap");
    if (isLive()) {
      wrap.hidden = false; $("weekname").textContent = "Time"; const w = $("week"); w.max = liveKeys().length - 1;
      S.lt = Math.min(S.lt, liveKeys().length - 1); w.value = S.lt; $("weeklab").textContent = weekLabel(); return;
    }
    $("weekname").textContent = "Week";
    if (!weekly()) { wrap.hidden = true; return; }
    const m = METRICS[S.metric]; const file = (S.idx[m.src] || {})[S.variant];
    wrap.hidden = false;
    if (!file) { $("weeklab").textContent = "not available for this model setting"; return; }
    if (!wkData()) {
      const path = BASE + (S.idx.spot_ext ? file.replace(/\.json\.gz$/, S.idx.spot_ext) : file);
      try { (S.wk[S.metric] = S.wk[S.metric] || {})[S.variant] = await getGz(path); } catch (e) { $("weeklab").textContent = "could not load the weekly values"; return; }
    }
    const d = wkData(); const w = $("week");
    w.max = d.weeks.length - 1;
    if (S.week == null || S.week > d.weeks.length - 1) S.week = Math.min(d.weeks.indexOf(Math.max(...d.weeks.filter((k) => k <= 105))), d.weeks.length - 1);
    if (S.week < 0) S.week = 0;
    w.value = S.week;
  }
  function weekLabel() {
    if (isLive()) { const k = liveKeys()[S.lt]; return k === "now" ? `now (${fmtHour(S.live.index.nowcast_end)})` : `forecast ${k} (${fmtHour(S.live.forecastKeys[k])})`; }
    const d = wkData(); if (!d || S.week == null) return "";
    return dayName(305 + d.weeks[S.week]).replace(/^(\w+) (\d+)$/, "$1 $2");
  }
  function refresh() { heatGrid = null; if (isLive() || weekly()) $("weeklab").textContent = weekLabel(); syncHex(); computeScale(); syncChips(); draw(); drawLegend(); drawRose(); drawZoneTable(); drawGroups(); drawNamed(); }

  // ---------- spot detail ----------
  const liveSnapKey = () => { const k = liveKeys()[S.lt]; return k === "now" ? "now" : k; };
  function stationSpot(st) {
    const r = S.liveById[`station-${st.id}`];
    return { id: `station-${st.id}`, stationSpot: true, xy: st.xy, lat: st.lat, lon: st.lon, elev: Math.round(r.elev_m), station: st.id, name: st.name };
  }
  // on a phone the details sit under the map: go there for a newly picked spot, not when the time slider moves
  function bringUp(d, s) {
    if (d.dataset.spot === String(s.id)) return;
    d.dataset.spot = s.id;
    if (window.innerWidth <= 860) d.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  async function showSpot(s) {
    if (isLive() && S.liveById[s.id]) return showLiveSpot(s);
    $("rshbox").hidden = true;
    if (s.stationSpot) { $("detail").hidden = true; $("pick").hidden = false; S.sel = null; draw(); return; }
    S.sel = s; draw();
    const d = $("detail"); d.hidden = false; $("pick").hidden = true;
    $("detail-h").textContent = "Spot details";
    $("dwinter").closest("label").hidden = false; resetForecastBox();
    $("spot-title").textContent = spotName(s);
    $("spot-sub").textContent = `${s.lat.toFixed(4)}° N, ${Math.abs(s.lon).toFixed(4)}° W · snowfall scaled to ${stationName(s.station)} (${s.station_km} km away)`;
    drawTerrain(s);
    const data = await spotData(s, S.variant);
    if (S.sel !== s) return;
    if (!data) {
      $("season").textContent = s.named ? "The model run for this named spot is still to come; its terrain is above." : "No model run for this spot.";
      $("snaps").replaceChildren(); $("profile").replaceChildren(); $("profile-sum").textContent = ""; $("season-note").textContent = "";
      return;
    }
    const ws = Object.keys(data.winters);
    if (!S.dwinter || !data.winters[S.dwinter]) S.dwinter = ws[ws.length - 1];
    const sel = $("dwinter"); sel.replaceChildren();
    for (const w of [...ws].reverse()) sel.append(el("option", { value: w, text: w }));
    sel.value = S.dwinter;
    sel.onchange = () => { S.dwinter = sel.value; S.snap = null; showSpot(s); };
    const W = data.winters[S.dwinter];
    const snaps = Object.keys(W.profiles);
    if (!S.snap || !W.profiles[S.snap]) {
      // the profile nearest the map's week (instability view) or 1 March, preferring one that carries instability
      const want = weekly() && wkData() && S.week != null
        ? Date.parse(`${S.dwinter.slice(0, 4)}-11-01T00:00:00Z`) + wkData().weeks[S.week] * 864e5
        : Date.parse(`${+S.dwinter.slice(0, 4) + 1}-03-01T00:00:00Z`);
      const withCcl = snaps.filter((x) => W.ccl && W.ccl[x]);
      const pool = withCcl.length ? withCcl : snaps;
      S.snap = pool.reduce((a, x) => (Math.abs(Date.parse(x + "T00:00:00Z") - want) < Math.abs(Date.parse(a + "T00:00:00Z") - want) ? x : a), pool[0]);
    }
    drawSeason(s, data, W);
    drawSnaps(s, data, W);
    bringUp(d, s);
  }
  function resetForecastBox() {
    $("forecastbox").innerHTML = S.live ? '<h3 style="margin-top:0">Forecast for this spot</h3><p class="small">Pick "This winter" under Winter above to see today\'s modelled snowpack and the forecast at the named places and snow stations.</p>'
      : '<h3 style="margin-top:0">Forecast for this spot <span class="small">(coming)</span></h3><p class="small">The goal is a profile for any spot from today\'s station readings plus the weather forecast, using the same model. This view is not switched on yet.</p>';
  }
  const STATION_NAME = { big_bend: "Big Bend" };  // used, but not drawn on the map
  const stationName = (id) => (S.idx.stations.find((x) => x.id === id) || { name: STATION_NAME[id] || id }).name;
  function drawTerrain(s) {
    const box = $("terrain"); box.replaceChildren();
    const add = (k, v, d) => box.append(el("div", { class: "t" }, el("div", { class: "k", text: k }), el("div", { class: "v", text: v ?? "–" }), el("div", { class: "d", text: d || "" })));
    add("Elevation", `${s.elev.toLocaleString("en-CA")} m`, `weather data square sits at ${s.era5_elev.toLocaleString("en-CA")} m`);
    add("Aspect", `${ASPECT_LONG[s.aspect]} (${s.aspect_deg}°)`, "direction the slope faces");
    add("Slope", s.slope != null ? `${Math.round(s.slope)}°` : null, s.steep === "steep" ? "avalanche terrain steepness" : "gentle");
    add("Winter sun", s.sun_dec != null ? `${s.sun_dec} h on 21 Dec` : null, s.sun_feb != null ? `${s.sun_feb} h on 1 Feb, ${s.sun_mar} h on 21 Mar` : "");
    add("Sun vs flat ground", s.sun_ratio_dec != null ? `${Math.round(s.sun_ratio_dec * 100)}% in December` : null, "sunshine energy on the slope compared with flat open ground");
    add("Wind shelter", s.wind, s.wind_sx != null ? `upwind terrain angle ${s.wind_sx}° for westerly winds (not in the model yet)` : "");
    add("Ground cover", s.cover, s.forest != null ? `${s.forest}% forest, ${s.bare}% rock or bare, ${s.ice}% ice around the spot (not in the model yet)` : "");
    add("Open sky", s.sky != null ? `${Math.round(s.sky * 100)}%` : null, "share of the sky not blocked by terrain");
    add("Ridge or hollow", s.tpi != null ? (s.tpi > 30 ? "on a rise" : s.tpi < -30 ? "in a hollow" : "mid-slope") : null, s.tpi != null ? `${s.tpi > 0 ? "+" : ""}${s.tpi} m against the ground within 500 m` : "");
    const b = s.boost && s.boost[S.variant]; add("Snowfall boost", b != null ? `× ${b}` : null, "reanalysis snowfall scaled up to match station snow depth");
  }

  function drawSeason(s, data, W) {
    const box = $("season"); box.replaceChildren();
    const wd = 640, ht = 300, L = 38, R = 10, T = 10, B = 26;
    const start = new Date(W.start + "T00:00:00Z");
    const y0 = start.getUTCFullYear(); const oct1 = Date.UTC(y0, 9, 1), jul1 = Date.UTC(y0 + 1, 6, 1);
    const dayOf = (iso) => (Date.parse(iso + "T00:00:00Z") - oct1) / 864e5;
    const span = (jul1 - oct1) / 864e5;
    // all winters' depth on the same calendar day, for the grey band
    const byDay = Array.from({ length: Math.ceil(span) }, () => []);
    for (const w of Object.values(data.winters)) {
      if (!w.start) continue; const s0 = Date.parse(w.start + "T00:00:00Z"); const yy = new Date(s0).getUTCFullYear(); const o = (s0 - Date.UTC(yy, 9, 1)) / 864e5;
      w.hs.forEach((v, i) => { const k = Math.round(o + i); if (v != null && k >= 0 && k < byDay.length) byDay[k].push(v); });
    }
    const lo = byDay.map((a) => (a.length >= 5 ? quant(a, 0.1) : null)), hi = byDay.map((a) => (a.length >= 5 ? quant(a, 0.9) : null));
    const ymax = Math.max(50, ...W.hs.filter((v) => v != null), ...hi.filter((v) => v != null)) * 1.08;
    const X = (d) => L + (d / span) * (wd - L - R), Y = (v) => T + (1 - v / ymax) * (ht - T - B);
    const svg = sv("svg", { viewBox: `0 0 ${wd} ${ht}`, role: "img", "aria-label": `Snow depth through winter ${S.dwinter}` });
    // grid + axes
    const tickStep = ymax > 300 ? 100 : ymax > 120 ? 50 : 25;
    for (let v = 0; v <= ymax; v += tickStep) {
      svg.append(sv("line", { x1: L, x2: wd - R, y1: Y(v), y2: Y(v), stroke: "var(--grid)", "stroke-width": 1 }));
      const t = sv("text", { x: L - 5, y: Y(v) + 3.5, "text-anchor": "end" }); t.textContent = v; svg.append(t);
    }
    const yl = sv("text", { x: 2, y: T + 2, "text-anchor": "start" }); yl.textContent = "cm"; svg.append(yl);
    ["Oct", "Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun"].forEach((m, i) => {
      const d = (Date.UTC(y0 + (i >= 3 ? 1 : 0), (9 + i) % 12, 1) - oct1) / 864e5;
      const t = sv("text", { x: X(d) + 3, y: ht - 8 }); t.textContent = m; svg.append(t);
      svg.append(sv("line", { x1: X(d), x2: X(d), y1: ht - B, y2: ht - B + 4, stroke: "var(--axis)" }));
    });
    // band of all winters
    let band = ""; let back = "";
    lo.forEach((v, i) => { if (v != null) band += `${band ? "L" : "M"}${X(i)},${Y(hi[i])}`; });
    for (let i = lo.length - 1; i >= 0; i--) if (lo[i] != null) back += `L${X(i)},${Y(lo[i])}`;
    if (band) svg.append(sv("path", { d: band + back + "Z", fill: "var(--grid)", opacity: 0.9 }));
    // profile columns at snapshot dates, layers to scale
    const cw = 9;
    for (const [day, layers] of Object.entries(W.profiles)) {
      let z = 0; const xd = X(dayOf(day));
      for (const [th, g] of layers) {
        const yTop = Y(z + th), yBot = Y(z); const h = Math.max(g === "MFcr" || g === "IF" ? 1.6 : 0.3, yBot - yTop);
        const r = sv("rect", { x: xd - cw / 2, y: yBot - h, width: cw, height: h, fill: gcol(g) }); svg.append(r); z += th;
      }
      const hit = sv("rect", { x: xd - cw, y: Y(Math.max(z, 5)) - 4, width: cw * 2, height: Y(0) - Y(Math.max(z, 5)) + 4, fill: "transparent", style: "cursor:pointer" });
      hit.addEventListener("pointermove", (e) => showTip(e, `<b>Profile on ${fmtDate(day)}</b><br><span class="tk">click to show it on the right</span>`));
      hit.addEventListener("pointerleave", hideTip);
      hit.addEventListener("click", () => { S.snap = day; drawSnaps(s, data, W); });
      svg.append(hit);
    }
    const line = (hs, startIso) => { let p = ""; const o = dayOf(startIso); hs.forEach((v, i) => { if (v == null) { p += " "; return; } p += `${p && !p.endsWith(" ") ? "L" : "M"}${X(o + i).toFixed(1)},${Y(v).toFixed(1)}`; }); return p.replace(/ +M?/g, "M").replace(/^M?/, "M"); };
    svg.append(sv("path", { d: line(W.hs, W.start), fill: "none", stroke: "var(--text-primary)", "stroke-width": 2 }));
    // hover crosshair
    const cross = sv("line", { y1: T, y2: ht - B, stroke: "var(--text-muted)", "stroke-width": 1, visibility: "hidden" });
    svg.append(cross);
    const ov = sv("rect", { x: L, y: T, width: wd - L - R, height: ht - T - B, fill: "transparent" });
    ov.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect(); const px = (e.clientX - r.left) * wd / r.width; const d = Math.round((px - L) / (wd - L - R) * span);
      const i = d - dayOf(W.start); const v = W.hs[i]; if (v === undefined) { hideTip(); cross.setAttribute("visibility", "hidden"); return; }
      cross.setAttribute("x1", X(d)); cross.setAttribute("x2", X(d)); cross.setAttribute("visibility", "visible");
      const iso = new Date(oct1 + d * 864e5).toISOString().slice(0, 10);
      let h = `<b>${fmtDateY(iso)}</b><br>Snow depth: <span class="tv">${v == null ? "–" : v + " cm"}</span>`;
      if (lo[d] != null) h += `<br><span class="tk">usual range here (middle 80% of winters): ${Math.round(lo[d])}–${Math.round(hi[d])} cm</span>`;
      showTip(e, h);
    });
    ov.addEventListener("pointerleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); });
    svg.insertBefore(ov, svg.querySelector("rect"));
    box.append(svg);
    const leg = el("div", { class: "legend" });
    leg.innerHTML = `<span><span class="line" style="display:inline-block;width:16px;height:2px;background:var(--text-primary);vertical-align:middle"></span> model, ${S.dwinter}</span>`
      + `<span><span class="swatch" style="background:var(--grid)"></span>usual range, middle 80% of ${Object.keys(data.winters).length} winters</span>`;
    box.append(leg);
    const parts = [];
    if (W.peak != null) parts.push(`deepest ${W.peak} cm`);
    if (W.mar15 != null) parts.push(`${W.mar15} cm on 15 March`);
    if (W.crusts != null) parts.push(`${W.crusts} crust${W.crusts === 1 ? "" : "s"} on 1 March`);
    if (W.facet != null) parts.push(`${W.facet}% facets on 1 March`);
    parts.push(W.melt != null ? `melted out ${dayName(W.melt)}` : `run ends ${W.ends ? fmtDate(W.ends) : "in spring"}`);
    $("season-note").textContent = `${S.dwinter}: ${parts.join(", ")}. The small coloured columns are the model's profiles on those days, drawn to scale; click one to see it in detail.`;
  }

  function drawSnaps(s, data, W) {
    const bar = $("snaps"); bar.replaceChildren();
    requestAnimationFrame(() => { const on = bar.querySelector(".on"); if (on) bar.scrollLeft = on.offsetLeft - bar.offsetLeft - bar.clientWidth / 2; });  // one row on a phone
    for (const day of Object.keys(W.profiles)) {
      const b = el("button", { class: `fchip${day === S.snap ? " on" : ""}`, type: "button", text: (W.labels && W.labels[day]) || fmtDate(day) });
      b.onclick = () => { S.snap = day; drawSnaps(s, data, W); };
      bar.append(b);
    }
    const layers = W.profiles[S.snap] || [];
    const total = layers.reduce((a, l) => a + l[0], 0);
    const fac = layers.filter((l) => /^(FC|DH)/.test(l[1])).reduce((a, l) => a + l[0], 0);
    const crusts = layers.filter((l) => l[1] === "MFcr").length;
    const when = (W.labels && W.longLabels[S.snap]) || fmtDateY(S.snap);
    $("profile-sum").innerHTML = total ? `<b>${when}</b>: ${Math.round(total)} cm of snow, ${crusts} crust${crusts === 1 ? "" : "s"}, ${Math.round(100 * fac / total)}% facets and depth hoar.`
      : `<b>${when}</b>: no snow on the ground.`;
    const pm = W.ccl && W.ccl[S.snap];
    if (pm && total) $("profile-sum").innerHTML += ` Weakest layer: SK38-CCL <b>${pm[0].toFixed(2)}</b>${pm[1] != null ? ` at ${pm[1]} cm deep` : ""} (not yet checked).`;
    const box = $("profile"); box.replaceChildren(); $("profile-rel").textContent = "";
    if (!total) return;
    const iso = (W.dates && W.dates[S.snap]) || S.snap;  // ADR-440: past-pit agreement, default setting, December to April
    const rel = S.rel && (W.dates || S.variant === S.rel.variant) ? S.rel : null; const relOn = rel && REL.covers(rel, iso);
    const runs = relOn && W.runs && S.snap === "now" ? W.runs : null;  // ADR-743
    if (relOn) $("profile-rel").textContent = `Past pits would agree with about ${REL.pct(REL.expected(rel, layers, runs) ?? 0)} of this profile. ` + (runs ? "That counts in ten runs on slightly different weather. " : "") + (s.stationSpot ? "" : REL.placeWords(rel, s));
    else if (rel) $("profile-rel").textContent = "No past pits to judge the layers by at this time of year (they run December to April).";
    const top = [...layers].reverse();
    const hoarLines = ((W.rsh && W.rsh[S.snap]) || []).filter((x) => x[1] != null && x[1] >= 1 && x[1] <= total).sort((a, b) => a[1] - b[1]);
    const rowH = 18, wd = hoarLines.length ? 560 : 420, colW = 70, ht = Math.max(220, top.length * rowH + 20);
    const svg = sv("svg", { viewBox: `0 0 ${wd} ${ht}`, role: "img", "aria-label": `Snow profile on ${S.snap}` });
    const Y = (z) => 10 + (1 - z / total) * (ht - 20);
    let z = total;
    top.forEach(([th, g], i) => {
      const y1 = Y(z), y2 = Y(z - th); const h = Math.max(g === "MFcr" || g === "IF" ? 2 : 0.5, y2 - y1);
      const r = sv("rect", { x: 30, y: y1, width: colW, height: h, fill: gcol(g), stroke: "rgba(60,60,60,.55)", "stroke-width": 0.5 });
      r.addEventListener("pointermove", (e) => showTip(e, `<b>${gname(g)}</b><br>${th.toFixed(1)} cm thick, ${(z - th).toFixed(0)}–${z.toFixed(0)} cm above the ground`));
      r.addEventListener("pointerleave", hideTip);
      svg.append(r);
      // label rows evenly spaced, with a leader line to the layer's middle
      const ly = 10 + (i + 0.5) * ((ht - 20) / top.length);
      svg.append(sv("path", { d: `M${30 + colW + 2},${(y1 + y2) / 2} L${30 + colW + 18},${ly}`, stroke: "var(--axis)", fill: "none" }));
      const t = sv("text", { x: 30 + colW + 22, y: ly + 3.5, class: "lab" }); t.textContent = `${th < 1 ? th.toFixed(1) : Math.round(th)} cm  ${gname(g)}`; svg.append(t);
      const ra = relOn ? REL.layer(rel, g, z - th, z, total, runs) : null;
      if (ra) {
        const rt = sv("text", { x: 312, y: ly + 3.5, "text-anchor": "end", class: "relnum" }); rt.textContent = REL.short(ra);
        rt.addEventListener("pointermove", (e) => showTip(e, `<b>${gname(g)}</b><br>${REL.words(ra)}`)); rt.addEventListener("pointerleave", hideTip);
        svg.append(rt);
      }
      const ccl = top[i][2];
      if (ccl != null && i > 0) {
        const bw = 80 * Math.min(1.5, ccl) / 1.5;
        const bar = sv("rect", { x: 320, y: y1, width: Math.max(1.5, bw), height: h, fill: cclColour(ccl), stroke: "#8f8c80", "stroke-width": 0.5 });  // the map's own scale, 0 to 1.5; no cut-off is drawn
        bar.addEventListener("pointermove", (e) => showTip(e, `<b>SK38-CCL ${ccl.toFixed(2)}</b><br>${gname(g)}, ${(z - th).toFixed(0)}–${z.toFixed(0)} cm above the ground<br><span class="tk">Lower means easier for a skier to initiate an avalanche on this layer in the model. Research, not checked</span>`));
        bar.addEventListener("pointerleave", hideTip);
        svg.append(bar);
      }
      z -= th;
    });
    if (relOn) { const h1 = sv("text", { x: 312, y: 8, "text-anchor": "end" }); h1.textContent = "pits agree"; svg.append(h1); }
    if (top.some((l) => l[2] != null)) {
      svg.append(sv("line", { x1: 320, x2: 400, y1: ht - 6, y2: ht - 6, stroke: "var(--axis)" }));
      const th1 = sv("text", { x: 320, y: 8 }); th1.textContent = "SK38-CCL"; svg.append(th1);
    }
    for (let v = 0; v <= total; v += total > 150 ? 50 : total > 60 ? 20 : 10) {
      const t = sv("text", { x: 25, y: Y(v) + 3.5, "text-anchor": "end" }); t.textContent = v; svg.append(t);
    }
    let lastY = -99;
    for (const [name, d] of hoarLines) {  // ADR-341: reported surface hoar, by its date
      const y = Y(total - d); const ty = Math.max(y + 3, lastY + 10); lastY = ty;
      const ln = sv("line", { x1: 22, x2: 30 + colW + 6, y1: y, y2: y, stroke: "#6a1b9a", "stroke-width": 2, "stroke-dasharray": "4 2" });
      const tx = sv("text", { x: 410, y: ty, style: "fill:#6a1b9a" });
      svg.append(sv("path", { d: `M${30 + colW + 6},${y} L404,${ty - 3}`, stroke: "#6a1b9a", "stroke-width": 0.6, "stroke-dasharray": "1 3", fill: "none" }));
      tx.textContent = `${name.replace(/ surface hoar.*/, "")} hoar, ${Math.round(d)} cm`;
      for (const e of [ln, tx]) {
        e.addEventListener("pointermove", (ev) => showTip(ev, `<b>${name}</b><br>${Math.round(d)} cm down: where that day's snow surface lies in this spot's model. The model doesn't keep thin buried surface hoar, so this line comes from the reports.`));
        e.addEventListener("pointerleave", hideTip);
      }
      svg.append(ln, tx);
    }
    box.append(svg);
  }

  // ---------- this winter at a spot ----------
  async function showLiveSpot(s) {
    S.sel = s; draw();
    const rec = S.liveById[s.id]; const d = $("detail"); d.hidden = false; $("pick").hidden = true;
    $("detail-h").textContent = "This winter at this spot";
    $("spot-title").textContent = s.stationSpot ? `${s.name} snow station · ${s.elev.toLocaleString("en-CA")} m` : spotName(s);
    $("spot-sub").textContent = `${s.lat.toFixed(4)}° N, ${Math.abs(s.lon).toFixed(4)}° W · snowfall from forecast weather scaled ×${rec.boost} (fitted on past winters at ${stationName(rec.station)}) · model run to ${fmtHour(rec.nowcast_end)}, forecast issued ${fmtHour(rec.forecast_issue)} to ${fmtHour(rec.forecast_end)} · not yet checked` + (() => { const g = curGroups(); const m = g && g.spot[rec.id]; const gi = m && groupInfo(m[0]); return gi ? ` · snowpack group ${gi.id} of ${g.groups.length} (${gi.name.toLowerCase()}; ${m[1]}% like the group's typical spot)` : ""; })();
    if (s.stationSpot) $("terrain").replaceChildren(el("p", { class: "small", style: "grid-column:1/-1", text: "A flat, open snow station. Its model run uses the same weather and the station's own snowfall boost; the chart compares it with the station's snow depth sensor." }));
    else drawTerrain(s);
    $("dwinter").closest("label").hidden = true;
    const past = s.stationSpot ? null : await spotData(s, S.variant);
    if (S.sel !== s) return;
    // profiles: weekly ones, now, then the forecast steps
    const W = { profiles: {}, ccl: {}, labels: {}, longLabels: {}, dates: {} };
    const now = liveState(rec, "now");
    for (const k of Object.keys(rec.profiles)) {
      if (k === now.t) continue;
      W.profiles[k] = mergeLive(rec.profiles[k]); W.ccl[k] = (rec.ccl || {})[k]; W.dates[k] = k; W.labels[k] = fmtDate(k.slice(0, 10)); W.longLabels[k] = fmtDateY(k.slice(0, 10));
    }
    W.profiles.now = mergeLive(now.layers); W.ccl.now = now.ccl; W.dates.now = now.t; W.labels.now = "Now"; W.longLabels.now = `Now (${fmtHour(now.t)})`;
    W.runs = liveRuns(rec.id, now.t);
    for (const k of Object.keys(rec.forecast || {})) {
      const f = liveState(rec, k); W.profiles[k] = mergeLive(f.layers); W.ccl[k] = f.ccl; W.dates[k] = f.t; W.labels[k] = `Forecast ${k}`; W.longLabels[k] = `Forecast ${k} (${fmtHour(f.t)})`;
    }
    if (S.rsh) {  // reported surface hoar lines in the saved profiles (weekly and now); forecasts use now's depth
      W.rsh = {};
      for (const k of Object.keys(W.profiles)) {
        const key = k === "now" ? now.t : rec.surfaces && rec.surfaces[k] ? k : now.t;
        W.rsh[k] = S.rsh.layers.filter((L) => L.date && (k.length < 10 || k.startsWith("+") || L.date < k.slice(0, 10))).map((L) => [L.name, rshDepthAt(rec, L, key)]);
      }
    }
    if (!S.snap || !W.profiles[S.snap]) S.snap = liveSnapKey();
    drawRshBox(s, rec);
    drawLiveSeason(s, rec, past);
    drawSnaps(s, null, W);
    drawLiveForecast(rec);
    bringUp(d, s);
  }
  function drawLiveSeason(s, rec, past) {
    const box = $("season"); box.replaceChildren();
    const wd = 640, ht = 300, L = 38, R = 10, T = 10, B = 26;
    const days = Object.keys(rec.hs_cm_daily);
    const y0 = +rec.winter.slice(0, 4); const oct1 = Date.UTC(y0, 9, 1);
    const dayOf = (iso) => (Date.parse(`${iso.slice(0, 10)}T${iso.slice(11, 13) || "00"}:00:00Z`) - oct1) / 864e5;
    const fc = Object.values(rec.forecast || {}).filter((f) => f.hs_cm != null);
    const endD = Math.max(dayOf(days[days.length - 1]), ...fc.map((f) => dayOf(f.t)));
    const d0 = Math.min(0, dayOf(days[0])), span = Math.max(endD + 14, 92) - d0;
    // usual range from the past winters at this spot, same calendar day
    const lo = {}, hi = {};
    if (past) {
      const byDay = {};
      for (const w of Object.values(past.winters)) {
        if (!w.start) continue; const s0 = Date.parse(w.start + "T00:00:00Z"); const o = (s0 - Date.UTC(new Date(s0).getUTCFullYear(), 9, 1)) / 864e5;
        w.hs.forEach((v, i) => { const k = Math.round(o + i); if (v != null && k >= d0 && k <= d0 + span) (byDay[k] ||= []).push(v); });
      }
      for (const [k, a] of Object.entries(byDay)) if (a.length >= 5) { lo[k] = quant(a, 0.1); hi[k] = quant(a, 0.9); }
    }
    const obs = rec.hs_obs_cm_daily || {};
    const vals = [...Object.values(rec.hs_cm_daily), ...fc.map((f) => f.hs_cm), ...Object.values(obs), ...Object.values(hi)].filter((v) => v != null);
    const ymax = Math.max(40, ...vals) * 1.1;
    const X = (d) => L + ((d - d0) / span) * (wd - L - R), Y = (v) => T + (1 - v / ymax) * (ht - T - B);
    const svg = sv("svg", { viewBox: `0 0 ${wd} ${ht}`, role: "img", "aria-label": "Snow depth this winter with the forecast" });
    const tickStep = ymax > 300 ? 100 : ymax > 120 ? 50 : ymax > 60 ? 20 : 10;
    for (let v = 0; v <= ymax; v += tickStep) {
      svg.append(sv("line", { x1: L, x2: wd - R, y1: Y(v), y2: Y(v), stroke: "var(--grid)", "stroke-width": 1 }));
      const t = sv("text", { x: L - 5, y: Y(v) + 3.5, "text-anchor": "end" }); t.textContent = v; svg.append(t);
    }
    const yl = sv("text", { x: 2, y: T + 2 }); yl.textContent = "cm"; svg.append(yl);
    for (let m = 0; m < 12; m++) {
      const dd = (Date.UTC(y0, 8 + m, 1) - oct1) / 864e5; if (dd < d0 || dd > d0 + span) continue;
      const t = sv("text", { x: X(dd) + 3, y: ht - 8 }); t.textContent = new Date(Date.UTC(y0, 8 + m, 1)).toLocaleDateString("en-CA", { month: "short", timeZone: "UTC" }); svg.append(t);
      svg.append(sv("line", { x1: X(dd), x2: X(dd), y1: ht - B, y2: ht - B + 4, stroke: "var(--axis)" }));
    }
    const ks = Object.keys(lo).map(Number).sort((a, b) => a - b);
    if (ks.length) svg.append(sv("path", { d: ks.map((k, i) => `${i ? "L" : "M"}${X(k)},${Y(hi[k])}`).join("") + [...ks].reverse().map((k) => `L${X(k)},${Y(lo[k])}`).join("") + "Z", fill: "var(--grid)", opacity: 0.9 }));
    // forecast shading
    const nowD = dayOf(rec.nowcast_end);
    svg.append(sv("rect", { x: X(nowD), y: T, width: Math.max(0, X(endD) - X(nowD)), height: ht - T - B, fill: "#fdd49e", opacity: 0.35 }));
    const nt = sv("text", { x: X(nowD) + 3, y: T + 10 }); nt.textContent = "forecast"; svg.append(nt);
    // sensor (stations), model, forecast
    for (const [k, v] of Object.entries(obs)) if (v != null) svg.append(sv("circle", { cx: X(dayOf(k)), cy: Y(v), r: 2, fill: "var(--series-2)" }));
    let p = ""; for (const k of days) { const v = rec.hs_cm_daily[k]; if (v == null) { p += " "; continue; } p += `${p && !p.endsWith(" ") ? "L" : "M"}${X(dayOf(k)).toFixed(1)},${Y(v).toFixed(1)}`; }
    svg.append(sv("path", { d: p.replace(/ +M?/g, "M").replace(/^M?/, "M"), fill: "none", stroke: "var(--text-primary)", "stroke-width": 2 }));
    const nowS = liveState(rec, "now");
    if (fc.length && nowS.hs != null) svg.append(sv("path", { d: `M${X(nowD)},${Y(nowS.hs)}` + fc.map((f) => `L${X(dayOf(f.t))},${Y(f.hs_cm)}`).join(""), fill: "none", stroke: "var(--text-primary)", "stroke-width": 2, "stroke-dasharray": "5 3" }));
    for (const f of fc) svg.append(sv("circle", { cx: X(dayOf(f.t)), cy: Y(f.hs_cm), r: 3, fill: "var(--surface, #fff)", stroke: "var(--text-primary)", "stroke-width": 1.5 }));
    // hover
    const cross = sv("line", { y1: T, y2: ht - B, stroke: "var(--text-muted)", "stroke-width": 1, visibility: "hidden" }); svg.append(cross);
    const ov = sv("rect", { x: L, y: T, width: wd - L - R, height: ht - T - B, fill: "transparent" });
    ov.addEventListener("pointermove", (e) => {
      const r = svg.getBoundingClientRect(); const dd = Math.round(d0 + ((e.clientX - r.left) * wd / r.width - L) / (wd - L - R) * span);
      const iso = new Date(oct1 + dd * 864e5).toISOString().slice(0, 10);
      const v = rec.hs_cm_daily[iso]; const f = fc.find((x) => x.t.slice(0, 10) === iso);
      if (v == null && !f && lo[dd] == null) { hideTip(); cross.setAttribute("visibility", "hidden"); return; }
      cross.setAttribute("x1", X(dd)); cross.setAttribute("x2", X(dd)); cross.setAttribute("visibility", "visible");
      let h = `<b>${fmtDateY(iso)}</b>`;
      if (v != null) h += `<br>Model snow depth: <span class="tv">${Math.round(v)} cm</span>`;
      if (f) h += `<br>Forecast (${fmtHour(f.t)}): <span class="tv">${Math.round(f.hs_cm)} cm</span>`;
      if (obs[iso] != null) h += `<br>Station sensor: <span class="tv">${Math.round(obs[iso])} cm</span>`;
      if (lo[dd] != null) h += `<br><span class="tk">usual range in past winters here: ${Math.round(lo[dd])}–${Math.round(hi[dd])} cm</span>`;
      showTip(e, h);
    });
    ov.addEventListener("pointerleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); });
    svg.insertBefore(ov, cross);
    box.append(svg);
    const leg = el("div", { class: "legend" });
    leg.innerHTML = `<span><span style="display:inline-block;width:16px;height:2px;background:var(--text-primary);vertical-align:middle"></span> model, ${rec.winter}</span>`
      + `<span><span style="display:inline-block;width:16px;border-top:2px dashed var(--text-primary);vertical-align:middle"></span> forecast</span>`
      + (Object.keys(obs).length ? `<span><span class="swatch" style="background:var(--series-2);border-radius:50%"></span>station sensor</span>` : "")
      + (ks.length ? `<span><span class="swatch" style="background:var(--grid)"></span>usual range, middle 80% of past winters at this spot</span>` : "");
    box.append(leg);
    const last = fc[fc.length - 1];
    $("season-note").textContent = `Now ${nowS.hs != null ? Math.round(nowS.hs) + " cm" : "–"}${last ? `; forecast ${Math.round(last.hs_cm)} cm by ${fmtHour(last.t)}` : ""}. Weather: ${(S.live.index.weather || "forecast model").replace(/ \(ADR-\d+\)/g, "")}. Not yet checked.`.replace(/\.\. /g, ". ");
  }
  function drawLiveForecast(rec) {
    const box = $("forecastbox"); box.replaceChildren(el("h3", { style: "margin-top:0", text: "Forecast for this spot (not yet checked)" }));
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "When" }), el("th", { class: "n", text: "Snow depth" }), el("th", { class: "n", text: "Change" }), el("th", { class: "n", text: "Weakest layer (SK38-CCL)" })));
    const n = liveState(rec, "now");
    for (const k of liveKeys()) {
      const st = liveState(rec, k); if (!st) continue;
      const ch = k === "now" || st.hs == null || n.hs == null ? "" : `${st.hs - n.hs >= 0 ? "+" : ""}${Math.round(st.hs - n.hs)} cm`;
      t.append(el("tr", {}, el("td", { text: k === "now" ? `Now (${fmtHour(st.t)})` : `${k} (${fmtHour(st.t)})` }), el("td", { class: "n", text: st.hs != null ? `${Math.round(st.hs)} cm` : "–" }),
        el("td", { class: "n", text: ch }), el("td", { class: "n", text: st.ccl ? `${st.ccl[0].toFixed(2)} at ${Math.round(st.ccl[1])} cm deep` : "–" })));
    }
    box.append(t, el("p", { class: "small", text: "From the forecast weather run through the same model. SK38-CCL is a research reading with no cut-off: lower means it would be easier for a skier to initiate an avalanche on that layer in the model. It is not checked on these slopes. Decision support only, not an avalanche forecast." }));
    const more = document.createElement("a"); more.href = "sk38.html?spot=" + encodeURIComponent(rec.id); more.textContent = "See this reading day by day through the season, layer by layer";  // ADR-1025
    const mp = el("p", { class: "small" }); mp.append(more); box.append(mp);
  }
  function drawGrains() {
    const g = $("grains"); g.replaceChildren(el("span", { text: "Layer colours (as on the AWSOME dashboards):" }));
    for (const k of ["PP", "DF", "RG", "FC", "DH", "MF", "MFcr", "SH"]) {
      const s = el("span"); s.innerHTML = `<span class="swatch" style="background:${GRAIN[k][0]}"></span>${GRAIN[k][1]}`; g.append(s);
    }
  }

  function trace() {
    const i = S.idx; const v = Object.entries(i.variants).map(([k, x]) => `${x.name}: ${x.runs.toLocaleString("en-CA")} runs (${x.archive}, sha256 ${x.sha256.slice(0, 12)}…)`).join("; ");
    $("trace").textContent = `${i.spots.length} spots × ${i.winters.length} winters (${i.winters[0]} to ${i.winters[i.winters.length - 1]}). ${v}. Runs from ${i.source || "the region work"}. Model settings file sha256 ${i.model_config_sha256 ? i.model_config_sha256.slice(0, 12) + "…" : "not recorded"}; spot list sha256 ${i.columns_sha256.slice(0, 12)}…. ${i.named_sha256 ? `Named spots sha256 ${i.named_sha256.slice(0, 12)}…. ` : ""}Built ${i.built_utc.replace("T", " ").replace("Z", " UTC")}.` + (S.live ? ` This winter: ${S.live.spots.length} named places and stations, model ${S.live.index.model ? S.live.index.model.name + " (genome sha256 " + String(S.live.index.model.genome_hash).slice(0, 12) + "…)" : ""}, weather ${S.live.index.weather || "–"}, built ${String(S.live.index.built_utc).slice(0, 16).replace("T", " ")} UTC, from the daily run.` : "");
  }

  function drawReliability() {
    // ADR-440: how the map did at past pits, by height away from the plots and by layer type
    const box = $("relbox"); if (!S.rel) { box.hidden = true; return; }
    box.hidden = false; const T = S.rel; const n = (v) => REL.pct(v);
    $("rel-intro").textContent = `At ${T.pits} Parks field pits from ${T.seasons.length} past winters (December to April), the map drew the right layer type on ${n(T.match)} of the depth, and on ${n(T.match_away)} at the ${T.pits_away} pits away from the study plots.`;
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "Pits away from the plots" }), el("th", { class: "n", text: "Pits" }), el("th", { class: "n", text: "Right layer type" }), el("th", { class: "n", text: "Likely range" }), el("th", { class: "n", text: "Typical depth miss" })));
    for (const h of T.by_height) t.append(el("tr", {}, el("td", { text: h.name.replace(/^./, (c) => c.toUpperCase()) }), el("td", { class: "n", text: h.pits }), el("td", { class: "n", text: n(h.match) }), el("td", { class: "n", text: `${n(h.range[0])} to ${n(h.range[1])}` }), el("td", { class: "n", text: `${h.depth_miss} cm` })));
    $("rel-heights").replaceChildren(t);
  }
  async function main() {
    try {
      S.idx = await getJSON(BASE + "index.json");
    } catch (e) { $("label").textContent = "Could not load the map data: " + e.message; return; }
    $("label").textContent = S.idx.label;
    try {
      const li = await getJSON(BASE + "live/index.json"); if (!li.spots || !li.nowcast_end) throw new Error("no live spots");
      const ls = await getGz(BASE + "live/spots" + (S.idx.spot_ext ? S.idx.spot_ext : ".json.gz"));  // live/spots.json.gz
      const recs = Array.isArray(ls) ? ls : ls.spots || Object.values(ls);
      const fk = {}; for (const r of recs) for (const [k, f] of Object.entries(r.forecast || {})) if (!fk[k] || f.t > fk[k]) fk[k] = f.t;
      const order = Object.keys(fk).sort((a, b) => parseInt(a.slice(1), 10) - parseInt(b.slice(1), 10)); const fko = {}; for (const k of order) fko[k] = fk[k];
      S.live = { index: li, spots: recs, forecastKeys: fko };
      try { const g = await getJSON(BASE + "live/groups.json"); if (g && g.times && g.times.now) S.live.groups = g; } catch (e) { /* groups are optional (ADR-365) */ }
      for (const r of recs) S.liveById[r.id] = r;
      $("live-label").textContent = li.label; $("live-label").hidden = false;
      try {  // ADR-341: reported surface hoar layers (optional file)
        S.rsh = await getJSON(BASE + "live/reported_hoar.json");
        S.rsh.layers.forEach((L, i) => { L.name = String(L.name); LIVE_METRICS[`rsh${i}`] = { name: `${L.name}: depth now`, unit: "cm", fmt: (v) => (L.date ? `${Math.round(v)} cm down` : "on the surface") }; });
      } catch (e) { S.rsh = null; }
    } catch (e) { S.live = null; }
    try { S.rel = REL ? await getJSON(BASE + "reliability.json") : null; } catch (e) { S.rel = null; }
    try { if (HEX && S.live) HEX.accept(await getJSON("research-data/start-zones/hexagons.json")); } catch (e) { /* optional layer (ADR-1027) */ }
    try {  // ADR-743: optional files
      const [u, f] = S.live && S.rel ? await Promise.all([getJSON(BASE + "live/unsure.json"), getJSON(BASE + "weather_copies.json")]) : [null, null];
      if (u && f && u.run_id === S.live.index.run_id) { S.unsure = u; S.unsureFit = f; }
    } catch (e) { S.unsure = null; }
    setupControls(); drawReliability(); drawGrains(); trace(); resetForecastBox(); await ensureInstab(); computeScale(); setupMap(); refresh();
  }
  main();
})();
