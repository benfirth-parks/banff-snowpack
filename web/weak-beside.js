"use strict";
/* Reported surface hoar beside the main model's facets (ADR-482), for the weak layer tracker page (weak-layers.js).
   Both come from the tracker's file: the reported layers (key "reported", snowagent.web.reported_hoar) and the model's
   own weak layers of the day (facets, depth hoar, surface hoar; crusts are left out). Depths in cm below the surface. */
const WeakBeside = (() => {
  const BURIED_MIN_CM = 2;  // less snow than this above it: still at the surface (the tracker's rule)
  const EDGE_CM = 0.5;      // depths are rounded, and hoar lies on top of the old surface
  const WEAK = ["FC", "DH", "SH"];

  /* Day `d` of the tracker file `tr`: {hs, share, reported, model}. `share`: how much of the day's snow depth is in the
     model's weak layers (0-1). Each reported layer known by that day has its `state` ("buried" | "surface" | "gone"),
     its `depth`, the model's `grain` there, and, when buried, `inside` (the model layer it lies in) or `nearest` with
     its `gap` (cm; negative: the model's layer is above). */
  function day(tr, d) {
    const x = tr.days[d], names = Object.fromEntries(tr.tracks.map((t) => [t.id, t.name]));
    const model = x.layers.filter((l) => WEAK.includes(l.grain))
      .map((l) => ({ name: names[l.id], grain: l.grain, top: l.depth, bottom: Math.min(x.hs, l.depth + l.dz) }))
      .sort((a, b) => a.top - b.top);
    const share = x.hs > 0 ? Math.min(1, model.reduce((s, l) => s + Math.max(0, l.bottom - l.top), 0) / x.hs) : 0;
    const reported = ((tr.reported && tr.reported.layers) || []).filter((R) => R.first_seen <= x.t).map((R) => {
      const p = R.depth.find((q) => q[0] === d), out = { layer: R, name: R.name, about: !!R.about };
      if (!p) return { ...out, state: "gone" };
      Object.assign(out, { depth: p[1], grain: p[2], state: p[1] < BURIED_MIN_CM ? "surface" : "buried" });
      if (out.state === "surface") return out;
      const gap = (l) => (p[1] < l.top - EDGE_CM ? l.top - p[1] : p[1] > l.bottom + EDGE_CM ? l.bottom - p[1] : 0);
      const best = model.reduce((b, l) => (!b || Math.abs(gap(l)) < Math.abs(gap(b)) ? l : b), null);
      if (best) Object.assign(out, gap(best) === 0 ? { inside: best } : { nearest: best, gap: gap(best) });
      return out;
    });
    return { hs: x.hs, share, reported, model };
  }

  /* Label positions: each as near its own `y` as it can be with `step` between neighbours, within [lo, hi]. */
  function spread(ys, step, lo, hi) {
    const order = ys.map((y, i) => [y, i]).sort((a, b) => a[0] - b[0]), out = [];
    let prev = lo - step;
    order.forEach(([y, i]) => { prev = out[i] = Math.max(y, prev + step); });
    let next = hi + step;
    [...order].reverse().forEach(([, i]) => { next = out[i] = Math.min(out[i], next - step); });
    return out;
  }

  return { day, spread };
})();
if (typeof module !== "undefined") module.exports = WeakBeside;
