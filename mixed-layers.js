/* Mixed layers (ADR-504): the second grain type of a layer, for display. The model's comes in the flag bits of its rows
 * (main_model.site_rows), a pit's in the pit record's g2 list, one code per layer. Neither changes a layer's first type. */
(function (root) {
  "use strict";
  const BITS = [[8, "RG"], [16, "FC"], [32, "DH"], [64, "DF"]];
  const same = (first, second) => second.slice(0, 2) === first.slice(0, 2)
    || (first.startsWith("FCxr") && second.startsWith("RG")) || (first.startsWith("RGxf") && second.startsWith("FC"));
  // the second type of one layer row, or null
  function second(L) {
    const g = L.g2 || (BITS.find(([b]) => (L[7] || 0) & b) || [])[1];
    return g && L[2] && !same(L[2], g) ? g : null;
  }
  // a pit's rows, each carrying what the observer wrote second
  const pitRows = (pit) => (pit.g2 ? pit.L.map((L, i) => Object.assign([...L], { g2: pit.g2[i] || null })) : pit.L);
  // "FC (DH)", the way observers write it
  const code = (L) => (second(L) ? `${L[2]} (${second(L)})` : L[2]);
  const api = { second, pitRows, code };
  if (typeof module !== "undefined" && module.exports) module.exports = api; else root.MixedLayers = api;
})(typeof self !== "undefined" ? self : this);
