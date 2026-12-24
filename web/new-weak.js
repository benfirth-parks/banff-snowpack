"use strict";
/* Weak layers that have just appeared inside the main model's snowpack (ADR-566): on past pit days, the pit had them
   less often than other weak layers. Used by the profiles page (app.js) to mark them "new, less certain". Display only:
   it reads the run's own profiles and changes no layer. The same rule as the check behind it: a weak layer is a stretch
   of touching rows flagged weak (bit 2); it is followed from one daily 18 UTC profile to the next by its height; it is
   new while it is no more than 2 days past the day it was first drawn at least 10 cm under the surface, having not been
   there, or split from another, the day before. A restart from a pit starts the count again.
   Profile layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water, flags], heights above ground. */
(function (root) {
  const WEAK = 2, BURIED_CM = 10, GAP_DAYS = 3, LOOKBACK_DAYS = 30, DAY = 864e5;
  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`).getTime();

  // touching weak rows as [bottom, top]
  function features(rows) {
    const out = [];
    for (const r of rows.filter((l) => l[7] & WEAK).sort((a, b) => a[1] - b[1])) {
      const last = out[out.length - 1];
      if (last && r[1] - last[1] <= 0.15) last[1] = r[0]; else out.push([r[1], r[0]]);
    }
    return out;
  }
  const overlap = (a, b) => Math.min(a[1], b[1]) - Math.max(a[0], b[0]) + Math.max(4, 0.05 * Math.max(a[1], b[1]));

  /* The new weak layers ([bottom, top] cm) of the profile at `key` ("YYYY-MM-DDTHH"): `profiles` is the run's nowcast
     in time order, `pits` its restarts ({t}). */
  function at(profiles, pits, key) {
    const end = utc(key);
    const days = profiles.filter((p) => {
      const t = utc(p.t);
      return (p.t === key || p.t.endsWith("T18")) && t <= end && t > end - LOOKBACK_DAYS * DAY;
    });
    if (!days.length || days[days.length - 1].t !== key) return [];
    const restarts = (pits || []).map((p) => utc(p.t));
    let tracks = [], prev = null;
    for (const p of days) {
      const t = utc(p.t), feats = features(p.L);
      const restart = prev !== null && restarts.some((r) => prev < r && r <= t);
      if (restart) tracks = [];
      const pairs = [];
      feats.forEach((f, i) => tracks.forEach((x, j) => { const o = overlap(f, x.iv); if (o > 0) pairs.push([o, i, j]); }));
      pairs.sort((a, b) => b[0] - a[0] || b[1] - a[1] || b[2] - a[2]);
      const mine = new Map(), taken = new Set();
      for (const [, i, j] of pairs) if (!mine.has(i) && !taken.has(j)) { mine.set(i, tracks[j]); taken.add(j); }
      const next = feats.map((f, i) => {
        let x = mine.get(i);
        if (!x) {
          const split = tracks.some((y) => y.last === prev && overlap(f, y.iv) > 0);
          x = { born: t, fresh: prev !== null && !restart && !split && p.hs - f[1] >= BURIED_CM };
        }
        x.iv = f; x.last = t;
        return x;
      });
      // a layer not drawn today is remembered for a few days, unless it joined a neighbour
      tracks.forEach((x, j) => {
        if (!taken.has(j) && !feats.some((f) => overlap(f, x.iv) > 0) && t - x.last <= GAP_DAYS * DAY) next.push(x);
      });
      tracks = next; prev = t;
    }
    return tracks.filter((x) => x.last === prev && x.fresh && Math.floor((prev - x.born) / DAY) < GAP_DAYS
      && days[days.length - 1].hs - x.iv[1] >= BURIED_CM).map((x) => x.iv);
  }
  // for each layer row, whether it is part of a new weak layer
  const rows = (layers, found) => layers.map((L) => !!(L[7] & WEAK) && found.some(([b, t]) => L[1] >= b - 0.05 && L[0] <= t + 0.05));
  // what past pits showed (checked on open winters, lab/analysis layer-flicker-2026-12-23)
  const PAST = { fresh: 0.6, other: 0.9 };
  const api = { at, rows, features, PAST, BURIED_CM };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.NewWeak = api;
})(typeof self !== "undefined" ? self : this);
