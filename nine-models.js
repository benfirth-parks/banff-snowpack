// The main model's 3-day forecast on each of nine weather models (ADR-611): how far they are apart, on the Today page.
// Reads `models` of the newest issue in <season>_main_forecasts.json (ops/model_runs.py). Display only.
"use strict";
{
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const WORD = { 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine" };
  const cm = (v) => Math.round(v);

  // the numbers of one plot, or null: old files have no `models`, and a spread older than the forecast shown is never drawn
  function summary(issue) {
    const m = issue && issue.models;
    if (!m || m.issue !== issue.issue || !Array.isArray(m.runs) || m.runs.length < 5) return null;
    const last = m.leads_h.length - 1, runs = m.runs.slice().sort((a, b) => b.hs[last] - a.hs[last]);
    const site = issue.P && issue.P.length ? issue.P[issue.P.length - 1].hs : null;
    return { runs, leads: m.leads_h, last, lo: cm(runs[runs.length - 1].hs[last]), hi: cm(runs[0].hs[last]), site };
  }

  // one dot per model on a depth axis (dots at the same whole centimetre stack); the line is the site's own forecast
  function strip(s) {
    const W = 260, R = 4.5, STEP = 11, PAD = 12;
    const all = [s.lo, s.hi, ...(s.site == null ? [] : [cm(s.site)])], a = Math.min(...all), b = Math.max(...all);
    const mid = (a + b) / 2, span = Math.max(b - a, 10), x = (v) => PAD + (W - 2 * PAD) * ((v - mid) / span + 0.5);
    const near = [], dots = s.runs.slice().reverse().map((r) => {
      const px = x(cm(r.hs[s.last]));
      let k = 0;
      while (near.some((o) => o.k === k && Math.abs(o.px - px) < 2 * R + 1)) k += 1;
      near.push({ px, k });
      return { r, px, k };
    });
    const top = Math.max(...dots.map((d) => d.k)), base = 18 + top * STEP, H = base + 24;
    const sx = s.site == null ? null : x(cm(s.site));
    return `<svg class="nm-strip" viewBox="0 0 ${W} ${H}" role="img" aria-label="Snow depth in 3 days on each weather model: ${esc(s.runs.map((r) => `${r.label} ${cm(r.hs[s.last])} cm`).join(", "))}${sx == null ? "" : `; the site's forecast ${cm(s.site)} cm`}">` +
      `<line class="nm-axis" x1="0" x2="${W}" y1="${base + 8}" y2="${base + 8}"/>` +
      (sx == null ? "" : `<line class="nm-site" x1="${sx.toFixed(1)}" x2="${sx.toFixed(1)}" y1="4" y2="${base + 8}"/>`) +
      dots.map((d) => `<g><title>${esc(d.r.label)} (${esc(d.r.from)}): ${cm(d.r.hs[s.last])} cm</title><circle class="nm-hit" cx="${d.px.toFixed(1)}" cy="${base - d.k * STEP}" r="9"/><circle class="nm-dot" cx="${d.px.toFixed(1)}" cy="${base - d.k * STEP}" r="${R}"/></g>`).join("") +
      [...new Set([s.lo, s.hi])].map((v) => `<text class="nm-lab" x="${x(v).toFixed(1)}" y="${H - 3}" text-anchor="middle">${v}</text>`).join("") + "</svg>";
  }

  function html(issue) {
    const s = summary(issue);
    if (!s) return "";
    const n = WORD[s.runs.length] || String(s.runs.length);
    const head = s.lo === s.hi ? `${n} weather models all put the depth in 3 days at ${s.lo} cm.`
      : `${n} weather models put the depth in 3 days between <b>${s.lo} and ${s.hi} cm</b>.`;
    return `<div class="nm"><p>${head}</p>${strip(s)}
  <p class="nm-key"><span class="nm-k-dot"></span>one model${s.site == null ? "" : `<span class="nm-k-line"></span>the forecast used here, ${cm(s.site)} cm`}</p>
  <p class="nm-key">On past winters at the Banff plots, the real depth ended outside the nine models' range about half the time.</p>
  <details><summary>Each model</summary><table><thead><tr><th>Depth, cm</th>${s.leads.map((h) => `<th>${h} h</th>`).join("")}</tr></thead>
  <tbody>${s.runs.map((r) => `<tr><th scope="row">${esc(r.label)}<span>${esc(r.from)}</span></th>${r.hs.map((v) => `<td>${cm(v)}</td>`).join("")}</tr>`).join("")}</tbody></table></details></div>`;
  }

  const api = { summary, html };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.NineModels = api;
}
