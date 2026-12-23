// The usage cube in memory, plus filtering, grouping and formatting.
export const LISTS = { repo: "Repos", model: "Models", account: "Accounts", cli: "Harnesses", provider: "Providers" };
export const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const DAY = 86400000;
export const TOKEN_TYPES = ["Fresh input", "Output", "Cache read", "Cache write"];

export function decode(raw) {
  const n = raw.rows.length;
  const col = {}, ids = {};
  const names = { ...raw.dims, dow: DOW, hour: Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`) };
  for (const d of Object.keys(names)) {
    col[d] = new Uint32Array(n);
    ids[d] = new Map(names[d].map((name, i) => [name, i]));
  }
  const t = new Float64Array(n);
  const v = { cost: new Float64Array(n), tokens: new Float64Array(n), requests: new Float64Array(n) };
  const tok = TOKEN_TYPES.map(() => new Float64Array(n));
  const usd = TOKEN_TYPES.map(() => new Float64Array(n));
  const stored = Object.keys(raw.dims), pairs = new Map();
  raw.rows.forEach((r, i) => {
    t[i] = r[0] * raw.bucketMs;
    stored.forEach((d, k) => { col[d][i] = r[1 + k]; });
    // One email can be signed in to several providers, and each of those is its own account.
    const account = `${names.provider[col.provider[i]]}: ${raw.dims.account[col.account[i]]}`;
    if (!pairs.has(account)) pairs.set(account, pairs.size);
    col.account[i] = pairs.get(account);
    const when = new Date(t[i]);
    col.dow[i] = (when.getDay() + 6) % 7;
    col.hour[i] = when.getHours();
    v.requests[i] = r[7];
    for (let k = 0; k < 4; k++) {
      v.tokens[i] += tok[k][i] = r[8 + k];
      v.cost[i] += usd[k][i] = r[12 + k];
    }
  });
  names.account = [...pairs.keys()];
  ids.account = pairs;
  const cube = { n, t, v, tok, usd, col, ids, names, titles: raw.titles, problems: raw.problems, generated: raw.generated,
    bucketMs: raw.bucketMs, start: startOf(n ? t[0] : Date.now(), "day"), rank: {} };
  const all = Array.from({ length: n }, (_, i) => i);
  for (const d of Object.keys(LISTS)) cube.rank[d] = new Map(group(cube, all, d, "cost").map(([id], i) => [id, i]));
  return cube;
}

/** Row numbers inside [from, to) that match every filter: { repo: "name", hour: "09:00" }. */
export function select(cube, filters, from = -Infinity, to = Infinity, except) {
  const tests = Object.entries(filters).filter(([d]) => d !== except).map(([d, name]) => [cube.col[d], cube.ids[d].get(name)]);
  const out = [];
  rows: for (let i = 0; i < cube.n; i++) {
    if (cube.t[i] < from || cube.t[i] >= to) continue;
    for (const [column, wanted] of tests) if (column[i] !== wanted) continue rows;
    out.push(i);
  }
  return out;
}

export function sum(rows, values) {
  let s = 0;
  for (const i of rows) s += values[i];
  return s;
}

/** [[id, value]] largest first. */
export function group(cube, rows, dim, metric) {
  const g = new Map(), column = cube.col[dim], values = cube.v[metric];
  for (const i of rows) g.set(column[i], (g.get(column[i]) ?? 0) + values[i]);
  return [...g].sort((a, b) => b[1] - a[1]);
}

/** Color slots 1-7 for the largest values in view, 8 for the rest. A value keeps its color when free. */
export function slots(cube, rows, dim, metric) {
  const map = new Map(), taken = new Set();
  const top = group(cube, rows, dim, metric).filter(([, v]) => v > 0).slice(0, 7).map(([id]) => id);
  const late = [];
  for (const id of top.sort((a, b) => cube.rank[dim].get(a) - cube.rank[dim].get(b))) {
    const want = (cube.rank[dim].get(id) % 7) + 1;
    if (taken.has(want)) late.push(id);
    else { taken.add(want); map.set(id, want); }
  }
  for (const id of late) {
    const free = [1, 2, 3, 4, 5, 6, 7].find((s) => !taken.has(s));
    taken.add(free);
    map.set(id, free);
  }
  return (id) => map.get(id) ?? 8;
}

// ---------- calendar ----------

export function startOf(ms, unit) {
  const d = new Date(ms);
  if (unit === "30m") return d.setMinutes(d.getMinutes() < 30 ? 0 : 30, 0, 0);
  if (unit === "hour") return d.setMinutes(0, 0, 0);
  d.setHours(0, 0, 0, 0);
  if (unit === "week") d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  if (unit === "month") d.setDate(1);
  return d.getTime();
}

export function next(ms, unit) {
  const d = new Date(ms);
  if (unit === "30m") return ms + DAY / 48;
  if (unit === "hour") return ms + DAY / 24;
  if (unit === "month") return d.setMonth(d.getMonth() + 1);
  return d.setDate(d.getDate() + (unit === "week" ? 7 : 1));
}

export function buckets(from, to, unit) {
  const out = [];
  for (let b = startOf(from, unit); b < to; b = next(b, unit)) out.push(b);
  return out;
}

/** Index of the bucket holding ms, in a sorted list. */
export function locate(list, ms) {
  let lo = 0, hi = list.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (list[mid] <= ms) lo = mid; else hi = mid - 1;
  }
  return lo;
}

// ---------- text ----------

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumSignificantDigits: 3 });
const brief = new Intl.NumberFormat("en-US", { notation: "compact", maximumSignificantDigits: 2 });
const whole = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const format = {
  cost: (v) => (v > 0 && v < 0.01 ? "<$0.01" : `$${v >= 1000 ? whole.format(v) : cents.format(v)}`),
  brief: (v) => (v >= 1000 ? `$${brief.format(v)}` : `$${whole.format(v)}`),
  tokens: (v) => compact.format(v),
  requests: (v) => whole.format(v),
};
export const percent = (part, all) => {
  const p = all ? (100 * part) / all : 0;
  return p > 0 && p < 1 ? "<1%" : `${Math.round(p)}%`;
};
/** "+18%", "12×" or "new", against the period before. */
export function change(now, was) {
  const ratio = now / was;
  if (!was || ratio >= 100) return "new";
  return ratio >= 10 ? `${Math.round(ratio)}×` : `${ratio < 1 ? "−" : "+"}${Math.round(Math.abs(ratio - 1) * 100)}%`;
}

const dayText = (ms, o = {}) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...o });
const timeText = (ms) => new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

export function bucketText(ms, unit) {
  if (unit === "30m" || unit === "hour") return `${dayText(ms, { weekday: "short" })}, ${timeText(ms)}`;
  if (unit === "day") return dayText(ms, { weekday: "short", year: "numeric" });
  if (unit === "week") return `${dayText(ms)} – ${dayText(next(ms, "week") - 1)}`;
  return new Date(ms).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}

export function tickText(ms, unit) {
  if ((unit === "30m" || unit === "hour") && new Date(ms).getHours() + new Date(ms).getMinutes()) return timeText(ms);
  return unit === "month" ? new Date(ms).toLocaleDateString("en-GB", { month: "short" }) : dayText(ms);
}

export const momentText = (ms) => `${dayText(ms)}, ${timeText(ms)}`;

/** An account is named "Claude: me@example.com". Emails show as their name part. The full value stays in tooltips. */
export const owner = (account) => account.slice(0, account.indexOf(": "));
export const login = (account) => account.slice(account.indexOf(": ") + 2);
export const short = (dim, name) => (dim === "account" ? name.split("@")[0] : name);

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
