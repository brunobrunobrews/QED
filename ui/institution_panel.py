"""Read-only projections for the Hybrid workspace. Never send private turn transcripts."""
from pathlib import Path
import re

from shared import board
from store import jobs as store
from shared import knowledge
import projects
from shared import settings
from store import tracks as track_store
from shared import subprojects as sp


def stages(state, flow, running):
    """Only show Tight milestones when that pipeline is actually executing."""
    active = {w["kind"] for w in state["work"] if w["state"] == "running"}
    if "pipeline" in active and running and not state.get("closure"):
        return flow
    done = state.get("closure") == "complete" or (flow["proved"] and not state.get("sitting"))
    verified = done or state.get("closure") == "closing"
    opened = verified or bool(state.get("sitting", {}).get("serial"))
    verifying = "submit" in active and not verified
    return dict(flow, proved=done, percent=100 if done else 0, institutional=True, stages=[
        dict(key="opening",label="Opening",done=opened,active=running and not opened),
        dict(key="research",label="Research",done=verified,active=running and opened and not verified),
        dict(key="verify",label="Proof check",done=verified,active=running and verifying),
        dict(key="report",label="Final report",done=done,active=running and verified and not done),
    ])


def family(out, cfg):
    members = list(knowledge.family(out))
    root = members[0]
    family_cfg=cfg if root == Path(out).resolve() else projects.config(str(root))
    capacity = settings.parallel(family_cfg)
    channels={"messenger":0,"reply":0}
    extra_wait=0
    # Heartbeats start before a call acquires a slot. Do not count its queue
    # ticket as both a waiting caller and a running model.
    import launch_guard
    tickets = [t for file in (root/"research"/".capacity").glob("*.ticket")
               if (t:=sp.read_object(file)).get("pid") and launch_guard.alive(t["pid"])]
    rows = []
    for project in members:
        directory = str(project)
        beat = projects.heartbeat(directory) or {}
        live = projects.running(directory) and not beat.get("ended")
        active = beat.get("active", []) if live and beat.get("state") != "quiet" else []
        for call in active:
            lane=call.get("capacity_lane")
            if lane in channels and not call.get("waiting_until"):
                if call.get("queued_for_slot"):
                    extra_wait+=1
                else:
                    channels[lane]+=1
        active=[c for c in active if c.get("capacity_lane") not in channels]
        origin = sp.origin(project)
        queued = sum(t.get("line","").startswith(project.name+"/") for t in tickets)
        rows.append(dict(id=directory, label=projects.name(directory), root=project == root,
                         parent=origin.get("parent"), current=project == Path(out).resolve(),
                         live=bool(live), mode=projects.quick(projects.config(directory))["harness_mode"],
                         calls=max(0,sum(not x.get("waiting_until") for x in active)-queued)))
    return dict(projects=rows, limit=capacity["max_concurrent_agents"],
                calls=min(capacity["max_concurrent_agents"],sum(r["calls"] for r in rows)),
                communication=channels if family_cfg.get("network",{}).get("communication_capacity",True) else None,
                communicationQueued=extra_wait,queued=len(tickets))


def subject(r):
    d = r["data"]
    return (d.get("question") or d.get("agenda") or d.get("statement") or
            (d.get("body") if r["kind"] == "pipeline" else "") or
            ("Review new evidence" if d.get("watch") else ""))


