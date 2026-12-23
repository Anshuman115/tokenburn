// SVG charts. Each draws into an element and reports clicks; none of them hold state.
import { DAY, DOW, FLOW, LABEL, TOKEN_TYPES, axis, bucketText, buckets, esc, format, group, locate, next, percent,
  short, sum, tickText } from "./data.js";

const tip = document.getElementById("tip");

export function showTip(html, x, y) {
  tip.innerHTML = html;
  tip.classList.add("on");
  const { width, height } = tip.getBoundingClientRect();
  const left = x + 16 + width > innerWidth - 8 ? x - width - 16 : x + 16;
  tip.style.translate = `${Math.max(8, left)}px ${Math.max(8, Math.min(y + 16, innerHeight - height - 8))}px`;
}
export const hideTip = () => tip.classList.remove("on");

const tipRows = (rows) => rows.map(([slot, name, value]) =>
  `<div class="tip-row"><i class="dot s${slot}"></i><span>${esc(name)}</span><b>${value}</b></div>`).join("");

function niceStep(max) {
  const raw = max / 5, base = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].find((m) => m * base >= raw) * base;
}

// ---------- stacked bars: click a bar to open it, drag to zoom ----------

export function timeline(el, { cube, rows, metric, split, slot, unit, from, to, onRange }) {
  const unitName = unit === "30m" ? "half hour" : unit;
  const W = el.clientWidth, H = 248, L = 44, B = 22, T = 14;
  const list = buckets(from, to, unit);
  const step = (W - L) / list.length;
  const stacks = list.map(() => new Map());
  const totals = new Float64Array(list.length);
  for (const i of rows) {
    const b = locate(list, cube.t[i]), id = cube.col[split][i], v = cube.v[metric][i];
    stacks[b].set(id, (stacks[b].get(id) ?? 0) + v);
    totals[b] += v;
  }
  const order = group(cube, rows, split, metric).map(([id]) => id);
  const max = Math.max(...totals) || 1;
  const y = (v) => H - B - (v / max) * (H - B - T);
  const gap = step > 6 ? Math.min(step * 0.18, 6) : step > 2.5 ? 1 : 0;

  let svg = "";
  for (let g = niceStep(max); g <= max; g += niceStep(max)) {
    svg += `<path class="grid" d="M${L} ${y(g)}H${W}"/><text class="tick" x="${L - 8}" y="${y(g) + 4}" text-anchor="end">${axis[metric](g)}</text>`;
  }
  stacks.forEach((stack, b) => {
    let base = 0, other = 0;
    const bar = (v, s) => {
      const top = y(base + v), h = y(base) - top;
      base += v;
      return h > 0.2 ? `<rect class="s${s}" x="${L + b * step + gap / 2}" y="${top}" width="${step - gap}" height="${h}"/>` : "";
    };
    let bars = "";
    for (const id of order) {
      const v = stack.get(id);
      if (!v) continue;
      if (slot(id) === 8) other += v; else bars += bar(v, slot(id));
    }
    svg += `<g class="bar" data-b="${b}">${bars}${other ? bar(other, 8) : ""}</g>`;
  });
  const every = Math.ceil(68 / step);
  list.forEach((b, i) => {
    if (i % every === 0 && L + (i + 0.5) * step < W - 20) {
      svg += `<text class="tick" x="${L + (i + 0.5) * step}" y="${H - 5}" text-anchor="middle">${tickText(b, unit)}</text>`;
    }
  });
  const average = totals.reduce((a, b) => a + b, 0) / list.length;
  if (list.length > 2 && average > 0) {
    svg += `<path class="average" d="M${L} ${y(average)}H${W}"/>
      <text class="average-label" x="${W}" y="${y(average) - 5}" text-anchor="end">average ${format[metric](average)} per ${unitName}</text>`;
  }
  svg += `<path class="base" d="M${L} ${H - B}H${W}"/><rect class="drag" y="${T}" height="${H - B - T}" width="0"/>`;
  el.innerHTML = `<svg width="${W}" height="${H}" tabindex="0" role="group" aria-label="Usage per ${unitName}. Arrow keys move between bars, Enter opens one.">${svg}</svg>`;

  const root = el.firstChild, drag = root.querySelector(".drag"), bars = root.querySelectorAll(".bar");
  let current = -1, start = -1;
  const at = (e) => Math.max(0, Math.min(list.length - 1, Math.floor((e.clientX - root.getBoundingClientRect().left - L) / step)));
  const focus = (b, x, yy) => {
    if (current !== b) {
      root.classList.toggle("hovering", b >= 0);
      bars[current]?.classList.remove("on");
      bars[b]?.classList.add("on");
      current = b;
    }
    if (b < 0) return hideTip();
    const parts = [...stacks[b]].filter(([, v]) => v > 0).sort((p, q) => q[1] - p[1]);
    const rest = parts.slice(6).reduce((s, [, v]) => s + v, 0);
    showTip(`<strong>${bucketText(list[b], unit)}</strong><div class="tip-total">${format[metric](totals[b])}</div>` +
      tipRows([...parts.slice(0, 6).map(([id, v]) => [slot(id), short(split, cube.names[split][id]), format[metric](v)]),
        ...(rest ? [[8, `${parts.length - 6} more`, format[metric](rest)]] : [])]), x, yy);
  };
  const open = (a, b) => onRange(list[a], next(list[b], unit));
  root.onpointerdown = (e) => {
    if (e.button) return;
    start = at(e);
    root.setPointerCapture(e.pointerId);
  };
  root.onpointermove = (e) => {
    const b = at(e);
    focus(b, e.clientX, e.clientY);
    if (start < 0) return;
    const [a, z] = [Math.min(start, b), Math.max(start, b)];
    drag.setAttribute("x", L + a * step);
    drag.setAttribute("width", start === b ? 0 : (z - a + 1) * step);
  };
  root.onpointerup = (e) => {
    if (start < 0) return;
    const b = at(e), a = start;
    start = -1;
    if (unit === "30m" && a === b) return;
    hideTip();
    open(Math.min(a, b), Math.max(a, b));
  };
  root.onpointercancel = () => { start = -1; drag.setAttribute("width", 0); };
  root.onpointerleave = () => { if (start < 0) focus(-1); };
  root.onblur = () => focus(-1);
  root.onkeydown = (e) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (move) {
      const b = Math.max(0, Math.min(list.length - 1, (current < 0 ? (move > 0 ? -1 : list.length) : current) + move));
      const box = root.getBoundingClientRect();
      focus(b, box.left + L + (b + 0.5) * step, box.top + 24);
    } else if (e.key === "Enter" && current >= 0 && unit !== "30m") open(current, current);
    else return;
    e.preventDefault();
  };
}

