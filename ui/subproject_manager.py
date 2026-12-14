"""Child lifecycle shared by the Harness servers. Only the delegating branch waits."""
import copy
from pathlib import Path
import time

import yaml

import board
import hitl
import projects
import safe_stop
import strategies
import subprojects as sp


def child_path(row):
    return Path(projects.ROOT) / ("subproject-" + row["id"])


def linked(row, parent=None):
    child = child_path(row)
    if child.is_symlink() or child.resolve().parent != Path(projects.ROOT).resolve():
        return False
    info = sp.origin(child)
    return (info.get("request") == row["id"] and (child / "problem.tex").is_file()
            and (parent is None or info["parent"] == str(parent)))


def parent_request(child, *, waiting_only=True):
    """Require a two-way link to a registered project before acting on its records."""
    info = sp.origin(child)
    parent = info.get("parent")
    if parent and parent in projects.all_dirs():
        for r in sp.requests(parent):
            if (r["id"] == info["request"] and r["state"] != "released"
                    and (not waiting_only or r["state"] == "started")
                    and child_path(r).resolve() == Path(child).resolve() and linked(r, parent)):
                return parent, r
    return None, None


def direct_children(parent):
    for row in sp.requests(parent):
        if row["state"] != "released" and linked(row, parent):
            yield str(child_path(row))


def descendants(root):
    """Traverse attached dependencies only. Released children run independently."""
    stack = [str(root)]
    seen = {Path(root).resolve()}
    while stack:
        for child in direct_children(stack.pop()):
            key = Path(child).resolve()
            if key not in seen:
                seen.add(key)
                stack.append(child)
                yield child


def stopping(root):
    """A fast child may exit before a slower ancestor has finished draining calls."""
    seen = set()
    current = str(root)
    while current and current not in seen:
        seen.add(current)
        if safe_stop.requested(current, projects.heartbeat(current).get("switch_run")):
            return True
        current, _ = parent_request(current, waiting_only=False)
    return False


def busy_descendant(root):
    return next((d for d in descendants(root)
                 if projects.running(d) or (projects.usage_limit(d) or {}).get("waiting")), None)


def retire_rewound(root, option):
    """Keep the evidence for audit but detach handoffs whose source was rewound."""
    if not Path(root, "subprojects").is_dir():
        return
    kind = option.get("kind")
    if kind not in ("after_survey", "redo_attempt", "redo_revision", "redo_proof"):
        return
    with sp.lock(root):
        for row in sp.requests(root):
            if kind != "after_survey":
                first = (option["attempt"], option.get("revision") or 0)
                if (row["attempt"], row["revision"]) < first:
                    continue
            if row["state"] in sp.WAITING | {"returned", "reopened", "stopped"}:
                row.update(state="released", reason="Parent checkpoint rewound")
                row.pop("stopped_by_user", None)
                sp.save(root, row)


def stop_info(root, beat=None):
    parent, row = parent_request(root)
    active = [d for d in descendants(root) if projects.running(d) or projects.usage_limit(d)]
    info = {"stop_children": len(active), "pending_stop": None}
    run = (beat or {}).get("switch_run")
    info["inherited_stop"] = bool(run and safe_stop.requested(root, run)
                                  and not safe_stop.direct_request(root, run))
    if not run and stopping(root):
        info["inherited_stop"] = True
    if run and beat.get("abort_safe_stop") and safe_stop.pending_id(root, run):
        members = {d: projects.heartbeat(d).get("switch_run") for d in active}
        members[root] = run
        info["pending_stop"] = safe_stop.pending_tree(root, run, members)
    if row:
        info["stop_parent"] = {"name": projects.name(parent), "strategy": row["strategy"],
                               "step": row["step"], "branch": row.get("branch") if row.get("resume") else None,
                               "running": projects.running(parent)}
    return info


def manual_stop(root, row):
    """A direct operator stop is neither a negative verdict nor a returned proof."""
    row.update(state="stopped", stopped_by_user=True)
    row.pop("manual_stop_run", None)
    sp.save(root, row)
    action = (f"Resume {row['branch']} on {row['strategy']} from attempt {row['attempt']}."
              if row.get("resume") else "The strategy can be revisited without disturbing other assignments.")
    notify(root, row, f"The operator stopped this child. No proof was returned. {action} "
           f"Do not assume the theorem or automatically delegate it again.\n\n{row['theorem']}")


def mark_direct_stop(child, run=None):
    parent, row = parent_request(child)
    if not parent:
        return
    with sp.lock(parent):
        _, row = parent_request(child)
        if row:
            if (Path(child) / "subproject_result.json").exists():
                _return_result(parent, row)
            elif run:
                row["manual_stop_run"] = run
                sp.save(parent, row)
            else:
                manual_stop(parent, row)


