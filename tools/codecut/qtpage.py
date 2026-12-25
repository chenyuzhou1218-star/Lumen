"""A web page as a moving picture with the browser engine inside Qt, for a computer without Playwright: the few things codecut.py asks of a page, answered by pageshot.py."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time

from pageshot import Page

# Time stands still in the page and is moved on by hand: timers, intervals, animation frames, Date and performance.now all follow it.
CLOCK = '''(() => {
  const start = Date.now(), Real = Date, jobs = new Map(); let now = 0, id = 1;
  window.Date = class extends Real { constructor(...a) { if (a.length) super(...a); else super(start + now); } static now() { return start + now; } };
  performance.now = () => now;
  const add = (fn, ms, every, args, frame) => { jobs.set(id, {at: now + Math.max(0, Number(ms) || 0), fn, every, args, frame}); return id++; };
  window.setTimeout = (fn, ms, ...a) => add(fn, ms, 0, a);
  window.setInterval = (fn, ms, ...a) => add(fn, ms, Math.max(1, Number(ms) || 0), a);
  window.requestAnimationFrame = (fn) => add(fn, 16, 0, [], true);
  window.clearTimeout = window.clearInterval = window.cancelAnimationFrame = (i) => { jobs.delete(i); };
  window.__run = (ms) => {
    const end = now + ms;
    for (let n = 0; n < 50000; n++) {
      let best = null, key = 0;
      for (const [k, j] of jobs) if (j.at <= end && (!best || j.at < best.at)) { best = j; key = k; }
      if (!best) break;
      now = Math.max(now, best.at);
      if (best.every) best.at = now + best.every; else jobs.delete(key);
      if (typeof best.fn === 'function') best.fn(...(best.frame ? [now] : best.args));
    }
    now = end;
  };
  return 1;
})()'''


class Clock:
    def __init__(self, page: 'QtPage'):
        self.page = page

    def freeze(self) -> None:
        self.page.page.evaluate(CLOCK)

    def run_for(self, ms: float) -> None:
        self.page.page.evaluate(f'(window.__run({float(ms)}), 1)')


class QtPage:
    def __init__(self, width: int, height: int):
        self.page = Page(width, height)
        self.clock = Clock(self)
        self.file = Path(tempfile.mkdtemp(prefix='codecut-page-')) / 'frame.png'

    def close(self) -> None:
        self.page.close()
        self.file.unlink(missing_ok=True)
        self.file.parent.rmdir()

    @property
    def errors(self) -> list:
        return self.page.errors

    def evaluate(self, function: str, argument=None):
        """An async function is waited for; its mistake is raised here."""
        self.page.evaluate(f'(window.__said = null, Promise.resolve(({function})({json.dumps(argument)})).then((v) => {{ window.__said = {{v: v === undefined ? null : v}}; }}, (e) => {{ window.__said = {{e: String(e)}}; }}), 1)')
        end = time.monotonic() + 40
        while time.monotonic() < end:
            said = self.page.evaluate('window.__said')
            if said:
                if 'e' in said:
                    raise RuntimeError(said['e'])
                return said['v']
            time.sleep(.004)
        raise RuntimeError('the page did not answer')

    def screenshot(self, **_options) -> bytes:
        self.page.screenshot(self.file)
        return self.file.read_bytes()
