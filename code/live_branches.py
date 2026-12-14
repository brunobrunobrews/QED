"""Run-scoped branch limits shared by tight and loose proof coordinators."""
import asyncio
import safe_stop
import json
import os
from pathlib import Path
import uuid


def publish(root, run, branches, strategists, approval=None, plans=None):
    path = Path(root) / ".qed-parallel.json"
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(dict(run=run, branches=branches, strategists=strategists, approval=approval, plans=plans)), "utf8")
    os.replace(tmp, path)


def controls(root):
    from model_runner import _HB
    run = _HB.get("switch_run")
    if not run or str(root) != str(_HB["dir"]):
        return {}
    try:
        data = json.loads((Path(root) / ".qed-parallel.json").read_text("utf8"))
        if data["run"] == run:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


PLAN_KEYS = ("auto_plan_budget", "max_decompositions", "max_revisions", "max_proof_attempts")


def limits(root, config):
    """Read the current launch's limits together at each decision boundary."""
    saved = config.get("decomposition") or {}
    live = controls(root).get("plans") or {}
    return {key: max(1, int(live.get(key, saved.get(key, default)) or default))
            for key, default in zip(PLAN_KEYS[1:], (3, 2, 3))}


def count(root, key, default):
    value = controls(root).get(key)
    if isinstance(value, int) and 1 <= value <= (5 if key == "strategists" else 4):
        return value
    return default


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
        target = count(self.root, "branches", self.size)
        self.size = 0
        await self.resize(target)

    @staticmethod
    def _run_id():
        from model_runner import _HB
        return _HB.get("switch_run")

    def check_stop(self):
        if self.stopping:
            raise safe_stop.SafeStop()

    async def next(self):
        from model_runner import UsageLimitError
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
        if not done and not self.stopping and not safe_stop.requested(self.root, self._run_id()):
            await self.resize(count(self.root, "branches", self.size))
        return results

    async def close(self):
        await self.resize(0)