def indent(rows):
    """Keep children beside their parent, preserving recency within each family."""
    by_id = {r["id"]: r for r in rows}
    children = {}
    for row in rows:
        if Path(row["id"], "subproject_origin.json").is_file():
            parent, _ = parent_request(row["id"], waiting_only=False)
            if parent in by_id and parent != row["id"]:
                row["parent"] = parent
                children.setdefault(parent, []).append(row)
    result, seen = [], set()
    for root in [r for r in rows if not r.get("parent")] + rows:
        stack = [(root, 0)]
        while stack:
            row, depth = stack.pop()
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            row["depth"] = depth
            result.append(row)
            stack.extend((r, depth + 1) for r in reversed(children.get(row["id"], [])))
    return result


def can_revisit(root, row):
    stat = strategies.statuses(root).get(row["strategy"], {})
    return (stat.get("status") in ("blocked", "exhausted")
            and max(stat.get("attempts") or [0]) == row["attempt"]
            and sp.current_handoff(root, row))


def snapshot(root, cfg):
    result = {"items": [], "targets": []}
    parent, _ = parent_request(root, waiting_only=False)
    if parent:
        result["parent"] = parent
    if sp.enabled(root, cfg) and Path(root, "strategies/status.json").exists():
        for sid, stat in strategies.statuses(root).items():
            step = sp.blocker(stat)
            if step:
                result["targets"].append(f"{sid} {step}")
    for r in sp.requests(root):
        item = dict(r)
        if r["state"] in ("returned", "stopped") and not r.get("resume"):
            item["can_revisit"] = can_revisit(root, r)
        if linked(r, root):
            item["child"] = str(child_path(r))
            item["status"] = projects.status(item["child"])
        result["items"].append(item)
    return result


def create_child(root, cfg, row):
    """Publish problem.tex last so a partially initialized child cannot be started."""
    child = child_path(row)
    child.mkdir()
    config = copy.deepcopy(cfg)
    config.setdefault("prover", {})["mode"] = "tight"
    dec = config.setdefault("decomposition", {})
    dec.setdefault("parallel", {})["branches"] = 1
    setup = dec.setdefault("strategist", {})
    setup.update(count=1, max_strategies_tried=min(3, int(setup.get("max_strategies_tried") or 3)))
    dec["max_decompositions"] = min(3, int(dec.get("max_decompositions", 3)))
    projects.save_config(str(child), config)
    label = " ".join(filter(None, [row["strategy"], row["step"]])) or row["actor"]
    name = f"{label} · {' '.join(row['theorem'].split())[:78]}"
    (child / "project.yaml").write_text(yaml.safe_dump({"name": name}, allow_unicode=True), "utf8")
    sp.write(child / "subproject_origin.json", {"parent": str(root), "request": row["id"],
                                                 "ancestors": sp.lineage(root)})
    folder = child / "human_help"
    (folder / "brief_files").mkdir(parents=True)
    packet = sp.read(Path(root, "subprojects", row["id"] + ".md"))
    if not packet:
        raise ValueError("The parent context snapshot is missing.")
    (folder / "brief_files/parent-context.md").write_text(
        f"# Delegated by @{row['actor']} for {label}\n\n{row['context']}\n\n{packet}", "utf8")
    brief = ("Prove only the delegated statement. Do not assume the parent theorem. "
             "Check prior claims independently and flag missing hypotheses or counterexamples.\n\n"
             + row["context"] + "\n\n## Attached files\n\n- human_help/brief_files/parent-context.md\n")
    (folder / "strategist_brief.md").write_text(brief, "utf8")
    for filename in ("additional_prove_human_help_global.md", "additional_verify_rule_global.md"):
        value = sp.read(Path(root, "human_help", filename))
        if value:
            (folder / filename).write_text(value, "utf8")
    theorem = row["theorem"]
    if "\\begin{theorem}" not in theorem:
        theorem = "\\begin{theorem}\n" + theorem + "\n\\end{theorem}"
    (child / "problem.tex").write_text(theorem + "\n", "utf8")
    return child


def notify(root, row, message):
    label = " ".join(filter(None, [row["strategy"], row["step"]])) or row["actor"]
    board.post(root, "orchestrator", f"Subproject {label} · {message}",
               to=["human", row["actor"], "strategist", "decomposer"], parse_mentions=False)


def _start(root, cfg, row, start):
    try:
        sp.validate_launch(root, row)
    except (ValueError, yaml.YAMLError) as exc:
        row.update(state="failed", error=str(exc))
        sp.save(root, row)
        notify(root, row, "Launch cancelled. " + row["error"])
        return
    row["state"] = "launching"
    sp.save(root, row)
    try:
        child = create_child(root, cfg, row)
        start(str(child))
    except Exception as exc:
        row.update(state="failed", error=str(exc)[:320])
        sp.save(root, row)
        notify(root, row, "Launch failed. " + row["error"])
        return
    row.update(state="started", started=time.time())
    sp.save(root, row)
    notify(root, row, f"Started {child.name}. Only the originating strategy waits.")


