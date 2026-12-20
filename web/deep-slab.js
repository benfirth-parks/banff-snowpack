// Deep slab flags (ADR-246): research page preview. Reads research-data/deep_slab/index.json and one file per plot and
// season, written by scripts/build_deep_slab.py. Decision support only.
(function () {
  "use strict";
  const W = window.DEEP_SLAB_DATA || null; // the stand-alone preview inlines its data here
  const S = { index: null, site: null, season: null, f: null, day: 0, ticks: {} };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmtDate = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  const HW = ["F", "F+", "4F-", "4F", "4F+", "1F-", "1F", "1F+", "P-", "P", "P+", "K-", "K", "K+", "I"];
  const hardWord = (h) => h == null ? "unknown" : HW[Math.min(HW.length - 1, Math.round((Math.min(Math.max(h, 1), 5.66) - 1) * 3))];
  const GRAIN = { FC: "facets", DH: "depth hoar", SH: "surface hoar" };
  const GROUP = { snowpack: "Snowpack (up to 9 points)", weather: "Weather (up to 11 points)", observations: "Avalanche observations (up to 3 points)" };
  const num = (v, unit) => v == null ? "not enough hours yet" : v + " " + unit;

  async function getJSON(path) {
    if (W) return W[path];
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(path + ": " + r.status);
    return r.json();
  }

  function source(key, d) {
    const n = d.n || {}, L = d.layer;
    switch (key) {
      case "weak_layer": return L ? `Model: ${GRAIN[L.grain] || L.grain}, ${Math.round(L.depth_cm)} cm down, ${Math.round(L.thick_cm)} cm thick (grain size not modelled)` : "Model: no facet or hoar layer 80 cm or more down";
      case "softer": return L ? (L.below_grain == null ? "Model: the layer sits on the ground" : `Model: layer ${hardWord(L.hard)}, layer under it ${hardWord(L.below_hard)}`) : "";
      case "crust_bed": return L ? (L.below_grain == null ? "Model: the layer sits on the ground" : `Model: under it is ${esc(L.below_grain)}, ${hardWord(L.below_hard)}`) : "";
      case "sudden": return "Yours to answer from a field test";
      case "loading": return `Weather: ${num(n.snow_cm_24h, "cm")} in 24 h, ${num(n.snow_cm_3d, "cm")} in 3 days, ${num(n.snow_cm_7d, "cm")} in 7 days (wind loading not counted)`;
      case "rain": return `Weather: ${num(n.rain_mm_24h, "mm")} of rain in 24 h`;
      case "warming": return n.tmax_c == null ? "" : `Weather: high ${n.tmax_c} C, ${n.tmax_rise_24h >= 0 ? "up" : "down"} ${Math.abs(n.tmax_rise_24h)} C on the day before`;
      case "cooling": return n.drop_c_12h == null ? "" : `Weather: largest 12 h fall ${n.drop_c_12h} C`;
      case "no_freeze": return n.tmin_c == null ? "" : `Weather: 24 h low ${n.tmin_c} C`;
      case "sun": return n.sun_share == null ? "" : `Weather: sun at ${Math.round(n.sun_share * 100)}% of clear-sky, ${n.storm_cm_before} cm in the two days before`;
      case "avalanches": return "Yours to answer from observations";
    }
    return "";
  }

  function answers(d) { // the day's answers with the reader's ticks on the open questions
    const out = {};
    S.f.keys.forEach((k, i) => { out[k] = d.a[i]; });
    S.index.questions.filter((q) => q.open).forEach((q) => {
      if (S.ticks[q.key]) out[q.key] = (q.key === "sudden" && !d.layer) ? 0 : 1;
      else if (out[q.key] !== 0) out[q.key] = null;
    });
    return out;
  }
  const total = (ans) => S.index.questions.reduce((s, q) => s + (ans[q.key] ? q.points : 0), 0);
  const modelSum = (d) => S.index.questions.reduce((s, q) => s + (!q.open && d.a[S.f.keys.indexOf(q.key)] ? q.points : 0), 0);
  const bandOf = (t) => t >= S.index.bands.likely ? "Likely" : t >= S.index.bands.possible ? "Possible" : "Unlikely";
  function chance(t) {
    const c = S.index.chance.likely, s = c.sums;
    if (t <= s[0]) return c.share[0];
    for (let i = 1; i < s.length; i++) if (t <= s[i]) return c.share[i - 1] + (c.share[i] - c.share[i - 1]) * (t - s[i - 1]) / (s[i] - s[i - 1]);
    return c.share[s.length - 1];
  }

  function renderDay() {
    const d = S.f.days[S.day], ans = answers(d), t = total(ans), Q = S.index.questions;
    const openPts = Q.reduce((s, q) => s + (ans[q.key] == null ? q.points : 0), 0);
    $("ds-date").textContent = fmtDate(d.t);
    $("ds-sum").textContent = t + " of 23";
    $("ds-sum-s").textContent = openPts ? `Up to ${t + openPts} if the unanswered questions are yes` : "Every question answered";
    $("ds-band").textContent = bandOf(t);
    $("ds-band-s").textContent = openPts && bandOf(t + openPts) !== bandOf(t) ? `${bandOf(t + openPts)} if the unanswered questions are yes` : "0-5 unlikely, 6-7 possible, 8+ likely";
    const ticked = Q.some((q) => q.open && S.ticks[q.key]);
    const m = modelSum(d), c = S.index.chance.likely;
    $("ds-chance").textContent = Math.round(chance(m) * 100) + "%";
    $("ds-chance-s").textContent = `Past winters at ${m} model points; long-run average ${Math.round(c.base_rate * 100)}%` + (ticked ? ". Your ticks are not in this number: it was only measured without them" : "");
    const snowPts = Q.filter((q) => q.group === "snowpack").reduce((s, q) => s + (ans[q.key] ? q.points : 0), 0);
    $("ds-layer").innerHTML = `<b>${esc(S.index.sites[S.site])}, ${fmtDate(d.t)}.</b> ${Math.round(d.hs)} cm of snow. ` +
      (d.layer ? `Deep weak layer in the model: ${GRAIN[d.layer.grain] || esc(d.layer.grain)} ${Math.round(d.layer.depth_cm)} cm down.` : "No weak layer 80 cm or more down in the model.") +
      (snowPts >= S.index.bands.trigger_note ? " The paper notes that with 3 or more snowpack points, triggered deep slab avalanches are possible." : "");
    let html = "", g = null;
    Q.forEach((q) => {
      if (q.group !== g) { g = q.group; html += `<tr class="grp"><td colspan="4">${GROUP[g]}</td></tr>`; }
      const a = ans[q.key];
      const cell = q.open
        ? `<label><input type="checkbox" data-k="${q.key}" ${S.ticks[q.key] ? "checked" : ""}> ${a ? '<span class="ds-yes">Yes</span>' : a === 0 ? '<span class="ds-no">No (no deep weak layer)</span>' : '<span class="ds-open">Not answered</span>'}</label>`
        : a == null ? '<span class="ds-open">Not answered</span>' : a ? '<span class="ds-yes">● Yes</span>' : '<span class="ds-no">○ No</span>';
      html += `<tr><td>${esc(q.text)}</td><td>${cell}</td><td class="n">${a ? "+" + q.points : "0"} <span class="muted">of ${q.points}</span></td><td class="small">${source(q.key, d)}</td></tr>`;
    });
    $("ds-table").querySelector("tbody").innerHTML = html;
    $("ds-table").querySelectorAll("input[type=checkbox]").forEach((el) => el.addEventListener("change", () => { S.ticks[el.dataset.k] = el.checked; renderDay(); }));
    $("ds-slider").value = S.day;
    document.querySelectorAll("#ds-chart rect.bar").forEach((r, i) => r.setAttribute("opacity", i === S.day ? "1" : "0.55"));
    const cur = $("ds-cursor");
    if (cur) { const x = cur.dataset.x0 * 1 + S.day * cur.dataset.step; cur.setAttribute("x1", x); cur.setAttribute("x2", x); }
  }

  function renderChart() {
    const days = S.f.days, n = days.length, Wd = 1000, H = 190, L = 34, R = 8, T = 10, B = 24, maxY = 10;
    const step = (Wd - L - R) / Math.max(n, 1), y = (v) => T + (H - T - B) * (1 - v / maxY);
    let s = `<svg viewBox="0 0 ${Wd} ${H}" role="img" aria-label="Daily points through the season">`;
    [0, 2, 4, 6, 8, 10].forEach((v) => { s += `<line x1="${L}" x2="${Wd - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)" stroke-width="1"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`; });
    [[S.index.bands.possible, "possible"], [S.index.bands.likely, "likely"]].forEach(([v, w]) => { s += `<line x1="${L}" x2="${Wd - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--text-secondary)" stroke-width="1" stroke-dasharray="4 3"/><text x="${Wd - R}" y="${y(v) - 4}" text-anchor="end">${w} (${v})</text>`; });
    days.forEach((d, i) => {
      const m = modelSum(d), x = L + i * step;
      if (m > 0) s += `<rect class="bar" x="${x + 0.5}" y="${y(m)}" width="${Math.max(step - 1, 1)}" height="${y(0) - y(m)}" fill="var(--series-1)" opacity="0.55"/>`;
      else s += `<rect class="bar" x="${x}" y="${y(0)}" width="0" height="0"/>`;
      if (d.t.slice(8) === "01") s += `<text x="${x}" y="${H - 6}">${new Date(d.t + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", timeZone: "UTC" })}</text>`;
    });
    s += `<line id="ds-cursor" data-x0="${L + step / 2}" data-step="${step}" y1="${T}" y2="${y(0)}" stroke="var(--text-primary)" stroke-width="1"/>`;
    s += `<rect id="ds-hit" x="${L}" y="${T}" width="${Wd - L - R}" height="${H - T - B}" fill="transparent" style="cursor:pointer"/></svg>`;
    $("ds-chart").innerHTML = s;
    const hit = $("ds-hit"), tip = $("ds-tip");
    const at = (ev) => { const b = hit.getBoundingClientRect(); return Math.min(n - 1, Math.max(0, Math.floor((ev.clientX - b.left) / b.width * n))); };
    hit.addEventListener("mousemove", (ev) => { const d = days[at(ev)]; tip.style.display = "block"; tip.style.left = ev.clientX + 12 + "px"; tip.style.top = ev.clientY + 12 + "px"; tip.textContent = `${fmtDate(d.t)}: ${modelSum(d)} points`; });
    hit.addEventListener("mouseleave", () => { tip.style.display = "none"; });
    hit.addEventListener("click", (ev) => { S.day = at(ev); renderDay(); });
  }

  async function load() {
    const name = S.index.files[S.site][S.season];
    S.f = await getJSON("research-data/deep_slab/" + name);
    S.day = S.f.days.length - 1;
    $("ds-slider").max = S.f.days.length - 1;
    $("ds-meta").textContent = `${S.index.label} Run ${S.f.run_id}, model ${S.f.genome_hash}, weather ${S.f.forcing_hash}, pits the run started from: ${S.f.profile_ids.length ? S.f.profile_ids.join(", ") : "none"}. Tool ${S.f.tool}.`;
    renderChart(); renderDay();
  }
  function fillSeasons() {
    const seasons = Object.keys(S.index.files[S.site]).sort();
    if (!seasons.includes(S.season)) S.season = seasons[seasons.length - 1];
    $("ds-season").innerHTML = seasons.map((s) => `<option${s === S.season ? " selected" : ""}>${esc(s)}</option>`).join("");
  }
  async function init() {
    S.index = await getJSON("research-data/deep_slab/index.json");
    const sites = Object.keys(S.index.sites);
    S.site = sites[0];
    $("ds-site").innerHTML = sites.map((p) => `<option value="${esc(p)}">${esc(S.index.sites[p])}</option>`).join("");
    fillSeasons();
    $("ds-site").addEventListener("change", (e) => { S.site = e.target.value; fillSeasons(); load(); });
    $("ds-season").addEventListener("change", (e) => { S.season = e.target.value; load(); });
    $("ds-slider").addEventListener("input", (e) => { S.day = +e.target.value; renderDay(); });
    $("ds-prev").addEventListener("click", () => { S.day = Math.max(0, S.day - 1); renderDay(); });
    $("ds-next").addEventListener("click", () => { S.day = Math.min(S.f.days.length - 1, S.day + 1); renderDay(); });
    await load();
  }
  init().catch((e) => { $("ds-layer").textContent = "Could not load the deep slab files: " + e.message; });
})();
