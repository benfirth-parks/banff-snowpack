"use strict";
/* The day's snowpack at one plot in plain sentences (ADR-522), for the Today page (today.js). Written by fixed rules from
   what the site already publishes: the main model's latest profile, the weak layer tracker's day, the change since the
   plot's last pit (since-pit.js) and the trust-less note (trust-less.js). It adds no number, layer or claim of its own,
   and leaves out what past pits show the model can't tell: when a layer was buried, how hard a weak layer is, when one
   has gone, whether facets in the pit's own snow are growing or rounding, and what softened.
   Layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water, flags], surface first. */
const PlainSummary = (() => {
  const KIND = { PP: "fresh", DF: "fresh", RG: "rounds", FC: "facets", DH: "facets", SH: "facets", MF: "melt", IF: "melt" };
  const NAME = { fresh: "new and settling snow", rounds: "rounded grains", rounding: "rounding facets", facets: "facets", melt: "melt-freeze snow" };
  const WEAK = { FC: "facets", DH: "depth hoar", SH: "surface hoar" };
  const LOAD_MM = 10;    // the tracker's own mark for "getting new load"
  const MIN_CM = 5;      // thinner bands, crusts among them, are folded into the snow around them
  const MIN_SHARE = 0.1;
  const MAX_BANDS = 4;
  const MAX_AGE_D = 2;   // an older tracker file is not used

  const cm = (v) => Math.round(v);
  const kind = (l) => ((l[2] || "") === "FCxr" ? "rounding" : KIND[(l[2] || "").slice(0, 2)] || null);
  const ago = (n) => (n < 1 ? "today" : n < 2 ? "yesterday" : `${n} days ago`);
  const and = (a) => (a.length > 1 ? `${a.slice(0, -1).join(", ")} and ${a[a.length - 1]}` : a[0]);

  // the pack as a few bands from the surface down; thin ones join the thicker neighbour, so the bands always add up
  function bands(p) {
    const L = p.L.filter((l) => l[0] > l[1]).sort((a, b) => b[0] - a[0]);
    let B = [];
    const push = (out, b) => { const last = out[out.length - 1]; if (last && last.kind === b.kind) last.bottom = b.bottom; else out.push({ ...b }); };
    for (const l of L) push(B, { kind: kind(l), top: l[0], bottom: l[1] });
    const thick = (b) => b.top - b.bottom, min = Math.max(MIN_CM, MIN_SHARE * p.hs);
    while (B.length > 1) {
      const i = B.reduce((k, b, j) => (thick(b) < thick(B[k]) ? j : k), 0);
      if (thick(B[i]) >= min && B[i].kind && B.length <= MAX_BANDS) break;
      const up = B[i - 1], dn = B[i + 1];
      B[i].kind = (!dn || (up && thick(up) >= thick(dn)) ? up : dn).kind;
      const out = [];
      B.forEach((b) => push(out, b));
      B = out;
    }
    return { B, hoar: B.length > 0 && B[B.length - 1].kind === "facets" && lowest(L) === "DH" };
  }
  // the grain at the ground, a crust there apart
  const lowest = (L) => { const l = [...L].reverse().find((x) => kind(x) !== "melt"); return l ? l[2].slice(0, 2) : null; };

  function pack(p) {
    const { B, hoar } = bands(p);
    if (!B.length || !B[0].kind) return null;
    const what = (b, i) => NAME[b.kind] + (hoar && i === B.length - 1 ? ", with depth hoar at the ground" : "");
    if (B.length === 1) return `Nearly the whole pack is ${what(B[0], 0)}.`;
    const part = B.map((b, i) => `${cm(b.top - b.bottom)} cm of ${what(b, i)}`);
    return part.length === 2 ? `About ${part.join(" over ")}.` : `From the top down: about ${part.slice(0, -1).join(", ")}, then ${part[part.length - 1]}.`;
  }

  // where a height in one profile is in a later one, by the snow's water below it (settling and new snow don't move it)
  function carry(from, to, z) {
    const water = (L, h) => L.reduce((s, l) => s + Math.max(0, Math.min(h, l[0]) - l[1]) * (l[4] || 0) / 100, 0);
    const want = water(from.L, z);
    let w = 0;
    for (const l of [...to.L].sort((a, b) => a[1] - b[1])) {
      const d = (l[4] || 0) / 100, full = (l[0] - l[1]) * d;
      if (d > 0 && w + full >= want - 1e-6) return l[1] + Math.max(0, want - w) / d;
      w += full;
    }
    return null;
  }

  // the snow at a height in the start profile has since melted off or turned to melt forms
  function melted(start, now, z) {
    const h = carry(start, now, z), l = h == null ? null : now.L.find((x) => h <= x[0] && h >= x[1]);
    return !l || kind(l) === "melt";
  }

  // the tracker's first weak layer (the Today page's order), at its depth in the latest profile
  function weakest(main, weak, now, utc) {
    const d = weak && weak.days && weak.days[weak.days.length - 1];
    if (!d || utc(now.t) - utc(`${d.t}T18`) > MAX_AGE_D * 86400e3) return null;
    // a pit since the tracker's day redrew the snowpack: its layers can't be placed in today's profile
    if (((main.restarts && main.restarts.pits) || []).some((p) => utc(p.t) > utc(`${d.t}T18`) && utc(p.t) <= utc(now.t))) return { redrawn: true };
    const all = d.layers.filter((l) => l.weak).sort((a, b) => b.signs - a.signs || a.depth - b.depth), l = all[0];
    if (!l) return { none: true };
    const then = main.nowcast.find((n) => n.t === `${d.t}T18`), top = then && carry(then, now, then.hs - l.depth);
    return { grain: l.grain, depth: top == null ? l.depth : Math.max(0, now.hs - top), load: l.load3_mm, day: d.t, n: all.length };
  }

  /* The sentences for one plot, [{ key, text }], or null without a profile. `d`: { site (id), main, pits, weak (tracker
     file or null), trust (trust_less.json or null) }. From the page: `fmtDay` writes a Date's local day, `dayNo` numbers
     it, `utc` reads the files' time keys. */
  function lines(d, { fmtDay, dayNo, utc }) {
    const main = d.main, now = main.nowcast[main.nowcast.length - 1];
    if (!now || !(now.hs > 0) || !(now.L || []).length) return null;
    const t = utc(now.t), out = [], used = ((main.restarts && main.restarts.pits) || []).filter((p) => utc(p.t) <= t);
    const say = (key, text) => { if (text) out.push({ key, text }); };
    say("pack", pack(now));

    const w = weakest(main, d.weak, now, utc), o = used.length ? SincePit.startOf(main, d.pits, t) : null;
    const s = o ? SincePit.summary(o.pit, o.start, now) : null;
    if (w && w.none) say("weak", "The model has no buried weak layer.");
    else if (w && w.redrawn) say("weak", "The list of weak layers catches up with the new pit at the next update.");
    else if (w) {
      say("weak", `The weak layer to watch first is ${WEAK[w.grain]} ${w.depth < 2 ? "near the surface" : `${cm(w.depth)} cm down`}${w.n > 1 ? ` (${w.n} weak layers in all)` : ""}.` +
        (w.load >= LOAD_MM ? ` The snow above it gained ${cm(w.load)} mm of water in the 3 days to ${fmtDay(utc(`${w.day}T18`))}.` : ""));
    }

    if (!used.length) say("pit", "No pit has been dug here yet this winter, so this comes from weather alone.");
    else {
      const at = utc(used[used.length - 1].t), when = `the ${fmtDay(at)} pit (${ago(dayNo(t) - dayNo(at))})`;
      if (!s || s.depth.change == null) say("pit", `The model restarted from ${when}.`);
      else {
        const ch = cm(s.depth.change), old = s.hard.filter((b) => b.dir === "harder").reduce((a, b) => a + b.top - b.bottom, 0);
        say("since", `Since ${when} the snow is ${ch ? `${Math.abs(ch)} cm ${ch > 0 ? "deeper" : "shallower"}` : "as deep as it was"}` +
          `${old ? `, and ${cm(old)} cm of the older snow has got harder` : ""}.`);
        const kept = s.weak.filter((x) => !x.thinHoar && !melted(o.start, now, (x.top + x.bottom) / 2));
        if (kept.length) say("healed", `That pit had ${kept.length > 1 ? "weak layers" : "a weak layer"} (${and([...new Set(kept.map((x) => x.name))])}). Treat ${kept.length > 1 ? "them" : "it"} as still there: the model can't tell when one has healed.`);
      }
    }
    const tr = d.trust && TrustLess.note(now, d.trust, d.site, used.length > 0);
    if (tr) say("trust", `Trust this less than usual: the model has matched pits worse in ${tr.deep && tr.warm ? "deep, warm or wet" : tr.deep ? "deep" : "warm or wet"} snow.`);
    return out;
  }

  return { lines, bands, pack, carry, weakest };
})();
if (typeof module !== "undefined") module.exports = PlainSummary;
