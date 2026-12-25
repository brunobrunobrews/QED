"""Demand- and listener-driven wake scheduling, delivery routing, evidence scanning, and watcher effort.

Layer 2 (hybrid): imports store/*, hybrid.opening, hybrid.review (strictly acyclic).
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import time

from shared import board
from shared import dialogue
from hybrid import opening as opening_mod
from hybrid import review as review_mod
from shared import knowledge
from shared import lemma_bank as bank
from hybrid import method_watch, migrate
from shared import settings
from store import assumptions
from store import immune as immune_store
from store import jobs as db
from store import questions as question_queue
from store import records as evidence
from store import tracks as track_store
from shared import subprojects as sp

# Re-export pure store primitives so callers have one cohesive scheduling & evidence surface
post = db.post
receipt = db.receipt
advance = db.advance
wake = db.wake
revision = evidence.revision
archive = evidence.archive
record_review = evidence.record_review
copy_record = evidence.copy_record
reconcile_copies = evidence.reconcile_copies
_compact_bank_material = evidence.compact_bank_material
watch = evidence.watch
routine = evidence.routine
untouched = evidence.untouched
verify = review_mod.verify_claim

# ---------------------------------------------------------------------------
# Watcher effort policy (formerly standalone 36-line watcher_effort.py)
# ---------------------------------------------------------------------------

WATCHER_ROLES = ("synthesizer", "immune", "methodologist", "teacher")


def effort_policy(cfg, role):
    policies = (cfg or {}).get("watcher_efforts") or {}
    rule = policies.get(role) if isinstance(policies, dict) else None
    if rule is None and role == "synthesizer":
        rule = policies.get("teacher") if isinstance(policies, dict) else None
    rule = rule if isinstance(rule, dict) else {}
    return dict(
        dynamic=rule.get("dynamic", True) is True,
        routine=rule.get("routine", "medium"),
        deep=rule.get("deep", "high"),
    )


def effort_reading(row) -> str:
    """Use structured provenance only. A long batch or alarming prose isn't a trigger."""
    if not row or row.get("watch") not in WATCHER_ROLES or not row.get("origin", "").startswith("watch/"):
        return ""
    watch_role = row.get("watch")
    if watch_role == "immune":
        for item in row["data"].get("evidence", []):
            if not isinstance(item, dict):
                continue
            for t in item.get("targets") or ():
                if isinstance(t, dict) and (int(t.get("next_stage") or t.get("stage") or 1) >= 2 or t.get("neo_antigen")):
                    return "deep"
        return "routine"
    for item in row["data"].get("evidence", []):
        if not isinstance(item, dict):
            continue
        ctx = item.get("context")
        if (
            item.get("status") == "refuted"
            or item.get("changed_prerequisite")
            or item.get("signal")
            or (isinstance(ctx, dict) and ctx.get("urgent"))
        ):
            return "deep"
    return "routine"


def choose_effort(cfg, role, level, allowed=None) -> str:
    if role not in WATCHER_ROLES or level not in ("routine", "deep"):
        return ""
    rule = effort_policy(cfg, role)
    effort = rule[level]
    if not rule["dynamic"] or not isinstance(effort, str):
        return ""
    if allowed is not None and effort not in allowed:
        return ""
    return effort


ROLES = WATCHER_ROLES
policy = effort_policy
reading = effort_reading
choose = choose_effort


# ---------------------------------------------------------------------------
# Evidence publishing, batching, recovery, and demand-driven scanning
# ---------------------------------------------------------------------------

_GRAPH_FENCE = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)


def _extract_graph_edges(text: str) -> tuple[str, list[dict]]:
    """Optionally extract a fenced or bare JSON {\"edges\": [...]} block from Synthesizer prose."""
    edges: list[dict] = []
    valid_rel = ("requires", "sufficient", "equivalent", "generalizes", "weakens", "contradicts", "alternative", "suggests")
    cleaned = text or ""

    def _collect(parsed):
        if isinstance(parsed, dict) and isinstance(parsed.get("edges"), list):
            for e in parsed["edges"]:
                if (
                    isinstance(e, dict)
                    and all(isinstance(e.get(k), str) and e[k] for k in ("from", "to", "why"))
                    and e.get("confidence") in ("low", "medium", "high")
                    and e.get("relation") in valid_rel
                ):
                    edges.append(e)
            return True
        return False

    for match in list(_GRAPH_FENCE.finditer(cleaned)):
        try:
            parsed = json.loads(match.group(1))
        except ValueError:
            continue
        if _collect(parsed):
            cleaned = cleaned.replace(match.group(0), "").strip()
    if not edges and cleaned.strip().startswith("{"):
        try:
            parsed = json.loads(cleaned.strip())
        except ValueError:
            parsed = None
        if _collect(parsed):
            cleaned = ""
    return cleaned, edges


URGENT_LINE = re.compile(
    r"^[\s#*_>`-]*(?:\d+[.)][\s*_`]*)?(?:READY_TO_SUBMIT|DECISION_NEEDED)\b(?![ \t*_`:=-]*(?:no|not|none|false)\b)", re.M | re.I
)


def _strip_empty_headings(prose: str) -> str:
    """A heading owns its children, even if it has no prose of its own."""
    lines = str(prose or "").splitlines()
    pending, kept = [], []
    fence = ""
    for line in lines:
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = ""
        heading = not fence and re.match(r"^(#{1,6})[ \t]+", line)
        if heading:
            depth = len(heading[1])
            while pending and pending[-1][0] >= depth:
                pending.pop()
            pending.append((depth, line))
        elif line.strip():
            kept.extend(title for _, title in pending)
            pending.clear()
            kept.append(line)
        elif not pending:
            kept.append(line)
    return "\n".join(kept).strip()


