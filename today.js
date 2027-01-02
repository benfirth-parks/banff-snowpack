// The "Today" front page (ADR-256, ADR-1011): one card per study plot, six facts each with the rest under "More detail", from files the site already publishes, read only:
// data/sites.json, data/ten_day_range.json, each plot's live <season>_main.json and _main_forecasts.json, and the weak layer tracker's day file.
"use strict";
{
  const GRAIN = Snow.GRAIN;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const getJSON = async (u) => { const r = await fetch(u, { cache: "no-cache" }); if (!r.ok) throw new Error(`${u}: ${r.status}`); return r.json(); };
  // Alberta Time: UTC-6 from 1 November 2026, MST (UTC-7) before (the site's convention, ADR-111)
  const atOff = (ms) => (ms >= Date.UTC(2026, 10, 1, 7) ? 6 : 7);
  const fromKey = (k) => new Date(k.length === 13 ? `${k}:00:00Z` : `${k.slice(0, 16)}:00Z`);
  const MON = Snow.MON;
  const DAY = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const local = (d) => new Date(d.getTime() - atOff(d.getTime()) * 3600e3);
  const fmtDay = (d) => { const l = local(d); return `${l.getUTCDate()} ${MON[l.getUTCMonth()]}`; };
  const fmtTime = (d) => { const l = local(d); return `${fmtDay(d)}, ${String(l.getUTCHours()).padStart(2, "0")}:00 ${atOff(d.getTime()) === 6 ? "AT" : "MST"}`; };
  const signed = (v) => `${v > 0.5 ? "+" : v < -0.5 ? "−" : "±"}${Math.abs(Math.round(v))}`;
  const name = (n) => n.replace(/^Sunshine Village - /, "").replace(/ \((Jasper|Yoho)\)$/, "");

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

  // the day in plain sentences (ADR-522, plain-summary.js); the line about the last pit opens the full comparison
  function plain({ site, main, season, weak, href }, trust) {
    const L = PlainSummary.lines({ site: site.id, main, pits: season && season.pits, weak, trust },
      { fmtDay, dayNo: (d) => Math.floor(local(d) / 86400e3), utc: fromKey });
    if (!L) return "";
    const link = (s) => s.replace(/^Since the .*? pit/, (m) => `<a href="${esc(href)}#since-card">${m}</a>`);
    const bold = (s) => s.replace(/(first is )(.*?)(\.| \()/, "$1<b>$2</b>$3");
    return `<p class="pc-plain">${L.map((x) => (x.key === "since" ? link(esc(x.text)) : x.key === "weak" ? bold(esc(x.text)) : esc(x.text))).join(" ")}</p>`;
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

  // how unusual today is against the same date in past winters (ADR-747): a sentence and one tick per past winter
  function unusualLine(o) {
    if (!o) return "";
    const say = (x) => (x ? `<b>${esc(x.head)}</b>: ${esc(x.rest)}` : "");
    // the daily value is a UTC day: its number and month are used as they stand, as in the table
    const day = o.depth ? new Date(o.depth.t) : null;
    const text = [say(day && Unusual.depthText(o, `${day.getUTCDate()} ${MON[day.getUTCMonth()]}`)), say(Unusual.baseText(o))].filter(Boolean).join(" ");
    return text ? `<div class="pc-un"><p>${text}</p>${o.depth ? strip(o.depth) : ""}</div>` : "";
  }
  function strip(d) {
    const W = 240, H = 26, past = [...d.past].sort((a, b) => a.v - b.v), lo = past[0], hi = past[past.length - 1];
    const max = Math.max(hi.v, d.value, 1), x = (v) => 6 + (W - 12) * v / max;
    const all = past.map((p) => `${p.winter} ${p.v} cm`).join(", ");
    return `<svg class="pc-strip" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`Snow depth today ${d.value} cm; same date in past winters: ${all}`)}">` +
      `<line class="ax" x1="${x(0)}" x2="${W - 6}" y1="13" y2="13"/>` +
      past.map((p) => `<g><title>${esc(`${p.winter}: ${p.v} cm`)}</title><rect x="${(x(p.v) - 6).toFixed(1)}" y="0" width="12" height="${H}" fill="transparent"/><line class="tk" x1="${x(p.v).toFixed(1)}" x2="${x(p.v).toFixed(1)}" y1="6" y2="20"/></g>`).join("") +
      `<g><title>${esc(`Today: ${d.value} cm`)}</title><circle class="now" cx="${x(d.value).toFixed(1)}" cy="13" r="5"/></g></svg>` +
      `<p class="pc-key"><span class="dot"></span>today <span class="bar"></span>past winters, ${lo.v} cm (${esc(lo.winter)}) to ${hi.v} cm (${esc(hi.winter)})</p>`;
  }

  // everything one plot's card needs, so that all the profiles can share one height scale
  async function load(site) {
    const live = site.seasons.filter((s) => s.live && s.main).slice(-1)[0];
    if (!live) return { site, none: "No live season." };
    const main = (await getJSON(live.main)).main;
    const now = main.nowcast[main.nowcast.length - 1], tNow = fromKey(now.t);
    const wkKey = new Date(tNow.getTime() - 7 * 86400e3).toISOString().slice(0, 13);
    const wk = main.nowcast.find((n) => n.t === wkKey);
    let fc = null, issue = null;
    try {
      const f = await getJSON(live.main_forecasts), iss = f.issues[f.issues.length - 1];
      if (iss && iss.P && iss.P.length) { fc = iss.P[iss.P.length - 1]; issue = iss; }
    } catch (e) { fc = null; }
    const href = `profiles.html?site=${encodeURIComponent(site.id)}&season=${encodeURIComponent(live.season)}`;
    const season = await getJSON(live.file).catch(() => null);
    const weak = await getJSON(`research-data/weak_layers/${site.id}_${live.season}.json`).catch(() => null);
    return { site, live, main, now, tNow, ch: wk ? now.hs - wk.hs : null, fc, issue, href, season, weak };
  }

  const WEAK = { FC: "Facets", DH: "Depth hoar", SH: "Surface hoar" };
  const fact = (k, v, sub, cls = "") => `<div><dt>${k}</dt><dd${cls ? ` class="${cls}"` : ""}>${v}${sub ? `<small>${sub}</small>` : ""}</dd></div>`;

  // the layer to watch first, as the plain summary picks it (plain-summary.js)
  function watchFact(w) {
    if (!w) return fact("Watch first", "Not available", "no recent weak layer list");
    if (w.none) return fact("Watch first", "None", "no buried weak layer in the model");
    if (w.redrawn) return fact("Watch first", "At the next update", "the list is catching up with the new pit");
    const more = w.n === 1 ? "1 weak layer tracked" : `${w.n} weak layers tracked`;
    return fact("Watch first", `${WEAK[w.grain]} ${w.depth < 2 ? "near the surface" : `${Math.round(w.depth)} cm down`}`, more, "pc-watch");
  }
  function outlookFact(d) {
    if (!d.fc) return fact("In 3 days", "No forecast today");
    const s = NineModels.summary(d.issue);
    return fact("In 3 days", `${Math.round(d.fc.hs)} cm`, !s ? "" : s.lo === s.hi ? `all ${s.runs.length} weather models agree` : `${s.runs.length} weather models: <span>${s.lo} to ${s.hi}</span>`);
  }
  function dateFact(o) {
    const d = o && o.depth;
    if (!d) return fact("For the date", "Not compared", "too few past winters or no fresh sensor");
    const less = d.below > d.above, k = less ? d.below : d.above;
    return fact("For the date", { low: "Thin", high: "Deep", usual: "Usual" }[d.side], `${k} of ${d.n} past winters had ${less ? "less" : "more"}`);
  }
  // shown only when a big snow day is a real chance; the full line is under "More detail"
  function stormFact(sc, id) {
    const days = ((sc && sc.plots && sc.plots[id]) || []).filter((d) => Date.parse(d.end_utc) > Date.now() && d.chance >= 0.3);
    if (!days.length) return "";
    const top = days.reduce((a, d) => (d.chance > a.chance ? d : a));
    return fact("Big snow day", `${pct(top.chance)} on ${DAY[local(new Date(top.end_utc)).getUTCDay()]}`, `chance of ${Math.round(sc.event.depth_rise_cm)} cm or more in a day`);
  }

  function card(d, R, scale) {
    const { site, main, now, tNow, href } = d;
    if (d.none) return `<article class="pc"><h2>${esc(name(site.name))}</h2><p class="note">${esc(d.none)}</p></article>`;
    const used = ((main.restarts && main.restarts.pits) || []).filter((p) => fromKey(p.t) <= tNow);
    const w = PlainSummary.weakest(main, d.weak, now, fromKey), un = Unusual.note(R.past, site.id, main, d.season && d.season.daily, tNow.getTime());
    const less = R.trust && TrustLess.note(now, R.trust, site.id, used.length > 0);
    const mark = w && w.grain ? w.depth : null;
    const dayName = (x) => { const l = local(x); return `${DAY[l.getUTCDay()].slice(0, 3)} ${l.getUTCDate()} ${MON[l.getUTCMonth()]}`; };
    return `<article class="pc">
  <header><h2><a href="${esc(href)}">${esc(name(site.name))}</a></h2><span class="pc-pit${used.length ? "" : " none"}" title="${used.length ? "The model last restarted from this pit" : "The model runs on weather alone here so far this winter"}">${used.length ? `${fmtDay(fromKey(used[used.length - 1].t))} pit` : "No pit yet"}</span></header>
  <p class="pc-hs"><b>${Math.round(now.hs)}</b> cm <span>${d.ch == null ? "" : `${signed(d.ch)} cm in 7 days`}</span></p>
  ${Snow.column(now.L, now.hs, { scale, mark, label: esc(`${name(site.name)}: simulated layers, surface at the top, height in cm`) })}
  <dl>${watchFact(w)}${outlookFact(d)}${dateFact(un)}${stormFact(R.storm, site.id)}</dl>
  ${less ? '<p class="pc-less">Trust this one less today: past pits matched the model worse in snow like this.</p>' : ""}
  <a class="pc-open" href="${esc(href)}">Open profile</a>
  <details class="pc-more"><summary>More detail</summary>
  ${plain(d, R.trust)}
  ${unusualLine(un)}
  ${d.fc ? NineModels.html(d.issue) : ""}
  ${stormLine(R.storm, site.id)}
  ${TenDay.html(TenDay.entry(R.ten, site.id, Date.now()), dayName, Snow.column, R.ten && R.ten.tested)}
  ${checkLine(R.check, site, main, now, tNow, href)}
  <p class="pc-go"><a href="plot-sheet.html?site=${encodeURIComponent(site.id)}">Print this plot's page</a></p>
  </details>
</article>`;
  }

  // sensor and update problems that touch today's numbers; the smaller notes stay on the profiles page
  async function warnings() {
    const st = await getJSON("data/status.json").catch(() => null), box = $("today-warn");
    if (!st) return;
    const age = (Date.now() - Date.parse(st.generated_utc)) / 3600e3, bad = (st.warnings || []).filter((x) => x.level !== "info");
    const words = (s) => s.replace(/\b(\d{4}-\d\d-\d\d)\b/g, (m) => Snow.dayMonth(m)).replace("gauge precipitation gauge", "precipitation gauge");
    const late = age > 30 ? `<p><b>No daily update for ${Math.round(age)} hours.</b> The numbers below may be out of date.</p>` : "";
    const list = !bad.length ? "" : bad.length === 1 ? `<p><b>One input problem today:</b> ${esc(words(bad[0].message))}</p>`
      : `<p><b>${bad.length} input problems today:</b></p><ul>${bad.map((x) => `<li>${esc(words(x.message))}</li>`).join("")}</ul>`;
    box.innerHTML = late + list;
    box.hidden = !(late || list);
  }

  async function init() {
    const box = $("plots");
    warnings();
    let sites;
    try { sites = (await getJSON("data/sites.json")).sites; } catch (e) { box.innerHTML = `<p class="note">Could not load the plots (${esc(e.message)}).</p>`; return; }
    const file = (u) => getJSON(u).catch(() => null);
    const [storm, ten, check, trust, past] = await Promise.all(["data/storm_chance.json", "data/ten_day_range.json", "research-data/what_to_check.json",
      "research-data/trust_less.json", "research-data/past_winters.json"].map(file));
    const R = { storm, ten, check, trust, past };
    const plots = await Promise.all(sites.map((s) => load(s).catch((e) => ({ site: s, none: `Could not load this plot (${e.message}).` }))));
    const deep = Math.max(50, ...plots.filter((d) => d.now).map((d) => d.now.hs)), scale = Math.ceil(deep / 10) * 10;
    const html = plots.map((d) => { try { return card(d, R, scale); } catch (e) { return card({ site: d.site, none: `Could not draw this plot (${e.message}).` }, R, scale); } });
    box.innerHTML = html.join("");
    box.setAttribute("aria-busy", "false");
    const t = plots.map((d) => d.tNow).filter(Boolean).sort((a, b) => b - a)[0];
    if (t) {
      const l = local(t);
      $("today-title").textContent = `${DAY[l.getUTCDay()]} ${l.getUTCDate()} ${["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][l.getUTCMonth()]}`;
      $("today-when").textContent = `Simulated snowpack at the study plots, ${fmtTime(t).split(", ")[1]}.`;
    }
    const kinds = new Set(plots.filter((d) => d.now).flatMap((d) => d.now.L.map((l) => Snow.key(l[2]))));
    $("today-legend").innerHTML = Object.entries(GRAIN).filter(([k]) => kinds.has(k)).map(([, g]) => `<span class="key"><span class="swatch" style="background:${g[0]}"></span>${esc(g[1])}</span>`).join("")
      + '<span class="key"><svg class="pc-key-mark" viewBox="0 0 10 10" aria-hidden="true"><path class="pc-mark" d="M0 5l9 -5v10z"/></svg>layer to watch first</span><span class="key">longer bar = harder snow</span>';
  }
  init();
}
