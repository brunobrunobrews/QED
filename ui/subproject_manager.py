"""Child lifecycle shared by the Harness servers. Only the delegating branch waits."""
import copy
import json
from pathlib import Path
import time

import yaml

from shared import board
from modes.tight import branches
from shared import hitl
import projects
from shared import prompt_text
import run_watch
from shared import research_projects as rp
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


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


def _manual_request(child, row):
    # Keep a pending operator stop out of the parent's delegation file. The
    # final heartbeat still identifies the launch after the child exits.
    run = sp.read_object(Path(child, "heartbeat.json")).get("switch_run")
    if safe_stop.private(run):
        return (run != row.get("handled_stop_run") and safe_stop.direct_request(child, run)
                and safe_stop.stop_state(child, run).get("operator"))
    legacy = row.get("manual_stop_run")
    return legacy and safe_stop.direct_request(child, legacy)


def parent_chain(child, *, launching=False, resuming=()):
    """Every ancestor must own a live reservation for this exact delegation."""
    path = str(child)
    chain = []
    seen = {Path(path).resolve()}
    while Path(path, "subproject_origin.json").exists():
        parent, row = parent_request(path, waiting_only=False)
        if not row or Path(parent).resolve() in seen:
            raise ValueError("No active parent delegation. This child cannot run independently.")
        seen.add(Path(parent).resolve())
        slot = sp.slot(row)
        if row["state"] != "started" and not (launching and not chain and row["state"] == "launching"):
            raise ValueError(f"Open the parent to resume {row['strategy']} {row['step']}. This delegation is {row['state']}.")
        gate = sp.read_object(Path(parent, ".qed-start.json"))
        if parent not in resuming and (not projects.running(parent)
                or (gate.get("state") == "failed" and gate.get("pid") == projects.pid(parent))):
            raise ValueError(f"Continue {projects.name(parent)} first. This child needs parent slot {slot}.")
        cfg = projects.config(parent)
        if (not sp.research_enabled(parent, cfg) or (not row.get("research") and (not sp.enabled(parent,cfg) or not settings.strategist(cfg)["enabled"]))
                or (not row.get("execution") and slot not in branches.names(settings.parallel(cfg)["branches"]))
                or (not row.get("research") and branches.status(parent, slot) in ("done", "exhausted"))
                or _manual_request(path, row)
                or any(other["id"] != row["id"] and sp.slot(other) == slot
                       and other["state"] in ("launching", "started") for other in sp.requests(parent))):
            raise ValueError(f"Parent slot {slot} is no longer available for this child.")
        chain.append((parent, projects.pid(parent), row["id"], slot))
        path = parent
    return chain


def launch_blocker(root, *, resuming=()):
    try:
        parent_chain(root, resuming=resuming)
    except ValueError as exc:
        return str(exc)
    return None


def can_restore(root, cfg, row):
    """A manual stop can be undone only while its original handoff is still valid."""
    if (row["state"] != "stopped" or not row.get("stopped_by_user") or not linked(row, root)
            or not can_revisit(root, row) or not sp.enabled(root, cfg) or not settings.strategist(cfg)["enabled"]
            or sp.slot(row) not in branches.names(settings.parallel(cfg)["branches"])
            or branches.status(root, sp.slot(row)) in ("done", "exhausted")
            or sp.slot(row) in strategies.steering(root)):
        return False
    child = str(child_path(row))
    if (projects.running(child) or busy_descendant(child) or hitl.active_gate(child)
            or projects.usage_limit(child) or (Path(child) / "subproject_result.json").exists()
            or sp.canonical(sp.read(Path(child, "problem.tex"))) != sp.canonical(row["theorem"])):
        return False
    return not any(other["id"] != row["id"] and other["state"] in sp.WAITING
                   and (sp.slot(other) == sp.slot(row) or other["strategy"] == row["strategy"])
                   for other in sp.requests(root))


def direct_children(parent):
    for row in sp.requests(parent):
        if row["state"] != "released" and linked(row, parent):
            yield str(child_path(row))


def descendants(root):
    """Traverse attached dependencies only. Closed handoffs are archival only."""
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


def stopped_together(root):
    """Follow only still-attached dependencies in this exact cooperative stop."""
    def group(path, inherited):
        run = sp.read_object(Path(path, "heartbeat.json")).get("switch_run")
        state = safe_stop.stop_state(path, run)
        if (not run or bool(state.get("inherited")) != inherited
                or not safe_stop.requested(path, run)):
            return None
        # Before group IDs, all members shared the same precise abort deadline.
        if "group" not in state and state.get("until") and state.get("members", 0) > 1:
            return (state["until"], state["members"])
        return state.get("group")

    key = group(root, False)
    beat = sp.read_object(Path(root, "heartbeat.json"))
    if not key or beat.get("ended") != "stopped" or not safe_stop.requested(root, beat.get("switch_run")):
        return []
    result, seen = [], {root}
    stack = [root]
    while stack:
        parent = stack.pop()
        for row in sp.requests(parent):
            if row["state"] != "started" or row.get("refutation") or not linked(row, parent):
                continue
            child = str(child_path(row))
            if child in seen or group(child, True) != key:
                continue
            seen.add(child)
            beat = sp.read_object(Path(child, "heartbeat.json"))
            if not safe_stop.requested(child, beat.get("switch_run")):
                continue
            if projects.running(child):
                if stopping(child):
                    raise ValueError("Wait for all members of the Safe Stop to finish saving.")
                continue
            if (beat.get("ended") != "stopped" or projects.usage_limit(child) or hitl.active_gate(child)
                    or strategies.paused(child) or Path(child, "subproject_result.json").exists()
                    or projects.status(child) != "Stopped"):
                continue
            if sp.canonical(sp.read(Path(child, "problem.tex"))) != sp.canonical(row["theorem"]):
                raise ValueError("The delegated theorem changed. Review the child before continuing.")
            result.append(child)
            stack.append(child)
    return result


