"use strict";
/* Surface hoar people reported near a plot, found in one of the main model's profiles (ADR-437). Used by the profiles
   page (app.js). The layers come from the weak layer tracker's file (key "reported", snowagent.web.reported_hoar):
   public reports and the plot's own pits, never the model. Each layer carries its "mass height", the water (mm) below
   it, from each time on ([time, mm], a new entry when the model restarted from a pit), so it can be found in any
   profile of the run, or of a forecast that started from it.
   Profile layers are [top_cm, bottom_cm, grain, hardness, density, ...], heights above the ground. */
const ReportedHoar = (() => {
  const BURIED_MIN_CM = 2;   // less snow than this above it: still at the surface (the tracker's rule)
  const NO_DENSITY = 200;    // as the tracker reads a layer without a density
  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`);

  const known = (x, ref) => x.t.slice(0, 10) <= ref.toISOString().slice(0, 10);

  // the height (cm) below which `mm` of water lies, with the layer there; null above the profile's surface
  function find(L, mm) {
    let w = 0, last = null;
    for (const l of L.filter((x) => x[0] > x[1]).sort((a, b) => a[1] - b[1])) {
      const d = (l[4] == null ? NO_DENSITY : l[4]) / 100, full = (l[0] - l[1]) * d;
      if (d > 0 && w + full >= mm) return { cm: l[1] + (mm - w) / d, layer: l };
      w += full;
      last = l;
    }
    return last && mm <= w + 0.5 ? { cm: last[0], layer: last } : null;  // the surface itself, within rounding
  }

  /* The layers known at time `t` (Date), newest first, in the profile `p` ({hs, L}). `ref`: the time of the measured
     state the profile grew from (a forecast's issue time; the profile's own time for a nowcast). A layer nobody had
     reported by the day of `ref` is left out (public reports are dated by the day). state: "buried" | "surface" | "gone" (the snow at its level has melted). */
  function at(reported, p, ref) {
    const out = [];
    for (const R of (reported && reported.layers) || []) {
      const seen = R.sightings.filter((x) => known(x, ref));
      const mass = (R.mass || []).filter((x) => utc(x[0]) <= ref).pop();
      if (!seen.length || !mass) continue;
      const hit = find(p.L, mass[1]), depth = hit ? Math.max(0, p.hs - hit.cm) : null;
      const state = !hit ? "gone" : depth < BURIED_MIN_CM ? "surface" : "buried";
      out.push({ name: R.name, day: R.buried, about: R.about, state, height: hit ? hit.cm : null, depth,
        grain: hit ? hit.layer[2] : null, seen });
    }
    return out.sort((a, b) => (b.height == null ? -1 : b.height) - (a.height == null ? -1 : a.height));
  }
  // buried sightings that could not be placed, known by `ref`
  const unplaced = (reported, ref) => ((reported && reported.mentions) || []).filter((x) => known(x, ref));

  return { at, unplaced, find };
})();
if (typeof module !== "undefined") module.exports = ReportedHoar;
