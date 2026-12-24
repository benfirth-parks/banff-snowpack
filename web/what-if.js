"use strict";
/* The what-if buttons on the profiles page (ADR-695): the main model's latest forecast run again with 30 cm of new snow,
   or 3 degrees warmer (data/<plot>/<season>_main_whatif.json, snowagent.ops.what_if). This file compares two of those
   profiles and says in plain words what changed. It adds no layer and no number of its own.
   Layers are [top_cm, bottom_cm, grain, hardness, density, temperature, water, flags], heights above ground. */
(function (root) {
  const WEAK = 2, CRUST = 1, WET_PCT = 0.5, TOP_CM = 30;
  const HARD = ["", "fist", "four fingers", "one finger", "pencil", "knife", "ice"];
  const fam = (l) => (l[2] || "").slice(0, 2);
  const cm = (v) => `${Math.round(v)} cm`;
  const thick = (rows, test) => rows.reduce((s, l) => s + (test(l) ? l[0] - l[1] : 0), 0);

  // new and settling snow from the surface down to the first other layer of 1 cm or more
  function freshCm(p) {
    let s = 0;
    for (const l of p.L) {
      if (["PP", "DF"].includes(fam(l))) s += l[0] - l[1];
      else if (l[0] - l[1] >= 1) break;
    }
    return s;
  }
  // mean of a column over the top 30 cm, weighted by thickness; null without values
  function topMean(p, k) {
    let s = 0, w = 0;
    for (const l of p.L) {
      const d = Math.min(l[0], p.hs) - Math.max(l[1], p.hs - TOP_CM);
      if (d > 0 && l[k] != null) { s += d * l[k]; w += d; }
    }
    return w > 0 ? s / w : null;
  }
  const wetCm = (p) => thick(p.L, (l) => l[6] >= WET_PCT);
  const crustCm = (p) => thick(p.L, (l) => (l[7] & CRUST) !== 0);
  // touching rows flagged weak, joined, as [depth of the top under the surface, thickness], surface first
  function weak(p) {
    const out = [];
    for (const l of p.L) {
      if (!(l[7] & WEAK)) continue;
      const last = out[out.length - 1];
      if (last && Math.abs(last.bottom - l[0]) <= 0.15) last.bottom = l[1]; else out.push({ top: l[0], bottom: l[1] });
    }
    return out.map((w) => ({ depth: p.hs - w.top, thick: w.top - w.bottom }));
  }
  const hardName = (h) => (h == null ? null : HARD[Math.min(6, Math.max(1, Math.round(h)))]);

  /* What `what` (a what-if profile) shows that `base` (the forecast at the same hour) does not, as sentences. */
  function say(base, what, id) {
    const out = [], dh = what.hs - base.hs;
    out.push(Math.abs(dh) < 1 ? `Snow depth: ${cm(what.hs)}, the same as in the forecast.`
      : `Snow depth: ${cm(what.hs)}, ${cm(Math.abs(dh))} ${dh > 0 ? "more" : "less"} than in the forecast (${cm(base.hs)}).`);
    const f0 = freshCm(base), f1 = freshCm(what);
    if (Math.abs(f1 - f0) >= 2) out.push(`New and settling snow on top: ${cm(f1)}, against ${cm(f0)}.`);
    const dw = what.swe - base.swe;
    if (Math.abs(dw) >= 3) out.push(`Weight of the snowpack: ${Math.round(Math.abs(dw))} mm of water ${dw > 0 ? "more" : "less"}.`);
    const w0 = wetCm(base), w1 = wetCm(what);
    if (id === "warm" || w1 - w0 >= 1) {
      out.push(w1 < 0.5 && w0 < 0.5 ? "The snow stays dry in both." : Math.abs(w1 - w0) < 1 ? `Wet snow: ${cm(w1)} in both.`
        : `Wet snow: ${cm(w1)}, against ${cm(w0)}.`);
    }
    const c0 = crustCm(base), c1 = crustCm(what);
    if (Math.abs(c1 - c0) >= 1) out.push(`Crusts: ${cm(c1)} in all, against ${cm(c0)}.`);
    const h0 = hardName(topMean(base, 3)), h1 = hardName(topMean(what, 3));
    if (h0 && h1 && what.hs >= TOP_CM && base.hs >= TOP_CM) {
      out.push(h0 === h1 ? `The top 30 cm is about ${h1} hard on average in both.` : `The top 30 cm is about ${h1} hard on average, against ${h0}.`);
    }
    const a = weak(base), b = weak(what);
    if (!a.length && !b.length) out.push("No weak layer is drawn in either.");
    else if (a.length !== b.length) out.push(`Weak layers drawn: ${b.length}, against ${a.length}.`);
    else out.push(`Weak layers drawn: ${b.length} in both; the highest is ${cm(b[0].depth)} down, against ${cm(a[0].depth)}.`);
    return out;
  }

  // the forecast's and the what-if's profile `lead` hours after the issue; null when either is missing
  function pair(file, id, lead) {
    if (!file || !file.forecast || !file.issue) return null;
    const key = new Date(new Date(`${file.issue}:00Z`).getTime() + lead * 36e5).toISOString().slice(0, 13);
    const run = (file.runs || []).find((r) => r.id === id);
    const at = (P) => (P || []).find((p) => p.t === key);
    const base = at(file.forecast.P), what = run && at(run.P);
    return base && what ? { key, run, base, what } : null;
  }

  // the file is used only with the main run it was made from
  const usable = (file, main) => !!(file && main && Array.isArray(file.runs) && file.initial_state_run_id === main.run_id);

  const api = { say, pair, usable, freshCm, wetCm, crustCm, weak, topMean };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.WhatIf = api;
})(typeof self !== "undefined" ? self : this);