def stop_info(root, beat=None):
    parent, row = parent_request(root)
    active = [d for d in descendants(root) if projects.running(d) or projects.usage_limit(d)]
    info = {"stop_children": len(active), "pending_stop": None}
    if not projects.running(root):
        info["launch_blocked"] = launch_blocker(root)
    if not active and not projects.running(root):
        info["resume_children"] = len(stopped_together(root))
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
        import quota_brakes
        top = quota_brakes.tree_root(root)
        if top != root and projects.running(top) and not stopping(top):
            leader = projects.heartbeat(top)
            if leader.get("safe_stop") and leader.get("switch_run"):
                info["stop_tree"] = dict(id=top, name=projects.name(top), pid=projects.pid(top),
                                         run=leader["switch_run"])
        info["stop_parent"] = {"name": projects.name(parent), "strategy": row["strategy"],
                               "step": row["step"], "branch": row.get("branch") if row.get("resume") else None,
                               "running": projects.running(parent)}
    return info


def manual_stop(root, row):
    """A direct operator stop is neither a negative verdict nor a returned proof."""
    row.update(state="stopped", stopped_by_user=True)
    run = sp.read_object(child_path(row) / "heartbeat.json").get("switch_run")
    if safe_stop.private(run):
        row["handled_stop_run"] = run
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
            parent, request = parent_request(row["id"], waiting_only=False)
            if parent in by_id and parent != row["id"]:
                row["parent"] = parent
                row["ephemeral"] = rp.ephemeral(request)
                row["delegation_state"] = request["state"]
                row["dismiss_pending"] = bool(request.get("dismiss_request"))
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


def priority_checkpoint(root, cfg, row):
    """Only switch a stopped, historical assignment on its own branch."""
    branch = sp.slot(row)
    if (row["state"] != "started" or row.get("resume") or row.get("refutation")
            or not sp.enabled(root, cfg) or not linked(row, root)
            or not (cfg.get("decomposition", {}).get("strategist") or {}).get("enabled")
            or branch not in branches.names(projects.quick(cfg)["branches"])
            or branches.status(root, branch) not in ("running", "stopped")):
        return None
    current = branches.current(root, branch)
    if current and current > row["attempt"] and branches.branch_of(root, row["attempt"]) == branch:
        sid = strategies.assigned(root, current)
        stat = strategies.statuses(root).get(sid, {})
        if (sid and sid != row["strategy"] and stat.get("status") == "active"
                and max(stat.get("attempts") or [0]) == current):
            return current


def prioritize_return(root, request_id):
    with sp.lock(root):
        row = next((r for r in sp.requests(root) if r["id"] == request_id), None)
        cfg = projects.config(root)
        current = row and priority_checkpoint(root, cfg, row)
        if not current or projects.status(root) != "Stopped":
            raise ValueError("The parent checkpoint or delegation changed. Refresh the project.")
        sp.validate_launch(root, row)
        row["priority_from"] = current
        sp.save(root, row)


def current_strategy(root, head):
    """The next cursor is reserved before the judge finishes the previous route."""
    sid = strategies.assigned(root, head)
    if sid or not head:
        return sid
    previous = branches.previous(root, head)
    prior = strategies.assigned(root, previous) if previous else None
    if prior and strategies.statuses(root).get(prior, {}).get("status") == "active":
        return prior


def steering_controls(root, cfg):
    if not ((cfg.get("prover") or {}).get("mode", "tight") in ("hybrid", "tight", "decomposition")
            and (cfg.get("decomposition", {}).get("strategist") or {}).get("enabled")
            and Path(root, "strategies/status.json").is_file()):
        return None
    rows = sp.requests(root)
    busy = {sp.slot(r) for r in rows if r["state"] in sp.SLOT_STATES}
    pending = strategies.steering(root)
    states = strategies.statuses(root)
    choices = [{"id": s["id"], "name": s.get("name", ""), "status": v["status"],
                "owner": v.get("parked_branch")}
               for s in strategies.load_map(root).get("strategies", [])
               if (v := states.get(s["id"])) and v["status"] not in ("failed", "succeeded")
               and not sp.holds(root, s["id"])]
    slots = []
    for branch in branches.names(projects.quick(cfg)["branches"]):
        head = branches.current(root, branch)
        if head and branches.status(root, branch) != "done":
            slots.append(dict(branch=branch, attempt=head, strategy=current_strategy(root, head),
                              reserved=branch in busy, chair=pending.get(branch, {}).get("chair"),
                              pending=(pending[branch]["strategy"] or "normal selection") if branch in pending else None))
    return dict(routes=choices, slots=slots, quota_only=settings.research(cfg)["quota_only"]) if slots else None