def publish(out, row, text, *, recovered=False):
    role = row.get("watch")
    if migrate.finish_import(out, row, text or ""):
        return
    # Quota-leak guard #2: Auto-apoptosis on ANY @immune turn exit (even PASS or plain prose).
    if role == "immune":
        probed = [
            dict(target=t["target"], revision=t["revision"], stage=t.get("next_stage") or t.get("stage") or 1)
            for ev in (row.get("data", {}).get("evidence") or [])
            if isinstance(ev, dict)
            for t in (ev.get("targets") or [])
            if isinstance(t, dict) and t.get("target") and t.get("revision")
        ]
        if not recovered and probed:
            immune_store.mark_auto_apoptosis(out, probed, float(row.get("started") or 0))
        if not text or re.match(r"^PASS(?:$|[.:\s-])", text.strip(), re.I):
            return
        sources = row["data"].get("sources", [])
        # Quota-leak guard #7: @immune insights never directly wake Attention Allocator (only track bridge refuted does).
        record = dict(
            sources=sources,
            created=time.time(),
            statement=text,
            role="immune",
            author=row["target"],
            status="advisory",
            signal=False,
            id=row["id"],
        )
        db.write(out, "insights/" + row["id"], record)
        return
    if not text or re.match(r"^PASS(?:$|[.:\s-])", text.strip(), re.I):
        if role in ("synthesizer", "teacher") and not recovered:
            evidence_items = (row.get("data") or {}).get("evidence") or []
            question_queue.acknowledge_review(
                out,
                float(row.get("started") or row.get("created") or 0),
                [e["delta"] for e in evidence_items if isinstance(e, dict) and isinstance(e.get("delta"), dict)],
            )
        return
    if role == "methodologist":
        if not recovered:
            method_watch.publish(out, row, text)
        return
    sources = row["data"].get("sources", [])
    record = dict(
        sources=sources,
        created=time.time(),
        statement=text,
        role=role,
        author=row["target"],
        status="advisory",
        id=row["id"],
    )
    if recovered:
        record.update(recovered=True, routed=True, created=row.get("served") or row["created"])
    if role in ("synthesizer", "teacher"):
        prose, edges = _extract_graph_edges(text)
        prose = _strip_empty_headings(prose)
        if edges:
            sp.write(knowledge.folder(out) / ("graph-" + row["id"] + ".json"), dict(edges=evidence.pin_edges(out, edges, row.get("graph_snapshot")), sources=sources))
        # Quota-leak guard #6: Routine synthesis silently updates STATE.md & graph edges;
        # explicit READY_TO_SUBMIT / DECISION_NEEDED, or UPDATE on the first non-empty line, wakes the Allocator.
        # READY_TO_SUBMIT and DECISION_NEEDED may also open a later line, under a heading or list marker.
        first_line = next((ln.strip().lstrip("#*_>- \t") for ln in prose.splitlines() if ln.strip()), "")
        record["urgent"] = bool(URGENT_LINE.search(prose))
        escalate = record["urgent"] or bool(re.match(r"UPDATE\b", first_line))
        record["signal"] = escalate
        record["statement"] = prose
        if not recovered or db.read(out, "account").get("created", 0) < record["created"]:
            saved_state = question_queue.write_state(
                out, prose, sources=sources, author=row["target"], decision_needed=escalate,
                seen_verdicts=row.get("seen_verdicts"), seen_at=float(row.get("started") or 0)
            )
            record["created"] = saved_state["created"]
        sp.write(knowledge.folder(out) / ("teacher-" + row["id"] + ".json"), record)
    db.write(out, "insights/" + row["id"], record)


def batch(out, flush=False) -> bool:
    """One mutable batch per idle recipient. Leave overflow as unissued signals."""
    signals = db.rows(out, "signals")
    if not signals:
        return False
    pending = {}
    hybrid = db.read(out, "sitting").get("mode", "hybrid") == "hybrid"
    for s in signals:
        if not s.get("issued"):
            target = s["target"]
            if s.get("retrospective"):
                target = "synthesizer"
            if hybrid:
                target = board.hybrid_handle(target)
            pending.setdefault((target, bool(s.get("retrospective"))), []).append(s)
    if not pending:
        return False
    mode = db.read(out, "sitting").get("mode", "hybrid")
    jobs_list = [j for j in db.rows(out) if routine(j) and j.get("mode", "hybrid") == mode and j["state"] not in db.FINAL]
    for (role, retro), inputs in pending.items():
        waiting = [j for j in jobs_list if (board.hybrid_handle(j["target"]) if hybrid else j["target"]) == role
                   and bool(j["data"].get("retrospective")) == retro]
        if waiting and (len(waiting) > 1 or not untouched(waiting[0])):
            continue
        if not waiting and not flush and time.time() < min(inputs[0]["created"] + 180, inputs[-1]["created"] + 45):
            continue
        row = waiting[0] if waiting else None
        sources = list(row["data"]["sources"]) if row else []
        items = list(row["data"]["evidence"]) if row else []
        assigned = []
        for s in inputs:
            if s["source"] not in sources:
                if len(sources) >= 40:
                    continue
                sources.append(s["source"])
                items.append(s["material"])
            assigned.append(s)
        if not assigned:
            continue
        if row:
            with db.lock(out):
                row = db.job(out, row["id"])
                if not untouched(row):
                    continue
                if hybrid and row["target"] != role:
                    row.update(original_target=row["target"], target=role, role=role, watch=role)
                    row["data"]["watch"] = role
                    row.pop("seat", None)
                row["data"].update(sources=sources, evidence=items, total=len(sources))
                db.save(out, row)
        else:
            data = dict(
                sources=sources,
                evidence=items,
                position=1, retrospective=retro,
                total=len(sources),
                watch="strategy" if role.startswith("strategist_") else board.base_handle(role),
            )
            origin = "watch/" + db.key(mode, role, sources, retro)
            # A withdrawn batch can be rebuilt with precisely the same sources.
            old = db.job(out, "I"+db.key(origin))
            if old and old["state"] in db.FINAL:
                origin += "/" + db.key([s.get("retry",0) for s in assigned],len(jobs_list),len(db.rows(out)))
            row = db.enqueue(out, origin, "turn", "orchestrator", data, target=role)
        for item in assigned:
            db.write(out, item["id"], dict(item, issued=row["id"]))
    return True


