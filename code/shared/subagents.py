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

from shared import prompt_text
import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path

from shared import safe_stop
from shared.locks import replace_file

BLOCK = re.compile(r"```qed-subagents\s*\n(.*?)\n```", re.DOTALL)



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
            tasks.append({k: str(item.get(k) or "").strip() for k in
                          ("task","context","why","success","failure","stop_if","integration")})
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
    from shared import roles
    caller = dict(named.get("agent_role_cfg") or {})
    if cfg["tier"]:
        return roles.apply_tier(named.get("config") or {}, {"tier": cfg["tier"]})
    return caller


async def _run_one(runner, named: dict, item: dict, parent: str, out: str, cfg: dict) -> str:
    from shared import model_runner
    role = _role(named, cfg)
    from modes.tight import investigations
    from shared import private_review
    mandate = investigations.CURRENT.get()
    if mandate:
        # A stopped batch can reuse completed siblings. Never share receipts across mandates.
        receipt = private_review.digest([mandate["id"], mandate["batch"], parent, item])[:32]
        stored = Path(folder(out), receipt + ".json")
        if stored.is_file():
            prior = json.loads(stored.read_text("utf8"))
            if prior.get("state") == "done":
                return prior["result"]
    else:
        receipt = uuid.uuid4().hex[:12]
    record = {"id": receipt, "investigation": mandate["id"] if mandate else None, "parent": parent, "branch": model_runner.branch(),
              "task": item["task"], "context": item["context"], "state": "running",
              "provider": role.get("provider", ""), "model": role.get("model", ""),
              "started": time.time(), "ended": None, "result": ""}
    if item["why"]:
        record["justification"] = {k:item[k] for k in ("why","success","failure","stop_if","integration")}
    if out:
        _save(out, record)
    prompt = prompt_text.load("shared/subagent#assignment", parent=parent or "calling", task=item["task"]) + "\n"
    if mandate:
        prompt += "\n" + json.dumps(dict(scope=mandate["scope"], claim=mandate["claim"],
                                assumptions=mandate["assumptions"], request=item),ensure_ascii=False)
    elif "justification" in record:
        prompt += "\n" + json.dumps(record["justification"], ensure_ascii=False)
    if item["context"]:
        prompt += "\n## Context\n" + item["context"] + "\n"
    try:
        from shared import agent_runner
        from shared import board
        focus = board.directed_focus(out, "subagent") if out else ""
        if focus:
            prompt += "\n" + prompt_text.load("shared/subagent#focus") + "\n" + focus
        with agent_runner.activity(**dict(agent_runner.current_activity(), subject=item["task"], task="Delegated task", helper_id=receipt)):
            result = await runner(agent_role_cfg=role, prompt=prompt, working_dir=named.get("working_dir"),
                                  config=named.get("config"), claude_opts=named.get("claude_opts"),
                                  tracker=named.get("tracker"), call_name=f"{parent}_subagent")
        record.update(state="done", result=result or "")
    except (asyncio.CancelledError, safe_stop.SafeStop, model_runner.UsageLimitError, investigations.Withdrawn):
        record.update(state="cancelled")
        raise
    except Exception as exc:  # a failed helper must not fail its caller
        record.update(state="failed", result=f"{type(exc).__name__}: {exc}")
    finally:
        record["ended"] = time.time()
        if out:
            _save(out, record)
    return record["result"] if record["state"] == "done" else f"(subagent failed: {record['result']})"


def _announce(out: str, parent: str, tasks: list[dict]) -> None:
    try:
        from shared import board
        board.post(out, "orchestrator", f"@{parent or 'agent'} summoned {len(tasks)} subagent(s): "
                   + "; ".join(t["task"] for t in tasks), to=["human"], type="event",
                   parse_mentions=False)
    except Exception:
        pass


async def call(runner, args, kwargs) -> str:
    """Run one agent call through ``runner``, serving any subagents it asks for."""
    from shared import agent_runner
    from shared import settings
    named = agent_runner.arguments(args, kwargs)
    from modes.tight import investigations
    mandate = investigations.CURRENT.get()
    if mandate and (mandate["authority"] == "direct" or mandate.get("integrating")):
        return await runner(*args, **kwargs)
    cfg = settings.subagents(named.get("config"))
    if not cfg["enabled"] or "_subagent" in (named.get("call_name") or ""):
        return await runner(*args, **kwargs)
    hint = "\n\n" + prompt_text.load("shared/subagent#request", n=cfg["max_per_call"])
    out = named.get("working_dir") or ""
    # Standalone calls may use the same defaults without a mapped research project.
    governed = bool(mandate) or (bool(out) and Path(out, "problem.tex").is_file()
                                 and settings.research(named.get("config"))["quota_only"])
    if governed:
        hint += "\n" + prompt_text.load("shared/investigations#helper")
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
    lead = named["prompt"]
    parent = re.sub(r"_(screen|escalated)$", "", named.get("call_name") or "agent")
    seen = set()
    integrations = set()
    round_no = 0
    max_mandate_rounds = max(cfg["max_rounds"], 10)
    while (mandate and round_no < max_mandate_rounds) or round_no < cfg["max_rounds"]:
        tasks = requests(response, cfg["max_per_call"])
        if not tasks:
            return response
        if governed:
            if not investigations.authorized(out, mandate):
                raise investigations.Withdrawn()
            keys = {" ".join(t["task"].casefold().split()) for t in tasks}
            updates = {t["integration"] for t in tasks}
            if (len(keys) != len(tasks) or seen.intersection(keys) or
                    not all(t[k] for t in tasks for k in ("why","success","failure","stop_if"))
                    or (round_no and ("" in updates or updates.intersection(integrations)))):
                response = await ask(lead + "\n" + prompt_text.load("shared/investigations#declined"),False)
                break
            seen.update(keys)
            integrations.update(updates)
        round_no += 1
        if out:
            _announce(out, parent, tasks)
        results = await safe_stop.gather(*(_run_one(runner, named, t, parent, out, cfg) for t in tasks))
        report = "\n\n".join(f"### Subagent {i}: {t['task']}\n\n{r}"
                             for i, (t, r) in enumerate(zip(tasks, results), 1))
        last = not mandate and round_no == cfg["max_rounds"]
        # Codex, Gemini and model switches may start a fresh context.
        follow = (prompt_text.load("shared/subagent#follow_up", lead=lead, report=report) + (" " + prompt_text.load("shared/subagent#last") if last else ""))
        if governed:
            lead = follow
        response = await ask(follow, not last)
    # Out of rounds: a stray request block is not part of the answer.
    return BLOCK.sub("", response).rstrip()
