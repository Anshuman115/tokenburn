/** The 30 days drawn in the dashboard picture, read off its curve. They add up to the $1,626 it shows. */
const DAYS = [62.45, 74.83, 71.83, 62.15, 38.7, 54.37, 70.04, 20.14, 42.59, 60.46, 40.8, 13.35, 77.22, 48.28, 48.48, 67.84, 14.75, 30.22, 21.44, 44.89, 47.28, 63.25, 75.23, 58.46, 71.24, 62.85, 60.66, 83.61, 55.47, 83.11];
const LAST = DAYS.length - 1, PEAK = Math.max(...DAYS);
/** The curve's box in that picture, as shares of its width and height. */
export const CHART = {left: 0.25972, right: 0.97755, top: 0.23958, bottom: 0.38542};
export type Box = typeof CHART;

const slopes = DAYS.slice(1).map((day, i) => day - DAYS[i]);
const tangents = DAYS.map((_, i) => {
  const a = slopes[i - 1] ?? slopes[i], b = slopes[i] ?? slopes[i - 1];
  return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
});
const sums = DAYS.reduce<number[]>((all, day) => [...all, all.at(-1)! + day], [0]);
const dates = DAYS.map((_, i) => new Date(Date.UTC(2026, 10, 25 + i)).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', timeZone: 'UTC'}));
const dollars = (amount: number) => `$${Math.round(amount).toLocaleString('en-US')}`;

const across = (box: Box, day: number) => box.left + (day / LAST) * (box.right - box.left);
const up = (box: Box, cost: number) => box.bottom - (cost / PEAK) * (box.bottom - box.top);

/** The same smooth line the app draws, stretched to fit a box. */
export const line = (box: Box) => DAYS.map((day, i) => {
  if (!i) return `M${across(box, 0)} ${up(box, day)}`;
  return `C${across(box, i - 2 / 3)} ${up(box, DAYS[i - 1] + tangents[i - 1] / 3)} ${across(box, i - 1 / 3)} ${up(box, day - tangents[i] / 3)} ${across(box, i)} ${up(box, day)}`;
}).join('');

const spent = (at: number) => {
  const days = (at / LAST) * DAYS.length, whole = Math.min(LAST, Math.floor(days));
  return sums[whole] + (days - whole) * DAYS[whole];
};

/** What the line shows at a share of its width. */
export function read(box: Box, share: number) {
  const at = share * LAST, i = Math.min(LAST - 1, Math.floor(at)), t = at - i, near = Math.round(at);
  const from = DAYS[i], to = DAYS[i + 1], u = 1 - t;
  const cost = u ** 3 * from + 3 * u * u * t * (from + tangents[i] / 3) + 3 * u * t * t * (to - tangents[i + 1] / 3) + t ** 3 * to;
  return {x: across(box, at), y: up(box, cost), day: dollars(DAYS[near]), date: dates[near], total: dollars(spent(at))};
}
