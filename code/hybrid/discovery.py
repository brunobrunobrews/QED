"""Revision-bound comparisons. Derive offers from receipts, never enqueue a model here."""
from datetime import datetime
from pathlib import Path
import re
import time

from shared import board, knowledge, lemma_bank, subprojects as sp
from store import jobs as db, records, tracks as track_store


def public(m):
    ctx = m.get("context") or {}
    research = ctx.get("research") or ctx.get("verb") in ("post", "reply")
    return (not m.get("to") and research and not ctx.get("listener")
            and not ctx.get("withdrawn") and not ctx.get("wrap_up")
            and not ctx.get("derived") and m.get("from") not in ("harness", "human"))


def _time(value):
    if isinstance(value, (int, float)):
        return value
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return 0


def _sources(out, messages=None):
    """Only the local public Board and knowledge visible under the current family boundary."""
    here = Path(out).resolve()
    result = {}
    # Use recorded execution provenance only. A researcher can work on several tracks.
    jobs = db.rows(out)
    questions = db.rows(out, "questions")
    ids = {q["id"]: q["track"] for q in questions if q.get("track")}
    keys = {q["key"]: q["track"] for q in questions if q.get("track") and q.get("key")}
    by_job = {j["id"]: track_store.job_tracks(j, ids, keys) for j in jobs}
    # Old runs predate explicit job tags. An opening action's ID or a Track: header
    # is usable evidence. A bare mention in prose or an author's usual role is not.
    opened = {}
    for track in track_store.all_tracks(out):
        execution = str(track.get("source") or "").split("/")[0]
        if execution:
            opened.setdefault(execution, set()).add(track["id"])
    for job in jobs:
        if not by_job[job["id"]]:
            tid = track_store.infer_track(out, job["data"].get("question"))
            by_job[job["id"]] = {tid} if tid else opened.get(job["id"], set())
    origins = {}
    for job in jobs:
        tracks = by_job[job["id"]] or by_job.get(job.get("parent"), set())
        refs = [*job.get("banked", []), job.get("report_ref")]
        if job["kind"] == "verify" and isinstance(job.get("result"), dict):
            refs.append(job["result"].get("bank_id"))
        for ref in filter(None, refs):
            origins.setdefault(ref, set()).update(tracks)

    def track_origin(ref, ctx):
        tid = track_store.clean_tid(ctx.get("track"))
        if tid:
            return tid
        execution = ctx.get("execution") or str(ctx.get("chair_dispatch") or "").split("/")[0]
        tracks = origins.get(ref) or by_job.get(execution) or set()
        return next(iter(tracks)) if len(tracks) == 1 else ""

    for root in knowledge.visible(out):
        prefix = "" if root == here else root.name + "/"
        claims = {c["id"]:c for c in lemma_bank.load(root) if c["status"] != "archived"}
        pins = {k:records.revision(c) for k,c in claims.items()}

        def add(ref, data, text, ts, author, **extra):
            cited = {k:pins[k] for k in re.findall(r"\bL[1-9]\d*\b", text) if k in pins}
            key = prefix + ref
            result[key] = dict(ref=key, revision=db.key(data, cited), text=text, ts=_time(ts),
                               author=author, **extra)

        public_posts = {}
        withheld = set()
        if root == here:
            for m in messages if messages is not None else board.read_all(root):
                dispatch = m["context"].get("chair_dispatch")
                if dispatch and not public(m):
                    withheld.add(dispatch)
                if public(m):
                    ctx = m["context"]
                    if ctx.get("record") in ("checkpoint","finding") and ctx.get("chair_dispatch"):
                        public_posts[ctx["chair_dispatch"]] = m
                    else:
                        ref = "M"+str(m["id"])
                        add(ref,m,m["text"],m["ts"],m["from"],mid=m["id"], track=track_origin(ref,ctx))
        for key, c in claims.items():
            if c["status"] in ("verified","refuted"):
                archived = db.read(root, "versions/" + db.key(key, pins[key]))
                add(key, pins[key], c["status"] + " · " + c["statement"],
                    archived.get("created") or c.get("ts"), c.get("author"),
                    track=track_origin(key,c.get("source") or {}) if root == here else "")
        for file in sorted((root/"research").glob("*.json")):
            if file.is_symlink() or not file.name.startswith(("checkpoint-", "note-")):
                continue
            note = sp.read_object(file)
            if not note or note.get("status") in ("withdrawn","refuted","stale","closed","resolved"):
                continue
            text = "\n".join(f"{k}: {note[k]}" for k in ("established","claim","conditions","evidence",
                              "obstruction","obstacle","next","resume_when") if note.get(k))
            if not text:
                continue
            # A public notebook post and its searchable note describe one event.
            note_origin = note.get("call") or note.get("source")
            if isinstance(note_origin,str) and note_origin in withheld:
                continue
            post = public_posts.get(note_origin) if isinstance(note_origin,str) else None
            mid = post and post["id"]
            if post and not file.stem.startswith("checkpoint-"):
                ref = "M"+str(mid)
            else:
                ref = file.stem
            stable = {k:v for k,v in note.items() if k not in ("reports","sources")}
            add(ref, stable, text, note.get("ts") or file.stat().st_mtime,
                note.get("address") or note.get("actor"), condition=note.get("resume_when"),
                mid=mid, literal=post["text"] if post else text, cursor=note.get("cursor",mid),
                track=(note.get("route") or track_origin(ref,post["context"] if post else note)) if root == here else "")
    return result


