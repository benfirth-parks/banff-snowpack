"use strict";
/* What to check when you dig (ADR-474): the few layers of the main model's profile most likely to be another kind of
   snow in the pit, and what past pits had that the model leaves out. Read from the profile and the past-pit counts in
   research-data/what_to_check.json (snowagent.web.what_to_check). Used by the profiles page (app.js) and the front page
   (today.js). Changes no layer. Layers are [top_cm, bottom_cm, grain, ...], heights above the ground. */
const WhatToCheck = (() => {
  const GROUP = { PP: "new", DF: "new", RG: "rounds", FC: "facets", DH: "facets", MF: "melt", IF: "melt", SH: "hoar" };
  const DRAWN = { new: "new or decomposing snow", rounds: "rounds", facets: "facets or depth hoar", melt: "a crust or melt layer", hoar: "surface hoar" };
  const OTHER = { new: "newer snow", rounds: "rounds", facets: "facets", melt: "a crust or melt layer", hoar: "surface hoar" };
  const SITES = { bow_summit: "banff", goats_eye: "banff", simpson: "banff", parker_ridge: "parker" };  // plots with past tests
  const MIN_INSTEAD = 0.2;  // another kind of snow is mentioned from this share of the wrong layers

  const part = (month) => (month >= 9 ? "early" : month <= 2 ? "mid" : "spring");

  /* The note for one profile, or null without a profile or table. `t`: the profile's time; `fromPit`: the run started
     from a pit this winter. */
  function note(p, table, site, fromPit, t) {
    if (!p || !(p.hs > 0) || !(p.L || []).length || !table || !table.wrong) return null;
    const area = SITES[site] || "banff", mode = fromPit ? "pits" : "hide", season = part(t.getUTCMonth() + 1);
    const all = [];
    for (const l of p.L) {
      const g = GROUP[(l[2] || "").slice(0, 2)], share = (l[0] - l[1]) / p.hs;
      if (!g || !(share > 0)) continue;
      const mid = Math.min(1, Math.max(0, 1 - (l[0] + l[1]) / 2 / p.hs));
      const tc = share < table.thick.thin ? "thin" : share < table.thick.mid ? "mid" : "thick";
      const chance = table.wrong[[g, tc, mid < 1 / 3 ? "top" : mid < 2 / 3 ? "mid" : "low", mode, season].join("|")];
      if (chance == null) continue;
      const other = Object.entries((table.instead[g] || { p: {} }).p).filter(([, v]) => v >= MIN_INSTEAD).map(([k]) => k);
      all.push({ top: l[0], bottom: l[1], grain: l[2], group: g, drawn: DRAWN[g], chance, instead: other.map((k) => OTHER[k]), down: p.hs - l[0] });
    }
    const layers = all.filter((x) => x.chance >= table.cut).sort((a, b) => b.chance - a.chance).slice(0, table.max);
    const out = (table.left_out || {})[`${area}|${mode}|${season}`] || {};
    return { layers, leftOut: Object.entries(out).map(([kind, r]) => ({ kind, ...r })), past: table.held_out[`${area}|${mode}`],
      area, mode, season, tested: site in SITES };
  }

  return { note };
})();
if (typeof module !== "undefined") module.exports = WhatToCheck;
