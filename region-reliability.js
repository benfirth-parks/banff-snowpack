// How often past field pits agreed with the regional map's layers (ADR-440). Reads the counts in
// research-data/region/reliability.json (scripts/build_map_reliability.py). Shows past outcomes; never changes a layer.
// ADR-743: for this winter's current profile, ten runs on slightly different weather (live/unsure.json) move each chance by
// the fit in research-data/region/weather_copies.json; the same arithmetic as snowagent.web.map_copies.
"use strict";
(function (root) {
  const NAMES = { new: "new snow", rounded: "rounded grains", facets: "facets or hoar", melt: "wet grains", crust: "a crust" };
  const MIN_PITS = 10;  // a cell with fewer pits shows no number
  const TWO = { PP: "new", DF: "new", RG: "rounded", FC: "facets", DH: "facets", SH: "facets", MF: "melt" };
  const type = (g) => (!g ? null : g === "MFcr" || g.startsWith("IF") ? "crust" : TWO[g.slice(0, 2)] || null);
  const band = (d) => (d < 1 / 3 ? "top" : d < 2 / 3 ? "mid" : "low");
  const covers = (T, iso) => T.months.includes(+String(iso || "").slice(5, 7));  // the pits are December to April only

  const clip = (p) => Math.min(0.99, Math.max(0.01, p));
  const adjust = (p, d, b) => 1 / (1 + Math.exp(-(b[0] + b[1] * Math.log(clip(p) / (1 - clip(p))) + b[2] * d)));
  const N = 50;
  // the runs for a spot's profile at time t: how many of the ten differ at each of N heights, or null
  function runsAt(U, F, runId, id, t) {
    const r = U && F && U.run_id === runId && U.copies === F.copies ? U.spots[id] : null;
    return r && r.t === t && r.d.length === N ? { d: [...r.d].map((c) => (c === "-" ? null : parseInt(c, 11))), n: F.copies, coef: F.coef } : null;
  }
  // one layer from bottom to top (cm above the ground) in a pack of total cm: chance, pits behind it, what pits showed instead
  function layer(T, grain, bottom, top, total, runs) {
    const t = type(grain); if (!t || !(total > 0) || !(top > bottom)) return null;
    let differ = null;  // how many runs drew something else, over the heights inside the layer (its middle when it is thin)
    if (runs) {
      let k = runs.d.map((_, i) => i).filter((i) => { const y = ((i + 0.5) / N) * total; return y >= bottom && y < top; });
      if (!k.length) k = [Math.min(N - 1, Math.floor((((bottom + top) / 2) / total) * N))];
      const v = k.map((i) => runs.d[i]).filter((x) => x != null); if (v.length) differ = v.reduce((a, x) => a + x, 0) / v.length;
    }
    const seen = differ == null ? {} : { differ: Math.round(differ), runs: runs.n };
    if (t === "crust") return { type: t, p: T.crust_near.p, n: T.crust_near.n, near: true, other: [], ...seen };
    const cuts = [["low", 0, total / 3], ["mid", total / 3, 2 * total / 3], ["top", 2 * total / 3, total]];
    let s = 0, w = 0, main = null, wm = 0;
    for (const [b, lo, hi] of cuts) {
      const d = Math.min(top, hi) - Math.max(bottom, lo); if (d <= 1e-9) continue;
      const c = T.table[`${t}|${b}`]; s += d * c.p; w += d;
      if (d > wm) { wm = d; main = c; }
    }
    const p = differ == null ? s / w : adjust(s / w, differ / runs.n, runs.coef);
    return { type: t, p, table: s / w, n: main.n, near: false, other: main.other, ...seen };
  }
  // depth-weighted chance over a whole profile ([thickness, grain, ...] bottom to top), as map_reliability.expected_match
  function expected(T, layers, runs) {
    const L = (layers || []).filter((l) => l[0] > 0); const total = L.reduce((a, l) => a + l[0], 0); if (!total) return null;
    let s = 0, i = 0, z = 0;
    for (let k = 0; k < N; k++) {
      const f = (k + 0.5) / N, y = f * total;
      while (i < L.length - 1 && y >= z + L[i][0]) { z += L[i][0]; i++; }
      const t = type(L[i][1]); if (!t) return null;
      const p = T.table[`${t}|${band(1 - f)}`].p;
      if (runs && runs.d[k] == null) return null;
      s += runs ? adjust(p, runs.d[k] / runs.n, runs.coef) : p;
    }
    return s / N;
  }
  const pct = (p) => `${Math.round(100 * p)}%`;
  const short = (r) => (!r ? "" : r.n < MIN_PITS ? "few pits" : pct(r.p));
  function words(r) {
    if (!r) return "";
    if (r.n < MIN_PITS) return "The map has drawn this here at too few past pits to say how often it is right.";
    const d = r.differ == null ? "" : ` ${r.differ === 0 ? "None" : r.differ} of ${r.runs} runs on slightly different weather drew something else here${r.near ? "." : `, which moves the chance to about ${pct(r.p)}.`}`;
    if (r.near) return `${pct(r.p)} of the crusts the map drew at past pits had a real crust near them (${r.n} crusts).${d}`;
    const o = r.other.slice(0, 2).map(([g, v]) => `${NAMES[g]} (${pct(v)})`).join(" or ");
    return `Where the map drew ${NAMES[r.type]} at about this depth, past pits showed the same about ${pct(r.table)} of the time (${r.n} pits).${o ? ` Otherwise mostly ${o}.` : ""}${d}`;
  }
  const km = (a, b) => Math.hypot((a.lat - b.lat) * 111.2, (a.lon - b.lon) * 111.2 * Math.cos(((a.lat + b.lat) / 2) * Math.PI / 180));
  const heightRow = (T, elev) => T.by_height[elev < 1900 ? 0 : elev < 2250 ? 1 : 2];
  // the nearest place with a past pit, and how the pits away from the plots did at this height
  function place(T, spot) {
    let best = null;
    for (const p of T.places) { const d = km(spot, p); if (!best || d < best.km) best = { km: d, p }; }
    const h = heightRow(T, spot.elev);
    return { km: best.km, near: best.p, height: h };
  }
  function placeWords(T, spot) {
    const x = place(T, spot); const h = x.height; const dz = Math.round(Math.abs(x.near.elev - spot.elev) / 10) * 10;
    return `Away from the study plots, the map had the right layer type on ${pct(h.match)} of the depth at ${h.pits} past pits ${h.name} (likely ${pct(h.range[0])} to ${pct(h.range[1])}). `
      + `Nearest past pit: ${x.km < 1 ? "under 1" : Math.round(x.km)} km away${dz ? `, ${dz} m ${x.near.elev > spot.elev ? "higher" : "lower"}` : ""}.${x.km > 15 ? " That is far, so this spot is largely unchecked." : ""}`;
  }
  const api = { type, band, covers, adjust, runsAt, layer, expected, short, words, place, placeWords, pct, MIN_PITS };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.MapReliability = api;
})(typeof window !== "undefined" ? window : globalThis);
