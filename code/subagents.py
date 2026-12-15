"""Subagents: any agent can hand side tasks to helpers it summons.

An agent asks for subagents by ending its answer with one fenced block::

    ```qed-subagents
    [{"task": "Check the case n = 3 of Lemma 2 by hand", "context": "optional notes"}]
    ```

The harness then runs each task as a separate call (on the caller's model, or
on ``subagents.tier``), records it in ``<run>/subagents/<id>.json``, posts a
board event, and asks the agent again with the results appended. The agent's
second answer is the one the cycle uses. Subagents cannot summon subagents.

This is a layer of the agent seam (``agent_runner.call``), so every agent in
Tight Mode, Loose Mode, the survey and the writeup gets it, whatever provider
runs it. ``subagents.enabled: false`` turns it off.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid

from locks import replace_file

BLOCK = re.compile(r"```qed-subagents\s*\n(.*?)\n```", re.DOTALL)
RESULT_CHARS = 6000

INSTRUCTIONS = (
    "\n\n## Subagents (optional)\n"
    "You may delegate up to {n} independent side tasks to subagents, for example checking a special "
    "case, computing an example, searching for a counterexample or verifying one lemma. Use them only "
    "when a separate, self-contained piece of work would materially help; each costs a model call. "
    "To do so, end your answer with exactly one block and nothing after it:\n"
    "```qed-subagents\n[{{\"task\": \"what to do and what to report\", \"context\": \"facts it needs\"}}]\n```\n"
    "Each subagent sees only its task and context, not this prompt. You will then be asked again "
    "with their results and must give your complete final answer."
)

SUBAGENT_PROMPT = (
    "You are a subagent working for the {parent} agent of a mathematical proof search.\n"
    "Do only this task and report the result concisely and precisely. State clearly what you "
    "verified and what you could not.\n\n## Task\n{task}\n"
)


def folder(out: str) -> str:
    return os.path.join(out, "subagents")


def requests(response: str, limit: int) -> list[dict]:
    """The tasks a response asks for (at most ``limit``); [] when it asks for none."""
    m = BLOCK.search(response or "")
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return []
    if isinstance(data, dict):
        data = data.get("tasks", [data])
    tasks = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, str):
            item = {"task": item}
        if isinstance(item, dict) and str(item.get("task", "")).strip():
            tasks.append({"task": str(item["task"]).strip()[:4000],
                          "context": str(item.get("context", "") or "").strip()[:8000]})
    return tasks[:limit]


def _save(out: str, record: dict) -> None:
    os.makedirs(folder(out), exist_ok=True)
    path = os.path.join(folder(out), record["id"] + ".json")
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)
    replace_file(tmp, path)


def records(out: str) -> list[dict]:
    """Every subagent of the run, newest first."""
    rows = []
    try:
        names = os.listdir(folder(out))
    except OSError:
        return []
    for name in names:
        if name.endswith(".json"):
            try:
                with open(os.path.join(folder(out), name), encoding="utf-8") as f:
                    rows.append(json.load(f))
            except (OSError, ValueError):
                continue
    return sorted(rows, key=lambda r: r.get("started", 0), reverse=True)


def _role(named: dict, cfg: dict) -> dict:
    import roles
    caller = dict(named.get("agent_role_cfg") or {})
    if cfg["tier"]:
        return roles.apply_tier(named.get("config") or {}, {"tier": cfg["tier"]})
    return caller


async def _run_one(runner, named: dict, item: dict, parent: str, out: str, cfg: dict) -> str:
    import model_runner
    role = _role(named, cfg)
    record = {"id": uuid.uuid4().hex[:12], "parent": parent, "branch": model_runner.branch(),
              "task": item["task"], "context": item["context"], "state": "running",
              "provider": role.get("provider", ""), "model": role.get("model", ""),
              "started": time.time(), "ended": None, "result": ""}
    if out:
        _save(out, record)
    prompt = SUBAGENT_PROMPT.format(parent=parent or "calling", task=item["task"])
    if item["context"]:
        prompt += "\n## Context\n" + item["context"] + "\n"
    try:
        import agent_runner
        import board
        focus = board.directed_focus(out, "subagent") if out else ""
        if focus:
            prompt += "\nGuidance for helpers (within this assignment only):\n" + focus
        with agent_runner.activity(**dict(agent_runner.current_activity(), subject=item["task"], task="Delegated task")):
            result = await runner(agent_role_cfg=role, prompt=prompt, working_dir=named.get("working_dir"),
                                  config=named.get("config"), claude_opts=named.get("claude_opts"),
                                  tracker=named.get("tracker"), call_name=f"{parent}_subagent")
        record.update(state="done", result=(result or "")[:RESULT_CHARS])
    except asyncio.CancelledError:
        record.update(state="cancelled")
        raise
    except Exception as exc:  # a failed helper must not fail its caller
        record.update(state="failed", result=f"{type(exc).__name__}: {exc}"[:RESULT_CHARS])
    finally:
        record["ended"] = time.time()
        if out:
            _save(out, record)
    return record["result"] if record["state"] == "done" else f"(subagent failed: {record['result']})"


def _announce(out: str, parent: str, tasks: list[dict]) -> None:
    try:
        import board
        board.post(out, "orchestrator", f"@{parent or 'agent'} summoned {len(tasks)} subagent(s): "
                   + "; ".join(t["task"] for t in tasks), to=["human"], type="event",
                   parse_mentions=False)
    except Exception:
        pass


async def call(runner, args, kwargs) -> str:
    """Run one agent call through ``runner``, serving any subagents it asks for."""
    import agent_runner
    import settings
    named = agent_runner.arguments(args, kwargs)
    cfg = settings.subagents(named.get("config"))
    if not cfg["enabled"] or "_subagent" in (named.get("call_name") or ""):
        return await runner(*args, **kwargs)
    hint = INSTRUCTIONS.format(n=cfg["max_per_call"])
    base = named.get("instructions") or ""
    # A resumed Claude conversation skips system instructions. Put the
    # delegation protocol in the task itself on every Loose prover turn.
    async def ask(prompt, allow_helpers):
        instructions = base
        if allow_helpers:
            if named.get("loose_session") is not None:
                prompt += hint
            else:
                instructions += hint
        return await runner(**dict(named, prompt=prompt, instructions=instructions or None))

    response = await ask(named["prompt"], True)
    out = named.get("working_dir") or ""
    parent = re.sub(r"_(screen|escalated)$", "", named.get("call_name") or "agent")
    for round_no in range(cfg["max_rounds"]):
        tasks = requests(response, cfg["max_per_call"])
        if not tasks:
            return response
        if out:
            _announce(out, parent, tasks)
        results = await asyncio.gather(*(_run_one(runner, named, t, parent, out, cfg) for t in tasks))
        report = "\n\n".join(f"### Subagent {i}: {t['task']}\n\n{r}"
                             for i, (t, r) in enumerate(zip(tasks, results), 1))
        last = round_no == cfg["max_rounds"] - 1
        # Codex, Gemini and model switches may start a fresh context.
        lead = named.get("prompt") or ""
        follow = (f"{lead}\n\n## Your subagents' results\n\n{report}\n\n"
                  "Using these results, give your complete final answer now, in the format this "
                  "prompt asks for." + (" Do not request more subagents." if last else ""))
        response = await ask(follow, not last)
    # Out of rounds: a stray request block is not part of the answer.
    return BLOCK.sub("", response).rstrip()
