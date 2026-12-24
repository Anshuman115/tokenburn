// State lives in the URL hash, so Back undoes a choice and any view can be bookmarked.
import { DAY, LISTS, TOKEN_TYPES, change, decode, esc, format, group, login, momentText, owner, percent, select, short, slots, startOf, sum } from "./data.js";
import { curve, donut, hideTip, hours, levels, ring, showTip, spark, weekdays } from "./charts.js";

const $ = (id) => document.getElementById(id);
const RANGES = { today: "Today", "7d": "7 days", "30d": "30 days", all: "All" };
const MORE_RANGES = { yesterday: "Yesterday", month: "This month" };
const METRICS = { cost: "Cost", tokens: "Tokens" };
const VIEWS = { overview: "Overview", sessions: "Sessions", plans: "Plans" };
const SPLITS = { model: "Models", cli: "Harnesses", repo: "Repos", type: "Token types" };
const FILTERS = [...Object.keys(LISTS), "session", "dow", "hour"];
const DEFAULTS = { range: "30d", metric: "cost", by: "repo", view: "overview", split: "model" };
const FIRST = 11, KEYS = 7;

let cube, state, limits = [], checked = false, prices = {}, readings = [], whole = false, query = "", order = "cost", shown = 25;

// ---------- state ----------

function read() {
  const p = new URLSearchParams(location.hash.slice(1)), s = { ...DEFAULTS, filters: {} };
  for (const k of Object.keys(DEFAULTS)) if (p.has(k)) s[k] = p.get(k);
  const known = { metric: METRICS, by: LISTS, view: VIEWS, split: SPLITS };
  for (const [k, values] of Object.entries(known)) if (!Object.hasOwn(values, s[k])) s[k] = DEFAULTS[k];
  if (!Object.hasOwn({ ...RANGES, ...MORE_RANGES }, s.range) && !/^\d+-\d+$/.test(s.range)) s.range = DEFAULTS.range;
  for (const d of FILTERS) if (p.has(d)) s.filters[d] = p.get(d);
  return s;
}

/** A plan is paid for as a whole, so its view has no parts such as one repo or one hour. */
const forPlans = (filters) => Object.fromEntries(Object.entries(filters).filter(([d]) => d === "provider" || d === "account"));

function go(next) {
  const opened = next.view === "plans" && state.view !== "plans";
  Object.assign(state, next);
  if (state.view === "plans") {
    const kept = forPlans(state.filters);
    if (opened) state.filters = kept;
    else if (Object.keys(kept).length < Object.keys(state.filters).length) state.view = "overview";
  }
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(DEFAULTS)) if (state[k] !== v) p.set(k, state[k]);
  for (const [d, name] of Object.entries(state.filters)) p.set(d, name);
  const hash = `#${p}`;
  if (hash !== (location.hash || "#")) history.pushState(null, "", hash);
  shown = 25;
  render();
}

/** Choose a value, or drop it if it is the one chosen now. */
function toggle(dim, name) {
  const filters = { ...state.filters };
  if (filters[dim] === name) delete filters[dim];
  else filters[dim] = name;
  return filters;
}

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
  const days = (to - from) / DAY;
  return days <= 1.1 ? "30m" : days <= 4 ? "hour" : days <= 120 ? "day" : "week";
}

// ---------- render ----------

const icon = (path) => `<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="${path}"/></svg>`;
const CROSS = "m4.500 4.500 7 7m0-7-7 7";
const segment = (options, current, key) => Object.entries(options).map(([k, label]) =>
  `<button type="button" data-set="${key}" data-value="${k}" aria-pressed="${k === current}">${label}</button>`).join("");
const nameOf = (dim, name) => (dim === "session" ? cube.titles[cube.ids.session.get(name)] ?? "Unknown session" : short(dim, name));

