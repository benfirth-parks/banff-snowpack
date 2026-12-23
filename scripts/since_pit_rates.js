"use strict";
/* Counts how often each "changed since the pit" line held at the next pit (ADR-420), with the page's own web/since-pit.js.
   stdin: [{pair, season, lag_d, pit, start, now, next}], each profile {hs, L} in the site's form; stdout: the rates.
   Called by scripts/build_since_pit.py. */
const SP = require("../web/since-pit.js");
const pairs = JSON.parse(require("fs").readFileSync(0, "utf8"));
const at = (L, z) => L.find((l) => z >= l[1] && z < l[0]) || null;
const num = (h) => h != null && !Number.isNaN(h);
const inBand = (bs, z) => bs.some((b) => z > b.bottom && z < b.top);
const quant = (a, q) => { const s = [...a].sort((x, y) => x - y); return s[Math.min(s.length - 1, Math.floor(q * s.length))]; };

function tally(list) {
  const T = {}, add = (k, hit, n = 1) => { const t = T[k] || (T[k] = [0, 0]); t[0] += hit ? n : 0; t[1] += n; };
  let miss = 0, in10 = 0;
  for (const p of list) {
    const s = SP.summary(p.pit, p.start, p.now), B = p.next, tol = 0.15 * B.hs;
    const err = Math.abs(p.now.hs - B.hs); miss += err; in10 += err <= 10;
    for (const c of SP.trace(p.pit, p.start, p.now)) {
      const b = at(B.L, c.z);
      if (!b) continue;
      if (c.hard != null && c.pit && num(c.pit[3]) && num(b[3])) {
        const d = b[3] - c.pit[3];
        const said = inBand(s.hard.filter((h) => h.dir === "harder"), c.z) ? "harder" : inBand(s.hard.filter((h) => h.dir === "softer"), c.z) ? "softer" : "same";
        add(`hard_${said}_harder`, d >= SP.HARD_MIN - 0.01); add(`hard_${said}_softer`, d <= -SP.HARD_MIN + 0.01);
      }
      if (c.facet && SP.major(b[2]) in { PP: 1, DF: 1, RG: 1, FC: 1, DH: 1, SH: 1, MF: 1, IF: 1 }) {
        add(`facet_${c.facet}`, SP.faceted(b[2]));
        add(`facet_${c.facet}_${c.pit ? "pit" : "fallen"}`, SP.faceted(b[2]));
      }
    }
    const next = B.L.filter((l) => ["FC", "DH", "SH"].includes(SP.major(l[2])));
    const near = (list2, fam, z) => list2.some((l) => (SP.major(l[2]) === "SH") === (fam === "SH") && Math.abs((l[0] + l[1]) / 2 - z) <= tol);
    const modelWeak = p.now.L.filter((l) => (l[7] & 2) && !(l[7] & 4));
    s.weak.forEach((w) => {
      const z = (w.top + w.bottom) / 2, fam = w.name === "surface hoar" ? "SH" : "FC", there = near(next, fam, z);
      if (w.thinHoar) add("weak_thin_hoar_gone", !there);
      else { add("weak_there", there); add("weak_model_drops", !near(modelWeak, fam, z)); }
    });
  }
  const r = Object.fromEntries(Object.entries(T).map(([k, [h, n]]) => [k, { rate: +(h / n).toFixed(3), n }]));
  return { pairs: list.length, depth: { miss_cm: +(miss / list.length).toFixed(1), within_10: +(in10 / list.length).toFixed(3) }, ...r };
}

// 90% range of (rate a - rate b), winters resampled
function spread(list, a, b, draws = 400) {
  const seasons = [...new Set(list.map((p) => p.season))], by = {};
  for (const s of seasons) by[s] = tally(list.filter((p) => p.season === s));
  let seed = 7; const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const out = [];
  for (let i = 0; i < draws; i++) {
    const h = { [a]: [0, 0], [b]: [0, 0] };
    seasons.forEach(() => { const t = by[seasons[Math.floor(rnd() * seasons.length)]];
      for (const k of [a, b]) if (t[k]) { h[k][0] += t[k].rate * t[k].n; h[k][1] += t[k].n; } });
    if (h[a][1] && h[b][1]) out.push(h[a][0] / h[a][1] - h[b][0] / h[b][1]);
  }
  return [+quant(out, 0.05).toFixed(3), +quant(out, 0.95).toFixed(3)];
}
const res = tally(pairs), lag = pairs.map((p) => p.lag_d);
res.lag_days = [0.1, 0.5, 0.9].map((q) => +quant(lag, q).toFixed(0));
res.winters = new Set(pairs.map((p) => p.season)).size;
res.lead = { harder: spread(pairs, "hard_harder_harder", "hard_same_harder"), facets: spread(pairs, "facet_new", "facet_none"),
  hints: spread(pairs, "facet_hint", "facet_none") };
console.log(JSON.stringify(res));
