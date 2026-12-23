// State lives in the URL hash, so Back undoes a filter and any view can be bookmarked.
import { DAY, FLOW, LABEL, buckets, decode, esc, format, group, momentText, percent, select, short, slots, startOf, sum } from "./data.js";
import { flow, heat, hideTip, mix, overview, ranked, strip, timeline } from "./charts.js";

const $ = (id) => document.getElementById(id);
const PRESETS = { today: "Today", yesterday: "Yesterday", "7d": "7 days", "30d": "30 days", month: "This month", all: "All" };
const UNITS = { auto: "Auto", "30m": "30 min", hour: "Hour", day: "Day", week: "Week", month: "Month" };
const METRICS = { cost: "Cost at API prices", tokens: "Tokens", requests: "Requests" };
const FILTERS = [...FLOW, "session", "dow", "hour"];
const DEFAULTS = { range: "30d", unit: "auto", metric: "cost", split: "account" };
const MAX_BARS = 750;

let cube, state, view;
let sort = { key: "metric", down: true }, shown = 20, opened = null, query = "";

// ---------- state ----------

function read() {
  const p = new URLSearchParams(location.hash.slice(1));
  const s = { ...DEFAULTS, filters: {} };
  for (const k of Object.keys(DEFAULTS)) if (p.has(k)) s[k] = p.get(k);
  if (!(s.range in PRESETS) && !/^\d+-\d+$/.test(s.range)) s.range = DEFAULTS.range;
  if (!(s.unit in UNITS)) s.unit = "auto";
  if (!(s.metric in METRICS)) s.metric = "cost";
  if (!FLOW.includes(s.split)) s.split = "account";
  for (const d of FILTERS) if (p.has(d)) s.filters[d] = new Set(p.getAll(d));
  return s;
}

function go(change) {
  Object.assign(state, change);
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(DEFAULTS)) if (state[k] !== v) p.set(k, state[k]);
  for (const [d, set] of Object.entries(state.filters)) for (const name of set) p.append(d, name);
  const hash = `#${p}`;
  if (hash !== (location.hash || "#")) history.pushState(null, "", hash);
  shown = 20;
  render();
}

function toggle(dim, name) {
  const set = new Set(state.filters[dim]);
  if (!set.delete(name)) set.add(name);
  setFilter(dim, set);
}

function setFilter(dim, set) {
  const filters = { ...state.filters, [dim]: set };
  if (!set.size) delete filters[dim];
  go({ filters });
}

const setRange = (from, to) => go({ range: `${from}-${to}`, unit: "auto" });

function range() {
  const now = Date.now(), today = startOf(now, "day"), back = (n) => { const d = new Date(today); return d.setDate(d.getDate() - n); };
  switch (state.range) {
    case "today": return [today, now];
    case "yesterday": return [back(1), today];
    case "7d": return [back(6), now];
    case "30d": return [back(29), now];
    case "month": return [startOf(now, "month"), now];
    case "all": return [cube.start, now];
    default: return state.range.split("-").map(Number);
  }
}

function unitFor(from, to) {
  if (state.unit !== "auto" && (to - from) / UNIT_MS[state.unit] <= MAX_BARS) return state.unit;
  const days = (to - from) / DAY;
  return days <= 1.1 ? "30m" : days <= 4 ? "hour" : days <= 200 ? "day" : "week";
}
const UNIT_MS = { "30m": DAY / 48, hour: DAY / 24, day: DAY, week: 7 * DAY, month: 30 * DAY };

// ---------- render ----------

function render() {
  hideTip();
  const { metric, split, filters } = state;
  const [from, to] = range(), unit = unitFor(from, to);
  const rows = select(cube, filters, from, to);
  const slot = slots(cube, rows, split, metric);
  view = { cube, rows, metric, split, slot, filters, from, to, unit };

  figures();
  controls();
  legend();
  const empty = !rows.length;
  $("main").classList.toggle("empty", empty);
  timeline($("timeline"), { ...view, onRange: setRange });
  overview($("overview"), { ...view, rows: select(cube, filters), end: startOf(Date.now(), "day") + DAY,
    onRange: (a, z, grip) => { setRange(a, z); if (grip) $("overview").querySelector(`[data-part="${grip}"]`).focus(); } });
  if (empty) {
    $("flow").innerHTML = `<p class="none">No usage matches. <button class="link" data-reset>Clear filters and show 30 days</button></p>`;
    for (const id of ["heat", "mix", "sessions"]) $(id).innerHTML = "";
    return;
  }
  if ($("flow").clientWidth < 820) {
    $("flow").innerHTML = `<div class="ranks">${FLOW.map((d) => `<div><button class="quiet pick" data-dim="${d}">${LABEL[d]}<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.500 6.500 8 10l3.500-3.500"/></svg></button>${
      ranked(cube, rows, d, metric, d === split ? slot : () => 8, 5, filters)}</div>`).join("")}</div>`;
  } else {
    flow($("flow"), { ...view, onToggle: toggle, onPick: openPicker });
    const free = metric === "cost" ? rows.filter((i) => !cube.v.cost[i] && cube.v.tokens[i]) : [];
    if (free.length) {
      const models = group(cube, free, "model", "tokens").map(([id]) => cube.names.model[id]);
      $("flow").insertAdjacentHTML("beforeend", `<p class="unpriced" title="${esc(models.join(", "))}">${format.tokens(sum(free, cube.v.tokens))} tokens are not shown because their models are free or have no known price. <button class="link" data-metric="tokens">Show tokens</button></p>`);
    }
  }
  heat($("heat"), { ...view, onCell: pickTime });
  mix($("mix"), view);
  sessions();
  const unread = Object.entries(cube.problems);
  $("problems").textContent = unread.length ? `Some logs could not be read, so their use is missing: ${unread.map(([cli, count]) => `${cli} (${count})`).join(", ")}. Run collect.py to see why.` : "";
}