def outcome(root, row):
    child = child_path(row)
    if not linked(row):
        return "Child project missing or invalid link"
    if row.get("parent_digest") and row["parent_digest"] != sp.lineage(root)[-1]:
        return "Parent theorem changed"
    if sp.origin(child).get("parent") != str(root):
        return "Child link changed"
    if sp.canonical(sp.read(child / "problem.tex")) != sp.canonical(row["theorem"]):
        return "Child theorem changed"
    if (child / "subproject_result.json").exists():
        return "result"
    run = row.get("manual_stop_run")
    if run and safe_stop.direct_request(child, run) and not projects.running(str(child)):
        return "manual stop"
    if time.time() - row.get("started", row["created"]) > 15:
        status = projects.status(str(child))
        if status in ("No proof", "Failed"):
            return status
    return None


def needs_sync(root):
    return any(r["state"] in ("queued", "launching") or
               (r["state"] == "started" and outcome(root, r)) for r in sp.requests(root))


def _return_result(root, row):
    status = outcome(root, row)
    if not status:
        return
    if status == "manual stop":
        manual_stop(root, row)
        return
    if status == "result":
        data = sp.read_object(child_path(row) / "subproject_result.json")
        if (data.get("request") != row["id"] or not isinstance(data.get("proof"), str)
                or not data["proof"].strip() or not isinstance(data.get("theorem"), str) or
                sp.canonical(data.get("theorem", "")) != sp.canonical(row["theorem"])):
            status = "Invalid result or wrong theorem"
    if status != "result":
        row.update(state="unproved", error=status)
        sp.save(root, row)
        notify(root, row, f"{status}. Released without assuming the theorem.")
        return
    name = row["id"] + "-proof.md"
    Path(root, "subprojects", name).write_text(
        f"# Delegated result\n\n{row['theorem']}\n\n{data['proof']}", "utf8")
    row.update(state="returned")
    sp.save(root, row)
    notify(root, row, f"Child verified its statement. Check the hypotheses and proof before reuse in subprojects/{name}.")


def sync(root, start, *, request_id=None, action=None):
    """Claim each launch once across UI processes. Never silently retry a failed launch."""
    with sp.lock(root):
        rows = sp.requests(root)
        cfg = projects.config(root)
        draining = stopping(root)
        if action:
            if draining:
                raise ValueError("Wait for the project tree to finish stopping before changing dependencies.")
            r = next((r for r in rows if r["id"] == request_id), None)
            if not r:
                raise ValueError("Request no longer exists.")
            if action == "release" and r["state"] == "started":
                r["state"] = "released"
                sp.save(root, r)
                notify(root, r, "Released without using the theorem. The child remains independent.")
                return
            if action == "reopen" and r["state"] in ("returned", "stopped") and r["strategy"]:
                sid = r["strategy"]
                if not can_revisit(root, r):
                    raise ValueError("The attempt changed or its handoff is no longer available.")
                reason = ("Child stopped by operator. Resume without assuming its theorem."
                          if r.get("stopped_by_user") else f"Check subprojects/{r['id']}-proof.md")
                strategies.reopen(root, sid, reason, prioritize=True)
                r["state"] = "reopened"
                sp.save(root, r)
                notify(root, r, "Prioritized for the next free strategy assignment.")
                return
            if r["state"] != "pending" or action not in ("approve", "decline"):
                raise ValueError("Request has already changed. Refresh first.")
            if action == "decline":
                r["state"] = "declined"
                sp.save(root, r)
                notify(root, r, "Declined by operator.")
                return
            if not sp.enabled(root, cfg):
                raise ValueError("Subprojects require an enabled tight-mode parent.")
            _start(root, cfg, r, start)
            return
        for r in rows:
            if r["state"] == "launching":
                # A prior server lost the lock before recording completion.
                if linked(r, root):
                    r["state"] = "started"
                else:
                    r.update(state="failed", error="Interrupted while preparing the project.")
                sp.save(root, r)
            if r["state"] == "started":
                _return_result(root, r)
            if r["state"] != "queued":
                continue
            # Keep missed requests, extra spend and mode changes visible to the user.
            reasons = []
            if draining:
                reasons.append("Project tree is stopping")
            if not sp.enabled(root, cfg) or hitl.settings(cfg)["mode"] == "hitl":
                reasons.append("Operator approval required")
            if not r["direct"] and not projects.running(root):
                reasons.append("Parent is no longer running")
            if projects.usage_limit(root) or time.time() - r["created"] > 120:
                reasons.append("Check quota or delayed request")
            if Path(root).resolve().parent != Path(projects.ROOT).resolve():
                reasons.append("External project")
            if len(sp.lineage(root)) > 3 or sum(bool(x.get("automatic")) for x in rows) >= 3:
                reasons.append("Automatic project limit reached")
            if any(x["state"] == "started" and linked(x, root) and projects.running(str(child_path(x))) for x in rows):
                reasons.append("Another child is running")
            if reasons:
                r.update(state="pending", reason=". ".join(reasons))
                sp.save(root, r)
            else:
                r["automatic"] = True
                _start(root, cfg, r, start)