function render() {
  hideTip();
  const { metric, by, filters } = state, [from, to] = range(), { session, ...others } = filters;
  // The list on the left stays as it was while one session is open.
  const listed = select(cube, others, from, to, by), slot = slots(cube, listed, by, metric);
  const rows = by in filters || session ? select(cube, filters, from, to) : listed;
  // A day is 25 hours long when the clocks go back.
  const days = Math.max(1, Math.ceil((to - from) / DAY - 0.05)), shift = days * DAY;
  const before = from - shift >= cube.start ? select(cube, others, from - shift, to - shift, by) : null;
  const view = { cube, rows, listed, before, slot, metric, by, from, to, days };

  $("ranges").innerHTML = segment(RANGES, state.range, "range");
  $("custom").setAttribute("aria-pressed", !(state.range in RANGES));
  $("metrics").innerHTML = segment(METRICS, metric, "metric");
  $("by").value = by;
  list(view);
  heading(view);
  $("overview").hidden = $("sessions").hidden = $("plans").hidden = true;
  if (rows.length) {
    curve($("chart"), { ...view, unit: unitFor(from, to), by: by in filters ? "model" : by, slot: by in filters ? slot(cube.ids[by].get(filters[by])) : 1,
      onRange: (a, z) => go({ range: `${a}-${z}` }) });
  } else {
    $("chart").innerHTML = `<p class="none">Nothing was used here in this time. <button class="link" data-reset>Show everything from the last 30 days</button></p>`;
    if (state.view !== "plans") return;
  }
  $(state.view).hidden = false;
  if (state.view === "plans") return plans(view);
  if (state.view === "sessions") return sessions(view);
  parts(view);
  accounts(view);
  $("times").innerHTML = `<h2>Time of day</h2>${
    hours(cube, "hour" in filters ? select(cube, filters, from, to, "hour") : rows, metric, filters.hour, $("times").clientWidth - 44)}${
    weekdays(cube, "dow" in filters ? select(cube, filters, from, to, "dow") : rows, metric, filters.dow)}`;
  numbers(view);
}

function list({ listed, before, slot, metric, by, from, to }) {
  const all = group(cube, listed, by, metric).filter(([, v]) => v > 0), was = before && new Map(group(cube, before, by, metric));
  const q = query.toLowerCase(), found = all.filter(([id]) => cube.names[by][id].toLowerCase().includes(q));
  const chosen = state.filters[by], visible = whole ? found : all.filter(([id], i) => i < FIRST || cube.names[by][id] === chosen);
  // Accounts sit under their provider, and the provider with the most use comes first.
  const spent = new Map();
  if (by === "account") {
    for (const [id, v] of all) { const o = owner(cube.names.account[id]); spent.set(o, (spent.get(o) ?? 0) + v); }
    visible.sort((a, b) => spent.get(owner(cube.names.account[b[0]])) - spent.get(owner(cube.names.account[a[0]])) || b[1] - a[1]);
  }
  let last;
  const mine = new Map(visible.map(([id]) => [id, []]));
  for (const i of listed) mine.get(cube.col[by][i])?.push(i);
  $("find").hidden = !whole;
  $("items").innerHTML = `<button class="item all" data-all aria-pressed="${!chosen}"><span>All ${LISTS[by].toLowerCase()}</span><b>${format[metric](sum(listed, cube.v[metric]))}</b></button>${
    visible.map(([id, v]) => {
      const name = cube.names[by][id], above = by === "account" && owner(name) !== last ? (last = owner(name)) : "";
      return `${above ? `<div class="owner"><span>${esc(above)}</span><b>${format[metric](spent.get(above))}</b></div>` : ""}<button class="item${by === "account" ? " inside" : ""}" data-dim="${by}" data-name="${esc(name)}" aria-pressed="${name === chosen}" title="${esc(name)}"><span>${esc(by === "account" ? login(name).split("@")[0] : name)}${
        was ? `<small>${change(v, was.get(id))}</small>` : ""}</span>${by === "account" ? "" : spark(cube, mine.get(id), metric, from, to, slot(id))}<b>${format[metric](v)}</b></button>`;
    }).join("")}${whole && !found.length ? `<p class="none">No name contains “${esc(query)}”.</p>` : ""}${
    all.length > FIRST ? `<button class="item more" data-whole>${whole ? "Show less" : `${all.length - FIRST} more`}</button>` : ""}`;
}

