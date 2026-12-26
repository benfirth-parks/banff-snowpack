// The ten-day range on the Today cards (ADR-690): data/ten_day_range.json, written by ops/ten_day.py. Shown only while
// the ensemble run is recent; the ranges are already 8 in 10 as measured on past winters.
"use strict";
const TenDay = {
  MAX_AGE_H: 48,
  // the plot's entry with the days still ahead, or null
  entry(data, id, nowMs) {
    const p = data && data.plots && data.plots[id];
    if (!p || !p.days || nowMs - Date.parse(p.run) > TenDay.MAX_AGE_H * 3600e3) return null;
    const days = p.days.filter((d) => Date.parse(d.valid_utc) > nowMs);
    return days.length ? { ...p, days } : null;
  },
  // {rows: [{day, text, left, width, mid}], lo, hi}: bar positions in % of a shared scale
  bars(entry, dayName) {
    const lo = Math.min(entry.start_cm, ...entry.days.map((d) => d.low_cm)), hi = Math.max(entry.start_cm, ...entry.days.map((d) => d.high_cm));
    const span = Math.max(hi - lo, 10), x = (v) => Math.round(1000 * (v - lo) / span) / 10;
    return { start: x(entry.start_cm), rows: entry.days.map((d) => ({ when: dayName(new Date(d.valid_utc)), text: `${d.low_cm} to ${d.high_cm} cm`,
      left: x(d.low_cm), width: Math.round(10 * (x(d.high_cm) - x(d.low_cm))) / 10, mid: x(d.mid_cm), midCm: d.mid_cm })) };
  },
  html(entry, dayName, column, tested) {
    if (!entry) return "";
    const b = TenDay.bars(entry, dayName), t = entry.typical, last = entry.days[entry.days.length - 1];
    const rows = b.rows.map((r) => `<div class="td-row" title="Middle: ${r.midCm} cm"><span>${r.when.replace(/ (\S+)$/, ' <span class="td-mon">$1</span>')}</span><span class="td-bar"><i class="td-now" style="left:${b.start}%"></i><i class="td-rng" style="left:${r.left}%;width:${r.width}%"></i><i class="td-mid" style="left:${r.mid}%"></i></span><b>${r.text}</b></div>`).join("");
    const col = t && t.L && t.L.length && last.day === 10 ? `<figure class="td-col">${column(t.L, t.hs)}<figcaption>${dayName(new Date(t.valid_utc))}, typical run</figcaption></figure>` : "";
    return `<div class="td"><p class="td-h">Likely snow depth, next ten days</p><div class="td-main"><div>${rows}</div>${col}</div>
  <p class="td-n">From ${entry.runs} runs of the weather ensemble. ${tested && tested.range_holds ? `On past winters the sensor ended inside the range ${Math.round(tested.range_holds * 10)} times in 10. ` : ""}<span class="td-k">The thin line is the depth at the start.</span></p></div>`;
  },
};
if (typeof module !== "undefined") module.exports = TenDay;
