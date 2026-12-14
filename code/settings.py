"""Run settings: one source of defaults, one order of precedence.

Every value a run reads goes through this module:

1. the launch-scoped live overlay (``.qed-parallel.json``, written by the UI for
   the current run only) for the keys the operator can change mid-run;
2. the project's saved config;
3. the repository's ``config.yaml``, the single source of defaults.

Clamps live here too, so the runner and the UI agree on every range.
"""
from __future__ import annotations

import copy
import json
import uuid
from functools import lru_cache
from pathlib import Path

import yaml

from locks import replace_file

DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "config.yaml"
LIVE_FILE = ".qed-parallel.json"

# key -> (low, high); high None means no upper bound.
CLAMPS = {
    "branches": (1, None),
    "strategists": (1, 5),
    "max_decompositions": (1, 50),
    "max_revisions": (1, 10),
    "max_proof_attempts": (1, 10),
    "loose_verify_rounds": (1, 15),
}
PLAN_KEYS = ("auto_plan_budget", "max_decompositions", "max_revisions", "max_proof_attempts")


def clamp(key: str, value, fallback: int) -> int:
    lo, hi = CLAMPS[key]
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = fallback
    n = max(lo, n)
    return min(hi, n) if hi is not None else n


@lru_cache(maxsize=1)
def _defaults() -> dict:
    with open(DEFAULTS_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def defaults() -> dict:
    """A copy of config.yaml, the code's only defaults."""
    return copy.deepcopy(_defaults())


_MISSING = object()


def value(config: dict | None, *path, default=_MISSING):
    """``config[path]``, else config.yaml's value, else ``default``."""
    for source in (config or {}, _defaults()):
        node = source
        for key in path:
            node = node.get(key, _MISSING) if isinstance(node, dict) else _MISSING
            if node is _MISSING:
                break
        if node is not _MISSING and node is not None:
            return node
    if default is _MISSING:
        raise KeyError(".".join(path))
    return default


def section(config: dict | None, *path) -> dict:
    """A dict section with config.yaml's keys filled in where the config omits them."""
    base = value({}, *path, default={}) or {}
    own = value(config, *path, default={}) if config else {}
    own = own if isinstance(own, dict) else {}
    merged = dict(base) if isinstance(base, dict) else {}
    merged.update({k: v for k, v in own.items() if v is not None})
    return merged


# ---------------------------------------------------------------------------
# Live overlay (this launch only)
# ---------------------------------------------------------------------------

def publish(root, run, branches, strategists, approval=None, plans=None) -> None:
    path = Path(root) / LIVE_FILE
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(dict(run=run, branches=branches, strategists=strategists,
                                   approval=approval, plans=plans)), "utf8")
    replace_file(tmp, path)


def live(root) -> dict:
    """The overlay the UI published for the run executing in this process; {} otherwise."""
    from model_runner import run_id
    run = run_id(root) if root else None
    if not run:
        return {}
    try:
        data = json.loads((Path(root) / LIVE_FILE).read_text("utf8"))
        if data["run"] == run:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def count(root, key: str, default: int) -> int:
    """Live ``branches`` or ``strategists`` for this run, else ``default``."""
    v = live(root).get(key)
    lo, hi = CLAMPS[key]
    if isinstance(v, int) and not isinstance(v, bool) and v >= lo and (hi is None or v <= hi):
        return v
    return default


# ---------------------------------------------------------------------------
# Typed sections
# ---------------------------------------------------------------------------

def strategist(config: dict | None) -> dict:
    s = section(config, "decomposition", "strategist")
    return {"enabled": bool(s.get("enabled")),
            "min_strategies": int(s.get("min_strategies", 6)),
            "count": clamp("strategists", s.get("count", 3), 3),
            "max_strategies": int(s.get("max_strategies", 15)),
            "expand_when_exhausted": bool(s.get("expand_when_exhausted", True)),
            "max_expansions": int(s.get("max_expansions", 1)),
            "attempts_per_strategy": max(1, int(s.get("attempts_per_strategy", 2))),
            "max_strategies_tried": max(0, int(s.get("max_strategies_tried", 0) or 0)),
            "stagnation_after": int(s.get("stagnation_after", 3)),
            "max_reframes": int(s.get("max_reframes", 1)),
            "route_brief": bool(s.get("route_brief", True))}


