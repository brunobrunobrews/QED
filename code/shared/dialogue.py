"""Direct mail and project-local, resumable discussions. No discussion is a proof check."""
from shared import prompt_text
from shared import assignment_directory
import json
import random
import re
from pathlib import Path

from shared import agent_runner
from shared import board
from shared import knowledge
from shared import private_review
from shared import safe_stop
from shared import seminar
from shared import settings
from shared import subprojects as sp


def eligible(cfg, out=None, *, legacy=False):
    count = settings.strategist_count(out, cfg) if out else settings.strategist(cfg)["count"]
    return [role for role in board.ROLES if role not in ("human", "orchestrator", "seminar", "subagent", "network")
            and (legacy or settings.research_mode(cfg) != "hybrid" or role not in board.HYBRID_ALIASES)
            and (not role.startswith("strategist_") or int(role[-1]) <= count)
            and (role != "adversarial" or settings.research(cfg, out)["adversarial"])]


def specialties(cfg, out):
    """Describe only the specialists this project can actually address."""
    from shared import strategist_panel
    available = eligible(cfg, out)
    lenses = strategist_panel.lenses_for_count(sum(h.startswith("strategist_") for h in available))
    result = {}
    for handle in available:
        if handle == "strategist":  # the Orchestrator itself
            continue
        if handle.startswith("strategist_"):
            name, focus = lenses[int(handle[-1]) - 1]
            result[handle] = prompt_text.load("roles/roles#strategist", lens=name, focus=focus)
        else:
            result[handle] = prompt_text.load("roles/roles#" + handle)
    return result


def recipients(out, cfg, full=False):
    """Handles on one line; full lists what each role does, so a sender can tell them apart."""
    roles = eligible(cfg, out)
    jobs = specialties(cfg, out)
    rows = []
    for handle in roles:
        what = prompt_text.load("shared/dialogue#orchestrator") if handle == "strategist" else jobs[handle]
        first = re.split(r"(?<=\.)\s", " ".join(what.split()), maxsplit=1)[0]
        rows.append("- @" + board.public_handle(handle) + "\n  " + first)
    if not full:
        return prompt_text.load("shared/index#recipients",
                                recipients=", ".join("@" + board.public_handle(h) for h in roles))
    return prompt_text.load("shared/dialogue#recipients", recipients="\n".join(rows))


def guidance(out, sender, cfg=None, *, private=False, hybrid_decision=False, live=False):
    key = "shared/dialogue#private" if private else "shared/index#messages"
    if hybrid_decision:
        key = "shared/dialogue#hybrid"
    hints = "" if live else "\n" + prompt_text.load(key) + "\n"  # the mailbox text covers messages
    if not hybrid_decision:
        hints += recipients(out, cfg, full=private) + "\n"  # private calls have no help lookup
    if board.base_handle(sender) == "strategist":
        hints += prompt_text.load("shared/dialogue#interview") + "\n"
    return hints + "Your address: @" + board.public_handle(sender) + "\n"


REQUEST = re.compile(r"```qed-(consult|ping|pollinate|interview)[ \t]*\r?\n(.*?)\r?\n```", re.S)


def command(text):
    """The explicit Board command supplies human authorization for the named conversation."""
    text = re.sub(r"^\s*@(?:chair|orchestrator|strategist)\s+", "", text.strip(), flags=re.I)
    # "/seminar @key_prover @teacher topic": only these participants speak. A role names all
    # of its seats; a seat id (project/role[/branch/route]) names one. Without names, everyone.
    session = re.fullmatch(r"/(?:seminar|conference)\s+((?:@[\w./-]+[ ,\t\n]+)*)(.+)", text, re.S | re.I)
    if session:
        named = re.findall(r"@([\w./-]+)", session[1])
        return "seminar", dict(question=session[2], **({"agents": named} if named else {}))
    poll = re.fullmatch(r"/pollinate(?:\s+(\d+|@\w+(?:[ ,\t\n]+@\w+)+)(?:\s+(.+))?)?", text, re.S | re.I)
    if poll:
        guests = poll[1] or "3"
        group = dict(n=int(guests)) if guests.isdigit() else dict(agents=re.findall(r"@\w+", guests))
        return "pollinate", dict(group, question=poll[2] or "")
    chat = re.fullmatch(r"/interview\s+((?:@\w+[ ,\t\n]+)+)(.+)", text, re.S | re.I)
    if chat:
        return "interview", dict(agents=re.findall(r"@\w+", chat[1]), question=chat[2])
    if re.match(r"/(pollinate|interview|seminar|conference)\b", text, re.I):
        raise ValueError("Use /seminar [@agents] question, /pollinate [count] [topic], /pollinate @teacher @decomposer [topic] "
                         "or /interview @teacher @decomposer question.")


