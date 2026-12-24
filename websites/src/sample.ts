// A made-up day. Every total on the page is added up from these lines.
const LINES: [prompt: string, cost: number, repo: string, model: string, account: string][] = [
  ['fix the login bug', 0.34, 'storefront', 'opus', 'work'],
  ['it is still broken', 0.58, 'storefront', 'opus', 'work'],
  ['use 12 subagents', 9.72, 'storefront', 'opus', 'work'],
  ['fix the tests', 1.46, 'atlas-api', 'gpt', 'codex'],
  ['no, the OTHER tests', 1.88, 'atlas-api', 'gpt', 'codex'],
  ['why is it slower now', 2.15, 'atlas-api', 'opus', 'work'],
  ['undo that', 0.41, 'atlas-api', 'opus', 'work'],
  ['redo that', 0.43, 'atlas-api', 'opus', 'work'],
  ['ultrathink', 7.90, 'ledger', 'opus', 'work'],
  ['rewrite it in Rust', 11.38, 'ledger', 'opus', 'home'],
  ['actually, go back', 0.97, 'ledger', 'opus', 'home'],
  ['explain this file', 0.22, 'ledger', 'sonnet', 'home'],
  ['who wrote this', 0.09, 'ledger', 'sonnet', 'home'],
  ['make it pop', 1.64, 'storefront', 'sonnet', 'home'],
  ['less pop', 1.12, 'storefront', 'sonnet', 'home'],
  ['center the div', 0.76, 'storefront', 'sonnet', 'home'],
  ['one more refactor', 4.83, 'atlas-api', 'gpt', 'codex'],
  ['keep going', 3.27, 'atlas-api', 'gpt', 'codex'],
  ['keep going', 3.94, 'atlas-api', 'gpt', 'codex'],
  ['KEEP GOING', 5.61, 'atlas-api', 'gpt', 'codex'],
  ['summarize the diff', 0.31, 'weather-kit', 'sonnet', 'home'],
  ['read the whole repo', 6.44, 'weather-kit', 'opus', 'home'],
  ['are you sure?', 0.18, 'weather-kit', 'sonnet', 'home'],
  ['are you REALLY sure?', 0.19, 'weather-kit', 'sonnet', 'home'],
  ['add dark mode', 2.36, 'weather-kit', 'gpt', 'codex'],
  ['remove dark mode', 1.05, 'weather-kit', 'gpt', 'codex'],
  ['write the README', 0.48, 'ledger', 'sonnet', 'work'],
  ['shorter', 0.16, 'ledger', 'sonnet', 'work'],
  ['ship it', 0.52, 'ledger', 'gpt', 'codex'],
  ['revert ship it', 0.67, 'ledger', 'gpt', 'codex'],
];
const MODELS: Record<string, string> = {opus: 'claude-opus-5-5', sonnet: 'claude-sonnet-5-5', gpt: 'gpt-6.3-astra'};
const ACCOUNTS: Record<string, string> = {work: 'Claude, work', home: 'Claude, home', codex: 'Codex'};

export const lines = LINES.map(([prompt, cost, repo, model, account]) => ({prompt, cost, repo, model: MODELS[model], account: ACCOUNTS[account]}));
export const total = lines.reduce((sum, line) => sum + line.cost, 0);
export const money = (dollars: number) => `$${dollars.toFixed(2)}`;

export const VIEWS = ['repo', 'model', 'account'] as const;
export type View = (typeof VIEWS)[number];
export type Pile = {name: string; cost: number; lines: number[]};

/** The same lines in piles, the most expensive pile first and the most expensive line at its top. */
export const piles = Object.fromEntries(VIEWS.map((view) => {
  const byName = new Map<string, Pile>();
  lines.forEach((line, i) => {
    const pile = byName.get(line[view]) ?? {name: line[view], cost: 0, lines: []};
    pile.cost += line.cost;
    pile.lines.push(i);
    byName.set(line[view], pile);
  });
  const sorted = [...byName.values()].sort((a, b) => b.cost - a.cost);
  for (const pile of sorted) pile.lines.sort((a, b) => lines[b].cost - lines[a].cost);
  return [view, sorted];
})) as Record<View, Pile[]>;