def snapshot(root, cfg):
    result = {"items": [], "targets": []}
    parent, origin = parent_request(root, waiting_only=False)
    if parent:
        result["parent"] = parent
        # The request this project answers, so the child can draw the same chain.
        result["origin"] = {k: origin.get(k) for k in
                            ("id", "state", "strategy", "branch", "step", "attempt", "revision", "priority_from")}
        result["origin"].update(ephemeral=rp.ephemeral(origin), research=bool(origin.get("research")),
                                mode=projects.quick(cfg)["harness_mode"], dismiss_request=origin.get("dismiss_request"),
                                slot=sp.slot(origin), parent_status=projects.status(parent),
                                parent_name=projects.name(parent))
    if sp.enabled(root, cfg) and Path(root, "strategies/status.json").exists():
        for sid, stat in strategies.statuses(root).items():
            step = sp.delegable_step(stat)
            if step:
                result["targets"].append(f"{sid} {step}")
    for r in sp.requests(root):
        item = dict(r, slot=sp.slot(r), ephemeral=rp.ephemeral(r))
        item.pop("chair_review", None)
        if r.get("budget_report") in {r["id"] + suffix for suffix in ("-progress.md", "-exhaustion.md")}:
            item["budget_evidence"] = sp.read(Path(root, "subprojects", r["budget_report"]))
        if r["state"] == "started":
            if not projects.running(root) and projects.status(root) == "Stopped":
                item["can_prioritize"] = bool(priority_checkpoint(root, cfg, r))
            if r.get("refutation"):
                item["review_status"] = "Orchestrator confirmed a refutation. Waiting for Safe Stop."
            elif r.get("chair_review", {}).get("expires", 0) > time.time():
                item["review_status"] = "Child Orchestrator is checking a possible refutation."
        if r["state"] == "stopped":
            item["can_restore"] = can_restore(root, cfg, r)
        if r["state"] in ("returned", "stopped") and not r.get("resume"):
            item["can_revisit"] = can_revisit(root, r)
        if linked(r, root):
            item["child"] = str(child_path(r))
            item["status"] = projects.status(item["child"])
            item["mode"] = projects.quick(projects.config(item["child"]))["harness_mode"] if r["state"] == "started" else r.get("mode","tight")
            item["can_release"] = not (projects.running(item["child"]) or projects.usage_limit(item["child"])
                                       or busy_descendant(item["child"]))
            if r["state"] in ("unproved", "started") and not r.get("refutation"):
                child = item["child"]
                if (item["status"] in ("Running", "Paused", "No proof", "Stopped")
                        and not stopping(child) and not projects.usage_limit(child)):
                    item["retry"] = steering_controls(child, projects.config(child))
        result["items"].append(item)
    return result


def promote_assignment(root, data):
    """Human promotion creates a parked workspace, never a provider call or a reservation."""
    cfg = projects.config(root)
    if not sp.research_enabled(root, cfg) or stopping(root):
        raise ValueError("Research projects are disabled or the family is stopping.")
    request = rp.from_assignment(root, data, "human")
    with sp.lock(root):
        row = next((r for r in sp.requests(root) if r["id"] == request["id"]), None)
        if not row or row["state"] in ("released", "declined"):
            raise ValueError("The assignment changed. Refresh first.")
        if linked(row, root):
            return str(child_path(row))
        if row["state"] != "proposed":
            raise ValueError("This project is already being commissioned.")
        Path(root, "subprojects", row["id"] + ".md").write_text(
            json.dumps(dict(parent=sp.read(Path(root, "problem.tex")), success=row["success"],
                            source=row["assignment_origin"]), ensure_ascii=False), "utf8")
        child = create_child(root, cfg, row)
        row.update(materialized=True, state="parked", reason="Assignment promoted by operator",
                   resume_when="Orchestrator authorizes work on the saved assignment.")
        sp.save(root, row)
        notify(root, row, f"Saved @{row['owner']} as a parked project. Activate by id {row['id']} when useful.")
        return str(child)