function heading({ rows, listed, before, metric, by, from, days }) {
  const { filters } = state, session = filters.session, now = sum(rows, cube.v[metric]);
  const title = session ? nameOf("session", session) : by in filters ? nameOf(by, filters[by]) : `All ${LISTS[by].toLowerCase()}`;
  const chips = Object.entries(filters).filter(([d]) => (session ? d !== "session" : d !== by)).map(([d, name]) =>
    `<button class="chip" data-dim="${d}" data-name="${esc(name)}" aria-label="Remove ${esc(nameOf(d, name))}">${esc(nameOf(d, name))}${icon(CROSS)}</button>`);
  const facts = [];
  if (session && rows.length) {
    const last = rows.at(-1);
    facts.push(cube.names.repo[cube.col.repo[last]], cube.names.cli[cube.col.cli[last]], `last used ${momentText(cube.t[last])}`);
  } else if (by in filters) facts.push(`${percent(now, sum(listed, cube.v[metric]))} of all ${LISTS[by].toLowerCase()}`);
  else if (state.range === "all") facts.push(`since ${new Date(from).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`);
  if (before && !session) {
    const id = cube.ids[by].get(filters[by]), was = sum(by in filters ? before.filter((i) => cube.col[by][i] === id) : before, cube.v[metric]);
    if (was) facts.push(`${change(now, was)} against the ${days === 1 ? "day" : `${days} days`} before`);
  }
  $("title").innerHTML = `<h1 title="${esc(title)}">${esc(title)}</h1>${chips.join("")}${session ? `<button class="chip" data-dim="session" data-name="${esc(session)}">Close session${icon(CROSS)}</button>
    <button class="chip" data-copy="${esc(session)}">${session.includes("/") ? "Copy log path" : "Copy session ID"}</button>` : ""}`;
  $("views").innerHTML = session ? "" : segment(VIEWS, state.view, "view");
  $("total").innerHTML = `<strong>${format[metric](now)}</strong><span>${facts.join(", ")}</span>`;
  const free = metric === "cost" ? rows.filter((i) => !cube.v.cost[i] && cube.v.tokens[i]) : [];
  const names = group(cube, free, "model", "tokens").map(([id]) => cube.names.model[id]).join(", ");
  $("free").innerHTML = free.length ? `<span title="${esc(names)}">${format.tokens(sum(free, cube.v.tokens))} tokens count as $0, because their models are free or have no known price.</span>` : "";
}

/** The ring: who or what the use went to. */
function parts({ rows, metric, by }) {
  const options = Object.fromEntries(Object.entries(SPLITS).filter(([d]) => d !== by));
  const split = state.split in options ? state.split : Object.keys(options)[0];
  let all, slot, name;
  if (split === "type") {
    all = TOKEN_TYPES.map((_, k) => [k, sum(rows, (metric === "cost" ? cube.usd : cube.tok)[k])]).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    slot = (k) => k + 1;
    name = (k) => TOKEN_TYPES[k];
  } else {
    all = group(cube, rows, split, metric).filter(([, v]) => v > 0);
    slot = slots(cube, rows, split, metric);
    name = (id) => cube.names[split][id];
  }
  const total = all.reduce((s, [, v]) => s + v, 0), top = all.slice(0, KEYS), rest = all.slice(KEYS).reduce((s, [, v]) => s + v, 0);
  const shares = [...top.map(([id, v]) => [v / total, slot(id)]), ...(rest > 0 ? [[rest / total, 8]] : [])];
  $("parts").innerHTML = `<select data-split aria-label="What the ring shows">${Object.entries(options).map(([d, label]) =>
    `<option value="${d}"${d === split ? " selected" : ""}>${label}</option>`).join("")}</select>${
    top.length ? `<div class="ring">${donut(shares, 172, 20)}<div><strong>${percent(top[0][1], total)}</strong><span>${esc(short(split, name(top[0][0])))}</span></div></div>
    <div class="keys">${top.map(([id, v]) => {
      const inside = `<i class="s${slot(id)}"></i><span title="${esc(name(id))}">${esc(short(split, name(id)))}</span><b>${format[metric](v)}</b>`;
      return split === "type" ? `<div>${inside}</div>` : `<button data-dim="${split}" data-name="${esc(name(id))}" aria-pressed="${state.filters[split] === name(id)}">${inside}</button>`;
    }).join("")}${rest > 0 ? `<div><i class="s8"></i><span>${all.length - KEYS} more</span><b>${format[metric](rest)}</b></div>` : ""}</div>` : `<p class="none">No known price.</p>`}`;
}

const resetText = ({ resetsAt }) => {
  if (!resetsAt) return "";
  const date = new Date(resetsAt * 1000), away = date - Date.now();
  return `resets ${date.toLocaleString("en-GB", away < DAY ? { hour: "2-digit", minute: "2-digit" }
    : away < 7 * DAY ? { weekday: "short" } : { day: "numeric", month: "short" })}`;
};
const until = (window) => [window.name.toLowerCase(), resetText(window)].filter(Boolean).join(", ");