def _track_interest(track: dict) -> dict | None:
    """Turn a live track's current missing step / target into an implicit cross-track interest."""
    if not track or track.get("phase") not in ("probe", "deepen"):
        return None
    plan = str(track.get("plan") or "").strip()
    target = str(track.get("target") or "").strip()
    if not plan and not target:
        return None
    tid = track["id"]
    step_ts = track_store.step_at(track)
    rev = db.key("track-interest", tid, plan, target, step_ts, track.get("bridge"), track.get("kill_condition"))
    condition = f"Advance {tid} ({track.get('title', '')}) past its current missing step: {(plan or target)[:320]}"
    text = "\n".join(
        part for part in (
            f"track: {tid} ({track.get('title', '')})",
            f"target: {target}" if target else "",
            f"bridge: {track.get('bridge', '')}" if track.get("bridge") else "",
            f"plan: {plan}" if plan else "",
            f"kill: {track.get('kill_condition', '')}" if track.get("kill_condition") else "",
        ) if part
    )
    return dict(
        id="track/" + tid,
        revision=rev,
        author="harness",
        target=condition,
        text=text,
        created=step_ts or float(track.get("created") or 0),
        origin="",
        recruit=True,
        implicit=True,
        history=True,
        track=tid,
        track_interest=True,
    )


def interests(out, subscriptions, sources):
    for sub in subscriptions:
        if sub.get("active") and sub.get("semantic"):
            yield sub
    for src in sources.values():
        condition = str(src.get("condition") or "").strip()
        if condition.casefold().strip(".") not in ("","none","never","n/a","false","no","-") and "/" not in src["ref"]:
            yield dict(id=src["ref"], revision=src["revision"], author=src["author"],
                       target=condition, text=src["text"], created=src["ts"],
                       origin="M"+str(src["mid"]) if src.get("mid") else "",
                       recruit=True, implicit=True, track=src.get("track"), cursor=src.get("cursor"))
    for t in track_store.all_tracks(out):
        ti = _track_interest(t)
        if ti:
            yield ti


def pair_id(interest, source):
    return db.key(interest["id"], interest["revision"], source["ref"], source["revision"])