// ---------- whole history with a movable window ----------

export function overview(el, { cube, rows, metric, from, to, end, onRange }) {
  const W = el.clientWidth, H = 44, L = 44, T = 4, B = 4;
  const list = buckets(cube.start, end, "day");
  const step = (W - L) / list.length;
  const totals = new Float64Array(list.length);
  for (const i of rows) totals[locate(list, cube.t[i])] += cube.v[metric][i];
  const max = Math.max(...totals) || 1;
  const x = (ms) => L + ((ms - cube.start) / (end - cube.start)) * (W - L);
  const bars = Array.from(totals, (v, i) => {
    const h = (v / max) * (H - T - B);
    return v ? `<rect x="${L + i * step}" y="${H - B - h}" width="${Math.max(step - 0.5, 0.5)}" height="${h}"/>` : "";
  }).join("");
  const grip = (name, text) => `<g class="grip" data-part="${name}" tabindex="0" role="slider" aria-label="${text}" aria-valuemin="0"
    aria-valuemax="${list.length}"><rect x="-8" width="16" height="${H}"/><path d="M0 0V${H}M-2.500 ${H / 2 - 6}V${H / 2 + 6}M2.500 ${H / 2 - 6}V${H / 2 + 6}"/></g>`;
  el.innerHTML = `<svg width="${W}" height="${H}" aria-label="Full history. Drag the window to change the range." role="group">
    <g class="history">${bars}</g><rect class="window" data-part="window" height="${H}"/>
    ${grip("from", "Range start")}${grip("to", "Range end")}</svg>`;
  const root = el.firstChild, view = root.querySelector(".window"), grips = root.querySelectorAll(".grip");
  let [a, z] = [Math.max(from, cube.start), Math.min(to, end)];
  const paint = () => {
    view.setAttribute("x", x(a));
    view.setAttribute("width", Math.max(x(z) - x(a), 1));
    [a, z].forEach((ms, i) => {
      grips[i].setAttribute("transform", `translate(${x(ms)} 0)`);
      grips[i].setAttribute("aria-valuenow", Math.round((ms - cube.start) / DAY));
      grips[i].setAttribute("aria-valuetext", bucketText(i ? ms - 1 : ms, "day"));
    });
  };
  paint();
  const edge = (ms) => list[locate(list, ms)];
  const after = (ms) => next(edge(ms), "day");
  let part = null, origin = 0, was = [a, z];
  const ms = (e) => Math.max(cube.start, Math.min(end - 1,
    cube.start + ((e.clientX - root.getBoundingClientRect().left - L) / (W - L)) * (end - cube.start)));
  root.onpointerdown = (e) => {
    if (e.button) return;
    part = e.target.closest("[data-part]")?.dataset.part ?? "new";
    origin = ms(e);
    was = [a, z];
    root.setPointerCapture(e.pointerId);
  };
  root.onpointermove = (e) => {
    if (!part) return;
    const m = ms(e);
    if (part === "from") a = Math.min(edge(m), edge(z - 1));
    else if (part === "to") z = Math.max(after(m), after(a));
    else if (part === "window") {
      const first = Math.min(0, Math.ceil((cube.start - was[0]) / DAY)), last = Math.max(0, Math.floor((end - was[1]) / DAY));
      const days = Math.max(first, Math.min(last, Math.round((m - origin) / DAY)));
      [a, z] = was.map((v) => { const d = new Date(v); return d.setDate(d.getDate() + days); });
    } else [a, z] = [edge(Math.min(origin, m)), after(Math.max(origin, m))];
    paint();
  };
  root.onpointerup = () => {
    if (!part) return;
    const plain = part === "new" && a === was[0] && z === was[1];
    if (plain) [a, z] = [edge(origin), after(origin)];
    part = null;
    if (a !== was[0] || z !== was[1]) onRange(a, z);
  };
  grips.forEach((g, i) => {
    g.onkeydown = (e) => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!move) return;
      e.preventDefault();
      if (i) z = Math.max(after(a), after(z - 1 + move * DAY));
      else a = Math.min(edge(z - 1), edge(Math.max(cube.start, a + move * DAY + DAY / 24)));
      onRange(a, z, g.dataset.part);
    };
  });
}

