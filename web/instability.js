// Instability tab (ADR-883): our own unproven storm, persistent and deep slab numbers for the region. Reads
// research-data/region/live/instability.json, written by the daily regional run (ops/instability.py). Decision support only.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const day = (iso, y) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", day: "numeric", year: y ? "numeric" : undefined, timeZone: "UTC" });
  const PARTS = [["storm", "Storm", "Storm slab, wind slab, dry loose. Plain weather only"],
    ["persistent", "Persistent slab", "Weather plus the model's weak layers"],
    ["deep", "Deep slab", "Weather plus the model's deeper weak layers"]];
  const STEP = ["Lower half of days", "Above the middle", "Top quarter of days"];
  const GRAIN = { FC: "facets", DH: "depth hoar", SH: "surface hoar" };
  const HELD = { hs: "snow depth", h24: "one-day new snow", h72: "three-day new snow", w24: "one-day snowfall", w72: "three-day snowfall",
    w168: "week's snowfall", vmax24: "strongest wind", drift72_3: "blowing snow", ta24: "air temperature", dta: "temperature change",
    tmax24: "daily high", sw24: "sun" };
  const pct = (v) => v > 0 && v < 0.01 ? "under 1%" : Math.round(v * 100) + "%";
  const span = (x) => { const a = Math.round(x[0] * 100), b = Math.round(x[1] * 100); return a === b ? a + "%" : `${a} to ${b}%`; };

  function card(R, d, key, name, sub) {
    const p = d.parts[key], step = R.check[key].ladder[p.step];
    let s = `<div class="in-card"><h3>${name}</h3><div class="sub">${sub}</div><div class="v">${STEP[p.step]}</div>` +
      `<div class="in-scale" role="img" aria-label="Rank ${p.rank} of 100">${[0, 1, 2].map((i) => `<i${i === p.step ? ' class="on"' : ""}></i>`).join("")}<b style="left:${p.rank}%"></b></div>` +
      `<div class="sub">Higher than ${p.rank}% of days in ten past winters</div>` +
      `<p>On past days in this group, the bulletin rated the problem "possible to likely" or higher <b>${span(step.listed_halves)}</b> of the time. All days: ${pct(R.check[key].listed_all)}.</p>`;
    if (p.with_layer != null) s += `<p>${p.with_layer} of ${d.n} spots have a buried weak layer at this depth in the model.</p>`;
    if (p.size != null) s += `<p>Typical size when the bulletin listed it on days like this: about ${p.size} on the 1 to 5 size scale.</p>`;
    return s + "</div>";
  }

  function chart(days, key, name) {
    const n = days.length, phone = window.innerWidth < 560, W = phone ? 420 : 1000, H = 130, L = 40, r = 8, T = 8, B = 26, w = (W - L - r) / Math.max(n, 1), y = (v) => T + (H - T - B) * (1 - v / 100);
    let s = `<h3>${name}</h3><svg viewBox="0 0 ${W} ${H}" data-k="${key}" role="img" aria-label="${name}: rank by day this winter">`;
    [0, 50, 100].forEach((v) => { s += `<line x1="${L}" x2="${W - r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`; });
    days.forEach((d, i) => {
      const x = L + i * w, v = d.parts ? d.parts[key].rank : null;
      if (v != null) s += `<rect x="${x + 0.5}" y="${y(Math.max(v, 1))}" width="${Math.max(w - 2, 1)}" height="${y(0) - y(Math.max(v, 1))}" fill="var(--series-1)" opacity="${d.forecast ? 0.35 : 0.9}"/>`;
      if (d.t.slice(8) === "01" || (i === 0 && +d.t.slice(8) < 22)) s += `<text x="${x}" y="${H - 4}">${new Date(d.t + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", timeZone: "UTC" })}</text>`;
    });
    return s + `<line x1="${L}" x2="${W - r}" y1="${y(75)}" y2="${y(75)}" stroke="var(--text-secondary)" stroke-dasharray="4 3"/><rect class="hit" x="${L}" y="${T}" width="${W - L - r}" height="${H - T - B}" fill="transparent"/></svg>`;
  }

  function tips(days) {
    const tip = $("in-tip");
    document.querySelectorAll("#in-charts svg").forEach((svg) => {
      const hit = svg.querySelector(".hit"), key = svg.dataset.k;
      hit.addEventListener("pointermove", (ev) => {
        const b = hit.getBoundingClientRect(), d = days[Math.min(days.length - 1, Math.max(0, Math.floor((ev.clientX - b.left) / b.width * days.length)))];
        tip.textContent = `${day(d.t)}${d.forecast ? " (forecast weather)" : ""}: ` + (d.parts ? `rank ${d.parts[key].rank} of 100` : "too little snow for a reading");
        tip.style.display = "block";
        tip.style.left = Math.min(ev.clientX + 12, window.innerWidth - tip.offsetWidth - 8) + "px";
        tip.style.top = ev.clientY + 12 + "px";
      });
      hit.addEventListener("pointerleave", () => { tip.style.display = "none"; });
    });
  }

  function layer(v) { return v ? `${v[0].toFixed(2)} <span class="muted">${GRAIN[v[2]] || esc(v[2])}, ${v[1]} cm down</span>` : '<span class="muted">none</span>'; }

  function render(R) {
    const d = R.days.find((x) => x.t === R.latest);
    if (!d) {
      $("in-cards").innerHTML = `<p>No reading yet. It needs 20 cm of snow at half of the ${R.spots_counted} spots, from November to April.</p>`;
      return;
    }
    $("in-when").textContent = `${day(d.t, true)}, ${d.n} steep spots at or above 2,200 m`;
    $("in-cards").innerHTML = PARTS.map((p) => card(R, d, ...p)).join("");
    $("in-held").textContent = d.held.length ? `Outside anything in the ten past winters, so held at the edge: ${d.held.map((k) => HELD[k] || k).join(", ")}. Trust this day's reading less.` : "";
    $("in-more").hidden = false;
    const days = R.days.filter((x, i) => R.days.slice(0, i + 1).some((z) => z.parts));
    $("in-charts").innerHTML = PARTS.map(([k, name]) => chart(days, k, name)).join("");
    tips(days);
    $("in-ladder").querySelector("tbody").innerHTML = PARTS.map(([k, name]) => `<tr><th colspan="4" scope="rowgroup">${name}</th></tr>` + R.check[k].ladder.map((x, i) =>
      `<tr${d.parts[k].step === i ? ' class="now"' : ""}><td>${STEP[i]}</td><td class="n">${span(x.listed_halves)}</td><td class="n">${pct(x.seen)}</td><td class="n">${x.days}</td></tr>`).join("")).join("");
    const c = R.check, f = (v) => v.toFixed(2);
    $("in-scores").innerHTML = `<b>How well they ranked past days,</b> each winter hidden in turn, where 0.50 is a coin toss: storm ${f(c.storm.score)}; ` +
      `persistent ${f(c.persistent.score)}, against ${f(c.persistent.weather_score)} for weather alone; deep slab ${f(c.deep.score)}, against ${f(c.deep.weather_score)}. ` +
      "These are modest scores. Repeating yesterday's bulletin did as well or better.";
    $("in-spots-sum").textContent = `The ${R.spots.length} spots on ${day(R.latest)}`;
    $("in-spots").querySelector("tbody").innerHTML = R.spots.map((s) => `<tr><td>${esc(s.name || s.id)}${s.park ? ` <span class="muted">${esc(s.park)}</span>` : ""}</td><td class="n">${s.elev_m} m</td><td>${esc(s.aspect || "")}</td><td class="n">${s.hs} cm</td><td>${layer(s.persistent)}</td><td>${layer(s.deep)}</td></tr>`).join("");
    const m = R.run || {};
    $("in-meta").textContent = `${R.label} Regional run ${m.run_id}, model ${m.model && m.model.genome_hash}, weather ${m.forcing_hash}, measured weather to ${m.nowcast_end} UTC. Tool ${R.tool}.`;
  }

  fetch("research-data/region/live/instability.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
    .then(render)
    .catch(() => { $("in-cards").innerHTML = "<p>No reading yet. The first one arrives with the next morning's update.</p>"; });
})();