const ago = (at) => {
  const minutes = Math.round((Date.now() / 1000 - at) / 60);
  return minutes < 60 ? `${minutes}m ago` : minutes < 48 * 60 ? `${Math.floor(minutes / 60)}h ago` : `${Math.floor(minutes / 1440)}d ago`;
};

/** The limits of an account. Logs do not always name it, which is no problem if its provider has only one. */
function limitsOf(account, alone) {
  const known = limits.filter((a) => a.logs === owner(account)), name = login(account);
  return known.find((a) => a.account === name) ?? (alone && known.length === 1 && !name.includes("@") ? known[0] : undefined);
}

function accounts({ rows, metric }) {
  const slot = slots(cube, rows, "account", metric), inside = new Map();
  for (const [id, v] of group(cube, rows, "account", metric)) {
    if (!(v > 0)) continue;
    const name = cube.names.account[id], provider = owner(name);
    if (!inside.has(provider)) inside.set(provider, []);
    inside.get(provider).push({ id, name, v });
  }
  const providers = [...inside].map(([provider, list]) => ({ provider, list, v: list.reduce((s, a) => s + a.v, 0) })).sort((a, b) => b.v - a.v);
  $("accounts").innerHTML = `<h2>Accounts</h2>${providers.slice(0, 4).map(({ provider, list, v }) => {
    const known = list.map((a) => ({ ...a, limits: limitsOf(a.name, list.length === 1) })), plain = list.length === 1 && !known[0].limits && !login(list[0].name).includes("@");
    return `<button class="owner" data-dim="provider" data-name="${esc(provider)}" aria-pressed="${state.filters.provider === provider}"><span>${esc(provider)}</span><b>${format[metric](v)}</b></button>${
      plain ? "" : known.slice(0, 2).map(({ id, name, v, limits }) => {
        const tightest = limits?.windows.filter((w) => w.left !== null).sort((a, b) => a.left - b.left)[0];
        return `<button data-dim="account" data-name="${esc(name)}" aria-pressed="${state.filters.account === name}" title="${esc(limits?.stale ? `${name}. ${limits.problem}` : name)}"${limits?.stale ? ` class="old"` : ""}>${
          tightest ? ring(tightest.left, 30, 4.5, slot(id)) : `<i class="s${slot(id)}"></i>`}<span>${esc(login(name).split("@")[0])}${
          tightest ? `<small${tightest.left < 0.1 ? ` class="low"` : ""}>${percent(tightest.left, 1)} left, ${limits.stale ? `last answer ${ago(limits.fetchedAt)}` : until(tightest)}</small>` : ""}</span><b>${format[metric](v)}</b></button>`;
      }).join("")}${list.length > 2 ? `<button class="link" data-by="account">${list.length - 2} more in ${esc(provider)}</button>` : ""}`;
  }).join("")}${providers.length > 4 ? `<button class="link" data-by="provider">${providers.length - 4} more ${providers.length === 5 ? "provider" : "providers"}</button>` : ""}`;
}

/** Every subscription by the name the logs give its account, with its limits. Two plans on one email share a name. */
function subscriptions(recent) {
  const all = new Map();
  for (const a of limits) {
    const name = `${a.logs ?? a.provider}: ${a.account}`;
    if (!all.has(name)) all.set(name, []);
    all.get(name).push(a);
  }
  const spent = group(cube, recent, "account", "cost").map(([id, v]) => [cube.names.account[id], v]);
  for (const [name] of spent) if (name.includes("@") && !all.has(name)) all.set(name, []);
  return [...all].map(([name, reports]) => {
    // Logs do not always name the account, which is no problem if there is only one.
    const alone = [...all.keys()].filter((other) => owner(other) === owner(name)).length === 1;
    const own = spent.filter(([other]) => other === name || (alone && owner(other) === owner(name) && !login(other).includes("@")));
    return { name, reports, cost: own.reduce((s, [, v]) => s + v, 0) };
  }).sort((a, b) => b.cost - a.cost);
}

