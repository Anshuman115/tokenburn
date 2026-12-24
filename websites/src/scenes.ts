import {type Scene, clamp, ease, mix, part, parts, show} from './scroll';
import {type Box, CHART, line as curveLine, read} from './curve';
import {VIEWS, type View, lines, money, piles} from './sample';

const BAR = 56;

/** Where each panel sits in the dashboard picture, as shares of its width and height. */
const PANELS = [
  {x: 0.0215, y: 0.0815, w: 0.2245, h: 0.576, side: -1},
  {x: 0.2605, y: 0.4305, w: 0.2285, h: 0.4875, side: 1},
  {x: 0.505, y: 0.4305, w: 0.2285, h: 0.4875, side: -1},
];
const PICTURE_RATIO = 1.5, PICTURE_SCALE = 2;

const dashboard: Scene = {
  screens: 6.6,
  stills: [0, 1.1, 2.2, 3.3, 4.4, 5.5],
  build(root) {
    const hero = part(root, 'hero'), picture = part(root, 'picture'), dim = part(root, 'dim'), glow = part(root, 'glow'), notes = parts(root, 'note'), whole = part(root, 'whole');
    const chart = part(root, 'chart'), [stroke, area] = [...chart.querySelectorAll('path')], [shown] = chart.querySelectorAll('rect');
    const mark = part(root, 'mark'), reading = part(root, 'reading'), amount = part(root, 'amount'), when = part(root, 'when');
    let big: Box = CHART, box: Box = CHART, drawn = 0, pointed = -1, width = 0, started = false, open = false;

    const point = () => {
      const share = pointed < 0 ? drawn : pointed, now = read(box, share);
      shown.setAttribute('width', String(read(box, drawn).x));
      mark.style.transform = `translate3d(${now.x}px, ${now.y}px, 0)`;
      mark.style.setProperty('--drop', `${box.bottom - now.y}px`);
      amount.textContent = pointed < 0 ? now.total : now.day;
      when.textContent = pointed < 0 ? (drawn < 1 ? now.date : 'in 30 days') : now.date;
      reading.style.transform = `translate3d(${clamp(now.x - reading.offsetWidth / 2, big.left + 20, width - 20 - reading.offsetWidth)}px, ${now.y - 22}px, 0) translateY(-100%)`;
    };
    const drawIn = () => {
      const from = performance.now();
      const step = (now: number) => {
        drawn = ease(now, from, from + 2600);
        point();
        if (drawn < 1 && root.isConnected) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    };
    const pin = root.querySelector<HTMLElement>('.pin')!;
    pin.addEventListener('pointermove', (event) => {
      if (!open || drawn < 1) return;
      const below = event.clientY - pin.getBoundingClientRect().top > big.top - 60;
      pointed = below ? clamp((event.clientX - big.left) / (big.right - big.left)) : -1;
      point();
    });
    pin.addEventListener('pointerleave', () => { if (pointed >= 0) { pointed = -1; point(); } });

    return (at, {width: W, height: H, tall}) => {
      const rise = ease(at, 0, 0.95), room = H - BAR;
      const w = tall ? W * 0.94 : Math.min(W * 0.86, room * 0.8 * PICTURE_RATIO), h = w / PICTURE_RATIO;
      width = W;
      big = {left: 0, right: W - (tall ? 24 : Math.max(40, W * 0.055)), top: tall ? Math.max(H * 0.64, 505) : Math.max(H * 0.5, 372), bottom: H - 50};
      const start = (big.right - big.left) / ((CHART.right - CHART.left) * w);
      let x = mix(big.left - W / 2 - (CHART.left - 0.5) * w * start, 0, rise);
      let y = mix(big.bottom - H / 2 - (CHART.bottom - 0.5) * h * start, BAR / 2 + (tall ? 0 : room * 0.045), rise);
      let scale = mix(start, 1, rise);

      if (at < 1.05) {
        const edge = (share: number, middle: number, moved: number, long: number) => middle + moved + (share - 0.5) * long * scale;
        const land = ease(at, 0, 0.52);
        box = {
          left: mix(big.left, edge(CHART.left, W / 2, x, w), land), right: mix(big.right, edge(CHART.right, W / 2, x, w), land),
          top: mix(big.top, edge(CHART.top, H / 2, y, h), land), bottom: mix(big.bottom, edge(CHART.bottom, H / 2, y, h), land),
        };
        const d = curveLine(box);
        stroke.setAttribute('d', d);
        area.setAttribute('d', `${d}V${box.bottom}H${box.left}Z`);
        chart.style.setProperty('--thick', String(mix(tall ? 2.5 : 3.5, 1.6, land)));
        open = at < 0.2;
        if (!open) pointed = -1;
        if (!started) {
          started = true;
          if (open && !matchMedia('(prefers-reduced-motion: reduce)').matches) drawIn();
          else drawn = 1;
        }
        point();
      }
      show(chart, 1 - ease(at, 0.8, 0.96));
      show(mark, 1 - ease(at, 0.05, 0.3));
      show(reading, 1 - ease(at, 0.05, 0.3));
      show(picture, ease(at, 0.46, 0.82));

      let lit = 0, hole = {x: 0, y: 0, w: W, h: H};
      const stops = PANELS.map((panel) => {
        const s = Math.min(room * (tall ? 0.52 : 0.74) / (panel.h * h), W * (tall ? 0.86 : 0.42) / (panel.w * w));
        const cx = tall ? 0 : panel.side * W * 0.215, cy = BAR / 2 - (tall ? room * 0.15 : 0);
        return {s, x: cx - (panel.x + panel.w / 2 - 0.5) * w * s, y: cy - (panel.y + panel.h / 2 - 0.5) * h * s, panel};
      });
      stops.forEach((stop, i) => {
        const go = ease(at, 1.35 + i * 1.1, 2.0 + i * 1.1);
        x = mix(x, stop.x, go);
        y = mix(y, stop.y, go);
        scale = Math.exp(mix(Math.log(scale), Math.log(stop.s), go));
        const near = i ? stops[i - 1].panel : stop.panel, to = stop.panel;
        if (go > 0 || !i) hole = {x: mix(near.x, to.x, go), y: mix(near.y, to.y, go), w: mix(near.w, to.w, go), h: mix(near.h, to.h, go)};
        if (!i) lit = go;
        show(notes[i], ease(at, 1.75 + i * 1.1, 2.05 + i * 1.1) * (1 - ease(at, 2.4 + i * 1.1, 2.65 + i * 1.1)));
      });
      const back = ease(at, 4.6, 5.35);
      x = mix(x, 0, back);
      y = mix(y, BAR / 2 + room * 0.045, back);
      scale = Math.exp(mix(Math.log(scale), 0, back));
      lit *= 1 - ease(at, 4.6, 5.0);

      picture.style.width = `${w * PICTURE_SCALE}px`;
      picture.style.transform = `translate(-50%, -50%) translate3d(${x}px, ${y}px, 0) scale(${scale / PICTURE_SCALE})`;
      show(hero, 1 - ease(at, 0.08, 0.42));
      hero.style.transform = `translate3d(0, ${-rise * H * 0.3}px, 0)`;
      glow.style.opacity = String(mix(0.55, 1, rise) * (1 - ease(at, 4.9, 5.5)));
      show(whole, tall ? 0 : ease(at, 0.75, 1) * (1 - ease(at, 1.35, 1.55)));

      show(dim, lit);
      if (lit > 0) {
        const left = W / 2 + x + (hole.x - 0.5) * w * scale, top = H / 2 + y + (hole.y - 0.5) * h * scale;
        const wide = hole.w * w * scale, high = hole.h * h * scale, r = 0.0105 * w * scale;
        dim.style.clipPath = `path(evenodd, "M0 0H${W}V${H}H0Z M${left + r} ${top}h${wide - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${high - 2 * r}a${r} ${r} 0 0 1 ${-r} ${r}h${2 * r - wide}a${r} ${r} 0 0 1 ${-r} ${-r}v${2 * r - high}a${r} ${r} 0 0 1 ${r} ${-r}z")`;
      }
    };
  },
};

const REEL_END = 3.1, FALL_END = 4.1, STEP = 1.15;
export const VIEW_AT: Record<View, number> = {repo: FALL_END + 0.15, model: FALL_END + 0.15 + STEP, account: FALL_END + 0.15 + STEP * 2};
const running = lines.reduce<number[]>((sums, line) => [...sums, (sums.at(-1) ?? 0) + line.cost], []);
const tallest = Math.max(...VIEWS.flatMap((view) => piles[view].map((pile) => pile.cost)));

const day: Scene = {
  screens: VIEW_AT.account + 1.5,
  stills: [0, 0.8, 1.6, 2.4, VIEW_AT.repo, VIEW_AT.model, VIEW_AT.account],
  build(root) {
    const reel = part(root, 'reel'), rows = parts(root, 'row'), sum = part(root, 'sum'), sorted = part(root, 'sorted');
    const titles = parts(root, 'title'), picks = parts(root, 'pick'), blocks = parts(root, 'block');
    const labels = Object.fromEntries(VIEWS.map((view) => [view, parts(root, `label-${view}`)])) as Record<View, HTMLElement[]>;
    return (at, {width: W, height: H, tall}) => {
      const place = clamp(at / (REEL_END - 0.25)) * (lines.length - 1), leave = ease(at, REEL_END - 0.05, REEL_END + 0.4);
      const radius = H * (tall ? 0.34 : 0.42);
      show(reel, 1 - leave);
      if (leave < 1) {
        rows.forEach((row, i) => {
          const turn = (i - place) * 0.235, near = Math.abs(turn) < 1.35;
          row.style.visibility = near ? 'visible' : 'hidden';
          if (!near) return;
          row.style.transform = `translate3d(0, ${Math.sin(turn) * radius}px, ${(Math.cos(turn) - 1) * radius}px) rotateX(${-turn}rad)`;
          row.style.opacity = (0.09 + 0.91 * Math.exp(-((i - place) ** 2) * 1.6)).toFixed(3);
        });
        const whole = Math.floor(place);
        sum.textContent = money(running[whole] + (running[whole + 1] - running[whole] || 0) * (place - whole));
      }

      const change = [ease(at, VIEW_AT.model - 0.75, VIEW_AT.model - 0.1), ease(at, VIEW_AT.account - 0.75, VIEW_AT.account - 0.1)];
      const arrived = ease(at, REEL_END + 0.35, REEL_END + 0.7);
      const named = ease(at, REEL_END + 0.75, REEL_END + 1);
      show(sorted, arrived);
      if (at < REEL_END - 0.1) { blocks.forEach((block) => { block.style.visibility = 'hidden'; }); VIEWS.forEach((view) => labels[view].forEach((label) => show(label, 0))); return; }

      const edge = tall ? 20 : Math.max(32, W * 0.055), span = Math.min(W - edge * 2, 1500), left = (W - span) / 2, gap = tall ? 8 : 18;
      const column = (span - gap * 3) / 4, floor = H - (tall ? 28 : 40), high = H - BAR - (tall ? 250 : 236), unit = (high - 40) / tallest;
      const spots = VIEWS.map((view) => {
        const spot: {x: number; y: number}[] = [];
        piles[view].forEach((pile, c) => {
          let y = floor;
          for (const line of pile.lines) {
            y -= Math.max(3, lines[line].cost * unit);
            spot[line] = {x: left + c * (column + gap), y};
          }
          const label = labels[view][c], on = view === 'repo' ? named * (1 - ease(change[0], 0, 0.35)) : view === 'model' ? ease(change[0], 0.65, 1) * (1 - ease(change[1], 0, 0.35)) : ease(change[1], 0.65, 1);
          show(label, on);
          label.style.width = `${column}px`;
          label.style.transform = `translate3d(${left + c * (column + gap)}px, ${y - 12}px, 0) translateY(-100%)`;
        });
        return spot;
      });
      blocks.forEach((block, i) => {
        const late = (i * 7 % 30) / 30, fall = ease(at, REEL_END + late * 0.4, REEL_END + 0.55 + late * 0.4);
        const first = ease(change[0], late * 0.3, 0.7 + late * 0.3), second = ease(change[1], late * 0.3, 0.7 + late * 0.3);
        const x = mix(mix(spots[0][i].x, spots[1][i].x, first), spots[2][i].x, second);
        const y = mix(mix(spots[0][i].y, spots[1][i].y, first), spots[2][i].y, second);
        const lift = (Math.sin(first * Math.PI) + Math.sin(second * Math.PI)) * -H * 0.05 * (0.4 + late);
        const tallness = Math.max(3, lines[i].cost * unit) - 2;
        block.style.visibility = fall > 0 ? 'visible' : 'hidden';
        block.style.width = `${column}px`;
        block.style.height = `${tallness}px`;
        block.classList.toggle('quiet', tallness < 26 || column < 120);
        block.style.transform = `translate3d(${x}px, ${y + lift - (1 - fall) * (H * 0.9 + late * 200)}px, 0)`;
      });
      const now = change[1] > 0.5 ? 2 : change[0] > 0.5 ? 1 : 0;
      titles.forEach((title, i) => { title.classList.toggle('on', i === now); });
      picks.forEach((pick, i) => { pick.setAttribute('aria-pressed', String(i === now)); });
    };
  },
};

export const LIMITS = [
  {name: 'Claude, work', limit: '5 hours', from: 74, to: 12},
  {name: 'Claude, home', limit: 'Week', from: 91, to: 67},
  {name: 'Codex', limit: 'Week', from: 80, to: 46},
];

const limits: Scene = {
  screens: 4.4,
  stills: [0, 1.2, 3.2],
  build(root) {
    const strip = part(root, 'strip'), before = part(root, 'before'), after = part(root, 'after'), notice = part(root, 'notice');
    const tubes = parts(root, 'tube'), fills = parts(root, 'fill'), labels = parts(root, 'limit'), shares = parts(root, 'share'), seat = part(root, 'seat');
    return (at, {width: W, height: H, tall}) => {
      const grow = ease(at, 0.15, 1.15), drain = clamp((at - 1.1) / 1.9);
      const small = {w: 5, h: 17, gap: 3}, box = seat.getBoundingClientRect(), pin = root.querySelector('.pin')!.getBoundingClientRect();
      const base = H * (tall ? 0.95 : 0.92);
      const big = {w: tall ? W * 0.21 : Math.min(W * 0.085, 132), h: tall ? Math.min(H * 0.33, base - 464) : Math.min(H * 0.52, base - 275), gap: tall ? W * 0.105 : W * 0.062};
      const right = tall ? W * 0.08 : W * 0.93 - big.w * 3 - big.gap * 2;
      show(strip, 1 - ease(at, 0.25, 0.7));
      show(before, 1 - ease(at, 0.05, 0.45));
      show(after, ease(at, 0.55, 0.95));
      LIMITS.forEach((limit, i) => {
        const w = mix(small.w, big.w, grow), h = mix(small.h, big.h, grow), left = Math.round(mix(limit.from, limit.to, drain));
        const x = mix(box.left - pin.left + i * (small.w + small.gap), right + i * (big.w + big.gap), grow), y = mix(box.top - pin.top + (box.height - small.h) / 2, base - big.h, grow);
        tubes[i].style.cssText = `width:${w}px;height:${h}px;border-radius:${Math.min(w / 2, mix(2.5, 26, grow))}px;transform:translate3d(${x}px, ${y}px, 0)`;
        fills[i].style.transform = `translate3d(0, ${100 - mix(limit.from, limit.to, drain)}%, 0)`;
        tubes[i].dataset.state = left <= 20 ? 'low' : left <= 50 ? 'half' : 'fine';
        labels[i].style.transform = `translate3d(${right + i * (big.w + big.gap) + big.w / 2}px, ${base - big.h - 20}px, 0) translate(-50%, -100%)`;
        show(labels[i], ease(at, 0.9, 1.15));
        shares[i].textContent = `${left}%`;
      });
      const told = ease(at, 2.55, 2.85);
      show(notice, told);
      notice.style.transform = `translate3d(${(1 - told) * 60}px, 0, 0)`;
    };
  },
};

export const SCENES = {dashboard, day, limits};
