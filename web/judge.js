"use strict";
/* Blind judging of profiles (ADR-590). A real past pit beside three unlabelled predictions; the pick is sent to the
   Netlify form "blind-judge". Which option is which model is not on the site (config/blind_judge_key.json).
   All text from data is inserted with textContent. */

(() => {
  const NS = "http://www.w3.org/2000/svg";
  const $ = (id) => document.getElementById(id);
  const GRAIN = {
    PP: ["#00ff00", "Precipitation particles"], PPgp: ["#808080", "Graupel"], MM: ["#ffd700", "Machine-made"],
    DF: ["#228b22", "Decomposing and fragmented"], RG: ["#ffb6c1", "Rounded grains"],
    FC: ["#add8e6", "Faceted crystals"], FCxr: ["#6495ed", "Rounding faceted"], DH: ["#0000ff", "Depth hoar"],
    SH: ["#ff00ff", "Surface hoar"], MF: ["#ff0000", "Melt forms"], MFcr: ["#8b0000", "Melt-freeze crust"],
    IF: ["#00ffff", "Ice formation"],
  };
  const HARD = ["", "F", "4F", "1F", "P", "K", "I"];
  const LETTERS = ["A", "B", "C"];
  const DONE = "blindJudgeDone", RATER = "blindJudgeRater", QUEUE = "blindJudgeQueue", SESSION = "blindJudgeSession";

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window: this visit only */ } },
  };
  const grainKey = (c) => (GRAIN[c] ? c : GRAIN[c.slice(0, 2)] ? c.slice(0, 2) : null);
  const shuffled = (a) => {
    const out = a.slice();
    for (let i = out.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [out[i], out[j]] = [out[j], out[i]]; }
    return out;
  };
  const el = (tag, attrs, text) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };
  const sv = (tag, attrs, text) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    return n;
  };

  let data = null, queue = [], current = null, order = [];
  const done = new Set(store.get(DONE, []));
  const session = store.get(SESSION, null) || Math.random().toString(36).slice(2, 10);
  store.set(SESSION, session);

  function column(title, prof, maxCm, isPit) {
    const box = el("div", { class: isPit ? "jd-col pit" : "jd-col" });
    box.append(el("h2", {}, title), el("p", { class: "hs" }, `${prof.hs} cm deep`));
    const W = 120, H = 420, L = 26, R = W - 2, T = 6, B = H - 6;
    const y = (cm) => T + (B - T) * cm / maxCm;
    const svg = sv("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${title} profile` });
    for (let d = 0; d <= maxCm; d += maxCm > 160 ? 50 : 25) {
      svg.append(sv("line", { x1: L, x2: R, y1: y(d), y2: y(d), stroke: "var(--grid)" }),
        sv("text", { x: L - 3, y: y(d) + 4, "text-anchor": "end" }, String(d)));
    }
    for (const [top, bottom, grain, hard] of prof.layers) {
      const g = grain ? grainKey(grain) : null;
      const w = (R - L) * (hard == null ? 0.5 : Math.min(6, Math.max(0.6, hard)) / 6);
      const rect = sv("rect", { x: R - w, y: y(top), width: w, height: Math.max(1, y(bottom) - y(top)),
        fill: g ? GRAIN[g][0] : "#c3c2b7", "fill-opacity": hard == null ? 0.45 : 0.9, stroke: "var(--text-secondary)",
        "stroke-width": 0.5, "stroke-dasharray": hard == null ? "3 2" : "none" });
      const hl = hard == null ? "not recorded" : HARD[Math.round(hard)];
      rect.append(sv("title", {}, `${top} to ${bottom} cm · ${g ? GRAIN[g][1] : "grain not recorded"} · hardness ${hl}`));
      svg.append(rect);
      if (g && y(bottom) - y(top) >= 12) {
        // the code sits left of the bar when there is room, so it stays readable on dark grain colours
        svg.append(sv("text", { class: "g", x: Math.max(L + 2, R - w - 3), y: (y(top) + y(bottom)) / 2 + 4,
          "text-anchor": R - w - 3 > L + 30 ? "end" : "start", "paint-order": "stroke", stroke: "var(--surface-1)",
          "stroke-width": 3 }, g));
      }
    }
    box.append(svg);
    return box;
  }

  function show() {
    const left = queue.length;
    current = queue[0] || null;
    $("jd-case").hidden = !current;
    if (!current) {
      $("jd-status").textContent = done.size ? `That is all ${data.cases.length} pits. Thank you.` : "No pits to show.";
      return;
    }
    $("jd-status").textContent = `${done.size} answered on this device, ${left} left.`;
    $("jd-title").textContent = `${current.plot}, ${new Date(`${current.date}T12:00:00Z`).toLocaleDateString("en-CA",
      { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" })}`;
    order = shuffled(current.options);
    const maxCm = Math.ceil(Math.max(...[current.pit, ...order].flatMap((p) => [p.hs, ...p.layers.map((r) => r[1])])) / 25) * 25;
    $("jd-profiles").replaceChildren(column("Real pit", current.pit, maxCm, true),
      ...order.map((o, i) => column(LETTERS[i], o, maxCm, false)));
    $("jd-picks").replaceChildren(...[...order.map((o, i) => [o.id, LETTERS[i]]), ["none", "Can't separate them"]]
      .map(([v, t]) => {
        const lab = el("label");
        lab.append(el("input", { type: "radio", name: "pick", value: v }), document.createTextNode(` ${t}`));
        return lab;
      }));
    const f = $("jd-form");
    f.elements.note.value = "";
    for (const r of f.querySelectorAll("input[name=close]")) r.checked = false;
  }

  async function post(body) {
    const res = await fetch("/", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(body).toString() });
    if (!res.ok) throw new Error(`status ${res.status}`);
  }

  // Answers that could not be sent are kept in the browser and sent with the next one.
  async function send(answer) {
    const waiting = [...store.get(QUEUE, []), ...(answer ? [answer] : [])];
    const failed = [];
    for (const a of waiting) { try { await post(a); } catch { failed.push(a); } }
    store.set(QUEUE, failed);
    return failed.length;
  }

  async function submit(ev) {
    ev.preventDefault();
    const f = $("jd-form");
    const pick = f.querySelector("input[name=pick]:checked");
    if (!pick) { $("jd-status").textContent = "Pick one first, or choose “Skip this one”."; $("jd-status").scrollIntoView(); return; }
    const rater = f.elements.rater.value.trim();
    store.set(RATER, rater);
    const answer = { "form-name": "blind-judge", "bot-field": "", set: data.set, case: current.id, pick: pick.value,
      order: order.map((o) => o.id).join(" "), close: f.querySelector("input[name=close]:checked")?.value || "",
      note: f.elements.note.value.trim(), rater, session, answered_utc: new Date().toISOString() };
    const button = f.querySelector("button[type=submit]");
    button.disabled = true;
    const unsent = await send(answer);
    button.disabled = false;
    done.add(current.id);
    store.set(DONE, [...done]);
    queue.shift();
    show();
    if (unsent) $("jd-status").textContent += ` ${unsent} not sent yet; they will be sent with your next answer.`;
    window.scrollTo({ top: 0 });
  }

  async function start() {
    try {
      const res = await fetch("research-data/blind_judge/cases.json");
      if (!res.ok) throw new Error(`status ${res.status}`);
      data = await res.json();
    } catch {
      $("jd-status").textContent = "The pits could not be loaded. Try again later.";
      return;
    }
    for (const [c, n] of Object.values(GRAIN)) {
      const k = el("span"), sw = el("span");
      sw.style.background = c;
      k.append(sw, document.createTextNode(n));
      $("jd-legend").append(k);
    }
    queue = shuffled(data.cases.filter((c) => !done.has(c.id)));
    $("jd-form").elements.rater.value = store.get(RATER, "");
    $("jd-form").addEventListener("submit", submit);
    $("jd-skip").addEventListener("click", () => { queue.push(queue.shift()); show(); window.scrollTo({ top: 0 }); });
    send(null);
    show();
  }

  start();
})();