def repair(out, cfg) -> dict:
    """Run at a stopped boundary. Preserve transcripts and every original source."""
    recovered = []
    held = []
    rows = db.current_jobs(out, cfg)
    for row in sorted(rows, key=lambda j: j.get("served", 0)):
        if not routine(row) or row["state"] not in ("ready", "failed"):
            continue
        if untouched(row):
            held.append(row)
            continue
        history = row.get("conversation", [])
        if not history or row.get("wait") or row.get("pending") or row.get("hold") or row["data"].get("direction"):
            continue
        last = history[-1]
        plain, blocks = db.extract_blocks(last["answer"])
        effects = last["effects"]
        if not (
            plain
            and blocks == ["end-sitting"]
            and len(effects) == 1
            # Runs from before the organ names saved the older sentence.
            and re.fullmatch("Only the (Attention Allocator|Orchestrator) can issue that decision.", effects[0].get("error") or "")
        ):
            continue
        if db.read(out, "turns/" + db.key(row["id"] + "/" + str(len(history)))):
            continue
        publish(out, row, plain, recovered=True)
        row.update(state="done", finished=row.get("served", time.time()), result=plain, recovered=True, errors=0)
        row.pop("answers", None)
        db.journal(out, row)
        db.save(out, row)
        recovered.append(row["number"])
    waiting = {i for j in rows for i in j.get("pending", [])}
    waiting.add(db.read(out, "sitting").get("waiting"))
    counts = {}
    for row in held:
        group = (row["target"],bool(row["data"].get("retrospective")))
        counts[group] = counts.get(group, 0) + 1
    released = 0
    for row in held:
        if row["id"] in waiting or counts[(row["target"],bool(row["data"].get("retrospective")))] < 2:
            continue
        signals = [next((s for s in db.rows(out,"signals") if s["source"] == source
                         and s.get("issued") == row["id"]), {}) for source in row["data"]["sources"]]
        if not signals or any(not s or s.get("issued") not in (None, row["id"]) for s in signals):
            continue
        for s in signals:
            s.pop("issued", None)
            db.write(out, s["id"], s)
        db.save(out, dict(row, state="withdrawn", reason="Consolidated into the evidence queue", finished=time.time()))
        released += 1
    if recovered:
        db.wake(
            out,
            dict(
                recovered_watch_reports=sorted(recovered),
                change="Prior advisory reports recovered. See knowledge and context teacher. No verification status changed.",
            ),
        )
    if released:
        batch(out, flush=True)
    return dict(recovered=sorted(recovered), consolidated=released)