def create_child(root, cfg, row):
    """Publish problem.tex last so a partially initialized child cannot be started."""
    child = child_path(row)
    child.mkdir()
    config = copy.deepcopy(cfg)
    # The watchdog reads linked projects together. Never pin an inherited
    # brake in a child after its parent disables it.
    (config.get("usage_limit") or {}).pop("weekly_brakes", None)
    mode = rp.mode(row.get("mode", "tight"))
    projects.apply_quick(config, harness_mode=mode)
    dec = config.setdefault("decomposition", {})
    dec.setdefault("parallel", {})["branches"] = 1
    if dec.get("research"):
        dec["research"].update(hybrid=False, competing=False, chair_led=mode == "hybrid", methodologist_auto=False, methodologist_edits=False)
    if mode == "loose":
        config.setdefault("loose", {})["brainstorm"] = False
    setup = dec.setdefault("strategist", {})
    # A single proof branch still uses the full inherited panel, including seat overrides.
    setup["max_strategies_tried"] = min(3, int(setup.get("max_strategies_tried") or 3))
    dec["max_decompositions"] = min(3, int(dec.get("max_decompositions", 3)))
    projects.save_config(str(child), config)
    label = " ".join(filter(None, [row["strategy"], row["step"]])) or row["actor"]
    name = f"{label} · {' '.join(row['theorem'].split())[:78]}"
    (child / "project.yaml").write_text(yaml.safe_dump({"name": name}, allow_unicode=True), "utf8")
    sp.write(child / "subproject_origin.json", {"parent": str(root), "request": row["id"],
                                                 "ancestors": sp.lineage(root)})
    from store import jobs as hybrid_store
    hybrid_store.write(child,"exposure",dict(independent=bool(row.get("independent")),panel=row.get("panel","0")))
    folder = child / "human_help"
    (folder / "brief_files").mkdir(parents=True)
    packet = sp.read(Path(root, "subprojects", row["id"] + ".md"))
    if not packet:
        raise ValueError("The parent context snapshot is missing.")
    (folder / "brief_files/parent-context.md").write_text(
        f"# Delegated by @{board.public_handle(row.get('creator') or row['actor'])} for {label}\n\n{row['context']}\n\n{packet}", "utf8")
    brief = (prompt_text.load("shared/subprojects#brief") + "\n\n"
             + row["context"] + "\n\n## Attached files\n\n- human_help/brief_files/parent-context.md\n")
    if row.get("independent"):
        (folder / "brief_files/parent-context.md").write_text(packet, "utf8")
        brief = row["context"]+"\nIndependent inquiry. Compare against the original evidence."
    if not row.get("independent") and (source := row.get("assignment_origin")):
        reports = rp.assignment(root, source["address"], source["number"])
        (folder / "brief_files/assignment-history.json").write_text(json.dumps(
            dict(source=source, reports=reports), indent=2, ensure_ascii=False), "utf8")
        brief += ("\n- human_help/brief_files/assignment-history.json\n"
                  "Original reports and file references are provisional. Parent paths refer to the parent workspace.\n")
        # Snapshot only the assignment's own text artifacts. No symlinks, sessions or credentials.
        scratch = Path(root, "tmp", source["address"])
        if scratch.is_dir() and scratch.resolve() == Path(root).resolve() / "tmp" / source["address"]:
            for p in scratch.rglob("*"):
                if (p.suffix.lower() not in (".md", ".tex", ".txt", ".py", ".csv", ".json", ".yaml", ".yml")
                        or not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(scratch.resolve())):
                    continue
                dest = child / "tmp" / source["address"] / p.relative_to(scratch)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(p.read_bytes())
        brief += f"Local copies of available text artifacts are under tmp/{source['address']}/.\n"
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


def _renewal(child, why):
    """Require a new spending decision on reopening, never on ordinary Safe Stop recovery."""
    path = Path(child, "research", "renewal.json")
    path.parent.mkdir(exist_ok=True)
    sp.write(path, dict(key=time.time_ns(), reason=why))


def _start(root, cfg, row, start):
    # sync owns sp.lock. Publishing the reservation makes subsequent calls on
    # this branch wait, including on Continue with a newer strategy assigned.
    try:
        retry = row.get("retry_child")
        restore = row.get("resume_child")
        sp.validate_launch(root, row, new_child=not (retry or restore))
    except (ValueError, yaml.YAMLError) as exc:
        row.update(state="failed", error=str(exc))
        sp.save(root, row)
        notify(root, row, "Launch cancelled. " + row["error"])
        return
    rows = sp.requests(root)
    limit = projects.quick(cfg)["branches"]
    slot = sp.slot(row)
    if (not row.get("execution") and slot not in branches.names(limit)) or (not row.get("research") and branches.status(root, slot) in ("done", "exhausted")):
        row.update(state="pending", reason=f"Parent branch {slot} is unavailable.")
        sp.save(root, row)
        return
    beat = projects.heartbeat(root)
    if ((not row.get("execution") and sp.busy(root, slot, beat.get("switch_run")))
            or any((call.get("branch") or "b1") == slot for call in beat.get("active", []))
            or any(other["id"] != row["id"] and sp.slot(other) == slot
                   and other["state"] in ("launching", "started") for other in rows)):
        row.update(state="queued", waiting_slot=True)
        sp.save(root, row)
        return
    row.pop("waiting_slot", None)
    if not row.pop("approved", False):
        row["automatic"] = True
    row["state"] = "launching"
    sp.save(root, row)
    try:
        if restore:
            child = child_path(row)
            if (not linked(row, root) or projects.running(str(child))
                    or sp.canonical(sp.read(child / "problem.tex")) != sp.canonical(row["theorem"])):
                raise ValueError("The child checkpoint changed.")
        elif retry:
            child = child_path(row)
            _retry(root, row, retry)
            row.pop("retry_child", None)
        else:
            child = create_child(root, cfg, row)
        if restore and row.get("research"):
            cfg_child = projects.config(str(child))
            old_mode = projects.quick(cfg_child)["harness_mode"]
            if old_mode != row["mode"]:
                if busy_descendant(str(child)) or hitl.active_gate(str(child)):
                    raise ValueError("Resolve the child checkpoint before changing mode.")
                projects.apply_quick(cfg_child, harness_mode=row["mode"])
                rp.record_transition(child, old_mode, row["mode"], row["reason"])
                projects.save_config(str(child), cfg_child)
        if restore or retry:
            if row.get("research") and strategies.paused(str(child)):
                pause = Path(strategies.pause_file(str(child)))
                pause.replace(child / f"archived-pause-{time.time_ns()}.json")
            if not row.get("materialized") or row.get("started"):
                _renewal(child, "Resumption of a closed delegation.")
        start(str(child))
    except Exception as exc:
        row.pop("restore_to", None)
        row.update(state="stopped" if row.pop("resume_child", False) else "failed", error=str(exc)[:320])
        sp.save(root, row)
        notify(root, row, "Launch failed. " + row["error"])
        return
    if row.pop("resume_child", False):
        row.pop("stopped_by_user", None)
        row.pop("error", None)
    row.pop("funding_ended", None)
    row.update(state="started", started=time.time())
    sp.save(root, row)
    notify(root, row, f"Started {child.name}. " + ("Calls share family capacity." if row.get("execution") else
                      f"The child occupies parent slot {slot} until evaluation or release."))


