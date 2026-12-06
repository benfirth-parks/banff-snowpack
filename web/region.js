// Regional snowpack map (ADR-197): research preview, not yet checked. Reads research-data/region/ written by
// scripts/build_region_map.py. No build step; plain DOM and SVG.
"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const BASE = "research-data/region/";
  const SVGNS = "http://www.w3.org/2000/svg";
  const GRAIN = {
    PP: ["#00ff00", "New snow"], PPgp: ["#808080", "Graupel"], DF: ["#228b22", "Broken new snow"],
    RG: ["#ffb6c1", "Rounded grains"], FC: ["#add8e6", "Facets"], FCxr: ["#6495ed", "Rounding facets"],
    DH: ["#0000ff", "Depth hoar"], SH: ["#ff00ff", "Surface hoar"], MF: ["#ff0000", "Wet or melt grains"],
    MFcr: ["#8b0000", "Melt-freeze crust"], IF: ["#00ffff", "Ice layer"],
  };
  const gcol = (g) => (GRAIN[g] || GRAIN[String(g).slice(0, 2)] || ["#c3c2b7"])[0];
  const gname = (g) => (GRAIN[g] || GRAIN[String(g).slice(0, 2)] || [null, g])[1];
  const METRICS = {
    mar15: { name: "Snow depth on 15 March", unit: "cm", fmt: (v) => `${Math.round(v)} cm` },
    peak: { name: "Deepest snow of the winter", unit: "cm", fmt: (v) => `${Math.round(v)} cm` },
    crusts: { name: "Crusts in the snowpack on 1 March", unit: "", fmt: (v) => `${v.toFixed(1).replace(/\.0$/, "")}` },
    facet: { name: "Share of facets and depth hoar on 1 March", unit: "%", fmt: (v) => `${Math.round(v)}%` },
    melt: { name: "Melt-out date (2014-15 on)", unit: "", fmt: (v) => dayName(v) },
    instab: { name: "Instability: most unstable layer (not yet checked)", unit: "%", fmt: (v) => `${Math.round(v)}%`, weekly: true },
  };
  const RAMP_HOT = ["#fff4d6", "#fdd49e", "#fc9d5a", "#ef6a32", "#c8371e", "#8a1c0e"];
  const RAMP = ["#e6f0fb", "#bcd5f3", "#88b4e8", "#5690d6", "#2f6bba", "#1a4785"];
  const ASPECT_LONG = { N: "north", NE: "northeast", E: "east", SE: "southeast", S: "south", SW: "southwest", W: "west", NW: "northwest" };
  const STEEP = { gentle: "Gentle (5-20°)", steep: "Steep (30-40°)" };
  const tip = $("tooltip");

  const S = { idx: null, variant: null, winter: "avg", metric: "mar15", f: { zone: new Set(), z_band: new Set(), aspect: new Set(), steep: new Set() },
    sel: null, dwinter: null, snap: null, chunks: {}, view: null, compare: false, layer: "both", week: null, instab: {}, heat: false };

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
    if (metric === "instab") {
      const d = S.instab[variant]; if (!d || d.then || S.week == null) return null;
      const per = d.spots[spot.id]; if (!per) return null;
      if (winter === "avg") return mean(Object.values(per).map((r) => r[S.week]));
      return per[winter] ? per[winter][S.week] : null;
    }
    const k = S.idx.season_keys.indexOf(metric);
    const per = (spot.season[variant] || {});
    if (winter === "avg") return mean(Object.values(per).map((r) => r[k]));
    const r = per[winter]; return r ? r[k] : null;
  }
  const passes = (s, skip) => {
    if (s.named) return S.layer !== "sample" && (!S.f.aspect.size || S.f.aspect.has(s.aspect));
    return S.layer !== "named" && Object.entries(S.f).every(([k, set]) => k === skip || !set.size || set.has(s[k]));
  };

  let scale = { lo: 0, hi: 1 };
  function computeScale() {
    if (S.metric === "instab") { scale = { lo: 0, hi: 100 }; return; }
    const vals = S.idx.spots.filter(sample).map((s) => value(s)).filter((v) => v != null);
    scale = { lo: quant(vals, 0.05) ?? 0, hi: quant(vals, 0.95) ?? 1 };
    if (scale.hi <= scale.lo) scale.hi = scale.lo + 1;
  }
  function colour(v) {
    if (v == null) return "#9a9a94";
    const R = S.metric === "instab" ? RAMP_HOT : RAMP;
    const t = Math.max(0, Math.min(1, (v - scale.lo) / (scale.hi - scale.lo))) * (R.length - 1);
    const i = Math.min(Math.floor(t), R.length - 2); const f = t - i;
    const a = R[i].match(/\w\w/g).map((h) => parseInt(h, 16)); const b = R[i + 1].match(/\w\w/g).map((h) => parseInt(h, 16));
    return `rgb(${a.map((x, j) => Math.round(x + (b[j] - x) * f)).join(",")})`;
  }

  // ---------- controls ----------
  function setupControls() {
    const vs = $("variant");
    for (const [k, v] of Object.entries(S.idx.variants)) vs.append(el("option", { value: k, text: v.name }));
    S.variant = S.idx.default_variant || Object.keys(S.idx.variants)[0]; vs.value = S.variant;
    vs.onchange = async () => { S.variant = vs.value; await ensureInstab(); refresh(); if (S.sel) showSpot(S.sel); };
    const ws = $("winter");
    ws.append(el("option", { value: "avg", text: `Average of ${S.idx.winters.length} winters` }));
    for (const w of [...S.idx.winters].reverse()) ws.append(el("option", { value: w, text: w }));
    ws.onchange = () => { S.winter = ws.value; refresh(); if (S.sel && S.winter !== "avg") { S.dwinter = S.winter; showSpot(S.sel); } };
    const ms = $("metric");
    for (const [k, m] of Object.entries(METRICS)) if (k !== "instab" || Object.keys(S.idx.instability || {}).length) ms.append(el("option", { value: k, text: m.name }));
    ms.value = S.metric; ms.onchange = async () => { S.metric = ms.value; await ensureInstab(); refresh(); };
    $("week").oninput = () => { S.week = +$("week").value; refresh(); };
    $("heat").onchange = () => { S.heat = $("heat").checked; heatGrid = null; draw(); };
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
    let drag = null;
    box.addEventListener("pointerdown", (e) => { if (e.target.closest("button") || e.target.classList.contains("spot")) return; drag = { x: e.clientX, y: e.clientY, mx: M.x, my: M.y }; box.classList.add("drag"); box.setPointerCapture(e.pointerId); });
    box.addEventListener("pointermove", (e) => { if (!drag) return; M.x = drag.mx + e.clientX - drag.x; M.y = drag.my + e.clientY - drag.y; draw(); });
    const end = () => { drag = null; box.classList.remove("drag"); };
    box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
    $("zin").onclick = () => zoomAt(1.4, box.clientWidth / 2, box.clientHeight / 2);
    $("zout").onclick = () => zoomAt(1 / 1.4, box.clientWidth / 2, box.clientHeight / 2);
    $("zfit").onclick = fit;
    window.addEventListener("resize", () => draw());
    fit();
  }
  let heatGrid = null;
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
    if (S.heat) {
      heatGrid = heatGrid || computeHeat();
      hctx.imageSmoothingEnabled = true; hctx.drawImage(heatGrid, M.x, M.y, M.w * M.s, M.h * M.s);
    }
    const svg = $("mapsvg"); svg.replaceChildren();
    const P = (xy) => [M.x + xy[0] * M.w * M.s, M.y + xy[1] * M.h * M.s];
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
      if (!s.xy) continue; const [x, y] = P(s.xy); const v = value(s); const on = passes(s);
      const rr = s === S.sel ? rad + 2 : rad;
      const cls = `spot${s.named ? " named" : ""}${on ? "" : " dim"}${s === S.sel ? " sel" : ""}`;
      const c = !s.named ? sv("circle", { cx: x, cy: y, r: rr, fill: colour(v), class: cls })
        : s.named.kind === "hwy" ? sv("path", { d: `M${x},${y - rr * 1.35}L${x + rr * 1.2},${y + rr * 0.8}L${x - rr * 1.2},${y + rr * 0.8}Z`, fill: colour(v), class: cls })
          : sv("path", { d: `M${x},${y - rr * 1.3}L${x + rr * 1.1},${y}L${x},${y + rr * 1.3}L${x - rr * 1.1},${y}Z`, fill: colour(v), class: cls });
      c.addEventListener("pointermove", (e) => showTip(e, `<b>${spotName(s)}</b><br>${METRICS[S.metric].name}: <span class="tv">${v == null ? "no value" : METRICS[S.metric].fmt(v)}</span><br><span class="tk">${s.named ? KIND[s.named.kind] + ", " : ""}click for the profile and season</span>`));
      c.addEventListener("pointerleave", hideTip);
      c.addEventListener("click", () => { S.dwinter = S.winter === "avg" ? null : S.winter; showSpot(s); });
      svg.append(c);
    }
    for (const p of S.idx.places) {
      if (!p.xy) continue; const [x, y] = P(p.xy);
      if (p.plot) svg.append(sv("circle", { cx: x, cy: y, r: 3, fill: "#184f95" }));
      else svg.append(sv("circle", { cx: x, cy: y, r: 2.5, fill: "#333" }));
      const t = sv("text", { x: x + 6, y: y + 4, class: p.plot ? "plot" : "" }); t.textContent = p.name; svg.append(t);
    }
    for (const st of S.idx.stations) {
      if (!st.xy) continue; const [x, y] = P(st.xy);
      const r = sv("rect", { x: x - 4, y: y - 4, width: 8, height: 8, fill: "#fff", stroke: "#333", "stroke-width": 1.5 });
      r.addEventListener("pointermove", (e) => showTip(e, `<b>${st.name}</b><br><span class="tk">snow station</span>`)); r.addEventListener("pointerleave", hideTip);
      svg.append(r);
    }
  }
  function drawLegend() {
    const m = METRICS[S.metric]; const lg = $("legend"); lg.replaceChildren();
    const ramp = el("span", { class: "ramp" }); ramp.style.background = `linear-gradient(90deg, ${RAMP.join(",")})`;
    ramp.style.background = `linear-gradient(90deg, ${(S.metric === "instab" ? RAMP_HOT : RAMP).join(",")})`;
    lg.append(el("span", { text: m.name + ":" }), el("span", { text: m.fmt(scale.lo) }), ramp, el("span", { text: m.fmt(scale.hi) }));
    const na = el("span"); na.innerHTML = '<span class="swatch" style="background:#9a9a94"></span>no value';
    lg.append(na);
    if (S.metric === "instab") lg.append(el("span", { text: `· ${weekLabel()}; 77% and up = likely unstable in the Swiss study; not yet checked here` }));
    if (S.metric === "melt") lg.append(el("span", { text: "· melt-out by aspect is not reliable yet: sunny and shady slopes come out only about 10 days apart in the model" }));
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
        const ss = S.idx.spots.filter((s) => sample(s) && s.aspect === a && s.z_band === b && passes(s, "aspect") && passes(s, "z_band"));
        const v = mean(ss.map((s) => value(s)));
        const pt = (r, t) => `${c + r * Math.cos(t)},${c + r * Math.sin(t)}`;
        const d = `M${pt(ri, a0)} L${pt(ro, a0)} A${ro},${ro} 0 0 1 ${pt(ro, a1)} L${pt(ri, a1)} A${ri},${ri} 0 0 0 ${pt(ri, a0)} Z`;
        const on = S.f.aspect.has(a) && S.f.z_band.has(b);
        const p = sv("path", { d, fill: colour(v), class: on ? "on" : "" });
        p.addEventListener("pointermove", (e) => showTip(e, `<b>${ASPECT_LONG[a]}-facing, ${b.replace("-", "–")} m</b><br>${METRICS[S.metric].name}: <span class="tv">${v == null ? "no value" : METRICS[S.metric].fmt(v)}</span><br><span class="tk">${ss.length} spots</span>`));
        p.addEventListener("pointerleave", hideTip);
        p.addEventListener("click", () => {
          if (on) { S.f.aspect.clear(); S.f.z_band.clear(); } else { S.f.aspect = new Set([a]); S.f.z_band = new Set([b]); }
          refresh();
        });
        svg.append(p);
        if (v != null && step > 16) {
          const tm = (a0 + a1) / 2, rm = (ri + ro) / 2;
          const t = sv("text", { x: c + rm * Math.cos(tm), y: c + rm * Math.sin(tm) + 3.5, "text-anchor": "middle", class: "v" });
          t.textContent = S.metric === "melt" ? dayName(v).replace(/ /, " ") : METRICS[S.metric].fmt(v).replace(" cm", "");
          if (lum(colour(v)) < 0.45) t.setAttribute("style", "fill:#fff");
          svg.append(t);
        }
      });
      const tl = (c - 14);
      const t = sv("text", { x: c + tl * Math.cos((i * 45 - 90) * Math.PI / 180), y: c + tl * Math.sin((i * 45 - 90) * Math.PI / 180) + 4, "text-anchor": "middle" });
      t.textContent = a; svg.append(t);
    });
    box.append(svg);
    $("rose-sub").textContent = `(${METRICS[S.metric].name.toLowerCase()}${S.metric === "mar15" || S.metric === "peak" ? ", cm" : ""})`;
  }
  function lum(rgb) { const m = rgb.match(/\d+/g); if (!m) return 1; const [r, g, b] = m.map(Number); return (0.299 * r + 0.587 * g + 0.114 * b) / 255; }
  function drawZoneTable() {
    const t = el("table"); const head = el("tr", {}, el("th", { text: "Height" }));
    const zones = Object.keys(S.idx.zones);
    for (const z of zones) head.append(el("th", { class: "n", text: S.idx.zones[z].replace(/ \(.*/, "") }));
    t.append(head);
    for (const b of [...S.idx.z_bands].reverse()) {
      const tr = el("tr", {}, el("td", { text: `${b.replace("-", "–")} m` }));
      for (const z of zones) {
        const ss = S.idx.spots.filter((s) => sample(s) && s.zone === z && s.z_band === b && passes(s, "zone") && passes(s, "z_band"));
        const v = mean(ss.map((s) => value(s)));
        tr.append(el("td", { class: "n", text: v == null ? "–" : METRICS[S.metric].fmt(v) }));
      }
      t.append(tr);
    }
    const box = $("zonetable"); box.replaceChildren(t, el("p", { class: "small", text: `${METRICS[S.metric].name}, ${S.winter === "avg" ? "average of all winters" : S.winter}, averaged over the spots that match the aspect and steepness filters.` }));
  }
  function drawNamed() {
    const box = $("named"); if (!box) return;
    const named = S.idx.spots.filter((s) => s.named);
    $("named-card").hidden = !named.length;
    if (!named.length) return;
    const groups = {};
    for (const s of named) (groups[`${s.named.kind}|${s.named.name}`] ||= []).push(s);
    const t = el("table"); t.append(el("tr", {}, el("th", { text: "Place" }), el("th", { text: "Park" }), el("th", { text: "Type" }), el("th", { class: "n", text: METRICS[S.metric].name })));
    const rows = Object.values(groups).sort((a, b) => a[0].named.kind.localeCompare(b[0].named.kind) || a[0].named.park.localeCompare(b[0].named.park) || a[0].named.name.localeCompare(b[0].named.name));
    for (const g of rows) {
      const v = mean(g.map((s) => value(s)));
      const a = el("a", { href: "#detail", text: g[0].named.name });
      a.onclick = (e) => { e.preventDefault(); focusOn(g[0]); S.dwinter = S.winter === "avg" ? null : S.winter; showSpot(g[0]); };
      const tr = el("tr", {}, el("td"), el("td", { text: g[0].named.park }), el("td", { text: g[0].named.kind === "hwy" ? "highway path" : "touring" }),
        el("td", { class: "n", text: v == null ? "run to come" : METRICS[S.metric].fmt(v) }));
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
    const file = (S.idx.instability || {})[S.variant];
    if (S.metric !== "instab") { wrap.hidden = true; return; }
    wrap.hidden = false;
    if (!file) { $("weeklab").textContent = "no instability for this model setting"; return; }
    if (!S.instab[S.variant]) {
      const path = BASE + (S.idx.spot_ext ? file.replace(/\.json\.gz$/, S.idx.spot_ext) : file);
      try { S.instab[S.variant] = await getGz(path); } catch (e) { $("weeklab").textContent = "could not load instability"; return; }
    }
    const d = S.instab[S.variant]; const w = $("week");
    w.max = d.weeks.length - 1;
    if (S.week == null || S.week > d.weeks.length - 1) S.week = Math.min(d.weeks.indexOf(Math.max(...d.weeks.filter((k) => k <= 105))), d.weeks.length - 1);
    if (S.week < 0) S.week = 0;
    w.value = S.week;
  }
  function weekLabel() {
    const d = S.instab[S.variant]; if (!d || S.week == null) return "";
    return dayName(305 + d.weeks[S.week]).replace(/^(\w+) (\d+)$/, "$1 $2");
  }
  function refresh() { heatGrid = null; if (S.metric === "instab") $("weeklab").textContent = weekLabel(); computeScale(); syncChips(); draw(); drawLegend(); drawRose(); drawZoneTable(); drawNamed(); }

  // ---------- spot detail ----------
  async function showSpot(s) {
    S.sel = s; draw();
    const d = $("detail"); d.hidden = false;
    $("detail-h").textContent = "Spot details";
    $("spot-title").textContent = spotName(s);
    $("spot-sub").textContent = `${s.lat.toFixed(4)}° N, ${Math.abs(s.lon).toFixed(4)}° W · snowfall scaled to ${stationName(s.station)} (${s.station_km} km away) · model setting: ${S.idx.variants[S.variant].name}`;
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
    $("compare").checked = S.compare;
    $("compare").onchange = () => { S.compare = $("compare").checked; showSpot(s); };
    let others = [];
    if (S.compare) {
      others = await Promise.all(Object.keys(S.idx.variants).filter((v) => v !== S.variant).map(async (v) => [v, await spotData(s, v)])).then((r) => r.filter(([, d]) => d));
      if (S.sel !== s) return;
    }
    const W = data.winters[S.dwinter];
    const snaps = Object.keys(W.profiles);
    if (!S.snap || !W.profiles[S.snap]) {
      // the profile nearest the map's week (instability view) or 1 March, preferring one that carries instability
      const want = S.metric === "instab" && S.instab[S.variant] && S.week != null
        ? Date.parse(`${S.dwinter.slice(0, 4)}-11-01T00:00:00Z`) + S.instab[S.variant].weeks[S.week] * 864e5
        : Date.parse(`${+S.dwinter.slice(0, 4) + 1}-03-01T00:00:00Z`);
      const withPu = snaps.filter((x) => W.pmax && W.pmax[x]);
      const pool = withPu.length ? withPu : snaps;
      S.snap = pool.reduce((a, x) => (Math.abs(Date.parse(x + "T00:00:00Z") - want) < Math.abs(Date.parse(a + "T00:00:00Z") - want) ? x : a), pool[0]);
    }
    drawSeason(s, data, W, others);
    drawSnaps(s, data, W);
    if (!d.dataset.scrolled) { d.dataset.scrolled = "1"; d.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }
  const stationName = (id) => (S.idx.stations.find((x) => x.id === id) || { name: id }).name;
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

  function drawSeason(s, data, W, others) {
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
    const ymax = Math.max(50, ...W.hs.filter((v) => v != null), ...hi.filter((v) => v != null), ...others.flatMap(([, d]) => (d && d.winters[S.dwinter] ? d.winters[S.dwinter].hs : []).filter((v) => v != null))) * 1.08;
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
    // other model settings (dashed), then this one
    const line = (hs, startIso) => { let p = ""; const o = dayOf(startIso); hs.forEach((v, i) => { if (v == null) { p += " "; return; } p += `${p && !p.endsWith(" ") ? "L" : "M"}${X(o + i).toFixed(1)},${Y(v).toFixed(1)}`; }); return p.replace(/ +M?/g, "M").replace(/^M?/, "M"); };
    const dash = ["5 3", "2 3", "8 3"]; const oc = ["var(--series-2)", "var(--series-4)", "var(--series-3)"];
    others.forEach(([v, d], i) => { const w = d && d.winters[S.dwinter]; if (w) svg.append(sv("path", { d: line(w.hs, w.start), fill: "none", stroke: oc[i % 3], "stroke-width": 1.6, "stroke-dasharray": dash[i % 3] })); });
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
      for (const [vv, dd] of others) { const w = dd && dd.winters[S.dwinter]; if (w) { const x = w.hs[d - dayOf(w.start)]; h += `<br><span class="tk">${S.idx.variants[vv].name}:</span> ${x == null ? "–" : x + " cm"}`; } }
      if (lo[d] != null) h += `<br><span class="tk">usual range here (middle 80% of winters): ${Math.round(lo[d])}–${Math.round(hi[d])} cm</span>`;
      showTip(e, h);
    });
    ov.addEventListener("pointerleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); });
    svg.insertBefore(ov, svg.querySelector("rect"));
    box.append(svg);
    const leg = el("div", { class: "legend" });
    leg.innerHTML = `<span><span class="line" style="display:inline-block;width:16px;height:2px;background:var(--text-primary);vertical-align:middle"></span> ${S.idx.variants[S.variant].name}, ${S.dwinter}</span>`
      + others.map(([v], i) => `<span><span style="display:inline-block;width:16px;border-top:2px dashed ${oc[i % 3]};vertical-align:middle"></span> ${S.idx.variants[v].name}</span>`).join("")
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
    for (const day of Object.keys(W.profiles)) {
      const b = el("button", { class: `fchip${day === S.snap ? " on" : ""}`, type: "button", text: fmtDate(day) });
      b.onclick = () => { S.snap = day; drawSnaps(s, data, W); };
      bar.append(b);
    }
    const layers = W.profiles[S.snap] || [];
    const total = layers.reduce((a, l) => a + l[0], 0);
    const fac = layers.filter((l) => /^(FC|DH)/.test(l[1])).reduce((a, l) => a + l[0], 0);
    const crusts = layers.filter((l) => l[1] === "MFcr").length;
    $("profile-sum").innerHTML = total ? `<b>${fmtDateY(S.snap)}</b>: ${Math.round(total)} cm of snow, ${crusts} crust${crusts === 1 ? "" : "s"}, ${Math.round(100 * fac / total)}% facets and depth hoar.`
      : `<b>${fmtDateY(S.snap)}</b>: no snow on the ground.`;
    const pm = W.pmax && W.pmax[S.snap];
    if (pm && total) $("profile-sum").innerHTML += ` Most unstable layer: <b>${Math.round(pm[0] * 100)}%</b>${pm[1] != null ? ` at ${pm[1]} cm deep` : ""} (not yet checked).`;
    const box = $("profile"); box.replaceChildren();
    if (!total) return;
    const top = [...layers].reverse();
    const rowH = 18, wd = 420, colW = 70, ht = Math.max(220, top.length * rowH + 20);
    const svg = sv("svg", { viewBox: `0 0 ${wd} ${ht}`, role: "img", "aria-label": `Snow profile on ${S.snap}` });
    const Y = (z) => 10 + (1 - z / total) * (ht - 20);
    let z = total;
    top.forEach(([th, g], i) => {
      const y1 = Y(z), y2 = Y(z - th); const h = Math.max(g === "MFcr" || g === "IF" ? 2 : 0.5, y2 - y1);
      const r = sv("rect", { x: 30, y: y1, width: colW, height: h, fill: gcol(g) });
      r.addEventListener("pointermove", (e) => showTip(e, `<b>${gname(g)}</b><br>${th.toFixed(1)} cm thick, ${(z - th).toFixed(0)}–${z.toFixed(0)} cm above the ground`));
      r.addEventListener("pointerleave", hideTip);
      svg.append(r);
      // label rows evenly spaced, with a leader line to the layer's middle
      const ly = 10 + (i + 0.5) * ((ht - 20) / top.length);
      svg.append(sv("path", { d: `M${30 + colW + 2},${(y1 + y2) / 2} L${30 + colW + 18},${ly}`, stroke: "var(--axis)", fill: "none" }));
      const t = sv("text", { x: 30 + colW + 22, y: ly + 3.5, class: "lab" }); t.textContent = `${th < 1 ? th.toFixed(1) : Math.round(th)} cm  ${gname(g)}`; svg.append(t);
      const pu = top[i][2];
      if (pu != null && i > 0) {
        const bw = 80 * Math.min(1, pu); const hot = pu >= (S.idx.likely_unstable || 0.77);
        const bar = sv("rect", { x: 320, y: y1, width: Math.max(1, bw), height: h, fill: hot ? "#c8371e" : "#fc9d5a" });
        bar.addEventListener("pointermove", (e) => showTip(e, `<b>Instability ${Math.round(pu * 100)}%</b><br>${gname(g)}, ${(z - th).toFixed(0)}–${z.toFixed(0)} cm above the ground<br><span class="tk">chance this is a weak layer a skier could release (Swiss model), not yet checked here</span>`));
        bar.addEventListener("pointerleave", hideTip);
        svg.append(bar);
      }
      z -= th;
    });
    if (top.some((l) => l[2] != null)) {
      const lu = S.idx.likely_unstable || 0.77;
      svg.append(sv("line", { x1: 320, x2: 400, y1: ht - 6, y2: ht - 6, stroke: "var(--axis)" }));
      svg.append(sv("line", { x1: 320 + 80 * lu, x2: 320 + 80 * lu, y1: 6, y2: ht - 6, stroke: "#c8371e", "stroke-dasharray": "3 3" }));
      const th1 = sv("text", { x: 320, y: 8 }); th1.textContent = "instability"; svg.append(th1);
    }
    for (let v = 0; v <= total; v += total > 150 ? 50 : total > 60 ? 20 : 10) {
      const t = sv("text", { x: 25, y: Y(v) + 3.5, "text-anchor": "end" }); t.textContent = v; svg.append(t);
    }
    box.append(svg);
  }

  function drawGrains() {
    const g = $("grains"); g.replaceChildren(el("span", { text: "Layer colours (international standard):" }));
    for (const k of ["PP", "DF", "RG", "FC", "DH", "MF", "MFcr", "SH"]) {
      const s = el("span"); s.innerHTML = `<span class="swatch" style="background:${GRAIN[k][0]}"></span>${GRAIN[k][1]}`; g.append(s);
    }
  }

  function trace() {
    const i = S.idx; const v = Object.entries(i.variants).map(([k, x]) => `${x.name}: ${x.runs.toLocaleString("en-CA")} runs (${x.archive}, sha256 ${x.sha256.slice(0, 12)}…)`).join("; ");
    $("trace").textContent = `${i.spots.length} spots × ${i.winters.length} winters (${i.winters[0]} to ${i.winters[i.winters.length - 1]}). ${v}. Runs from ${i.source || "the region work"}. Model settings file sha256 ${i.model_config_sha256 ? i.model_config_sha256.slice(0, 12) + "…" : "not recorded"}; spot list sha256 ${i.columns_sha256.slice(0, 12)}…. ${i.named_sha256 ? `Named spots sha256 ${i.named_sha256.slice(0, 12)}…. ` : ""}Built ${i.built_utc.replace("T", " ").replace("Z", " UTC")}.`;
  }

  async function main() {
    try {
      S.idx = await getJSON(BASE + "index.json");
    } catch (e) { $("label").textContent = "Could not load the map data: " + e.message; return; }
    $("label").textContent = S.idx.label;
    setupControls(); drawGrains(); trace(); computeScale(); setupMap(); refresh();
  }
  main();
})();
