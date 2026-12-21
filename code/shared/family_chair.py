"""Resource authority for a Tight project tree. Proof work stays in its own project."""
from __future__ import annotations

from shared import prompt_text
from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
import re

import yaml

from shared import board
from shared import knowledge
from shared import private_review
from shared import roles
from shared import safe_stop
from shared import settings
from shared import subprojects as sp


def orientation(cfg, root):
    from shared import dialogue
    roles = dialogue.specialties(cfg, root)
    return prompt_text.load("tight/orchestrator/tight_pipeline",
                            prover_mode=settings.prover_mode(cfg),
                            residency="on" if settings.research(cfg, root)["prover_residency"] else "off",
                            specialists="\n".join(f"- {k} — {v}" for k, v in roles.items()))


def mandate(cfg, root):
    return prompt_text.load("tight/orchestrator/family") + "\n\n" + orientation(cfg, root)


def authority(out):
    """Resolve only reciprocal, active links. A detached child cannot elect itself."""
    path = Path(out).resolve()
    root = next(knowledge.family(path))
    chain, seen = [], set()
    while (path / "subproject_origin.json").exists():
        info = sp.origin(path)
        if not info or path in seen or path == root:
            raise ValueError("No current Family Orchestrator for this delegation.")
        seen.add(path)
        parent = Path(info["parent"]).resolve()
        row = next((r for r in sp.requests(parent) if r["id"] == info["request"]
                    and r["state"] == "started" and knowledge._attached(parent, r) == path), None)
        if not row:
            raise ValueError("The parent no longer authorizes this delegation.")
        chain.append(dict(parent=parent.name, child=path.name, request=row["id"],
                          strategy=row["strategy"], step=row["step"], attempt=row["attempt"],
                          reduction=(row.get("justification") or {}).get("reduction") or row["context"],
                          stop_if=(row.get("funding") or {}).get("stop_if")))
        path = parent
    if path != root:
        raise ValueError("The family changed during resolution.")
    return root, list(reversed(chain))


def config_for(root):
    # Same fallback order as the Harness for projects predating project_config.
    # Never silently substitute the requesting child's model for the root.
    for name in ("project_config.yaml", "ui_run_config.yaml", "config_used.yaml"):
        path = root / name
        if path.is_file():
            cfg = yaml.safe_load(path.read_text("utf8"))
            if isinstance(cfg, dict) and cfg:
                return cfg
            break
    raise ValueError("The Family Orchestrator configuration is unavailable.")


def human_review(out, config):
    root, chain = authority(out)
    return (settings.approval(out, config)["mode"] == "hitl" or
            bool(chain and settings.approval(root, config_for(root))["mode"] == "hitl"))


def resources(out):
    return dict(family=knowledge.overview(out))


# Old Board posts, review reasons and user guidance can quote obsolete meter readings.
# Keep unrelated mathematical percentages intact.
_METER = re.compile(r"\b(?:quota|weekly (?:usage|reserve|budget|limit)|brake|usage limit|tokens? left)\b", re.I)
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s*%")


def without_meters(text):
    def redact(match):
        nearby = text[max(0, match.start()-90):match.end()+90]
        return "[meter hidden]" if _METER.search(nearby) else match[0]
    return _PERCENT.sub(redact, text)


def child_briefs(root):
    briefs = []
    for parent in knowledge.visible(root):
        for path in (parent / "research").glob("teacher-child-*.json"):
            if not path.is_symlink() and knowledge.current_brief(parent, data := sp.read_object(path)):
                briefs.append((path.stat().st_mtime_ns, dict(data, parent=parent.name)))
    return [data for _, data in sorted(briefs, key=lambda pair: -pair[0])]


async def brief_children(out, config, tracker, branch):
    """Run in the released parent slot, including after a stopped parent's Continue."""
    parent = Path(out).resolve()
    for row in sp.requests(parent):
        if sp.slot(row) != (branch or "b1") or row["state"] in sp.WAITING:
            continue
        key = knowledge.conclusion(parent, row)
        if not key:
            continue
        path = knowledge.folder(parent) / f"teacher-child-{row['id']}.json"
        saved = sp.read_object(path)
        if not all(saved.get(k) == v for k, v in key.items()):
            saved = {}
        if saved.get("delivered"):
            continue
        root, chain = authority(parent)
        if not saved:
            packet = knowledge.child_packet(parent, row, key, root)
            result = await private_review.ask(out, config, tracker, "teacher", prompt_text.load("roles/teacher#child"), packet)
            fields = ("learned", "warning", "implications", "next_test")
            saved = dict(key, **{k: result[k] for k in fields}, omitted=packet["omitted"])
        if authority(parent) != (root, chain) or not knowledge.current_brief(parent, saved):
            continue
        sp.write(path, saved)
        message = (f"Teacher briefing for the Family Orchestrator · {parent.name} · {row['strategy']} "
                   f"{row['step']} ({key['outcome']})\nSources in {key['child']}. "
                   "Check the original evidence before reuse.\n\n"
                   f"{saved['learned']}\n\n"
                   f"Limits and failed tests\n{saved['warning']}\n\n"
                   f"Implications for the parent\n{saved['implications']}\n\n"
                   f"Suggested test\n{saved['next_test']}")
        if saved.get("omitted"):
            message += f"\n\n{len(saved['omitted'])} sources omitted. See the Knowledge Bank for IDs."
        for recipient in dict.fromkeys((parent, root)):
            board.post(str(recipient), "teacher", message, to=["strategist", "human"],
                       refs=[f"{parent.name}/{path.stem}"], parse_mentions=False,
                       context={"chair_dispatch": "child-brief/" + private_review.digest(key)})
        sp.write(path, dict(saved, delivered=True))


