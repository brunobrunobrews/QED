"""Parallel branches: several proof lines running at once, each pursuing its
own strategy.

Attempt numbers stay global and unique (``decomposition/attempt_N``), so
everything keyed by attempt keeps working unchanged: directories, the lemma
bank's independence rule, strategy assignment, graphs and resume. A branch
is just an ordered list of the attempts it owns.

Registry: ``decomposition/branches.json``::

    {"next": 5, "branches": {"b1": {"attempts": [1, 3], "status": "running"},
                             "b2": {"attempts": [2, 4], "status": "exhausted"}}}
"""

from __future__ import annotations

import json
import os

from locks import FileLock

STATUSES = ("running", "exhausted", "done", "stopped")


def _path(out: str) -> str:
    d = os.path.join(out, "decomposition")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "branches.json")


def _load(out: str) -> dict:
    try:
        with open(_path(out), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"next": 1, "branches": {}}


def _save(out: str, reg: dict) -> None:
    tmp = _path(out) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=1)
    os.replace(tmp, _path(out))


def _lock(out: str) -> FileLock:
    return FileLock(_path(out) + ".lock")


def registry(out: str) -> dict:
    return _load(out)


def names(n: int) -> list[str]:
    return [f"b{i}" for i in range(1, n + 1)]


def allocate(out: str, branch: str) -> int:
    """Next global attempt number, owned by ``branch``."""
    with _lock(out):
        reg = _load(out)
        existing = [int(d.split("_")[1]) for d in os.listdir(os.path.dirname(_path(out)))
                    if d.startswith("attempt_") and d.split("_")[1].isdigit()]
        n = max([reg["next"]] + [e + 1 for e in existing])
        reg["next"] = n + 1
        b = reg["branches"].setdefault(branch, {"attempts": [], "status": "running"})
        b["attempts"].append(n)
        _save(out, reg)
    os.makedirs(os.path.join(os.path.dirname(_path(out)), f"attempt_{n}"), exist_ok=True)
    return n


def attempts_of(out: str, branch: str) -> list[int]:
    return list(_load(out)["branches"].get(branch, {}).get("attempts", []))


def resume_attempt(out, branch, attempt):
    """Move an existing checkpoint to the execution head without copying files."""
    with _lock(out):
        reg = _load(out)
        history = reg["branches"][branch]["attempts"]
        history.remove(attempt)
        history.append(attempt)
        _save(out, reg)


def current(out: str, branch: str) -> int | None:
    a = attempts_of(out, branch)
    return a[-1] if a else None


def branch_of(out: str, attempt: int) -> str | None:
    for name, b in _load(out)["branches"].items():
        if attempt in b["attempts"]:
            return name
    return None


def previous(out: str, attempt: int) -> int | None:
    """The attempt before ``attempt`` in the same branch (None if first)."""
    name = branch_of(out, attempt)
    if name is None:
        return attempt - 1 if attempt > 1 else None
    a = attempts_of(out, name)
    i = a.index(attempt)
    return a[i - 1] if i > 0 else None


def set_status(out: str, branch: str, status: str) -> None:
    assert status in STATUSES
    with _lock(out):
        reg = _load(out)
        reg["branches"].setdefault(branch, {"attempts": [], "status": "running"})["status"] = status
        _save(out, reg)


def status(out: str, branch: str) -> str:
    return _load(out)["branches"].get(branch, {}).get("status", "running")


def reset_running(out: str) -> None:
    """After the user grants more budget, every non-done branch runs again."""
    with _lock(out):
        reg = _load(out)
        for b in reg["branches"].values():
            if b["status"] in ("exhausted", "stopped"):
                b["status"] = "running"
        _save(out, reg)


def adopt_serial_attempts(out: str) -> None:
    """Keep the first line's checkpoints when a serial project gains a branch registry."""
    with _lock(out):
        reg = _load(out)
        if reg["branches"]:
            return
        attempts = sorted(int(name[8:]) for name in os.listdir(os.path.dirname(_path(out)))
                          if name.startswith("attempt_") and name[8:].isdigit())
        if attempts:
            reg["branches"]["b1"] = {"attempts": attempts, "status": "running"}
            reg["next"] = attempts[-1] + 1
            _save(out, reg)


def restart_attempt(out: str, branch: str, latest: int) -> int:
    """Recover an empty, unowned override directory left by older UIs."""
    with _lock(out):
        reg = _load(out)
        folder = os.path.join(os.path.dirname(_path(out)), f"attempt_{latest}")
        if (latest >= reg["next"] and os.path.isdir(os.path.join(folder, "revision_1", "proof_1"))
                and not any(files for _, _, files in os.walk(folder))
                and all(latest not in b["attempts"] for b in reg["branches"].values())):
            b = reg["branches"][branch]
            b["attempts"].append(latest)
            b["status"] = "running"
            reg["next"] = latest + 1
            _save(out, reg)
            return latest
    n = allocate(out, branch)
    set_status(out, branch, "running")
    return n