def scan(out, cfg) -> None:
    method_watch.scan(out, cfg)
    reconcile_copies(out)
    messages = board.read_all(out)
    question_queue.sync(out, messages)
    for v in db.rows(out, "insights"):
        if v.get("routed"):
            continue
        if v["role"] in ("synthesizer", "teacher") and v.get("signal"):
            db.wake(out, dict(urgent=bool(v.get("urgent")), update=v["id"], source=v["role"], change=v["statement"]))
        db.write(out, "insights/" + v["id"], dict(v, routed=True))
    claims = bank.load(out)
    dependents = {d for c in claims for d in (c.get("depends") or ())}
    neo_antigens: set[str] = set()
    bank_changed = False
    for item in claims:
        name = "tracked/" + db.key(item["id"])
        stamp = archive(out, item)
        previous = db.read(out, name)
        if previous.get("revision") == stamp:
            continue
        bank_changed = True
        if item["status"] == "refuted":
            ind = item.get("independent") or {}
            immune_store.record_refutation(
                out,
                item["id"],
                kind="claim",
                summary=f"{item.get('statement', '')[:140]} — {ind.get('reason') or ind.get('evidence') or 'refuted'}",
                actor=str(ind.get("verifier") or item.get("author") or "referee"),
            )
        if item["status"] == "refuted" or previous.get("status") == "verified":
            for other in claims:
                if item["id"] in (other.get("depends") or ()) and other.get("status") == "verified":
                    neo_antigens.add(other["id"])
            pattern = re.compile(r"(?<!\w)" + re.escape(item["id"]) + r"(?!\w)")
            affected = {
                r["target"]
                for r in db.rows(out)
                if r["state"] not in db.FINAL and r["target"] and pattern.search(json.dumps(r["data"], ensure_ascii=False))
            }
            load_bearing = item["id"] in dependents or bool(affected)
            board.post(
                str(out),
                "orchestrator",
                f"Changed prerequisite {item['id']} · {item['status']} · {stamp}\n"
                + json.dumps(
                    evidence.compact_bank_material(item, changed=previous.get("status") == "verified"),
                    ensure_ascii=False,
                ),
                to=(["strategist"] if load_bearing else []) + sorted(affected),
                parse_mentions=False,
                context=dict(urgent=load_bearing, chair_dispatch="change-" + stamp),
            )
            account = db.read(out, "account")
            if account:
                db.write(out, "account", dict(account, stale=True, stale_at=time.time()))
            if load_bearing:
                db.wake(out, dict(urgent=True, changed_claim=item["id"], status=item["status"]))
        db.write(out, name, dict(revision=stamp, status=item["status"]))
    if bank_changed:
        question_queue.refresh_verdicts(out, claims)
    if db.read(out, "sitting").get("mode", "hybrid") == "hybrid" and not db.read(out, "closure"):
        jobs_list = db.current_jobs(out, cfg)
        all_tracks = track_store.all_tracks(out)
        # Passively harvest refuted track bridges into Memory Antibody inbox (Quota-leak guard #3: 0 extra wakes)
        for tr in all_tracks:
            # Someone called this target false. Only a blind Referee's word freezes the track.
            for doubt in tr.get("target_doubts") or ():
                check = db.job(out, doubt["check"]) if doubt["check"] else {}
                if check.get("state") not in db.FINAL or doubt not in (tr.get("target_doubts") or ()):
                    continue
                tr = track_store.settle_doubt(out, tr, doubt, check)
                if (check.get("result") or {}).get("verdict") in ("REFUTED", "INSUFFICIENT"):
                    immune_store.forget(out, tr["id"], doubt["visit"], tr["target_note"])
                if tr.get("freeze_reason") == "target_refuted":
                    immune_store.record_refutation(out, tr["id"], kind="track_target", summary=tr["target_note"],
                                                   actor=tr["history"][-1]["actor"])
            if check := review_mod.check_bridge(out, cfg, tr):
                tr = track_store.settle_bridge(out, tr, check)
            tname = "tracked-track/" + db.key(tr["id"])
            prev_tr = db.read(out, tname)
            b_status = tr.get("bridge_status", "untested")
            if prev_tr.get("bridge_status") != b_status:
                if b_status == "refuted":
                    last_hist = (tr.get("history") or [{}])[-1]
                    immune_store.record_refutation(
                        out,
                        tr["id"],
                        kind="track",
                        summary=f"{tr.get('title', '')}: {tr.get('bridge_note') or tr.get('bridge', '')}",
                        actor=str(last_hist.get("actor") or ""),
                    )
                db.write(out, tname, dict(bridge_status=b_status, updated=tr.get("updated", 0)))
        delta = question_queue.curation_delta(out, cfg, messages=messages, jobs=jobs_list)
        synth_busy = any(
            j["target"] in ("synthesizer", "teacher") and j["state"] not in db.FINAL for j in jobs_list
        )
        if delta["needs_curation"] and not synth_busy:
            event_key = "curate/" + db.key(
                delta["new_verified"],
                delta["new_refuted"],
                delta["lost_verified"],
                delta["uncurated_questions"],
                delta["completed_since"],
                delta["track_shifts"],
                delta["stale_flags"],
            )
            new_claims = [
                evidence.compact_bank_material(c, changed=c["id"] in delta["lost_verified"])
                for c in claims
                if c["id"] in set(delta["new_verified"]) | set(delta["new_refuted"])
            ]
            packet = dict(
                delta=delta,
                claims=new_claims,
                questions=question_queue.wording(out, messages, delta["uncurated_questions"]),
                unharvested_refutations=immune_store.danger_scan(
                    out, cfg, jobs=jobs_list, claims=claims, tracks=all_tracks
                )["unharvested_refutations"][:6],
                **({"changed_prerequisite": True} if delta["urgent"] else {}),
            )
            watch(out, cfg, event_key, packet, ["synthesizer"])
            if delta["urgent"]:
                batch(out, flush=True)
        # Organ 5: Adaptive Immune System Danger Scan (always active in Hybrid; Quota-leak guards #2, #3, #4, #5, #7)
        immune_busy = any(j["target"] == "immune" and j["state"] not in db.FINAL for j in jobs_list)
        if not immune_busy:
            imm_scan = immune_store.danger_scan(
                out, cfg, jobs=jobs_list, claims=claims, tracks=all_tracks, neo_antigens=neo_antigens
            )
            candidates = imm_scan["wake_candidates"][:3]
            if candidates:
                # A permitted reopen can revisit stage one on the same revision.
                # Scores and scan timestamps must never create new wake identities.
                sig_tuple = [(c["target"], c["revision"], c["next_stage"]) for c in candidates]
                event_key = "immune/" + db.key(sorted((*sig, c["generation"]) for sig, c in zip(sig_tuple, candidates)))
                packet = dict(
                    targets=[
                        dict(
                            target=c["target"],
                            kind=c["kind"],
                            title=c["title"],
                            phase=c["phase"],
                            revision=c["revision"],
                            danger=c["danger"],
                            threshold=c["threshold"],
                            stage=c["stage"],
                            next_stage=c["next_stage"],
                            attack_surface=c.get("attack_surface", ""),
                            neo_antigen=c["target"] in neo_antigens,
                            presentations=c["presentations"],
                            matched_antibodies=c["matched_antibodies"],
                            opsonizations=c["opsonizations"],
                            breakdown=c["breakdown"],
                            **(dict(circling=c["circling"]) if c.get("circling") else {}),
                        )
                        for c in candidates
                    ],
                    unharvested_refutations=imm_scan["unharvested_refutations"][:6],
                )
                if watch(out, cfg, event_key, packet, ["immune"]):
                    immune_store.mark_wake_issued(out, sig_tuple)
                if any(c.get("manual_probe") for c in candidates):
                    batch(out, flush=True)


# ---------------------------------------------------------------------------
# Board delivery and continuation scheduling (formerly hybrid_dispatch.py)
# ---------------------------------------------------------------------------