def _retry(root, row, retry):
    child = str(child_path(row))
    if (not linked(row, root) or projects.running(child) or stopping(child)
            or projects.usage_limit(child) or hitl.active_gate(child) or busy_descendant(child)
            or sp.canonical(sp.read(Path(child, "problem.tex"))) != sp.canonical(row["theorem"])
            or Path(child, "subproject_result.json").exists()):
        raise ValueError("The child or its checkpoint changed. Refresh first.")
    cfg = projects.config(child)
    sid, extra = retry["strategy"], retry["extra"]
    if branches.current(child, "b1") != retry["attempt"]:
        raise ValueError("The child assignment changed.")
    from modes.tight.prover import detect_decomposition_resume
    if detect_decomposition_resume(child, retry["attempt"])["resume_point"] == "give_up":
        strategies.close_active_attempt(child, retry["attempt"], "Operator requested another attempt")
    if strategies.assigned(child, retry["attempt"]) == sid and strategies.statuses(child)[sid]["status"] == "active":
        if extra:
            strategies.grant_active(child, cfg, sid, extra)
    else:
        strategies.steer(child, "b1", sid, retry["attempt"], extra=extra, config=cfg)
    strategies.request_continue(child, 0, False)
    from process_manager import clear_completion_markers
    clear_completion_markers(child)
    for key in ("budget_seen", "coverage_retry", "manual_stop_run", "error"):
        row.pop(key, None)


def grant_child(root, request, sid, attempt, extra, start):
    with sp.lock(root):
        row = next((r for r in sp.requests(root) if r["id"] == request), None)
        if (not row or row["state"] not in ("started", "unproved") or not linked(row, root)
                or row.get("refutation") or stopping(root)):
            raise ValueError("This child is no longer eligible for more attempts.")
        child = str(child_path(row))
        if (stopping(child) or projects.usage_limit(child) or hitl.active_gate(child)
                or branches.current(child, "b1") != attempt or (sid and not strategies.get(child, sid))):
            raise ValueError("Check the child's active strategy, approval and quota first.")
        quota = settings.research(projects.config(child))["quota_only"]
        if quota != (extra == 0):
            raise ValueError("Refresh the child's settings and retry the strategy without a plan grant.")
        if projects.running(child):
            if quota:
                raise ValueError("A child under Orchestrator review has no plan cap.")
            if row["state"] != "started" or (current_strategy(child, attempt) or "") != sid:
                raise ValueError("Only the current child strategy can receive live attempts.")
            strategies.grant_active(child, projects.config(child), sid, extra)
            run_watch.upgrade(child, projects.heartbeat(child))
        else:
            if not sid:
                raise ValueError("Choose a strategy before retrying a stopped child.")
            sp.validate_launch(root, row)
            if any(other["id"] != request and other["state"] in sp.WAITING
                   and (sp.slot(other) == sp.slot(row) or other["strategy"] == row["strategy"])
                   for other in sp.requests(root)):
                raise ValueError("Another delegation already owns this slot.")
            row.update(approved=True, retry_child=dict(strategy=sid, attempt=attempt, extra=extra),
                       parent_pid=projects.pid(root), state="queued")
            if projects.running(root):
                _start(root, projects.config(root), row, start)
                if row["state"] == "failed":
                    raise ValueError(row["error"])
            else:
                defer(root, row)
        notify(root, row, f"Operator requested a retry of {sid} under Orchestrator review." if quota else f"Operator authorized {extra} more plans for {sid or 'the strategy map'} in the child.")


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
        if row.get("research") and projects.running(str(child)):
            return None  # Keep the reservation through the child writeup.
        return "result"
    if not projects.running(str(child)) and _manual_request(child, row):
        return "manual stop"
    finding = row.get("refutation")
    if finding:
        if not safe_stop.requested(child, finding["run"]):
            return "review stop cancelled"
        if projects.running(str(child)) or busy_descendant(str(child)):
            return None
        return "refuted"
    withdrawal = sp.read_object(child / "research" / "withdrawal.json")
    if (withdrawal.get("request") == row["id"] and withdrawal.get("run")
            and not projects.running(str(child))):
        # The live UI view deliberately hides switch_run after exit. Match
        # the durable stop receipt against the child's final saved heartbeat.
        beat = sp.read_object(child / "heartbeat.json")
        launch = sp.read_object(child / ".ui_pid")
        if (beat.get("switch_run") == withdrawal["run"] and beat.get("ended") == "stopped"
                and beat.get("ts", 0) >= launch.get("started", 0)
                and safe_stop.requested(child, withdrawal["run"])
                and not busy_descendant(str(child))):
            return "withdrawn"
    # A strategy pause ends the child process without producing a result file.
    # Ignore in-flight writes and never confuse quota waits or approvals with it.
    pause = child / "strategies" / "pause.json"
    if pause.is_file() and not projects.running(str(child)):
        try:
            changed = pause.stat().st_mtime_ns != row.get("budget_seen")
        except FileNotFoundError:
            return None
        if (changed and not hitl.active_gate(child) and not projects.usage_limit(str(child))
                and not busy_descendant(str(child)) and strategies.paused(child)):
            return "budget"
    if time.time() - row.get("started", row["created"]) > 15:
        status = projects.status(str(child))
        if status in ("No proof", "Failed"):
            return status
    return None


