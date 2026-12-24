// SVG charts. Each draws into an element and reports clicks; none of them hold state.
import { bucketText, buckets, esc, format, locate, momentText, next, percent, short, tickText } from "./data.js";

const tip = document.getElementById("tip");

export function showTip(html, x, y) {
  tip.innerHTML = html;
  tip.classList.add("on");
  const { width, height } = tip.getBoundingClientRect();
  const left = x + 16 + width > innerWidth - 8 ? x - width - 16 : x + 16;
  tip.style.translate = `${Math.max(8, left)}px ${Math.max(8, Math.min(y + 16, innerHeight - height - 8))}px`;
}
export const hideTip = () => tip.classList.remove("on");

/** A smooth path through the points that never rises above or falls below them, so it shows no value that is not there. */
function smooth(points) {
  const n = points.length;
  if (n < 2) return "";
  const slope = [], tangent = [];
  for (let i = 0; i < n - 1; i++) slope.push((points[i + 1][1] - points[i][1]) / (points[i + 1][0] - points[i][0]));
  for (let i = 0; i < n; i++) {
    const a = slope[i - 1] ?? slope[i], b = slope[i] ?? slope[i - 1];
    tangent.push(a * b <= 0 ? 0 : (2 * a * b) / (a + b));
  }
  return points.map(([x, y], i) => {
    if (!i) return `M${x} ${y}`;
    const [px, py] = points[i - 1], third = (x - px) / 3;
    return `C${px + third} ${py + tangent[i - 1] * third} ${x - third} ${y - tangent[i] * third} ${x} ${y}`;
  }).join("");
}

function totals(cube, rows, metric, list) {
  const out = new Float64Array(list.length);
  for (const i of rows) out[locate(list, cube.t[i])] += cube.v[metric][i];
  return out;
}

/** A small line without labels. */
export function spark(cube, rows, metric, from, to, slot) {
  const W = 72, H = 26, N = 16, sums = new Float64Array(N);
  for (const i of rows) sums[Math.min(N - 1, Math.floor(((cube.t[i] - from) / (to - from)) * N))] += cube.v[metric][i];
  const max = Math.max(...sums) || 1;
  return `<svg class="spark s${slot}" width="${W}" height="${H}" aria-hidden="true"><path d="${
    smooth([...sums].map((v, i) => [(i / (N - 1)) * W, H - 2 - (v / max) * (H - 4)]))}"/></svg>`;
}