/** The readings of one limit as [when, share left]. A limit is full again at its reset, even if nobody looked then. */
function course(report, window, alone) {
  const points = readings.filter((r) => r.provider === report.provider && r.account === report.account && r.window === window.name
    && (alone || r.plan === report.plan)).flatMap((r) => r.points).sort((a, b) => a[0] - b[0]);
  return points.flatMap(([at, left, resetsAt], i) => {
    const renewed = !window.money && resetsAt && left < 1 && resetsAt < (points[i + 1]?.[0] ?? Date.now() / 1000);
    return renewed ? [[at * 1000, left], [resetsAt * 1000, 1]] : [[at * 1000, left]];
  });
}

const times = (ratio) => `${ratio >= 10 ? Math.round(ratio) : ratio.toFixed(1)}×`;
const aMonth = (price) => `${format.cost(price).replace(".00", "")} a month`;

/** What each plan's use would cost at API prices against what it costs, and how its limits went. */
function plans({ rows, metric, from, to }) {
  const typing = document.activeElement?.dataset.price;
  if (typing !== undefined && +document.activeElement.value !== (prices[typing] ?? 0)) return; // Not saved yet, so do not draw over it.
  const month = new Date(startOf(Date.now(), "day")), first = Math.max(cube.start, month.setDate(month.getDate() - 29));
  const period = first > month ? `since ${momentText(first).split(",")[0]}` : "in the last 30 days";
  const { provider, account } = state.filters, slot = slots(cube, rows, "account", metric), charts = [];
  const shown = subscriptions(select(cube, {}, first)).filter(({ name }) => (!provider || owner(name) === provider) && (!account || name === account));
  const paid = shown.filter(({ name }) => prices[name]);
  const [used, price] = [paid.reduce((s, p) => s + p.cost, 0), paid.reduce((s, p) => s + prices[p.name], 0)];

  $("plans").innerHTML = `<h2>Plans</h2>${paid.length > 1 ? `<p class="together">Together ${format.cost(used)} of use ${period}, for ${aMonth(price)}.</p>` : ""}${
    shown.map(({ name, reports, cost }) => {
      const pays = prices[name], label = login(name).split("@")[0] || "API key", windows = reports.flatMap((r) => r.windows.map((w) => ({ r, w })));
      const metered = windows.length > 0 && windows.every(({ w }) => w.money);
      const courses = windows.map(({ r, w }) => (w.left === null ? [] : course(r, w, reports.length === 1)));
      const start = Math.max(from, Math.min(...courses.flatMap((points) => points.slice(0, 1).map(([at]) => at))));
      const drawn = Number.isFinite(start) && start < to;
      const rowsOf = windows.map(({ r, w }, i) => {
        if (drawn && w.left !== null) charts.push({ points: courses[i], from: start, to, name: w.name });
        const facts = r.stale ? `last answer ${ago(r.fetchedAt)}` : resetText(w);
        return `<div${r.stale ? ` class="old" title="${esc(r.problem)}"` : ""}><p><span>${esc(w.name)}${reports.length > 1 ? `, ${esc(r.plan)}` : ""}</span>${facts ? `<small>${facts}</small>` : ""}<b${
          w.left !== null && w.left < 0.1 ? ` class="low"` : ""}>${w.left === null ? esc(w.money) : `${percent(w.left, 1)} left`}</b></p>${drawn && w.left !== null ? "<div data-level></div>" : ""}</div>`;
      }).join("");
      return `<article class="s${slot(cube.ids.account.get(name))}"><div class="worth"><h3 title="${esc(name)}">${esc(label)}</h3><small>${
        esc([owner(name), ...new Set(reports.map((r) => r.plan).filter(Boolean))].join(", "))}</small>${
        cost || pays ? `<p><strong>${pays ? times(cost / pays) : format.cost(cost)}</strong><span>${pays ? `${format.cost(cost)} at API prices ${period}, for ${aMonth(pays)}` : `at API prices ${period}`}</span></p>` : ""}${
        pays || (cost && !metered) ? `<label>You pay $<input type="number" min="0" max="999999" step="any" inputmode="decimal" placeholder="0" data-price="${esc(name)}" value="${pays ?? ""}" aria-label="Dollars a month for ${esc(label)}, ${esc(owner(name))}"> a month</label>` : ""}</div>
        <div class="levels">${rowsOf || `<p class="none">${checked ? "Its limits are not checked. Turn that on in the settings of the menu bar app." : "Checking its limits"}</p>`}${
        drawn ? `<div class="scale"><span>${momentText(start)}</span><span>${momentText(to)}</span></div>` : ""}</div></article>`;
    }).join("") || `<p class="none">${checked ? "No subscription found here." : "Checking limits"}</p>`}`;
  $("plans").querySelectorAll("[data-level]").forEach((el, i) => levels(el, charts[i]));
  if (typing !== undefined) [...$("plans").querySelectorAll("[data-price]")].find((el) => el.dataset.price === typing)?.focus();
}

