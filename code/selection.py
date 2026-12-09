"""Choosing the next strategy from the strategy judge's verdicts, learned
per project (linear Thompson sampling).

Each candidate strategy is described by a context vector:

- the judge's **gap level** for its last attempt, grouped as
  actionable (1-2), open (3-4) or closed (5-6), or "first attempt" for a
  strategy not tried yet (unparseable levels count as open);
- three measures taken from the plan graph and the verifiers, with no one
  asked:
  - ``dependents``: share of the plan's steps that depend, directly or not,
    on a failing step (a gap at the root weighs more than one at a leaf);
  - ``recurrence``: how often the same failing claim already failed in
    earlier attempts of this strategy (0, 1/3, 2/3, 1);
  - ``verified``: share of the plan the detailed verifier passed, key steps
    counting double.

The model predicts the **reward of the next attempt** as a linear function
of the context. The reward comes from the verifiers, never from the judge
(a judge that also scored success would be learning to agree with itself):
1 for a verified proof; otherwise up to 0.8 for verified material, i.e. the
verified share of the attempt's plan plus a little for a verified bank entry.

Learning is Bayesian linear regression with a weak prior (worth about one
observation; its means encode "actionable gaps resolve more often than open
ones"). Each decision draws one weight vector from the posterior and picks
the candidate with the highest predicted reward: well-known contexts give
stable draws (exploit), little-known ones give spread-out draws and are
sometimes chosen (explore). Ties go to the regulator's pick, then to the
strategist's ranking.

Memory is per project (``<out>/strategies/selection.json``); a project may
start from another project's observations (``selection_seed``).
"""

from __future__ import annotations

import difflib
import json
import math
import os
import random
import re

import yaml

from board import _Lock

FEATURES = ("first", "actionable", "open", "closed", "dependents", "recurrence", "verified")
PRIOR_MEAN = (0.4, 0.6, 0.35, 0.05, 0.0, 0.0, 0.0)
PRIOR_VAR = 0.1      # per weight; about one observation's worth against NOISE_VAR
NOISE_VAR = 0.1
_RNG = random.Random()   # tests may seed it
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


_ROW = re.compile(r"^\|\s*(STEP[\w.-]*|GOAL)\s*\|(.*)$", re.M)


def _step_verdicts(proof_dir: str) -> dict[str, str]:
    """Step id -> PASS/FAIL/UNCERTAIN from the detailed report's step table
    (the full pass if present, else the screening pass)."""
    for name in ("detailed_verification.md", "screen_detailed_verification.md"):
        text = _read(os.path.join(proof_dir, name))
        out = {}
        for sid, rest in _ROW.findall(text):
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


def attempt_facts(out: str, attempt: int) -> dict:
    """What the plan graph and the verifiers say about an attempt."""
    att = os.path.join(out, "decomposition", f"attempt_{attempt}")
    rev = _latest(att, "revision_")
    if not rev:
        return {"accepted": False, "verified": 0.0, "dependents": 0.0, "failing": []}
    steps = _plan(rev)
    prf = _latest(rev, "proof_")
    verdicts = _step_verdicts(prf) if prf else {}
    final = _read(os.path.join(prf, "detailed_verification.md")) if prf else ""
    accepted = bool(re.search(r"Overall Verdict:?\**\s*:?\s*\**\s*PASS", final, re.I))
    weight = {s: (2 if v["key"] else 1) for s, v in steps.items()}
    total = sum(weight.values()) or 1
    verified = sum(weight[s] for s, v in verdicts.items() if v == "PASS" and s in weight) / total
    failing = [] if accepted else _failing(prf, verdicts, steps) if prf else []
    return {"accepted": accepted, "verified": round(min(1.0, verified), 3),
            "dependents": _dependents_share(steps, failing),
            "failing": [steps[s]["statement"] for s in failing if s in steps]}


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


# --- learning --------------------------------------------------------------------

def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c and m[c][c]:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _inverse(a: list[list[float]]) -> list[list[float]]:
    n = len(a)
    cols = [_solve(a, [1.0 if i == j else 0.0 for i in range(n)]) for j in range(n)]
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def _cholesky(a: list[list[float]]) -> list[list[float]]:
    n = len(a)
    l = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = sum(l[i][k] * l[j][k] for k in range(j))
            l[i][j] = math.sqrt(max(a[i][i] - s, 1e-12)) if i == j else (a[i][j] - s) / l[j][j]
    return l


def observations(out: str, seed: str = "") -> list[dict]:
    obs = list(load(out)["observations"])
    if seed and os.path.isdir(seed):
        obs += load(seed)["observations"]
    return obs


def posterior(obs: list[dict]) -> tuple[list[float], list[list[float]]]:
    """Mean and covariance of the weights given the observations."""
    n = len(FEATURES)
    prec = [[(1 / PRIOR_VAR if i == j else 0.0) for j in range(n)] for i in range(n)]
    rhs = [m / PRIOR_VAR for m in PRIOR_MEAN]
    for o in obs:
        x = o["x"]
        for i in range(n):
            rhs[i] += x[i] * o["reward"] / NOISE_VAR
            for j in range(n):
                prec[i][j] += x[i] * x[j] / NOISE_VAR
    cov = _inverse(prec)
    return _solve(prec, rhs), cov


def predicted(ctx: dict, mean: list[float]) -> float:
    return sum(w * x for w, x in zip(mean, vector(ctx)))


def choose(out: str, candidates: list[str], rank: list[str], preferred: str | None = None,
           seed: str = "", rng: random.Random | None = None) -> tuple[str | None, dict]:
    """Thompson draw over the candidates; returns (strategy, scores)."""
    if not candidates:
        return None, {}
    rng = rng or _RNG
    mean, cov = posterior(observations(out, seed))
    chol = _cholesky(cov)
    z = [rng.gauss(0, 1) for _ in FEATURES]
    w = [m + sum(chol[i][k] * z[k] for k in range(len(z))) for i, m in enumerate(mean)]
    ctxs = load(out)["contexts"]
    scores = {sid: round(sum(a * b for a, b in zip(w, vector(ctxs.get(sid) or first_context()))), 4)
              for sid in candidates}
    order: dict[str, int] = {}
    for i, sid in enumerate(rank):
        order.setdefault(sid, i)
    best = max(candidates, key=lambda s: (scores[s], s == preferred, -order.get(s, 999)))
    return best, scores


# --- bookkeeping called by the orchestrator --------------------------------------

def note_choice(out: str, attempt: int, sid: str) -> None:
    def fn(d):
        d["used"][str(attempt)] = {"strategy": sid,
                                   "context": d["contexts"].get(sid) or first_context()}
    _update(out, fn)


def observe(out: str, sid: str, attempt: int, earlier: list[int], level: int | None) -> float:
    """After the judge: credit the attempt's reward to the context it was
    chosen with, and compute the strategy's new context."""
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
    mean, cov = posterior(obs)
    return {"n": len(obs), "weights": {f: (round(m, 3), round(math.sqrt(max(cov[i][i], 0)), 3))
                                       for i, (f, m) in enumerate(zip(FEATURES, mean))}}
