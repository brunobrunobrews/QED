"""Operator-requested control of the pipeline, carried out by the Chair.

When the operator asks the Chair on the Board, the Chair may answer with
one ``qed-control`` block. It can convene the strategist panel, move a branch to
another step of its attempt, change a whitelisted setting, or grant plans. The
block is offered only in replies to the operator, never in the pipeline's own
Chair calls, and the Harness validates every action before it takes effect.

Rounds and jumps are recorded in ``strategies/status.json`` and carried out by the
running branch at its next checkpoint (or at the next Continue). Settings are
applied by the server through the same path as the settings screen.
"""
import json
import re
import uuid

import settings
import strategies

BLOCK = re.compile(r"^```qed-control[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)

ROUNDS = ("REFRAME", "EXPAND")
# Where a branch can go next, and what the resume point becomes.
JUMPS = {
    "revise_plan": "Revise the current plan with the latest verification feedback",
    "new_plan": "Start a new attempt: the strategy judge rules, then a fresh plan",
    "prove": "Write a new proof of the current plan",
    "verify": "Verify the current proof again from the start",
}
# Setting -> (lowest, highest) for integers, or the allowed values.
SETTINGS = {
    "max_decompositions": (1, 50),
    "max_revisions": (1, 10),
    "max_proof_attempts": (1, 10),
    "max_strategies_tried": (0, 100),
    "branches": (1, 8),
    "strategist_count": (1, 5),
    "stagnation_after": (0, 20),
    "max_reframes": (0, 50),
    "max_expansions": (0, 20),
    "attempts_per_strategy": (1, 10),
    "auto_plan_budget": (True, False),
    "hitl_mode": ("auto", "hitl"),
}
QUICK = ("max_decompositions", "max_revisions", "max_proof_attempts", "max_strategies_tried",
         "branches", "strategist_count", "auto_plan_budget", "hitl_mode")
LEGACY_LIMITS = {"max_decompositions", "max_revisions", "max_proof_attempts", "max_strategies_tried",
                 "auto_plan_budget", "attempts_per_strategy", "max_expansions", "max_reframes"}
MAX_ACTIONS = 6


def instructions(out, config, branches_now):
    """What the Chair may do for the operator in this reply."""
    if settings.harness_mode(config) == "loose" or not settings.strategist(config)["enabled"]:
        return ""
    current = _current(out, config)
    managed = settings.research(config)["quota_only"]
    offered = [k for k in SETTINGS if not managed or k not in LEGACY_LIMITS]
    return (
        "\n\nOperator controls. Use these ONLY to carry out something the operator asked for in this "
        "message or earlier in this conversation. Never use them on your own initiative or to answer "
        "a question. To act, append one fenced qed-control JSON block on separate lines:\n"
        '```qed-control\n{"actions":[{"do":"convene","mode":"REFRAME"}],"reason":"operator asked for one more panel review"}\n```\n'
        "Actions (at most " + str(MAX_ACTIONS) + "):\n"
        '- {"do":"convene","mode":"REFRAME"|"EXPAND"}: gather the full strategist panel now. REFRAME '
        "questions the assumptions the failed routes share; EXPAND adds routes. Caps and the stagnation "
        "count do not apply.\n"
        '- {"do":"jump","branch":"b1","to":STEP}: move a branch to another step of its attempt. Steps: '
        + json.dumps(JUMPS) + ". The branch finishes its current agent call first.\n"
        '- {"do":"set","key":KEY,"value":VALUE}: change a setting. Current values and bounds: '
        + json.dumps({k: {"now": current.get(k), "allowed": list(SETTINGS[k])} for k in offered}) + ".\n"
        + ("Chair reviews and quota brakes govern spending. Plans, edits and retries have no budget.\n" if managed else
           '- {"do":"grant_plans","branch":"b1","plans":N}: give the branch\'s current strategy N more plans (1 to 50).\n')
        + "Branches now: " + json.dumps(branches_now) + ". To switch a branch's strategy use the qed-strategy "
        "block instead. The Harness validates each action and reports what it applied. Do not claim an "
        "action has happened."
    )


def _current(out, config):
    plans = settings.plans(out, config)
    strat = settings.strategist(config, out)
    return {**{k: plans.get(k) for k in ("max_decompositions", "max_revisions", "max_proof_attempts",
                                         "max_strategies_tried", "auto_plan_budget")},
            **{k: strat[k] for k in settings.REVIEW_KEYS},
            "branches": settings.branches(out, config), "strategist_count": settings.strategist_count(out, config),
            "hitl_mode": settings.approval(out, config)["mode"]}


def parse(reply, branches_now):
    """The validated actions and reason of the single qed-control block in ``reply``."""
    blocks = BLOCK.findall(reply or "")
    if len(blocks) != 1:
        raise ValueError("Send exactly one qed-control block.")
    try:
        data = json.loads(blocks[0])
    except ValueError:
        raise ValueError("The qed-control block is not valid JSON.") from None
    actions, reason = (data.get("actions"), str(data.get("reason") or "").strip()) if isinstance(data, dict) else (None, "")
    if not isinstance(actions, list) or not 1 <= len(actions) <= MAX_ACTIONS or not reason:
        raise ValueError(f"Give 1 to {MAX_ACTIONS} actions and a reason.")
    return [_check(a, branches_now) for a in actions], reason


def _check(a, branches_now):
    if not isinstance(a, dict):
        raise ValueError("Each action must be an object.")
    do = a.get("do")
    if do == "convene":
        mode = str(a.get("mode", "")).upper()
        if mode not in ROUNDS:
            raise ValueError("convene needs mode REFRAME or EXPAND.")
        return {"do": do, "mode": mode}
    if do in ("jump", "grant_plans"):
        branch = a.get("branch")
        if branch not in branches_now:
            raise ValueError(f"{branch or 'That branch'} is not an active branch "
                             f"({', '.join(branches_now) or 'none'}).")
        if do == "jump":
            if a.get("to") not in JUMPS:
                raise ValueError(f"jump needs one of: {', '.join(JUMPS)}.")
            return {"do": do, "branch": branch, "to": a["to"]}
        plans = a.get("plans")
        if type(plans) is not int or not 1 <= plans <= 50:
            raise ValueError("grant_plans needs 1 to 50 plans.")
        return {"do": do, "branch": branch, "plans": plans}
    if do == "set":
        key, value = a.get("key"), a.get("value")
        if key not in SETTINGS:
            raise ValueError(f"{key} cannot be changed here.")
        allowed = SETTINGS[key]
        if isinstance(allowed[0], bool):
            ok = isinstance(value, bool)
        elif isinstance(allowed[0], str):
            ok = value in allowed
        else:
            ok = type(value) is int and allowed[0] <= value <= allowed[1]
        if not ok:
            numeric = isinstance(allowed[0], int) and not isinstance(allowed[0], bool)
            raise ValueError(f"{key} must be " + (f"{allowed[0]} to {allowed[1]}." if numeric
                                                  else " or ".join(map(str, allowed)) + "."))
        return {"do": do, "key": key, "value": value}
    raise ValueError(f"Unknown action {do!r}.")


# ---------------------------------------------------------------------------
# Requests the runner carries out
# ---------------------------------------------------------------------------

def request_round(out, mode, reason):
    strategies._update(out, lambda st: st.setdefault("requested_rounds", []).append(
        {"id": uuid.uuid4().hex, "mode": mode, "reason": reason}))


def requested_round(out):
    rounds = strategies._load_status(out).get("requested_rounds") or []
    return rounds[0] if rounds else None


def finish_round(out, rid):
    strategies._update(out, lambda st: st.update(
        requested_rounds=[r for r in st.get("requested_rounds") or [] if r["id"] != rid]))


def request_jump(out, branch, to, reason):
    strategies._update(out, lambda st: st.setdefault("jumps", {}).update(
        {branch: {"id": uuid.uuid4().hex, "to": to, "reason": reason}}))


def pending_jump(out, branch):
    return (strategies._load_status(out).get("jumps") or {}).get(branch) if branch else None


def take_jump(out, branch):
    """Remove and return this branch's jump, once."""
    taken = []
    strategies._update(out, lambda st: taken.append((st.get("jumps") or {}).pop(branch, None)))
    return taken[0]
