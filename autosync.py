"""Sync automatically without waiting on manual input
"""

import asyncio
from datetime import datetime
from enum import Enum

import httpx

from crashlog import log

# Wait time after last change before syncing
QUIET_SECONDS = 3.0
# Wait time when nothing happens
INTERVAL_SECONDS = 300.0
# Wait time to check autosync or try again
TICK_SECONDS = 60.0
# Wait time to retry after offline failure
RETRY_FIRST_SECONDS = 5.0


class Status(str, Enum):
    off = "off"  # nowhere to sync to i.e Drive isn't connected
    syncing = "syncing"
    synced = "synced"
    offline = "offline"  # no connection
    failed = "failed"  # anything else e.g. Google refused sign-in
    manual = "manual"  # automatic sync off (Settings) and nothing synced yet


def is_offline(exc: Exception) -> bool:
    """Whether sync failed because of connection"""
    return isinstance(exc, (httpx.TransportError, OSError))


class AutoSync:
    def __init__(
        self,
        schedule,
        run_sync,
        is_configured,
        automatic=lambda: True,
        on_status=None,
        on_pulled=None,
        on_manual_failure=None,
        quiet: float = QUIET_SECONDS,
        interval: float = INTERVAL_SECONDS,
        tick: float = TICK_SECONDS,
        retry_first: float = RETRY_FIRST_SECONDS,
        clock=datetime.now,
    ) -> None:

        self._schedule = schedule
        self._run_sync = run_sync
        self._is_configured = is_configured
        self._automatic = automatic
        self._on_status = on_status
        self._on_pulled = on_pulled
        self._on_manual_failure = on_manual_failure
        self.quiet, self.interval, self.tick, self._clock = quiet, interval, tick, clock
        self.retry_first = retry_first
        self._offline_retries = 0  # in a row since the last sync that worked

        self.status = Status.off if not is_configured() else Status.syncing if automatic() else Status.manual
        self.last_synced: datetime | None = None
        self.error: str | None = None

        self._timer: asyncio.Task | None = None  # sync waiting to start
        self._ticker: asyncio.Task | None = None
        self._running = False
        self._again = False  # change arrived during the running sync
        self._manual = False  # running (or next) sync was asked for by hand
        self._visible = True

    # -- triggers safe to call from any thread --------------------------------

    def start(self) -> None:
        """Sync now, then check the clock (on launch)"""
        self._schedule(self._start)

    def changed(self) -> None:
        """Change was saved, sync once things are quiet"""
        self._schedule(self._soon)

    def now(self, manual: bool = False) -> None:
        """Manual or Drive connected, sync straight away"""
        self._schedule(self._now, manual)

    def visible(self, shown: bool) -> None:
        """App's lifecycle changed, sync"""
        self._schedule(self._visibility, shown)

    def connection_changed(self, online: bool) -> None:
        """Connection status changed, sync if back online"""
        if online and self._automatic():
            self._schedule(self._now)

    def stop(self) -> None:
        self._schedule(self._stop)

    # -- on the event loop --------------------------------------------------------

    async def _start(self) -> None:
        if self._ticker is None:
            self._ticker = asyncio.create_task(self._tick_forever())
        if self._automatic():
            await self._now()

    async def _stop(self) -> None:
        for task in (self._timer, self._ticker):
            if task is not None:
                task.cancel()
        self._timer = self._ticker = None

    async def _soon(self) -> None:
        if self._automatic():
            self._start_in(self.quiet)

    async def _now(self, manual: bool = False) -> None:
        self._manual = self._manual or manual
        self._start_in(0)

    async def _visibility(self, shown: bool) -> None:
        self._visible = shown
        if not self._automatic():
            return
        if shown:
            await self._now()
        elif self._timer is not None:
            # Leaving with a change still waiting
            # Send it quick before the phone puts the app to sleep.
            await self._now()

    def _start_in(self, delay: float) -> None:
        """Restart the countdown to the next sync
        This makes autosync wait for batch changes"""
        if self._timer is not None:
            self._timer.cancel()
        self._timer = asyncio.create_task(self._after(delay))

    async def _after(self, delay: float) -> None:
        await asyncio.sleep(delay)
        # Forget the countdown before syncing
        self._timer = None
        await self._run()

    async def _tick_forever(self) -> None:
        while True:
            await asyncio.sleep(self.tick)
            if not self._visible or self._running or self._timer is not None or not self._automatic():
                continue
            due = self.last_synced is None or (self._clock() - self.last_synced).total_seconds() >= self.interval
            if self.status == Status.offline or due:
                await self._run()

    async def _run(self) -> None:
        if self._running:
            self._again = True  # picked up as soon as this run finishes
            return
        manual, self._manual = self._manual, False
        if not self._is_configured():
            self._set(Status.off)
            return
        self._running = True
        try:
            while True:
                self._again = False
                self._set(Status.syncing)
                try:
                    pulled = await asyncio.to_thread(self._run_sync)
                except Exception as exc:
                    self.error = str(exc) or type(exc).__name__
                    offline = is_offline(exc)
                    if offline:
                        log.info("Sync: offline (%s)", self.error)
                    else:
                        log.warning("Sync failed", exc_info=exc)
                    self._set(Status.offline if offline else Status.failed)
                    if manual and self._on_manual_failure is not None:
                        self._on_manual_failure(self.error)
                    if offline:
                        self._retry_soon()
                    # Retry offline failures later
                    break
                self._offline_retries = 0
                self.last_synced = self._clock()
                self.error = None
                self._set(Status.synced)
                if pulled and self._on_pulled is not None:
                    self._on_pulled()
                if not self._again:
                    break
        finally:
            self._running = False

    def _retry_soon(self) -> None:
        """After an offline failure, try again at increasing interval"""
        delay = self.retry_first * 2**self._offline_retries
        self._offline_retries += 1
        if delay < self.tick and self._visible and self._timer is None and self._automatic():
            self._start_in(delay)

    def _set(self, status: Status) -> None:
        self.status = status
        if self._on_status is not None:
            self._on_status()