def strategist_count(root, config) -> int:
    return count(root, "strategists", strategist(config)["count"])


def bank(config: dict | None) -> dict:
    s = section(config, "decomposition", "lemma_bank")
    return {"enabled": bool(s.get("enabled", True)),
            "hide_on_rewrite": bool(s.get("hide_on_rewrite", True)),
            "max_adds_per_call": int(s.get("max_adds_per_call", 2)),
            "archive_after_failures": int(s.get("archive_after_failures", 2))}


def parallel(config: dict | None) -> dict:
    s = section(config, "decomposition", "parallel")
    return {"branches": clamp("branches", s.get("branches", 1), 1),
            "max_concurrent_agents": max(1, int(s.get("max_concurrent_agents", 4))),
            "cross_pollinate_after": s.get("cross_pollinate_after", 2)}


def branches(root, config) -> int:
    return count(root, "branches", parallel(config)["branches"])


def economy(config: dict | None) -> dict:
    s = section(config, "decomposition", "economy")
    return {k: bool(s.get(k, True)) for k in
            ("prechecks", "incremental_screens", "literature_digest", "same_failure_cutoff")}


def usage_limit(config: dict | None) -> dict:
    s = section(config, "usage_limit")
    return {"on_limit": str(s.get("on_limit", "wait")).lower(),
            "max_wait_hours": float(s.get("max_wait_hours", 24)),
            "probe_minutes": float(s.get("probe_minutes", 30))}


def subagents(config: dict | None) -> dict:
    s = section(config, "subagents")
    return {"enabled": s.get("enabled", True) is not False,
            "max_per_call": max(1, int(s.get("max_per_call", 3) or 3)),
            "max_rounds": max(1, int(s.get("max_rounds", 1) or 1)),
            "tier": str(s.get("tier") or "")}


def prover_mode(config: dict | None) -> str:
    return str(value(config, "decomposition", "prover_mode", default="split"))


def harness_mode(config: dict | None) -> str:
    raw = str(value(config, "prover", "mode", default="tight")).strip().lower()
    return "loose" if raw == "loose" else "tight"


def hitl(config: dict | None) -> dict:
    """Saved approval settings: Auto by default; HITL turns both gates on unless set."""
    raw = section(config, "decomposition", "hitl")
    mode = str(raw.get("mode", "auto") or "auto").lower()
    if mode not in ("auto", "hitl"):
        mode = "auto"
    on = mode == "hitl"
    return {"mode": mode,
            "pause_after_map": bool(raw.get("pause_after_map", on)) if on else False,
            "pause_after_plan": bool(raw.get("pause_after_plan", on)) if on else False}


def approval(root, config) -> dict:
    """This run's approval settings: the live overlay first, then the saved config."""
    return live(root).get("approval") or hitl(config)


def plans(root, config) -> dict:
    """Plan limits at a decision boundary: live overlay, saved config, config.yaml."""
    over = live(root).get("plans") or {} if root else {}
    out = {}
    for key in PLAN_KEYS[1:]:
        fallback = int(value({}, "decomposition", key))
        out[key] = clamp(key, over.get(key, value(config, "decomposition", key)), fallback)
    out["auto_plan_budget"] = over.get("auto_plan_budget",
                                       value(config, "decomposition", "auto_plan_budget")) is not False
    tried = over.get("max_strategies_tried", strategist(config)["max_strategies_tried"])
    out["max_strategies_tried"] = max(0, int(tried or 0))
    return out


def limits(root, config) -> dict:
    """The three retry limits only (REVISE_PROOF, REVISE_PLAN, REWRITE)."""
    p = plans(root, config)
    return {k: p[k] for k in PLAN_KEYS[1:]}