def initialize(out, cfg) -> None:
    mode = settings.research_mode(cfg)
    digest = sp.lineage(out)[-1]
    if db.read(out, "goal").get("digest", digest) != digest:
        raise ValueError("The theorem changed. Use a fresh project.")
    db.write(out, "goal", dict(digest=digest))
    if not db.read(out, "sitting"):
        n = max([int(p.stem) for p in db.folder(out).glob("*.json") if p.stem.isdigit()] + [0])
        boundary = db.read(out, "migration").get("board", board.last_id(out) if n or mode != "hybrid" else 0)
        if boundary and mode != "hybrid":
            boundary = min(
                [boundary]
                + [
                    m["id"] - 1
                    for m in board.read_all(out)
                    if m["from"] == "human" and (m["context"].get("director") or m["context"].get("contribute"))
                ]
            )
        if n or mode != "hybrid" or db.read(out, "migration"):
            for item in bank.load(out):
                db.write(out, "tracked/" + db.key(item["id"]), dict(revision=archive(out, item), status=item["status"]))
        db.write(out, "sitting", dict(number=n, serial=0, cursor=boundary))
    state = db.read(out, "sitting")
    db.write(out, "sitting", dict(state, mode=mode))
    if mode == "hybrid":
        immune_store.inherit(out)
        migrate.repair_imports(out)
    opening_mod.migrate(out)
    post(out, "orchestrator", sp.read(Path(out, "problem.tex")), "opening/theorem", opening=True)
    if board.brief(out):
        post(out, "human", board.brief(out), "opening/brief", opening=True)
    for row in db.current_jobs(out, cfg):
        if mode == "hybrid" and row["state"] not in db.FINAL and row["kind"] == "turn" and row["target"] in board.HYBRID_ALIASES:
            if row["target"] == "extractor" and row["data"].get("watch"):
                row["data"]["retrospective"] = True
            row.update(original_target=row["target"], target="synthesizer", role="synthesizer")
            row.pop("seat", None)
            if row["data"].get("watch"):
                row["data"]["watch"] = row["watch"] = "synthesizer"
            db.save(out, row)
        if row["state"] == "running":
            row.update(state="ready")
            db.save(out, row)
    if mode == "hybrid":
        recover_failed_turn(out, db.current_jobs(out, cfg))
    repair(out, cfg)
    question_queue.refresh_verdicts(out, bank.load(out))


def seat(out, row) -> None:
    if row.get("seat"):
        return
    target = row["target"]
    role = board.base_handle(target)
    roster = [r for r in db.rows(out, "roster") if r["role"] == role]
    existing = next((r for r in roster if r["address"] == target), None)
    if not existing and target == role and role != "methodologist" and (row["kind"] != "investigation" or role == "strategist"):
        existing = next((r for r in roster if not r.get("historical")), None)
    if not existing:
        identity = role + "#" + str(len(roster) + 1)
        addr = target
        if target == role and role in ("key_prover", "detail_prover", "single_prover", "decomposer", "researcher"):
            addr = f"{role}_j{row['number']}"
        existing = dict(seat=identity, address=addr, role=role, created=time.time())
    existing.setdefault("identity", row["data"].get("identity") or db.key(Path(out).name, existing["seat"]))
    if row["data"].get("specialty"):
        existing.update(specialty=row["data"]["specialty"], scope=row["data"].get("scope"))
    existing.pop("historical", None)
    existing.update(question=row["data"].get("question"), last=row["id"])
    db.write(out, "roster/" + db.key(existing["seat"]), existing)
    row.update(seat=existing["seat"], role=role, target=existing["address"], watch=row["data"].get("watch"))


def sitting(out, reason, **context) -> bool:
    state = db.read(out, "sitting")
    if any(
        r["target"] == "strategist" and r["state"] not in db.FINAL and r["state"] != "waiting"
        for r in db.rows(out)
        if r.get("mode", "hybrid") == state.get("mode", "hybrid")
    ):
        return False
    state.update(
        serial=state["serial"] + 1,
        waiting="",
        idle=reason == "idle",
    )
    row = db.enqueue(
        out,
        "sitting/" + str(state["serial"]),
        "turn",
        "orchestrator",
        dict(question=reason, **context),
        target="strategist",
        rank=0 if reason == "Opening sitting" or any(e.get("urgent") for e in context.get("events", [])) else 2,
    )
    state["current"] = row["id"]
    db.write(out, "sitting", state)
    return True


def asked_by_orchestrator(out, message) -> bool:
    """A question the Attention Allocator put to a colleague. One sent with --wait resumes its own turn instead."""
    ctx = message.get("context") or {}
    if message.get("from") != "strategist" or not ctx.get("request"):
        return False
    if db.read(out, "cancelled/" + str(message["id"])):
        return False
    asker = db.job(out, ctx["execution"]) if ctx.get("execution") else {}
    return asker.get("state") in (None, *db.FINAL) or message["id"] not in asker.get("wait", [])


def wake_on_answer(out, message, asked) -> None:
    """The first final answer from each colleague returns to the Attention Allocator once (tagged with sibling batch)."""
    mark = "answer-wakes/" + db.key(asked["id"], message["from"])
    if message["from"] in ("human", "strategist") or not asked_by_orchestrator(out, asked) or db.read(out, mark):
        return
    ask_exec = (asked.get("context") or {}).get("execution") or ""
    wake(out, dict(answers="M" + str(asked["id"]), message=message, **({"ask_execution": ask_exec} if ask_exec else {})))
    db.write(out, mark, dict(answer=message["id"]))


