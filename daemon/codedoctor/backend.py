"""Run the service (Daemon) on its own asyncio thread inside a desktop process.

The window calls commands through `run` (executed on the service loop, so agent
wake-ups are immediate) and reads the database directly (it is thread-safe).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading

from codedoctor.agents.daemon import Daemon


class Backend:
    def __init__(self, cfg, poll_s: float = 1.0):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="codedoctor-service", daemon=True).start()
        self.daemon: Daemon = self._call(self._start(cfg, poll_s), timeout=120)

    async def _start(self, cfg, poll_s: float) -> Daemon:
        d = Daemon(cfg, poll_s=poll_s)
        try:
            await d.start()
        except BaseException:
            await d.s.aclose()
            raise
        return d

    def _call(self, coro, timeout: float = 30):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    RUN_WAIT_S = 30  # how long the window waits for a command before it says so

    def run(self, fn, *args, **kw):
        """A timeout can discard a pending command. An already running command returns its actual result."""
        future = concurrent.futures.Future()

        def wrapper():
            if not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(fn(*args, **kw))
            except BaseException as error:
                future.set_exception(error)

        self.loop.call_soon_threadsafe(wrapper)
        try:
            return future.result(self.RUN_WAIT_S)
        except concurrent.futures.TimeoutError:
            if future.cancel():
                raise TimeoutError(f"the service did not start the command within {self.RUN_WAIT_S} s") from None
        # It started: its own result counts, not a "failed" said too early (ChatGPT, 2026-12-07). But the window waits one
        # more round at most - ChatGPT's version waited with no end, so a stuck command would freeze Lumen's window.
        try:
            return future.result(self.RUN_WAIT_S)
        except concurrent.futures.TimeoutError:
            raise TimeoutError(f"the command is still running after {2 * self.RUN_WAIT_S} s; "
                               "its result will show when it finishes") from None

    def close(self) -> None:
        try:
            self._call(self.daemon.stop(), timeout=30)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