def people(out, cfg, sender, kind, data):
    # Retired interview/pollination transcripts use the original seats.
    # Current Hybrid commands resolve recipients before dispatch in actions.targets.
    available = eligible(cfg, out, legacy=True)
    if kind == "pollinate" and data.get("agents") is not None:
        chosen = _named(data.get("agents"), available, sender)
        if len(chosen) < 2:
            raise ValueError("Name at least two distinct participants.")
        return chosen
    if kind == "pollinate":
        candidates = [h for h in board.directory(out) if board.base_handle(h) in available]
        active = {board.base_handle(h) for h in candidates}
        candidates += [h for h in available if h not in active and h != "strategist"]
        candidates = [h for h in candidates if h != sender and board.base_handle(h) != sender]
        n = data.get("n", 3)
        if type(n) != int or not 2 <= n <= len(candidates):
            raise ValueError(f"Choose between 2 and {len(candidates)} distinct participants.")
        return random.SystemRandom().sample(candidates, n)
    if kind == "interview" and board.base_handle(sender) != "strategist":
        raise ValueError("Only the Orchestrator conducts interviews.")
    return _named(data.get("agents") if kind == "interview" else [data.get("to")], available, sender)


def _named(raw, available, sender):
    """Resolve named participants, in order, once each."""
    if not isinstance(raw, list) or not raw or not all(isinstance(h, str) for h in raw):
        raise ValueError("Name each participant.")
    attendees = []
    for name in raw:
        targets = board.resolve_handles([name])
        if len(targets) != 1 or board.base_handle(targets[0]) not in available or targets[0] == sender:
            raise ValueError("Unknown or unavailable agent: " + name)
        if targets[0] not in attendees:
            attendees.extend(targets)
    return attendees


def context(out, target):
    role = board.base_handle(target)
    rows = [m for m in board.read_all(out) if m["from"] == target or target in m["to"]
            or (m.get("context") or {}).get("call") == target]
    label = assignment_directory.describe(out, only={target}).get(target) if board.address(target) else None
    return dict(role=board.public_handle(role), address=board.public_handle(target),
                assignment=label, recent=board.format_messages(rows[-5:]),
                brief=board.directed_focus(out, role, target))


async def discuss(out, cfg, tracker, sender, kind, data, source, runner=None):
    """Persist the draw and each completed reply before asking another participant."""
    if not isinstance(data, dict):
        raise ValueError("Supply a discussion request.")
    question = data.get("question")
    if kind == "pollinate" and question is None:
        question = ""
    if not isinstance(question, str) or (kind != "pollinate" and not question.strip()):
        raise ValueError("Supply a concrete question.")
    question = question.strip()
    subject = question or "Open exchange"
    key = private_review.digest([sender, kind, data, source])
    path = knowledge.folder(out) / f"finding-{kind}-{key}.json"
    packet = sp.read_object(path)
    if not packet:
        attendees = people(out, cfg, sender, kind, data)
        packet = dict(assignment=dict(kind=kind, question=question, sender=sender, agents=attendees),
                      status="running", steps=[])
        sp.write(path, packet)
    attendees = packet["assignment"]["agents"]
    if packet["status"] == "done":
        return packet["steps"]
    steps = packet["steps"]
    ask = board.post(out, sender, f"{kind.upper()} · {subject}", to=attendees, type="question",
                     parse_mentions=False, context={"chair_dispatch": key + "/question"})
    # Close the circle so even the first speaker can respond to peers.
    order = attendees + (attendees[:1] if kind == "pollinate" else [])
    for i, target in enumerate(order):
        await safe_stop.checkpoint()
        role = board.base_handle(target)
        if i == len(steps):
            section = "answer"
            if kind == "pollinate":
                section = "pollinate" if i else "open_exchange"
            task = prompt_text.load("shared/dialogue#" + section)
            payload = dict(theorem=sp.read(Path(out, "problem.tex")), question=question,
                           sender=board.public_handle(sender), participant=context(out, target), conversation=steps,
                           participants=assignment_directory.describe(out, only={sender, *attendees}),
                           specialty=specialties(cfg, out).get(role, "Orchestrator"),
                           sources=knowledge.search(out, question, limit=3, evidence=False) if question else [])
            instructions = prompt_text.load("shared/dialogue#participant", target=board.public_handle(target), kind=kind, task=task)
            instructions += "\n" + prompt_text.load("shared/observe")
            from shared import provider_sessions
            with agent_runner.activity(handle=role, address=target, mode=kind, task=kind.upper() + " · @" + target,
                                       subject=subject), provider_sessions.restricted(out,target,prefix="qed-talk-") as tmp:
                reply = await private_review.assisted(runner or agent_runner.current(), _planning_root=out,
                    agent_role_cfg=dict(seminar.model(cfg, role), tools=[], permission_mode="plan"),
                    config=cfg, tracker=tracker, working_dir=tmp, instructions=instructions,
                    prompt=json.dumps(payload, ensure_ascii=False), call_name=f"exchange_{kind}_{key[:12]}_{i}")
            from shared import method_observations
            reply = method_observations.collect(out, target, f"{kind}/{key}/{i}", reply)
            steps.append(dict(speaker=target, answer=reply))
            sp.write(path, packet)
        board.post(out, target, steps[i]["answer"], to=[sender, "human"], type="answer",
                   reply_to=ask["id"], parse_mentions=False, context={"chair_dispatch": f"{key}/{i}"})
    sp.write(path, dict(packet, status="done"))
    return steps
