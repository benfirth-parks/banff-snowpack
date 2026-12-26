// Research notes page (research.html): charts, tables and the genome view. Numbers come from the lab's reports;
// the genome comes from research-genome.js (scripts/build_research_genome.py). The data files read are
// research-data/updates.json, the daily "Latest updates" (ADR-340), and research-data/model_changes.json, the scores
// before and after each main model change (ADR-530); both are checked by src/snowagent/web/research_updates.py.
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const tip = document.getElementById("tooltip");
  function showTip(e, html) {
    tip.innerHTML = html; tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + 14, y = e.clientY + 14;
    if (x + w > innerWidth - 8) x = e.clientX - w - 14;
    if (y + h > innerHeight - 8) y = e.clientY - h - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tip.hidden = true; };
  function bindTips(root) {
    root.querySelectorAll("[data-tip]").forEach((el) => {
      el.addEventListener("pointermove", (e) => showTip(e, el.getAttribute("data-tip")));
      el.addEventListener("pointerleave", hideTip);
    });
  }
  function draw(id, fn, aspect, maxH = 440) {
    const box = document.getElementById(id);
    if (!box) return;
    const render = () => {
      const W = Math.max(280, box.clientWidth), H = Math.round(Math.min(maxH, Math.max(200, W * aspect)));
      box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" xmlns="${NS}">${fn(W, H)}</svg>`;
      bindTips(box);
    };
    render();
    new ResizeObserver(() => { if (Math.abs(box.clientWidth - (box.firstChild?.getAttribute("width") | 0)) > 4) render(); }).observe(box);
  }
  const C = { plain: "var(--text-muted)", sp: "var(--series-1)", cv: "var(--series-2)" };

  // ---- progress: lead over plain SNOWPACK, locked winters 2023-26 (68 Banff pits) ----
  const D0 = Date.UTC(2026, 9, 1);
  const d = (m, dd) => (Date.UTC(2026, m - 1, dd) - D0) / 864e5;
  const M = [ // date, label, series, score, plain, estimated
    [d(10, 8), "8 Oct", "Second training run tunes SNOWPACK's settings", "sp", 51.9, 50.6],
    [d(10, 11), "11 Oct", "Third run, new weak-layer settings (stricter weak-layer rule)", "sp", 51.4, 49.6],
    [d(10, 20), "20 Oct", "Fourth run, depth hoar settings", "sp", 51.5, 49.6],
    [d(10, 23), "22 Oct", "Fairer weak-layer rule: settings tuning no longer beats plain SNOWPACK", "sp", 56.1, 56.1],
    [d(10, 24), "24 Oct", "SNOWPACK takes new snow from the snow-depth sensor", "sp", 56.9, 55.7],
    [d(10, 25), "25 Oct", "New-snow check: fewer false weak layers in fresh snow", "sp", 59.3, 56.1],
    [d(10, 26), "26 Oct", "Snowfall fix for older Goat's Eye weather (best SNOWPACK setup)", "sp", 59.4, 56.1],
    [d(11, 19), "19 Nov", "Best tuned SNOWPACK agent, new score weights", "sp", 58.8, 55.5],
    [d(11, 20), "20 Nov", "Carver, our own model, first version", "cv", 61.4, 55.5],
    [d(11, 27), "27 Nov", "Carver after the new-snow facet fix, corrected pits", "cv", 63.3, 55.3],
    [d(11, 30), "30 Nov", "Small buried surface hoar read as facets", "cv", 62.9, 55.3],
    [d(12, 2), "2 Dec", "Weather-only training, plus the learned hardness fix", "cv", 62.9, 55.3, true],
    [d(12, 4), "4 Dec", "Snow from the last pit settles more slowly", "cv", 63.2, 55.3, true],
    [d(12, 9), "9 Dec", "Retrain learning the fragments rule and the 20 cm facet split (after the 5-6 Dec rules)", "cv", 64.5, 56.1],
  ];
  const sign = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1);
  document.querySelector("#tb-milestones tbody").innerHTML = M.map((r) =>
    `<tr><td class="l">${r[1]}</td><td class="l">${esc(r[2])}${r[6] ? " <span class=\"muted\">(estimate)</span>" : ""}</td>` +
    `<td class="n">${r[4].toFixed(1)}</td><td class="n">${r[5].toFixed(1)}</td><td class="n"><b>${sign(r[4] - r[5])}</b></td></tr>`).join("");
  const ticks = [[d(10, 1), "1 Oct"], [d(10, 15), "15 Oct"], [d(11, 1), "1 Nov"], [d(11, 15), "15 Nov"], [d(12, 1), "1 Dec"]];
  const xr = [d(10, 4), d(12, 13)];

  draw("ch-lead", (W, H) => {
    const m = { l: 36, r: 16, t: 18, b: 26 };
    const x = (v) => m.l + (v - xr[0]) / (xr[1] - xr[0]) * (W - m.l - m.r);
    const y = (v) => H - m.b - (v + 0.5) / 10.5 * (H - m.t - m.b);
    let g = "";
    [0, 2, 4, 6, 8].forEach((v) => { g += `<line class="${v ? "gridline" : "baseline"}" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v ? "+" + v : 0}</text>`; });
    ticks.forEach((t, i) => { if (W < 520 && i % 2) return; g += `<text x="${x(t[0])}" y="${H - 6}" text-anchor="middle">${t[1]}</text>`; });
    let line = "";
    M.forEach((p, i) => { const L = p[4] - p[5]; line += i ? ` H${x(p[0])} V${y(L)}` : `M${x(p[0])},${y(L)}`; });
    line += ` H${x(d(12, 12))}`;
    g += `<path d="${line} V${y(0)} H${x(M[0][0])} Z" fill="color-mix(in srgb, var(--series-2) 10%, transparent)"/>`;
    g += `<path d="${line}" fill="none" stroke="var(--text-secondary)" stroke-width="2" opacity="0.6"/>`;
    M.forEach((p) => {
      const L = p[4] - p[5], cx = x(p[0]), cy = y(L), col = C[p[3]];
      g += `<circle cx="${cx}" cy="${cy}" r="5" fill="${p[6] ? "var(--surface-1)" : col}" stroke="${p[6] ? col : "var(--surface-1)"}" stroke-width="2"/>`;
      g += `<circle cx="${cx}" cy="${cy}" r="13" fill="transparent" data-tip="${esc(`<div class="tv">${sign(L)} points ahead</div><div>${p[1]}: ${p[2]}${p[6] ? " (estimate)" : ""}</div>`)}"/>`;
    });
    g += `<text class="lab" x="${x(M[6][0]) + 8}" y="${y(3.3) - 10}">Snowfall fixes +3.3</text>`;
    g += `<text class="lab" x="${x(M[9][0]) - 8}" y="${y(8.0) - 12}" text-anchor="end">Carver +8.0</text>`;
    if (W >= 560) g += `<text class="ink" x="${x(d(10, 23)) + 10}" y="${y(0) + 4}">Score rule changed</text>`;
    return g;
  }, 0.36);

  draw("ch-raw", (W, H) => {
    const m = { l: 36, r: 16, t: 22, b: 26 };
    const x = (v) => m.l + (v - xr[0]) / (xr[1] - xr[0]) * (W - m.l - m.r);
    const y = (v) => H - m.b - (v - 47) / (77 - 47) * (H - m.t - m.b);
    const cuts = [d(10, 9), d(10, 22), d(11, 19)];
    let g = "";
    [[xr[0], cuts[0]], [cuts[1], cuts[2]]].forEach(([a, b]) => { g += `<rect x="${x(a)}" y="${m.t}" width="${x(b) - x(a)}" height="${H - m.t - m.b}" fill="var(--grid)" opacity="0.45"/>`; });
    [50, 55, 60, 65, 70, 75].forEach((v) => { g += `<line class="gridline" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`; });
    const rx = x(d(11, 19)), rr = W - m.r;
    g += `<rect x="${rx}" y="${y(72)}" width="${rr - rx}" height="${y(67) - y(72)}" fill="color-mix(in srgb, var(--series-2) 14%, transparent)"/>`;
    g += `<text class="lab" x="${rr - 6}" y="${y(74) + 4}" text-anchor="end">Second pit, same day: 67-72</text>`;
    g += `<line x1="${rx}" x2="${rr}" y1="${y(61)}" y2="${y(61)}" stroke="var(--text-secondary)" stroke-dasharray="5 4"/>`;
    if (W >= 520) g += `<text class="ink" x="${rr - 6}" y="${y(61) + 16}" text-anchor="end">Pit vs pit, 3 days apart: 61</text>`;
    if (W >= 640) [[cuts[0], "Stricter rule"], [cuts[1], "Fairer rule"], [cuts[2], "New weights"]].forEach(([v, t]) => { g += `<text class="ink" x="${x(v) + 4}" y="${m.t - 6}">${t}</text>`; });
    ticks.forEach((t, i) => { if (W < 520 && i % 2) return; g += `<text x="${x(t[0])}" y="${H - 6}" text-anchor="middle">${t[1]}</text>`; });
    const series = {
      plain: M.map((r) => [r[0], r[5], false]),
      sp: M.filter((r) => r[3] === "sp").map((r) => [r[0], r[4], false]),
      cv: M.filter((r) => r[3] === "cv").map((r) => [r[0], r[4], !!r[6]]),
    };
    const names = { plain: "Plain SNOWPACK", sp: "Best SNOWPACK-based", cv: "Carver" };
    Object.entries(series).forEach(([k, pts]) => {
      let p = "";
      pts.forEach((q, i) => { const brk = i && cuts.some((c) => pts[i - 1][0] < c && q[0] >= c); p += (i === 0 || brk ? "M" : "L") + x(q[0]) + "," + y(q[1]) + " "; });
      g += `<path d="${p}" fill="none" stroke="${C[k]}" stroke-width="2"/>`;
      pts.forEach((q) => {
        g += `<circle cx="${x(q[0])}" cy="${y(q[1])}" r="4.5" fill="${q[2] ? "var(--surface-1)" : C[k]}" stroke="${q[2] ? C[k] : "var(--surface-1)"}" stroke-width="2"/>`;
        g += `<circle cx="${x(q[0])}" cy="${y(q[1])}" r="11" fill="transparent" data-tip="${esc(`<div class="tv">${q[1].toFixed(1)}</div><div>${names[k]}${q[2] ? " (estimate)" : ""}</div>`)}"/>`;
      });
    });
    return g;
  }, 0.42);

  // ---- pit against pit ----
  const PP = [["up to 3", 24, 61.3], ["3 to 7", 60, 59.8], ["7 to 10", 68, 58.3], ["10 to 14", 556, 61.6], ["14 to 21", 828, 56.6]];
  draw("ch-ceiling", (W, H) => {
    const m = { l: 36, r: 16, t: 14, b: 40 };
    const bw = (W - m.l - m.r) / PP.length;
    const y = (v) => H - m.b - (v - 40) / (75 - 40) * (H - m.t - m.b);
    let g = "";
    [40, 50, 60, 70].forEach((v) => { g += `<line class="${v === 40 ? "baseline" : "gridline"}" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`; });
    PP.forEach((p, i) => {
      const x0 = m.l + i * bw + bw * 0.2, w = bw * 0.6;
      g += `<path d="M${x0},${y(40)} V${y(p[2]) + 4} q0,-4 4,-4 H${x0 + w - 4} q4,0 4,4 V${y(40)} Z" fill="var(--series-1)" data-tip="${esc(`<div class="tv">${p[2]}</div><div>${p[0]} days apart, ${p[1]} pairs</div>`)}"/>`;
      g += `<text class="ink" x="${x0 + w / 2}" y="${y(p[2]) - 6}" text-anchor="middle">${p[2]}</text>`;
      const lab = W < 560 ? p[0].replace("up to ", "≤").replace(" to ", "-") + " d" : p[0] + " days";
      g += `<text x="${x0 + w / 2}" y="${H - 22}" text-anchor="middle">${lab}</text><text x="${x0 + w / 2}" y="${H - 8}" text-anchor="middle">${W < 560 ? "n=" + p[1] : p[1] + " pairs"}</text>`;
    });
    g += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(64.7)}" y2="${y(64.7)}" stroke="var(--series-2)" stroke-width="2" stroke-dasharray="6 4"/>`;
    g += `<text class="lab" x="${W - m.r}" y="${y(70.5)}" text-anchor="end">- - Main model 64.7 (winters it trained on)</text>`;
    return g;
  }, 0.34, 300);

  // ---- instability graph vs skier index at pits (2026-12-06 check, 376 open-winter pits with a break) ----
  const SKS = [["sk", "Skier index", "var(--series-1)"], ["gr", "Instability graph (Swiss number)", "var(--series-2)"],
    ["dp", "Depth alone", "var(--text-muted)"], ["ch", "Random pick", null]];
  const SK = [ // plot, pits, skier index, graph, depth alone, chance
    ["Bow Summit", 144, 52.8, 27.2, 47.6, 34.9], ["Goat's Eye", 136, 62.7, 28.9, 60.8, 33.1],
    ["Parker Ridge", 64, 56.2, 47.4, 55.5, 30.0], ["Simpson", 32, 62.5, 13.5, 50.0, 27.8], ["All plots", 376, 57.8, 30.1, 53.9, 32.8]];
  document.querySelector("#tb-skier tbody").innerHTML = SK.map((r) => {
    const t = (v, b) => `<td class="n">${b ? "<b>" : ""}${Math.round(v)}%${b ? "</b>" : ""}</td>`;
    return `<tr><td class="l">${r[0]} (${r[1]})</td>${t(r[2], true)}${t(r[3])}${t(r[4])}${t(r[5])}</tr>`;
  }).join("");
  draw("ch-skier", (W, H) => {
    const m = { l: W < 520 ? 96 : 120, r: 20, t: 8, b: 26 };
    const rh = (H - m.t - m.b) / SK.length, x = (v) => m.l + v / 70 * (W - m.l - m.r);
    let g = "";
    [0, 20, 40, 60].forEach((v) => { g += `<line class="${v ? "gridline" : "baseline"}" x1="${x(v)}" x2="${x(v)}" y1="${m.t}" y2="${H - m.b}"/><text x="${x(v)}" y="${H - 8}" text-anchor="middle">${v}%</text>`; });
    SK.forEach((r, i) => {
      const cy = m.t + (i + 0.5) * rh, all = i === SK.length - 1;
      if (all) g += `<line class="gridline" x1="8" x2="${W - m.r}" y1="${m.t + i * rh}" y2="${m.t + i * rh}"/>`;
      g += `<text class="${all ? "lab" : "ink"}" x="${m.l - 10}" y="${cy + 4}" text-anchor="end">${esc(r[0])}</text>`;
      const vals = r.slice(2);
      g += `<line x1="${x(Math.min(...vals))}" x2="${x(Math.max(...vals))}" y1="${cy}" y2="${cy}" stroke="var(--grid)" stroke-width="2"/>`;
      [3, 2, 0, 1].forEach((k) => { // draw order: chance, depth, skier, graph
        const v = vals[k], s = SKS[k], cx = x(v);
        g += s[2] ? `<circle cx="${cx}" cy="${cy}" r="6" fill="${s[2]}" stroke="var(--surface-1)" stroke-width="2"/>`
          : `<circle cx="${cx}" cy="${cy}" r="5" fill="var(--surface-1)" stroke="var(--text-muted)" stroke-width="2"/>`;
        g += `<circle cx="${cx}" cy="${cy}" r="11" fill="transparent" data-tip="${esc(`<div class="tv">${Math.round(v)}%</div><div>${s[1]}, ${r[0]} (${r[1]} pits)</div>`)}"/>`;
        if (all && k < 2) g += `<text class="lab" x="${cx}" y="${cy - 11}" text-anchor="middle">${Math.round(v)}%</text>`;
      });
    });
    return g;
  }, 0.3, 260);

  // ---- score weights ----
  const PARTS = [["Snow depth", "var(--series-5)"], ["Layering", "var(--series-1)"], ["Weak layers", "var(--series-2)"], ["Honest confidence", "var(--series-4)"], ["Steadiness", "var(--series-3)"]];
  const WT = [["Until 19 Nov", [20, 30, 25, 15, 10]], ["From 19 Nov", [10, 35, 30, 15, 10]]];
  draw("ch-weights", (W, H) => {
    const m = { l: W < 520 ? 84 : 100, r: 8, t: 8, b: 8 };
    const rh = (H - m.t - m.b) / WT.length;
    let g = "";
    WT.forEach(([lab, ws], r) => {
      let x0 = m.l; const y0 = m.t + r * rh + rh * 0.18, h = rh * 0.64, tw = W - m.l - m.r;
      g += `<text class="ink" x="${m.l - 8}" y="${y0 + h / 2 + 4}" text-anchor="end">${lab}</text>`;
      ws.forEach((w, i) => {
        const bw = tw * w / 100 - 2;
        g += `<rect x="${x0}" y="${y0}" width="${bw}" height="${h}" rx="3" fill="${PARTS[i][1]}" data-tip="${esc(`<div class="tv">${w}%</div><div>${PARTS[i][0]}</div>`)}"/>`;
        if (bw > (PARTS[i][0].length + 5) * 6.6 + 10) g += `<text x="${x0 + 6}" y="${y0 + h / 2 + 4}" style="fill:#fff">${PARTS[i][0]} ${w}%</text>`;
        else if (bw > 22) g += `<text x="${x0 + bw / 2}" y="${y0 + h / 2 + 4}" text-anchor="middle" style="fill:#fff">${w}</text>`;
        x0 += bw + 2;
      });
    });
    return g;
  }, 0.16);

  // ---- points lost by part ----
  const LOSS = [["Layering", 16.0, 16.3], ["Weak layers", 9.5, 9.0], ["Honest confidence", 5.5, 6.8], ["Snow depth", 4.3, 6.0]];
  draw("ch-loss", (W, H) => {
    const m = { l: 120, r: 30, t: 6, b: 22 };
    const rh = (H - m.t - m.b) / LOSS.length, x = (v) => m.l + v / 18 * (W - m.l - m.r);
    let g = "";
    [0, 5, 10, 15].forEach((v) => { g += `<line class="${v ? "gridline" : "baseline"}" x1="${x(v)}" x2="${x(v)}" y1="${m.t}" y2="${H - m.b}"/><text x="${x(v)}" y="${H - 6}" text-anchor="middle">${v}</text>`; });
    LOSS.forEach((r, i) => {
      const y0 = m.t + i * rh + rh * 0.14, h = rh * 0.34;
      g += `<text class="ink" x="${m.l - 8}" y="${y0 + h + 4}" text-anchor="end">${r[0]}</text>`;
      [[r[1], "var(--series-1)", "Banff"], [r[2], "var(--series-3)", "Parker Ridge"]].forEach(([v, col, site], j) => {
        const yy = y0 + j * (h + 2);
        g += `<rect x="${x(0)}" y="${yy}" width="${x(v) - x(0)}" height="${h}" rx="3" fill="${col}" data-tip="${esc(`<div class="tv">${v.toFixed(1)} points lost</div><div>${r[0]}, ${site}</div>`)}"/>`;
        g += `<text class="ink" x="${x(v) + 4}" y="${yy + h - 2}">${v.toFixed(1)}</text>`;
      });
    });
    return g;
  }, 0.62);
  document.getElementById("ch-loss").insertAdjacentHTML("afterend",
    '<div class="legend"><span class="key"><span class="dot" style="background:var(--series-1)"></span>Banff (score 64.7)</span><span class="key"><span class="dot" style="background:var(--series-3)"></span>Parker Ridge (61.8)</span></div>');

  const MON = [["Nov", 54.4], ["Dec", 66.6], ["Jan", 65.5], ["Feb", 67.3], ["Mar", 64.6], ["Apr", 56.3]];
  draw("ch-month", (W, H) => {
    const m = { l: 30, r: 8, t: 14, b: 22 };
    const bw = (W - m.l - m.r) / MON.length, y = (v) => H - m.b - (v - 40) / (72 - 40) * (H - m.t - m.b);
    let g = "";
    [40, 50, 60, 70].forEach((v) => { g += `<line class="${v === 40 ? "baseline" : "gridline"}" x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${m.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`; });
    MON.forEach((p, i) => {
      const x0 = m.l + i * bw + bw * 0.18, w = bw * 0.64, weak = p[1] < 60;
      g += `<path d="M${x0},${y(40)} V${y(p[1]) + 4} q0,-4 4,-4 H${x0 + w - 4} q4,0 4,4 V${y(40)} Z" fill="${weak ? "var(--series-2)" : "var(--series-1)"}" data-tip="${esc(`<div class="tv">${p[1]}</div><div>${p[0]}, Banff, training winters</div>`)}"/>`;
      g += `<text class="ink" x="${x0 + w / 2}" y="${y(p[1]) - 5}" text-anchor="middle">${p[1]}</text><text x="${x0 + w / 2}" y="${H - 6}" text-anchor="middle">${p[0]}</text>`;
    });
    return g;
  }, 0.62);

  // ---- changes tried ----
  const CH = [
    ["Oct", "Tuning SNOWPACK's physics settings (six training runs)", "+1 to +2 at first; gone under the fairer score. Plateaued by late November.", "no"],
    ["Oct", "Correcting the GFS forecast (colder, drier than real)", "Helped depth in only 7 of 15 held-out plot-seasons.", "no"],
    ["Oct", "SNOWPACK: snowfall from the snow-depth sensor, new-snow check, snowfall fix", "Lead over plain SNOWPACK +3.3 on locked winters.", "yes"],
    ["Nov", "Our own model (process switches), later named Carver Daniels", "Lead +5.9, then +8.0 after the new-snow facet fix.", "yes"],
    ["Nov", "Depth hoar only near the ground (a field observer's rule)", "Kept: fewer false depth-hoar layers higher up.", "yes"],
    ["Nov", "Hard refrozen melt layers stay crusts, not facets", "Kept: fixed thin-pack false facets.", "yes"],
    ["Nov", "Pooling several agents into a group forecast", "No better than SNOWPACK alone.", "no"],
    ["Nov", "Test at Simpson after training without it", "Main model 52.7 vs SNOWPACK 50.9 and plain 47.1 at Simpson.", "yes"],
    ["Nov", "Test at Bald Hills (own weather station)", "Level with SNOWPACK there; no setting change.", "no"],
    ["30 Nov", "Small buried surface hoar treated as facets", "+0.8 on random held-out winters.", "yes"],
    ["30 Nov", "Learned corrections for weak layers and grain types", "Helped on training winters, lost on the locked ones.", "no"],
    ["1 Dec", "Training for weather-only forecasts (pits hidden)", "About +1 with no pit; ties when a pit exists.", "yes"],
    ["2 Dec", "Learned hardness fix (hardness only)", "+0.3 with a pit, +0.5 weather only, every locked winter better.", "yes"],
    ["2 Dec", "Correcting reanalysis temperatures 2 to 5 °C too cold", "Ties or losses in every version tried.", "no"],
    ["3 Dec", "Parker Ridge's own snowfall and sensor settings", "+0.8 to +1.9 at Parker on locked winters; weather-only +4.4.", "yes"],
    ["3 Dec", "Faster or slower settling, spring melt settings and labels (about 50 versions)", "No version beat the main model on held-out winters.", "no"],
    ["3 Dec", "Flagging runaway snow gauges", "+0.3 on Banff locked winters; data fix.", "yes"],
    ["4 Dec", "Snow from the last pit settles more slowly", "+0.3 Banff, +1.3 Parker on locked winters.", "yes"],
    ["5 Dec", "Retraining on layer matching", "Tie with the main model on held-out winters.", "no"],
    ["5 Dec", "Wet snow soaking down more slowly", "Worse everywhere (−2.5 to −4.3 weather only).", "no"],
    ["5 Dec", "Facets that persist; slow faceting low in the pack", "+0.4 weather only, Banff locked winters.", "yes"],
    ["5 Dec", "Thin melt layers merged; no extra facets in a warm pack", "+0.7 Banff, +0.6 Parker weather only, locked.", "yes"],
    ["6 Dec", "Crusts turn to facets after long spells under a strong gradient", "+0.5 Banff, +1.0 Parker weather only, locked.", "yes"],
    ["6 Dec", "Thin layers near the ground merged (bottom 15%)", "+0.3 Banff, +1.9 Parker weather only, locked. Softer versions retested 10 Dec: all lose.", "yes"],
    ["8 Dec", "Faster faceting after burial; facets near the surface on cold clear nights", "Banff −1.8 to −6.8 (closer to the bulletins, further from the pits).", "no"],
    ["8 Dec", "Cutting false weak layers in deep packs and after warm spells", "Lose at Parker (−0.3 to −4.1).", "no"],
    ["8 Dec", "A vote of seven model versions", "Tie; one blended profile loses about 3 points.", "no"],
    ["9 Dec", "Retrain learning the fragments-to-facets rule and a 20 cm facet split", "Locked: +0.4 / +0.7 Banff, +0.8 Parker weather only. Passed the random-winter check.", "yes"],
    ["9 Dec", "November fixes: warmer reanalysis air, warm ground melting early snow", "Tie or worse (Parker down to −5.7).", "no"],
    ["8-13 Dec", "Nine more retrains on the Mac (all new rules, wide starts, early season counted 3 times)", "All tie with the main model (within ±0.35).", "no"],
    ["12 Dec", "Storm-snow boost for 3-day forecasts; Goat's Eye depth scaled from the Sunshine sensor", "Both worse on past winters.", "no"],
    ["13 Dec", "Situational depth ranges; keeping the hardness contrast at crusts and depth hoar", "Both tie or lose.", "no"],
    ["13-17 Dec", "Parker Ridge's March 2024 warm spell: tree shade, meltwater stopping at crusts, less heat from warm calm air", "All tie on practice winters; kept switched off until this spring's Parker pits.", "wip"],
    ["14 Dec", "Regional map: snowfall on steep slopes (a real bug)", "Fixed version matches field pits no better.", "no"],
    ["15 Dec", "Warming only the coldest hours of the old reanalysis weather", "Ties at Banff, loses at Parker. Weather-correction line closed.", "no"],
    ["15 Dec", "Facets turning to depth hoar near the ground by size and depth", "+0.2 on practice winters, mixed on held-back ones: tie.", "no"],
    ["15 Dec", "Melt-layer and ice rules", "Ice closed; a warm-pack melt rule loses on held-back Banff and waits for spring pits.", "wip"],
    ["17 Dec", "Tuned SNOWPACK (Adriana Kensington) against the main model", "Main model wins at Banff by 5 to 6; Adriana wins only Parker with a pit.", "no"],
    ["17 Dec", "Small buried surface hoar rule off or gentler", "All lose; the rule stays.", "no"],
    ["19 Dec", "Two rules rewritten by hand (a weather-only second opinion; near-surface faceting)", "First wins on our score, ties on the published one; second much worse.", "no"],
    ["19 Dec", "Snow-depth sensor bare-ground offset", "Tie on past winters.", "no"],
    ["19 Dec", "Stuck Bow Summit gauge check (daily site weather)", "Catches the gauge stalled since 11 Dec; data fix.", "yes"],
    ["20 Dec", "Keeping the hardness step under facets", "Ties or slightly worse.", "no"],
  ];
  const TAG = { yes: '<span class="tag yes">On the site</span>', no: '<span class="tag no">Dropped</span>', wip: '<span class="tag wip">Testing</span>' };
  document.querySelector("#tb-changes tbody").innerHTML = CH.map((r) =>
    `<tr><td class="l">${r[0]}</td><td class="l">${esc(r[1])}</td><td class="l">${esc(r[2])}</td><td class="l">${TAG[r[3]]}</td></tr>`).join("");

  // ---- scores before and after each main model change (ADR-530) ----
  const CHANGES = fetch("research-data/model_changes.json", { cache: "no-cache" })
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
  const signed2 = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(2);
  function changeTable(c) {
    const span = (s) => (s.before === null ? "" : `${s.before.toFixed(1)} to <b>${s.after.toFixed(1)}</b> `) +
      `<span class="d">(${signed2(s.change)})</span>`;
    const measures = [["ours", "Our score"], ["published", "Published measure"]].filter(([k]) => c.scores.some((s) => s.measure === k));
    const cols = 2 * measures.length, gaps = [];
    const rows = [["Banff", "pit"], ["Banff", "weather"], ["Parker Ridge", "pit"], ["Parker Ridge", "weather"]].map(([plot, run]) => {
      const label = `${plot}, ${run === "pit" ? "from a pit" : "weather only"}`, name = `<td class="l">${label}</td>`;
      if (c.unchanged.some((u) => u.plot === plot && u.run === run)) return `<tr>${name}<td class="n none" colspan="${cols}">not affected by this change</td></tr>`;
      const mine = c.scores.filter((s) => s.plot === plot && s.run === run);
      if (!mine.length) { gaps.push(label); return ""; }
      const get = (measure, winters) => mine.find((s) => s.measure === measure && s.winters === winters);
      const cells = measures.map(([measure]) => {
        const all = get(measure, "all");
        if (all) return `<td class="n" colspan="2">${span(all)}<br><span class="d">past and check winters together</span></td>`;
        return ["past", "check"].map((w) => { const s = get(measure, w); return s ? `<td class="n">${span(s)}</td>` : '<td class="n none">not measured</td>'; }).join("");
      });
      return `<tr>${name}${cells.join("")}</tr>`;
    }).join("");
    if (measures.length < 2) gaps.push("the published measure");
    const notes = [c.before_label === "Previous version" ? "" : `Before: ${c.before_label}.`, c.note || "",
      gaps.length ? `Not measured for the site's version: ${gaps.join("; ")}.` : ""].filter(Boolean).join(" ");
    return `<div class="table-wrap"><table class="chg-t"><thead><tr><th class="l" rowspan="2">Run</th>${measures.map(([, t]) => `<th class="c" colspan="2">${t}</th>`).join("")}</tr>` +
      `<tr>${measures.map(() => '<th class="n">Past winters</th><th class="n">Check winters</th>').join("")}</tr></thead><tbody>${rows}</tbody></table></div>` +
      (notes ? `<p class="small">${esc(notes)}</p>` : "");
  }
  (function modelChanges() {
    const box = document.getElementById("chg-list");
    if (!box) return;
    const day = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });
    const one = (c) => `<div class="chg"><h4>${esc(c.title)} <span>${day(c.date)}</span></h4><p>${esc(c.text)}</p>${changeTable(c)}</div>`;
    CHANGES.then((D) => {
      const OPEN = 2, rest = D.changes.slice(OPEN);
      box.innerHTML = D.changes.slice(0, OPEN).map(one).join("") +
        (rest.length ? `<details><summary>Earlier changes (${rest.length})</summary>${rest.map(one).join("")}</details>` : "");
    }).catch(() => { box.innerHTML = '<p class="small">The scores could not be loaded.</p>'; });
  })();

  // ---- latest updates (ADR-340): one entry a day, written by the daily update ----
  (function updates() {
    const box = document.getElementById("up-list");
    if (!box) return;
    const KIND = { model: "Main model", settings: "Parameters", site: "This site", score: "Scores", check: "Verification", data: "Data", test: "Experiment" };
    const ORDER = Object.keys(KIND);
    const VERD = { kept: ["yes", "Adopted"], "no gain": ["no", "No improvement"], worse: ["no", "Degraded"], info: ["info", "Finding"], running: ["wip", "In progress"] };
    const day = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
    const val = (v) => (v === null || v === undefined ? "not in the model" : typeof v === "number" ? String(+v.toPrecision(4)) : String(v));
    const item = (it) => {
      const vd = it.verdict && VERD[it.verdict] ? (it.verdict === "kept" && it.kind !== "test" ? ["yes", "New"] : VERD[it.verdict]) : null;
      const v = vd ? `<span class="tag ${vd[0]}">${vd[1]}</span>` : "";
      return `<li><span class="up-k">${esc(KIND[it.kind] || it.kind)}</span><span class="up-t">${v}${it.important ? "<strong>" + esc(it.text) + "</strong>" : esc(it.text)}</span></li>`;
    };
    let changes = [];
    const entry = (d) => {
      const m = d.main_model;
      const chg = m.changed ? changes.find((c) => c.genome_id === m.genome_id) : null;
      const scores = chg ? `<details><summary>Scores before and after</summary>${changeTable(chg)}</details>` : "";
      let mm = `Main model: ${esc(m.name)}, parameter set ${esc(m.settings_fingerprint)}`;
      mm += m.changed ? `. <strong>Changed today</strong>${m.settings_changed.length ? ` (${m.settings_changed.length} parameter${m.settings_changed.length > 1 ? "s" : ""})` : ""}.` : ", unchanged.";
      const sets = m.settings_changed.length ? `<details><summary>Parameters changed</summary><ul>${m.settings_changed.map((c) =>
        `<li>${esc(c.label)}: ${esc(val(c.before))} to <strong>${esc(val(c.after))}</strong></li>`).join("")}</ul></details>` : "";
      const items = [...d.items].sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind));
      const top = items.filter((it) => it.important || it.kind !== "test");
      const rest = items.filter((it) => !(it.important || it.kind !== "test"));
      const more = rest.length ? `<details><summary>${rest.length} further experiment${rest.length > 1 ? "s" : ""}</summary><ul class="up-items">${rest.map(item).join("")}</ul></details>` : "";
      const refs = (d.references || []).length ? `<details><summary>References</summary><ul class="up-refs">${d.references.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></details>` : "";
      return `<div class="up-day"><h3>${day(d.date)}</h3><p class="up-mm">${mm}</p>${scores}${sets}<ul class="up-items">${top.map(item).join("")}</ul>${more}${refs}</div>`;
    };
    CHANGES.then((D) => { changes = D.changes; }, () => {})
      .then(() => fetch("research-data/updates.json", { cache: "no-cache" }))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((U) => {
        const days = U.days || [];
        if (!days.length) { box.innerHTML = '<p class="small">No updates yet.</p>'; return; }
        const OPEN = 3;
        box.innerHTML = days.slice(0, OPEN).map(entry).join("") + (days.length > OPEN
          ? `<details><summary>Earlier updates (${days.length - OPEN} day${days.length - OPEN > 1 ? "s" : ""})</summary>${days.slice(OPEN).map(entry).join("")}</details>` : "") +
          `<p class="small">${esc(U.label || "")}</p>`;
      })
      .catch(() => { box.innerHTML = '<p class="small">The latest updates could not be loaded.</p>'; });
  })();

  // ---- genome ----
  const G = window.RESEARCH_GENOME;
  if (!G) return;
  const GC = { switch: "var(--series-2)", snow: "var(--series-1)", settle: "var(--series-5)", facet: "var(--series-4)", nsf: "var(--series-4)",
    dh: "var(--series-3)", crust: "var(--series-5)", hoar: "var(--series-1)", new: "var(--series-3)", report: "var(--series-1)" };
  const isNum = (v) => typeof v === "number";
  const same = (a, b) => (isNum(a) && isNum(b) ? Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b)) : a === b);
  const idle = (g) => G.idle[g.k] && G.genes.find((o) => o.k === G.idle[g.k])?.now === "off";
  const fmt = (v, u) => {
    if (!isNum(v)) return esc(v);
    const a = Math.abs(v);
    const s = a !== 0 && a < 0.01 ? v.toExponential(1) : a < 10 ? (+v.toFixed(2)).toString() : a < 100 ? v.toFixed(1) : Math.round(v).toString();
    const unit = { "1": "", "-": "", K: " °C", "K m-1": " °C/m", h: " h", "K-1": "/°C", "kg m-3": " kg/m³", m: " m", "m s-1": " m/s",
      "m h-1": " m/h", hPa: " hPa", mm: " mm", d: " days", "W m-2": " W/m²", degC: " °C", "hand-hardness index": " steps" }[u] ?? "";
    if (u === "h" && v >= 72) return `${s} h (${Math.round(v / 24)} days)`;
    return u === "1" ? "×" + s : s + unit;
  };
  const moved = G.genes.filter((g) => !same(g.now, g.d) && !idle(g));
  const sinceNov = G.genes.filter((g) => !same(g.now, g.nov));
  const sw = G.genes.filter((g) => g.ch);
  const dials = G.genes.filter((g) => !g.ch);
  document.getElementById("g-sum").textContent =
    `${G.genes.length} genes: ${sw.length} switches and ${dials.length} dials. ${moved.length} have been moved away from the ` +
    `standard value (marked with a dot); ${sinceNov.length} changed since 30 November. Faded genes do nothing while ` +
    "their switch is off.";

  // ---- genome map: one picture, switches drawn as switches and dials as gauges ----
  const LOG = ["col_sh_growth_m_h", "col_round_hours", "col_facet_hours", "col_dh_hours"];
  const frac = (g, v) => Math.min(1, Math.max(0, LOG.includes(g.k) ? Math.log(v / g.min) / Math.log(g.max / g.min) : (v - g.min) / (g.max - g.min)));
  const isToggle = (g) => g.ch.length === 2 && g.ch.includes("off");
  const R = 29, CX = 36, CY = 36;
  const pt = (f, r) => [CX - r * Math.cos(Math.PI * f), CY - r * Math.sin(Math.PI * f)].map((n) => n.toFixed(1));
  const arc = (f0, f1, col, w, op = 1) => {
    const [x0, y0] = pt(f0, R), [x1, y1] = pt(f1, R);
    return f1 - f0 < 0.005 ? "" : `<path d="M${x0} ${y0}A${R} ${R} 0 0 1 ${x1} ${y1}" fill="none" stroke="${col}" stroke-width="${w}" stroke-linecap="butt" opacity="${op}"/>`;
  };
  const gauge = (g, pc) => {
    const fn = frac(g, g.now), fd = frac(g, g.d);
    const [tx0, ty0] = pt(fd, R - 7), [tx1, ty1] = pt(fd, R + 6), [nx, ny] = pt(fn, R - 3);
    return `<svg width="72" height="42" viewBox="0 0 72 42" aria-hidden="true">${arc(0, 1, "var(--grid)", 7)}${arc(0, fn, pc, 7, 0.55)}` +
      `<line x1="${tx0}" y1="${ty0}" x2="${tx1}" y2="${ty1}" stroke="var(--text-muted)" stroke-width="2"/>` +
      `<line x1="${CX}" y1="${CY}" x2="${nx}" y2="${ny}" stroke="var(--text-primary)" stroke-width="2.2" stroke-linecap="round"/>` +
      `<circle cx="${CX}" cy="${CY}" r="3.4" fill="var(--text-primary)"/></svg>`;
  };
  const toggle = (on, pc) => `<svg width="72" height="42" viewBox="0 0 72 42" aria-hidden="true">` +
    (on ? `<rect x="14" y="10" width="44" height="24" rx="12" fill="${pc}"/><circle cx="46" cy="22" r="9" fill="#fff"/>`
      : `<rect x="14.75" y="10.75" width="42.5" height="22.5" rx="11.25" fill="none" stroke="var(--text-muted)" stroke-width="1.5"/>` +
        `<circle cx="26" cy="22" r="7.5" fill="var(--text-muted)"/>`) + "</svg>";
  const choice = (g, pc) => {
    const n = g.ch.length, step = Math.min(16, 56 / Math.max(1, n - 1)), x0 = 36 - (step * (n - 1)) / 2;
    const dots = g.ch.map((c, i) => c === g.now
      ? `<circle cx="${(x0 + i * step).toFixed(1)}" cy="22" r="6.5" fill="${pc}"/>`
      : `<circle cx="${(x0 + i * step).toFixed(1)}" cy="22" r="3.6" fill="none" stroke="var(--text-muted)" stroke-width="1.4"/>`).join("");
    return `<svg width="72" height="42" viewBox="0 0 72 42" aria-hidden="true"><line x1="${x0}" y1="22" x2="${72 - x0}" y2="22" stroke="var(--grid)" stroke-width="2"/>${dots}</svg>`;
  };
  const tval = (g) => {
    if (g.ch) return g.now;
    if (g.u === "h" && g.now >= 72) return `${Math.round(g.now / 24)} days`;
    return fmt(g.now, g.u);
  };
  const tipOf = (g) => `<div class="tv">${esc(g.l)}</div><div style="max-width:280px;margin:2px 0 4px">${esc(g.x)}</div>` +
    `<div>${g.ch ? "Switch" : "Dial"} · now <strong>${fmt(g.now, g.u)}</strong> · standard ${fmt(g.d, g.u)}` +
    `${same(g.nov, g.now) ? "" : " · 30 Nov " + fmt(g.nov, g.u)}${g.ch ? " · choices: " + g.ch.map(esc).join(", ") : ` · range ${fmt(g.min, g.u)} to ${fmt(g.max, g.u)}`}</div>` +
    (idle(g) ? "<div><em>No effect: its switch is off.</em></div>" : "");
  const panels = G.groups.filter(([key]) => key !== "switch");
  document.getElementById("g-map").innerHTML = panels.map(([key, title]) => {
    const pc = GC[key], gs = G.genes.filter((g) => (g.p || g.g) === key);
    gs.sort((x, y) => (y.ch ? 1 : 0) - (x.ch ? 1 : 0));
    const ns = gs.filter((g) => g.ch).length, nd = gs.length - ns;
    const counts = [ns ? `${ns} switch${ns > 1 ? "es" : ""}` : "", nd ? `${nd} dial${nd > 1 ? "s" : ""}` : ""].filter(Boolean).join(", ");
    const tiles = gs.map((g) => {
      const pic = !g.ch ? gauge(g, pc) : isToggle(g) ? toggle(g.now !== "off", pc) : choice(g, pc);
      const mv = !same(g.now, g.d) && !idle(g);
      return `<div class="gm-t${idle(g) ? " idle" : ""}${mv ? " mv" : ""}" tabindex="0" role="button" aria-label="${esc(g.l)}: ${esc(tval(g))}" data-gk="${esc(g.k)}">` +
        `${pic}<div class="gm-v">${esc(tval(g))}</div><div class="gm-l">${esc(g.s || g.l)}</div></div>`;
    }).join("");
    return `<div class="gm-panel" style="--pc:${pc}"><h3>${esc(title)}<span class="gm-n">${counts}</span></h3><div class="gm-tiles">${tiles}</div></div>`;
  }).join("");
  const gmap = document.getElementById("g-map");
  const byK = Object.fromEntries(G.genes.map((g) => [g.k, g]));
  let pinned = null;
  gmap.querySelectorAll(".gm-t").forEach((el) => {
    const g = byK[el.dataset.gk];
    el.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse") showTip(e, tipOf(g)); });
    el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && pinned !== el) hideTip(); });
    const pin = () => {
      const r = el.getBoundingClientRect();
      showTip({ clientX: r.left + r.width / 2, clientY: r.bottom - 6 }, tipOf(g)); pinned = el;
    };
    el.addEventListener("click", (e) => { e.stopPropagation(); if (pinned === el) { hideTip(); pinned = null; } else pin(); });
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pin(); } });
    el.addEventListener("blur", () => { if (pinned === el) { hideTip(); pinned = null; } });
  });
  document.addEventListener("click", () => { if (pinned) { hideTip(); pinned = null; } });
  addEventListener("scroll", () => { if (pinned) { hideTip(); pinned = null; } }, { passive: true });
  const lc = "var(--series-2)";
  document.getElementById("gm-legend").innerHTML =
    `<span class="k">${toggle(true, lc).replace('width="72" height="42"', 'width="44" height="26"')}Switch, on</span>` +
    `<span class="k">${toggle(false, lc).replace('width="72" height="42"', 'width="44" height="26"')}Switch, off</span>` +
    `<span class="k">${choice({ ch: ["a", "b", "c"], now: "b" }, lc).replace('width="72" height="42"', 'width="44" height="26"')}Switch with a few choices</span>` +
    `<span class="k">${gauge({ k: "", min: 0, max: 1, d: 0.35, now: 0.7 }, lc).replace('width="72" height="42"', 'width="48" height="28"')}` +
    "Dial: left end is the lowest allowed, right end the highest; needle = today, grey tick = standard</span>" +
    '<span class="k"><span class="mvdot"></span>Moved from the standard value</span>';

  const bar = (g) => {
    const log = LOG.includes(g.k);
    const pos = (v) => (log ? Math.log(v / g.min) / Math.log(g.max / g.min) : (v - g.min) / (g.max - g.min)) * 100;
    let s = `<div class="g-track"><span class="g-std" style="left:${pos(g.d)}%"></span>`;
    if (!same(g.nov, g.now)) s += `<span class="g-dot nov" style="left:${pos(g.nov)}%"></span>`;
    return s + `<span class="g-dot now" style="left:${pos(g.now)}%"></span></div>`;
  };
  const chips = (g) => g.ch.map((c) => `<span class="chip${c === g.now ? " on" : ""}${c === g.d ? " std" : ""}"${c === g.nov && c !== g.now ? ' style="box-shadow:inset 0 0 0 2px var(--series-1)"' : ""}>${esc(c)}</span>`).join("");
  document.getElementById("g-list").innerHTML = G.groups.map(([key, title]) => {
    const rows = G.genes.filter((g) => g.g === key).map((g) => {
      const tipHtml = `<div class="tv">${esc(g.l)}</div><div>Now ${fmt(g.now, g.u)} · standard ${fmt(g.d, g.u)}${same(g.nov, g.now) ? "" : " · 30 Nov " + fmt(g.nov, g.u)}${g.ch ? "" : ` · range ${fmt(g.min, g.u)} to ${fmt(g.max, g.u)}`}</div>`;
      return `<div class="g-row${idle(g) ? " idle" : ""}" data-tip="${esc(tipHtml)}"><div class="gl">${esc(g.l)}<div class="gx">${esc(g.x)}</div></div>` +
        `<div class="gr">${g.ch ? chips(g) : bar(g)}</div><div class="gv">${fmt(g.now, g.u)}</div></div>`;
    }).join("");
    return `<div class="g-group"><h3><span class="swatch" style="background:${GC[key]}"></span>${esc(title)}</h3>${rows}</div>`;
  }).join("");
  bindTips(document.getElementById("g-list"));
  const when = G.chosen_utc ? new Date(G.chosen_utc).toLocaleDateString("en-CA", { day: "numeric", month: "long", year: "numeric", timeZone: "America/Edmonton" }) : "";
  document.getElementById("g-foot").textContent = `${G.name}, the site's main model${when ? ", as set on " + when : ""} (settings fingerprint ${G.genes_hash}). ` +
    "Gauges and bars show each dial's allowed range; the grey tick is the standard value. Facet, depth-hoar and surface-hoar times and surface-hoar growth are drawn on a stretched (log) scale.";
})();