function numbers({ rows, metric, days }) {
  const count = new Set(rows.map((i) => cube.col.session[i])).size, other = metric === "cost" ? "tokens" : "cost";
  const facts = [[format[other](sum(rows, cube.v[other])), other === "cost" ? "at API prices" : "tokens"], [format.requests(count), count === 1 ? "session" : "sessions"],
    [percent(sum(rows, cube.tok[2]), sum(rows, cube.v.tokens)), "read from cache"], [format.requests(sum(rows, cube.v.requests)), "requests"]];
  if (days > 1) {
    const byDay = new Map();
    for (const i of rows) { const day = startOf(cube.t[i], "day"); byDay.set(day, (byDay.get(day) ?? 0) + cube.v[metric][i]); }
    const [day] = [...byDay].reduce((a, b) => (b[1] > a[1] ? b : a));
    facts.push([new Date(day).toLocaleDateString("en-GB", { day: "numeric", month: "short" }), "busiest day"], [`${byDay.size} of ${days}`, "days used"]);
  }
  $("numbers").innerHTML = facts.map(([value, label]) => `<div><strong>${value}</strong><span>${label}</span></div>`).join("");
}

function sessions({ rows, metric }) {
  const map = new Map();
  for (const i of rows) {
    const id = cube.col.session[i];
    let s = map.get(id);
    if (!s) map.set(id, s = { id, repo: cube.names.repo[cube.col.repo[i]], cli: cube.names.cli[cube.col.cli[i]], v: 0, last: 0 });
    s.v += cube.v[metric][i];
    s.last = Math.max(s.last, cube.t[i]);
  }
  const q = $("q").value.trim().toLowerCase(), key = order === "last" ? "last" : "v";
  const all = [...map.values()].filter((s) => cube.titles[s.id].toLowerCase().includes(q) || s.repo.toLowerCase().includes(q)).sort((a, b) => b[key] - a[key]);
  $("order").innerHTML = [["cost", "Largest"], ["last", "Latest"]].map(([k, label]) => `<button data-order="${k}" aria-pressed="${k === order}">${label}</button>`).join("");
  $("rows").innerHTML = all.length ? `${all.slice(0, shown).map((s) =>
    `<button data-dim="session" data-name="${esc(cube.names.session[s.id])}"><span>${esc(cube.titles[s.id])}<small>${esc(s.repo)}, ${esc(s.cli)}</small></span><time>${momentText(s.last)}</time><b>${format[metric](s.v)}</b></button>`).join("")}${
    all.length > shown ? `<button class="more" data-more>${all.length - shown} more</button>` : ""}` : `<p class="none">No session or repo contains “${esc(q)}”.</p>`;
}

// ---------- events ----------

document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || !cube) return;
  const d = b.dataset;
  if (d.set) go({ [d.set]: d.value });
  else if ("reset" in d) go({ filters: {}, range: DEFAULTS.range });
  else if ("all" in d) { const { [state.by]: _, session, ...filters } = state.filters; go({ filters }); }
  else if ("whole" in d) { whole = !whole; query = $("find").value = ""; render(); if (whole) $("find").focus(); }
  else if (d.by) go({ by: d.by, filters: {} });
  else if (d.order) { order = d.order; render(); }
  else if ("more" in d) { shown += 50; render(); }
  else if (d.copy) navigator.clipboard.writeText(d.copy).then(() => { b.textContent = "Copied"; });
  else if (d.name !== undefined) {
    const filters = toggle(d.dim, d.name);
    if (d.dim !== "session" && b.classList.contains("item")) delete filters.session;
    go({ filters, view: d.dim === "session" ? (filters.session ? "overview" : "sessions") : state.view });
  }
});
document.addEventListener("pointerover", (e) => {
  const dot = e.target.closest("[data-tip]");
  if (dot) { const box = dot.getBoundingClientRect(); showTip(`<span>${dot.dataset.name}</span><strong>${dot.dataset.tip}</strong>`, box.right - 12, box.bottom - 12); }
});
document.addEventListener("pointerout", (e) => { if (e.target.closest("[data-tip]")) hideTip(); });
document.addEventListener("change", (e) => {
  if ("split" in e.target.dataset) go({ split: e.target.value });
  else if ("price" in e.target.dataset && e.target.reportValidity()) {
    ask("/price", { method: "POST", body: JSON.stringify({ account: e.target.dataset.price, price: +e.target.value }) })
      .then((saved) => { prices = saved; render(); }, () => { $("age").textContent = "Could not save. Is tokenburn still running?"; });
  }
});
$("by").onchange = (e) => { whole = false; query = $("find").value = ""; go({ by: e.target.value, filters: {} }); };
$("find").oninput = (e) => { query = e.target.value.trim(); render(); };
$("q").oninput = () => { shown = 25; render(); };

