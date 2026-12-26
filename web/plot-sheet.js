"use strict";
/* One printable page per study plot (ADR-490): the main model's latest profile, the weak layer tracker's day, what
   changed since the last pit, and where people reported surface hoar or the pit's tests broke. Read only, from the
   files and rules the Today, Profiles and Weak layers pages use; it adds no number of its own. */
const PlotSheet = (() => {
  const GRAIN = { PP: ["#00ff00", "new snow"], PPgp: ["#808080", "graupel"], DF: ["#228b22", "decomposing"],
    RG: ["#ffb6c1", "rounds"], FC: ["#add8e6", "facets"], FCxr: ["#6495ed", "rounding facets"], DH: ["#0000ff", "depth hoar"],
    SH: ["#ff00ff", "surface hoar"], MF: ["#ff0000", "melt forms"], MFcr: ["#8b0000", "crust"], IF: ["#00ffff", "ice"] };
  const HARD = ["", "F", "4F", "1F", "P", "K", "I"];
  const TESTED = ["bow_summit", "goats_eye", "simpson", "parker_ridge"];  // plots the past-pit rates come from
  const STALE_H = 36;    // as status.json's stale_after_h.update
  const MAX_ROWS = 6;    // weak layers listed
  const MAX_LINES = 4;   // lines of one kind in "since the last pit"
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const utc = (t) => new Date(t.length === 13 ? `${t}:00:00Z` : `${t.slice(0, 16)}:00Z`);
  // Alberta Time: UTC-6 from 1 November 2026, MST (UTC-7) before (the site's convention, ADR-111)
  const off = (ms) => (ms >= Date.UTC(2026, 10, 1, 7) ? 6 : 7);
  const local = (d) => new Date(d.getTime() - off(d.getTime()) * 3600e3);
  const day = (d) => { const l = local(d); return `${l.getUTCDate()} ${MON[l.getUTCMonth()]}`; };
  const when = (d) => { const l = local(d); return `${day(d)} ${l.getUTCFullYear()}, ${String(l.getUTCHours()).padStart(2, "0")}:${String(l.getUTCMinutes()).padStart(2, "0")} ${off(d.getTime()) === 6 ? "AT" : "MST"}`; };
  const isoDay = (s) => `${Number(s.slice(8, 10))} ${MON[Number(s.slice(5, 7)) - 1]}`;
  const signed = (v) => `${v > 0.5 ? "+" : v < -0.5 ? "−" : "±"}${Math.abs(Math.round(v))}`;
  const inTen = (r) => `${Math.round(r * 10)} in 10`;
  const pct = (r) => `${Math.round(100 * r)}%`;
  const range = (b) => `${Math.round(b.bottom)}–${Math.round(b.top)} cm`;
  const grain = (c) => GRAIN[["MFcr", "FCxr", "PPgp"].find((k) => (c || "").startsWith(k)) || (c || "").slice(0, 2)] || ["#ccc", "not recorded"];
  function hard(h) {
    if (h == null || Number.isNaN(h)) return "–";
    const b = Math.min(6, Math.max(1, Math.round(h))), d = h - b;
    return HARD[b] + (d > 0.15 ? "+" : d < -0.15 ? "−" : "");
  }
  const capped = (a) => (a.length > MAX_LINES ? [...a.slice(0, MAX_LINES), `and ${a.length - MAX_LINES} more on the Profiles page.`] : a);

  // label positions: as close to `want` as they can be, `gap` apart, inside [lo, hi]; `want` ascending
  function spread(want, gap, lo, hi) {
    const g = Math.min(gap, want.length > 1 ? (hi - lo) / (want.length - 1) : gap), out = [];
    want.forEach((w, i) => out.push(Math.max(w, i ? out[i - 1] + g : lo)));
    for (let i = out.length - 1, top = hi; i >= 0; i--, top = out[i + 1] - g) out[i] = Math.min(out[i], top);
    return out;
  }

  // the profile, each layer written beside its bar so it reads without colour; `marks`: [{ cm, text, dash }]
  function profile(p, marks) {
    const W = 710, H = 384, t = 24, b = 362, x0 = 300, xl = 36, top = Math.max(p.hs, 1);
    const y = (cm) => t + (b - t) * (1 - cm / top), xh = (h) => x0 - (x0 - xl) * Math.min(6, Math.max(0, h == null ? 1 : h)) / 6;
    const tx = (s, x, yy, a = "start", c = "") => `<text x="${x}" y="${yy.toFixed(1)}" text-anchor="${a}"${c ? ` class="${c}"` : ""}>${esc(s)}</text>`;
    const line = (x1, y1, x2, y2, s) => `<line x1="${x1}" y1="${y1.toFixed(1)}" x2="${x2}" y2="${y2.toFixed(1)}" ${s}/>`;
    let s = tx("cm above ground", 0, 10) + tx("hand hardness", x0, 10, "end");
    for (let i = 1; i <= 6; i++) s += line(xh(i), t, xh(i), b, 'stroke="#ccc"') + tx(HARD[i], xh(i), b + 12, "middle");
    for (let v = 0, step = top > 250 ? 50 : top > 100 ? 25 : 10; v <= top; v += step) s += line(xl, y(v), x0, y(v), 'stroke="#ccc"') + tx(v, xl - 5, y(v) + 3, "end");
    const L = p.L.filter((l) => l[0] > l[1]).sort((a, c) => c[0] - a[0]);
    const X = [334, 418, 502, 536, 632, 672];
    ["height, cm", "cm down", "", "snow", "hard.", "temp."].forEach((h, i) => { s += tx(h, X[i], 10, "start", "hd"); });
    const at = spread(L.map((l) => y((l[0] + l[1]) / 2)), 12, t + 4, b);
    L.forEach((l, i) => {
      const g = grain(l[2]), ym = y((l[0] + l[1]) / 2), x = xh(l[3]);
      s += `<rect x="${x.toFixed(1)}" y="${y(l[0]).toFixed(1)}" width="${(x0 - x).toFixed(1)}" height="${Math.max(0.8, y(l[1]) - y(l[0])).toFixed(1)}" fill="${g[0]}" stroke="#000" stroke-width="0.5"/>`;
      s += `<path d="M${x0},${ym.toFixed(1)} L${X[0] - 18},${at[i].toFixed(1)} H${X[0] - 4}" fill="none" stroke="#777" stroke-width="0.6"/>`;
      const f = (v) => (l[0] - l[1] < 2 ? Math.abs(v).toFixed(1) : Math.round(v));
      const cells = [`${f(l[1])}–${f(l[0])}`, `${f(Math.max(0, p.hs - l[0]))}–${f(p.hs - l[1])}`, l[2] || "–", g[1], hard(l[3]), l[5] == null ? "–" : `${Math.round(l[5])} °C`];
      cells.forEach((c, k) => { s += tx(c, X[k], at[i] + 3); });
    });
    s += line(xl, y(0), x0, y(0), 'stroke="#000" stroke-width="1.2"');
    const M = [...marks].sort((a, c) => c.cm - a.cm), my = spread(M.map((m) => y(m.cm) - 3), 11.5, t + 6, b);
    M.forEach((m, i) => {
      s += line(xl, y(m.cm), x0, y(m.cm), `stroke="#000" stroke-width="1.4" stroke-dasharray="${m.dash}"`);
      s += `<text x="${xl + 3}" y="${my[i].toFixed(1)}" stroke="#fff" stroke-width="3" paint-order="stroke" class="hd">${esc(m.text)}</text>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Simulated profile, surface at the top">${s}</svg>`;
  }

  function weakLayers(w) {
    const d = w && w.days[w.days.length - 1];
    if (!d) return "<p>The weak layer tracker has no file for this plot.</p>";
    const names = Object.fromEntries(w.tracks.map((x) => [x.id, x.name]));
    const weak = d.layers.filter((l) => l.weak).sort((a, b) => b.signs - a.signs || a.depth - b.depth);  // the Today page's order
    const shown = weak.slice(0, MAX_ROWS), left = weak.length - shown.length;
    const load = (l) => (l.load3_mm == null ? "–" : Math.max(0, Math.round(l.load3_mm)));
    const crusts = d.layers.filter((l) => !l.weak && l.grain === "CR").map((l) => (l.depth < 2 ? "the surface" : `${Math.round(l.depth)} cm down`));
    return (shown.length ? `<table><tr><th>Layer</th><th>cm down</th><th>Hard.</th><th>New load, mm</th><th>Status</th></tr>${shown.map((l) =>
      `<tr><td>${esc(names[l.id] || l.grain)}</td><td>${Math.round(l.depth)}</td><td>${hard(l.hard)}</td><td>${load(l)}</td><td>${esc(l.status)}</td></tr>`).join("")}</table>` :
      "<p>No weak layer in the model.</p>") +
      (left ? `<p class="small">And ${left} more on the Weak layers page.</p>` : "") +
      (crusts.length ? `<p>Crusts: ${crusts.join(", ")}.</p>` : "") +
      (d.hints || []).map((h) => `<p><b>${esc(h.type)}</b>: ${esc(h.why)}</p>`).join("") +
      `<p class="small">Model state of ${isoDay(d.t)}. New load: water in 3 days. Simulated, not observed.</p>`;
  }

  function sincePit(site, main, pits, now, rates) {
    const t = utc(now.t), used = ((main.restarts && main.restarts.pits) || []).filter((x) => utc(x.t) <= t);
    if (!used.length) return { title: "Since the last pit", html: "<p>No plot pit yet this winter: the model has run on weather alone.</p>" };
    const o = SincePit.startOf(main, pits, t);
    const title = `Since the ${day(utc(used[used.length - 1].t))} pit`;
    if (!o) return { title, html: "<p>The pit was only just dug, or has no layers on file: nothing to compare yet.</p>" };
    const s = SincePit.summary(o.pit, o.start, now), parker = site.id === "parker_ridge";
    const own = rates && (parker ? rates.parker : rates.banff), r = rates && (parker ? rates.parker : rates.hidden);
    const harder = s.hard.filter((x) => x.dir === "harder").reverse(), fresh = s.facets.filter((x) => x.was === "snow that fell since the pit").reverse();
    const row = (name, lines, note) => `<li><b>${name}:</b> ${capped(lines).map(esc).join(" ")}${note ? ` <span class="small">${esc(note)}</span>` : ""}</li>`;
    const learned = parker ? " (Winters the model learned from, so expect less.)" : "";
    const list = (a) => a.map((x) => `${x.name} at ${range(x)}`).join(" and ");
    const kept = s.weak.filter((x) => !x.thinHoar), hoar = s.weak.filter((x) => x.thinHoar);
    return { title, html: `<ul>${[
      row("Depth", [`${signed(s.depth.change)} cm, from ${Math.round(s.depth.from)} to ${Math.round(s.depth.to)} cm.`], own && `Off by ${Math.round(own.depth.miss_cm)} cm on average at past pits.`),
      row("Harder", harder.length ? harder.map((x) => `${range(x)}, ${hard(x.from)} to ${hard(x.to)}.`) : ["no clear hardening."],
        r && `The next pit was harder there ${inTen(r.hard_harder_harder.rate)} times, against ${inTen(r.hard_same_harder.rate)} elsewhere.${learned}`),
      row("New facets", fresh.length ? fresh.map((x) => `${range(x)}, in snow since the pit.`) : ["none in snow since the pit."],
        r && fresh.length ? `The next pit had facets there ${inTen(r.facet_new_fallen.rate)} times, against ${inTen(r.facet_none_fallen.rate)} elsewhere.${learned}` : ""),
      row("The pit's weak layers", [...(kept.length ? [`${list(kept)} in the pit: assume still there.`] : []),
        ...(hoar.length ? [`${list(hoar)} in the pit: too thin for the model to keep, so look for it.`] : []),
        ...(s.weak.length ? [] : ["none with a slab above, a harder bed and a sharp hardness change."])],
      kept.length ? "The model can't tell you one has healed." : "")].join("")}</ul>
      <p class="small">Heights are above the ground.${rates && !TESTED.includes(site.id) ? " These rates come from the Banff plots and are not tested here." : ""}</p>` };
  }

  // surface hoar people reported and the last pit's test breaks, with their marks for the profile
  function seen(site, main, pits, now, weak) {
    const t = utc(now.t), marks = [], hoarLines = [], breakLines = [];
    for (const h of ReportedHoar.at(weak && weak.reported, now, t).filter((x) => x.state === "buried")) {
      const name = h.day ? `${h.about ? "about " : ""}${isoDay(h.day)}` : `seen ${isoDay(h.seen[0].t)}`;
      marks.push({ cm: h.height, text: `${h.day ? `${name} SH` : `SH ${name}`}, ${Math.round(h.depth)} cm down`, dash: "6 3" });
      hoarLines.push(`${name}, ${Math.round(h.depth)} cm down`);
    }
    const o = PitBreaks.at(main, pits, now, t, t), P = PitBreaks.PAST;
    if (o && o.status === "drawn") for (const x of o.marks.filter((m) => m.now != null)) {
      marks.push({ cm: x.now, text: `${x.tests[0]}, ${Math.round(x.depth)} cm down`, dash: "1.5 3" });
      breakLines.push(`${x.tests.join(", ")}, now ${Math.round(x.depth)} cm down`);
    }
    const html = (hoarLines.length ? `<p><b>Surface hoar reported nearby or in the plot's pits</b> (dashed): ${esc(hoarLines.join("; "))}.</p>` : "") +
      (breakLines.length ? `<p><b>Broke in the ${day(utc(o.pit.t))} pit</b> (dotted): ${esc(breakLines.join("; "))}. <span class="small">The next pit broke within 10 cm of a mark like this ${pct(P.hit)} of the time, against ${pct(P.chance)} by chance.${TESTED.includes(site.id) ? "" : " Not tested at this plot."}</span></p>` : "");
    return { marks, html: html || "<p>No surface hoar reports or recent test breaks can be placed in the profile.</p>" };
  }

  // what a reader away from the site must know about the age and quality of the numbers
  function warnings(now, status, clock) {
    const age = (clock - utc(now.t)) / 3600e3, out = [];
    if (age > STALE_H) out.push(`These numbers are ${Math.round(age / 24)} days old.`);
    const n = ((status && status.warnings) || []).filter((x) => x.level !== "info").length;
    if (n) out.push(`${n} data warning${n === 1 ? "" : "s"} on the site at the last update: read ${n === 1 ? "it" : "them"} at the top of the Profiles page.`);
    return out.length ? `<p class="sh-warn">${esc(out.join(" "))}</p>` : "";
  }

  /* One plot's page. `d`: { site, main (the plot's main model run), pits, weak (its tracker file or null), forecast (the
     last main model forecast issue or null), rates (since_pit.json or null), status (status.json or null) }. */
  function sheet(d, clock) {
    const { site, main } = d, now = main.nowcast[main.nowcast.length - 1], t = utc(now.t), e = main.engine || {};
    const wkKey = new Date(t.getTime() - 7 * 86400e3).toISOString().slice(0, 13), wk = main.nowcast.find((n) => n.t === wkKey);
    const fc = d.forecast && d.forecast.P && d.forecast.P.length ? d.forecast.P[d.forecast.P.length - 1] : null;
    const s = seen(site, main, d.pits, now, d.weak), sp = sincePit(site, main, d.pits, now, d.rates);
    const ids = ((main.restarts && main.restarts.pits) || []).filter((x) => utc(x.t) <= t).map((x) => x.id);
    const h = (x) => (x ? x.slice(0, 8) : "–");
    return `<article class="sheet" data-site="${esc(site.id)}">
  <header class="sh-head"><div><h1>${esc(site.name.replace(/^Sunshine Village - /, ""))}</h1><p>${site.elevation_m ? `${Math.round(site.elevation_m)} m, flat study plot. ` : ""}Simulated snowpack, ${when(t)}</p></div>
    <p class="sh-label">EXPERIMENTAL simulation, decision support only.<br>Not an avalanche forecast or danger rating.</p></header>
  ${warnings(now, d.status, clock)}
  <p class="sh-facts"><span><b>${Math.round(now.hs)} cm</b> deep</span>${wk ? `<span><b>${signed(now.hs - wk.hs)} cm</b> in 7 days</span>` : ""}${fc ? `<span><b>${Math.round(fc.hs)} cm</b> on ${day(utc(fc.t))}, on the forecast</span>` : ""}</p>
  <section class="sh-prof">${profile(now, s.marks)}</section>
  <div class="sh-cols"><section><h2>Weak layers in the model</h2>${weakLayers(d.weak)}</section>
    <section><h2>${esc(sp.title)}</h2>${sp.html}</section></div>
  <section><h2>Seen by people, not the model</h2>${s.html}</section>
  <section class="sh-notes"><b>Field notes</b></section>
  <footer class="small">Main model ${esc(main.name)} (${esc(main.id)}) · ${esc(e.version || "lab column model")} · run ${esc(main.run_id)} · genome ${h(main.genome_hash)} · code ${h(e.code_version)} · forcing ${h(main.forcing_hash)}${ids.length ? ` · from pit ${esc(ids[ids.length - 1])}` : ""} · banff-snowpack.netlify.app</footer>
</article>`;
  }

  return { sheet, spread, hard, warnings };
})();
if (typeof module !== "undefined") module.exports = PlotSheet;

if (typeof document !== "undefined") {
  const $ = (id) => document.getElementById(id);
  const getJSON = async (u) => { const r = await fetch(u, { cache: "no-cache" }); if (!r.ok) throw new Error(`${u}: ${r.status}`); return r.json(); };
  const maybe = (u) => (u ? getJSON(u).catch(() => null) : Promise.resolve(null));

  async function load(site, shared) {
    const live = site.seasons.filter((s) => s.live && s.main).slice(-1)[0];
    if (!live) return null;
    const [run, season, weak, fc] = await Promise.all([getJSON(live.main), getJSON(live.file),
      maybe(`research-data/weak_layers/${site.id}_${live.season}.json`), maybe(live.main_forecasts)]);
    return { ...shared, site, main: run.main, pits: season.pits, weak, forecast: fc && fc.issues ? fc.issues[fc.issues.length - 1] : null };
  }
  // smaller type until a full sheet fits its page; the notes box takes what is left
  function fit(el) {
    for (let fs = 9.5; el.scrollHeight > el.clientHeight + 1 && fs > 6.5; fs -= 0.25) el.style.setProperty("--fs", `${fs - 0.25}pt`);
  }
  async function show(sites, shared) {
    const want = $("sheet-site").value, box = $("sheets"), missing = [];
    $("sheet-print").disabled = true;
    const pages = await Promise.all(sites.filter((s) => !want || s.id === want).map(async (s) => {
      try { const d = await load(s, shared); if (d) return PlotSheet.sheet(d, new Date()); } catch (e) { console.error(e); }
      missing.push(s.name);
      return "";
    }));
    if ($("sheet-site").value !== want) return;  // another plot was picked meanwhile
    box.innerHTML = pages.join("");
    box.setAttribute("aria-busy", "false");
    box.querySelectorAll(".sheet").forEach(fit);
    const n = box.querySelectorAll(".sheet").length;
    $("sheet-print").disabled = !n;
    $("sheet-status").textContent = `${n} page${n === 1 ? "" : "s"}, Letter or A4.${missing.length ? ` Could not load: ${missing.join(", ")}.` : ""}`;
  }
  (async () => {
    let sites;
    try { sites = (await getJSON("data/sites.json")).sites; } catch (e) { $("sheet-status").textContent = `Could not load the plots (${e.message}).`; return; }
    const [rates, status] = await Promise.all([maybe("research-data/since_pit.json"), maybe("data/status.json")]), sel = $("sheet-site");
    for (const s of sites) sel.append(new Option(s.name, s.id));
    const asked = new URLSearchParams(location.search).get("site");
    if (sites.some((s) => s.id === asked)) sel.value = asked;
    sel.addEventListener("change", () => { history.replaceState(null, "", sel.value ? `?site=${encodeURIComponent(sel.value)}` : location.pathname); show(sites, { rates, status }); });
    $("sheet-print").addEventListener("click", () => window.print());
    show(sites, { rates, status });
  })();
}
