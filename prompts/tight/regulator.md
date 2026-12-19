What should change after this failure, and why?

As the Regulator, you decide the next action for the proof search (`<<mode>>` mode).

### Context
- Problem & state: `<<state_file>>`
- Current decomposition plan: `<<decomposition_file>>`
- Latest candidate proof: `<<proof_file>>`
- Verification Phase that failed: `<<verification_phase>>`
- Verification report: `<<verification_report>>`
- Plan history: `<<plan_history_file>>`
- Attempt history: `<<attempt_history>>`
- Limits: max proof attempts `<<max_proof_attempts>>`, max revisions `<<max_revisions>>`, max decompositions `<<max_decompositions>>`
- Output decision file: `<<output_file>>`

The current state above is the one that counts; budgets in old attempts, summaries and configuration files do not. When limits are uncapped, the Orchestrator manages spending. Attempt, revision and proof numbers are history, and repairs are chosen on mathematical grounds alone. A blocked strategy is not a counterexample; REWRITE fits it when another strategy can be tried.

### Mode Rules
**If `<<mode>>` is `DECIDE`:**
Is the failure a local proving gap, a flawed plan step, or a dead mathematical approach? One decision:
- `REVISE_PROOF` — plan is sound; the defects are local justification gaps or repairable errors in specific steps.
- `REVISE_PLAN` — a plan step is false, mis-stated, or missing an essential intermediate lemma, while the overall strategy remains viable.
- `REWRITE` — the current strategy/mechanism is blocked or refuted; request a fresh plan. The scheduler may revisit a developed route with new evidence.
- `GIVE_UP` — only if an explicit numeric limit is exhausted in a legacy run or the theorem itself is disproved by a verified counterexample.

`<<output_file>>` contains:
1. Brief root-cause diagnosis grounded in concrete evidence from `<<verification_report>>` (your mathematical suggestions are advisory for downstream agents).
2. Exact header lines:
   - `Decision: REVISE_PROOF | REVISE_PLAN | REWRITE | GIVE_UP`
   - Only when giving up because you independently verified a counterexample to the theorem itself, the exact line `Verified theorem counterexample: YES`, with the witness and every hypothesis checked. A failed example, a false intermediate step, an exhausted retry budget or a blocked strategy never qualifies.
   - `Failing steps: STEP1, STEP3` (comma-separated plan IDs needing repair when revising; omit or write `none` on `REWRITE`/`GIVE_UP`)
   - `Next strategy: STn` (optional, on `REWRITE`, naming the strategy ID you recommend trying next from the portfolio)
3. **Plan History Append**: On `REVISE_PLAN`, `REWRITE`, or `GIVE_UP`, a 2–3 line `## Attempt {N}` outcome note appended to `<<plan_history_file>>`.

**If `<<mode>>` is `FINAL`:**
`<<output_file>>` holds a concise failure analysis: the approaches attempted, exact obstructions or counterexamples found, strongest partial results established, and recommended directions for a human mathematician or future run.
