"""Project-local labels for research mailboxes. Reading these never calls a model."""
from pathlib import Path
import re
import time

import yaml

from modes.tight import attempt_store
from shared import board
from store import jobs as hybrid_store
from shared import ledger
from shared import prompt_text
from modes.tight import strategies
from shared import subprojects as sp


def _label(value, length=170):
    text = " ".join(str(value or "").split())
    if len(text) <= length:
        return text
    return text[:length].rsplit(" ", 1)[0] + "…"


def _plan(out, attempt, revision):
    path = Path(attempt_store.attempt_dir(str(out), attempt), f"revision_{revision}", "decomposition.yaml")
    try:
        if not path.resolve().is_relative_to(out.resolve()) or path.stat().st_size > 2_000_000:
            return {}
        plan = yaml.safe_load(path.read_text("utf8"))
        return plan if isinstance(plan, dict) else {}
    except (OSError, ValueError, yaml.YAMLError, RecursionError):
        return {}


def _claims(plan, role, task):
    """Summarize the assigned statement, never the outcome or proof text."""
    steps = plan.get("steps")
    if not isinstance(steps, list):
        return ""
    keys = plan.get("key_steps") or []
    keys = set(map(str, keys)) if isinstance(keys, list) else set()
    patch = set(re.findall(r"\bSTEP\w+", task))
    claims = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        sid = str(step.get("id") or "")
        if patch and sid not in patch:
            continue
        if role == "key_prover" and sid not in keys and not step.get("is_key_step") and not patch:
            continue
        if role == "detail_prover" and (sid in keys or step.get("is_key_step")) and not patch:
            continue
        title = step.get("title") or step.get("statement")
        if title:
            claims.append(sid + ": " + _label(title, 105))
    if role == "key_prover" or patch:
        return " / ".join(claims)
    if role == "detail_prover" and claims:
        return "Assemble proof and fill " + _label(" / ".join(claims), 240)
    return _label(plan.get("strategy_summary"))


def _address(entry):
    job = entry.get("activity") or {}
    return board.address(job.get("address")) or board.address(entry.get("call", ""))


def describe(out, *, extra=(), only=None, you=None):
    """Index exact revisions, Hybrid jobs and messages, including pre-briefed addresses."""
    root = Path(out)
    hb = sp.read_object(root / "heartbeat.json")
    ts = hb.get("ts")
    live = not hb.get("ended") and isinstance(ts, (int, float)) and 0 <= time.time() - ts < 30
    active = {addr: e for e in (hb.get("active") or []) if (addr := _address(e))} if live else {}
    history = ledger.entries(str(out))
    entries = {addr: entry for entry in history if (addr := _address(entry))}
    ids = dict.fromkeys([*board.directory(out, entries=history), *active, *extra])
    if only is not None:
        ids = dict.fromkeys(i for i in ids if i in only)
    if not ids:
        return {}
    routes = strategies.assignments(str(out))
    plans, jobs, labels = {}, {}, {}
    folder = hybrid_store.folder(root)
    for path in (folder / "branches").glob("*.json"):
        if path.is_symlink():
            continue
        row = sp.read_object(path)
        addr = row.get("address")
        if (isinstance(addr, str) and addr in ids and isinstance(row.get("number"), int)
                and row["number"] > jobs.get(addr, {}).get("number", 0)):
            jobs[addr] = row
    for addr in ids:
        if not board.address(addr):
            continue
        role = board.base_handle(addr)
        entry = active.get(addr) or entries.get(addr) or {}
        activity = entry.get("activity") or {}
        task = _label(activity.get("task"))
        # Plain words for the reader: running now, already ran, or briefed before it exists.
        state = ("you, working now" if addr == you else "working now" if addr in active
                 else "earlier work" if entry else "not started")
        match = re.fullmatch(r".+_a(\d+)_r(\d+)_p(\d+)", addr)
        parts = []
        if match:
            a, r, p = map(int, match.groups())
            route = activity.get("route") or routes.get(str(a))
            parts.extend(["route " + route if route else "", f"attempt {a}, revision {r}, proof {p}"])
            if (a, r) not in plans:
                plans[a, r] = _plan(root, a, r)
            claim = _claims(plans[a, r], role, task)
            parts.append(claim or task)
        elif job := re.search(r"_j(\d+)(?:_b(\d+))?$", addr):
            row = jobs.get(addr) or sp.read_object(folder / (job[1] + ".json"))
            if row.get("address" if job[2] else "agent") != addr:
                row = {}
            if row.get("done") and addr not in active:
                state = "earlier work"
            parts.append("Orchestrator action " + job[1] + (", branch " + job[2] if job[2] else ""))
            if row.get("custom"):
                parts.append(_label(row["custom"]))
            parts.append(task if addr in active else _label(row.get("question")) or task)
        if not parts:
            continue
        if not parts[-1]:
            parts[-1] = ("this call" if addr == you else "no task yet" if state == "not started"
                         else "task details unavailable")
        labels[addr] = " · ".join(str(x) for x in [state, *parts] if x)
    return labels


def render(out, *, extra=(), only=None, you=None):
    labels = describe(out, extra=extra, only=only, you=you)
    if not labels:
        return ""
    rows = "\n".join(f"- @{addr}\n  {description}" for addr, description in labels.items())
    return "\n" + prompt_text.load("shared/index#addresses", assignments=rows) + "\n"
