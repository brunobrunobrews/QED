"""The agent-call seam of the proof cycle.

Every agent in the cycle (strategist, decomposer, provers, verifiers, regulator,
judge, writeup) asks for a model answer through ``call``. What answers is the
runner installed for the current task:

* production: ``model_runner.run_model_for_agent`` (the CLI runner), wrapped by
  the coordinators in layers such as the ledger, the delegated-slot wait and the
  concurrency limit;
* tests: ``Scripted``, which answers from a script and records every call, so the
  cycle can be exercised end to end without a model.

A runner is any ``async (agent_role_cfg, prompt, working_dir, config, **kw) -> str``.
``install``/``restore`` (or ``use``) set it for the current asyncio context;
tasks created afterwards inherit it, so parallel branches share one stack.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
from typing import Awaitable, Callable

Runner = Callable[..., Awaitable[str]]

_RUNNER: contextvars.ContextVar[Runner | None] = contextvars.ContextVar("qed_agent_runner", default=None)
_ARGS = ("agent_role_cfg", "prompt", "working_dir", "config")


def current() -> Runner:
    """The installed runner; the CLI runner when none is (looked up at call time)."""
    runner = _RUNNER.get()
    if runner is not None:
        return runner
    import model_runner
    return model_runner.run_model_for_agent


async def call(*args, **kwargs) -> str:
    """Ask the installed runner for an agent's answer.

    Every agent may summon subagents (``subagents.py``): when its answer asks
    for them, they run through the same runner and the agent is asked again
    with their results; the answer returned is that final one.
    """
    return await with_tools(current(), args, kwargs)


async def with_tools(runner, args, kwargs, *, read_only=False):
    """Apply workspace tools to the caller, its helpers and the final follow-up."""
    import agent_workspace
    import subagents

    async def equipped(*a, **kw):
        return await agent_workspace.call(runner, *a, read_only=read_only, **kw)

    return await subagents.call(equipped, args, kwargs)


def install(runner: Runner) -> contextvars.Token:
    return _RUNNER.set(runner)


def restore(token: contextvars.Token) -> None:
    _RUNNER.reset(token)


@contextlib.contextmanager
def use(runner: Runner):
    token = install(runner)
    try:
        yield runner
    finally:
        restore(token)


def arguments(args, kwargs) -> dict:
    """A call's arguments by name, whether they came positionally or by keyword."""
    named = dict(zip(_ARGS, args))
    named.update(kwargs)
    return named


class Scripted:
    """Test adapter: answers from ``script`` and records every call.

    ``script`` maps a ``call_name`` pattern (a regular expression matched at the
    start) to a reply: a string, a list of strings used in turn (the last one
    repeats), or a function ``(call: dict) -> str``. Unmatched calls raise, so a
    test notices an agent it did not expect.
    """

    def __init__(self, script: dict):
        self.script = dict(script)
        self.calls: list[dict] = []
        self._used: dict[str, int] = {}

    async def __call__(self, *args, **kwargs) -> str:
        named = arguments(args, kwargs)
        self.calls.append(named)
        name = named.get("call_name", "")
        for pattern, reply in self.script.items():
            if re.match(pattern, name):
                if callable(reply):
                    return reply(named)
                if isinstance(reply, list):
                    i = self._used.get(pattern, 0)
                    self._used[pattern] = i + 1
                    return reply[min(i, len(reply) - 1)]
                return reply
        raise AssertionError(f"Unscripted agent call: {name!r}")

    def names(self) -> list[str]:
        return [c.get("call_name", "") for c in self.calls]