/** Cost over time. Hover to read it, click to open one bucket, drag to zoom. */
export function curve(el, { cube, rows, metric, unit, from, to, by, slot, onRange }) {
  const W = el.clientWidth, H = 188, TOP = 22, BASE = H - 26;
  const list = buckets(from, to, unit), sums = totals(cube, rows, metric, list);
  const max = Math.max(...sums) || 1, peak = sums.indexOf(max);
  // Labels need room at the edges, but the line itself runs to both sides of the glass.
  const step = W / list.length, x = (i) => (list.length === 1 ? W / 2 : (i / (list.length - 1)) * W);
  const y = (v) => BASE - (v / max) * (BASE - TOP);
  const line = list.length === 1 ? `M0 ${y(sums[0])}H${W}` : smooth([...sums].map((v, i) => [x(i), y(v)]));
  const every = Math.max(1, Math.ceil(list.length / Math.max(2, Math.floor(W / 130))));
  const ticks = list.map((b, i) => (i % every === Math.floor(every / 2) && x(i) > 30 && x(i) < W - 30
    ? `<text class="tick" x="${x(i)}" y="${H - 8}" text-anchor="middle">${tickText(b, unit)}</text>` : "")).join("");
  const name = unit === "30m" ? "half hour" : unit;
  el.innerHTML = `<svg width="${W}" height="${H}" class="s${slot}" tabindex="0" role="group" aria-label="Use per ${name}. Arrow keys move, Enter opens.">
    <defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1"><stop class="stop" stop-opacity=".34"/><stop class="stop" offset="1" stop-opacity="0"/></linearGradient></defs>
    <path class="area" d="${line}V${BASE}H0Z"/><path class="line" d="${line}"/>
    <text class="tick" x="${Math.max(36, Math.min(W - 36, x(peak)))}" y="${TOP - 9}" text-anchor="middle">${format[metric](max)}</text>
    ${ticks}<rect class="zoom" y="0" height="${BASE}"/><g class="mark" visibility="hidden"><path d="M0 ${TOP - 4}V${BASE}"/><circle r="5"/></g></svg>`;

  const root = el.firstChild, mark = root.querySelector(".mark"), zoom = root.querySelector(".zoom");
  let at = -1, start = -1;
  const index = (e) => Math.max(0, Math.min(list.length - 1, Math.round(((e.clientX - root.getBoundingClientRect().left) / W) * (list.length - 1))));
  const show = (i, px, py) => {
    at = i;
    mark.setAttribute("visibility", i < 0 ? "hidden" : "visible");
    if (i < 0) return hideTip();
    mark.setAttribute("transform", `translate(${x(i)} 0)`);
    mark.lastChild.setAttribute("cy", y(sums[i]));
    const parts = new Map(), end = next(list[i], unit);
    for (const r of rows) if (cube.t[r] >= list[i] && cube.t[r] < end) parts.set(cube.col[by][r], (parts.get(cube.col[by][r]) ?? 0) + cube.v[metric][r]);
    const top = [...parts].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 4);
    showTip(`<span>${bucketText(list[i], unit)}</span><strong>${format[metric](sums[i])}</strong>${top.length > 1 ? top.map(([id, v]) =>
      `<div><span>${esc(short(by, cube.names[by][id]))}</span><b>${format[metric](v)}</b></div>`).join("") : ""}`, px, py);
  };
  const open = (a, z) => { if (unit !== "30m" || a !== z) onRange(list[a], next(list[z], unit)); };
  root.onpointerdown = (e) => {
    if (e.button) return;
    start = index(e);
    root.setPointerCapture(e.pointerId);
  };
  root.onpointermove = (e) => {
    const i = index(e);
    show(i, e.clientX, e.clientY);
    if (start < 0) return;
    zoom.setAttribute("x", x(Math.min(start, i)));
    zoom.setAttribute("width", Math.abs(x(i) - x(start)));
  };
  root.onpointerup = (e) => {
    if (start < 0) return;
    const i = index(e), a = Math.min(start, i), z = Math.max(start, i);
    start = -1;
    hideTip();
    open(a, z);
  };
  root.onpointercancel = () => { start = -1; zoom.setAttribute("width", 0); };
  root.onpointerleave = () => { if (start < 0) show(-1); };
  root.onblur = () => show(-1);
  root.onkeydown = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (move) {
      const i = at < 0 ? (move > 0 ? 0 : list.length - 1) : Math.max(0, Math.min(list.length - 1, at + move));
      const box = root.getBoundingClientRect();
      show(i, box.left + x(i), box.top + TOP);
    } else if (e.key === "Enter" && at >= 0) open(at, at);
    else return;
    e.preventDefault();
  };
}

