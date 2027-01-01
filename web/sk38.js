// Skier reading through the season (ADR-1025): SK38-CCL (ADR-1001) of every layer on every day, at the study plots
// (research-data/sk38/, from the main model's run) and at the regional map's named places
// (research-data/region/live/sk38/, from the map's daily run). A day is [date, snow depth cm, layers, forecast 0/1],
// a layer [thickness cm, grain, reading or null] bottom to top. Research only: no cut-off is drawn (ADR-1022 audit).
(function () {
  "use strict";
  const PRE = window.SK38_DATA || null;  // a stand-alone preview inlines its data here
  const PLOTS = "research-data/sk38/", MAP = "research-data/region/live/sk38/";
  const RAMP = ["#8a1c0e", "#c8371e", "#ef6a32", "#fc9d5a", "#fdd49e", "#fff4d6"];  // the map's SK38-CCL colours, low to high
  const LINE_TOP = 3;   // the upper end of the line chart and the bars; higher readings sit on it
  const TOP = LINE_TOP; // the colour scale's upper end: wider than the map's 1.5, so that layers above it still differ
  let NONE = "#dfe5ea"; // no reading: the page's quiet grey, read from the theme
  const KINDS = { station: "Snow stations on the map", hwy: "Highway avalanche paths on the map", tour: "Ski touring places on the map" };
  const S = { plots: null, map: null, key: null, season: null, data: null, day: 0, by: "v" };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const gkey = (g) => Snow.key(g) || "RG";
  const gcol = (g) => Snow.GRAIN[gkey(g)][0], gname = (g) => Snow.GRAIN[gkey(g)][1];
  const fmt = (v) => (v == null ? "none" : v >= 5 ? "5 (no crack)" : v.toFixed(2));

  function hex(c) { return [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)); }
  function colour(v) {
    if (v == null) return NONE;
    const f = Math.min(1, Math.max(0, v / TOP)) * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(f)), t = f - i;
    const a = hex(RAMP[i]), b = hex(RAMP[i + 1]);
    return `rgb(${a.map((x, k) => Math.round(x + (b[k] - x) * t)).join(",")})`;
  }
  // [lowest reading, depth cm of its layer's top, grain] of a day's layers; of equal readings the shallower
  function lowest(L) {
    const total = L.reduce((a, l) => a + l[0], 0); let best = null, top = 0;
    for (const [cm, g, v] of L) { top += cm; if (v != null && (!best || v <= best[0])) best = [v, total - top, g]; }
    return best;
  }

  async function getJSON(path, optional) {
    if (PRE) { if (PRE[path] === undefined && !optional) throw new Error(path); return PRE[path] || null; }
    try {
      const r = await fetch(path, { cache: "no-cache" });
      if (!r.ok) throw new Error(path + ": " + r.status);
      return await r.json();
    } catch (e) { if (optional) return null; throw e; }
  }

  function tip(e, html) {
    const t = $("sk-tip"); t.innerHTML = html; t.style.display = "block";
    const w = t.offsetWidth, x = e.clientX + 14 + w > innerWidth ? e.clientX - w - 10 : e.clientX + 14;
    t.style.left = Math.max(4, x) + "px"; t.style.top = Math.max(4, e.clientY - 10 - t.offsetHeight) + "px";
  }
  const untip = () => { $("sk-tip").style.display = "none"; };

  function fillSites() {
    const sel = $("sk-site"); sel.replaceChildren();
    const group = (label, items) => {
      if (!items.length) return;
      const og = document.createElement("optgroup"); og.label = label;
      for (const [v, t] of items) { const o = document.createElement("option"); o.value = v; o.textContent = t; og.append(o); }
      sel.append(og);
    };
    group("Study plots", Object.entries((S.plots && S.plots.sites) || {}).map(([k, n]) => ["plot:" + k, n]));
    const spots = (S.map && S.map.spots) || [];
    for (const [kind, label] of Object.entries(KINDS)) {
      group(label, spots.filter((s) => s.kind === kind).sort((a, b) => String(a.name).localeCompare(b.name) || a.elev - b.elev)
        .map((s) => ["map:" + s.id, `${s.name}${s.elev ? `, ${s.elev} m` : ""}${s.aspect && kind !== "station" ? ` ${s.aspect}` : ""}${s.role ? ` (${s.role})` : ""}`]));
    }
  }

  function fillSeasons() {
    const sel = $("sk-season"); sel.replaceChildren();
    const plot = S.key.startsWith("plot:") ? S.key.slice(5) : null;
    const seasons = plot ? Object.keys(S.plots.files[plot] || {}).sort().reverse() : [S.map.season];
    for (const s of seasons) { const o = document.createElement("option"); o.value = s; o.textContent = String(s).replace(/^(\d{4})-\d\d(\d\d)$/, "$1-$2"); sel.append(o); }
    if (!seasons.includes(S.season)) S.season = seasons[0];
    sel.value = S.season; $("sk-season-lab").hidden = seasons.length < 2;
  }

  async function load() {
    const plot = S.key.startsWith("plot:") ? S.key.slice(5) : null;
    $("sk-sub").textContent = "Loading";
    try {
      if (plot) S.data = await getJSON(PLOTS + S.plots.files[plot][S.season]);
      else S.data = await getJSON(MAP + S.map.spots.find((s) => "map:" + s.id === S.key).file);
    } catch (e) { S.data = null; }
    const days = (S.data && S.data.days) || [];
    S.first = Math.max(0, days.findIndex((d) => d[1] > 0));  // start at the first snow
    S.days = days.slice(S.first);
    S.lows = S.days.map((d) => lowest(d[2]));
    let last = S.days.length - 1; while (last > 0 && S.days[last][3]) last--;  // the newest day that is not forecast
    S.day = Math.max(0, last);
    if (S.days.length && Date.now() - Date.parse(S.days[last][0]) > 10 * 864e5) {  // a finished season opens on its lowest reading
      let best = null; S.lows.forEach((lo, i) => { if (lo && (best == null || lo[0] < S.lows[best][0])) best = i; });
      if (best != null) S.day = best;
    }
    const sl = $("sk-slider"); sl.max = Math.max(0, S.days.length - 1);
    const q = new URLSearchParams(); q.set(plot ? "site" : "spot", S.key.slice(S.key.indexOf(":") + 1)); if (plot) q.set("season", S.season);
    history.replaceState(null, "", "?" + q);
    render();
  }

  // ---- the season picture (canvas) ----
  const M = { l: 44, r: 12, t: 10, b: 24 };
  function geom(w, h) {
    const n = S.days.length, top = Math.max(20, ...S.days.map((d) => d[2].reduce((a, l) => a + l[0], 0)));
    const step = top > 250 ? 100 : top > 100 ? 50 : top > 40 ? 20 : 10, ymax = Math.ceil(top / step) * step;
    const dw = (w - M.l - M.r) / Math.max(1, n);
    return { n, ymax, step, dw, x: (i) => M.l + i * dw, y: (cm) => M.t + (h - M.t - M.b) * (1 - cm / ymax) };
  }
  function monthTicks() { return S.days.map((d, i) => [d[0], i]).filter(([t]) => t.slice(8) === "01"); }

  function drawSeason() {
    const cv = $("sk-canvas"), w = cv.parentElement.clientWidth, h = 280, dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); cv.style.height = h + "px";
    const c = cv.getContext("2d"); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
    if (!S.days.length) return;
    NONE = css("--grid") || NONE;
    const G = geom(w, h); S.G = G;
    const muted = css("--text-muted") || "#66747f", grid = css("--grid") || "#dfe5ea", ink = css("--text-primary") || "#111";
    c.font = "11.5px system-ui, sans-serif"; c.textBaseline = "middle";
    for (let v = 0; v <= G.ymax; v += G.step) {
      c.strokeStyle = grid; c.lineWidth = 1; c.beginPath(); c.moveTo(M.l, Math.round(G.y(v)) + 0.5); c.lineTo(w - M.r, Math.round(G.y(v)) + 0.5); c.stroke();
      c.fillStyle = muted; c.textAlign = "right"; c.fillText(String(v), M.l - 6, G.y(v));
    }
    c.save(); c.translate(11, M.t + (h - M.t - M.b) / 2); c.rotate(-Math.PI / 2); c.textAlign = "center"; c.fillStyle = muted; c.fillText("Height above ground (cm)", 0, 0); c.restore();
    S.days.forEach((d, i) => {
      let z = 0; const x0 = G.x(i), bw = Math.max(1, G.dw + 0.6);
      c.globalAlpha = d[3] ? 0.55 : 1;
      for (const [cm, g, v] of d[2]) {
        const y1 = G.y(z + cm), y0 = G.y(z); z += cm;
        c.fillStyle = S.by === "v" ? colour(v) : gcol(g);
        c.fillRect(x0, y1, bw, Math.max(0.6, y0 - y1) + 0.5);  // a little overlap: no hairlines between layers
      }
    });
    c.globalAlpha = 1;
    c.textBaseline = "top"; c.textAlign = "left"; c.fillStyle = muted;
    for (const [t, i] of monthTicks()) { c.fillRect(Math.round(G.x(i)), h - M.b, 1, 4); c.fillText(Snow.month(t), G.x(i) + 3, h - M.b + 6); }
    const fc = S.days.findIndex((d) => d[3]);
    if (fc >= 0) {
      c.strokeStyle = muted; c.setLineDash([3, 3]); c.beginPath(); c.moveTo(G.x(fc) + 0.5, M.t); c.lineTo(G.x(fc) + 0.5, h - M.b); c.stroke(); c.setLineDash([]);
      c.textAlign = "right"; c.textBaseline = "top"; c.fillText("forecast ▸", G.x(fc) - 3, M.t);
    }
    const starts = new Set((S.data.restarts || []));
    c.fillStyle = ink;
    S.days.forEach((d, i) => { if (starts.has(d[0])) { const x = G.x(i) + G.dw / 2, y = h - M.b + 1; c.beginPath(); c.moveTo(x, y); c.lineTo(x - 4, y + 7); c.lineTo(x + 4, y + 7); c.closePath(); c.fill(); } });
    const xs = G.x(S.day);
    c.strokeStyle = ink; c.lineWidth = 1.5; c.strokeRect(xs - 0.5, M.t - 1, Math.max(2, G.dw) + 1, h - M.t - M.b + 2);
  }

  function dayAt(e, el) {
    const r = el.getBoundingClientRect(), G = S.G; if (!G) return -1;
    const i = Math.floor((e.clientX - r.left - M.l) / G.dw);
    return i >= 0 && i < G.n ? i : -1;
  }
  function seasonTip(e) {
    const i = dayAt(e, $("sk-canvas")); if (i < 0) return untip();
    const d = S.days[i], r = $("sk-canvas").getBoundingClientRect(), G = S.G;
    const cm = G.ymax * (1 - (e.clientY - r.top - M.t) / (280 - M.t - M.b));
    let z = 0, hit = null;
    for (const l of d[2]) { if (cm >= z && cm < z + l[0]) { hit = [l, z]; break; } z += l[0]; }
    const lo = S.lows[i];
    tip(e, `<b>${Snow.dayMonthYear(d[0])}</b>${d[3] ? " (forecast)" : ""}, ${Math.round(d[1])} cm of snow`
      + (hit ? `<br>${esc(gname(hit[0][1]))}, ${Math.round(hit[1])} to ${Math.round(hit[1] + hit[0][0])} cm above the ground<br>Skier reading <b>${fmt(hit[0][2])}</b>` : "")
      + (lo ? `<br><span class="muted">Lowest that day: ${fmt(lo[0])}, ${Math.round(lo[1])} cm down</span>` : ""));
  }

  function legend() {
    const lg = $("sk-legend");
    if (S.by === "v") {
      lg.innerHTML = `<span>Skier reading: 0<span class="ramp" style="background:linear-gradient(90deg, ${RAMP.join(",")})"></span>${TOP} or more</span>`
        + `<span><i style="background:${NONE}"></i>no reading (top layer, and snow the ski sinks through)</span><span>Lower (darker) = easier for a skier to start a spreading crack, by this formula</span>`;
    } else {
      const seen = []; for (const d of S.days) for (const l of d[2]) { const k = gkey(l[1]); if (!seen.includes(k)) seen.push(k); }
      const order = Object.keys(Snow.GRAIN);
      lg.innerHTML = seen.sort((a, b) => order.indexOf(a) - order.indexOf(b)).map((k) => `<span><i style="background:${Snow.GRAIN[k][0]}"></i>${esc(Snow.GRAIN[k][1])}</span>`).join("");
    }
  }

  // ---- lowest reading each day (svg) ----
  function drawLine() {
    const svg = $("sk-line"), w = svg.parentElement.clientWidth, h = 150; svg.setAttribute("viewBox", `0 0 ${w} ${h}`); svg.style.height = h + "px";
    if (!S.days.length) { svg.innerHTML = ""; return; }
    const G = S.G, t = 8, b = 22, y = (v) => t + (h - t - b) * (1 - Math.min(LINE_TOP, v) / LINE_TOP), xm = (i) => G.x(i) + G.dw / 2;
    let s = "";
    for (let v = 0; v <= LINE_TOP; v++) s += `<line x1="${M.l}" x2="${w - M.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${M.l - 6}" y="${y(v) + 4}" text-anchor="end">${v === LINE_TOP ? v + "+" : v}</text>`;
    for (const [tt, i] of monthTicks()) s += `<line x1="${G.x(i)}" x2="${G.x(i)}" y1="${h - b}" y2="${h - b + 4}" stroke="var(--axis)"/><text x="${G.x(i) + 3}" y="${h - 6}">${Snow.month(tt)}</text>`;
    const seg = (from, to, dash) => {
      let d = "", pen = false;
      for (let i = from; i < to; i++) { const lo = S.lows[i]; if (!lo) { pen = false; continue; } d += `${pen ? "L" : "M"}${xm(i).toFixed(1)},${y(lo[0]).toFixed(1)}`; pen = true; }
      return d ? `<path d="${d}" fill="none" stroke="var(--series-1)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"${dash ? ' stroke-dasharray="2 4"' : ""}/>` : "";
    };
    const fc = S.days.findIndex((d) => d[3]), cut = fc < 0 ? S.days.length : fc;
    s += seg(0, cut, false) + (fc > 0 ? seg(fc - 1, S.days.length, true) : "");
    const lo = S.lows[S.day];
    s += `<line x1="${xm(S.day)}" x2="${xm(S.day)}" y1="${t}" y2="${h - b}" stroke="var(--text-primary)" stroke-width="1"/>`;
    if (lo) {
      const right = xm(S.day) > w - 150;
      s += `<circle cx="${xm(S.day)}" cy="${y(lo[0])}" r="4.5" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2"/>`
        + `<text class="v" x="${xm(S.day) + (right ? -9 : 9)}" y="${Math.max(t + 10, y(lo[0]) - 7)}" text-anchor="${right ? "end" : "start"}">${fmt(lo[0])}</text>`;
    }
    svg.innerHTML = s;
  }
  function lineTip(e) {
    const i = dayAt(e, $("sk-line")); if (i < 0) return untip();
    const d = S.days[i], lo = S.lows[i];
    tip(e, `<b>${Snow.dayMonthYear(d[0])}</b>${d[3] ? " (forecast)" : ""}<br>` + (lo ? `Lowest reading <b>${fmt(lo[0])}</b><br>in ${esc(gname(lo[2]))}, ${Math.round(lo[1])} cm down` : "No buried layer with a reading"));
  }

  // ---- one day's profile (svg) ----
  function drawProfile() {
    const d = S.days[S.day], svg = $("sk-prof"), tb = $("sk-table").tBodies[0]; tb.replaceChildren();
    $("sk-date").textContent = d ? Snow.dayMonthYear(d[0]) + (d[3] ? " (forecast)" : "") : ""; $("sk-slider").value = S.day;
    if (!d || !d[2].length) { svg.innerHTML = ""; svg.style.height = "0"; $("sk-sum").textContent = d ? "No snow on the ground." : ""; return; }
    const L = d[2], total = L.reduce((a, l) => a + l[0], 0), lo = S.lows[S.day];
    $("sk-sum").innerHTML = `${Math.round(total)} cm of snow. ` + (lo
      ? `Lowest skier reading <b>${fmt(lo[0])}</b>, in ${esc(gname(lo[2]))} ${Math.round(lo[1])} cm below the surface. Research only: compare it with other days, not with a fixed line.`
      : "No buried layer has a reading yet.");
    const w = Math.min(680, svg.parentElement.clientWidth), h = Math.round(Math.min(460, Math.max(220, total * 2.2))) + 34;
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`); svg.style.height = h + "px"; svg.style.maxWidth = w + "px";
    const t = 22, b = 12, Y = (z) => t + (h - t - b) * (1 - z / total), x0 = 44, cw = Math.min(90, w * 0.18), bx = x0 + cw + 18, bw = w - bx - 56;
    const X = (v) => bx + bw * Math.min(LINE_TOP, v) / LINE_TOP;
    let s = `<text x="${x0}" y="12">Snow type</text><text x="${bx}" y="12">Skier reading by layer</text>`;
    const step = total > 250 ? 50 : total > 100 ? 25 : total > 40 ? 10 : 5;
    for (let v = 0; v <= total; v += step) s += `<text x="${x0 - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
    for (let v = 0; v <= LINE_TOP; v++) s += `<line x1="${X(v)}" x2="${X(v)}" y1="${t}" y2="${h - b}" stroke="var(--grid)"/><text x="${X(v)}" y="${h - 1}" text-anchor="middle">${v === LINE_TOP ? v + "+" : v}</text>`;
    let z = 0; const hits = [], edge = [];
    L.forEach(([cm, g, v], k) => {
      const y1 = Y(z + cm), y0 = Y(z), hh = Math.max(0.8, y0 - y1);
      const same = k > 0 && gkey(L[k - 1][1]) === gkey(g);
      s += `<rect x="${x0}" y="${y1}" width="${cw}" height="${hh + 0.5}" fill="${gcol(g)}"/>` + (same ? "" : `<line x1="${x0}" x2="${x0 + cw}" y1="${y0}" y2="${y0}" stroke="${Snow.EDGE}" stroke-width="0.7"/>`);
      if (v != null) { s += `<rect x="${bx}" y="${y1}" width="${Math.max(2, X(v) - bx)}" height="${hh + 0.5}" fill="${colour(v)}"/>`; edge.push([Math.max(bx + 2, X(v)), y0, y1]); }
      else { s += `<rect x="${bx}" y="${y1}" width="${bw}" height="${hh + 0.3}" fill="${NONE}" opacity="0.6"/>`; edge.push([bx, y0, y1]); }
      hits.push([y1, y0, cm, g, v, z]);
      const tr = document.createElement("tr");
      tr.innerHTML = `<td class="n">${Math.round(z)} to ${Math.round(z + cm)}</td><td class="n">${cm < 1 ? cm.toFixed(1) : Math.round(cm)}</td><td>${esc(gname(g))}</td><td class="n">${v == null ? "–" : fmt(v)}</td>`;
      tb.prepend(tr);
      z += cm;
    });
    s += `<path d="M${bx},${Y(0)}${edge.map(([x, a, b2]) => `L${x.toFixed(1)},${a.toFixed(1)}L${x.toFixed(1)},${b2.toFixed(1)}`).join("")}L${bx},${Y(total)}" fill="none" stroke="${Snow.EDGE}" stroke-width="1" stroke-linejoin="round"/>`;
    if (L.some((l) => l[2] == null)) s += `<text x="${bx + bw - 4}" y="${Y(total) + 12}" text-anchor="end">no reading here</text>`;
    s += `<rect x="${x0}" y="${Y(total)}" width="${cw}" height="${Y(0) - Y(total)}" fill="none" stroke="${Snow.EDGE}"/><line x1="${x0 - 4}" x2="${w - 40}" y1="${Y(0)}" y2="${Y(0)}" stroke="var(--axis)"/>`;
    if (lo) {
      const yl = Y(total - lo[1]);
      s += `<path d="M${X(lo[0]) + 14},${yl} l-8,-5 v10 z" fill="var(--text-primary)"/><text class="v" x="${X(lo[0]) + 18}" y="${yl + 4}">${fmt(lo[0]).split(" ")[0]}</text>`;
      const rows = [...tb.rows], top = total - lo[1];
      const hit = rows.find((r, i) => { const hitz = hits[hits.length - 1 - i]; return Math.abs(hitz[5] + hitz[2] - top) < 0.06 && hitz[4] === lo[0]; }); if (hit) hit.className = "low";
    }
    svg.innerHTML = s; S.hits = hits; S.PY = { t, b, h, total };
  }
  function profTip(e) {
    const r = $("sk-prof").getBoundingClientRect(), y = (e.clientY - r.top) * (S.PY ? S.PY.h / r.height : 1);
    const hit = (S.hits || []).find((x) => y >= x[0] && y <= x[1]); if (!hit) return untip();
    tip(e, `<b>${esc(gname(hit[3]))}</b><br>${Math.round(hit[5])} to ${Math.round(hit[5] + hit[2])} cm above the ground, ${hit[2] < 1 ? hit[2].toFixed(1) : Math.round(hit[2])} cm thick<br>Skier reading <b>${fmt(hit[4])}</b>`);
  }

  function render() {
    const d = S.data, plot = S.key.startsWith("plot:");
    if (!d || !S.days.length) { $("sk-sub").textContent = "No readings for this place yet. They arrive with the next morning update."; S.days = []; drawSeason(); drawLine(); drawProfile(); legend(); return; }
    const wx = d.mode === "era5" ? " Weather for this winter: reanalysis, as there was no station record, so single storms are less exact." : "";
    $("sk-sub").textContent = (plot ? "Study plot, flat and sheltered. The model starts from each snow pit dug here, then follows the weather." + wx
      : "A named place on the regional map, run on forecast weather and never checked against pits there.")
      + " Each column is one day; the bottom is the ground. Pick a day to see it layer by layer below.";
    $("sk-note").textContent = `Readings of ${LINE_TOP} or more sit on the top line.` + (S.days.some((x) => x[3]) ? " Dotted: days still on forecast weather." : "")
      + ((d.restarts || []).length ? " Small marks under the picture: days the model started again from a new pit." : "");
    drawSeason(); legend(); drawLine(); drawProfile();
    const bits = [d.model && `Model ${d.model}`, d.run_id && `run ${d.run_id}`, d.forcing_hash && `weather record ${String(d.forcing_hash).slice(0, 12)}`,
      d.engine && (d.engine.version || d.engine), (d.profile_ids || []).length ? `pits used: ${d.profile_ids.length}` : null].filter(Boolean);
    $("sk-trace").textContent = bits.length ? bits.join(" · ") + ". Decision support only, not an avalanche forecast." : "";
  }
  function setDay(i) { if (!S.days.length) return; S.day = Math.min(S.days.length - 1, Math.max(0, i)); drawSeason(); drawLine(); drawProfile(); }

  async function init() {
    [S.plots, S.map] = await Promise.all([getJSON(PLOTS + "index.json", true), getJSON(MAP + "index.json", true)]);
    if (!S.plots && !S.map) { $("sk-sub").textContent = "No readings yet. They arrive with the next morning update."; return; }
    fillSites();
    const q = new URLSearchParams(location.search), want = q.get("spot") ? "map:" + q.get("spot") : q.get("site") ? "plot:" + q.get("site") : null;
    const sel = $("sk-site"); S.key = [...sel.options].some((o) => o.value === want) ? want : sel.options[0].value; sel.value = S.key;
    S.season = q.get("season"); fillSeasons();
    sel.onchange = () => { S.key = sel.value; fillSeasons(); load(); };
    $("sk-season").onchange = () => { S.season = $("sk-season").value; load(); };
    for (const [id, by] of [["sk-by-v", "v"], ["sk-by-g", "g"]]) $(id).onclick = () => { S.by = by; $("sk-by-v").setAttribute("aria-pressed", by === "v"); $("sk-by-g").setAttribute("aria-pressed", by === "g"); drawSeason(); legend(); };
    $("sk-prev").onclick = () => setDay(S.day - 1); $("sk-next").onclick = () => setDay(S.day + 1);
    $("sk-slider").oninput = () => setDay(+$("sk-slider").value);
    for (const [el, fn] of [[$("sk-canvas"), seasonTip], [$("sk-line"), lineTip]]) {
      el.addEventListener("pointermove", fn); el.addEventListener("pointerleave", untip);
      el.addEventListener("click", (e) => { const i = dayAt(e, el); if (i >= 0) setDay(i); });
      el.style.cursor = "pointer";
    }
    $("sk-prof").addEventListener("pointermove", profTip); $("sk-prof").addEventListener("pointerleave", untip);
    let rt = null; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (S.days && S.days.length) { drawSeason(); drawLine(); drawProfile(); } }, 120); });
    await load();
  }
  init().catch((e) => { $("sk-sub").textContent = "Could not load the readings (" + e.message + ")."; });
})();
