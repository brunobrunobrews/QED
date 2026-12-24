"""Durable Hybrid execution records, delivery receipts, wakes, and run journal.

Layer 0 (store): pure on-disk state with zero model calls and zero imports of kernel/hybrid.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import time

from shared import board
from shared import family_chair
from shared import knowledge
from shared.locks import FileLock, read_json, retry_file_io, windows_file_busy
from shared import settings
from shared import subprojects as sp

FINAL = {"done", "cancelled", "rejected", "withdrawn", "failed"}
# How fast calls, tiredness and memory evaporate, and how long a failing seat rests.
PHEROMONE_HALF_LIFE_S = 1800.0
GATED = {"investigation", "project", "prove", "pipeline", "submit"}
CONTROL = {"prioritize", "redirect", "pause", "submit", "report"}
PRIVATE = {"verify", "adversarial", "decompose", "strategize", "literature"}
BLOCK = re.compile(r"^```qed[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)


def extract_blocks(raw: str) -> tuple[str, list[str]]:
    """Split prose from fenced ```qed ... ``` command blocks."""
    commands = [m[1].strip() for m in BLOCK.finditer(raw or "")]
    return BLOCK.sub("", raw or "").strip(), commands


def key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def folder(out) -> Path:
    return Path(out, "research", "hybrid")


def root(out) -> Path:
    return next(knowledge.family(out))


def read(out, name: str) -> dict:
    try:
        value = read_json(folder(out) / (name + ".json"))
    except ValueError:
        return {}
    except OSError as exc:
        if windows_file_busy(exc):  # A busy record is there. Calling it empty would let the next write replace it.
            raise
        return {}
    return value if isinstance(value, dict) else {}


def write(out, name: str, data: dict) -> None:
    path = folder(out) / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    sp.write(path, data)


def lock(out) -> FileLock:
    folder(out).mkdir(parents=True, exist_ok=True)
    return FileLock(folder(out) / ".inbox.lock")


def paused(out) -> dict | None:
    """Read strategies/pause.json without importing Tight's strategies monolith."""
    try:
        with open(Path(out, "strategies", "pause.json"), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return None


def lane(row: dict) -> str:
    """Priority lane for messenger, direct human/forwarded reply turns, and synthesis of newly settled claims."""
    if row["kind"] == "messenger":
        return "messenger"
    if row["kind"] == "turn" and row["data"].get("message") and (
        row["data"].get("forwarded") or row["data"].get("message_from") == "human"
    ):
        return "reply"
    if row["kind"] == "turn" and row["target"] == "synthesizer" and any(
        d.get("new_verified") or d.get("urgent")
        for d in (e.get("delta") or {} for e in row["data"].get("evidence") or [] if isinstance(e, dict))
    ):
        return "synthesis"
    return ""


def post(out, actor, text, receipt_id, **fields):
    return board.post(
        out,
        actor,
        text,
        parse_mentions=False,
        context=dict(chair_dispatch=receipt_id, **fields),
    )


def receipt(message, target) -> str:
    """The delivery record path of one Board message to one recipient."""
    return "deliveries/" + key(message, target)


def advance(out, ref: str, state: str, **fields) -> None:
    """Move a delivery receipt. Only pending becomes delivered; answered stays answered."""
    item = read(out, ref)
    if (
        not item
        or state == "delivered" and item.get("state") != "pending"
        or state == "cancelled" and item.get("state") == "answered"
    ):
        return
    write(out, ref, dict(item, state=state, **fields))


def wake(out, event: dict) -> None:
    """Persist an idempotent wake event for the Attention Allocator."""
    write(out, "wake/" + key(event), dict(event=event, created=time.time()))


def journal(out, row: dict, **extra) -> None:
    """Write the numbered action journal entry for a Hybrid execution row."""
    data = row["data"]
    private = row["kind"] in PRIVATE
    result = None if private else row.get("result")
    if row["kind"] in ("turn", "investigation") and isinstance(result, list):
        result = [r.get("action") for r in result if isinstance(r, dict)]
    write(
        out,
        str(row["number"]),
        dict(
            number=row["number"],
            sitting=row.get("sitting"),
            action=row["kind"],
            agent=row["target"] or row["actor"],
            execution=row["id"],
            question=None if private else data.get("question"),
            reason=row["kind"] if private else data.get("why") or data.get("question") or row["kind"],
            result=result,
            done=row["state"] in FINAL,
            **extra,
        ),
    )


_ROW_TEXT_CACHE: dict[str, tuple[int, int, str]] = {}
_ROW_CACHE_MAX = 8192


def _read_row_fast(entry: os.DirEntry) -> dict:
    try:
        if entry.is_symlink() or not entry.is_file():
            return {}
        st = retry_file_io(entry.stat)
        cached = _ROW_TEXT_CACHE.get(entry.path)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            raw = cached[2]
        else:
            raw = retry_file_io(Path(entry.path).read_text, encoding="utf-8")
            if len(_ROW_TEXT_CACHE) >= _ROW_CACHE_MAX:
                _ROW_TEXT_CACHE.clear()
            _ROW_TEXT_CACHE[entry.path] = (st.st_mtime_ns, st.st_size, raw)
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def rows(out, group="jobs") -> list[dict]:
    target = folder(out) / group
    if not target.is_dir():
        return []
    out_rows = []
    with retry_file_io(os.scandir, target) as it:
        for entry in it:
            if entry.name.endswith(".json"):
                r = _read_row_fast(entry)
                if r:
                    out_rows.append(r)
    out_rows.sort(key=lambda r: r.get("created", 0))
    return out_rows


def current_jobs(out, cfg) -> list[dict]:
    """A mode change suspends unfinished work. Older unlabelled jobs belong to Hybrid."""
    mode = settings.research_mode(cfg)
    return [r for r in rows(out) if r.get("mode", "hybrid") == mode]


def job(out, jid) -> dict:
    if not re.fullmatch(r"I[a-f0-9]{24}", str(jid)):
        raise ValueError("Unknown execution ID.")
    return read(out, "jobs/" + jid)


def save(out, row: dict) -> None:
    write(out, "jobs/" + row["id"], row)


def enqueue(out, source, kind, actor, data, *, parent=None, target="", rank=3, gated=False) -> dict:
    jid = "I" + key(source)
    with lock(out):
        old = job(out, jid)
        if old:
            return old
        row = dict(
            id=jid,
            mode=read(out, "sitting").get("mode", "hybrid"),
            kind=kind,
            actor=actor,
            data=data,
            target=target,
            state="approval" if gated else "ready",
            revision=1,
            origin=source,
            created=time.time(),
            rank=rank,
            parent=(parent or {}).get("id"),
            line=(parent or {}).get("line", jid),
        )
        save(out, row)
        return row


def decisions(out, choices) -> None:
    """Validate the entire selected set before applying any revision."""
    if not isinstance(choices, list) or not choices:
        raise ValueError("Select one or more pending actions.")
    with lock(out):
        changes = {}
        for item in choices:
            if not isinstance(item, dict):
                raise ValueError("Expected a pending action.")
            row = job(out, item.get("id"))
            if (
                not row
                or row["id"] in changes
                or row["state"] != "approval"
                or row["revision"] != item.get("revision")
            ):
                raise ValueError("This decision has changed. Refresh the inbox.")
            action = item.get("action")
            if action == "edit":
                field = {"submit": "proof", "seminar": "agenda", "prove": "statement"}.get(row["kind"], "question")
                value = item.get("text")
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("Supply the revised text.")
                row.setdefault("previous", []).append(dict(row["data"]))
                row["data"][field] = value.strip()
                row["data"].pop("body", None)
                row["revision"] += 1
            elif action == "approve":
                row.update(state="ready", approved=row["revision"])
            elif action in ("reject", "withdraw"):
                row.update(
                    state="rejected" if action == "reject" else "withdrawn",
                    result=item.get("reason") or "Human " + action,
                )
            else:
                raise ValueError("Unknown decision.")
            row["decided"] = time.time()
            changes[row["id"]] = row
        for row in changes.values():
            save(out, row)
            if row["state"] in FINAL:
                wake(out, dict(execution=row["id"], result=row["result"]))


def reconcile_gates(out, cfg) -> None:
    review = family_chair.human_review(out, cfg)
    with lock(out):
        for row in current_jobs(out, cfg):
            if row["kind"] not in GATED or row.get("started") or row.get("approved") == row["revision"]:
                continue
            if row["state"] in ("ready", "approval"):
                state = "approval" if review else "ready"
                if state != row["state"]:
                    row["state"] = state
                    save(out, row)


def claim(out, jid, cfg):
    review = family_chair.human_review(out, cfg)
    with lock(out):
        row = job(out, jid)
        if not row or row["state"] != "ready":
            return None
        if (
            review
            and row["kind"] in GATED
            and not row.get("started")
            and row.get("approved") != row["revision"]
        ):
            row.update(state="approval")
            save(out, row)
            return None
        row.update(state="running", started=row.get("started") or time.time())
        save(out, row)
        return row


def profile(out, cfg) -> dict:
    base = out if knowledge.independent(out) else root(out)
    data = read(base, "human")
    if not family_chair.human_review(out, cfg) or not data.get("joined"):
        return {"joined": False, "available": False}
    return data


def participant(out, cfg, data) -> dict:
    if not family_chair.human_review(out, cfg):
        raise ValueError("Research participation is available in HITL.")
    base = root(out)
    old = read(base, "human")
    info = dict(
        joined=bool(data.get("joined")),
        available=bool(data.get("available")),
        topic=str(data.get("topic", "")).strip(),
        interests=str(data.get("interests", "")).strip(),
    )
    if not info["joined"]:
        info["available"] = False
    write(base, "human", info)
    if not info["available"]:
        for project in knowledge.family(base):
            for wait in rows(project, "human_waits"):
                if wait["active"]:
                    write(project, "human_waits/" + str(wait["message"]), dict(wait, active=False))
    if old != info:
        text = (
            ("I'm working on " + info["topic"] if info["topic"] else "Available for research")
            if info["available"]
            else "Away from research"
        )
        board.post(str(out), "human", text, parse_mentions=False, context={"participation": True})
    return info


def hold_conversation(out, cfg, message, active) -> None:
    if not profile(out, cfg)["available"]:
        raise ValueError("Set yourself available to request a wait.")
    item = next(
        (m for m in board.read_all(out) if m["id"] == message and "human" in m["to"] and m["context"].get("request")),
        None,
    )
    if not item or not item["context"].get("execution"):
        raise ValueError("Choose an active research invitation.")
    jid = item["context"]["execution"]
    with lock(out):
        row = job(out, jid)
        if active and (not row or row["state"] in FINAL or row.get("role") == "strategist"):
            raise ValueError("That conversation has ended or is coordinating the programme. Reply on the Board.")
        write(out, "human_waits/" + str(message), dict(active=active, message=message, execution=jid))
    board.post(
        out,
        "human",
        "Please wait for my contribution." if active else "Please carry on.",
        to=[item["from"]],
        reply_to=message,
        parse_mentions=False,
        context=dict(progress=True),
    )


def worker_workspace(out, row, *, create: bool = True) -> Path:
    """Dedicated per-worker scratch workspace directory inside research/hybrid/workspaces/."""
    raw = str((row or {}).get("seat") or (row or {}).get("target") or (row or {}).get("id") or "worker")
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._") or "worker"
    path = folder(out) / "workspaces" / safe
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def circuit_open(out, seat: str) -> bool:
    """Whether a seat that kept failing is still resting. Then it gets another try, and failing again rests it again."""
    if not seat:
        return False
    state = read(out, "circuit") or {}
    entry = state.get(seat)
    return bool(isinstance(entry, dict) and entry.get("open")
                and time.time() - float(entry.get("updated") or 0) < PHEROMONE_HALF_LIFE_S)



def discussion_links(jobs_list) -> dict:
    """Trace explicit discussions, recorded connections and chosen tests, never mere mentions."""
    links = {}
    for row in jobs_list:
        if row["kind"] == "investigation":
            k = str(row["data"].get("thread") or "").lstrip("#TM")
            refs = [k] if k.isdecimal() else []
            for q in row["data"].get("sample",[]):
                if not q.get("connection") or not row.get("choices",{}).get(q["key"]):
                    continue
                for ref in q["sources"]:
                    if re.fullmatch("M[1-9][0-9]*",ref) and ref[1:] not in refs:
                        refs.append(ref[1:])
        elif row.get("watch") == "synthesizer" and row["state"] == "done":
            refs = sorted({ref[1:] for link in row.get("connections",{}).values()
                           for ref in (link["source"],link.get("origin",""))
                           if re.fullmatch("M[1-9][0-9]*", ref)})
        elif row.get("watch") == "connector" and row["state"] == "done" and isinstance(row.get("result"), str):
            text = row["result"].strip()
            refs = [] if text.startswith("PASS") else sorted(set(re.findall(r"\bM([1-9]\d*)\b", text)))
        else:
            continue
        for k in refs:
            links.setdefault(k, []).append(
                dict(
                    id=row["id"],
                    number=row.get("number"),
                    state=row["state"],
                    seat=row.get("seat") or row["target"],
                    kind=row.get("watch") or row["kind"],
                    **({"connections":[key for key, link in row["connections"].items() if "M"+k in (link["source"],link.get("origin"))]}
                       if row.get("connections") else {}),
                )
            )
    return links


def overview(out, cfg, *, include_profile=True) -> dict:
    jobs_list = current_jobs(out, cfg)
    return dict(
        mode=settings.research_mode(cfg),
        human=profile(out, cfg) if include_profile else {},
        capacity=settings.parallel(cfg)["max_concurrent_agents"],
        discussionLinks=discussion_links(jobs_list),
        approvals=[
            {k: r.get(k) for k in ("id", "kind", "revision", "actor", "data", "line", "created")}
            for r in jobs_list
            if r["state"] == "approval"
        ],
        work=[
            dict(
                id=r["id"],
                state=r["state"],
                kind=r["kind"],
                actor=r["actor"],
                target=r["target"],
                line=r["line"],
                reason=r.get("reason", ""),
                question=r["data"].get("question") or r["data"].get("agenda", ""),
            )
            for r in jobs_list
            if r["state"] not in FINAL
        ],
        colleagues=rows(out, "roster"),
        sitting=read(out, "sitting"),
        closure=read(out, "closure").get("state"),
    )


def diagnostics(out) -> dict:
    jobs_list = rows(out)
    return dict(
        executions=[
            {
                k: r.get(k)
                for k in ("id", "line", "parent", "actor", "kind", "state", "created", "started", "finished", "target", "reason", "interventions")
            }
            | {"question": r["data"].get("question")}
            for r in jobs_list
        ],
        deliveries=rows(out, "deliveries"),
        capacity=read(out, "health"),
    )