def recover_failed_turn(out, rows) -> None:
    """A stopped run may have ended on a failed Attention Allocator turn. Give it a fresh one with the same events."""
    turns = [r for r in rows if r["kind"] == "turn" and r["target"] == "strategist"]
    last = max(turns, key=lambda r: r["created"], default={})
    if last.get("state") == "failed" and not last.get("revision_request") and not db.read(out, "closure"):
        wake(out, failed_turn(last))


def failed_turn(row) -> dict:
    return dict(
        failed_turn=row["id"],
        error=str(row.get("result", ""))[:600],
        question=row["data"].get("question"),
        unfinished=row["data"].get("events", []),
    )


def route(out, cfg) -> list[dict]:
    from hybrid import events as notifications
    state = db.read(out, "sitting")
    cursor = state["cursor"]
    messages = board.read_all(out)
    guided = state.get("mode", "hybrid") != "hybrid"
    allowed = set(dialogue.eligible(cfg, out)) | {"network"}
    for m in messages:
        i = m["id"]
        if i <= cursor:
            continue
        ctx = m.get("context") or {}
        if ctx.get("listener") and ctx.get("request") and not notifications.can_wake(out,m,messages):
            cursor = i
            continue
        if ctx.get("opening") or ctx.get("participation") or ctx.get("wrap_up"):
            cursor = i
            continue
        if guided and not any(ctx.get(k) for k in ("director", "contribute", "chair_dispatch", "research")):
            cursor = i
            continue
        if m.get("reply_to") and not ctx.get("progress"):
            advance(out, receipt(m["reply_to"], m["from"]), "answered", reply=i)
            asked = next((x for x in messages if x["id"] == m["reply_to"]), None)
            if asked and not guided:
                wake_on_answer(out, m, asked)
        if m.get("reply_to") and m["from"] == "human" and any(
            x["id"] == m["reply_to"] and x["context"].get("decision") for x in messages
        ):
            wake(out, dict(urgent=True, message=m))
        if (
            ctx.get("urgent")
            or m["type"] in board.ESCALATION_TYPES
            or (ctx.get("director") and "strategist" not in m["to"] and "network" not in m["to"])
        ):
            wake(out, dict(urgent=True, message=m))
        if db.read(out, "cancelled/" + str(i)).get("only_wait") is False:
            cursor = i
            continue
        recipients = m["to"] if guided else list(dict.fromkeys(map(board.hybrid_handle, m["to"])))
        for target in recipients:
            if (
                board.base_handle(target) not in allowed
                or target == (m["from"] if guided else board.hybrid_handle(m["from"]))
                or not method_watch.allowed(cfg, target)
                or ctx.get("methodology")
            ):
                continue
            if ctx.get("withdrawn") or m.get("reply_to") and not (
                ctx.get("request") or ctx.get("contribute") or ctx.get("director")
            ):
                continue
            if guided and (
                target == "strategist" or state["mode"] == "loose" and board.base_handle(target) == "key_prover"
            ):
                continue
            delivery = receipt(i, target)
            if not db.read(out, delivery):
                db.write(out, delivery, dict(message=i, target=target, state="pending", created=time.time()))
            if target == "network":
                db.enqueue(
                    out,
                    delivery,
                    "messenger",
                    m["from"],
                    dict(question=m["text"], message=i, delivery=[delivery], message_from=m["from"]),
                    target=target,
                    rank=1,
                )
            elif target == "strategist":
                if ctx.get("late"):
                    continue
                if (
                    m["type"] == "question"
                    or ctx.get("director")
                    or ctx.get("urgent")
                    or ctx.get("request")
                    or m["type"] in board.ESCALATION_TYPES
                ):
                    wake(out, dict(message=m, delivery=delivery, urgent=bool(ctx.get("director") or ctx.get("urgent"))))
            elif ctx.get("listener") and ctx.get("request") and board.base_handle(target) == "methodologist":
                db.enqueue(
                    out,
                    delivery,
                    "turn",
                    m["from"],
                    dict(
                        watch="methodologist",
                        sources=["M" + str(i)],
                        evidence=[dict(incident="Requested follow-up", notice=m["text"])],
                        delivery=[delivery],
                    ),
                    target=target,
                )
            elif (
                m["type"] == "question"
                or ctx.get("request")
                or ctx.get("contribute")
                or m["type"] in board.ESCALATION_TYPES
            ):
                inferred_track = ""
                if not guided and target not in ("strategist", "synthesizer", "teacher", "methodologist", "immune", "network"):
                    inferred_track = track_store.infer_track(out, m["text"])
                turn_data = dict(question=m["text"], message=i, delivery=[delivery], message_from=m["from"])
                if inferred_track:
                    turn_data["track"] = inferred_track
                db.enqueue(
                    out,
                    delivery,
                    "turn",
                    m["from"],
                    turn_data,
                    target=target,
                    parent={"id": ctx.get("execution"), "line": ctx["line"]} if ctx.get("line") else None,
                    rank=0 if ctx.get("director") else 1 if ctx.get("request") else 3,
                )
        cursor = i
    if cursor != state["cursor"]:
        db.write(out, "sitting", dict(state, cursor=cursor))
    return messages


def _settled_here(out, row, child) -> bool:
    """The parent proved, refuted or dropped the statement itself. Nobody waits for the subproject any more, so it ends."""
    lid = row["data"].get("settles")
    if not lid or assumptions.is_open(bank.get(out, lid)):
        return False
    with sp.lock(out):
        child = next(r for r in sp.requests(out) if r["id"] == child["id"])
        if child["state"] in sp.WAITING:
            child.update(state="parked", reason=f"The parent project settled {lid} itself.")
            sp.save(out, child)
    return True


