"""Live telemetry, active-context inspection, and Attention Inbox aggregation.

Pure data collectors backed by ``token_usage.json``, ``human_help/``,
``strategies/pitfalls.md``, ``heartbeat.json``, ``usage_limit.json``, and
``board.jsonl``.
"""

from __future__ import annotations

import os
import re
import time

from shared import board
import guidance
from shared import hitl
from shared import ledger
from shared import lemma_bank
import projects
from modes.tight import strategies
from utils import parse_token_usage, read_file


def fmt_tokens(n: int | float) -> str:
    n = int(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k" if n < 100_000 else f"{n // 1_000}k"
    return str(n)


def fmt_duration(seconds: float | None) -> str:
    s = int(max(0, seconds or 0))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def usage_summary(out_dir: str) -> dict:
    """Compact live telemetry from ``token_usage.json`` (with ledger fallback)."""
    tok = parse_token_usage(out_dir) if out_dir and os.path.isdir(out_dir) else None
    if not tok:
        calls = len(ledger.entries(out_dir)) if out_dir and os.path.isdir(out_dir) else 0
        return {
            "has_data": bool(calls),
            "calls": calls,
            "input_tokens": 0,
            "output_tokens": 0,
            "thinking_tokens": 0,
            "cache_read": 0,
            "cache_write": 0,
            "cache_hit_pct": 0,
            "cost_usd": 0.0,
            "elapsed_s": 0.0,
            "turns": 0,
        }
    inp = int(tok.get("total_input_tokens") or 0)
    out = int(tok.get("total_output_tokens") or 0)
    think = int(tok.get("total_thinking_tokens") or 0)
    cread = int(tok.get("total_cache_read_tokens") or 0)
    cwrite = int(tok.get("total_cache_creation_tokens") or 0)
    denom = cread + cwrite + inp
    cache_pct = round(100 * cread / denom) if denom > 0 else 0
    per_prov = tok.get("per_provider") or {}
    calls = sum(int(v.get("calls") or 0) for v in per_prov.values() if isinstance(v, dict))
    if not calls:
        calls = len(ledger.entries(out_dir))
    return {
        "has_data": True,
        "calls": calls,
        "input_tokens": inp,
        "output_tokens": out,
        "thinking_tokens": think,
        "cache_read": cread,
        "cache_write": cwrite,
        "cache_hit_pct": cache_pct,
        "cost_usd": float(tok.get("total_cost_usd") or 0.0),
        "elapsed_s": float(tok.get("total_elapsed_s") or 0.0),
        "turns": int(tok.get("total_num_turns") or 0),
    }


def _count_bullets(md_text: str) -> int:
    return sum(1 for ln in (md_text or "").splitlines() if re.match(r"^\s*[-*]\s+\S", ln))


def active_context(out_dir: str) -> dict:
    """Summarize all active human/system instruction files injected into agent calls."""
    if not out_dir or not os.path.isdir(out_dir):
        return {"items": [], "count": 0}
    items: list[dict] = []

    brief_raw = read_file(os.path.join(out_dir, "human_help", "strategist_brief.md")).strip()
    bf_dir = os.path.join(out_dir, "human_help", "brief_files")
    files = sorted(os.listdir(bf_dir)) if os.path.isdir(bf_dir) else []
    if brief_raw or files:
        label = f"Brief (+{len(files)} file{'s' if len(files) != 1 else ''})" if files else "Brief"
        preview = " ".join(brief_raw.split())[:160] or f"Attached: {', '.join(files)}"
        items.append({"id": "brief", "label": label, "scope": "Research lead", "preview": preview, "tone": "accent"})

    prove_g = guidance.read(out_dir, "prove").strip()
    if prove_g:
        items.append({
            "id": "prove", "label": "Prove guidance", "scope": "Decomposer · Provers · Regulator",
            "preview": " ".join(prove_g.split())[:160], "tone": "accent",
        })

    verify_g = guidance.read(out_dir, "verify").strip()
    if verify_g:
        items.append({
            "id": "verify", "label": "Verify rules", "scope": "Structural & Detailed verifiers",
            "preview": " ".join(verify_g.split())[:160], "tone": "accent",
        })

    pit_raw = read_file(strategies.pitfalls_file(out_dir)).strip()
    pit_n = _count_bullets(pit_raw)
    if pit_n:
        items.append({
            "id": "pitfalls", "label": f"{pit_n} pitfall{'s' if pit_n != 1 else ''}",
            "scope": "Verifier checklist", "preview": f"{pit_n} problem-specific trap(s) checked on every verification.",
            "tone": "warn",
        })

    try:
        bank = lemma_bank.load(out_dir)
        verified_n = sum(1 for l in bank if l.get("status") == "verified")
        if verified_n:
            items.append({
                "id": "bank", "label": f"{verified_n} verified lemma{'s' if verified_n != 1 else ''}",
                "scope": "Knowledge Bank / Local lemmas", "preview": f"{verified_n} verified out of {len(bank)} local entries.",
                "tone": "ok",
            })
    except Exception:
        pass

    return {"items": items, "count": len(items)}


def quota_countdown(out_dir: str, alive: bool) -> dict | None:
    """Return active quota wait countdown info when waiting for reset."""
    if not out_dir or not os.path.isdir(out_dir):
        return None
    if alive:
        hb = projects.heartbeat(out_dir, alive=True)
        until = hb.get("waiting_until") or 0
        if until:
            rem = max(0, int(until - time.time()))
            note = projects.usage_limit(out_dir) or {}
            return {
                "waiting": True,
                "until_ts": float(until),
                "until_hm": time.strftime("%H:%M", time.localtime(until)),
                "remaining_s": rem,
                "remaining_text": fmt_duration(rem),
                "provider": note.get("provider", ""),
                "message": (note.get("message") or ""),
            }
    note = projects.usage_limit(out_dir)
    if note:
        until_str = note.get("until") or ""
        until_ts = 0.0
        rem = 0
        if until_str:
            try:
                from datetime import datetime
                until_ts = datetime.fromisoformat(until_str).timestamp()
                rem = max(0, int(until_ts - time.time()))
            except ValueError:
                until_ts = 0.0
        return {
            "at": note.get("at"),
            "waiting": bool(note.get("waiting")),
            "until": until_str,
            "until_ts": until_ts,
            "until_hm": until_str[11:16],
            "remaining_s": rem,
            "remaining_text": fmt_duration(rem) if until_ts else "",
            "provider": note.get("provider", ""),
            "message": (note.get("message") or ""),
        }
    return None


def inbox_items(out_dir: str, running: bool = False) -> list[dict]:
    """Collect every actionable item needing human attention, prioritized & newest-first."""
    if not out_dir or not os.path.isdir(out_dir):
        return []
    items: list[dict] = []

    # 0. Active HITL approval gate
    gate = hitl.active_gate(out_dir)
    if gate and not running:
        kind = gate.get("kind", "plan")
        items.append({
            "id": f"gate_{gate.get('gate_id', kind)}",
            "kind": "gate",
            "severity": "accent",
            "title": "Approval needed: Strategy map" if kind == "map" else "Approval needed: Proof plan",
            "detail": gate.get("summary") or "Review and approve from the banner above to continue.",
            "target_view": "Strategies" if kind == "map" else "Progress",
        })

    # 1. Paused strategy budget
    pause = strategies.paused(out_dir)
    if pause and not running:
        items.append({
            "id": "paused",
            "kind": "paused",
            "severity": "warn",
            "title": "Paused — strategy budget exhausted",
            "detail": (pause.get("reason") or "Grant more strategies, add guidance, or stop.").strip(),
            "target_view": "Strategies",
        })

    # 2. Stalled heartbeat
    if running:
        hb = projects.heartbeat(out_dir, alive=True)
        if hb["state"] == "quiet":
            items.append({
                "id": "quiet",
                "kind": "stalled",
                "severity": "bad",
                "title": f"No heartbeat for {fmt_duration(hb['age'])}",
                "detail": "The process is alive but silent. Inspect active agent calls.",
                "target_view": "Agents",
            })

    # 3. Usage limit / waiting for quota
    ul = projects.usage_limit(out_dir)
    if ul:
        waiting = bool(ul.get("waiting")) and running
        until = (ul.get("until") or "")[11:16]
        items.append({
            "id": "quota",
            "kind": "quota",
            "severity": "warn",
            "title": f"Waiting for quota until {until}" if (waiting and until) else "Usage limit reached",
            "detail": f"{ul.get('provider', '')}: {(ul.get('message') or '')}".strip(": "),
            "target_view": "Agents" if waiting else "Progress",
        })

    # 4. Unanswered @human board messages & recent escalations
    try:
        msgs = board.read_all(out_dir)
    except Exception:
        msgs = []

    replied_ids = {m.get("reply_to") for m in msgs if m.get("from") == "human" and m.get("reply_to")}
    last_human_to: dict[str, int] = {}
    for m in msgs:
        if m.get("from") == "human":
            for recipient in m.get("to") or []:
                last_human_to[recipient] = max(last_human_to.get(recipient, 0), int(m.get("id", 0)))

    unanswered: list[dict] = []
    escalations: list[dict] = []
    for m in reversed(msgs):
        mid = int(m.get("id", 0))
        frm = m.get("from", "agent")
        to = m.get("to") or []
        mtype = m.get("type", "info")
        snippet = str(m.get("text") or "").strip()
        if "human" in to and frm != "human" and mtype != "answer":
            already_answered = mid in replied_ids or last_human_to.get(frm, 0) > mid
            if not already_answered:
                unanswered.append({
                    "id": f"ask_{mid}",
                    "kind": "question",
                    "severity": "accent",
                    "msg_id": mid,
                    "from": frm,
                    "ts": (m.get("ts") or "")[11:16],
                    "title": f"@{frm} asks you (#{mid})",
                    "detail": snippet,
                    "target_view": "Board",
                })
        elif mtype in board.ESCALATION_TYPES and len(escalations) < 4:
            escalations.append({
                "id": f"esc_{mid}",
                "kind": "escalation",
                "severity": "bad" if mtype == "escalation" else "warn",
                "msg_id": mid,
                "from": frm,
                "ts": (m.get("ts") or "")[11:16],
                "title": f"@{frm} · {mtype.replace('_', ' ')} (#{mid})",
                "detail": snippet,
                "target_view": "Board",
            })

    items.extend(unanswered)
    items.extend(escalations)
    return items
