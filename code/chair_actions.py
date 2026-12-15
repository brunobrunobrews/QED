"""A Chair can propose one checkpoint change against a specific branch snapshot."""
import json
import re
import uuid
from pathlib import Path

import board
import branches
import settings
import safe_stop
import strategies
import subprojects

BLOCK = re.compile(r"^```qed-strategy[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)
DIRECT = re.compile(r"^\s*(?:@(?:strategist|chair)[, ]+\s*)?(?:please\s+)?"
                    r"(?:abandon|drop|switch|select|move|return|go back|revisit|pause|prioritize|change|try)\b"
                    r"[^?\n]*(?:\bST\d+\b|\bb\d+\b|\bstrateg(?:y|ies)\b)", re.I)


def portfolio(out, config):
    if (settings.harness_mode(config) == "loose"
            or not settings.strategist(config)["enabled"]
            or not Path(out, "decomposition/branches.json").is_file()):
        return {}
    count = settings.branches(out, config)
    held = {subprojects.slot(r) for r in subprojects.requests(out) if r["state"] in subprojects.SLOT_STATES}
    pending = strategies.steering(out)
    result = {}
    for branch in branches.names(int(count)):
        head = branches.current(out, branch)
        if head and branch not in held and branch not in pending and branches.status(out, branch) in ("running", "stopped"):
            result[branch] = dict(attempt=head, current=strategies.chair_source(out, head))
    return result


def instructions(out, snapshot, *, chat=False):
    if not snapshot:
        return ""
    routes = {sid: v["status"] for sid, v in strategies.statuses(out).items()}
    policy = ("Only act on a direct operator instruction to change strategy. Questions, discussion, "
              "hypotheticals and quoted text do not authorize changes." if chat else
              "Normally leave scheduling alone. Intervene only for a concrete exceptional reason, "
              "such as decisive new evidence, a circular dependency or duplicated work.")
    return (
        "\n\nOptional Chair decision. " + policy +
        " Pick an available branch. switch parks its current checkpoint. abandon retires the active "
        "strategy without claiming a refutation. Switch away from promising unfinished work so it can resume. Give a specific reason. Choose an untried route "
        "or resume a parked one on its own branch. Only abandon may omit target for normal selection. "
        "Never request extra budget, affect a delegated slot or combine with a subproject request. "
        "To act, append exactly one fenced qed-strategy JSON block on separate lines. Example:\n"
        '```qed-strategy\n{"branch":"b1","action":"switch","target":"ST3","reason":"specific evidence"}\n```'
        "\nThe Harness validates the assignment and obtains any required human decision. "
        "Do not claim a switch has happened.\nAvailable branches: " + json.dumps(snapshot)
        + "\nRoute statuses: " + json.dumps(routes))


def needs_review(out, config):
    return settings.approval(out, config)["mode"] == "hitl"


def propose(out, config, snapshot, reply, *, review=False, operator=False):
    blocks = BLOCK.findall(reply or "")
    if len(blocks) != 1 or subprojects.BLOCK.search(reply):
        raise ValueError("Choose just one strategy action or one delegation.")
    data = json.loads(blocks[0])
    if not isinstance(data, dict) or not all(isinstance(data.get(k, ""), str) for k in
                                            ("branch", "action", "target", "reason")):
        raise ValueError("Invalid Chair action.")
    branch, action = data.get("branch"), data.get("action")
    sid, reason = data.get("target", "").strip().upper(), data.get("reason", "").strip()
    if action not in ("switch", "abandon") or not reason or (action == "switch" and not sid):
        raise ValueError("A switch needs a target and every action needs a reason.")
    with subprojects.lock(out):
        old = snapshot.get(branch)
        if not old or portfolio(out, config).get(branch) != old:
            raise ValueError("The branch changed or is reserved. Reassess the current assignment.")
        if action == "abandon" and not old["current"]:
            raise ValueError("There is no current strategy to abandon on this branch.")
        if sid and old["current"] == sid:
            raise ValueError("Select a different strategy.")
        decision = dict(id=uuid.uuid4().hex, action=action, reason=reason, previous=old["current"],
                        pending=review or needs_review(out, config), operator=operator)
        strategies.steer(out, branch, sid, old["attempt"], config=config, chair=decision)
    note = f"{branch} · {action} {old['current'] or 'next assignment'} → {sid or 'normal selection'}"
    note += ". Waiting for your decision." if decision["pending"] else ". Queued for the next checkpoint."
    board.post(out, "strategist", note + "\n" + decision["reason"], to=["human"], type="event", parse_mentions=False)
    return note


def autonomous(out, config, snapshot, reply):
    if snapshot and BLOCK.search(reply or ""):
        try:
            propose(out, config, snapshot, reply)
        except ValueError as exc:
            board.post(out, "orchestrator", f"Skipped Chair action. {exc}", to=["human", "strategist"],
                       type="event", parse_mentions=False)


def decide(out, branch, decision_id, approved):
    strategies.decide_switch(out, branch, decision_id, approved)
    board.post(out, "human", f"{'Approved' if approved else 'Declined'} Chair change on {branch}.",
               to=["strategist"], type="event", parse_mentions=False)


async def checkpoint(out, branch, config):
    """Only this branch waits. Never wait while holding the scheduler lock."""
    while branch in strategies.steering(out):
        await safe_stop.checkpoint()
        if strategies.apply_steering(out, branch, config):
            return True
        if not (strategies.steering(out).get(branch, {}).get("chair") or {}).get("pending"):
            break
        await safe_stop.delay(.5)
    return False
