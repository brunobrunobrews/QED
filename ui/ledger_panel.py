"""Provenance tab: every agent call, who made each artifact, and where it lives."""

from __future__ import annotations

import os

import streamlit as st

import ledger
import theme
from widgets import copy_pill


def render_ledger(out_dir: str) -> None:
    theme.section_header("Provenance", "Every recorded agent call and the artifacts it created or changed.")
    entries = ledger.entries(out_dir) if out_dir and os.path.isdir(out_dir) else []
    if not entries:
        theme.empty_state(
            "No agent calls recorded yet",
            "Each completed call appears here with its model, duration, and produced files, bank entries, and board posts.",
        )
        return

    authors = sorted({e["author"].split("@")[0] for e in entries})
    c1, c2 = st.columns([2, 3])
    pick = c1.multiselect("Agents", authors, placeholder="All agents", key="ledger_agents")
    lookup = c2.text_input("Who made this?", placeholder="qed:a3/r1/p2/proof.md or qed:bank/L5…",
                           key="ledger_lookup", autocomplete="off",
                           help="A stable address. Bank entries cite their source this way; reports and "
                                "agents can use these addresses instead of paths.")
    if lookup.strip():
        made = ledger.who_made(out_dir, lookup.strip())
        path = ledger.resolve(out_dir, lookup.strip())
        if made:
            st.success(" · ".join(f"@{e['author']} ({e['call']}, {e['ts']})" for e in made))
        else:
            st.warning("No recorded call produced that address. Check the spelling, or pick it from "
                       "the table below.")
        if path and os.path.exists(path):
            copy_pill("ledger_resolved_path", os.path.abspath(path), label="Resolved file")

    rows = [{
        "Time": e["ts"][11:],
        "Agent": "@" + e["author"],
        "Call": e["call"],
        "Model": e.get("model", ""),
        "Seconds": e.get("seconds"),
        "OK": "yes" if e.get("ok", True) else "failed",
        "Produced": ", ".join(a["address"] for a in e["artifacts"]) or "—",
    } for e in reversed(entries) if not pick or e["author"].split("@")[0] in pick]
    st.caption(f"{len(rows)} of {len(entries)} calls, newest first.")
    st.dataframe(rows, width="stretch", hide_index=True,
                 column_config={"Seconds": st.column_config.NumberColumn(format="%.1f"),
                                "Produced": st.column_config.TextColumn(width="large")})