def project_work(out, jobs, messages):
    by_id = {j["id"]: j for j in jobs}
    by_msg = {m["id"]: m for m in messages}
    children = {r["id"]: r for r in sp.requests(out)}
    holds = {w["execution"] for w in store.rows(out, "human_waits") if w["active"]}
    result = []
    for r in jobs:
        d = r["data"]
        target = r["target"]
        if not target:
            target = {"verify":"detailed_verifier", "adversarial":"adversarial",
                      "strategize":"strategists", "decompose":"decomposer",
                      "literature":"literature_survey", "seminar":"seminar"}.get(r["kind"], "")
        child = children.get(r.get("child"), {})
        pending = [by_id[k]["kind"] for k in r.get("pending", []) if k in by_id and by_id[k]["state"] not in store.FINAL]
        requests = [dict(message=i, to=by_msg.get(i, {}).get("to", [])) for i in r.get("wait", [])]
        state = r["state"]
        if r["id"] in holds and state not in store.FINAL and state != "parked":
            state = "human_wait"
        thread = str(d.get("thread") or d.get("message") or d.get("discussion") or "").lstrip("#TM")
        record = dict(id=r["id"], state=state, actor=r["actor"], target=target, kind=r["kind"],
                      number=r.get("number"), sitting=r.get("sitting"), question=subject(r),
                      started=r.get("started"), created=r["created"], finished=r.get("finished"),
                      watch=d.get("watch"), sources=d.get("sources", []), voluntary=d.get("voluntary",False),
                      priority=r.get("rank"), parent=by_id.get(r.get("parent"), {}).get("number"),
                      pending=pending, waits=requests, thread=int(thread) if thread.isdecimal() else None,
                      why=d.get("why") or r.get("reason"), direction=d.get("direction"),
                      success=d.get("success"), stop=d.get("stop_if"), mode=d.get("mode"),
                      child=child.get("step"), childState=child.get("state"),
                      interventions=r.get("interventions", []))
        if state in {"failed","withdrawn","rejected"} and isinstance(r.get("result"),str):
            record["why"] = r["result"]
        result.append(record)
    return result


def details(out, cfg):
    mode = settings.research_mode(cfg)
    jobs = [r if r.get("mode","hybrid")==mode or r["state"] in store.FINAL
            else dict(r,state="parked",reason="Saved for "+r.get("mode","hybrid").title())
            for r in store.rows(out)]
    messages = board.read_all(out)
    work = project_work(out, jobs, messages)
    members = family(out, cfg)
    account = store.read(store.root(out), "account")
    report = Path(out, "research", "final-report.md")
    done = [r for r in work if r["state"] in store.FINAL]
    return dict(family=members, work=[r for r in work if r["state"] not in store.FINAL],
                history=sorted(done, key=lambda r:r["finished"] or r["created"], reverse=True),
                tracks=track_store.views(out, cfg=cfg, jobs=jobs),
                account={k:account.get(k) for k in ("statement","stale","sources","created")} if account.get("statement") else None,
                report=sp.read(report) if store.read(out,"closure").get("state")=="complete" else "",
                pages=[dict(id=p["id"],seat=p["seat"],created=p["created"],revision=p["revision"])
                       for p in store.rows(out,"pages") if "seat" in p],
                deliveries=[dict(message=r["message"],target=r["target"],state=r["state"])
                            for r in store.rows(out,"deliveries") if "message" in r])


def read_page(out, page):
    entry = store.read(out, "pages/"+store.key(page))
    if not entry or entry.get("id") != page:
        raise ValueError("This notebook page is unavailable.")
    return {key:value for key,value in entry["data"].items() if key in
            ("body","report","claim","conditions","next","obstruction","evidence","artifacts","resume_when","index")}


def thread(out, message):
    if not re.fullmatch(r"[1-9]\d*", message):
        raise ValueError("Select a Board message.")
    messages = board.read_all(out)
    by_id = {m["id"]:m for m in messages}
    root = int(message)
    if root not in by_id:
        raise ValueError("This discussion is unavailable.")
    while (parent:=by_id[root].get("reply_to")) in by_id and parent < root:
        root = parent
    linked = {root}
    for m in messages:
        if m.get("reply_to") in linked:
            linked.add(m["id"])
    jobs = store.rows(out)
    links = store.discussion_links(jobs)
    questions = {j["id"]:subject(j) for j in jobs if j["kind"]=="investigation"}
    reports = {str(m.get("context",{}).get("chair_dispatch","")).split("/")[0]:m
               for m in messages if m.get("context",{}).get("research")}
    result = []
    for m in messages:
        if m["id"] not in linked:
            continue
        work = []
        for item in links.get(str(m["id"]),[]):
            jid = item["id"]
            if item["kind"]=="synthesizer":
                for key in item.get("connections",[]):
                    link=store.read(out,"connections/"+key)
                    if link and not link.get("stale"):
                        work.append(dict(item,text=link["reason"],answer=link["test"]))
            elif item["kind"]=="connector":
                insight = store.read(out,"insights/"+jid)
                if insight.get("role")=="connector":
                    work.append(dict(item,text=insight["statement"]))
            else:
                report = reports.get(jid,{})
                work.append(dict(item,text=questions.get(jid),report=report.get("id"),answer=report.get("text")))
        result.append(dict(m,linkedWork=work) if work else m)
    return result
