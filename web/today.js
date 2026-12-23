// The "Today" front page (ADR-256): one card per study plot from files the site already publishes, read only:
// data/sites.json, each plot's live <season>_main.json and _main_forecasts.json, and the weak layer tracker's day file.
"use strict";
{
  const GRAIN = { PP: ["#00ff00", "new snow"], PPgp: ["#808080", "graupel"], DF: ["#228b22", "decomposing"],
    RG: ["#ffb6c1", "rounds"], FC: ["#add8e6", "facets"], FCxr: ["#6495ed", "rounding facets"], DH: ["#0000ff", "depth hoar"],
    SH: ["#ff00ff", "surface hoar"], MF: ["#ff0000", "melt forms"], MFcr: ["#8b0000", "melt-freeze crust"], IF: ["#00ffff", "ice"] };
  const STATUS = { loading: "getting new load", recent: "buried in the last 7 days", "recently buried": "buried in the last 7 days",
    deep: "deep (100 cm or more)", dormant: "quiet" };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const getJSON = async (u) => { const r = await fetch(u, { cache: "no-cache" }); if (!r.ok) throw new Error(`${u}: ${r.status}`); return r.json(); };
  // Alberta Time: UTC-6 from 1 November 2026, MST (UTC-7) before (the site's convention, ADR-111)
  const atOff = (ms) => (ms >= Date.UTC(2026, 10, 1, 7) ? 6 : 7);
  const fromKey = (k) => new Date(k.length === 13 ? `${k}:00:00Z` : `${k.slice(0, 16)}:00Z`);
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAY = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const local = (d) => new Date(d.getTime() - atOff(d.getTime()) * 3600e3);
  const fmtDay = (d) => { const l = local(d); return `${l.getUTCDate()} ${MON[l.getUTCMonth()]}`; };
  const fmtTime = (d) => { const l = local(d); return `${fmtDay(d)}, ${String(l.getUTCHours()).padStart(2, "0")}:00 ${atOff(d.getTime()) === 6 ? "AT" : "MST"}`; };
  const signed = (v) => `${v > 0.5 ? "+" : v < -0.5 ? "−" : "±"}${Math.abs(Math.round(v))}`;
  const name = (n) => n.replace(/^Sunshine Village - /, "").replace(/ \((Jasper|Yoho)\)$/, "");

  function column(L, hs) {
    // layers [top_cm, bottom_cm, grain, hardness_index, ...]; width by hand hardness (F=1 ... I=6)
    const H = 120, W = 56, top = Math.max(hs, 1);
    return `<svg class="pc-col" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Simulated layering, surface at the top">` +
      L.map((l) => { const g = GRAIN[l[2]] || ["#ccc"]; const w = Math.max(10, Math.min(W, (Number(l[3]) || 1) / 6 * W));
        const y = H * (1 - l[0] / top), h = Math.max(1, H * (l[0] - l[1]) / top);
        return `<rect x="${(W - w).toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="${g[0]}"/>`; }).join("") + "</svg>";
  }

  // chance of a big snow day (ADR-352): only the days that are not over yet
  const pct = (c) => (c < 0.05 ? "under 5%" : `${Math.round(c * 20) * 5}%`);
  function stormLine(sc, id) {
    if (!sc || !sc.plots || !Object.keys(sc.plots).length) return "";
    if (!sc.plots[id]) return '<p class="pc-sc">Chance of a big snow day: not checked at this plot yet.</p>';
    const days = sc.plots[id].filter((d) => Date.parse(d.end_utc) > Date.now());
    if (!days.length) return "";
    const cm = Math.round(sc.event.depth_rise_cm);
    const part = (d) => { const l = local(new Date(d.end_utc)); const t = `${DAY[l.getUTCDay()].slice(0, 3)} ${pct(d.chance)}`;
      return `<span title="${d.runs_over} of ${d.runs} forecast runs reach ${d.mark_mm} mm of water in the 24 hours to ${esc(fmtTime(new Date(d.end_utc)))}">${d.chance >= 0.3 ? `<b>${t}</b>` : t}</span>`; };
    if (days.every((d) => d.chance < 0.05)) {
      const l = local(new Date(days[days.length - 1].end_utc));
      return `<p class="pc-sc">Chance of ${cm} cm or more in a day: under 5% each day to ${DAY[l.getUTCDay()]} evening</p>`;
    }
    return `<p class="pc-sc">Chance of ${cm} cm or more in a day: ${days.map(part).join(" · ")}</p>`;
  }

  // what the main model says has changed since the plot's last pit (ADR-420): depth and hardening, the two changes that
  // held up at past pits; the profiles page has the rest, with how often each line was right
  async function sinceLine(live, main, now, href) {
    const used = (main.restarts && main.restarts.pits) || [];
    if (!used.length) return "no plot pit yet this winter";
    const day = esc(fmtDay(fromKey(used[used.length - 1].t)));
    try {
      const o = SincePit.startOf(main, (await getJSON(live.file)).pits, fromKey(now.t));
      if (!o) return `last plot pit ${day}`;
      const s = SincePit.summary(o.pit, o.start, now), cm = s.hard.filter((b) => b.dir === "harder").reduce((a, b) => a + b.top - b.bottom, 0);
      return `<a href="${esc(href)}#since-card">since the ${day} pit</a>: ${signed(s.depth.change)} cm${cm ? `, ${Math.round(cm)} cm of its snow harder` : ""}`;
    } catch (e) { return `last plot pit ${day}`; }
  }

  // the layers of today's profile most likely to be wrong (ADR-474); the profiles page says how often and what else to look for
  function checkLine(table, site, main, now, tNow, href) {
    const o = WhatToCheck.note(now, table, site.id, ((main.restarts && main.restarts.pits) || []).some((p) => fromKey(p.t) <= tNow), tNow);
    if (!o) return "";
    const NAME = { new: "new snow", rounds: "rounds", facets: "facets", melt: "crust", hoar: "surface hoar" }, by = {};
    for (const x of o.layers) (by[x.group] = by[x.group] || []).push(Math.round(x.down));
    const what = Object.entries(by).map(([g, d]) => `${NAME[g]} ${d.sort((a, b) => a - b).join(", ").replace(/, (\d+)$/, " and $1")} cm down`).join("; ");
    return `<p class="pc-wl"><a href="${esc(href)}#check-card">Check when you dig</a>: ${what ? `${esc(what)} (${o.layers.length === 1 ? "the model's most doubtful layer" : "the model's most doubtful layers"}).` : "no layer stands out as doubtful."}</p>`;
  }

  async function card(site, storm, check) {
    const live = site.seasons.filter((s) => s.live && s.main).slice(-1)[0];
    if (!live) return { site, html: `<article class="pc"><h2>${esc(name(site.name))}</h2><p class="note">No live season.</p></article>` };
    const main = (await getJSON(live.main)).main;
    const now = main.nowcast[main.nowcast.length - 1], tNow = fromKey(now.t);
    const wkKey = new Date(tNow.getTime() - 7 * 86400e3).toISOString().slice(0, 13);
    const wk = main.nowcast.find((n) => n.t === wkKey);
    let fc = null, wl = null;
    try {
      const f = await getJSON(live.main_forecasts); const iss = f.issues[f.issues.length - 1];
      if (iss && iss.P && iss.P.length) fc = iss.P[iss.P.length - 1];
    } catch (e) { fc = null; }
    try {
      const w = await getJSON(`research-data/weak_layers/${site.id}_${live.season}.json`);
      const names = Object.fromEntries(w.tracks.map((t) => [t.id, t.name])); const d = w.days[w.days.length - 1];
      const weak = d.layers.filter((l) => l.weak).sort((a, b) => b.signs - a.signs || a.depth - b.depth);
      wl = { day: d.t, layer: weak[0] ? { name: names[weak[0].id] || weak[0].grain, depth: weak[0].depth, status: weak[0].status } : null, n: weak.length };
    } catch (e) { wl = null; }
    const ch = wk ? now.hs - wk.hs : null;
    const href = `profiles.html?site=${encodeURIComponent(site.id)}&season=${encodeURIComponent(live.season)}`;
    const since = await sinceLine(live, main, now, href);
    const wlLine = !wl ? "" : wl.layer ?
      `Buried weak layer to watch: <b>${esc(wl.layer.name)}</b>, ${Math.round(wl.layer.depth)} cm down, ${esc(STATUS[wl.layer.status] || wl.layer.status)}${wl.n > 1 ? ` (${wl.n} weak layers in all)` : ""}.` :
      "No buried weak layer in the model today.";
    return { site, tNow, generated: live.live && live.live.generated_utc, html: `<article class="pc">
  <h2><a href="${esc(href)}">${esc(name(site.name))}</a></h2>
  <div class="pc-main">
    <div>
      <p class="pc-hs">${Math.round(now.hs)} cm</p>
      <p class="pc-d">snow depth${ch == null ? "" : ` · <span class="${ch > 2 ? "pc-up" : ""}">${signed(ch)} cm</span> in 7 days`}</p>
      <p class="pc-d">${fc ? `in 3 days: ${Math.round(fc.hs)} cm on the forecast (${signed(fc.hs - now.hs)} cm)` : "no forecast run today"}</p>
      <p class="pc-d">${since}</p>
    </div>
    ${column(now.L, now.hs)}
  </div>
  ${stormLine(storm, site.id)}
  <p class="pc-wl">${wlLine}</p>
  ${checkLine(check, site, main, now, tNow, href)}
  <p class="pc-go"><a href="${esc(href)}">Open the profile →</a> · <a href="plot-sheet.html?site=${encodeURIComponent(site.id)}">Print a page</a></p>
</article>` };
  }

  async function init() {
    const box = $("plots");
    let sites;
    try { sites = (await getJSON("data/sites.json")).sites; } catch (e) { box.innerHTML = `<p class="note">Could not load the plots (${esc(e.message)}).</p>`; return; }
    const storm = await getJSON("data/storm_chance.json").catch(() => null);
    const check = await getJSON("research-data/what_to_check.json").catch(() => null);
    const cards = await Promise.all(sites.map((s) => card(s, storm, check).catch((e) => ({ site: s, html: `<article class="pc"><h2>${esc(name(s.name))}</h2><p class="note">Could not load this plot (${esc(e.message)}).</p></article>` }))));
    box.innerHTML = cards.map((c) => c.html).join("");
    box.setAttribute("aria-busy", "false");
    const t = cards.map((c) => c.tNow).filter(Boolean).sort((a, b) => b - a)[0];
    if (t) {
      const l = local(t);
      $("today-title").textContent = `Simulated snowpack at the study plots, ${DAY[l.getUTCDay()]} ${fmtDay(t)}`;
      $("today-when").textContent = `Model state at ${fmtTime(t)}.`;
    }
    const used = new Set(cards.flatMap((c) => (c.html.match(/fill="(#[0-9a-f]{6})"/g) || []).map((m) => m.slice(6, 13))));
    $("today-legend").innerHTML = Object.values(GRAIN).filter((g) => used.has(g[0])).map((g) => `<span class="key"><span class="swatch" style="background:${g[0]}"></span>${esc(g[1])}</span>`).join("");
  }
  init();
}
