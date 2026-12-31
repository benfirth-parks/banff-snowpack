// Shared by every page of the snowpack site: the "Updated" stamp in the top menu, read from the daily status file.
(function () {
  var box = document.getElementById("site-upd");
  if (!box) return;
  fetch("data/status.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (s) {
    if (!s || !s.generated_utc) return;
    var t = new Date(s.generated_utc);
    if (isNaN(t)) return;
    // Alberta Time, UTC-6 all year from 1 November 2026 (the site's convention, ADR-111)
    var at = new Date(t.getTime() - 6 * 3600 * 1000);
    var mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][at.getUTCMonth()];
    var hh = String(at.getUTCHours()).padStart(2, "0"), mm = String(at.getUTCMinutes()).padStart(2, "0");
    box.textContent = "Updated " + at.getUTCDate() + " " + mon + ", " + hh + ":" + mm + " AT";
    box.title = "Last daily update of the site's data (Alberta Time)";
  }).catch(function () {});
})();

// A link to something inside a folded section opens the section first (ADR-1014).
(function () {
  function open() {
    var e = /^#[\w-]+$/.test(location.hash) && document.getElementById(location.hash.slice(1)), f = e && e.closest("details:not([open])");
    if (!f) return;
    for (; f; f = f.parentElement && f.parentElement.closest("details")) f.open = true;
    e.scrollIntoView();
  }
  open();
  window.addEventListener("hashchange", open);
})();
