"""What changed in a project since the last look, as toasts.

Each rerun takes a small snapshot of the project (status, phase, strategies,
new board messages for the human) and compares it with the previous one kept
in the session. Only changes that matter become toasts: the run starting or
stopping, a new attempt, the agent at work, a strategy settling, a question
for the human, a verified proof.
"""

import streamlit as st

import board
import projects
import strategies
from utils import parse_status_md
from widgets import notify

# Phase of the pipeline -> (step in the attempt, what the toast says)
PHASES = {
    "STRATEGIZING": (0, "Strategist is mapping routes"),
    "DECOMPOSING": (1, "Decomposer is planning the attempt"),
    "PROVING_KEY_STEPS": (2, "Provers are on the key steps"),
    "PROVING": (2, "Provers are writing the proof"),
    "VERIFYING_STRUCTURAL": (3, "Verifiers are checking the structure"),
    "VERIFYING_PROOF_STRUCTURAL": (3, "Verifiers are checking the structure"),
    "VERIFYING_DETAILED": (3, "Verifiers are checking every step"),
    "VERIFYING_PROOF_DETAILED": (3, "Verifiers are checking every step"),
    "VERDICT_STRUCTURAL": (3, "Verifiers are reaching a verdict"),
    "VERDICT_FINAL": (3, "Verifiers are reaching the final verdict"),
    "REGULATING": (4, "Regulator is deciding the next move"),
    "ANALYZING_FAILURE": (4, "Analyzing why the attempt failed"),
}
_COLOR = {"succeeded": "ok", "failed": "bad", "blocked": "bad", "exhausted": "bad", "active": "run",
          "viable": "info"}
_SETTLED = {"succeeded": ("verified", "ok"), "failed": ("refuted", "bad"),
            "blocked": ("blocked at a gap", "bad"), "exhausted": ("out of attempts", "bad")}


def _snapshot(out: str) -> dict:
    s = parse_status_md(out)
    try:
        stat = strategies.statuses(out)
        names = {x["id"]: x.get("name", "") for x in strategies.load_map(out).get("strategies", [])}
    except Exception:
        stat, names = {}, {}
    try:
        msgs = board.read_all(out)
    except Exception:
        msgs = []
    return {"status": projects.status(out), "state": (s.get("state") or "").upper(),
            "attempt": s.get("attempt"), "strategies": {k: v.get("status") for k, v in stat.items()},
            "names": names, "board": max((m.get("id", 0) for m in msgs), default=0), "msgs": msgs,
            "quiet": projects.heartbeat(out)["state"] == "quiet"}


def _grid(snap: dict) -> dict:
    return {"kind": "grid", "cells": [_COLOR.get(v, "x") for v in snap["strategies"].values()]}


def _dots(step: int) -> dict:
    return {"kind": "dots", "cells": ["ok" if i < step else "run" if i == step else "x" for i in range(5)]}