/** A ring cut into parts: [[share, slot]]. */
export function donut(parts, size, width) {
  const r = (size - width) / 2, around = 2 * Math.PI * r, gap = parts.length > 1 ? 3 : 0;
  let done = 0;
  return `<svg class="donut" width="${size}" height="${size}" aria-hidden="true">${parts.map(([share, slot]) => {
    const part = `<circle class="s${slot}" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${width}" stroke-dasharray="${
      Math.max(share * around - gap, 0.5)} ${around}" stroke-dashoffset="${-done * around}"/>`;
    done += share;
    return part;
  }).join("")}</svg>`;
}

/** How much of a limit is left. */
export function ring(left, size, width, slot) {
  const r = (size - width) / 2, around = 2 * Math.PI * r;
  return `<svg class="donut" width="${size}" height="${size}" aria-hidden="true"><circle class="track" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${width}"/>${
    left > 0 ? `<circle class="s${slot}" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke-width="${width}" stroke-linecap="round" stroke-dasharray="${left * around} ${around}"/>` : ""}</svg>`;
}

/** How much of a limit was left: points are [when, share left], oldest first. It keeps its level between readings. */
export function levels(el, { points, from, to, name }) {
  const W = el.clientWidth, H = 60, x = (t) => ((t - from) / (to - from)) * W, y = (v) => H - 1.5 - v * (H - 3);
  const before = points.findLast(([t]) => t <= from), inside = points.filter(([t]) => t > from && t < to);
  const seen = before ? [[from, before[1]], ...inside] : inside;
  if (!seen.length) {
    el.innerHTML = `<p class="none">No readings from this time.</p>`;
    return;
  }
  const line = `${seen.map(([t, v], i) => (i ? `H${x(t)}V${y(v)}` : `M${x(t)} ${y(v)}`)).join("")}H${W}`;
  el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${esc(name)}: ${percent(seen.at(-1)[1], 1)} left at the end, ${
    percent(Math.min(...seen.map(([, v]) => v)), 1)} at the lowest"><path class="fill" d="${line}V${H}H${x(seen[0][0])}Z"/><path class="line" d="${line}"/></svg>`;
  el.onpointermove = (e) => {
    const t = from + ((e.clientX - el.getBoundingClientRect().left) / W) * (to - from), at = seen.findLast(([when]) => when <= t);
    if (at) showTip(`<span>${momentText(t)}</span><strong>${percent(at[1], 1)} left</strong>`, e.clientX, e.clientY);
    else hideTip();
  };
  el.onpointerleave = hideTip;
}

function byName(cube, rows, metric, dim) {
  const sums = new Float64Array(cube.names[dim].length);
  for (const i of rows) sums[cube.col[dim][i]] += cube.v[metric][i];
  return sums;
}

/** Use over the 24 hours of a day. Each hour is a button. */
export function hours(cube, rows, metric, chosen, W) {
  const H = 84, TOP = 8, sums = byName(cube, rows, metric, "hour"), max = Math.max(...sums) || 1, step = W / 24;
  // The day is a circle, so the line runs on past midnight on both sides.
  const line = smooth([sums[23], ...sums, sums[0]].map((v, i) => [(i - 0.5) * step, H - 2 - (v / max) * (H - TOP - 2)]));
  return `<div class="hours s1"><svg width="${W}" height="${H}" aria-hidden="true">
    <defs><linearGradient id="fade-hours" x1="0" x2="0" y1="0" y2="1"><stop class="stop" stop-opacity=".34"/><stop class="stop" offset="1" stop-opacity="0"/></linearGradient></defs>
    <path fill="url(#fade-hours)" d="${line}V${H}H${-step / 2}Z"/><path class="line" d="${line}"/></svg><div>${cube.names.hour.map((name, i) =>
    `<button data-dim="hour" data-name="${name}" aria-pressed="${chosen === name}" aria-label="${name}, ${format[metric](sums[i])}" data-tip="${format[metric](sums[i])}"></button>`).join("")}</div></div>
    <div class="scale"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>`;
}

/** Use on each weekday, in numbers. The largest has the strongest tint. */
export function weekdays(cube, rows, metric, chosen) {
  const sums = byName(cube, rows, metric, "dow"), max = Math.max(...sums) || 1;
  return `<div class="week">${cube.names.dow.map((name, i) => `<button data-dim="dow" data-name="${name}" aria-pressed="${chosen === name}" style="--share:${
    Math.round((sums[i] / max) * 100)}%"><span>${name}</span><b>${metric === "cost" ? format.brief(sums[i]) : format[metric](sums[i])}</b></button>`).join("")}</div>`;
}
