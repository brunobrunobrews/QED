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
- Progress is measured by the missing step, bridge or target changing, not by which lead a report
  was filed under. Attempts on an unchanged plan weaken the step's pull and strengthen the
  search for another route; a plan whose author says the step is a different one
  restores it. Adding results to a plan does not.
- Immune treats a first failed attempt at the step as healthy, and more than three lemmas
  on an unchanged plan as drift.

## Amendment, 22 December 2026: staying with a problem

In the Grötzsch run, five different agents each made one short attempt at the same
missing step and met the same obstacle. The draw excluded anyone who had already worked
on a lead. A second colleague could not join them either, because joining needs a scent
that rises with replies on a thread, and a missing step has no thread.

- An agent goes back to the lead it left open, and tires of it visit by visit. `PASS`
  ends the stay. This replaces `continue`.
- Only a different missing step refreshes everyone at once. Lemmas do not, because whoever
  proved the smallest ones would then hold the step longest.
- An ordinary draw bars nobody. Fresh agents are likelier, tiredness fades with the same
  half-life as scent, and a newcomer becomes likelier as the group tires.
- Reports that leave a step open count as its thread, so a fresh report can draw a
  colleague in beside the one already there. Nobody is obliged to answer.

## Amendment, 22 December 2026: no allowance

The budgets in point 1 (`probe=3`, `deepen=8`) outlived the gate they served. In the
Grötzsch run the only track showed "33/3". The Methodologist called it far over budget and
asked for a target with a fixed endpoint, so work on a step about every graph turned to
graphs with exactly seven inner vertices.

- Tracks have no allowance, and reaching a number wakes nobody.
- The Methodologist sees the attempts on the missing step and the work done beside it, as
  plain facts. It asks what each attempt learned, not how many there were.
- Tiredness, return visits and `--new-step` already decide who works on a step and when it
  counts as moved.
- Two verified lemmas that contradict each other mislead whoever reads the record. The
  Synthesizer, which reads all of it, can send both back to the Referees
  (`verify L5 --against L9`) without holding up its brief.

## Amendment, 23 December 2026: circling

In a later Grötzsch run a track restated its own funding gap for an hour. Every sentence was
true. The Orchestrator had assigned most of that work, so the step still read "no attempts":
nobody tired, no stronger statement was invited, and Immune lay dormant beside a score that
only climbed.

- An attempt counts whoever assigned it. A question the Orchestrator asks about a track tires
  its missing step like a lead someone picked up. An investigation it starts still says so with
  `--missing-step`.
- Circling is Immune's to judge. When three attempts have finished since it last looked and
  the step has not moved, dormancy ends. It asks what each one ruled out. If they only say the
  gap again, it names the kind of new fact the step needs and tags the track with it. The
  Synthesizer writes that into the plan.
- A new true restriction on what a counterexample looks like is not progress by itself. That
  pattern is now a fourth inherited antibody, and Immune asks how much less is left to prove.
- A hard step can take many attempts. Immune can answer that a track is closing in, and the
  count starts again. This replaces "reaching a number wakes nobody" for Immune only.
- A probe answers for the work before it. While a target is dormant, its danger counts only
  what has started since.
- Bridges get judged. In that run nobody ever judged one: Immune's assignment said that no
  command was needed, its only exit for a sound bridge asked for a finite sweep, and a visit
  without a verdict still counted as a probe. Now a verdict is what answers the visit, reading
  one step of logic is enough, and a visit that leaves a target unjudged is asked about it
  once, with its report kept. The Synthesizer also sees `untested_bridges` whenever it reads.
  A track that states no bridge yet shows "none yet".
- A refused filing command never holds back or loses a finished report. The author hears of it
  next time.
- Silence is not a dead call. Codex and Claude Code took five silent minutes for a lost
  connection and threw the thought away, so longer thoughts never finished. QED lifts those
  limits. `call_timeout_seconds` is the one that remains.
