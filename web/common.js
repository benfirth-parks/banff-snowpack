// Shared by the site's pages (ADR-1010, ADR-1011): the one table of grain colours and names, dates written one way
// (30 Dec 2026), and the small profile drawing. Load it before a page's own script.
"use strict";
const Snow = (() => {
  // colour, plain name, name in the international classification
  const TABLE = {
    PP: ["#ffde00", "new snow", "Precipitation particles"], PPgp: ["#ffde00", "graupel", "Graupel"],
    MM: ["#999999", "machine-made snow", "Machine-made"], DF: ["#f1f501", "settling new snow", "Decomposing and fragmented"],
    RG: ["#ffccd9", "rounds", "Rounded grains"], FC: ["#b2edff", "facets", "Faceted crystals"],
    FCxr: ["#dacef4", "rounding facets", "Rounding faceted"], DH: ["#4678e8", "depth hoar", "Depth hoar"],
    SH: ["#ee3a1d", "surface hoar", "Surface hoar"], MF: ["#d5ebb5", "melt forms", "Melt forms"],
    MFcr: ["#addd8e", "melt-freeze crust", "Melt-freeze crust"], IF: ["#a3ddbb", "ice", "Ice formation"],
  };
  const pick = (k) => Object.fromEntries(Object.entries(TABLE).map(([g, t]) => [g, [t[0], t[k]]]));
  const GRAIN = pick(1), FORMAL = pick(2);
  const EDGE = "rgba(60,60,60,.55)";  // thin outline, so the pale grain colours show on white
  // the table's key for a grain code as written in a file ("FCso" -> "FC"), or null
  const key = (c) => { const s = c || "", k = ["MFcr", "FCxr", "PPgp"].find((x) => s.startsWith(x)) || s.slice(0, 2); return TABLE[k] ? k : null; };
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // "2026-12-30..." -> "30 Dec", "30 Dec 2026" or "Dec"; the date is used as written, with no time zone shift
  const dayMonth = (iso) => `${Number(iso.slice(8, 10))} ${MON[Number(iso.slice(5, 7)) - 1]}`;
  const dayMonthYear = (iso) => `${dayMonth(iso)} ${iso.slice(0, 4)}`;
  const month = (iso) => MON[Number(iso.slice(5, 7)) - 1];

  /* A small profile: layers [top_cm, bottom_cm, grain, hardness 1-6, ...], bars from the right, longer = harder.
     `scale` (cm) is the height the drawing stands for, so several plots can share one; `mark` is a depth below the
     surface (cm) to point at. Without a scale: the pack fills the height, with no axis. */
  function column(L, hs, { scale = null, mark = null, label = "Simulated layering, surface at the top" } = {}) {
    const axis = scale != null, H = axis ? 200 : 120, W = axis ? 128 : 56, top = Math.max(axis ? scale : hs, 1), n = (v) => v.toFixed(1);
    const y = (cm) => H * (1 - cm / top);
    let s = L.filter((l) => l[0] > l[1]).map((l) => {
      const g = GRAIN[key(l[2])] || ["#ccc"], w = Math.max(W * 0.17, W * Math.min(6, Number(l[3]) || 1) / 6);
      return `<rect x="${n(W - w)}" y="${n(y(l[0]))}" width="${n(w)}" height="${n(Math.max(1, y(l[1]) - y(l[0])))}" fill="${g[0]}" stroke="${EDGE}" stroke-width="0.7" vector-effect="non-scaling-stroke"/>`;
    }).join("");
    if (!axis) return `<svg class="pc-col" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${label}">${s}</svg>`;
    const step = top > 250 ? 100 : top > 60 ? 50 : 25;
    for (let v = 0; v <= top; v += step) s += `<text x="${W + 20}" y="${n(Math.min(H, y(v) + 4))}">${v}</text>`;
    if (mark != null && mark <= hs) { const m = n(y(hs - mark)); s += `<path class="pc-mark" d="M${W + 4} ${m}l9 -5v10z"/>`; }
    return `<svg class="pc-prof" viewBox="0 -8 ${W + 44} ${H + 12}" role="img" aria-label="${label}">${s}<line class="pc-ground" x1="0" x2="${W}" y1="${H}" y2="${H}"/></svg>`;
  }
  return { GRAIN, FORMAL, EDGE, key, MON, dayMonth, dayMonthYear, month, column };
})();
if (typeof module !== "undefined") module.exports = Snow;