def packet(out, subscriptions, limit=24):
    """Freeze just the comparisons shown. Unseen pairs stay eligible even after PASS."""
    if knowledge.independent(out):
        return []
    sources = _sources(out)
    covered = {k for batch in db.rows(out,"comparison-receipts") for k in batch["pairs"]}
    candidates = sorted(sources.values(),key=lambda s:(s["ts"],s["ref"]))
    groups = []
    for sub in interests(out, subscriptions, sources):
        pending = []
        for src in candidates:
            if sub["id"] == src["ref"] or (not sub.get("implicit") and src["author"] == sub["author"]):
                continue
            if sub.get("track_interest") and src.get("track") and src.get("track") == sub.get("track"):
                continue
            if not sub.get("history"):
                if src.get("mid") and sub.get("cursor") is not None:
                    if src["mid"] <= sub["cursor"]:
                        continue
                elif src["ts"] < int(sub["created"]):
                    continue
            if src.get("mid") and not sub.get("implicit") and sub["target"].casefold() in src.get("literal",src["text"]).casefold():
                continue  # The direct listener path owns literal Board hits.
            key = pair_id(sub,src)
            if key in covered or db.read(out,"connections/"+key):
                continue
            pending.append(dict(id=key, interest=sub["id"], subscription=sub["revision"],
                                condition=sub["target"][:500], obstacle=sub["text"][:650],
                                source=src["ref"], revision=src["revision"], finding=src["text"][:900]))
            if len(pending) == limit:
                break
        if pending:
            groups.append(pending)
    # Interleave interests so one long history cannot monopolize a reading.
    return [g[i] for i in range(limit) for g in groups if i < len(g)][:limit]


def resolve(out, subscriptions, item):
    if knowledge.independent(out) or db.read(out,"closure"):
        return None
    sources = _sources(out)
    src = sources.get(item["source"])
    for sub in interests(out, subscriptions, sources):
        if sub.get("track_interest") and src and sub.get("track") == src.get("track"):
            continue
        if src and pair_id(sub, src) == item["id"]:
            return sub,src
    return None


def save(out, sub, src, reason, test, job, *, direct=False):
    key = pair_id(sub, src)
    value = dict(id=key, interest=sub["id"], subscription=sub["revision"], author=sub["author"],
                 source=src["ref"], revision=src["revision"], reason=reason, test=test,
                 effect="recruit" if sub.get("recruit") else "wake" if sub.get("wake") else "notify",
                 implicit=bool(sub.get("implicit")), direct=direct, created=time.time(), job=job,
                 track=sub.get("track"), origin=sub.get("origin",""), evidence=src["text"][:900], condition=sub["target"])
    db.write(out,"connections/"+key,value)
    return value


def current(out, messages, subscriptions, *, reconcile=False):
    links = db.rows(out, "connections")
    if not any(not link.get("stale") for link in links):
        return
    sources = {} if knowledge.independent(out) else _sources(out,messages)
    by_id = {s["id"]:s for s in subscriptions}
    for item in links:
        if item.get("stale"):
            continue
        src = sources.get(item["source"])
        if item["interest"].startswith("track/"):
            t = track_store.get(out, item["interest"].split("/", 1)[1])
            sub = _track_interest(t) if t else None
        else:
            sub = sources.get(item["interest"]) if item["implicit"] else by_id.get(item["interest"])
        same_track = sub and src and sub.get("track_interest") and sub.get("track") == src.get("track")
        if sub and src and not same_track and sub["revision"] == item["subscription"] and src["revision"] == item["revision"]:
            yield item
        elif reconcile:
            # No quoted text survives loss of access. The receipt keeps the audit history.
            key=item["id"]
            affected = {j["target"] for j in db.rows(out) if j.get("started")
                        and any(q.get("connection")==key for q in j["data"].get("sample",[]))}
            if sub and sub["revision"] == item["subscription"] and not item["implicit"] and item["effect"] != "recruit":
                affected.add(item["author"])
            if affected:
                board.post(out,"harness","Correction: a source or interest behind connection " + key +
                           " changed. Recheck the evidence before relying on it.", to=sorted(affected),
                           parse_mentions=False, context=dict(listener=True,request=False,chair_dispatch="stale/"+key))
            db.write(out,"connections/"+key,dict(item, stale=True, invalidated=time.time()))


def offers(out, messages, subscriptions):
    for c in current(out,messages,subscriptions):
        if c["effect"] != "recruit":
            continue
        yield dict(key=c["id"], revision=c["id"], connection=c["id"], source=c["source"],
                   question=c["test"], status="open", group=c["interest"], author=c["author"],
                   sources=[c["interest"],*([c["origin"]] if c.get("origin") else []),c["source"]], why=c["reason"], conditions=c["condition"],
                   evidence=c["evidence"], born=c["created"], related_track=c.get("track"),
                   interested_in=c["implicit"])
