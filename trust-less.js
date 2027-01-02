"use strict";
/* When to trust the main model's profile less (ADR-458). Two conditions, read from the model's own profile, under
   which its past profiles matched the next pit clearly worse: deep snow, and warm or wet snow. Thresholds were fixed
   before the scores were split and come with the counts in research-data/trust_less.json
   (scripts/build_trust_less.py). Used by the profiles page (app.js). Reads the profile; changes no layer.
   Layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water_pct, flags]. */
const TrustLess = (() => {
  const WET_PCT = 0.1;  // the smallest liquid water the site's layers carry (one decimal)

  // depth (m), mean snow temperature weighted by each layer's mass (thickness where a density is missing), wet snow
  function read(p) {
    let w = 0, tw = 0, wet = false, hasMass = true;
    const L = ((p && p.L) || []).filter((l) => l[0] > l[1]);
    if (L.some((l) => !(l[4] > 0))) hasMass = false;
    for (const l of L) {
      if (l[6] >= WET_PCT) wet = true;
      if (l[5] == null || Number.isNaN(l[5])) continue;
      const k = (l[0] - l[1]) * (hasMass ? l[4] : 1);
      w += k; tw += k * l[5];
    }
    return { depth: p && p.hs > 0 ? p.hs / 100 : null, temp: w > 0 ? tw / w : null, wet };
  }

  /* The note for one profile, or null when neither condition holds (or the table is missing).
     `site`: the plot id; `fromPit`: the run started from a pit this winter. At Parker Ridge deep snow did not lower
     past scores, so only warm or wet snow counts there, and its numbers come from winters the model learned from. */
  function note(p, table, site, fromPit) {
    if (!p || !table || !table.rules) return null;
    const r = read(p), R = table.rules, parker = site === "parker_ridge";
    const deep = !parker && r.depth != null && r.depth >= R.deep_m;
    // early thin snow is warm near the ground and scored no worse in past tests, so it is never flagged as warm
    const warm = r.depth != null && r.depth >= R.thin_m && (r.wet || (r.temp != null && r.temp > R.warm_c));
    if (!deep && !warm) return null;
    const mode = fromPit ? "pit" : "weather", key = deep && warm ? "any" : deep ? "deep" : "warm";
    const cell = table[parker ? "parker" : "banff"][mode][key], past = cell && (parker ? cell.all_winters : cell.held_out);
    if (!past) return null;
    return { deep, warm, wet: r.wet, depth: r.depth, temp: r.temp, mode, key, past, learned: parker,
      tested: ["bow_summit", "goats_eye", "simpson", "parker_ridge"].includes(site) };
  }

  return { read, note, WET_PCT };
})();
if (typeof module !== "undefined") module.exports = TrustLess;
