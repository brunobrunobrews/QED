"""Retrospective review. No research runner, Board writes or project-control actions."""
import asyncio
import json
from pathlib import Path
import re
from shared import provider_sessions

from shared import board
from store import jobs as hybrid_store
from shared import knowledge
from shared import ledger
from shared import model_runner
from shared import prompt_text
from shared import roles
from shared import subprojects as sp


def evidence(out, notes):
    """Bound model input while preserving stable references to the original local records."""
    rows = {}

    def add(key, value, size=1200):
        text = json.dumps(value, ensure_ascii=False)
        rows[key] = text if len(text) <= size else text[:size] + " [excerpt]"

    from modes.tight import research_landscape
    from store import jobs as hybrid_store
    for group, data in hybrid_store.diagnostics(out).items():
        add("hybrid/"+group, data[-40:] if isinstance(data,list) else data, 10000)
    add("portfolio", research_landscape.portfolio(out), 6000)
    calls = ledger.entries(out)
    for i, c in list(enumerate(calls, 1))[-40:]:
        add(f"call/{i}", {k: c.get(k) for k in ("ts", "call", "seconds", "ok", "activity")}, 450)
    usage = sp.read_object(Path(out, "token_usage.json")).get("calls", [])
    for i, c in list(enumerate(usage, 1))[-30:]:
        add(f"usage/{i}", {k: c.get(k) for k in ("name", "model", "input_tokens", "output_tokens",
                                                  "cache_read_tokens", "elapsed_s")})
    for msg in board.read_all(out)[-20:]:
        add(f"board/{msg['id']}", {k: msg.get(k) for k in ("ts", "from", "type", "text")})
    from shared import decision_inbox
    folder = hybrid_store.folder(out)
    for n in sorted(int(p.stem) for p in folder.glob("*.json") if re.fullmatch(r"[1-9][0-9]{0,8}",p.stem))[-12:]:
        row = sp.read_object(folder/f"{n}.json")
        activity = decision_inbox.view(out,n)
        jobs = row.get("jobs") or []
        if isinstance(jobs, list) and jobs:
            add(f"ownership/{n}", [dict(owner=j.get("resume") or j.get("to") or j.get("custom"),
                purpose=str(j.get("question", ""))[:230]) for j in jobs if isinstance(j, dict)], 2000)
        add(f"decision/{n}", dict(action=row.get("action"), reason=row.get("reason"),
            tools=activity.get("tools"), subjects=[p["subject"] for p in activity.get("progress",[])],
            requests=[(m["kind"],m["acknowledged"]) for m in activity.get("messages",[])]))
    from modes.tight import investigations
    for row in investigations.read(out)["tasks"].values():
        add("investigation/" + row["id"], {k:row[k] for k in
            ("state","owner","parent","test","history")})
    bank = list(knowledge.records(out, local=True))
    for item in [x for x in bank if x["kind"] == "judgment"][-12:] + bank[-12:]:
        add(item["id"], item)
    for note in notes[-30:]:
        add("observation/" + note["id"], note)
    beat = sp.read_object(Path(out, "heartbeat.json"))
    add("history", dict(stage=beat.get("stage"), ended=beat.get("ended"), total_calls=len(calls),
                        total_usage_records=len(usage), total_bank_records=len(bank), observations=len(notes)))
    return rows


class Usage:
    def __init__(self):
        self.calls = []

    def record(self, call_name, input_tokens, output_tokens, elapsed, provider="", model="", extra=None):
        self.calls.append(dict(name=call_name, input=input_tokens, output=output_tokens,
                               seconds=round(elapsed, 1), provider=provider, model=model))


async def ask(cfg, packet, tracker, number, out=None):
    import kernel
    role = roles.agent(cfg, "methodologist")
    provider, opts = model_runner.resolve_agent_provider_config(cfg, role)
    opts.update(tools=[], permission_mode="plan", approval_mode="plan", _methodologist=True,
                call_timeout_seconds=min(float(opts.get("call_timeout_seconds") or 600), 600))
    with provider_sessions.restricted(out or ".", "methodologist", isolated=not out, prefix="qed-methodologist-") as scratch:
        claude = None
        if provider == "claude":
            claude = model_runner.make_claude_options(opts, scratch)
            claude.update(call_timeout_seconds=opts["call_timeout_seconds"], checkpoint_only=True)
        return await kernel.invoke(
            provider, json.dumps(packet, ensure_ascii=False), scratch, {**cfg, provider: opts}, claude_opts=claude,
            instructions=prompt_text.load("roles/methodologist")+"\n"+prompt_text.load("shared/investigations#method"),
            tracker=tracker, call_name=f"methodologist_{number}", project_dir=out)


def unpack(reply):
    raw = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", reply.strip())
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected a Methodologist report.")
    return data


def validate(row, records):
    for key in ("diagnosis", "recommendation", "tradeoffs", "validation"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError("Incomplete report. Missing " + key)
    refs = row.get("evidence")
    if not isinstance(refs, list) or not refs or any(not isinstance(k, str) or k not in records for k in refs):
        raise ValueError("The report must cite supplied historical evidence.")
    report = {k: row[k] for k in ("diagnosis", "recommendation", "tradeoffs", "validation")}
    report["evidence"] = {k: records[k] for k in refs}
    return report


async def review(out, cfg, notes, edits, guard, tracker, receipt, runner=None):
    guard()
    packet = dict(records=await asyncio.to_thread(evidence, out, notes))
    guard()
    row = unpack(await (runner(cfg, packet, tracker, 1) if runner
                        else ask(cfg, packet, tracker, 1, out)))
    if row.get("action") != "report":
        raise ValueError("Expected a retrospective report.")
    return validate(row, packet["records"])
