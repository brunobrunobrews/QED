How do we turn the plan into a complete argument?

The deliverable is a complete, rigorous natural-language proof following the decomposition plan.

### Inputs & Outputs
- Problem statement: `<<problem_file>>`
- Decomposition plan: `<<decomposition_file>>`
- Related work: `<<related_work_file>>`
- Human guidance (if present): `<<human_help_file>>`
- Previous proof (if revising): `<<previous_proof_file>>`
- Previous verification report (if revising): `<<previous_verification_file>>`
- Scratchpad (optional working notes, not read by verifiers): `<<scratchpad_file>>`
- Output proof file: `<<output_file>>`
- Working root (scratch files in `<<output_dir>>/tmp/`): `<<output_dir>>`

### Proof Structure & Mechanical Contracts
`<<output_file>>` contains:
1. `## Problem Statement` — `<<problem_file>>` copied verbatim (not weakened, no hypotheses dropped, not reworded).
2. `## Key Ideas` — a brief high-level roadmap of the proof.
3. One section per step in `<<decomposition_file>>`, using exact headings `### STEP_ID: <title>` (and `### GOAL: Main Result`) in logical order, each with its claim, dependencies and full proof.
4. A deviation from the plan (merging, splitting, or replacing a step) is explained under `## Deviations from Decomposition Plan`, so every plan ID is accounted for.
5. **External theorems:** Non-trivial external results are cited inline with `<cite>type=theorem|paper|textbook; label=...; statement=...; source=...</cite>`, with every hypothesis explicitly checked.
6. **Lemma bank:** Verified bank entries are cited as `[[bank:Ln]]` (only `verified` entries count as established).
7. **Honesty over bluffing:** A claimed proof contains no placeholders (`TODO`, `TBD`, `BLOCKED`). A step that is false or unprovable ends the attempt with a top-level `## Outcome` section stating the exact counterexample or obstruction (`PARTIAL:` / `GAP:`).

### Responding to Previous Verification Findings
When `<<previous_verification_file>>` is non-empty, every Critical Error and Justification Gap is addressed, with a concise point-by-point log in `prover_response.md` in the same directory as `<<output_file>>` (read by the detailed verifier). Entries already there stay: in split mode the Key Prover records its own replies in that file.
- Each finding gets its step ID and either `FIXED: <what changed>` or `DISAGREE: <mathematical justification>`.
