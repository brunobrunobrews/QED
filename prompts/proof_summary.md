What was learned, what remains open, and where is the supporting evidence?

Write a clear, concise summary of this proof run to `{summary_file}`.

- Run directory: `{output_dir}`
- Outcome: `{outcome}`
- Attempts recorded: `{total_attempts}` (configured max: `{max_attempts}`)
- Total proofs produced: `{total_proofs}`

Inspect `problem.tex`, `proof.md` (and `proof_polished.md` / `proof_verified_raw.md` if present), `related_info/`, `strategies/`, `decomposition/`, `loose/`, and `TOKEN_USAGE.md`. For Hybrid runs also read the numbered decisions and
branch reports in `research/hybrid/`. Check the relevant Teacher debriefs and
returned delegations in `research/` and `subprojects/` when present. Distinguish
independently verified results from proposals and inconclusive attempts. Never
infer that a route was refuted from a stop, a discussion or a missing file.

Include:
1. **Executive outcome:** Problem statement, final status, and (if proved) the core mathematical mechanism of the winning proof.
2. **Journey & key pivots:** Which routes were tried, what failed or was refuted, and what discoveries (bank lemmas, counterexamples, reframings) unlocked progress.
3. **Final artifacts & usage:** Locations of the final proof, any simplified writeup / `.tex` export, and total token/cost summary from `TOKEN_USAGE.md`.

Log any missing files or read errors to `{error_file}`.
