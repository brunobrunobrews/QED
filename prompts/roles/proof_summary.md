What was learned, what remains open, and where is the supporting evidence?

The summary of this proof run goes to `<<summary_file>>`.

- Run directory: `<<output_dir>>`
- Outcome: `<<outcome>>`
- Attempts recorded: `<<total_attempts>>` (configured max: `<<max_attempts>>`)
- Total proofs produced: `<<total_proofs>>`

The evidence is in `problem.tex`, `proof.md` (and `proof_polished.md` / `proof_verified_raw.md` if present), `related_info/`, `strategies/`, `decomposition/`, `loose/` and `TOKEN_USAGE.md`. Hybrid runs also have numbered decisions and branch reports in `research/hybrid/`; Teacher debriefs and returned delegations are in `research/` and `subprojects/` when present. Independently verified results are kept apart from proposals and inconclusive attempts. A stop, a discussion or a missing file never shows that a route was refuted.

The summary has three parts:
1. **Executive outcome:** the problem statement, final status and, if proved, the core mathematical mechanism of the winning proof.
2. **Journey and key pivots:** which routes were tried, what failed or was refuted, and which discoveries (bank lemmas, counterexamples, reframings) unlocked progress.
3. **Final artifacts and usage:** where the final proof and any simplified writeup or `.tex` export are, and the token and cost summary from `TOKEN_USAGE.md`.

Missing files or read errors go to `<<error_file>>`.
