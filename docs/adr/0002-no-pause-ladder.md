# ADR 0002 · No pause ladder in Hybrid

Status: accepted and implemented, 16 December 2026

## Decision

The Harness does not replace a Hybrid pause. The Orchestrator's prompt lists the other
actions, and a pause reason says for each why it failed or cannot change the evidence
now. A pause writes an interim report and lasts until Continue.

Revised 16 December 2026 (design review): when nothing is in progress and there is
no outstanding wait, gate or pause, the transition to idle wakes the Orchestrator
once. Elapsed time alone never starts another deliberation. The earlier proposal of
repeated wake-ups at growing intervals is withdrawn. In that idle state, ending
a sitting must name an event to await or be a pause with its reasons, so a project
never goes quiet without an explicit decision.

## Reasons

The ladder (interview, then pollination, then two branches, then a seminar) was a
program decision. It counted only consecutive rescue steps, so any self-chosen action
restarted it, and it could repeat indefinitely, spending a full round each time.

## Consequences

The quality of a pause depends on the Orchestrator's own reasoning. A single idle
wake-up bounds the cost of a stuck Orchestrator; the removal of the rescue ladder is
unchanged. Tight's research
review still uses the old sequence (`research.py:407`); that is outside Hybrid.