def context(out, root, chain, event):
    history = knowledge.folder(root) / "allocations"
    recent = sorted(history.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[:8]
    evidence = []
    for link in chain:
        folder = root.parent / link["parent"] / "research"
        n = link["attempt"]
        teacher = sp.read_object(folder / f"teacher-{n}.json")
        graph = sp.read_object(folder / f"graph-plan-{n}.json")
        evidence.append(dict(source=link["parent"], attempt=n,
            teacher={k: teacher.get(k) for k in ("learned", "warning", "next_test")},
            test=graph.get("test"), dependencies=[e for e in graph.get("edges", [])
                if link["step"] in str(e)][:5]))
    return dict(root=root.name, requester=Path(out).resolve().name, event=event,
                original_theorem=sp.read(root / "problem.tex"), brief=board.brief(root),
                chain=chain, evidence=evidence, child_briefings=child_briefs(root)[:3],
                recent=[sp.read_object(p) for p in recent])


@asynccontextmanager
async def _seat(root):
    # A dedicated OS-backed reservation, independent of project data locks.
    # Waiters stay interruptible and a dead worker cannot strand the seat.
    db = sqlite3.connect(knowledge.folder(root) / "family-chair.sqlite", timeout=0)
    try:
        while True:
            try:
                db.execute("BEGIN EXCLUSIVE")
                break
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                    raise
                await safe_stop.delay(0.25)
        yield
    finally:
        db.close()


async def consult(out, config, tracker, event, task, packet):
    """Use the root Orchestrator model while retaining the caller's slot, stop and usage ledger."""
    root, chain = authority(out)
    state = private_review.CURRENT_STATE.get()
    branch = state.branch if state and Path(state.output_dir).resolve() == Path(out).resolve() else None
    async with sp.branch_slot(out, branch), _seat(root):
        await safe_stop.checkpoint()
        if authority(out) != (root, chain):
            raise ValueError("Delegation changed before family review.")
        cfg = config_for(root) if chain else config
        family = (dict(requester=Path(out).name,event=event) if knowledge.independent(out)
                  else context(out, root, chain, event))
        seat = roles.agent(cfg, "strategist")
        family["model"] = {k: seat.get(k) for k in ("provider", "model", "reasoning_effort")}
        from modes.tight import research_landscape
        from modes.tight import institution
        data = dict(packet, allocation=family, resources=resources(out),
                    history_matches=institution.recall(out, packet),
                    portfolio=research_landscape.portfolio(out))
        answer = await private_review.ask(out, cfg, tracker, "chair", mandate(cfg, out if knowledge.independent(out) else root) + "\n" + task, data)
        await safe_stop.checkpoint()
        if authority(out) != (root, chain):
            raise ValueError("Delegation changed during family review.")
        receipt = dict(project=family["requester"], event=event, key=packet.get("key"),
                       model=family["model"],
                       **{k: answer[k] for k in ("action", "kind", "reason", "test", "stop_if", "survived", "obstacle", "resume_when")
                          if isinstance(answer.get(k), str)})
        folder = knowledge.folder(root) / "allocations"
        folder.mkdir(exist_ok=True)
        sp.write(folder / (private_review.digest([data, receipt]) + ".json"), receipt)
        if chain:
            board.post(str(root), "strategist", f"Family Orchestrator review · {family['requester']} · {event}\n"
                       f"{receipt.get('action', 'incomplete')} · {receipt.get('reason', 'No rationale supplied.')}",
                       to=["human"], type="event", parse_mentions=False)
        return answer


async def delegate(out, config, tracker, payload, **options):
    """The root Orchestrator already owns its own proposals. Descendants must consult it."""
    root, chain = authority(out)
    grant = None
    if chain:
        if not isinstance(payload, dict) or not all(isinstance(v, str) for v in payload.values()):
            raise ValueError("Expected a theorem proposal with text fields.")
        sid, step = (payload.get(k, "").strip().upper() for k in ("strategy", "step"))
        if sp.canonical(payload.get("theorem", "")) in ("", sp.canonical(sp.read(root / "problem.tex"))):
            raise ValueError("A new delegation needs a distinct theorem.")
        sp.chair_case(payload, step)
        _, selected, attempt, revision = sp.packet(out, sid, step, for_delegation=True)
        for row in sp.requests(out):
            if ((row["strategy"], row["attempt"]) == (sid, attempt)
                    and row["state"] in sp.WAITING | {"returned", "reopened"}):
                return row, False
        if options.get("expected") and options["expected"] != (sid, step):
            raise ValueError("The Orchestrator named a different strategy or step.")
        packet = dict(key=f"{sid}-{attempt}-{revision}-{step}", proposal=payload, step=selected,
                      theorem=sp.read(Path(out, "problem.tex")),
                      teacher=sp.read_object(knowledge.folder(out)/f"teacher-{attempt}.json"),
                      graph=sp.read_object(knowledge.folder(out)/f"graph-plan-{attempt}.json"))
        answer = await consult(out, config, tracker, "nested delegation",
            prompt_text.load("tight/orchestrator/delegation#nested"), packet)
        if answer.get("action") != "authorize" or not all(
                isinstance(answer.get(k), str) and answer[k].strip() for k in ("reason", "stop_if")):
            raise ValueError("Family Orchestrator withheld funding. " + str(answer.get("reason", "")))
        grant = dict(root=root.name, request=chain[-1]["request"], attempt=attempt, revision=revision,
                     reason=answer["reason"], stop_if=answer["stop_if"])
        options["review"] = options.get("review", False) or human_review(out, config)
    return sp.propose(out, config, "strategist", payload, funding=grant, **options)