def check(out: str) -> None:
    """Queue toasts for what changed since the previous rerun (nothing on the first look)."""
    key = f"_events_{out}"
    cur = _snapshot(out)
    prev = st.session_state.get(key)
    st.session_state[key] = {k: v for k, v in cur.items() if k != "msgs"}
    if prev is None:
        return
    tag = f"{out}|"

    if cur["quiet"] and not prev.get("quiet"):
        hb = projects.heartbeat(out)
        notify("No heartbeat", f"The run's process is alive but has not beaten for {int(hb['age'] or 0)} s. "
               "It may be stuck; the Agents view shows what each agent was doing.",
               {"tone": "bad"}, sticky=True, id=tag + "quiet" + str(int(hb["since"] or 0)))
    elif prev.get("quiet") and not cur["quiet"] and cur["status"] in ("Running", "Waiting for quota"):
        notify("Heartbeat back", "The run is beating again.", {"tone": "ok"}, seconds=5)

    a, b = prev["status"], cur["status"]
    live = ("Running", "Waiting for quota")
    if a != b and b == "Waiting for quota":
        note = projects.usage_limit(out) or {}
        until = (note.get("until") or "")[11:16]
        notify("Waiting for quota", f"{note.get('provider', '')}: {note.get('message', '')}"[:160] +
               f" · The run pauses and resumes the same call at {until or 'the reset'}. Nothing is lost.",
               {"tone": "run"}, sticky=True, id=tag + "wait" + str(note.get("at", "")))
    elif a == "Waiting for quota" and b == "Running":
        notify("Quota back", "The run resumed where it paused.", {"tone": "ok"}, seconds=6)
    elif a != b:
        if b == "Running" and a not in live:
            notify("Run started", "Agents are working; updates appear here.", _dots(0), id=tag + f"run{cur['attempt']}")
        elif b in ("Proof verified", "Complete"):
            notify("Proof verified" if b == "Proof verified" else "Run complete",
                   "Every step passed the verifiers. See Progress for the proof.",
                   {"kind": "dots", "cells": ["ok"] * 5}, sticky=True, id=tag + b)
        elif b == "Paused":
            reason = ((strategies.paused(out) or {}).get("reason") or "").strip()
            notify("Paused: your call", (reason[:140] + "…" if len(reason) > 140 else reason) or
                   "The strategies ran out. Grant more, add guidance, or stop from the banner above.",
                   _grid(cur), sticky=True, id=tag + "paused")
        elif b == "Usage limit":
            note = projects.usage_limit(out) or {}
            notify("Usage limit reached", f"{note.get('provider', '')}: {note.get('message', '')}"[:200] +
                   " · The run stopped; finished work is kept. Continue once the limit resets.",
                   {"tone": "run"}, sticky=True, id=tag + "limit" + str(note.get("at", "")))
        elif b == "No proof":
            notify("Run ended without a proof", "The retry limits ran out. See the summary in Progress.",
                   {"tone": "bad"}, sticky=True, id=tag + "noproof")
        elif b == "Failed":
            notify("Run failed", "See Progress for the failure analysis and logs.", {"tone": "bad"}, sticky=True, id=tag + "failed")
        elif a in live and b not in live:
            notify("Run stopped", "Finished work is kept; Continue picks up from here.", {"tone": "x"})

    if cur["attempt"] and prev["attempt"] and cur["attempt"] != prev["attempt"]:
        active = next((k for k, v in cur["strategies"].items() if v == "active"), None)
        notify(f"Attempt {cur['attempt']} started",
               f"{active}: {cur['names'].get(active, '')}" if active else "A new proof attempt.",
               _grid(cur), id=tag + f"att{cur['attempt']}")

    if cur["state"] != prev["state"] and cur["state"] in PHASES and b in live:
        step, text = PHASES[cur["state"]]
        notify(text, f"Attempt {cur['attempt']}" if cur["attempt"] else "", _dots(step), seconds=5,
               id=tag + f"{cur['attempt']}:{cur['state']}")

    for sid, v in cur["strategies"].items():
        if v != prev["strategies"].get(sid) and v in _SETTLED:
            word, tone = _SETTLED[v]
            notify(f"{sid} {word}", cur["names"].get(sid, ""), _grid(cur), sticky=(v == "succeeded"),
                   id=tag + f"{sid}:{v}")
    new = [s for s in cur["strategies"] if s not in prev["strategies"]]
    if new and prev["strategies"]:
        notify(f"{len(new)} new strateg{'y' if len(new) == 1 else 'ies'}", ", ".join(new[:6]), _grid(cur),
               id=tag + "new:" + ",".join(new))

    for m in cur["msgs"]:
        if m.get("id", 0) <= prev["board"]:
            continue
        to, frm = m.get("to") or [], m.get("from", "")
        text = " ".join(str(m.get("text", "")).split())
        if "human" in to:
            notify(f"{frm.capitalize() or 'An agent'} asks you", text[:160], {"tone": "run"}, sticky=True,
                   id=tag + f"msg{m['id']}")
        elif frm == "librarian":
            notify("Librarian sorted the brief", text[:160], {"tone": "info"}, id=tag + f"msg{m['id']}")
        elif m.get("type") in ("escalation", "cannot_follow"):
            notify(f"{frm.capitalize()} escalated", text[:160], {"tone": "bad"}, id=tag + f"msg{m['id']}")
