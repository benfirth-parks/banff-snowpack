// The research summary (research.html, ADR-1014): this winter's blind test from data/blind_test.json, the newest day of
// research-data/updates.json and the newest change in research-data/model_changes.json. The full lists are drawn by
// research.js on test-record.html.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const load = (u) => fetch(u, { cache: "no-cache" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
  const day = (iso, year) => new Date(iso.slice(0, 10) + "T12:00:00Z").toLocaleDateString("en-GB",
    { day: "numeric", month: "long", timeZone: "UTC", ...(year ? { year: "numeric" } : {}) });
  const PLOT = { BOW: "Bow Summit", GOAT: "Goat's Eye", SIMP: "Simpson", PARK: "Parker Ridge" };
  const n100 = (v) => (v * 100).toFixed(1);
  const fail = (id) => () => { $(id).innerHTML = '<p class="muted">Not available just now.</p>'; };

  // the first sentence is shown and the rest is one tap away
  const split = (t) => { const m = /^[\s\S]*?[^\s.][.!?](?=\s+[A-Z])/.exec(t); return m ? [m[0], t.slice(m[0].length).trim()] : [t, ""]; };

  load("data/blind_test.json").then((B) => {
    const ours = (B.entries || []).filter((e) => /^Carver Daniels/.test(e.name) && e.cases);
    if (!ours.length) { $("bl").innerHTML = "<p>No pit has been scored yet this winter.</p>"; return; }
    const most = ours.reduce((a, b) => (b.cases > a.cases ? b : a));
    $("bl").innerHTML = `<table><thead><tr><th>Frozen copy</th><th>Our model</th><th>Plain SNOWPACK</th><th>We were closer</th></tr></thead><tbody>${
      ours.map((e) => `<tr><td>${day(e.frozen_utc)}<small>${Object.entries(e.by_plot || {}).map(([k, v]) => `${esc(PLOT[k] || k)} ${v.cases}`).join(", ")}</small></td>` +
        `<td><b>${n100(e.composite)}</b></td><td>${n100(e.standard_composite)}</td><td>${e.won} of ${e.cases}</td></tr>`).join("")
    }</tbody></table><p class="small">Average scores out of 100; a pit can count for more than one forecast. ${
      most.cases < 20 ? "This is far too few to decide anything. About 20 to 25 are expected by spring." : ""}</p>`;
  }).catch(fail("bl"));

  const VERD = { kept: "Adopted", "no gain": "No improvement", worse: "Made it worse", info: "Finding", running: "In progress" };
  const KIND = { model: "Main model", settings: "Settings", site: "This site", score: "Scores", check: "Check", data: "Data", test: "Test" };
  const item = (it) => {
    const [first, rest] = split(it.text);
    const k = [KIND[it.kind] || it.kind, it.kind === "test" ? VERD[it.verdict] : ""].filter(Boolean).join(" · ");
    return `<details class="fold nw"><summary><span>${esc(k)}</span><br>${esc(first)}</summary><p>${esc(rest || "No more detail for this one.")}</p></details>`;
  };
  load("research-data/updates.json").then((U) => {
    const d = (U.days || [])[0];
    if (!d) return fail("up-list")();
    const rank = (it) => (it.important ? 0 : it.kind !== "test" ? 1 : 2);
    const items = [...d.items].sort((a, b) => rank(a) - rank(b)), SHOWN = 3;
    $("up-date").textContent = day(d.date, true);
    $("up-list").innerHTML = items.slice(0, SHOWN).map(item).join("") + (items.length > SHOWN
      ? `<details class="fold"><summary>${items.length - SHOWN} more from this day</summary>${items.slice(SHOWN).map(item).join("")}</details>` : "");
  }).catch(fail("up-list"));

  load("research-data/model_changes.json").then((D) => {
    const c = D.changes[0];
    $("chg-list").innerHTML = `<p><b>${esc(c.title)}</b> (${day(c.date)}). ${esc(c.text)}</p>`;
  }).catch(fail("chg-list"));
})();
