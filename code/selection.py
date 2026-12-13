"""Strategy selection & attempt progress tracking (`selection: llm`).

Strategy selection is driven directly by the LLM strategist ranking and
regulator/judge recommendations (`choose_llm`), with verifier-derived progress
metrics (`reward`, `context_after`) persisted per project in
``<out>/strategies/selection.json`` for the UI and attempt history.
"""

from __future__ import annotations

import difflib
import json
import os
import random
import re

import yaml

from board import _Lock

FEATURES = ("first", "actionable", "open", "closed", "dependents", "recurrence", "verified")
GROUP = {1: "actionable", 2: "actionable", 3: "open", 4: "open", 5: "closed", 6: "closed"}


# --- storage -----------------------------------------------------------------

def _file(out: str) -> str:
    return os.path.join(out, "strategies", "selection.json")


def load(out: str) -> dict:
    try:
        with open(_file(out), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.setdefault("observations", [])   # {attempt, strategy, x, reward}
    d.setdefault("contexts", {})       # strategy -> current context
    d.setdefault("used", {})           # attempt -> context it was chosen with
    return d


def _update(out: str, fn) -> dict:
    os.makedirs(os.path.dirname(_file(out)), exist_ok=True)
    with _Lock(_file(out) + ".lock"):
        d = load(out)
        fn(d)
        with open(_file(out), "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, indent=1)
    return d


# --- plan graph and verifier reports --------------------------------------------

def _latest(dirpath: str, prefix: str) -> str | None:
    try:
        nums = [int(n[len(prefix):]) for n in os.listdir(dirpath)
                if n.startswith(prefix) and n[len(prefix):].isdigit()]
    except OSError:
        return None
    return os.path.join(dirpath, f"{prefix}{max(nums)}") if nums else None


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _plan(rev_dir: str) -> dict[str, dict]:
    try:
        plan = yaml.safe_load(_read(os.path.join(rev_dir, "decomposition.yaml"))) or {}
    except yaml.YAMLError:
        return {}
    steps = {}
    for s in plan.get("steps") or []:
        if isinstance(s, dict) and s.get("id"):
            steps[str(s["id"])] = {"statement": " ".join(str(s.get("statement", "")).split()),
                                   "inputs": [str(i) for i in s.get("inputs") or []],
                                   "key": bool(s.get("is_key_step"))}
    return steps


_ROW = re.compile(r"^\|\s*([A-Za-z][\w.-]{0,24})\s*\|(.*)$", re.M)


def _step_verdicts(proof_dir: str) -> dict[str, str]:
    """Step id -> PASS/FAIL/UNCERTAIN from the detailed report's step table
    (the full pass if present, else the screening pass)."""
    for name in ("detailed_verification.md", "screen_detailed_verification.md"):
        text = _read(os.path.join(proof_dir, name))
        out = {}
        for sid, rest in _ROW.findall(text):
            if sid.lower() in ("step", "id", "section", "claim", "verdict", "status"):
                continue
            v = re.search(r"\b(PASS|FAIL|UNCERTAIN)\b", rest)
            if v and sid not in out:
                out[sid] = v.group(1)
        if out:
            return out
    return {}


def _failing(proof_dir: str, verdicts: dict[str, str], steps: dict) -> list[str]:
    m = re.findall(r"failing\s+steps\s*:\s*(.+)", _read(os.path.join(proof_dir, "regulator_decision.md")), re.I)
    ids = [t.strip(" `*.") for t in re.split(r"[,\s]+", m[-1])] if m else []
    ids = [i for i in ids if i in steps]
    return ids or [s for s, v in verdicts.items() if v != "PASS" and s in steps]


def _dependents_share(steps: dict, failing: list[str]) -> float:
    if not steps or not failing:
        return 0.0
    children: dict[str, set] = {}
    for sid, s in steps.items():
        for i in s["inputs"]:
            children.setdefault(i, set()).add(sid)
    seen, stack = set(failing), list(failing)
    while stack:
        for c in children.get(stack.pop(), ()):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return round(len(seen - set(failing)) / max(1, len(steps) - len(failing)), 3) \
        if len(steps) > len(failing) else 1.0


def _all_numbered(dirpath: str, prefix: str) -> list[str]:
    try:
        nums = sorted(int(n[len(prefix):]) for n in os.listdir(dirpath)
                      if n.startswith(prefix) and n[len(prefix):].isdigit())
    except OSError:
        return []
    return [os.path.join(dirpath, f"{prefix}{n}") for n in nums]


def attempt_facts(out: str, attempt: int) -> dict:
    """What the plan graph and the verifiers say about an attempt.

    Scans all revisions/proofs in the attempt so structural/precheck aborts on
    the final proof do not wipe out earlier verified progress.
    """
    att = os.path.join(out, "decomposition", f"attempt_{attempt}")
    revs = _all_numbered(att, "revision_")
    if not revs:
        return {"accepted": False, "verified": 0.0, "dependents": 0.0, "failing": []}

    best_verified = 0.0
    accepted = False
    latest_rev = revs[-1]
    latest_steps = _plan(latest_rev)
    latest_prf = _latest(latest_rev, "proof_")
    latest_verdicts = _step_verdicts(latest_prf) if latest_prf else {}

    for rev in revs:
        steps = _plan(rev)
        weight = {s: (2 if v["key"] else 1) for s, v in steps.items()}
        total = sum(weight.values()) or 1
        for prf in _all_numbered(rev, "proof_"):
            final = _read(os.path.join(prf, "detailed_verification.md"))
            if re.search(r"Overall Verdict:?\**\s*:?\s*\**\s*PASS", final, re.I):
                accepted = True
                best_verified = 1.0
            verdicts = _step_verdicts(prf)
            if verdicts:
                v_share = sum(weight[s] for s, v in verdicts.items() if v == "PASS" and s in weight) / total
                best_verified = max(best_verified, min(1.0, v_share))

    failing = [] if accepted else (_failing(latest_prf, latest_verdicts, latest_steps) if latest_prf else [])
    return {
        "accepted": accepted,
        "verified": round(best_verified, 3),
        "dependents": _dependents_share(latest_steps, failing),
        "failing": [latest_steps[s]["statement"] for s in failing if s in latest_steps],
    }


def _recurrence(out: str, attempts: list[int], failing: list[str]) -> float:
    """Share (capped at 3) of earlier attempts that failed on a similar claim."""
    if not failing:
        return 0.0
    hits = 0
    for a in attempts:
        earlier = attempt_facts(out, a)["failing"]
        if any(difflib.SequenceMatcher(None, f, e).ratio() > 0.6 for f in failing for e in earlier):
            hits += 1
    return round(min(hits, 3) / 3, 3)


# --- context and reward --------------------------------------------------------

def first_context() -> dict:
    return {"first": 1, "actionable": 0, "open": 0, "closed": 0,
            "dependents": 0.0, "recurrence": 0.0, "verified": 0.0, "level": None}


def context_after(out: str, attempt: int, earlier: list[int], level: int | None) -> dict:
    facts = attempt_facts(out, attempt)
    group = GROUP.get(level, "open")
    ctx = {k: 0 for k in ("first", "actionable", "open", "closed")}
    ctx[group] = 1
    ctx.update(dependents=facts["dependents"], recurrence=_recurrence(out, earlier, facts["failing"]),
               verified=facts["verified"], level=level)
    return ctx


def reward(out: str, attempt: int) -> float:
    """From the verifiers only: 1 for a verified proof, else verified material."""
    facts = attempt_facts(out, attempt)
    if facts["accepted"]:
        return 1.0
    try:
        import lemma_bank
        # Only what the verifiers confirmed: the judge's own records (failed
        # approaches, partial results) must not score the judge's verdicts.
        new_bank = any(l["status"] == "verified" and int(l["source"]["attempt"]) == attempt
                       and l.get("author") != "strategy_judge" and l.get("kind") != "failed_approach"
                       for l in lemma_bank.load(out))
    except Exception:
        new_bank = False
    return round(min(0.8, 0.6 * facts["verified"] + (0.2 if new_bank else 0.0)), 3)


def vector(ctx: dict) -> list[float]:
    return [float(ctx.get(k, 0) or 0) for k in FEATURES]


# --- selection & bookkeeping -----------------------------------------------------

def observations(out: str, seed: str = "") -> list[dict]:
    obs = list(load(out)["observations"])
    if seed and os.path.isdir(seed):
        obs += load(seed)["observations"]
    return obs


def choose_llm(candidates: list[str], rank: list[str], preferred: str | None = None) -> tuple[str | None, dict]:
    """LLM-driven selection: honor the LLM regulator/judge pick (`preferred`) when eligible,
    otherwise pick the top strategist-ranked candidate. Zero random bandit drift."""
    if not candidates:
        return None, {}
    order: dict[str, int] = {}
    for i, sid in enumerate(rank):
        order.setdefault(sid, i)
    if preferred and preferred in candidates:
        best = preferred
    else:
        best = min(candidates, key=lambda s: order.get(s, 999))
    scores = {sid: (1.0 if sid == best else round(max(0.1, 0.9 - 0.05 * order.get(sid, 20)), 3))
              for sid in candidates}
    return best, scores


def choose(out: str, candidates: list[str], rank: list[str], preferred: str | None = None,
           seed: str = "", rng: random.Random | None = None) -> tuple[str | None, dict]:
    """Strategy selection (delegates to clean LLM-driven choice)."""
    return choose_llm(candidates, rank, preferred)


def note_choice(out: str, attempt: int, sid: str) -> None:
    def fn(d):
        d["used"][str(attempt)] = {"strategy": sid,
                                   "context": d["contexts"].get(sid) or first_context()}
    _update(out, fn)


def observe(out: str, sid: str, attempt: int, earlier: list[int], level: int | None) -> float:
    """After the judge: credit the attempt's verified progress and update the strategy's context."""
    r = reward(out, attempt)
    ctx = context_after(out, attempt, earlier, level)

    def fn(d):
        used = d["used"].get(str(attempt), {}).get("context") or first_context()
        if not any(o["attempt"] == attempt for o in d["observations"]):
            d["observations"].append({"attempt": attempt, "strategy": sid, "x": vector(used), "reward": r})
        d["contexts"][sid] = ctx
    _update(out, fn)
    return r


def summary(out: str, seed: str = "") -> dict:
    obs = observations(out, seed)
    return {"mode": "llm", "n": len(obs), "weights": {}}