// ---------- flow: CLI to provider to account to model to repo ----------

const REST = -1;

export function flow(el, { cube, rows, metric, split, slot, filters, onToggle, onPick }) {
  const W = el.clientWidth, HEAD = 30, H = 430, KEEP = 9, MIN = 18, GAP = 5, BAR = 7, RIGHT = 216;
  const values = cube.v[metric];
  const columns = FLOW.map((dim, c) => {
    const all = group(cube, rows, dim, metric).filter(([, v]) => v > 0);
    const keep = all.length > KEEP + 1 ? all.slice(0, KEEP) : all;
    const nodes = keep.map(([id, v]) => ({ id, v, name: short(dim, cube.names[dim][id]), full: cube.names[dim][id] }));
    const rest = all.slice(keep.length);
    if (rest.length) nodes.push({ id: REST, v: rest.reduce((s, [, v]) => s + v, 0), name: `${rest.length} more` });
    return { dim, nodes, index: new Map(nodes.map((n, i) => [n.id, i])), x: (c * (W - RIGHT - BAR)) / (FLOW.length - 1) };
  });
  // One scale for all columns, small enough that every label still gets its own line.
  let scale = Infinity;
  for (const { nodes } of columns) {
    let s = 0, small = new Set();
    for (let pass = 0; pass < 12; pass++) {
      const big = nodes.filter((n) => !small.has(n));
      s = (H - GAP * (nodes.length - 1) - MIN * small.size) / (big.reduce((t, n) => t + n.v, 0) || 1);
      const more = big.filter((n) => n.v * s < MIN);
      if (!more.length) break;
      more.forEach((n) => small.add(n));
    }
    scale = Math.min(scale, s);
  }
  for (const col of columns) {
    let y = HEAD;
    for (const n of col.nodes) {
      n.h = Math.max(n.v * scale, 1.5);
      n.box = Math.max(n.h, MIN);
      n.y = y + (n.box - n.h) / 2;
      n.top = y;
      y += n.box + GAP;
    }
  }
  const nodeOf = (c, i) => columns[c].index.get(cube.col[FLOW[c]][i]) ?? columns[c].nodes.length - 1;
  const linkKey = (c, i) => `${c}|${nodeOf(c, i)}|${nodeOf(c + 1, i)}|${slot(cube.col[split][i])}`;
  const links = new Map();
  for (const i of rows) {
    if (!values[i]) continue;
    for (let c = 0; c < FLOW.length - 1; c++) {
      const key = linkKey(c, i);
      const link = links.get(key);
      if (link) link.v += values[i];
      else links.set(key, { key, c, a: nodeOf(c, i), b: nodeOf(c + 1, i), s: slot(cube.col[split][i]), v: values[i] });
    }
  }
  const sorted = [...links.values()];
  const place = (side, near, far) => {
    const used = new Map();
    for (const l of sorted.sort((p, q) => p.c - q.c || p[near] - q[near] || p[far] - q[far] || p.s - q.s)) {
      const c = side === "y0" ? l.c : l.c + 1, k = `${c}|${l[near]}`, off = used.get(k) ?? 0;
      l[side] = columns[c].nodes[l[near]].y + off + (l.v * scale) / 2;
      used.set(k, off + l.v * scale);
    }
  };
  place("y0", "a", "b");
  place("y1", "b", "a");
  const path = (l, v, extra = "") => {
    const x0 = columns[l.c].x + BAR, x1 = columns[l.c + 1].x, m = (x0 + x1) / 2;
    return `<path class="s${l.s}${extra}" d="M${x0} ${l.y0}C${m} ${l.y0} ${m} ${l.y1} ${x1} ${l.y1}" stroke-width="${Math.max(v * scale, 0.4)}"/>`;
  };
  const room = Math.floor(Math.min((W - RIGHT) / 4 - 30, RIGHT - 14) / 6.7);
  const total = sum(rows, values);

  let svg = `<g class="links">${sorted.filter((l) => l.v * scale > 0.1).map((l) => path(l, l.v)).join("")}</g><g class="links lit"></g>`;
  columns.forEach(({ dim, nodes, x }, c) => {
    nodes.forEach((n, i) => {
      const value = format[metric](n.v), space = room - value.length - 1;
      const name = n.name.length > space ? `${n.name.slice(0, Math.max(space - 1, 4))}…` : n.name;
      const chosen = n.id !== REST && filters[dim]?.has(n.full);
      svg += `<g class="node${chosen ? " chosen" : ""}" data-c="${c}" data-n="${i}" tabindex="0" role="button" aria-pressed="${!!chosen}"
        aria-label="${esc(`${LABEL[dim]} ${n.full ?? n.name}, ${value}`)}"><rect class="hit" x="${x - 2}" y="${n.top - GAP / 2}" width="${(W - RIGHT) / 4 - 20}" height="${n.box + GAP}"/>
        <rect class="${dim === split ? `s${n.id === REST ? 8 : slot(n.id)}` : "stem"}" x="${x}" y="${n.y}" width="${BAR}" height="${n.h}"/>
        <text x="${x + BAR + 6}" y="${n.top + n.box / 2 + 4}">${esc(name)}<tspan dx="6">${value}</tspan></text></g>`;
    });
  });
  el.innerHTML = `<div class="flow-heads">${columns.map(({ dim, x }) =>
    `<button class="quiet pick" data-dim="${dim}" style="left:${x}px" aria-haspopup="dialog">${LABEL[dim]}<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.500 6.500 8 10l3.500-3.500"/></svg></button>`).join("")}</div>
    <svg width="${W}" height="${HEAD + H + 6}" role="group" aria-label="Flow of usage from CLI to repo">${svg}</svg>`;

  const root = el.querySelector(":scope > svg"), lit = root.querySelector(".lit");
  let current = null;
  const highlight = (g, e) => {
    if (g !== current) {
      current = g;
      root.classList.toggle("tracing", !!g);
      root.querySelectorAll(".node.on").forEach((n) => n.classList.remove("on"));
      lit.innerHTML = "";
      if (g) {
        const c = +g.dataset.c, n = +g.dataset.n, part = new Map(), touched = new Set();
        for (const i of rows) {
          if (nodeOf(c, i) !== n || !values[i]) continue;
          for (let k = 0; k < FLOW.length; k++) {
            touched.add(`${k}|${nodeOf(k, i)}`);
            if (k < FLOW.length - 1) part.set(linkKey(k, i), (part.get(linkKey(k, i)) ?? 0) + values[i]);
          }
        }
        lit.innerHTML = [...part].map(([key, v]) => path(links.get(key), v)).join("");
        root.querySelectorAll(".node").forEach((o) => o.classList.toggle("on", touched.has(`${o.dataset.c}|${o.dataset.n}`)));
      }
    }
    if (!g || !e) return hideTip();
    const node = columns[+g.dataset.c].nodes[+g.dataset.n];
    showTip(`<strong>${esc(node.full ?? node.name)}</strong><div class="tip-total">${format[metric](node.v)}</div><div>${percent(node.v, total)} of this view</div>`, e.clientX, e.clientY);
  };
  const act = (g) => {
    const { dim, nodes } = columns[+g.dataset.c], node = nodes[+g.dataset.n];
    hideTip();
    if (node.id === REST) onPick(dim, el.querySelector(`[data-dim="${dim}"]`));
    else onToggle(dim, node.full);
  };
  root.onpointermove = (e) => highlight(e.target.closest(".node"), e);
  root.onpointerleave = () => highlight(null);
  root.onfocusin = (e) => { if (e.target.matches(":focus-visible")) highlight(e.target.closest(".node")); };
  root.onfocusout = () => highlight(null);
  root.onclick = (e) => { const g = e.target.closest(".node"); if (g) act(g); };
  root.onkeydown = (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    act(e.target.closest(".node"));
  };
  el.querySelectorAll(".pick").forEach((b) => { b.onclick = () => onPick(b.dataset.dim, b); });
}

/** Ranked bars: the flow on narrow screens, and session details. */
export function ranked(cube, rows, dim, metric, slot, limit, filters = {}) {
  const all = group(cube, rows, dim, metric).filter(([, v]) => v > 0);
  const max = all[0]?.[1] ?? 1;
  return all.slice(0, limit).map(([id, v]) => {
    const name = cube.names[dim][id];
    return `<button class="rank" data-dim="${dim}" data-name="${esc(name)}" aria-pressed="${!!filters[dim]?.has(name)}" title="${esc(name)}">
      <span>${esc(short(dim, name))}</span><b>${format[metric](v)}</b><i class="track"><i class="s${slot(id)}" style="scale:${v / max} 1"></i></i></button>`;
  }).join("");
}

// ---------- weekday by hour ----------

export function heat(el, { cube, rows, metric, filters, onCell }) {
  const W = el.clientWidth, L = 34, T = 18, cw = (W - L) / 24, ch = Math.min(Math.max(cw, 14), 26), H = T + ch * 7;
  const cells = new Float64Array(168);
  for (const i of rows) cells[cube.col.dow[i] * 24 + cube.col.hour[i]] += cube.v[metric][i];
  const max = Math.max(...cells) || 1;
  const chosen = (d, h) => (filters.dow || filters.hour) &&
    (!filters.dow || filters.dow.has(DOW[d])) && (!filters.hour || filters.hour.has(cube.names.hour[h]));
  let svg = "";
  for (let h = 0; h < 24; h += cw < 16 ? 6 : 3) svg += `<text class="tick" x="${L + h * cw}" y="11">${String(h).padStart(2, "0")}</text>`;
  DOW.forEach((day, d) => {
    svg += `<text class="tick day" data-d="${d}" x="0" y="${T + d * ch + ch / 2 + 4}">${day}</text>`;
    for (let h = 0; h < 24; h++) {
      const v = cells[d * 24 + h];
      svg += `<rect class="cell${chosen(d, h) ? " chosen" : ""}" data-d="${d}" data-h="${h}" x="${L + h * cw + 1}" y="${T + d * ch + 1}" width="${cw - 2}" height="${ch - 2}" rx="2"
        style="--level:${v ? (12 + 88 * Math.sqrt(v / max)).toFixed(1) : 0}%"/>`;
    }
  });
  el.innerHTML = `<svg width="${W}" height="${H}" tabindex="0" role="group" aria-label="Usage by weekday and hour. Arrow keys move, Enter filters.">${svg}</svg>`;
  const root = el.firstChild;
  let at = null;
  const focus = (cell, x, y) => {
    at?.classList.remove("on");
    at = cell;
    if (!cell) return hideTip();
    cell.classList.add("on");
    const d = +cell.dataset.d, h = +cell.dataset.h;
    showTip(`<strong>${DOW[d]}, ${cube.names.hour[h]} – ${String(h + 1).padStart(2, "0")}:00</strong><div class="tip-total">${format[metric](cells[d * 24 + h])}</div>`, x, y);
  };
  root.onpointermove = (e) => focus(e.target.closest(".cell"), e.clientX, e.clientY);
  root.onpointerleave = root.onblur = () => focus(null);
  root.onclick = (e) => {
    const t = e.target.closest("[data-d]");
    if (t) onCell(DOW[t.dataset.d], t.dataset.h === undefined ? null : cube.names.hour[t.dataset.h]);
  };
  root.onkeydown = (e) => {
    const move = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
    if (move) {
      const d = (+(at?.dataset.d ?? 0) + (at ? move[0] : 0) + 7) % 7, h = (+(at?.dataset.h ?? 0) + (at ? move[1] : 0) + 24) % 24;
      const cell = root.querySelector(`.cell[data-d="${d}"][data-h="${h}"]`), box = cell.getBoundingClientRect();
      focus(cell, box.right, box.bottom);
    } else if (e.key === "Enter" && at) onCell(DOW[at.dataset.d], cube.names.hour[at.dataset.h]);
    else return;
    e.preventDefault();
  };
}

// ---------- share of tokens joined to share of cost ----------

export function mix(el, { cube, rows }) {
  const W = el.clientWidth, BAR = 30, LINK = 58, LABELS = 18;
  const tokens = cube.tok.map((c) => sum(rows, c)), cost = cube.usd.map((c) => sum(rows, c));
  const allTokens = tokens.reduce((a, b) => a + b, 0), allCost = cost.reduce((a, b) => a + b, 0);
  const order = [2, 3, 0, 1];
  let a = 0, b = 0, svg = `<text class="tick" y="11">Tokens ${format.tokens(allTokens)}</text>
    <text class="tick" y="${LABELS + BAR * 2 + LINK + 15}">Cost ${format.cost(allCost)}</text>`;
  const top = LABELS, low = LABELS + BAR + LINK;
  for (const k of order) {
    const w0 = allTokens ? (tokens[k] / allTokens) * W : 0, w1 = allCost ? (cost[k] / allCost) * W : 0;
    const text = (x, w, y, share) => (w > 38 ? `<text class="mix-label m${k}" x="${x + 8}" y="${y + BAR / 2 + 4}">${share}</text>` : "");
    svg += `<path class="mix-link m${k}" d="M${a} ${top + BAR}L${a + w0} ${top + BAR}L${b + w1} ${low}L${b} ${low}Z"/>
      <rect class="m${k}" x="${a}" y="${top}" width="${w0}" height="${BAR}"/><rect class="m${k}" x="${b}" y="${low}" width="${w1}" height="${BAR}"/>
      ${text(a, w0, top, percent(tokens[k], allTokens))}${text(b, w1, low, percent(cost[k], allCost))}`;
    a += w0;
    b += w1;
  }
  el.innerHTML = `<svg width="${W}" height="${low + BAR + LABELS}" role="img" aria-label="Share of tokens and cost by token type">${svg}</svg>
    <table class="mix-table"><thead><tr><th>Type</th><th>Tokens</th><th>Cost</th></tr></thead><tbody>${order.map((k) =>
      `<tr><td><i class="dot m${k}"></i>${TOKEN_TYPES[k]}</td><td>${format.tokens(tokens[k])}</td><td>${format.cost(cost[k])}</td></tr>`).join("")}</tbody></table>`;
}

/** Small activity strip for a session row. */
export function strip(cube, rows, metric, split, slot, from, to) {
  const W = 180, H = 20, N = 60, bins = Array.from({ length: N }, () => [0, 8, 0]);
  for (const i of rows) {
    const bin = bins[Math.min(N - 1, Math.floor(((cube.t[i] - from) / (to - from)) * N))], v = cube.v[metric][i];
    bin[0] += v;
    if (v > bin[2]) { bin[2] = v; bin[1] = slot(cube.col[split][i]); }
  }
  const max = Math.max(...bins.map((b) => b[0])) || 1;
  return `<svg class="strip" viewBox="0 0 ${W} ${H}" aria-hidden="true"><path class="base" d="M0 ${H - 0.5}H${W}"/>${bins.map(([v, s], k) =>
    v ? `<rect class="s${s}" x="${k * 3}" width="2.4" y="${H - 1 - Math.max(2, Math.sqrt(v / max) * (H - 2))}" height="${Math.max(2, Math.sqrt(v / max) * (H - 2))}"/>` : "").join("")}</svg>`;
}
