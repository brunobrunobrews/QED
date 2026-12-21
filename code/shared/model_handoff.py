"""Project-local notes for the next dispatch after a confirmed model switch."""
from shared import prompt_text
import json
from pathlib import Path
import uuid

from shared.locks import replace_file


def save(root, role, provider, model, summary):
    folder = Path(root) / ".qed-handoffs"
    folder.mkdir(exist_ok=True)
    token = uuid.uuid4().hex
    temp = folder / (token + ".tmp")
    temp.write_text(json.dumps(dict(provider=provider, model=model, summary=summary, id=token)), "utf8")
    replace_file(temp, folder / (role + ".json"))


def role_for(config, handle):
    if not handle:
        return None
    from shared import roles
    if handle == "loose_prover":
        handle = "key_prover"
    if handle in roles.SPECIALISTS or handle == "key_prover":
        agent = roles.raw(config, handle)
        if agent.get("model") or agent.get("provider") and not agent.get("tier"):
            return None
        return agent.get("tier") or roles.raw({}, handle).get("tier")
    decomp = config.get("decomposition") or {}
    if handle in ("literature_survey", "proof_summary", "proof_writeup"):
        agent = (config.get("pipeline") or {}).get(handle) or {}
        if agent.get("model") or agent.get("enabled") is False:
            return None
        return agent.get("tier") or ("architect" if handle == "proof_writeup" and "provider" not in agent else None)
    if handle == "escalated_verifier":
        if (decomp.get("models") or {}).get(handle):
            return decomp["models"][handle].get("tier")
        return (decomp.get("verification_cascade") or {}).get("escalate_tier", "architect")
    if handle.startswith("strategist_"):
        seats = (decomp.get("strategist") or {}).get("models") or []
        index = int(handle[-1]) - 1
        role = handle if index < len(seats) and (seats[index] or {}).get("model") else "strategist"
    elif handle.startswith("loose_"):
        key = handle.removeprefix("loose_")
        default = "strategist" if key == "prover" else "architect"
        agent = (config.get("loose") or {}).get(key) or {}
        role = None if agent.get("model") else agent.get("tier") or (None if "provider" in agent else default)
    elif handle in config.get("agent_pins", []):
        role = ((decomp.get("models") or {}).get(handle) or {}).get("tier")
    else:
        default = {"strategist": "orchestrator", "strategy_judge": "strategist",
                   "detail_prover": "worker"}.get(handle, "architect")
        role = ((decomp.get("models") or {}).get(handle) or {}).get("tier", default)
    return "orchestrator" if handle == "strategist" and role == "strategist" else role


def publish(root, run_id, role, provider, model, effort, timing="immediate"):
    folder = Path(root) / ".qed-handoffs"
    folder.mkdir(exist_ok=True)
    path = folder / (role + ".live")
    temp = folder / (uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(dict(run=run_id, provider=provider, model=model, effort=effort,
                                    timing=timing, generation=uuid.uuid4().hex)), "utf8")
    replace_file(temp, path)


def publish_efforts(root, run_id, assignments):
    """Atomic snapshot separate from model switches: no interruption or handoff."""
    folder = Path(root) / ".qed-handoffs"
    folder.mkdir(exist_ok=True)
    temp = folder / (uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(dict(run=run_id, assignments=assignments)), "utf8")
    replace_file(temp, folder / "efforts.json")


def live_effort(root, run_id, handle, provider, model):
    if not root or not run_id or not handle:
        return None
    try:
        data = json.loads((Path(root) / ".qed-handoffs" / "efforts.json").read_text("utf8"))
        if data["run"] == run_id:
            target, name, effort = data["assignments"][handle]
            if target == provider and name == model and effort != "default":
                return effort
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def override(root, run_id, config, handle):
    """Seat overrides outrank inherited tier changes. Explicit agent models stay pinned."""
    if not root or not run_id or not handle:
        return None
    role = role_for(config, handle)
    roles = ["chair"] if handle == "strategist" else [handle]
    if handle == "strategist" and "chair" in config.get("agent_pins", []):
        role = None
    if role and role not in roles and handle not in config.get("agent_pins", []):
        agent = ((config.get("decomposition") or {}).get("models") or {}).get(handle) or {}
        follows_architect = handle in ("single_prover", "structural_verifier", "detailed_verifier")
        if not agent.get("model") or (follows_architect and not agent.get("tier")):
            roles.append(role)
    for key in roles:
        try:
            data = json.loads((Path(root) / ".qed-handoffs" / (key + ".live")).read_text("utf8"))
            if data["run"] == run_id:
                return key, data
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return None


def pending(root, config, handle, provider, model, role=None, interrupted=False):
    if handle == "strategist" and (role == "chair" or "chair" in config.get("agent_pins", [])):
        handle = role = "chair"
    role = role or role_for(config, handle) or handle
    if not root or not role or role not in ("orchestrator", "strategist", "architect", "worker", "librarian", handle):
        return None
    path = Path(root) / ".qed-handoffs" / (role + ".json")
    try:
        try:
            note = json.loads(path.read_text("utf8"))
        except FileNotFoundError:
            # A faster parallel replacement may already have consumed the shared note.
            if not interrupted:
                return None
            note = json.loads(path.with_suffix(".used").read_text("utf8"))
        if note["provider"] != provider or note["model"] != model:
            return None
        summary = note["summary"] or "No handoff available. Recover from saved checkpoints."
        return path, note["id"], (
            "\n\n" + prompt_text.load("shared/model_switch", handoff_id=note['id']) + "\n" + summary + "\n</model_handoff>"
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def consumed(handoff):
    path, token, _ = handoff
    try:
        if json.loads(path.read_text("utf8"))["id"] == token:
            path.replace(path.with_suffix(".used"))
    except (OSError, ValueError, KeyError, TypeError):
        pass