def come_home(out, row, child) -> None:
    """A subproject's proof, or its counterexample, goes to a blind Referee here under the statement's own ID."""
    lid = row["data"].get("settles")
    if not lid or not child or not assumptions.is_open(bank.get(out, lid)):
        return
    if child["state"] == "returned":
        found = dict(proof=sp.read(Path(out, "subprojects", child["id"] + "-proof.md")))
    else:
        found = dict(counterexample=(child.get("report") or {}).get("witness") or "")
    if any(found.values()):
        db.enqueue(out, "home/" + child["id"], "verify", row["actor"], dict(args=[lid], settles=lid, **found), rank=1)


def resume(out, cfg, rows, messages) -> None:
    jobs_map = {r["id"]: r for r in rows}
    children = {r["id"]: r for r in sp.requests(out)}
    waiting = {}
    for row in rows:
        if row["state"] == "child":
            child = children.get(row["child"])
            if child and child["state"] in sp.WAITING and not _settled_here(out, row, child):
                continue
            come_home(out, row, child)
            row.update(
                state="done",
                finished=time.time(),
                result={k: (child or {}).get(k) for k in ("state", "report", "error", "reason", "theorem", "step")},
            )
            db.save(out, row)
            db.journal(out, row)
            wake(out, dict(child=row["result"]))
        if row["state"] != "waiting":
            continue
        pending = [jobs_map.get(i, {}) for i in row.get("pending", [])]
        if any(r and r["state"] not in db.FINAL for r in pending):
            continue
        responses = [r.get("result", "Execution unavailable") for r in pending]
        answers = []
        blocked = []
        for i in row.get("wait", []):
            original = next((m for m in messages if m["id"] == i), {})
            if db.read(out, "cancelled/" + str(i)) or not original:
                answers.append(dict(id=i, reason="Cancelled or missing"))
                continue
            for recipient in dict.fromkeys(original["to"]):
                if db.read(out, "sitting").get("mode", "hybrid") == "hybrid":
                    recipient = board.hybrid_handle(recipient)
                if recipient == "network":
                    recipient = db.read(out, "forward/" + str(i)).get("to", recipient)
                if recipient == "human":
                    continue
                reply = next(
                    (
                        m
                        for m in messages
                        if m.get("reply_to") == i
                        and (m["from"] == recipient or board.base_handle(m["from"]) == recipient
                             or recipient == "synthesizer" and board.hybrid_handle(m["from"]) == recipient)
                        and not m["context"].get("progress")
                    ),
                    None,
                )
                ref = receipt(i, recipient)
                target = next((r for r in rows if ref in r["data"].get("delivery", [])), None)
                if reply:
                    answers.append(reply)
                elif target and target["state"] in db.FINAL:
                    answers.append(dict(id=i, recipient=recipient, reason="The turn ended without an answer."))
                elif recipient not in ("orchestrator", "seminar", "subagent"):
                    blocked.append(i)
        if blocked and (row.get("match") != "any" or not answers):
            waiting[row["id"]] = (row, blocked)
            continue
        row.update(answers=responses + answers, wait=[], pending=[], state="ready", rank=1)
        db.save(out, row)
    graph = {
        k: {t["id"] for t in rows if t["data"].get("message") in ids and t["state"] not in db.FINAL}
        for k, (_, ids) in waiting.items()
    }
    change = True
    while change:
        change = False
        for k, edges in list(graph.items()):
            if not edges or not edges.issubset(graph):
                del graph[k]
                change = True
    for k in graph:
        row = waiting[k][0]
        row.update(state="ready", wait=[], answers=[dict(blocked_chain=list(graph))])
        db.save(out, row)
    if graph:
        wake(out, dict(blocked_chain=list(graph)))


def awaitable(out, name, messages) -> bool:
    if name == "human":
        return any(
            m["type"] == "question"
            and "human" in m["to"]
            and m["context"].get("decision")
            and not any(a["from"] == "human" and a.get("reply_to") == m["id"] for a in messages)
            for m in messages
        ) or any(r["state"] == "approval" for r in db.rows(out))
    if name == "provider":
        return bool(db.read(out, "unavailable"))
    if re.fullmatch("M[0-9]+", name):
        return any(m["id"] == int(name[1:]) and m["type"] == "question" and "human" not in m["to"] for m in messages)
    if re.fullmatch("I[a-f0-9]{24}", name):
        return db.job(out, name).get("state") in {"ready", "running", "waiting", "child", "approval"}
    return False


def overdue_review(row):
    """Use the existing five-minute aging window even when another watcher is busy."""
    return (routine(row) and row["data"].get("watch") == "methodologist"
            and time.time() - max(row["created"], row.get("served", 0)) >= 300)


