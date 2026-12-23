"use strict";
/* Where slightly different weather changes the main model's layers (ADR-580). The daily run steps the main model ten
   more times, each on weather that drifts by about the size of the known input errors, and saves for every layer of
   the shown profile the share of those copies that draw another kind of grain at the same relative height
   (data/<plot>/<season>_main_spread.json). On past winters the snow the copies disagreed on matched the next pit
   far less often, so the profiles page (app.js) folds that share into the layer confidence bar (ADR-288) with the
   fit of research-data/weather_copies.json. Display only: no layer is changed and no copy is shown. The same
   arithmetic as snowagent.web.weather_copies.adjust. */
(function (root) {
  const clip = (p) => Math.min(0.99, Math.max(0.01, p));
  const logit = (p) => Math.log(clip(p) / (1 - clip(p)));

  // The share of past pits that showed the model's grain group, given the table's share and the disagreement (0..1).
  function adjust(own, d, coef) {
    return 1 / (1 + Math.exp(-(coef[0] + coef[1] * logit(own) + coef[2] * d)));
  }

  /* The disagreement per layer row for the profile at `key` ("YYYY-MM-DDTHH"), or null when the file is not for this
     run (`runId`), has no entry for the time, or does not match the profile's rows. */
  function at(spread, runId, key, nRows) {
    if (!spread || !spread.t || spread.run_id !== runId) return null;
    const i = spread.t.indexOf(key);
    const d = i < 0 ? null : spread.d[i];
    return d && d.length === nRows ? d : null;
  }

  /* `conf`: the page's layer confidence per row ({group, own, dist: [{k, p}], ...} or null). Returns the same list
     with `own` and `dist` moved by the copies' disagreement and `copies: {differ, n}` added, where there is one. */
  function apply(conf, d, fit, fromPit, n) {
    const coef = fit && fit.coef && fit.coef[fromPit ? "pits" : "hide"];
    if (!conf || !d || !coef) return conf;
    const copies = n || (fit && fit.copies) || 10;
    return conf.map((c, i) => {
      if (!c || d[i] == null) return c;
      const own = adjust(c.own, d[i], coef);
      const rest = 1 - c.own;
      const dist = c.dist.map((x) => ({ k: x.k, p: x.k === c.group ? own : rest > 0 ? x.p * (1 - own) / rest : x.p }))
        .sort((a, b) => b.p - a.p);
      return { ...c, own, dist, tableOwn: c.own, copies: { differ: Math.round(d[i] * copies), n: copies } };
    });
  }

  const api = { adjust, at, apply };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.WeatherCopies = api;
})(typeof window !== "undefined" ? window : globalThis);