function figures() {
  const { cube, rows, from, to, filters } = view;
  // A day is 25 hours long when the clocks go back.
  const shift = Math.ceil((to - from) / DAY - 0.05) * DAY, before = select(cube, filters, from - shift, to - shift);
  const comparable = from - shift >= cube.start;
  $("figures").innerHTML = Object.entries(METRICS).map(([m, label]) => {
    const now = sum(rows, cube.v[m]), was = sum(before, cube.v[m]), change = was ? (now - was) / was : 0;
    const days = Math.round(shift / DAY);
    const delta = comparable && was
      ? `<span class="delta" title="${format[m](was)} in the ${days === 1 ? "day" : `${days} days`} before"><svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="${change >= 0 ? "M8 13V3M4 7l4-4 4 4" : "M8 3v10M4 9l4 4 4-4"}"/></svg>${
        Math.abs(change) >= 10 ? `${Math.round(change + 1)}×` : `${Math.round(Math.abs(change) * 100)}%`}</span>` : "";
    return `<button role="radio" aria-checked="${m === state.metric}" data-metric="${m}"><span class="figure">${format[m](now)}</span><span class="figure-label">${label}${delta}</span></button>`;
  }).join("");
}

const segment = (el, options, current, attr, disabled = () => false) => {
  el.innerHTML = Object.entries(options).map(([k, label]) =>
    `<button data-${attr}="${k}" aria-pressed="${k === current}"${disabled(k) ? " disabled" : ""}>${label}</button>`).join("");
};
const dateValue = (ms) => { const d = new Date(ms); return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

function controls() {
  const { from, to, unit } = view;
  segment($("presets"), PRESETS, state.range, "range");
  segment($("buckets"), UNITS, state.unit === unit ? unit : "auto", "unit", (u) => u !== "auto" && (to - from) / UNIT_MS[u] > MAX_BARS);
  segment($("split"), Object.fromEntries(FLOW.map((d) => [d, LABEL[d]])), state.split, "split");
  $("from").value = dateValue(from);
  $("to").value = dateValue(to - 1);
  $("from").min = $("to").min = dateValue(cube.start);
  $("from").max = $("to").max = dateValue(Date.now());
  const chips = Object.entries(state.filters).flatMap(([d, set]) => [...set].map((name) =>
    `<button class="chip" data-dim="${d}" data-name="${esc(name)}" aria-label="Remove ${LABEL[d]} ${esc(name)}"><span>${LABEL[d]}</span>${
      esc(d === "session" ? cube.titles[cube.ids.session.get(name)] ?? "Unknown" : short(d, name))}<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="m4.500 4.500 7 7m0-7-7 7"/></svg></button>`));
  $("chips").innerHTML = chips.join("") + (chips.length > 1 ? `<button class="link" data-clear>Clear all</button>` : "");
}

function legend() {
  const { cube, rows, split, metric, slot } = view;
  const all = group(cube, rows, split, metric).filter(([, v]) => v > 0), rest = all.filter(([id]) => slot(id) === 8);
  $("legend").innerHTML = all.filter(([id]) => slot(id) !== 8).map(([id]) => {
    const name = cube.names[split][id];
    return `<button data-dim="${split}" data-name="${esc(name)}" aria-pressed="${!!state.filters[split]?.has(name)}" title="${esc(name)}"><i class="dot s${slot(id)}"></i>${esc(short(split, name))}</button>`;
  }).join("") + (rest.length ? `<button data-pick="${split}"><i class="dot s8"></i>${rest.length} more</button>` : "");
}

function pickTime(day, hour) {
  const { dow, hour: hours } = state.filters, filters = { ...state.filters };
  const same = dow?.size === 1 && dow.has(day) && (hour ? hours?.has(hour) : !hours);
  delete filters.dow;
  delete filters.hour;
  if (!same) {
    filters.dow = new Set([day]);
    if (hour) filters.hour = new Set([hour]);
  }
  go({ filters });
}

// ---------- sessions ----------

function sessionList() {
  const { cube, rows } = view, map = new Map();
  for (const i of rows) {
    const id = cube.col.session[i];
    let s = map.get(id);
    if (!s) map.set(id, s = { id, rows: [], cost: 0, tokens: 0, requests: 0, last: 0, repos: new Set(), cli: cube.names.cli[cube.col.cli[i]] });
    s.rows.push(i);
    s.repos.add(cube.names.repo[cube.col.repo[i]]);
    for (const m of Object.keys(METRICS)) s[m] += cube.v[m][i];
    s.last = Math.max(s.last, cube.t[i]);
  }
  const q = query.toLowerCase(), key = sort.key === "metric" ? state.metric : sort.key;
  const value = key === "title" ? (s) => cube.titles[s.id].toLowerCase() : (s) => s[key];
  return [...map.values()]
    .filter((s) => !q || cube.titles[s.id].toLowerCase().includes(q) || [...s.repos].some((r) => r.toLowerCase().includes(q)))
    .sort((a, b) => (value(a) < value(b) ? -1 : value(a) > value(b) ? 1 : 0) * (sort.down ? -1 : 1));
}

function sessions() {
  const { cube, metric, split, slot, from, to } = view;
  const list = sessionList(), key = sort.key === "metric" ? metric : sort.key;
  const head = (k, label, cls = "") => `<th class="${cls}" aria-sort="${key === k ? (sort.down ? "descending" : "ascending") : "none"}"><button data-sort="${k}">${label}${
    key === k ? `<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="${sort.down ? "M4.500 6.500 8 10l3.500-3.500" : "M4.500 9.500 8 6l3.500 3.500"}"/></svg>` : ""}</button></th>`;
  $("sessions").innerHTML = !list.length ? `<p class="none">No session or repo contains “${esc(query)}”.</p>` : `<table class="list">
    <thead><tr>${head("title", `${list.length} ${list.length === 1 ? "session" : "sessions"}`)}<th class="wide">Activity in range</th>${head("cost", "Cost", "num")}${head("tokens", "Tokens", "num")}${head("requests", "Requests", "num wide")}${head("last", "Last used", "num wide")}</tr></thead>
    <tbody>${list.slice(0, shown).map((s) => {
      const path = cube.names.session[s.id], open = opened === path;
      return `<tr class="row"><td><button class="title" data-open="${esc(path)}" aria-expanded="${open}"><span>${esc(cube.titles[s.id])}</span><small>${esc([...s.repos].join(", "))}, ${s.cli}</small></button></td>
        <td class="wide">${strip(cube, s.rows, metric, split, slot, from, to)}</td><td class="num">${format.cost(s.cost)}</td><td class="num">${format.tokens(s.tokens)}</td><td class="num wide">${format.requests(s.requests)}</td><td class="num wide">${momentText(s.last)}</td></tr>${open ? detail(s, path) : ""}`;
    }).join("")}</tbody></table>${list.length > shown ? `<button class="more" data-more>Show ${Math.min(40, list.length - shown)} more</button>` : ""}`;
}

function detail(s, path) {
  const { cube, metric, split, slot } = view;
  const times = s.rows.map((i) => cube.t[i]), only = state.filters.session?.has(path);
  const list = (dim) => `<div><h3>${LABEL[dim]}</h3>${ranked(cube, s.rows, dim, metric, dim === split ? slot : () => 8, 5, state.filters)}</div>`;
  const cached = sum(s.rows, cube.tok[2]);
  return `<tr class="detail"><td colspan="6"><div class="detail-body">${list("account")}${list("model")}
    <div><h3>Span</h3><p>${momentText(Math.min(...times))} to ${momentText(Math.max(...times) + cube.bucketMs)}</p><p>${percent(cached, s.tokens)} of tokens read from cache</p>
    <p class="actions"><button class="solid" data-dim="session" data-name="${esc(path)}">${only ? "Show all sessions" : "Show only this session"}</button><button class="link" data-copy="${esc(path)}">${path.includes("/") ? "Copy log path" : "Copy session ID"}</button></p></div></div></td></tr>`;
}

// ---------- value picker ----------

function openPicker(dim, anchor) {
  const picker = $("picker");
  const rows = select(cube, state.filters, view.from, view.to, dim), total = sum(rows, cube.v[state.metric]);
  const chosen = state.filters[dim] ?? new Set();
  const list = group(cube, rows, dim, state.metric);
  picker.innerHTML = `<input type="search" placeholder="Find ${LABEL[dim].toLowerCase()}" aria-label="Find ${LABEL[dim]}"><div class="options">${list.map(([id, v]) => {
    const name = cube.names[dim][id];
    return `<label title="${esc(name)}"><input type="checkbox" value="${esc(name)}"${chosen.has(name) ? " checked" : ""}><span>${esc(short(dim, name))}</span><b>${format[state.metric](v)}</b><small>${percent(v, total)}</small></label>`;
  }).join("")}</div><p class="none" hidden>No match.</p><button class="link" data-none>Clear ${LABEL[dim].toLowerCase()} filter</button>`;
  const search = picker.firstChild, options = [...picker.querySelectorAll("label")];
  search.oninput = () => {
    const q = search.value.toLowerCase();
    for (const o of options) o.hidden = !o.title.toLowerCase().includes(q);
    picker.querySelector(".none").hidden = options.some((o) => !o.hidden);
  };
  picker.onkeydown = (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    picker.hidePopover();
    document.querySelector(`.pick[data-dim="${dim}"]`)?.focus();  // The heading was redrawn while the picker was open.
  };
  picker.onchange = (e) => {
    if (e.target.type === "checkbox") setFilter(dim, new Set(options.map((o) => o.firstChild).filter((c) => c.checked).map((c) => c.value)));
  };
  picker.querySelector("[data-none]").onclick = () => { picker.hidePopover(); setFilter(dim, new Set()); };
  const box = anchor.getBoundingClientRect();
  picker.showPopover();
  picker.style.left = `${Math.max(8, Math.min(box.left, innerWidth - picker.offsetWidth - 8))}px`;
  picker.style.top = `${Math.max(8, Math.min(box.bottom + 4, innerHeight - picker.offsetHeight - 8))}px`;
  search.focus();
}

// ---------- events ----------

document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || !cube) return;
  const d = b.dataset;
  if (d.metric) go({ metric: d.metric });
  else if (d.range) go({ range: d.range, unit: "auto" });
  else if (d.unit) go({ unit: d.unit });
  else if (d.split) go({ split: d.split });
  else if ("reset" in d) go({ filters: {}, range: "30d", unit: "auto" });
  else if ("clear" in d) go({ filters: {} });
  else if (d.pick) openPicker(d.pick, b);
  else if (b.matches(".ranks .pick")) openPicker(d.dim, b);
  else if (d.name !== undefined) toggle(d.dim, d.name);
  else if (d.sort) { sort = { key: d.sort, down: sort.key === d.sort || (sort.key === "metric" && d.sort === state.metric) ? !sort.down : d.sort !== "title" }; keepFocus(`[data-sort="${d.sort}"]`); }
  else if (d.open) { opened = opened === d.open ? null : d.open; keepFocus(`[data-open="${CSS.escape(d.open)}"]`); }
  else if ("more" in d) { shown += 40; sessions(); }
  else if (d.copy) navigator.clipboard.writeText(d.copy).then(() => { b.textContent = "Copied"; });
});
const keepFocus = (selector) => { sessions(); $("sessions").querySelector(selector)?.focus(); };

