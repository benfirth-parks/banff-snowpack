// Weak layer tracker (ADR-194, reported surface hoar ADR-276, beside the model's facets ADR-482): research page preview. Reads research-data/weak_layers/index.json and one file per
// plot and season, written by scripts/build_weak_layers.py from the main model's site files. Decision support only.
(function () {
  "use strict";
  const W = window.WEAK_LAYERS_DATA || null; // the stand-alone preview inlines its data here
  const KIND = { FC: ["facets", "var(--series-1)"], DH: ["depth hoar", "var(--series-2)"], SH: ["surface hoar", "var(--series-4)"], CR: ["crust", "var(--series-5)"] };
  const STATUS_NOTE = {
    "at surface": "on the surface now; a weak layer once snow buries it",
    "recently buried": "buried in the last 7 days",
    "loading": "10 mm or more of water equivalent (about 10 cm of new snow) landed on it in 3 days",
    "dormant": "buried, no new load in 3 days",
    "deep": "100 cm or more down: hard for a skier to reach, large if it goes",
  };
  const HINT_SKILL = { // ADR-194 check on 2012-13 to 2021-22 bulletins
    "storm slab": "matched the bulletins in past winters", "wet": "matched the bulletins in past winters",
  };
  const HINT_NOTE = {
    "storm slab": "25 mm or more water equivalent of new snow in 3 days (about 25-30 cm)",
    "wet": "0.5% or more liquid water in the top 20 cm",
  };
  const S = { index: null, site: null, season: null, tr: null, day: 0 };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmtDate = (iso) => { const d = new Date(iso + "T12:00:00Z"); return d.toLocaleDateString("en-CA", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }); };
  const HW = ["F", "F+", "4F-", "4F", "4F+", "1F-", "1F", "1F+", "P-", "P", "P+", "K-", "K", "K+", "I"];
  const hardWord = (h) => h == null ? "" : HW[Math.min(HW.length - 1, Math.round((Math.min(Math.max(h, 1), 5.66) - 1) * 3))];

  async function getJSON(path) {
    if (W) return W[path];
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(path + ": " + r.status);
    return r.json();
  }

  function summary(tr, d) {
    const day = tr.days[d];
    const names = Object.fromEntries(tr.tracks.map((t) => [t.id, t.name]));
    const buried = day.layers.filter((x) => x.depth >= 2);
    const parts = [`<b>${esc(S.index.sites[S.site])}, ${fmtDate(day.t)}.</b> ${Math.round(day.hs)} cm of snow.`];
    if (!buried.length) parts.push(" No buried weak layer tracked.");
    else {
      const top = [...buried].sort((a, b) => b.signs - a.signs || a.depth - b.depth).slice(0, 3).sort((a, b) => a.depth - b.depth);
      parts.push(" Buried layers to watch: " + top.map((x) => {
        let s = `<b>${esc(names[x.id])}</b> (${Math.round(x.depth)} cm down, ${x.status}`;
        if (x.load3_mm >= 1) s += `, ${Math.round(x.load3_mm)} mm new load in 3 days`;
        return s + ")";
      }).join("; ") + ".");
    }
    const surf = day.layers.filter((x) => x.depth < 2);
    if (surf.length) parts.push(` At the surface: ${KIND[surf[0].grain][0]}, ${surf[0].grain === "CR" ? "a bed surface" : "a weak layer"} once buried.`);
    if (day.swe3_mm != null) parts.push(` New snow in 3 days: ${Math.max(0, Math.round(day.swe3_mm))} mm water equivalent.`);
    return parts.join("");
  }

  function renderDay() {
    const tr = S.tr, d = S.day, day = tr.days[d];
    $("wl-date").textContent = fmtDate(day.t);
    $("wl-summary").innerHTML = summary(tr, d);
    const hints = day.hints.length ? day.hints.map((h) =>
      `<li><span class="wl-chip">${esc(h.type)}</span> ${esc(h.why)} <span class="small">(rule: ${esc(HINT_NOTE[h.type])}; ${esc(HINT_SKILL[h.type])})</span></li>`).join("")
      : `<li class="muted">No storm slab or wet conditions on this day.</li>`;
    $("wl-hints").innerHTML = hints;
    const names = Object.fromEntries(tr.tracks.map((t) => [t.id, t]));
    const rows = day.layers.map((x) => {
      const t = names[x.id];
      const dd = x.ddepth3 == null ? "" : (x.ddepth3 > 0 ? "+" : "") + x.ddepth3.toFixed(0);
      return `<tr><td><span class="wl-sw" style="background:${KIND[t.kind][1]}"></span>${esc(t.name)}</td>
        <td class="n">${x.depth.toFixed(0)}</td><td class="n">${dd}</td>
        <td class="n">${x.load3_mm == null ? "" : Math.max(0, x.load3_mm).toFixed(0)}</td>
        <td>${x.slab_cm.toFixed(0)} cm, ${hardWord(x.slab_hard)}</td><td>${hardWord(x.hard)}</td>
        <td title="${esc(STATUS_NOTE[x.status] || "")}">${esc(x.status)}</td>
        <td class="n wl-res">${t.kind === "CR" ? "" : x.signs + " of 4"}</td><td class="n wl-res">${x.sk38 == null ? "" : x.sk38.toFixed(2)}</td></tr>`;
    }).join("");
    $("wl-table").querySelector("tbody").innerHTML = rows ||
      `<tr><td colspan="9" class="muted">No weak layer in the model's snowpack on this day.</td></tr>`;
    renderReported();
    drawChart();
  }

  // ADR-276: surface hoar people reported, placed in the model's snowpack (research-data file key "reported")
  const GRAIN = { PP: "new snow", DF: "broken new snow", RG: "rounds", FC: "facets", DH: "depth hoar", SH: "surface hoar", MF: "melt forms", MFcr: "a crust", IF: "ice" };
  const shortDate = (iso) => new Date(iso.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", day: "numeric", timeZone: "UTC" });
  function seenItem(x) {
    const src = x.src === "min" ? `MIN report${x.km != null ? `, ${x.km.toFixed(0)} km away` : ""}: ` : "the plot's pit";
    const what = x.where === "buried" ? `buried${x.depth != null ? ` ${Math.round(x.depth)} cm down` : ""}`
      : x.where === "surface" ? "on the surface" : "the report doesn't say surface or buried";
    const title = x.src !== "min" ? "" : x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>` : esc(x.title);
    return `<li><b>${shortDate(x.t)}</b>, ${what}${x.size ? `, ${x.size} mm` : ""} · ${src}${title}${x.quote ? ` <span class="muted">“${esc(x.quote)}”</span>` : ""}</li>`;
  }
  // ADR-482: what the model has where a reported layer lies
  const range = (l) => `${Math.round(l.top)} to ${Math.round(l.bottom)} cm down`;
  function besideText(x) {
    if (x.state === "gone") return "the model's snow at that level has melted";
    if (x.state === "surface") return "not buried yet";
    if (x.inside) return `Inside its ${x.inside.name} (${range(x.inside)})`;
    const here = ["FC", "DH", "SH"].includes(x.grain) ? `${GRAIN[x.grain]}, not counted as a weak layer` : GRAIN[x.grain] || x.grain;
    const near = !x.nearest ? "It has no facets on this day"
      : `Nearest: ${x.nearest.name}, ${Math.max(1, Math.round(Math.abs(x.gap)))} cm ${x.gap > 0 ? "deeper" : "higher"}`;
    return `${here[0].toUpperCase()}${here.slice(1)}. ${near}`;
  }
  function drawBeside(B) {
    const box = $("wl-beside"), note = $("wl-beside-note");
    const rep = B.reported.filter((x) => x.state === "buried");
    if (!rep.length) {
      box.innerHTML = "";
      note.textContent = B.reported.length ? "No reported layer is buried in the model's snow on this day, so there is nothing to compare." : "";
      return;
    }
    const n = rep.filter((x) => x.inside).length, pct = Math.round(100 * B.share);
    note.innerHTML = `<b>${n} of ${rep.length}</b> reported ${rep.length > 1 ? "layers lie" : "layer lies"} in the model's own weak layers (facets, depth hoar, surface hoar), which
      make up ${pct}% of its snow depth on this day. A match means the model is weak at that depth too. It does not mean the model found the hoar.`;
    const Wd = Math.min(760, Math.max(300, box.clientWidth || 700)), H = 330, m = { l: 34, t: 30, b: 12 };
    const small = Wd < 560, cw = small ? 48 : 130, gap = small ? 98 : 160;  // two columns of snow, the reported labels between them
    const x1 = m.l, x2 = x1 + cw + gap, xt = x2 + cw + 8;
    const Y = (cm) => m.t + (H - m.t - m.b) * Math.min(1, cm / B.hs);
    const step = B.hs > 150 ? 50 : B.hs > 60 ? 20 : 10;
    let s = `<svg viewBox="0 0 ${Wd} ${H}" style="max-width:${Wd}px" role="img" aria-label="Reported surface hoar and the model's facets side by side, by depth below the surface. The table below lists the same layers.">`;
    for (let c = 0; c <= B.hs; c += step) s += `<text x="${m.l - 6}" y="${Y(c) + 4}" text-anchor="end">${c}</text>`;
    s += `<text x="${x1}" y="14" class="lab">Reported</text><text x="${x2}" y="14" class="lab">Model</text>`;
    [x1, x2].forEach((x) => { s += `<rect x="${x}" y="${Y(0)}" width="${cw}" height="${Y(B.hs) - Y(0)}" fill="var(--grid)" opacity="0.55"/>`; });
    B.model.forEach((l) => {
      s += `<rect x="${x2}" y="${Y(l.top).toFixed(1)}" width="${cw}" height="${Math.max(2, Y(l.bottom) - Y(l.top)).toFixed(1)}" fill="${KIND[l.grain][1]}"><title>${esc(l.name)}, ${range(l)}</title></rect>`;
    });
    const lines = small ? 2 : 1, my = WeakBeside.spread(B.model.map((l) => (Y(l.top) + Y(l.bottom)) / 2), 14 * lines + 2, Y(0) + 6, H - 8 - 14 * (lines - 1));
    B.model.forEach((l, i) => {
      const y = my[i] + 4, depths = `${Math.round(l.top)}–${Math.round(l.bottom)} cm`;
      s += small ? `<text x="${xt}" y="${y}" class="ink">${GRAIN[l.grain]}</text><text x="${xt}" y="${y + 14}">${depths}</text>`
        : `<text x="${xt}" y="${y}" class="ink">${esc(l.name)}, ${depths}</text>`;
    });
    const ry = WeakBeside.spread(rep.map((x) => Y(x.depth)), 15, Y(0) + 6, H - 8);
    rep.forEach((x, i) => {
      const y = Y(x.depth).toFixed(1), dash = x.about ? ' stroke-dasharray="6 4"' : "";
      const label = `${x.name.replace(" surface hoar (reported)", "")}, ${Math.round(x.depth)} cm`;
      s += `<line x1="${x1}" x2="${x1 + cw}" y1="${y}" y2="${y}" stroke="var(--series-4)" stroke-width="3"${dash}><title>${esc(x.name)}, ${Math.round(x.depth)} cm down</title></line>
        <line x1="${x2}" x2="${x2 + cw}" y1="${y}" y2="${y}" stroke="var(--text-primary)" stroke-width="1" stroke-dasharray="2 3"/>
        <line x1="${x1 + cw}" x2="${x1 + cw + 9}" y1="${y}" y2="${ry[i].toFixed(1)}" stroke="var(--series-4)"/>
        <text x="${x1 + cw + 12}" y="${(ry[i] + 4).toFixed(1)}" class="ink">${esc(small ? label.replace("about ", "~") : label)}</text>`;
    });
    box.innerHTML = s + "</svg>";
  }
  function renderReported() {
    const R = S.tr.reported, d = S.day, today = S.tr.days[d].t;
    const tb = $("wl-rep").querySelector("tbody"), other = $("wl-rep-other");
    if (!R) { $("wl-beside").innerHTML = ""; $("wl-beside-note").textContent = ""; tb.innerHTML = `<tr><td colspan="4" class="muted">No report data in this file.</td></tr>`; other.innerHTML = ""; return; }
    const B = WeakBeside.day(S.tr, d);
    drawBeside(B);
    const rows = B.reported.map((x) => {
      const seen = x.layer.sightings.filter((q) => q.t.slice(0, 10) <= today);
      const depth = x.state === "gone" ? "gone" : x.state === "surface" ? "at surface" : x.depth.toFixed(0);
      return `<tr><td><span class="wl-sw" style="background:var(--series-4)"></span>${esc(x.name)}</td><td class="n">${depth}</td>
        <td>${esc(besideText(x))}</td><td><ul class="wl-seen">${seen.map(seenItem).join("")}</ul></td></tr>`;
    }).join("");
    tb.innerHTML = rows || `<tr><td colspan="4" class="muted">No surface hoar reported near this plot by this day.</td></tr>`;
    const m = R.mentions.filter((x) => x.t.slice(0, 10) <= today);
    other.innerHTML = m.length ? `<p class="small">Also reported as buried, but not placed: no depth given, or a depth that fits no dated layer:</p><ul class="wl-seen">${m.map(seenItem).join("")}</ul>` : "";
  }

  function drawChart() {
    const tr = S.tr, n = tr.days.length;
    const box = $("wl-chart"), Wd = Math.max(320, box.clientWidth || 900), H = 300;
    const m = { l: 44, r: 12, t: 10, b: 26 };
    const maxHs = Math.max(20, ...tr.days.map((x) => x.hs));
    const X = (i) => m.l + (Wd - m.l - m.r) * (n > 1 ? i / (n - 1) : 0);
    const Y = (cm) => m.t + (H - m.t - m.b) * (cm / maxHs);
    let s = `<svg viewBox="0 0 ${Wd} ${H}" role="img" aria-label="Weak layers by depth below the surface through the season">`;
    // snowpack: from the surface (top) down to the ground (depth = hs)
    let area = `M${X(0)},${Y(0)}`;
    tr.days.forEach((x, i) => { area += `L${X(i)},${Y(x.hs)}`; });
    area += `L${X(n - 1)},${Y(0)}Z`;
    s += `<path d="${area}" fill="var(--grid)" opacity="0.55"/>`;
    const step = Math.ceil(maxHs / 50) * 10 > 0 ? (maxHs > 150 ? 50 : 25) : 25;
    for (let c = 0; c <= maxHs; c += step) s += `<line x1="${m.l}" x2="${Wd - m.r}" y1="${Y(c)}" y2="${Y(c)}" stroke="var(--grid)"/><text x="${m.l - 6}" y="${Y(c) + 4}" text-anchor="end">${c}</text>`;
    s += `<text x="4" y="${m.t + 8}" class="ink">cm</text>`;
    tr.dates.forEach((dt, i) => { if (dt.endsWith("-01")) s += `<line x1="${X(i)}" x2="${X(i)}" y1="${m.t}" y2="${H - m.b}" stroke="var(--grid)"/><text x="${X(i) + 3}" y="${H - 8}">${fmtDate(dt).split(" ")[0]}</text>`; });
    (tr.restarts || []).forEach((p) => { const i = tr.dates.indexOf(p.t.slice(0, 10)); if (i >= 0) s += `<line x1="${X(i)}" x2="${X(i)}" y1="${m.t}" y2="${H - m.b}" stroke="var(--axis)" stroke-dasharray="3 3"><title>Model restarted from a pit on ${p.t.slice(0, 10)}</title></line>`; });
    const labels = [];
    tr.tracks.forEach((t) => {
      const pts = t.depth.filter((p) => p[1] >= 2);
      if (!pts.length) return;
      let path = "", prev = -9;
      pts.forEach(([i, dep]) => { path += (i - prev > 1 ? "M" : "L") + X(i).toFixed(1) + "," + Y(dep).toFixed(1); prev = i; });
      const col = KIND[t.kind][1];
      s += `<path d="${path}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"><title>${esc(t.name)}</title></path>`;
      const [li, ld] = pts[pts.length - 1];
      if (pts.length > 8) labels.push({ x: X(li), y: Y(ld), n: pts.length, text: t.name.replace(" crust/facet complex", " complex") });
    });
    // reported surface hoar (ADR-276): dotted lines from burial on, and a dot at each sighting
    ((tr.reported && tr.reported.layers) || []).forEach((L) => {
      const pts = L.depth.filter((p) => p[1] >= 2);
      let path = "", prev = -9;
      pts.forEach(([i, dep]) => { path += (i - prev > 1 ? "M" : "L") + X(i).toFixed(1) + "," + Y(dep).toFixed(1); prev = i; });
      if (path) s += `<path d="${path}" fill="none" stroke="var(--series-4)" stroke-width="2" stroke-dasharray="2 3" opacity="0.8"><title>${esc(L.name)}</title></path>`;
      L.sightings.forEach((x) => {
        const i = tr.dates.indexOf(x.t.slice(0, 10)), p = L.depth.find((q) => q[0] === i);
        if (i < 0 || !p) return;
        s += `<circle cx="${X(i).toFixed(1)}" cy="${Y(Math.max(0, p[1])).toFixed(1)}" r="3.5" fill="var(--series-4)" stroke="var(--surface-1)"><title>${esc(L.name)}: ${esc(x.title)} (${x.t.slice(0, 10)})</title></circle>`;
      });
    });
    // direct labels at each line's end, longest-lived first, skipping any that would overlap one already placed
    const placed = [];
    labels.sort((a, b) => b.n - a.n).forEach((l) => {
      const w = l.text.length * 6.4, right = l.x > Wd - 160;
      const x0 = right ? l.x - 3 - w : l.x + 3, box = [x0, l.y - 8, x0 + w, l.y + 6];
      if (placed.some((p) => box[0] < p[2] && p[0] < box[2] && box[1] < p[3] && p[1] < box[3])) return;
      placed.push(box);
      s += `<text x="${right ? l.x - 3 : l.x + 3}" y="${l.y + 4}" class="lab" text-anchor="${right ? "end" : "start"}">${esc(l.text)}</text>`;
    });
    s += `<line x1="${X(S.day)}" x2="${X(S.day)}" y1="${m.t}" y2="${H - m.b}" stroke="var(--text-primary)" stroke-width="1.5"/>`;
    s += `<rect id="wl-hit" x="${m.l}" y="${m.t}" width="${Wd - m.l - m.r}" height="${H - m.t - m.b}" fill="transparent" style="cursor:pointer"/>`;
    s += "</svg>";
    box.innerHTML = s;
    box.querySelector("#wl-hit").addEventListener("click", (e) => {
      const r = e.target.getBoundingClientRect();
      const f = (e.clientX - r.left) / r.width;
      setDay(Math.round(f * (n - 1)));
    });
  }

  function setDay(d) {
    S.day = Math.max(0, Math.min(S.tr.days.length - 1, d));
    $("wl-slider").value = S.day;
    renderDay();
  }

  async function load() {
    const f = S.index.files[S.site] && S.index.files[S.site][S.season];
    S.tr = await getJSON("research-data/weak_layers/" + f);
    const sl = $("wl-slider");
    sl.max = S.tr.days.length - 1;
    // start on the last day with snow, or the snapshot's last day
    let d = S.tr.days.length - 1;
    while (d > 0 && S.tr.days[d].hs < 1) d--;
    if (S.season !== S.index.live) { // a past season opens on its deepest day
      d = S.tr.days.reduce((b, x, i) => (x.hs > S.tr.days[b].hs ? i : b), 0);
    }
    $("wl-meta").textContent = `${S.tr.model} · run ${S.tr.run_id} · ${S.tr.engine || ""} · tracker ${S.tr.version}` +
      (S.tr.generated_utc ? ` · model run ${S.tr.generated_utc.slice(0, 16).replace("T", " ")} UTC` : "");
    setDay(d);
  }

  async function init() {
    S.index = await getJSON("research-data/weak_layers/index.json");
    const ss = $("wl-site"), se = $("wl-season");
    ss.innerHTML = Object.entries(S.index.sites).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    S.site = Object.keys(S.index.sites)[0];
    const seasons = () => Object.keys(S.index.files[S.site] || {}).sort().reverse();
    const fillSeasons = () => { se.innerHTML = seasons().map((x) => `<option>${x}</option>`).join(""); S.season = seasons().includes(S.season) ? S.season : seasons()[0]; se.value = S.season; };
    fillSeasons();
    ss.onchange = () => { S.site = ss.value; fillSeasons(); load(); };
    se.onchange = () => { S.season = se.value; load(); };
    $("wl-slider").oninput = (e) => setDay(+e.target.value);
    $("wl-prev").onclick = () => setDay(S.day - 1);
    $("wl-next").onclick = () => setDay(S.day + 1);
    window.addEventListener("resize", () => S.tr && (drawChart(), renderReported()));
    await load();
  }
  init().catch((e) => { $("wl-summary").textContent = "The weak layer files could not be loaded: " + e.message; });
})();
