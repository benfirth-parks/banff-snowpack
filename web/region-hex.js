// Regional map: 2.5 km hexagon layer, research preview (ADR-1027). Reads research-data/start-zones/hexagons.json
// (scripts/build_hex_layer.py): the skier reading (SK38-CCL) of the weakest layer at the typical start zone of each
// hexagon. No cut-off is drawn and no hazard class is shown: on past winters the reading was not shown to add to the
// weather record.
"use strict";
window.MapHex = (() => {
  const RAMP = ["#8a1c0e", "#c8371e", "#ef6a32", "#fc9d5a", "#fdd49e", "#fff4d6"];  // the map's SK38-CCL colours, low to high
  const TOP = 3;  // as on the Skier reading tab
  const BAND = { alpine: "Alpine", treeline: "Treeline", "below treeline": "Below treeline", all: "All heights" };
  const IN = { alpine: "alpine ", treeline: "treeline ", "below treeline": "below-treeline ", all: "" };
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const day = (s) => new Date(s + "T12:00:00Z").toLocaleDateString("en-CA", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
  let D = null;
  function accept(d) {
    // the file must say it is research and carry its run; otherwise the layer stays off
    if (!d || d.schema_version !== 1 || !Array.isArray(d.hexagons) || !d.as_of || !d.run_id || !/not a hazard class/i.test(d.label || "")) return null;
    D = d; return D;
  }
  function colour(v) {
    const f = Math.min(1, Math.max(0, v / TOP)) * (RAMP.length - 1), i = Math.min(RAMP.length - 2, Math.floor(f)), t = f - i;
    const h = (c) => c.match(/\w\w/g).map((x) => parseInt(x, 16)); const a = h(RAMP[i]), b = h(RAMP[i + 1]);
    return `rgb(${a.map((x, j) => Math.round(x + (b[j] - x) * t)).join(",")})`;
  }
  const cell = (h, band) => (h.v || {})[band] || null;
  function style(h, band) {
    const c = cell(h, band);
    if (!c) return { fill: "none", stroke: "#6b6b66", "stroke-width": 0.5, "stroke-opacity": 0.45, "pointer-events": "none" };  // no start zone
    if (c[0] == null) return { fill: "#9a9a94", "fill-opacity": 0.45, stroke: "#fff", "stroke-width": 0.6 };  // start zones, nothing to read
    return { fill: colour(c[0]), "fill-opacity": 0.78, stroke: "#fff", "stroke-width": 0.6 };
  }
  function describe(h, band) {
    const c = cell(h, band); if (!c) return "";
    const [v, lo, hi, dep, hs, n] = c; const zones = `${n} ${IN[band]}start zone${n === 1 ? "" : "s"}`;
    const head = `<b>${esc(h.region || "Hexagon")}, 2.5 km hexagon</b>, ${day(D.as_of)}`;
    const snow = hs == null ? "" : `<br>Snow depth about ${hs} cm`;
    if (v == null) return `${head}<br>${zones}: no layer to read yet${snow}<br><span class="tk">Model only. Research, not a hazard rating</span>`;
    return `${head}<br>Skier reading (SK38-CCL) at the typical start zone: <span class="tv">${v.toFixed(2)}</span>` +
      `${n > 1 && lo != null ? `<br>${lo.toFixed(2)} to ${hi.toFixed(2)} across ${zones}` : `<br>${zones}`}` +
      `${dep == null ? "" : `<br>That layer is about ${dep} cm down`}${snow}<br><span class="tk">Model only. Research, not a hazard rating</span>`;
  }
  function note(band) {
    const n = D.hexagons.filter((h) => { const c = cell(h, band); return c && c[0] != null; }).length;
    return `<span class="legend"><span><b>Hexagons</b>, skier reading (SK38-CCL): 0</span><span class="ramp" style="background:linear-gradient(90deg, ${RAMP.join(",")})"></span><span>${TOP} or more</span></span> ` +
      `<b>Research preview.</b> Each 2.5 km hexagon shows the model's reading for the weakest layer at its typical ${IN[band]}start zone on ${day(D.as_of)}, ` +
      `from the main model on 2.5 km forecast weather (${n} hexagons; dots coloured by the weakest layer share this scale while the hexagons are on). Lower means it would be easier for a skier to initiate an avalanche on that layer in the model. ` +
      `On ten past winters this reading sorted the days no better than the weather record alone, so it has not been shown to add anything to the weather, ` +
      `and it has not been compared with any pit or bulletin this winter. It is not a hazard class or a danger rating. Decision support only, not an avalanche forecast. ` +
      `Hexagons drawn as an outline have no ${IN[band]}start zone; grey ones have too little snow to read. No wind loading is in the model. <a href="test-record.html#start-zones">How it was tested</a>.`;
  }
  return { accept, style, describe, note, BAND, TOP, get data() { return D; } };
})();
