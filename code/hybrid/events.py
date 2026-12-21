"""Passive, source-bound notifications and research referrals/dispositions."""
import time
from datetime import datetime
from pathlib import Path
from shared import board
from store import jobs as db
from store import records as evidence
from shared import lemma_bank as bank
from shared import settings


def records(out):
    return list({r["id"]: r for r in db.rows(out, "network")}.values())


def record(out, row, verb, d, source):
    actor, key = row["target"], db.key(source)
    with db.lock(out):
        if prior := db.read(out, "network/" + key):
            return prior
        args = d["args"]
        scope = d.get("scope", "")
        entry = dict(id=key, revision=key, author=actor, kind=verb, created=time.time(),
                     text=d["body"], refs=d.get("refs", ""), scope=scope)
        ref = next(iter(args), "") if verb == "unlisten" else d.get("replaces")
        current = records(out)
        old = next((x for x in current if x["revision"] == ref), {})
        if ref or verb == "unlisten":
            expected = "listen" if verb == "unlisten" else verb
            if not old or old["author"] != actor or old["kind"] != expected:
                raise ValueError("Expected your current revision.")
            if verb == "unlisten":
                entry = dict(old, active=False, created=time.time(), revision=key, reason=d["body"])
            entry.update(id=old["id"], previous=ref)
        if verb == "refer":
            entry.update(address=d["address"], question_key=d["question_key"], edition_ref=d["edition_ref"])
        elif verb == "disposition":
            entry.update(question_key=d["question_key"], edition_ref=d["edition_ref"], status=args[1],
                         refs=args[2:], confirmed=d["confirmed"])
        elif verb == "listen":
            if d.get("unless-peer") and args[:1] != ["settled"]:
                raise ValueError("--unless-peer requires listen settled.")
            if args in (["opportunity"], ["community"], ["practice"]):
                args = [args[0], "*"]
            if len(args) < 2 or args[0] not in ("reply", "claim", "at", "finding", "opportunity", "settled"):
                raise ValueError("Use listen settled current, reply M1, claim L1, finding WORDS or at ISO_DATE_WITH_ZONE.")
            trigger, target = args[0], " ".join(args[1:])
            if trigger == "settled":
                if d.get("repeat") or not entry["text"]:
                    raise ValueError("Explain the follow-up decision. A fixed group settles only once.")
                mode = db.read(out, "sitting").get("mode", "hybrid")
                jobs = {str(j["number"]): j for j in db.rows(out) if j["kind"] == "investigation"
                        and j.get("number") and j.get("mode", "hybrid") == mode and j["state"] not in db.FINAL}
                numbers = list(jobs) if target == "current" else list(dict.fromkeys(a.lstrip("#") for a in args[1:]))
                if not numbers or any(n not in jobs for n in numbers):
                    raise ValueError("Choose current or unfinished investigation numbers from status.")
                entry.update(jobs=[jobs[n]["id"] for n in numbers], mode=mode,
                             unless_peer=bool(d.get("unless-peer")))
                target = " ".join("#" + n for n in numbers)
            if trigger == "at":
                if d.get("repeat"):
                    raise ValueError("A dated reminder fires once.")
                dt = datetime.fromisoformat(target)
                if dt.tzinfo is None:
                    raise ValueError("Include a time zone.")
                try:
                    entry["due"] = dt.timestamp()
                except (OSError, OverflowError) as e:
                    raise ValueError("Date out of range.") from e
            if trigger == "claim":
                item = bank.get(out, target)
                entry["baseline"] = evidence.revision(item) if item else "absent"
            entry.update(trigger=trigger, target=target, active=True, repeat=bool(d.get("repeat")),
                         semantic=trigger == "finding" and not d.get("literal"),
                         wake=bool(d.get("wake")), cursor=board.last_id(out))
            if entry["semantic"] and entry["wake"]:
                raise ValueError("Conceptual matches are advisory. Use --literal for an exact wake trigger.")
        elif verb != "unlisten" and not entry["text"]:
            raise ValueError("Supply a description.")
        db.write(out, "network/" + key, entry)
        return entry


def practices(out, row):
    """Read-only compatibility for legacy practice adoptions in historical runs."""
    current = records(out)
    adopted = [r for r in current if r["kind"] == "adopt" and r["active"]]
    if not adopted:
        return []
    actor = row["target"]
    choices = {}
    for r in adopted:
        if not r["scope"] and r["author"] == actor:
            choices[r["practice"]] = r
    return [dict(revision=r["pinned"], suggestion=r["text"], source=r["revision"]) for r in choices.values()]


MAX_REPEAT_WAKES = 20


def deliver(out, sub, events):
    with db.lock(out):
        if db.read(out, "closure") or not any(r["revision"] == sub["revision"] and r.get("active") for r in records(out)):
            return
        pending = [(event, detail) for event, detail in events
                   if not db.read(out, "listener/" + db.key(sub["revision"], event))]
        if not pending:
            return
        token = "listener/" + db.key(sub["revision"], pending[0][0])
        fires = len([r for r in db.rows(out, "listener") if r.get("sub") == sub["revision"]])
        capped = bool(sub.get("repeat") and sub.get("wake") and fires + 1 >= MAX_REPEAT_WAKES)
        text = "Listener " + sub["trigger"] + " · " + sub["target"] + " · " + sub["text"] + "\n"
        text += "\n".join(event + " " + detail for event, detail in pending)
        if capped:
            text += "\n[Listener reached its automatic repeat-wake limit and has been deactivated.]"
        board.post(out, "harness", text, to=[sub["author"]], type="question" if sub["wake"] else "info",
                   parse_mentions=False, context=dict(chair_dispatch=token, listener=True, request=sub["wake"]))
        if not sub["repeat"] or capped:
            db.write(out, "network/" + db.key(token), dict(sub, matched=pending[-1][0], active=False, created=time.time()))
        for event, _ in pending:
            db.write(out, "listener/" + db.key(sub["revision"], event), dict(event=event, sub=sub["revision"], created=time.time()))


