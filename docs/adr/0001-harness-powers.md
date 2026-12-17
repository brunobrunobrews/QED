# ADR 0001 · The Harness keeps four powers in Hybrid

Status: accepted, 16 December 2026

## Decision

In Hybrid, program code makes no research decision. The Harness keeps exactly:

1. accepting a proof or claim only through verification;
2. human approvals (applied to funding and proof submissions);
3. hard spending limits and Safe Stop;
4. the referee rules: verifiers and independent readers never see who wrote what they
   check, why the team believes it, or what anyone hopes the verdict will be.

## Reasons

Each place where code chose for an agent produced behaviour no agent asked for: the
pause ladder, the schedule before every decision, the one-action turn. The four powers
protect what agents cannot protect for themselves: the meaning of "verified", the
human's authority, the budget and the independence of a check. A verifier given the
team's reasons is primed to agree.

## Consequences

Any new mechanism that chooses on an agent's behalf needs a new ADR that overturns
this one. Nudges belong in prompts, not in code.