for (const id of ["from", "to"]) {
  $(id).onchange = () => {
    const [a, z] = [$("from").valueAsDate, $("to").valueAsDate];
    if (!a || !z) return;
    const local = (d, add) => new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + add).getTime();
    const [lo, hi] = a <= z ? [a, z] : [z, a];
    setRange(local(lo, 0), local(hi, 1));
  };
}
$("q").oninput = (e) => { query = e.target.value.trim(); shown = 20; if (view?.rows.length) sessions(); };
$("theme").onclick = () => {
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  localStorage.theme = document.documentElement.dataset.theme = dark ? "light" : "dark";
};
addEventListener("popstate", () => { state = read(); render(); });
let width = innerWidth;
addEventListener("resize", () => { if (cube && innerWidth !== width) { width = innerWidth; render(); } });

// ---------- loading ----------

function age() {
  if (!cube || $("refresh").disabled) return;
  const minutes = Math.floor((Date.now() - cube.generated) / 60000);
  $("age").textContent = minutes < 1 ? "Up to date" : minutes < 60 ? `${minutes} min old` : `${Math.floor(minutes / 60)} h old`;
}

async function load(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(response.status);
  cube = decode(await response.json());
  render();
}

async function refresh() {
  $("refresh").disabled = true;
  $("age").textContent = "Reading logs";
  try {
    await load("/refresh", { method: "POST" });
    $("refresh").disabled = false;
    age();
  } catch {
    $("refresh").disabled = false;
    $("age").textContent = "Refresh failed. Check serve.py";
  }
}
$("refresh").onclick = refresh;
setInterval(age, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && cube && Date.now() - cube.generated > 5 * 60000 && !$("refresh").disabled) refresh();
});

if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme;
state = read();
load("/usage.json").then(refresh, () => { $("age").textContent = "No data. Check serve.py"; });
