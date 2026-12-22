# ADR 0005 · Track Contracts and Anti-Fixation Gates in Hybrid

Status: accepted, 20 December 2026 (refines [ADR 0001](0001-harness-powers.md))

## Context

Long Hybrid runs (such as the 728-action Four Color Theorem run) exposed a structural
failure mode documented across multi-agent research harnesses: **local lemma
accumulation** (Goodharting the local Referee). Researchers readily isolated small
sub-models, proved dozens of locally true Bank lemmas, and generated endless narrow
follow-up questions—even after the reduction connecting that sub-model back to the main
theorem was untested or refuted (e.g., `M589` refuting face-refinement reduction to
`L188` only after dozens of turns inside the sub-model).

Soft prose reminders in prompts decay over long runs, while purely mechanical
re-ranking by code would violate ADR 0001's principle that agents choose mathematical
direction.

## Decision

Introduce lightweight, structured **Track Contracts** (`code/store/tracks.py`, `T1`,
`T2`, …) with split role ownership and a **Hybrid enforcement gate**:

1. **Contract fields:** Every proof strategy track declares `title`, `target`
   (sub-theorem `A`), `bridge` (exact reduction `A ⇒ Main Theorem`), `bridge_status`
   (`untested | plausible | verified | refuted`), `kill_condition`, `phase`
   (`probe | deepen | frozen | retired`), deterministic cycle budgets (default
   `probe=3`, `deepen=8`), and `stall_count` (default max `2`).
2. **Split ownership:**
   - **Orchestrator** opens tracks in `probe` (`track open`) and issues lifecycle
     verdicts (`track verdict T1 promote|refine|pivot|retire`) or repairs refuted
     bridges (`track bridge T1` with `bridge:`).
   - **Teacher** audits `bridge_status` (`track bridge T1 plausible|verified|refuted`)
     with cited `L`/`M`-IDs and assigns questions (`track assign Q… T…`) during normal
     `STATE.md` curation.
   - **Methodologist** audits systemic fixation from zero-token `telemetry.tracks`
     without double-waking alongside Orchestrator checkpoints.
3. **Hybrid gate (pauses auto-sampling, preserves Orchestrator authority):**
   - Marking `bridge_status = refuted` auto-freezes the track (`phase = frozen`) and
     wakes the Orchestrator.
   - Hitting a track's `probe` or `deepen` investigation budget pauses background peer
     sampling (`initiative.offer`) on questions belonging to that track and wakes the
     Orchestrator once per cycle.
   - Promotion `probe → deepen` requires `bridge_status` in `plausible | verified`.
   - Renewing `deepen` via `refine` without new Teacher bridge progress increments
     `stall_count`; at `stall_count >= 2`, `refine` is rejected, forcing `pivot` or
     `retire` (preventing infinite rubber-stamped renewals).
   - Truly untagged questions remain eligible for horizontal peer exploration, and the
     Orchestrator can still explicitly dispatch bridge-repair or override investigations.
4. **Graveyard memory:** Retired and pivoted tracks stay rendered at the top of
   `STATE.md` and in the Research Map UI so fresh agent instances do not resurrect dead
   approaches under minor rewordings.

## Consequences

- Background peer sampling can no longer silently sink dozens of turns into a track
  whose bridge is broken or unreviewed.
- All mathematical decisions (what bridge to propose, whether evidence verifies or
  refutes a bridge, whether to promote/pivot/retire) remain strictly with agents,
  preserving ADR 0001 while giving the Harness a deterministic anti-fixation backstop.

## Amendment, 21 December 2026: the missing step pulls

The gate above lowered a track's sampling when it stalled or reached a checkpoint, and a
question left the draw after two attempts. Easy follow-ups replaced themselves while hard
steps faded, so the Grötzsch and Four Color runs drifted into particular examples.

- Stalls and checkpoints no longer lower sampling. A refuted bridge still does.
- Each live track's first missing step, and the search for a route to the theorem, are
  standing leads. Nothing said about them removes them. Only a changed plan or a fallen
  track does.
- A step's pull rises with investigations finished beside it and eases when someone works
  on it. The offer states the count as a fact. It gives no instruction and judges no one.
- The Harness counts and weighs. Agents still choose what to take, and write the plan.
- The Orchestrator's own assignments follow the same facts. They can name the missing step,
  and their reports reach the next colleague on it.
- Whether a report really addressed the step is a reading, so the Synthesizer decides it
  in its ordinary turn. It wakes for nothing extra.
- Immune treats a failed attempt at the step as healthy, and side lemmas as drift once
  more than three arrive without one.
