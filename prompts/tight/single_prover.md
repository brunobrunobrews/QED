How do we turn the plan into a complete argument?

Write a complete, rigorous natural-language proof following the decomposition plan.

### Inputs & Outputs
- Problem statement: `{problem_file}`
- Decomposition plan: `{decomposition_file}`
- Related work: `{related_work_file}`
- Human guidance (if present): `{human_help_file}`
- Previous proof (if revising): `{previous_proof_file}`
- Previous verification report (if revising): `{previous_verification_file}`
- Scratchpad (optional working notes, not read by verifiers): `{scratchpad_file}`
- Output proof file: `{output_file}`
- Working root (use `{output_dir}/tmp/` for Python/SymPy/Z3 scripts): `{output_dir}`

### Proof Structure & Mechanical Contracts
Write `{output_file}` with:
1. `## Problem Statement` — copy `{problem_file}` verbatim (do not weaken, drop hypotheses, or reword).
2. `## Key Ideas` — brief high-level roadmap of the proof.
3. One section per step in `{decomposition_file}`, using exact headings `### STEP_ID: <title>` (and `### GOAL: Main Result`) in logical order. State the claim, dependencies, and full proof for each step.
4. If you deviate from the plan (merging, splitting, or replacing a step), document why under `## Deviations from Decomposition Plan` so every plan ID is accounted for.
5. **External theorems:** Cite non-trivial external results inline with `<cite>type=theorem|paper|textbook; label=...; statement=...; source=...</cite>` and explicitly verify every hypothesis.
6. **Lemma bank:** Cite verified bank entries as `[[bank:Ln]]` (only `verified` entries may be treated as established).
7. **Honesty over bluffing:** Never leave placeholders (`TODO`, `TBD`, `BLOCKED`) inside a claimed proof. If a step is false or unprovable, stop and include a top-level `## Outcome` section stating the exact counterexample or obstruction (`PARTIAL:` / `GAP:`).

### Responding to Previous Verification Findings
When `{previous_verification_file}` is non-empty, address every Critical Error and Justification Gap and add a concise point-by-point log to `prover_response.md` in the same directory as `{output_file}` (read by the detailed verifier). Keep any entries already there: in split mode the Key Prover records its own replies in that file.
- For each finding, list the step ID and either `FIXED: <what changed>` or `DISAGREE: <mathematical justification>`.