def needs_sync(root):
    return any(r["state"] in ("queued", "launching") or
               (r["state"] in ("pending", "deferred") and not r.get("justification")) or
               (r["state"] == "started" and outcome(root, r)) for r in sp.requests(root))


def report_budget(root, row, message, *, final=False):
    """Save the child's evidence separately from verified proofs and refutations."""
    child = child_path(row)
    report = sp.read(child / "strategies" / "EXHAUSTION_REPORT.md")
    if not report:
        report = strategies.exhaustion_report(child, "Strategy budget reached")
    name = row["id"] + ("-exhaustion.md" if final else "-progress.md")
    Path(root, "subprojects", name).write_text(
        f"# {row['strategy']} {row['step']} child report\n\n{message}\n\n"
        + report.split("\n## Options\n")[0], "utf8")
    row["budget_report"] = name
    row["budget_message"] = message
    if final:
        row.update(state="unproved", error=message)
    sp.save(root, row)
    notify(root, row, f"{message} Evidence saved in subprojects/{name}.")


def _budget_outcome(root, row, start):
    child = str(child_path(row))
    pause = Path(child, "strategies", "pause.json")
    if projects.running(child):
        return
    try:
        stamp = pause.stat().st_mtime_ns
    except FileNotFoundError:
        return
    if row.get("budget_seen") == stamp:
        return
    cfg = projects.config(child)
    plans = strategies.plan_budget(child, cfg)
    tried = len(strategies.tried(child))
    message = f"Child tried {tried} of {plans['count']} strategies without a verified proof."
    row["budget_seen"] = stamp
    if any(settings.hitl(c)["mode"] == "hitl" for c in (cfg, projects.config(root))):
        report_budget(root, row, message + " Awaiting your decision on the child's budget.")
        return
    if not ((plans["active"] or plans.get("quota_only")) and plans["fresh"]):
        report_budget(root, row, message + " No eligible route remains. The branch is released. "
                      "Do not assume the theorem or treat it as refuted.", final=True)
        return

    # Recover an obsolete cap once per distinct assignment history. Never keep
    # restarting a child that makes no progress or start one for a stopped parent.
    cursor = [plans["used"], plans["count"]]
    message += f" {plans['fresh']} first attempts remain under Auto coverage."
    if (not start or not projects.running(root) or stopping(root) or projects.usage_limit(root)
            or row.get("coverage_retry") == cursor or hitl.active_gate(root)
            or any(r["state"] in sp.WAITING for r in sp.requests(child))):
        if not projects.running(root) or stopping(root):
            row["retry_on_continue"] = True
        report_budget(root, row, message + " Child remains paused. Review its checkpoint before continuing.")
        return
    row["coverage_retry"] = cursor
    sp.save(root, row)
    try:
        # The runner clears the stale pause only after startup. The regular
        # launch path checks the quota brake and tree stop before spending.
        _renewal(child, "Reconsider the legacy strategy limit before spending on remaining routes.")
        start(child)
    except (OSError, RuntimeError, ValueError) as exc:
        message += f" Could not continue the child. {exc}"
    else:
        message += " Continuing from the saved checkpoint without an additional grant."
    report_budget(root, row, message)


