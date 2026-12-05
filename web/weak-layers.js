// Weak layer tracker (ADR-194): research page preview. Reads research-data/weak_layers/index.json and one file per
// plot and season, written by scripts/build_weak_layers.py from the main model's site files. Decision support only.
(function () {
  "use strict";
  const W = window.WEAK_LAYERS_DATA || null; // the stand-alone preview inlines its data here
  const KIND = { FC: ["facets", "var(--series-1)"], DH: ["depth hoar", "var(--series-2)"], SH: ["surface hoar", "var(--series-4)"] };
  const STATUS_NOTE = {
    "at surface": "on the surface now; a weak layer once snow buries it",
    "recently buried": "buried in the last 7 days",
    "loading": "10 mm or more of water equivalent (about 10 cm of new snow) landed on it in 3 days",
    "dormant": "buried, no new load in 3 days",
    "deep": "100 cm or more down: hard for a skier to reach, large if it goes",
  };
  const HINT_SKILL = { // ADR-194 check, 2012-13 to 2021-22 bulletins
    "storm slab": "useful in past winters", "wet": "useful in past winters",
    "persistent slab": "no skill found in past winters", "deep persistent slab": "no skill found in past winters",
  };
  const HINT_NOTE = {
    "storm slab": "25 mm or more water equivalent of new snow in 3 days (about 25-30 cm)",
    "persistent slab": "a tracked weak layer 20 to 150 cm down under a 4F- or harder slab",
    "deep persistent slab": "a tracked weak layer 150 cm or more down, or basal facets under 100 cm or more",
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
      parts.push(" Weak layers to watch: " + top.map((x) => {
        let s = `<b>${esc(names[x.id])}</b> (${Math.round(x.depth)} cm down, ${x.status}`;
        if (x.load3_mm >= 1) s += `, ${Math.round(x.load3_mm)} mm new load in 3 days`;
        return s + ")";
      }).join("; ") + ".");
    }
    const surf = day.layers.filter((x) => x.depth < 2);
    if (surf.length) parts.push(` At the surface: ${KIND[surf[0].grain][0]}, a weak layer once buried.`);
    if (day.swe3_mm != null) parts.push(` New snow in 3 days: ${Math.max(0, Math.round(day.swe3_mm))} mm water equivalent.`);
    return parts.join("");
  }

  function renderDay() {
    const tr = S.tr, d = S.day, day = tr.days[d];
    $("wl-date").textContent = fmtDate(day.t);
    $("wl-summary").innerHTML = summary(tr, d);
    const hints = day.hints.length ? day.hints.map((h) =>
      `<li><span class="wl-chip">${esc(h.type)}</span> ${esc(h.why)} <span class="small">(rule: ${esc(HINT_NOTE[h.type])}; ${esc(HINT_SKILL[h.type])})</span></li>`).join("")
      : `<li class="muted">No conditions for the four problem types on this day.</li>`;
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
        <td class="n wl-res">${x.signs} of 4</td><td class="n wl-res">${x.sk38 == null ? "" : x.sk38.toFixed(2)}</td></tr>`;
    }).join("");
    $("wl-table").querySelector("tbody").innerHTML = rows ||
      `<tr><td colspan="9" class="muted">No weak layer in the model's snowpack on this day.</td></tr>`;
    drawChart();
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
    window.addEventListener("resize", () => S.tr && drawChart());
    await load();
  }
  init().catch((e) => { $("wl-summary").textContent = "The weak layer files could not be loaded: " + e.message; });
})();
