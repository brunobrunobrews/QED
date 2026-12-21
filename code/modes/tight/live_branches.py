"""The pool of concurrent proof lines shared by the Tight and Loose coordinators."""
import asyncio
from shared import safe_stop
from shared import settings


class Pool:
    """Retain lower-numbered tasks. Never relaunch a finished slot on a poll."""
    def __init__(self, root, size, launch, stopped=None):
        self.root = root
        self.size = size
        self.launch = launch
        self.stopped = stopped
        self.pending = {}
        self.stopping = False

    async def resize(self, size):
        removed = [t for t, slot in self.pending.items() if slot > size and not t.done()]
        for task in removed:
            task.cancel()
        if removed:
            await asyncio.gather(*removed, return_exceptions=True)
            for task in removed:
                if task.cancelled():
                    slot = self.pending.pop(task)
                    if self.stopped:
                        self.stopped(slot)
        for slot in range(self.size + 1, size + 1):
            task = self.launch(slot)
            if task is not None:
                self.pending[task] = slot
        self.size = size

    async def start(self):
        target = settings.count(self.root, "branches", self.size)
        self.size = 0
        await self.resize(target)

    @staticmethod
    def _run_id():
        from shared.model_runner import run_id
        return run_id()

    def check_stop(self):
        if self.stopping:
            raise safe_stop.SafeStop()

    async def next(self):
        from shared.model_runner import UsageLimitError
        done, _ = await asyncio.wait(self.pending, timeout=1, return_when=asyncio.FIRST_COMPLETED)
        results = []
        for task in done:
            slot = self.pending.pop(task)
            if not task.cancelled() and isinstance(task.exception(), safe_stop.SafeStop):
                self.stopping = True
                if self.stopped:
                    self.stopped(slot)
            else:
                if (not task.cancelled() and task.exception() is not None
                        and not isinstance(task.exception(), UsageLimitError)):
                    safe_stop.crash_stop(task.exception())
                    self.stopping = True
                results.append((slot, task))
        # A size increase can arrive while the last active slot completes.
        # Never start extra calls after a winner, failure or Safe Stop.
        if (not self.stopping and not safe_stop.requested(self.root, self._run_id())
                and all(not t.cancelled() and not t.exception() and not t.result() for t in done)):
            await self.resize(settings.count(self.root, "branches", self.size))
        return results

    async def close(self):
        await self.resize(0)
