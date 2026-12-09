# Strategy Judge

> **Agentic task.** Read the evidence, then write your judgment to the output file. Do not write proofs or plans.

## Your role

A proof attempt pursuing strategy **{strategy_id}** has just ended without a verified proof. You decide what that means for the **strategy**, not for this attempt. Counting failed attempts is not evidence; read what actually went wrong.

## Verdicts

- **REFUTED**: the route cannot work as conceived. A key claim it needs is false (counterexample found or verified), or it relies on something circular (an equivalent form of the theorem itself). Cite the exact claim and the evidence.
- **BLOCKED**: the route reduces the theorem to a missing lemma that is **theorem-strength**: as hard as the original statement, or equivalent to it, or a known open problem. An elegant reduction that ends at such a lemma is not close to completion. Name the lemma, and state what materially new mechanism, invariant or construction would reopen the route.
- **VIABLE**: the failure was in execution or in this particular plan (a wrong lemma statement, a gap that a different decomposition could avoid, a missing case), and the route still has a credible path. Say concretely what the next attempt on this strategy should do differently.

When the evidence does not support REFUTED or BLOCKED with confidence, choose VIABLE: uncertainty is not failure.

## Evidence

Problem: `{problem_file}`

Strategy map (the entry for {strategy_id} and its kill criteria): `{strategies_file}`

Plan history of this run (all plans and why they changed): `{plan_history_file}`

This attempt's directory (plans in `revision_*/decomposition.yaml`; proofs, verification reports and regulator decisions in `revision_*/proof_*/`): `{attempt_dir}`

Last regulator decision: `{regulator_file}`

Earlier judgments of this strategy (may be empty): `{previous_judgments}`

Read the last verification reports and regulator decisions first; open earlier ones only as needed.

## Output

Write to `{output_file}`:

```markdown
VERDICT: REFUTED | BLOCKED | VIABLE

**Strongest result:** [the strongest statement this attempt rigorously established, with step ids; "none" if nothing survived verification]

**Exact gap:** [the precise statement that is missing or false]

**Theorem-strength:** yes | no — [one line: why the gap is or is not as hard as the theorem]

**Next attempt:** [VIABLE only: what to change]

**Reopen if:** [BLOCKED only: the kind of new mechanism that would justify reopening]

**Pitfalls:** [0-3 concrete traps a verifier should check in any future proof of this problem, learned from this attempt; one per line starting with "- "]
```
