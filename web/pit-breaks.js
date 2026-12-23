"use strict";
/* Where the last pit's stability tests broke, carried down through the snow in the main model's profile (ADR-444). Used
   by the profiles page (app.js), after reported-hoar.js. An observation from a pit, never a model output: no layer of
   the model is changed and nothing here says a slope is unstable.

   A break sits at its share of the pit's own snow depth in the model's first profile after the pit. From there it is
   followed by the water below it, and keeps its share of the snow depth when the model restarts from a newer pit: the
   same rules as reported surface hoar (ADR-437).
   Profile layers are [top_cm, bottom_cm, grain, hardness, density, ...], heights above the ground. */
const PitBreaks = (() => {
  const Find = typeof ReportedHoar !== "undefined" ? ReportedHoar : require("./reported-hoar.js");
  const MAX_DAYS = 30;       // breaks were tested, and repeat, for about a month; older ones are not drawn
  const SAME_CM = 2;         // tests this close broke the same layer (lab.services.stability.pit_breaks)
  const NO_DENSITY = 200;    // as reported-hoar.js
  /* Past winters to 2022-23, marks placed by these rules and up to MAX_DAYS old, next pit with a recorded break: how
     often one of its breaks was within 10 cm of the mark, and how often breaks in other winters' pits at the plot and
     time of year were. `height`: the same for the height above the ground measured in the first pit. */
  const PAST = { marks: 372, pits: 203, hit: 0.45, chance: 0.31, height: { hit: 0.50, chance: 0.28 } };

  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`);
  const TYPE = /^(CT|DT|ECT|PST|RB|ST|COMPRESSION|DEEPTAP|EXTENDEDCOLUMN|PROPAGATIONSAW|RUTSCHBLOCK|SHOVELSHEAR)$/;

  // the test's result in short ("CT13 SP"), or null when it did not break or has no result on file
  function label(t) {
    const res = String(t.result || "").replace(/\s+/g, "").toUpperCase();
    if (!res || !TYPE.test(String(t.type || "").replace(/\s+/g, "").toUpperCase()) || /^(CTN|DTN|CTX|ECTX)/.test(res)) return null;
    const taps = !/\d/.test(res) && t.score > 0 ? String(Math.round(t.score)) : "";
    return `${res}${taps}${t.fracture_character ? ` ${t.fracture_character}` : ""}`;
  }

  // the pit's breaks, top first: [{ height, tests }], one per layer
  function breaks(pit) {
    const out = [];
    const all = (pit.tests || []).map((t) => ({ height: t.height_cm, text: label(t) }))
      .filter((b) => b.text && b.height != null && b.height >= 0 && b.height <= pit.hs + SAME_CM).sort((a, b) => b.height - a.height);
    for (const b of all) {
      const last = out[out.length - 1];
      if (last && last.height - b.height <= SAME_CM) { if (!last.tests.includes(b.text)) last.tests.push(b.text); }
      else out.push({ height: Math.min(b.height, pit.hs), tests: [b.text] });
    }
    return out;
  }

  function waterBelow(p, z) {
    let w = 0;
    for (const l of p.L) w += Math.max(0, Math.min(z, l[0]) - l[1]) * (l[4] == null ? NO_DENSITY : l[4]) / 100;
    return w;
  }

  /* The last pit before `ref` with a stability test on file, and its breaks in the profile `p` ({hs, L}); null without
     one. `ref`: the time of the measured state the profile grew from (a forecast's issue time, else its own time); `t`:
     the profile's time. status: "drawn" | "old" (over MAX_DAYS) | "none" (no break recorded) | "early" (the model has no
     profile since the pit). `untested`: a newer pit has no test on file. */
  function at(main, pits, p, ref, t) {
    const dug = (pits || []).filter((x) => utc(x.t) <= ref).sort((a, b) => utc(a.t) - utc(b.t));
    const pit = dug.filter((x) => (x.tests || []).length).pop();
    if (!pit) return null;
    const o = { pit, days: (t - utc(pit.t)) / 86400e3, untested: dug[dug.length - 1] !== pit ? dug[dug.length - 1] : null, marks: [],
      // a break the page cannot place or read: no height, or no result on file
      unread: pit.tests.some((x) => (label(x) && x.height_cm == null) || (!x.result && x.height_cm != null)) };
    const found = pit.hs > 0 ? breaks(pit) : [];
    if (!found.length) return { ...o, status: "none" };
    if (o.days > MAX_DAYS) return { ...o, status: "old", marks: found };
    const run = main.nowcast.filter((x) => x.L && x.L.length && utc(x.t) <= ref), start = run.find((x) => utc(x.t) >= utc(pit.t));
    if (!start) return { ...o, status: "early", marks: found };
    const later = ((main.restarts && main.restarts.pits) || []).filter((r) => utc(r.t) > utc(start.t) && utc(r.t) <= ref);
    const marks = found.map((b) => {
      let mm = waterBelow(start, b.height / pit.hs * start.hs);
      for (const r of later) {
        const after = run.find((x) => utc(x.t) >= utc(r.t)), before = run.filter((x) => utc(x.t) < utc(r.t)).pop();
        if (!after) break;
        const hit = Find.find(before.L, mm);
        mm = hit ? waterBelow(after, hit.cm / before.hs * after.hs) : Infinity;
      }
      const hit = Find.find(p.L, mm);
      return { ...b, down: pit.hs - b.height, now: hit ? hit.cm : null, depth: hit ? Math.max(0, p.hs - hit.cm) : null };
    });
    return { ...o, status: "drawn", marks };
  }

  return { at, breaks, label, MAX_DAYS, PAST };
})();
if (typeof module !== "undefined") module.exports = PitBreaks;
