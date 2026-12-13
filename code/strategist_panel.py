"""Multi-strategist collaborative brainstorming panel.

Runs N configurable strategists (default 3) through:
  Phase A (parallel): independent ideation from distinct mathematical lenses
  Phase B (parallel): peer critique, assumption-checking, and hybridization
  Phase C (chair):    synthesis into canonical strategies/strategies.yaml + IDEAS.md

Persists transcripts and metadata under ``<out>/strategies/panel/`` so the UI
can display panelist contributions, endorsements, and critiques.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

LENSES: list[tuple[str, str]] = [
    ("Structural & Algebraic", "invariants, symmetries, canonical forms, algebraic structure, and induction on structural measures"),
    ("Analytic, Extremal & Combinatorial", "inequalities, extremal principles, counting/probabilistic arguments, potential functions, and explicit constructions"),
    ("Obstruction, Reduction & Duality", "dual formulations, reductions to known theorems, testing for obstructions/counterexamples, and reversing hidden assumptions"),
    ("Geometric & Topological", "geometric or spectral embeddings, compactness, continuity, fixed-point and global arguments"),
    ("Computational & Constructive", "small-case Python exploration, explicit witnesses, finite reductions, and algorithmic certificates"),
]

# Hierarchical lens groupings so all 5 mathematical lenses remain covered when count < 5.
_LENS_GROUPS: dict[int, list[tuple[str, tuple[int, ...]]]] = {
    1: [
        ("Unified (All Mathematical Lenses)", (0, 1, 2, 3, 4)),
    ],
    2: [
        ("Structural, Algebraic & Geometric", (0, 3)),
        ("Analytic, Constructive & Obstruction", (1, 4, 2)),
    ],
    3: [
        ("Structural, Algebraic & Geometric", (0, 3)),
        ("Analytic, Extremal & Constructive", (1, 4)),
        ("Obstruction, Reduction & Duality", (2,)),
    ],
    4: [
        ("Structural & Algebraic", (0,)),
        ("Analytic, Extremal & Constructive", (1, 4)),
        ("Obstruction, Reduction & Duality", (2,)),
        ("Geometric & Topological", (3,)),
    ],
    5: [
        ("Structural & Algebraic", (0,)),
        ("Analytic, Extremal & Combinatorial", (1,)),
        ("Obstruction, Reduction & Duality", (2,)),
        ("Geometric & Topological", (3,)),
        ("Computational & Constructive", (4,)),
    ],
}


def lenses_for_count(count: int) -> list[tuple[str, str]]:
    """Return ``count`` (1..5) mathematical (name, description) lenses covering all 5 base lenses."""
    n = max(1, min(5, int(count or 3)))
    return [
        (name, "; ".join(LENSES[idx][1] for idx in idxs))
        for name, idxs in _LENS_GROUPS[n]
    ]


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def panel_dir(out: str) -> str:
    return os.path.join(out, "strategies", "panel")


def ideas_file(out: str) -> str:
    return os.path.join(out, "strategies", "IDEAS.md")


def _seat_role_cfg(config: dict, base_role_cfg: dict, idx: int) -> dict:
    """Resolve optional per-seat strategist model override (1-based idx)."""
    strat = (config.get("decomposition") or {}).get("strategist") or {}
    seats = strat.get("models")
    if isinstance(seats, list) and 0 <= idx - 1 < len(seats):
        override = seats[idx - 1]
        if isinstance(override, dict) and (override.get("model") or override.get("provider")):
            merged = {**base_role_cfg, **override}
            return merged
    return dict(base_role_cfg)


def load_summary(out: str) -> dict[str, Any]:
    try:
        with open(os.path.join(panel_dir(out), "summary.json"), encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


async def run_panel(
    *,
    out: str,
    mode: str,
    count: int,
    attempt: int,
    problem_file: str,
    related_work_file: str,
    prompts_dir: str,
    config: dict,
    claude_opts: dict,
    role_cfg: dict,
    min_strategies: int,
    max_strategies: int,
    run_agent_fn,
    load_prompt_fn,
    instructions_fn,
    claude_opts_for_role_fn,
    decomp_logger=None,
    tracker=None,
) -> bool:
    """Execute the N-strategist brainstorm -> peer critique -> chair synthesis pipeline."""
    import strategies

    n = max(2, min(5, int(count)))
    pdir = panel_dir(out)
    os.makedirs(pdir, exist_ok=True)
    tag = f"{mode.lower()}_a{attempt}"

    brief_file = os.path.join(out, "human_help", "strategist_brief.md")
    strat_file = strategies.map_file(out) if mode != "MAP" else ""
    status_file = os.path.join(out, "strategies", "STRATEGIES.md") if mode != "MAP" else ""
    bank_file = os.path.join(out, "lemmas", "LEMMAS.md") if mode in ("EXPAND", "REFRAME") else ""

    active_lenses = lenses_for_count(n)
    panelists = []
    for i in range(n):
        seat_cfg = _seat_role_cfg(config, role_cfg, i + 1)
        seat_opts = claude_opts_for_role_fn(config, seat_cfg) if seat_cfg.get("provider") == "claude" else claude_opts
        panelists.append({
            "index": i + 1,
            "lens_name": active_lenses[i][0],
            "lens_desc": active_lenses[i][1],
            "role_cfg": seat_cfg,
            "opts": seat_opts,
        })

    opts = claude_opts_for_role_fn(config, role_cfg) if role_cfg.get("provider") == "claude" else claude_opts
    max_conc = max(1, int(((config.get("decomposition") or {}).get("parallel") or {}).get("max_concurrent_agents", 4)))
    sem = asyncio.Semaphore(min(n, max_conc))

    if decomp_logger:
        decomp_logger.log(f"Strategist panel ({mode}): launching {n} strategists for parallel ideation")
        decomp_logger.update_status(state="STRATEGIZING", recent_activity=f"Brainstorming panel ({n} strategists · ideation)")

    # --- Phase A: Independent parallel ideation ---
    ideation_files: list[str] = []

    async def _ideate(p: dict) -> str:
        idx = p["index"]
        out_path = os.path.join(pdir, f"{tag}_ideation_{idx}.md")
        if _read(out_path).strip():
            return out_path
        prompt = load_prompt_fn(
            prompts_dir,
            "decomposition-prover/strategist_ideate.md",
            index=idx,
            count=n,
            lens_name=p["lens_name"],
            lens_desc=p["lens_desc"],
            mode=mode,
            problem_file=problem_file,
            brief_file=brief_file,
            related_work_file=related_work_file,
            strategies_file=strat_file,
            status_file=status_file,
            bank_file=bank_file,
            output_file=out_path,
        )
        async with sem:
            reply = await run_agent_fn(
                agent_role_cfg=p["role_cfg"],
                prompt=prompt,
                working_dir=out,
                config=config,
                claude_opts=p["opts"],
                tracker=tracker,
                call_name=f"strategist_{idx}_{mode.lower()}_ideate",
                instructions=instructions_fn(out, f"strategist_{idx}"),
            )
        if not _read(out_path).strip() and (reply or "").strip():
            _write(out_path, reply)
        return out_path

    ideation_files = list(await asyncio.gather(*(_ideate(p) for p in panelists)))

    # --- Phase B: Parallel peer critique ---
    if decomp_logger:
        decomp_logger.log(f"Strategist panel ({mode}): peer critique round ({n} strategists)")
        decomp_logger.update_status(state="STRATEGIZING", recent_activity=f"Brainstorming panel ({n} strategists · peer critique)")

    async def _critique(p: dict) -> str:
        idx = p["index"]
        out_path = os.path.join(pdir, f"{tag}_critique_{idx}.md")
        if _read(out_path).strip():
            return out_path
        own = ideation_files[idx - 1]
        peers = "\n".join(
            f"- Strategist #{j + 1} ({panelists[j]['lens_name']}): `{ideation_files[j]}`"
            for j in range(n) if j != idx - 1
        )
        prompt = load_prompt_fn(
            prompts_dir,
            "decomposition-prover/strategist_critique.md",
            index=idx,
            count=n,
            lens_name=p["lens_name"],
            problem_file=problem_file,
            own_file=own,
            peer_files=peers,
            output_file=out_path,
        )
        async with sem:
            reply = await run_agent_fn(
                agent_role_cfg=p["role_cfg"],
                prompt=prompt,
                working_dir=out,
                config=config,
                claude_opts=p["opts"],
                tracker=tracker,
                call_name=f"strategist_{idx}_{mode.lower()}_critique",
                instructions=instructions_fn(out, f"strategist_{idx}"),
            )
        if not _read(out_path).strip() and (reply or "").strip():
            _write(out_path, reply)
        return out_path

    critique_files = list(await asyncio.gather(*(_critique(p) for p in panelists)))

    # --- Phase C: Chair synthesis ---
    if decomp_logger:
        decomp_logger.log(f"Strategist panel ({mode}): Chair synthesizing consensus strategy map")
        decomp_logger.update_status(state="STRATEGIZING", recent_activity=f"Brainstorming panel ({n} strategists · synthesis)")

    ideas_path = ideas_file(out)
    synth_prompt = load_prompt_fn(
        prompts_dir,
        "decomposition-prover/strategist_synthesize.md",
        count=n,
        mode=mode,
        problem_file=problem_file,
        brief_file=brief_file,
        strategies_file=strat_file,
        status_file=status_file,
        bank_file=bank_file,
        ideation_files="\n".join(
            f"- Strategist #{p['index']} ({p['lens_name']}): `{ideation_files[p['index'] - 1]}`"
            for p in panelists
        ),
        critique_files="\n".join(
            f"- Strategist #{p['index']} ({p['lens_name']}): `{critique_files[p['index'] - 1]}`"
            for p in panelists
        ),
        output_file=strategies.map_file(out),
        ideas_file=ideas_path,
        min_strategies=min_strategies,
        max_strategies=max_strategies,
    )
    reply = await run_agent_fn(
        agent_role_cfg=role_cfg,
        prompt=synth_prompt,
        working_dir=out,
        config=config,
        claude_opts=opts,
        tracker=tracker,
        call_name=f"strategist_chair_{mode.lower()}",
        instructions=instructions_fn(out, "strategist"),
    )
    if decomp_logger:
        decomp_logger.save_agent_output(reply, os.path.join(out, "strategies", f"strategist_{mode.lower()}_response.md"))
    if not strategies.load_map(out).get("strategies") and "strategies:" in (reply or ""):
        _write(strategies.map_file(out), reply)

    # Save panel summary for the UI
    summary = load_summary(out)
    rounds = list(summary.get("rounds") or [])
    rounds.append({
        "mode": mode,
        "attempt": attempt,
        "count": n,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "panelists": [
            {
                "index": p["index"],
                "lens": p["lens_name"],
                "provider": p["role_cfg"].get("provider", ""),
                "model": p["role_cfg"].get("model", ""),
                "ideation_rel": os.path.relpath(ideation_files[p["index"] - 1], out).replace("\\", "/"),
                "critique_rel": os.path.relpath(critique_files[p["index"] - 1], out).replace("\\", "/"),
            }
            for p in panelists
        ],
        "ideas_rel": os.path.relpath(ideas_path, out).replace("\\", "/") if os.path.isfile(ideas_path) else "",
    })
    summary["count"] = n
    summary["rounds"] = rounds
    _write(os.path.join(pdir, "summary.json"), json.dumps(summary, indent=2))
    return bool(strategies.load_map(out).get("strategies"))
