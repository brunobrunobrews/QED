# ADR 0003 · Spending is not shown to agents by default

Status: accepted, 16 December 2026; revised the same day after design review

## Decision

Agents receive no quota percentages, token totals or running meters. The Orchestrator
sees research capacity instead: available specialists, occupied and free family
slots, funded commitments, unavailable providers and the relative effort of
alternatives. The Harness keeps enforcing the configured provider brakes and Safe
Stop Now.

Only if a human explicitly sets a separate research budget with reliable accounting
may the Orchestrator receive a coarse summary at the start of a sitting. Otherwise
the summary is omitted.

The earlier version of this decision showed one word per provider (ample, half used,
nearly spent) worked out from tokens spent against a configured budget. It is
withdrawn.

## Reasons

The existing Harness uses provider quota brakes, while the earlier proposal measured
tokens spent against configured budgets. These are different measurements: project
token totals cannot tell how much of a shared provider quota remains. One provider
can also serve several models with different consumption characteristics and shared
quotas, so a word worked out from tokens would mislead.

The [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/) article recommends that agents see their real budget while the Harness
keeps hard limits. Capacity (slots, commitments, relative effort) is the part the
Orchestrator can act on reliably, and agents shown running counters fixate on them
and become overly cautious.

## Consequences

Precise cost control stays with the Harness's brakes and hard limits. Do not add live
counters to agent context without revisiting this decision. A research budget summary
needs accounting that matches what the brakes measure.
