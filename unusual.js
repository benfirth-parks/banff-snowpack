"use strict";
/* How unusual today is against the same date in past winters (ADR-747), for the Today page (today.js): the plot's own depth
   sensor, and how hard the main model's bottom fifth of the pack is, each ranked among the plot's past winters with
   station measurements (research-data/past_winters.json, scripts/build_past_winters.py). Checked against past pits:
   depth calls were on the right side of the usual pit 97% of the time, hardness calls 81%. The share of weak grains and
   of crusts failed the same check, so nothing is said about them. */
const Unusual = (() => {
  const MIN_WINTERS = 5;
  const EDGE = 0.2;        // "unusual": beyond at least 80% of the past winters
  const MAX_AGE_D = 2;     // an older sensor reading is not today's
  const MAX_JUMP_CM = 60;  // a day-to-day jump this large is more likely the sensor than the snow
  const DAY = 86400e3;

  // the table's row of a day (ms, UTC): 1 November is 0, 29 February counts as the 28th; null outside the table
  function dayIndex(ms, days) {
    const d = new Date(ms), y = d.getUTCMonth() >= 7 ? d.getUTCFullYear() : d.getUTCFullYear() - 1;
    const i = Math.floor(ms / DAY) - Date.UTC(y, 10, 1) / DAY, leap = new Date(Date.UTC(y + 1, 1, 29)).getUTCMonth() === 1;
    const k = leap && i >= 120 ? i - 1 : i;  // 1 November + 120 days is 29 February in a leap year
    return k >= 0 && k < days ? k : null;
  }

  // as base_hardness in scripts/build_past_winters.py
  function baseHardness(L) {
    const R = (L || []).filter((r) => r[0] > r[1]);
    if (!R.length) return null;
    const b = 0.2 * Math.max(...R.map((r) => r[0]));
    let thick = 0, sum = 0;
    for (const r of R) if (r[1] < b && r[3] != null) { const w = Math.min(r[0], b) - r[1]; thick += w; sum += w * r[3]; }
    return thick > 0.6 * b ? sum / thick : null;
  }

  // as ground_hardness there: the median over the last 48 h, not reaching back past the last pit
  function groundHardness(main) {
    const N = main.nowcast, ms = (t) => Date.parse(t.length === 13 ? `${t}:00Z` : `${t.slice(0, 16)}Z`), t1 = ms(N[N.length - 1].t);
    const pits = ((main.restarts && main.restarts.pits) || []).map((p) => ms(p.t)).filter((t) => t <= t1);
    const t0 = Math.max(t1 - 48 * 3600e3, ...pits);
    const v = N.filter((p) => ms(p.t) >= t0 && ms(p.t) <= t1).map((p) => baseHardness(p.L)).filter((x) => x != null).sort((a, b) => a - b);
    return v.length ? (v[(v.length - 1) >> 1] + v[v.length >> 1]) / 2 : null;
  }

  function rank(value, plot, key, k) {
    const past = Object.entries(plot.winters).map(([winter, w]) => ({ winter, v: w[key][k] })).filter((x) => x.v != null);
    if (value == null || past.length < MIN_WINTERS) return null;
    const below = past.filter((x) => x.v < value).length, above = past.filter((x) => x.v > value).length, n = past.length;
    const side = (n - above) / n <= EDGE + 1e-9 ? "low" : (n - below) / n <= EDGE + 1e-9 ? "high" : "usual";
    return { value, past, n, below, above, side };
  }

  // today's sensor depth: the last daily value of the live season file, if it is fresh and not a jump
  function sensorToday(daily, nowMs) {
    const h = (daily && daily.hs_station) || [];
    let i = h.length - 1;
    while (i >= 0 && h[i] == null) i--;
    if (i < 0) return null;
    const t = Date.parse(`${daily.d0}T00:00:00Z`) + i * DAY;
    if (nowMs - t > (MAX_AGE_D + 1) * DAY) return null;
    if (i > 0 && h[i - 1] != null && Math.abs(h[i] - h[i - 1]) > MAX_JUMP_CM) return null;
    return { t, v: Math.round(h[i]) };
  }

  /* { depth, base }, each { value, past, n, below, above, side, t } or null. `main` is the live main model file's run,
     `daily` the live season file's daily block, `nowMs` the time of the main model's latest profile. */
  function note(table, site, main, daily, nowMs) {
    const plot = table && table.plots && table.plots[site];
    if (!plot) return null;
    const s = sensorToday(daily, nowMs), ks = s && dayIndex(s.t, table.days), kb = dayIndex(nowMs, table.days);
    const depth = ks == null ? null : rank(s.v, plot, "depth_cm", ks);
    const base = kb == null || main.id !== table.model ? null : rank(groundHardness(main), plot, "base_hardness", kb);
    if (depth) depth.t = s.t;
    return depth || base ? { station: plot.station, depth, base } : null;
  }

  const of = (k, n) => (k === n ? `all ${n}` : `${k} of ${n}`);
  // the sentences; `day` is the date in words
  function depthText(o, day) {
    const d = o.depth;
    if (!d) return null;
    const head = d.side === "low" ? "Thin for the date" : d.side === "high" ? "Deep for the date" : "Usual depth for the date";
    const less = d.below > d.above, k = less ? d.below : d.above;
    return { head, rest: `the ${o.station} sensor reads ${d.value} cm. On ${day} it read ${less ? "less" : "more"} in ${of(k, d.n)} past winters.` };
  }
  function baseText(o) {
    const b = o.base;
    if (!b || b.side === "usual") return null;
    const soft = b.side === "low";
    return { head: `${soft ? "Soft" : "Hard"} near the ground for the date`,
      rest: `the model's bottom fifth of the pack is ${soft ? "softer" : "harder"} than in ${of(soft ? b.above : b.below, b.n)} past winters.` };
  }

  return { note, depthText, baseText, dayIndex, baseHardness, groundHardness, rank, sensorToday };
})();
if (typeof module !== "undefined") module.exports = Unusual;