def match(out, row, d):
    if row.get("watch") != "connector" or len(d["args"]) != 2 or not d["body"]:
        raise ValueError("Connector match needs a listener revision, source and explanation.")
    ref, event = d["args"]
    source = next((v for v in row["data"].get("evidence", []) if isinstance(v, dict)
                   and v.get("candidate") == event and ref in v.get("interests", {})), None)
    sub = next((r for r in records(out) if r["revision"] == ref and r.get("semantic")), None)
    if not source or not sub:
        raise ValueError("Unrelated source or obsolete listener.")
    deliver(out, sub, [(event, "Possible connection · " + d["body"] + "\n" + source["passage"])])
    return "Reviewed"


def settled(out, sub, messages):
    """Follow a fixed cohort across restarts. Later assignments cannot extend it."""
    if db.read(out, "sitting").get("mode", "hybrid") != sub["mode"]:
        return
    group = [db.job(out, jid) for jid in sub["jobs"]]
    if not all(j and j["state"] in db.FINAL for j in group):
        return
    peers = {j["target"] for j in group}
    direct = ["M" + str(m["id"]) for m in messages if m["from"] in peers
              and (ctx := m.get("context") or {}).get("execution") in sub["jobs"]
              and (ctx.get("verb") in ("ask", "invite") or (ctx.get("verb") == "thread" and ctx.get("thread")))
              and any(t not in ("strategist", "human", "network", m["from"]) for t in m["to"])]
    delegated = [j["id"] for j in db.rows(out) if j["kind"] == "investigation"
                 and j["actor"] in peers and j["target"] != j["actor"]
                 and j.get("origin", "").split("/")[0] in sub["jobs"]
                 and j["state"] not in ("rejected", "cancelled", "withdrawn")]
    links = direct + delegated
    if links and sub["unless_peer"]:
        with db.lock(out):
            if any(r["revision"] == sub["revision"] and r.get("active") for r in records(out)):
                db.write(out, "network/" + db.key(sub["revision"], "peer"),
                         dict(sub, active=False, peer_activity=links, created=time.time()))
        return
    summary = "\n".join(f"#{j['number']} {j['state']} · {j['actor']} → {j['target']} · "
                        f"{j['data'].get('question', '')}" for j in group)
    deliver(out, sub, [("settled", summary + "\nDirect peer requests or investigations recorded: " +
                        (", ".join(links) or "none"))])


def notify(out, messages, cfg=None):
    if db.read(out, "closure"):
        return
    candidates = {}
    for sub in records(out):
        if sub["kind"] != "listen" or not sub["active"]:
            continue
        owner, trigger, target = sub["author"], sub["trigger"], sub["target"]
        events = []
        if trigger == "settled":
            settled(out, sub, messages)
        elif trigger == "at":
            if time.time() >= sub["due"]:
                events.append((target, ""))
        elif trigger == "claim":
            item = bank.get(out, target)
            stamp = evidence.revision(item) if item else "absent"
            state = "observed/" + db.key(sub["revision"])
            prev = db.read(out, state) or dict(stamp=sub.get("baseline", "absent"), seq=0)
            if stamp != prev["stamp"]:
                seq = prev["seq"] + 1
                deliver(out, sub, [(target + "@" + stamp + "#" + str(seq), "Previously " + prev["stamp"])])
                db.write(out, state, dict(stamp=stamp, seq=seq))
        else:
            for m in messages:
                if m["from"] == owner or m["context"].get("listener"):
                    continue
                event = "M" + str(m["id"])
                if m["id"] <= sub["cursor"]:
                    continue
                if (trigger == "opportunity" and not m["to"] and (m["context"].get("thread") == "discussion"
                        or m["type"] == "question" or (m["context"].get("research") and "?" in m["text"]))
                        and (target == "*" or target.casefold() in m["text"].casefold())):
                    events.append((event, m["text"]))
                if trigger == "reply" and "M" + str(m.get("reply_to")) == target:
                    events.append((event, ""))
                if trigger != "finding" or m["id"] <= sub["cursor"] or not m["context"].get("research"):
                    continue
                if target.casefold() in m["text"].casefold():
                    events.append((event, m["text"]))
                elif sub.get("semantic") and not m["context"].get("derived") and settings.parallel(cfg or {})["lightbulb"]:
                    candidates.setdefault(event, dict(candidate=event, passage=m["text"], interests={}))["interests"][sub["revision"]] = target
        if events:
            deliver(out, sub, events)
    for event, packet in candidates.items():
        ident = "signals/" + db.key("interest", event)
        if not db.read(out, ident):
            db.write(out, ident, dict(id=ident, source=Path(out).name + "/" + event, target="connector",
                                       created=time.time(), material=packet))
