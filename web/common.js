// Shared by the site's pages (ADR-1010): the one table of grain colours and names, and dates written one way (30 Dec 2026).
"use strict";
const Snow = (() => {
  const GRAIN = { PP: ["#ffde00", "new snow"], PPgp: ["#ffde00", "graupel"], DF: ["#f1f501", "decomposing"],
    RG: ["#ffccd9", "rounds"], FC: ["#b2edff", "facets"], FCxr: ["#dacef4", "rounding facets"], DH: ["#4678e8", "depth hoar"],
    SH: ["#ee3a1d", "surface hoar"], MF: ["#d5ebb5", "melt forms"], MFcr: ["#addd8e", "melt-freeze crust"], IF: ["#a3ddbb", "ice"] };
  const EDGE = "rgba(60,60,60,.55)";  // thin outline, so the pale grain colours show on white
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // "2026-12-30..." -> "30 Dec", "30 Dec 2026" or "Dec"; the date is used as written, with no time zone shift
  const dayMonth = (iso) => `${Number(iso.slice(8, 10))} ${MON[Number(iso.slice(5, 7)) - 1]}`;
  const dayMonthYear = (iso) => `${dayMonth(iso)} ${iso.slice(0, 4)}`;
  const month = (iso) => MON[Number(iso.slice(5, 7)) - 1];
  return { GRAIN, EDGE, MON, dayMonth, dayMonthYear, month };
})();
if (typeof module !== "undefined") module.exports = Snow;
