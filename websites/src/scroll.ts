export const clamp = (value: number, low = 0, high = 1) => Math.min(high, Math.max(low, value));
export const mix = (from: number, to: number, share: number) => from + (to - from) * share;
/** 0 before `start`, 1 after `end`, eased in between. */
export const ease = (at: number, start: number, end: number) => {
  const x = clamp((at - start) / (end - start));
  return x * x * x * (x * (x * 6 - 15) + 10);
};

export type Size = {width: number; height: number; tall: boolean};
export type Scene = {
  /** Height of the pinned section, in screens. */
  screens: number;
  /** Moments to show, without movement between them, when the visitor asked for less motion. */
  stills: number[];
  build: (root: HTMLElement) => (at: number, size: Size) => void;
};

export const parts = (root: HTMLElement, name: string) => [...root.querySelectorAll<HTMLElement>(`[data-part="${name}"]`)];
export const part = (root: HTMLElement, name: string) => parts(root, name)[0];
export const show = (element: HTMLElement, opacity: number) => {
  element.style.opacity = opacity.toFixed(3);
  element.style.visibility = opacity < 0.005 ? 'hidden' : 'visible';
};

/** Plays each scene by how far its section has been scrolled. The follow is slightly soft, so a mouse wheel does not step. */
export function play(scenes: Record<string, Scene>, progress: (share: number) => void) {
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  const running = Object.entries(scenes).map(([id, scene]) => {
    const root = document.getElementById(id)!;
    return {root, scene, draw: scene.build(root), top: 0, at: -1};
  });
  const size: Size = {width: 0, height: 0, tall: false};
  let frame = 0, last = 0, stale = true;

  const measure = () => {
    size.width = document.documentElement.clientWidth;
    size.height = running[0].root.querySelector('.pin')!.clientHeight;
    size.tall = size.width < size.height * 0.95;
    for (const it of running) it.top = it.root.getBoundingClientRect().top + scrollY;
    stale = true;
    wake();
  };
  const tick = (now: number) => {
    frame = 0;
    const follow = 1 - Math.exp(-Math.min(now - last, 50) / 75);
    last = now;
    let moving = false;
    for (const it of running) {
      const end = it.scene.screens - 1;
      const raw = clamp((scrollY - it.top) / size.height, 0, end);
      const want = calm.matches ? it.scene.stills.reduce((best, still) => Math.abs(still - raw) < Math.abs(best - raw) ? still : best) : raw;
      const far = it.at < 0 || calm.matches || Math.abs(want - it.at) > 1.5;
      const at = far || Math.abs(want - it.at) < 0.0004 ? want : mix(it.at, want, follow);
      if (at !== it.at || stale) it.draw(at, size);
      moving ||= at !== want;
      it.at = at;
    }
    stale = false;
    progress(clamp(scrollY / (document.documentElement.scrollHeight - innerHeight)));
    if (moving) wake();
  };
  const wake = () => { if (!frame) { if (performance.now() - last > 100) last = performance.now() - 16; frame = requestAnimationFrame(tick); } };

  measure();
  const resized = new ResizeObserver(measure);
  resized.observe(document.body);
  addEventListener('resize', measure);
  addEventListener('scroll', wake, {passive: true});
  calm.addEventListener('change', wake);
  return () => {
    cancelAnimationFrame(frame);
    resized.disconnect();
    removeEventListener('resize', measure);
    removeEventListener('scroll', wake);
    calm.removeEventListener('change', wake);
  };
}
