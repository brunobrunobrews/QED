"""Advisory comparisons of successive plans for the same strategy."""
from pathlib import Path
import re

import yaml

from modes.tight import attempt_store
from shared import board
from shared import private_review
from modes.tight import strategies


def previous(out, stage, work):
    """Use the immediately preceding revision, or the last completed plan on this route."""
    match = re.fullmatch(r"plan-([1-9]\d*)", stage)
    if not match or not isinstance(work, dict) or not isinstance(work.get("plan"), dict):
        return None
    attempt, revision, route = int(match[1]), work.get("revision"), work.get("route")
    if type(revision) is not int or revision < 1 or not isinstance(route, str) or not route:
        return None
    old_attempt = attempt
    old_revision = revision - 1
    if not old_revision:
        assignments = strategies.assignments(out)
        earlier = [n for n in attempt_store.attempts(out)
                   if n < attempt and assignments.get(str(n)) == route]
        if not earlier:
            return None
        old_attempt = max(earlier)
        revisions = attempt_store.numbered(attempt_store.attempt_dir(out, old_attempt), "revision_")
        if not revisions:
            return None
        old_revision = revisions[-1]
    folder = Path(attempt_store.revision_dir(out, old_attempt, old_revision))
    try:
        plan = yaml.safe_load((folder / "decomposition.yaml").read_text("utf8"))
        if (not isinstance(plan, dict) or not isinstance(plan.get("steps"), list) or not plan["steps"]
                or plan.get("attempt", old_attempt) != old_attempt
                or plan.get("revision", old_revision) != old_revision):
            return None
        proofs = attempt_store.numbered(folder, "proof_")
        evidence = {}
        if proofs:
            proof = folder / f"proof_{proofs[-1]}"
            for name in ("regulator_decision.md", "structural_verification.md", "key_prover_response.md"):
                if (proof / name).is_file():
                    evidence[name] = (proof / name).read_text("utf8").strip()
        if old_attempt != attempt and not evidence:
            return None
    except (OSError, UnicodeError, yaml.YAMLError):
        return None
    return dict(attempt=old_attempt, revision=old_revision, route=route, plan=plan,
                proof=proofs[-1] if proofs else None, evidence=evidence)


def comparison(stage, work, prior, answer):
    """The Harness owns all addresses. Model labels cannot change proof state."""
    def ids(plan):
        return {s["id"] for s in plan.get("steps", []) if isinstance(s, dict) and isinstance(s.get("id"), str)}

    before, after = ids(prior["plan"]), ids(work["plan"])
    changes = []
    raw = answer.get("repairs")
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        fields = ("before", "after", "assessment", "confidence", "obligation", "remaining",
                  "reusable", "implication", "why")
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in fields):
            continue
        if (item["before"] not in before or item["after"] not in after
                or item["assessment"] not in ("strengthens", "weakens", "resolves", "reformulates",
                                              "incomparable", "unclear")
                or item["confidence"] not in ("low", "medium", "high")):
            continue
        changes.append({k: item[k].strip() for k in fields})
    if not changes:
        return None
    return dict(route=work["route"], previous_attempt=prior["attempt"], previous_revision=prior["revision"],
                attempt=int(stage.split("-")[1]), revision=work["revision"], changes=changes)


def report(out, repair):
    """One Board dispatch per transition, replayable after a checkpoint or interrupted delivery."""
    from shared import family_chair
    source = Path(out).resolve()
    recipients = [source]
    try:
        root, _ = family_chair.authority(source)
        if root != source:
            recipients.append(root)
    except ValueError:
        pass  # A detached project cannot send evidence to a former parent.
    a, r = repair["attempt"], repair["revision"]
    old = f"attempt {repair['previous_attempt']} revision {repair['previous_revision']}"
    title = f"Cartographer · {source.name} · {repair['route']} · {old} → attempt {a} revision {r}"
    lines = [title, "For the Family Orchestrator. Advisory comparison only. Independent verification still applies."]
    for change in repair["changes"]:
        lines.append(f"{change['before']} → {change['after']} · {change['assessment']} "
                     f"({change['confidence']} confidence)\n"
                     f"Prior obligation — {change['obligation']}\n"
                     f"Still required — {change['remaining']}\n"
                     f"Reusable result — {change['reusable']}\n"
                     f"New implication — {change['implication']}\n"
                     f"Reason — {change['why']}")
    receipt = "cartographer-repairs/" + private_review.digest([source.name, repair])
    for target in recipients:
        board.post(str(target), "cartographer", "\n\n".join(lines), to=["strategist", "human"],
                   refs=[f"{source.name}/graph-plan-{a}"], parse_mentions=False,
                   context=dict(chair_dispatch=receipt, project=source.name, route=repair["route"],
                                attempt=a, revision=r))