const dateValue = (ms) => { const d = new Date(ms); return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
$("dates").addEventListener("beforetoggle", (e) => {
  if (e.newState !== "open") return;
  if (!cube) return e.preventDefault();
  const [from, to] = range(), box = $("custom").getBoundingClientRect();
  $("dates").style.top = `${box.bottom + 8}px`;
  $("dates").style.right = `${Math.max(8, innerWidth - box.right)}px`;
  $("dates-more").innerHTML = segment(MORE_RANGES, state.range, "range");
  [$("from").value, $("to").value] = [dateValue(from), dateValue(to - 1)];
  $("from").min = $("to").min = dateValue(cube.start);
  $("from").max = $("to").max = dateValue(Date.now());
});
$("dates-more").addEventListener("click", () => $("dates").hidePopover());
$("dates").addEventListener("submit", (e) => {
  e.preventDefault();
  $("dates").hidePopover();
  const [a, z] = [$("from").valueAsDate, $("to").valueAsDate];
  if (!a || !z) return;
  const local = (d, add) => new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + add).getTime();
  go({ range: a <= z ? `${local(a, 0)}-${local(z, 1)}` : `${local(z, 0)}-${local(a, 1)}` });
});

$("theme").onclick = () => {
  const now = document.documentElement.dataset.theme ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  localStorage.theme = document.documentElement.dataset.theme = now === "dark" ? "light" : "dark";
};
addEventListener("popstate", () => { state = read(); if (cube) render(); });
let width = innerWidth;
addEventListener("resize", () => { if (cube && innerWidth !== width) { width = innerWidth; render(); } });

// ---------- loading ----------

function age() {
  if (!cube || $("refresh").disabled) return;
  const minutes = Math.floor((Date.now() - cube.generated) / 60000);
  $("age").textContent = minutes < 1 ? "Up to date" : minutes < 60 ? `${minutes} min old` : `${Math.floor(minutes / 60)} h old`;
}

async function ask(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

async function refresh() {
  $("refresh").disabled = true;
  $("age").textContent = "Reading logs";
  try {
    cube = decode(await ask("/refresh", { method: "POST" }));
    render();
    const unread = Object.entries(cube.problems);
    $("problems").textContent = unread.length ? `Some logs could not be read, so their use is missing: ${unread.map(([cli, count]) => `${cli} (${count})`).join(", ")}.` : "";
    $("refresh").disabled = false;
    age();
  } catch {
    $("refresh").disabled = false;
    $("age").textContent = "Could not refresh. Is tokenburn still running?";
  }
}

/** Limits come from the providers, which can be slow or off, so the page never waits for them. */
const askPlans = () => ask("/plans.json").then((p) => { prices = p.prices; readings = p.history; if (cube) render(); }, () => {});
const askLimits = () => ask("/status.json").then((s) => { limits = s.accounts; }, () => {}).then(() => { checked = true; return askPlans(); });

$("refresh").onclick = () => { refresh(); askLimits(); };
setInterval(age, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && cube && Date.now() - cube.generated > 5 * 60000 && !$("refresh").disabled) $("refresh").click();
});

if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme;
state = read();
$("by").innerHTML = Object.entries(LISTS).map(([d, label]) => `<option value="${d}">${label}</option>`).join("");
askPlans();
askLimits();
ask("/usage.json").then((raw) => { cube = decode(raw); render(); refresh(); }, () => { $("age").textContent = "No data. Is tokenburn still running?"; });
