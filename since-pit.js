"use strict";
/* What the main model says has changed at a plot since its last pit (ADR-420). Used by the profiles page (app.js), the
   Today page (today.js) and scripts/build_since_pit.py, which runs this same file over past pit pairs to count how
   often each line held (research-data/since_pit.json). Reads the site's own profiles; changes no layer.

   Three profiles go in: the pit; `start`, the model's first profile after it restarted from that pit; and `now`.
   Change is counted from `start`, not from the pit: on the first day the model redraws parts of a pit its own way
   (some rounds as facets, some layers harder or softer), and that is not something that happened to the snow. Snow is
   followed by the water below it, so settling and new snow on top do not shift a layer onto its neighbour.
   Layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water, flags], heights above the ground. */
const SincePit = (() => {
  const FACETED = new Set(["FC", "DH"]);
  const NAME = { PP: "new snow", DF: "decomposing snow", RG: "rounds", FC: "facets", DH: "depth hoar", SH: "surface hoar",
    MF: "melt forms", IF: "ice" };
  const HARD_MIN = 0.5;     // smallest hardness change shown, in hand hardness steps (F, 4F, 1F, P, K)
  const BAND_MIN_CM = 3;    // thinner bands are left out
  const WEAK_JUMP = 1;      // a pit weak layer has a slab above, a harder bed, and more than one step of hardness change
  const major = (g) => (g ? g.slice(0, 2) : "");
  const faceted = (g) => FACETED.has(major(g));
  const known = (L) => !!L && major(L[2]) in NAME;
  const grain = (g) => (g && g.startsWith("MFcr") ? "a crust" : NAME[major(g)] || "unrecorded snow");
  const at = (layers, z) => layers.find((L) => L[0] != null && L[1] != null && z >= L[1] && z < L[0]) || null;
  const num = (h) => h != null && !Number.isNaN(h);

  // the water (kg/m2) below height z of a model profile, and the height below which that much water lies
  const byHeight = (layers) => layers.filter((L) => L[0] > L[1]).sort((a, b) => a[1] - b[1]);
  function waterBelow(up, z) {
    let w = 0;
    for (const L of up) w += Math.max(0, Math.min(z, L[0]) - L[1]) * (L[4] || 0) / 100;
    return w;
  }
  function heightOf(up, water) {
    let w = 0;
    for (const L of up) {
      const d = (L[4] || 0) / 100, full = (L[0] - L[1]) * d;
      if (d > 0 && w + full >= water) return L[1] + (water - w) / d;
      w += full;
    }
    return null;  // above the start profile's surface: snow that fell since
  }

  // every centimetre of `now`: the same snow at the start and in the pit (null for snow that fell since)
  function trace(pit, start, now) {
    const s = byHeight(start.L), n = byHeight(now.L), out = [];
    for (let z = 0.5; z < now.hs; z += 1) {
      const N = at(now.L, z);
      if (!N) continue;
      const z0 = heightOf(s, waterBelow(n, z));
      const S = z0 == null ? null : at(start.L, z0), P = z0 == null ? null : at(pit.L, z0);
      const c = { z, z0, now: N, start: S, pit: P, hard: S && num(S[3]) && num(N[3]) ? N[3] - S[3] : null, facet: null };
      const src = z0 == null ? "fallen" : known(P) && !faceted(P[2]) ? "pit" : null;  // null: already facets, or unknown
      if (src) {
        if (!faceted(N[2])) c.facet = "none";
        else if (S && faceted(S[2])) c.facet = "redrawn";       // the model's own reading of the pit, from the first day
        else if (N[7] & 4) c.facet = "hint";                    // rounding facets on the weather-only second opinion
        else c.facet = "new";
      }
      out.push(c);
    }
    return out;
  }

  function bands(cells, keyOf) {
    const out = [];
    for (const c of cells) {
      const k = keyOf(c), last = out[out.length - 1];
      if (k == null) continue;
      if (last && last.key === k && c.z - last.cells[last.cells.length - 1].z < 1.5) last.cells.push(c);
      else out.push({ key: k, cells: [c] });
    }
    return out.filter((b) => b.cells.length >= BAND_MIN_CM).map((b) => ({ key: b.key, cells: b.cells,
      bottom: b.cells[0].z - 0.5, top: b.cells[b.cells.length - 1].z + 0.5 }));
  }
  const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;

  // the pit's weak layers as the lab scores them (ADR-093): facets, depth hoar or surface hoar under a slab, on a harder
  // bed or the ground, with more than one step of hardness change at the top or the bottom
  function pitWeak(pit) {
    const L = pit.L.filter((l) => l[0] != null && l[1] != null).sort((a, b) => b[0] - a[0]);
    return L.filter((l, i) => {
      if (!["FC", "DH", "SH"].includes(major(l[2]))) return false;
      const above = L[i - 1], below = L[i + 1], near = [above, below].filter((x) => x && num(x[3]));
      if (!num(l[3]) || !near.length) return true;  // hardness not recorded: the structure cannot be judged
      return !!above && (!below || !num(below[3]) || below[3] > l[3]) && near.some((x) => Math.abs(x[3] - l[3]) > WEAK_JUMP + 1e-9);
    });
  }

  function summary(pit, start, now) {
    const cells = trace(pit, start, now);
    const hard = bands(cells, (c) => (c.hard == null ? null : c.hard >= HARD_MIN ? "harder" : c.hard <= -HARD_MIN ? "softer" : null))
      .map((b) => ({ dir: b.key, bottom: b.bottom, top: b.top, by: mean(b.cells.map((c) => c.hard)),
        from: mean(b.cells.map((c) => c.start[3])), to: mean(b.cells.map((c) => c.now[3])) }));
    const facet = (kind) => bands(cells, (c) => (c.facet === kind ? (c.pit ? grain(c.pit[2]) : "snow that fell since the pit") : null))
      .map((b) => ({ was: b.key, bottom: b.bottom, top: b.top }));
    const startWeak = start.L.filter((l) => (l[7] & 2) && !(l[7] & 4));
    const weak = pitWeak(pit).map((l) => {
      const mid = (l[0] + l[1]) / 2, sh = major(l[2]) === "SH";
      // small surface hoar the model turned into facets as it started from the pit (ADR-171)
      const dropped = sh && !startWeak.some((s) => major(s[2]) === "SH" && Math.abs((s[0] + s[1]) / 2 - mid) <= 5);
      return { name: grain(l[2]), top: l[0], bottom: l[1], thinHoar: dropped };
    });
    return { depth: { from: pit.hs, to: now.hs, change: pit.hs == null ? null : now.hs - pit.hs },
      hard, facets: facet("new"), hints: facet("hint"), redrawn: facet("redrawn"), weak };
  }

  // the pit a main model profile started from, and the model's first profile after it: { pit, start } or null.
  // `pits`: the season file's pits; `main`: the plot's main model run; `ref`: the profile's time (a forecast: its issue)
  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`);
  function startOf(main, pits, ref) {
    const used = ((main.restarts && main.restarts.pits) || []).filter((p) => utc(p.t) <= ref);
    if (!used.length) return null;
    const last = used[used.length - 1], pit = (pits || []).find((p) => p.id === last.id);
    const start = main.nowcast.find((p) => utc(p.t) >= utc(last.t));
    if (!pit || !pit.L || !pit.L.length || !(pit.hs > 0) || !start || !start.L.length || utc(start.t) > ref) return null;
    return { pit, start, t: utc(last.t), days: (ref - utc(last.t)) / 86400e3 };
  }

  return { summary, trace, pitWeak, startOf, faceted, major, HARD_MIN };
})();
if (typeof module !== "undefined") module.exports = SincePit;
