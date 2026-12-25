/* What moves without end: the ring and the dots while something runs, the shimmer of 正在思考, the floating figure. Every step of
   it is a frame of the whole window, and the window is drawn by the processor (desktop/app.make_app). Left to run by themselves,
   60 times a second, they took half a core of a laptop and three and a half of a TV box's four, even with nobody there
   (2026-12-22). So one clock moves them all together: about 15 small steps a second, fewer where a frame takes long, few while
   another window is in front; and what moves only for the look of it stands still when nobody is there. */
const STEP_MS = 66;
const CALM_MS = 250;
const SLOWEST_MS = 500;
const QUIET_MS = 20000;
const ONLY_LOOKS = new Set(['float']);

const endless = (a) => a.effect && a.effect.getComputedTiming().iterations === Infinity;

export function watchMotion(quiet = QUIET_MS) {
  const moving = new Set();
  let clock = 0;
  let turns = 0;
  let frame = 16; // how long this computer needs for one, in ms
  let touched = performance.now();

  const inFront = () => document.hasFocus();
  const somebody = () => inFront() && performance.now() - touched < quiet;
  const pace = () => Math.min(SLOWEST_MS, Math.max(inFront() ? STEP_MS : CALM_MS, 4 * frame));

  const measure = () => {
    const from = performance.now();
    requestAnimationFrame(() => requestAnimationFrame(() => { frame += ((performance.now() - from) / 2 - frame) / 2; }));
  };

  const turn = () => {
    clock = 0;
    let moved = false;
    if (!document.hidden) {
      const looked = somebody();
      moving.forEach((a) => {
        if (a.playState === 'idle' || !a.effect.target.isConnected) { moving.delete(a); return; }
        if (!looked && ONLY_LOOKS.has(a.animationName)) return;
        a.currentTime += STEP_MS;
        moved = true;
      });
      if (moved && (turns++ % 20 === 0 || 4 * frame > STEP_MS)) measure(); // while it goes slowly, see at every step whether that is over
    }
    if (moved || (moving.size && document.hidden)) clock = setTimeout(turn, pace());
  };
  const go = () => { if (!clock && moving.size) turn(); };

  document.addEventListener('animationstart', () => {
    document.getAnimations().forEach((a) => {
      if (moving.has(a) || !endless(a)) return;
      a.pause();
      moving.add(a);
    });
    go();
  });
  const touch = () => { touched = performance.now(); go(); };
  ['pointermove', 'pointerdown', 'keydown', 'wheel', 'focus'].forEach((e) => window.addEventListener(e, touch, { passive: true }));
  return { moving, pace, frame: () => frame };
}