def _return_result(root, row, start=None):
    status = outcome(root, row)
    if not status:
        return
    if row.get("research") and status != "review stop cancelled":
        child = child_path(row)
        if linked(row, root):
            row["report"] = dict(outcome=status, checkpoints=rp.checkpoints(child),
                                 last_action=rp.latest_action(child), child=child.name)
        if status in ("budget","refuted","withdrawn","No proof"):
            detail = sp.read_object(child / "research" / "withdrawal.json") if status=="withdrawn" else {}
            row.update(state="parked",resume_when=row.get("reason"),reason=detail.get("reason") or str(status))
            if detail.get("report"):
                row["report"]["finding"] = detail["reason"]
                row["report"]["witness"] = detail.get("witness") or ""
            sp.save(root,row)
            notify(root,row,"Parked. Evidence retained for review. No theorem assumed.")
            return
    if status == "budget":
        _budget_outcome(root, row, start)
        return
    if status == "withdrawn":
        withdrawal = sp.read_object(child_path(row) / "research" / "withdrawal.json")
        reason = "Family Orchestrator ended the investment without a proof. " + withdrawal["reason"]
        row.update(state="unproved", error=reason, funding_ended=True)
        sp.save(root, row)
        notify(root, row, reason + " Consult the family Knowledge Bank. The claim remains unresolved.")
        return
    if status == "review stop cancelled":
        row.pop("refutation", None)
        sp.save(root, row)
        notify(root, row, "The Orchestrator's stop was cancelled. No strategy was retired.")
        return
    if status == "refuted":
        # Only retire the exact blocked attempt. An independently verified child
        # result, a changed handoff or a newer assignment must never be overwritten.
        finding = row["refutation"]
        filename = row["id"] + "-refutation.md"
        try:
            sp.validate_launch(root, row)
            Path(root, "subprojects", filename).write_text(
                f"# Child Orchestrator finding for {row['strategy']} {row['step']}\n\n"
                f"Child Board report #{finding['report']}\n\n{finding['reason']}\n", "utf8")
            if not strategies.retire_refuted(root, row["strategy"], row["attempt"],
                                             f"Child Orchestrator refutation in subprojects/{filename}"):
                raise ValueError("The blocked attempt changed.")
        except (ValueError, yaml.YAMLError) as exc:
            row.update(state="unproved", error=str(exc))
            sp.save(root, row)
            notify(root, row, f"Stale Orchestrator finding ignored. {exc}")
            return
        row.update(state="refuted")
        sp.save(root, row)
        notify(root, row, "The child Orchestrator refuted this strategy and stopped the subproject. "
               "Use another route. This finding does not refute the parent theorem.\n\n"
               + finding["reason"] + f"\n\nSaved in subprojects/{filename}")
        return
    if status == "manual stop":
        manual_stop(root, row)
        return
    if status == "result":
        row.pop("refutation", None)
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


def defer(root, row):
    row.update(state="deferred")
    for field in ("reason", "parent_pid", "launch_requested", "waiting_slot", "automatic"):
        row.pop(field, None)
    sp.save(root, row)


def continued(root, pid):
    """Recheck Auto rules on the next tick, counting delay only since Continue."""
    if not Path(root, "subprojects").is_dir():
        return
    with sp.lock(root):
        for row in sp.requests(root):
            if row["state"] == "started" and row.pop("retry_on_continue", False):
                row.pop("budget_seen", None)
                sp.save(root, row)
            if row["state"] == "deferred":
                row.update(state="queued", parent_pid=pid, launch_requested=time.time())
                sp.save(root, row)