def ready(out, cfg, messages, running):
    jobs_list = db.current_jobs(out, cfg)
    state = db.read(out, "sitting")
    wait = state.get("waiting")
    hybrid = state.get("mode", "hybrid") == "hybrid"
    events = [r for r in db.rows(out, "wake") if not r.get("delivered")] if hybrid else []
    from hybrid import events as notifications
    events = [e for e in events if not isinstance(e["event"].get("message"),dict)
              or notifications.can_wake(out,e["event"]["message"],messages)]
    urgent = any(e["event"].get("urgent") for e in events)
    matched = (
        not wait
        or urgent
        or not awaitable(out, wait, messages)
        or (wait and wait.startswith("M") and any(m.get("reply_to") == int(wait[1:]) for m in messages))
    )
    if hybrid and not state["serial"]:
        if not opening_mod.release_opening(out, cfg, jobs_list):
            occupied = {r["target"] for r in jobs_list if r["id"] in running}
            # Equal creation timestamps are common on Windows. Keep panel seats in opening order.
            for r in sorted(jobs_list, key=lambda j: (j["created"], j["data"].get("seat", 0) if j["kind"] == "reading" else 0)):
                if (
                    r["state"] == "ready"
                    and r["target"] not in occupied
                    and (r["kind"] == "reading" or (r["actor"] == "human" and r["kind"] in ("turn", "messenger")))
                ):
                    occupied.add(r["target"])
                    yield r
            return
        jobs_list = db.current_jobs(out, cfg)
    if hybrid and (not state["serial"] or (matched and events)):
        # Synaptic summation: if the only pending wake events are non-urgent answer-wakes from a
        # multi-ask sitting that still has sibling colleague turns running/ready, wait briefly so
        # sibling answers coalesce into one Attention Allocator turn instead of ping-ponging per reply.
        hold_for_siblings = False
        if state["serial"] and events and not urgent and all(e["event"].get("answers") for e in events):
            exec_ids = {e["event"].get("ask_execution") for e in events if e["event"].get("ask_execution")}
            if exec_ids:
                sibling_active = any(
                    j["kind"] == "turn"
                    and j["state"] not in db.FINAL
                    and j["state"] != "parked"
                    and j["target"] != "strategist"
                    and j.get("parent") in exec_ids
                    for j in jobs_list
                )
                if sibling_active:
                    hold_for_siblings = True
        if not hold_for_siblings and sitting(
            out,
            "Opening sitting" if not state["serial"] else "Programme update",
            events=[r["event"] for r in events],
            delivery=[e["event"]["delivery"] for e in events if "delivery" in e["event"]],
        ):
            for event in events:
                db.write(out, "wake/" + db.key(event["event"]), dict(event, delivered=True))
            jobs_list = db.current_jobs(out, cfg)
    current = [r for r in jobs_list if r["state"] not in db.FINAL and r["state"] != "parked"]
    # Quiescent wake (Bug #6 fix + Quota Guard #1):
    # When everything goes completely quiet (no active/ready jobs, no pending signals, no open lead that peers can still take),
    # wake the Attention Allocator ONCE per new non-strategist completion signature so Hybrid can never deadlock silently
    # AND can never spin on idle if the Attention Allocator chooses not to launch new work.
    if hybrid and state.get("serial") and not current and not running and matched and not db.read(out, "closure"):
        pending_sigs = any(not s.get("issued") for s in db.rows(out, "signals"))
        if not pending_sigs:
            non_orch_done = [
                (j["id"], j.get("state"), j.get("finished") or j.get("served") or 0)
                for j in jobs_list
                if j.get("target") != "strategist" and j["state"] in db.FINAL
            ]
            last_non_orch_msg = max(
                (m["id"] for m in messages if m.get("from") not in ("strategist", "orchestrator")),
                default=0,
            )
            quiet_sig = db.key(len(non_orch_done), max((x[2] for x in non_orch_done), default=0), last_non_orch_msg)
            from hybrid import initiative

            # The signature comes first: it is cheap, and the lead catalogue is not.
            if (
                quiet_sig != state.get("last_quiet_sig")
                and (non_orch_done or last_non_orch_msg)
                and initiative.exhausted(out, cfg, messages, jobs_list)
            ):
                if sitting(out, "All work quiet — review frontier and decide next step"):
                    db.write(out, "sitting", dict(db.read(out, "sitting"), last_quiet_sig=quiet_sig))
                    jobs_list = db.current_jobs(out, cfg)
    active = [r for r in jobs_list if r["id"] in running]
    used = {r["target"] for r in active if r["target"]}
    active_lines = {r["line"] for r in active}
    reserved = {"pipeline", "submit"}
    busy = {r["kind"] for r in active}
    holds = set()
    for request in db.rows(out, "human_waits"):
        if not request.get("active"):
            continue
        if not db.profile(out, cfg).get("available") or any(
            m.get("reply_to") == request["message"] and m["from"] == "human" and not m["context"].get("progress")
            for m in messages
        ):
            db.write(out, "human_waits/" + str(request["message"]), dict(request, active=False))
        else:
            holds.add(request["execution"])
    candidates = [r for r in jobs_list if r["state"] == "ready" and r["id"] not in running and r["id"] not in holds]
    last = {r["line"]: r.get("served", 0) for r in sorted(jobs_list, key=lambda j: j.get("served", 0))}

    def order(r):
        rank = r["rank"]
        if rank == 1 and not any(
            r["id"] in caller.get("pending", []) or r["data"].get("message") in caller.get("wait", [])
            for caller in current
            if caller["state"] == "waiting"
        ):
            rank = 3
        if 1 < rank < 4 and time.time() - max(r["created"], r.get("served", 0)) >= 60:
            rank = 1
        r["dispatch_rank"] = rank
        background = routine(r)
        age = time.time() - max(r["created"], r.get("served", 0))
        if overdue_review(r):
            r["dispatch_rank"] = 1
            return 1, False, False, -1, r["created"]
        if background and rank and age < 300:
            r["dispatch_rank"] = 3
            return 3, True, True, 0, r["created"]
        return rank, False, r["line"] in active_lines, last.get(r["line"], 0), r["created"]

    candidates.sort(key=order)
    for row in candidates:
        if row["rank"] == 4 and any(r["rank"] < 4 and r["state"] == "ready" and r["id"] not in running for r in jobs_list):
            continue
        target = row["target"]
        if row["kind"] == "turn" and row["data"].get("forwarded") and target == "strategist" and not hybrid:
            continue
        if (target and target in used) or (row["kind"] in reserved and busy & reserved):
            continue
        if target:
            used.add(target)
        busy.add(row["kind"])
        yield row
