"use strict";
/* When each layer of a main model profile was buried, and the weather that gave it its present grains in the model
   (ADR-466). Used by the profiles page (app.js). The past-pit check behind PAST dated observers' layers with this same
   file. Reads the site's own profiles; changes no layer.

   Snow is followed by the water below it, which settling does not change. A layer was buried when the model's surface
   last stood at its top, and its snow began to fall when the surface last stood at its bottom. When the model restarts from a pit, a
   height keeps its share of the snow depth (ADR-437), so older snow can still be placed in the run before the pit.
   Profile layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water, flags], heights above ground. */
const LayerDates = (() => {
  const NO_DENSITY = 200;  // as the weak layer tracker reads a layer without a density
  const EPS_MM = 0.5;
  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`);

  function frame(p) {
    const up = (p.L || []).filter((l) => l[0] > l[1]).sort((a, b) => a[1] - b[1]);
    let w = 0;
    const rows = up.map((l) => {
      const m0 = w;
      w += (l[0] - l[1]) * (l[4] == null ? NO_DENSITY : l[4]) / 100;
      return { l, m0, m1: w };
    });
    return { t: utc(p.t), hs: rows.length ? up[up.length - 1][0] : 0, rows, surf: w };
  }
  function heightOf(f, mm) {
    for (const r of f.rows) if (r.m1 >= mm) return r.l[1] + (mm - r.m0) / (r.m1 - r.m0) * (r.l[0] - r.l[1]);
    return f.hs;
  }
  function massAt(f, cm) {
    for (const r of f.rows) if (r.l[0] >= cm) return r.m0 + Math.max(0, cm - r.l[1]) / (r.l[0] - r.l[1]) * (r.m1 - r.m0);
    return f.surf;
  }

  /* The run up to a profile: `profiles` in time order (the nowcast, then a forecast's own profiles), and `pits`, the
     restarts ({t}) among them. */
  function history(profiles, pits) {
    const frames = profiles.map(frame), cuts = [];
    for (const p of pits || []) {
      const k = frames.findIndex((f) => f.t >= utc(p.t));
      if (k > 0) cuts.push({ k, t: utc(p.t) });
    }
    return { frames, cuts: cuts.sort((a, b) => a.k - b.k) };
  }

  // the last time the snow surface stood at or below `mm` of the last frame: { t, k (the frame), crossed }.
  // crossed: the pit restarts the snow was followed back across; t is null when no frame lies that low
  function surfaceAt(h, mm) {
    let m = mm, crossed = 0, next = h.cuts.length - 1;
    for (let k = h.frames.length - 1; k >= 0; k--) {
      if (h.frames[k].surf <= m + EPS_MM) return { t: h.frames[k].t, k, crossed };
      if (next >= 0 && h.cuts[next].k === k) {  // the frame before holds the column the pit replaced
        const now = h.frames[k], was = h.frames[k - 1];
        if (!was.hs || !now.hs) return { t: null, k: null, crossed };
        m = massAt(was, heightOf(now, m) / now.hs * was.hs);
        crossed++;
        next--;
      }
    }
    return { t: null, k: null, crossed };
  }

  // the date of the snow at a share (0 to 1) of the last profile's depth
  const dateAtShare = (h, share) => {
    const f = h.frames[h.frames.length - 1];
    return surfaceAt(h, massAt(f, share * f.hs));
  };

  /* How far the model's burial dates were from observers' own dates ("Nov 5 crust"): 139 layers in 80 past Banff pits,
     18 winters to 2022-23. `days`: the miss that 8 in 10 layers stayed within. In snow newer than the last pit the dates
     were no better than assuming even snowfall, so none is given there. */
  const PAST = {
    layers: 139, pits: 80, winters: 18,
    nopit: { n: 20, median: 1.5, days: 9, until: [12, 20] },  // before the winter's first pit; no tested pit was later
    alone: { n: 139, median: 7, days: 14 },                   // weather alone, any time of winter
    carried: { n: 91, median: 8, days: 17 },                  // snow already in the model at its last pit
    since: { n: 28, median: 11 },
  };
  const DAY = 86400e3;

  const GROUP = { PP: "new", DF: "new", RG: "rounds", FC: "facets", DH: "hoar", MF: "melt", IF: "melt", SH: "surface" };
  const groupOf = (l) => (l[7] & 1 ? "crust" : GROUP[(l[2] || "").slice(0, 2)] || null);
  const rowAt = (f, mm) => f.rows.find((r) => mm <= r.m1 + 1e-9) || null;
  const GAP_FRAMES = 4;  // a grain label may flicker this many profiles where the page's layers are drawn differently

  // temperature change (deg C per metre) around the snow at `mm` of a frame: between the layers above and below it
  function gradient(f, mm) {
    const i = f.rows.findIndex((r) => mm <= r.m1 + 1e-9);
    if (i < 0) return null;
    const mid = (r) => (r.l[0] + r.l[1]) / 200, a = f.rows[Math.max(0, i - 1)], b = f.rows[Math.min(f.rows.length - 1, i + 1)];
    return a === b || a.l[5] == null || b.l[5] == null ? null : (a.l[5] - b.l[5]) / (mid(b) - mid(a));
  }

  // hourly weather ({ t0, ta, psum }) over [from, to]; null when a tenth or more of it is missing
  function weather(hourly, from, to) {
    if (!hourly) return null;
    const t0 = utc(hourly.t0).getTime(), i0 = Math.ceil((from - t0) / 3600e3), i1 = Math.floor((to - t0) / 3600e3);
    let n = 0, sum = 0, max = -Infinity, rain = 0, wet = 0, snowT = 0, snow = 0;
    for (let i = i0; i <= i1; i++) {
      const ta = hourly.ta[i], p = hourly.psum[i];
      if (i < 0 || ta == null) continue;
      n++; sum += ta; max = Math.max(max, ta);
      if (p > 0) { wet += p; if (ta > 1) rain += p; else { snow += p; snowT += p * ta; } }
    }
    return i1 < i0 || n < 0.9 * (i1 - i0 + 1) ? null : { mean: sum / n, max, rain, snowT: snow > 0 ? snowT / snow : null };
  }

  /* The weather behind the grains the snow at `mm` has in the last frame. kind: the grain group; `inPit`: it already had
     them in the model's first profile after a pit, so nothing is said of what came before. */
  function cause(h, mm, hourly) {
    const last = h.frames.length - 1, lastCut = h.cuts.length ? h.cuts[h.cuts.length - 1].k : 0;
    const row = rowAt(h.frames[last], mm), kind = row && groupOf(row.l);
    if (!kind) return null;
    let on = last, fell = last, miss = 0;
    for (let k = last; k >= lastCut; k--) {
      const f = h.frames[k];
      if (f.surf < mm - EPS_MM) break;  // this snow had not fallen yet
      fell = k;
      const r = rowAt(f, Math.min(mm, f.surf));
      if (r && groupOf(r.l) === kind) { if (miss <= GAP_FRAMES) { on = k; miss = 0; } } else miss++;
    }
    const pit = h.cuts.length && fell === lastCut;
    if (pit && on === lastCut) return { kind, inPit: true };
    const from = h.frames[Math.max(0, fell - 1)].t, to = h.frames[on].t, o = { kind, inPit: false, fromPit: !!pit };
    if (kind === "facets" || kind === "hoar") {
      const g = [];
      for (let k = fell; k <= on; k++) { const x = gradient(h.frames[k], Math.min(mm, h.frames[k].surf)); if (x != null) g.push(x); }
      o.gradient = g.length ? Math.abs(g.reduce((a, b) => a + b, 0) / g.length) : null;
      o.air = weather(hourly, from, to);
    } else if (kind === "crust" || kind === "melt") {
      let k = on;  // back to the last dry profile before it was wet
      while (k > fell) { const r = rowAt(h.frames[k - 1], Math.min(mm, h.frames[k - 1].surf)); if (r && (r.l[6] > 0 || groupOf(r.l) === "melt")) k--; else break; }
      o.air = weather(hourly, new Date(Math.min(h.frames[Math.max(0, k - 1)].t, to - DAY)), to);
    } else o.air = weather(hourly, from, h.frames[Math.min(fell + 1, last)].t);
    return o;
  }

  /* The burial date to show for snow whose top is at `mm` (`top`: the surface layer): { how: "top" | "since" | "about" | "between" | "unknown" }, with `t` for
     "about", and `from`, `to` for "between". `since`: the last pit, when the snow is newer than it. */
  function buried(h, mm, top) {
    const last = h.frames[h.frames.length - 1], pit = h.cuts.length ? h.cuts[h.cuts.length - 1].t : null;
    if (top) return { how: "top" };
    const s = surfaceAt(h, mm);
    if (pit && !s.crossed && s.t) return { how: "since", pit };
    if (!s.t) return { how: "unknown" };
    if (!pit) {
      const y = last.t.getUTCMonth() >= 6 ? last.t.getUTCFullYear() : last.t.getUTCFullYear() - 1;
      if (last.t < Date.UTC(y, PAST.nopit.until[0] - 1, PAST.nopit.until[1])) return { how: "about", t: s.t, days: PAST.nopit.days };
    }
    const d = (pit ? PAST.carried : PAST.alone).days * DAY, end = pit || last.t;
    return { how: "between", from: new Date(s.t - d), to: new Date(Math.min(s.t.getTime() + d, end)), pit };
  }

  // every layer of the last profile, top first: { l (the profile layer), buried, cause }
  function layers(h, hourly) {
    const f = h.frames[h.frames.length - 1];
    return f.rows.map((r, i) => ({ l: r.l, buried: buried(h, r.m1, i === f.rows.length - 1), cause: cause(h, (r.m0 + r.m1) / 2, hourly) })).reverse();
  }

  return { history, surfaceAt, dateAtShare, layers, buried, cause, weather, PAST, utc };
})();
if (typeof module !== "undefined") module.exports = LayerDates;
