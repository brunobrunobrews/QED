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


_ACTIVITY = contextvars.ContextVar("agent_activity", default={})


@contextlib.contextmanager
def activity(**fields):
    """Expose the assignment, never the full model prompt or response."""
    token = _ACTIVITY.set(fields)
    try:
        yield
    finally:
        _ACTIVITY.reset(token)


def current_activity():
    return _ACTIVITY.get()


def current() -> Runner:
    """The installed runner; the CLI runner when none is (looked up at call time)."""
    runner = _RUNNER.get()
    if runner is not None:
        return runner
    from shared import model_runner
    return model_runner.run_model_for_agent


async def call(*args, **kwargs) -> str:
    """Ask the installed runner for an agent's answer.

    Every agent may summon subagents (``subagents.py``): when its answer asks
    for them, they run through the same runner and the agent is asked again
    with their results; the answer returned is that final one.
    """
    from shared import board
    from shared import settings
    from shared import model_runner
    named = arguments(args, kwargs)
    out = named.get("working_dir")
    call_name = named.get("call_name") or ""
    handle = model_runner._board_handle_for_call(call_name)
    # The exact assignment this call serves (e.g. @lemma_verifier_j1), if it has one.
    addr = board.address(call_name) or board.address((current_activity() or {}).get("address") or "")
    handle = handle or (board.base_handle(addr) if addr else "")
    if re.fullmatch(r"strategist_1_(map|expand|reframe)", call_name):
        handle = "strategist"
    if out and handle and handle != "strategist" and settings.strategist(named.get("config") or {})["route_brief"]:
        lines = board.brief_lines(out, handle)
        if lines:
            kwargs["instructions"] = (named.get("instructions") or "") + "\nFrom the human Brief:\n" + "\n".join(lines)
    if out and handle and "## Agent board" not in (named.get("instructions") or ""):
        # Pipeline, Loose and writeup roles do not build the Tight agent prompt.
        messages = board.unread_for(out, handle, cursor="@".join(filter(None, (handle, model_runner.branch()))),
                                    defer=True)
        if addr and addr != handle:
            seen = {m["id"] for m in messages}
            messages = sorted(messages + [m for m in board.unread_for(out, addr, defer=True) if m["id"] not in seen],
                              key=lambda m: m["id"])
        if messages:
            kwargs["instructions"] = (kwargs.get("instructions") or "") + "\n## Directed guidance\n" + board.format_messages(messages)
    if named.get("loose_session") is not None and kwargs.get("instructions") != named.get("instructions"):
        # A warm Claude session drops system instructions. Put only the new guidance in this turn.
        extra = kwargs["instructions"][len(named.get("instructions") or ""):]
        kwargs["instructions"] = named.get("instructions")
        if len(args) > 1:
            args = (args[0], args[1] + extra, *args[2:])
        else:
            kwargs["prompt"] = named["prompt"] + extra
    from shared import private_review
    from modes.tight import strategies
    state = private_review.CURRENT_STATE.get()
    route = strategies.assigned(out, state.attempt) if state and state.output_dir == out else ""
    job = {"task": kwargs.pop("activity_task", "")}
    if handle == "strategist":
        job["handle"] = handle
    if handle == "strategist" and out and "## Agent board" not in (kwargs.get("instructions") or ""):
        kwargs["instructions"] = (kwargs.get("instructions") or "") + "\n" + board.chair_guidance(out)
    if call_name.endswith("_escalated"):
        job.update(handle="escalated_verifier", task="Rechecking an escalated verification")
        if out:
            focus = board.directed_focus(out, "escalated_verifier")
            if focus:
                kwargs["instructions"] = (kwargs.get("instructions") or "") + "\nReview focus:\n" + focus
    mode = settings.harness_mode(named.get("config"))
    if mode == "tight" and not call_name.startswith("loose_"):
        job["assignment"] = "pipeline"
    # Includes reads gathered while the caller built this prompt (decomposition_prover).
    reads = board.claim_reads()
    with activity(**job, mode=mode, route=route,
                  attempt=state.attempt if state else None):
        result = await with_tools(current(), args, kwargs)
    # Only a call that returned has seen its messages; a failed one gets them again.
    board.commit_reads(reads)
    return result


async def with_tools(runner, args, kwargs, *, read_only=False):
    """Apply workspace tools to the caller, its helpers and the final follow-up."""
    from shared import agent_workspace
    from shared import subagents
    from shared import private_review

    from shared import live_mail
    from shared import decision_inbox
    from hybrid import mailbox as qed_mailbox
    from contextlib import nullcontext
    if not read_only:
        runner = qed_mailbox.equip(runner)

    async def equipped(*a, **kw):
        named = arguments(a, kw)
        # Helpers inherit their owner's activity context, never the owner's inbox.
        helper = (named.get("call_name") or "").endswith("_subagent")
        with (live_mail.listen(named, current_activity()) if helper else nullcontext(mail)) as inbox:
            async def deliver(*x, **y):
                call = arguments(x, y)
                decision = (decision_inbox.CALL.fullmatch(call.get("call_name") or "")
                            if current_activity().get("mode") == "hybrid" else None)
                if not inbox and not decision:
                    return await runner(*x, **y)
                return await live_mail.run_turn(runner, call, inbox, decision)

            async def reviewable(*x, **y):
                return await private_review.assisted(deliver, *x, **y)

            return await agent_workspace.call(reviewable, *a, read_only=read_only, **kw)

    with live_mail.listen(arguments(args, kwargs), current_activity()) as mail:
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