def sync(root, start, *, request_id=None, action=None, mode=None, confirmed=False, review_source=None):
    """Claim each launch once across UI processes. Never silently retry a failed launch."""
    with sp.lock(root):
        import board_queue
        if board_queue.starting(root):
            if action:
                raise ValueError("Wait for queued messages to finish before changing delegations.")
            return
        rows = sp.requests(root)
        cfg = projects.config(root)
        draining = stopping(root)
        if action:
            if draining:
                raise ValueError("Wait for the project tree to finish stopping before changing dependencies.")
            r = next((r for r in rows if r["id"] == request_id), None)
            if not r:
                raise ValueError("Request no longer exists.")
            if action in ("promote", "dismiss", "keep"):
                if not r.get("research") or r["state"] in ("released", "declined"):
                    raise ValueError("This research project is no longer available.")
                pending = r.get("dismiss_request")
                if action == "promote":
                    if not linked(r, root) or not rp.ephemeral(r):
                        raise ValueError("Only an existing ephemeral child can be promoted.")
                    r["promoted"] = True
                    message = "Promoted to a permanent family project. The work and slot are unchanged."
                else:
                    if (r["state"] not in rp.DISMISSIBLE
                            or (pending or {}).get("source") != review_source
                            or (linked(r, root) and (projects.running(str(child_path(r)))
                                or busy_descendant(str(child_path(r)))))):
                        raise ValueError("The question or dismissal request changed. Refresh first.")
                    if action == "dismiss":
                        if confirmed is not True:
                            raise ValueError("Confirm dismissal before archiving this project.")
                        r.update(state="declined", reason="Dismissed by operator")
                        message = "Dismissed by operator. Saved evidence remains available."
                    elif pending:
                        message = "Operator kept this question in the family."
                    else:
                        raise ValueError("There is no dismissal to review.")
                    r.pop("dismiss_request", None)
                r["history"].append(dict(source=f"human/{time.time_ns()}", op=action, ts=time.time()))
                sp.save(root, r)
                notify(root, r, message)
                return
            if r.get("dismiss_request"):
                raise ValueError("Resolve the dismissal request first.")
            if action == "park" and r.get("research") and r["state"] in ("proposed","unproved","stopped"):
                r.update(state="parked",reason="Parked by operator")
                sp.save(root,r)
                return
            if action == "restore":
                if not can_restore(root, cfg, r):
                    raise ValueError("The delegation or parent slot changed. Ask the Orchestrator to reassess.")
                sp.validate_launch(root, r)
                r.pop("priority_from", None)
                # A manual stop may have let the parent finish another route.
                # Reserve only an empty cursor on the original line. Never
                # replace work in progress or mark the old theorem proved.
                branch = sp.slot(r)
                head = branches.current(root, branch)
                r.pop("restore_to", None)
                if (head and head > r["attempt"] and branches.branch_of(root, r["attempt"]) == branch
                        and not strategies.assigned(root, head)
                        and not current_strategy(root, head)
                        and not any(Path(root, "decomposition", f"attempt_{head}").rglob("*.yaml"))):
                    r["restore_to"] = head
                r.update(approved=True, resume_child=True, parent_pid=projects.pid(root),
                         state="queued", launch_requested=time.time())
                if projects.running(root):
                    sp.save(root, r)
                    _start(root, cfg, r, start)
                    if r["state"] in ("stopped", "failed"):
                        raise ValueError(r["error"])
                else:
                    defer(root, r)
                return
            if action == "release" and r["state"] in ("started", "unproved"):
                child = str(child_path(r))
                if linked(r, root) and (projects.running(child) or projects.usage_limit(child) or busy_descendant(child)):
                    raise ValueError("Stop the child first. Releasing a live delegation would leave it running independently.")
                r["state"] = "released"
                sp.save(root, r)
                notify(root, r, "Released without using the theorem. The saved child is archived.")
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
            if (r["state"] == "deferred" or (r["state"] == "queued" and r.get("waiting_slot"))) and action == "decline":
                if r.pop("resume_child", None):
                    r.pop("restore_to", None)
                    r.pop("approved", None)
                    r.update(state="stopped", reason="Resume cancelled")
                else:
                    r.update(state="declined", reason="Cancelled before launch")
                r.pop("waiting_slot", None)
                sp.save(root, r)
                return
            if r["state"] != "pending" or action not in ("approve", "decline"):
                raise ValueError("Request has already changed. Refresh first.")
            if action == "decline":
                r["state"] = "declined"
                sp.save(root, r)
                notify(root, r, "Declined by operator.")
                return
            if not (sp.research_enabled(root, cfg) if r.get("research") else sp.enabled(root,cfg)):
                raise ValueError("Subprojects are disabled.")
            if mode is not None and not r.get("retry_child"):
                r["mode"] = rp.mode(mode)
            r["approved"] = True
            if not projects.running(root):
                defer(root, r)
            else:
                _start(root, cfg, r, start)
            return
        for r in rows:
            # An older runner can still emit the former request format. Release
            # that slot without launching a child or blocking for approval.
            if (r["state"] in {"queued", "deferred", "pending"} and not r.get("justification")
                    and not r.get("retry_child") and not r.get("resume_child")):
                r.update(state="declined", reason="No documented reduction from the Orchestrator.")
                sp.save(root, r)
                notify(root, r, "Skipped a legacy request without a documented reduction. "
                       "Move on and revisit the strategy if new evidence emerges.")
                continue
            if r["state"] == "launching":
                # A prior server lost the lock before recording completion.
                if linked(r, root):
                    r["state"] = "started"
                else:
                    r.update(state="failed", error="Interrupted while preparing the project.")
                sp.save(root, r)
            if r["state"] == "started":
                _return_result(root, r, start)
            if r["state"] != "queued":
                continue
            parent_changed = r.get("parent_pid") and r["parent_pid"] != projects.pid(root)
            if (r["direct"] or r.get("approved")) and (draining or not projects.running(root) or parent_changed):
                defer(root, r)
                continue
            enabled = sp.research_enabled(root,cfg) if r.get("research") else sp.enabled(root,cfg)
            if r.get("approved") and enabled:
                _start(root, cfg, r, start)
                continue
            # Keep missed requests, extra spend and mode changes visible to the user.
            reasons = []
            if draining:
                reasons.append("Recheck parent availability before launch")
            if not enabled or settings.hitl(cfg)["mode"] == "hitl":
                reasons.append("Operator approval required")
            if not r["direct"] and not projects.running(root):
                reasons.append("Parent is no longer running")
            if projects.usage_limit(root) or (not r.get("waiting_slot")
                                              and time.time() - r.get("launch_requested", r["created"]) > 120):
                reasons.append("Check quota or delayed request")
            if Path(root).resolve().parent != Path(projects.ROOT).resolve():
                reasons.append("External project")
            if not r.get("research") and (len(sp.lineage(root)) > 3 or sum(bool(x.get("automatic")) for x in rows) >= 3):
                reasons.append("Automatic project limit reached")
            if not r.get("research") and any(x["state"] == "started" and linked(x, root) and projects.running(str(child_path(x))) for x in rows):
                reasons.append("Another child is running")
            if reasons:
                r.pop("approved", None)
                r.pop("waiting_slot", None)
                r.update(state="pending", reason=". ".join(reasons))
                sp.save(root, r)
            else:
                _start(root, cfg, r, start)
