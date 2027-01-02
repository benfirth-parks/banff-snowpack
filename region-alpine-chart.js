// Persistent slab charts on the regional map page, alpine (ADR-1024) and treeline (ADR-1028): likelihood from the share
// of that height band's start zones where SK38-CCL is under the band's cut-off, against size from the depth of the weak
// layer. Each chart reads its own data file, which carries its band, cut-off and steps. Research only.
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const STEP = ["#50b848", "#fff200", "#f7941e", "#ed1c24"];  // the danger scale's green, yellow, orange and red, by likelihood step
  const el = (n, a, t) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (t != null) e.textContent = t; return e; };
  const day = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-CA", { month: "short", day: "numeric", timeZone: "UTC" });
  [["alpine-chart", "alpine_chart.json"], ["treeline-chart", "treeline_chart.json"]].forEach(([id, file]) => {
    const box = document.getElementById(id);
    if (!box) return;
    fetch("research-data/start-zones/" + file).then((r) => (r.ok ? r.json() : Promise.reject(r.status))).then((d) => draw(box, d)).catch(() => {
      box.textContent = "The chart's data did not load.";
    });
  });
  function stepOf(d, share) { let k = 0; d.steps.forEach((s, i) => { if (share >= s.from) k = i; }); return k; }
  function yPos(d, share) { // the step, and where inside it (log scale), so days in one step do not pile up
    const e = d.steps.map((s) => Math.max(s.from, 0.001)).concat([1]); const k = stepOf(d, share);
    const f = (Math.log(Math.max(share, e[k])) - Math.log(e[k])) / (Math.log(e[k + 1]) - Math.log(e[k]));
    return k + Math.min(0.96, Math.max(0.04, f));
  }
  function draw(box, d) {
    const days = d.days, last = days[days.length - 1], n = d.steps.length;
    const W = 640, H = 360, L = 92, R = 16, T = 14, B = 44, pw = W - L - R, ph = H - T - B;
    const x = (s) => L + ((Math.min(4.5, Math.max(0.5, s)) - 0.5) / 4) * pw, y = (v) => T + ph - (v / n) * ph;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Likelihood against size for the ${d.band} persistent slab, one dot a day` });
    for (let k = 0; k <= n; k++) svg.append(el("line", { x1: L, x2: W - R, y1: y(k), y2: y(k), stroke: "var(--line, #d9dce1)", "stroke-width": 1 }));
    d.steps.forEach((s, k) => svg.append(el("rect", { x: L, y: y(k + 1), width: pw, height: ph / n, fill: STEP[k], "fill-opacity": 0.1 }), el("rect", { x: L - 5, y: y(k + 1) + 1, width: 5, height: ph / n - 2, fill: STEP[k] })));
    d.steps.forEach((s, k) => svg.append(el("text", { x: L - 12, y: y(k + 0.5) + 4, "text-anchor": "end", "font-size": 12, fill: "currentColor" }, s.name)));
    [1, 2, 3, 4].forEach((s) => svg.append(el("text", { x: x(s), y: H - B + 18, "text-anchor": "middle", "font-size": 12, fill: "currentColor" }, "Size " + s)));
    svg.append(el("text", { x: L + pw / 2, y: H - 6, "text-anchor": "middle", "font-size": 11, fill: "currentColor", opacity: 0.7 }, "Size, from how deep the weak layer is (a rough guide)"));
    svg.append(el("polyline", { points: days.map((v) => x(v.size) + "," + y(yPos(d, v.share))).join(" "), fill: "none", stroke: "currentColor", "stroke-width": 1, opacity: 0.2 }));
    const tip = document.createElement("p"); tip.className = "small"; tip.setAttribute("aria-live", "polite");
    const say = (v) => { tip.textContent = `${day(v.date)}: ${d.steps[stepOf(d, v.share)].name.toLowerCase()}, ${(100 * v.share).toFixed(1)}% of ${d.band} start zones under ${d.cutoff.toFixed(1)}, weak layer about ${Math.round(100 * v.depth_m)} cm down.`; };
    days.forEach((v, i) => {
      const c = el("circle", { cx: x(v.size), cy: y(yPos(d, v.share)), r: 5, fill: STEP[stepOf(d, v.share)], "fill-opacity": 0.3 + (0.7 * i) / Math.max(1, days.length - 1), stroke: "rgba(60,60,60,.55)", "stroke-width": 0.8, tabindex: 0 });
      c.addEventListener("pointerenter", () => say(v)); c.addEventListener("focus", () => say(v)); c.addEventListener("click", () => say(v)); svg.append(c);
    });
    svg.append(el("circle", { cx: x(last.size), cy: y(yPos(d, last.share)), r: 9, fill: "none", stroke: "currentColor", "stroke-width": 2 }));
    const head = document.createElement("p");
    head.innerHTML = `<b>${day(last.date)}: ${d.steps[stepOf(d, last.share)].name.toLowerCase()}, about size ${Math.round(last.size)}.</b> ` +
      `A skier could initiate an avalanche on a buried persistent layer in ${(100 * last.share).toFixed(1)}% of ${d.start_zones.toLocaleString("en-CA")} ${d.band} start zones.`;
    box.replaceChildren(head, svg, tip); say(last);
  }
})();
